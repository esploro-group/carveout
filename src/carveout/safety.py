"""Pack-id-only resolution and path redaction for the servers (MCP and the local web UI).

The CLI accepts a pack id or a pack directory, because whoever runs it already controls the
filesystem. The servers answer clients they do not control, so they:

- accept only a bare pack id found on the pack search path (:func:`resolve_pack_id`), never a
  filesystem path, so a client cannot make the server load a pack (and the corpus roots it names)
  from an arbitrary directory;
- keep the server's absolute paths out of what they return (:func:`redact`, :func:`scrub`):
  error messages, rule source files and lint locations become paths relative to the pack root,
  and any other absolute path becomes ``<path>``;
- refuse ``facts`` larger than :data:`MAX_FACTS_BYTES` (:func:`check_facts_size`).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .dsl import PACK_FILE, PackError, list_packs, pack_search_dirs

# A bare pack id: letters, digits, '.', '_' and '-', starting with a letter or digit. No
# separators, no '..', at most 128 characters.
PACK_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")

# The most facts a server accepts for one check, measured as compact UTF-8 JSON. The bundled
# packs need a few hundred bytes; the limit only stops a client from making the server hold and
# walk an arbitrarily large payload.
MAX_FACTS_BYTES = 256 * 1024


class PackNotFound(PackError):
    """The pack id is malformed or not on the pack search path. The message has no paths."""


def available_pack_ids() -> list[str]:
    return [d.name for d in list_packs()]


def _shown(value: object, limit: int = 80) -> str:
    s = value if isinstance(value, str) else repr(value)
    s = redact(s)
    return repr(s if len(s) <= limit else s[:limit] + "...")


def resolve_pack_id(pack_id: object) -> Path:
    """The directory of the pack with this bare id, from the pack search path only.

    Raises :class:`PackNotFound` (whose message lists the available ids, not the directories
    searched) for anything that is not a bare id of a known pack."""
    ids = ", ".join(available_pack_ids()) or "none"
    if (
        not isinstance(pack_id, str)
        or not PACK_ID_RE.fullmatch(pack_id)
        or ".." in pack_id
        or pack_id != Path(pack_id).name
    ):
        raise PackNotFound(
            f"invalid pack id {_shown(pack_id)}: pass a bare pack id, not a path (available: {ids})"
        )
    for d in pack_search_dirs():
        if (d / pack_id / PACK_FILE).is_file():
            return d / pack_id
    raise PackNotFound(f"pack {pack_id!r} not found (available: {ids})")


def check_facts_size(facts: object, limit: int | None = None) -> None:
    """Raise ``ValueError`` if ``facts``, as compact UTF-8 JSON, is larger than ``limit`` bytes
    (default :data:`MAX_FACTS_BYTES`). The message gives the size and the limit, nothing else."""
    limit = MAX_FACTS_BYTES if limit is None else limit
    try:
        text = json.dumps(facts, ensure_ascii=False, separators=(",", ":"), default=str)
    except RecursionError:
        raise ValueError("facts are nested too deeply") from None
    size = len(text.encode())
    if size > limit:
        raise ValueError(f"facts are too large: {size:,} bytes as JSON, the limit is {limit:,}")


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------

# An absolute POSIX path (at least two segments) or a Windows drive path, not preceded by a
# character that would make it part of a provision id such as 'legislation-uk:ukpga/2000/8'.
_ABS_PATH = re.compile(
    r"(?<![\w.\-:)\]/>~])(?:/[^\s'\"/:,;()\[\]{}<>]+){2,}/?"
    r"|\b[A-Za-z]:\\[^\s'\"]+"
)


def _roots() -> list[tuple[str, str]]:
    """(absolute prefix, replacement) pairs, longest prefix first.

    Each pack search dir's parent is the root that paths are shown relative to, so
    ``<repo>/packs/x/rules/r.yaml`` becomes ``packs/x/rules/r.yaml`` and ``<repo>/corpus/...``
    becomes ``corpus/...``."""
    pairs: dict[str, str] = {}
    for d in pack_search_dirs():
        pairs[str(d.parent) + os.sep] = ""
        pairs[str(d.parent)] = "."
    home = str(Path.home())
    pairs.setdefault(home + os.sep, "<path>/")
    return sorted(pairs.items(), key=lambda kv: len(kv[0]), reverse=True)


def redact(text: str) -> str:
    """``text`` with the server's absolute paths made relative or replaced by ``<path>``."""
    for prefix, repl in _roots():
        if len(prefix) > 1:
            if prefix.endswith("\\") and prefix in text:
                text = re.sub(
                    re.escape(prefix) + r"([^\s'\"<>]+)",
                    lambda m, r=repl: r + m.group(1).replace("\\", "/"),
                    text,
                )
            text = text.replace(prefix, repl)
    return _ABS_PATH.sub("<path>", text)


def scrub(obj: Any) -> Any:
    """A copy of a JSON-like value with every string passed through :func:`redact`."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub(v) for v in obj]
    return obj


def public_error(exc: BaseException) -> str:
    """A message for a client: the exception text with paths redacted."""
    return redact(str(exc)) or exc.__class__.__name__
