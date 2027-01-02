"""Read-only MCP tools: check_action, explain_rule, list_packs, lint_pack, describe_facts.

Uses the official MCP Python SDK. In SDK 2.x FastMCP is called ``MCPServer``; the decorator API is
the same. No tool writes anything: every tool is annotated read-only, non-destructive and
idempotent (``check_action`` returns a content-addressed ``decision_id``, so repeating a call with
the same inputs on the same pack yields the same id), and closed-world.

Trust model: the client is not trusted with the filesystem. ``pack`` must be a bare pack id found
on the pack search path (``$CARVEOUT_PACKS_PATH``, ``./packs``, the bundled packs); paths are
rejected. Results and error messages carry no absolute server paths: rule and lint locations are
relative to the pack root, and anything else that looks like an absolute path becomes ``<path>``.
``check_action`` refuses ``facts`` larger than 256 KiB as JSON (``safety.MAX_FACTS_BYTES``).
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import StrictBool

from . import __version__
from .dsl import PackError, corpus_roots_for, list_packs, load_pack
from .engine import InputError, PackInvalid, check
from .lint import explain_rule as _explain_rule
from .lint import lint_pack as _lint_pack
from .safety import check_facts_size, public_error, resolve_pack_id, scrub

F = TypeVar("F", bound=Callable[..., Any])

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

server = MCPServer(
    name="carveout",
    version=__version__,
    instructions=(
        "Deterministic, fail-closed regulatory checks. check_action returns exactly one verdict: "
        "compliant, violation, escalate, or not_applicable (the pack's scope is not met; this is "
        "NOT compliant). Absent facts are unknown and lead to escalate, never to compliant. "
        "Only treat an action as cleared when verdict == 'compliant'. `pack` is a bare pack id "
        "from list_packs (for example 'us-rule-144'), never a path."
    ),
)


_Stamp = tuple[tuple[str, int, int], ...]
_PackStamp = tuple[tuple[Path, _Stamp], ...]
_PACK_CACHE: dict[Path, tuple[_PackStamp, Any]] = {}


def _dir_stamp(pack_dir: Path) -> _Stamp:
    root = pack_dir.resolve()
    entries: list[tuple[str, int, int]] = []
    for path in sorted(root.rglob("*")):
        try:
            st = path.stat()
        except OSError:
            continue
        if path.is_file():
            entries.append((path.relative_to(root).as_posix(), st.st_mtime_ns, st.st_size))
    return tuple(entries)


def _stamp(path: Path) -> _Stamp:
    """A pack directory's files, or a single corpus file (empty while it does not exist)."""
    if path.is_dir():
        return _dir_stamp(path)
    try:
        st = path.stat()
    except OSError:
        return ()
    return ((path.name, st.st_mtime_ns, st.st_size),)


def _packs(pack: Any) -> list[Any]:
    """The pack and, transitively, the packs it delegates to."""
    out: list[Any] = []
    stack = [pack]
    seen_ids: set[int] = set()
    while stack:
        cur = stack.pop()
        if id(cur) in seen_ids:
            continue
        seen_ids.add(id(cur))
        out.append(cur)
        delegates = getattr(cur, "_delegates", None) or {}
        stack.extend(sub for sub in delegates.values() if sub is not None)
    return out


def _dependencies(pack: Any, root: Path) -> list[Path]:
    """Everything a loaded pack was read from: the directories of the pack and its delegates,
    and every corpus file each of them could cite, in each corpus root (so a corpus doc that
    changes, appears in an earlier root or goes away also invalidates the cache)."""
    deps: set[Path] = {root}
    for cur in _packs(pack):
        p_path = getattr(cur, "_path", None)
        if not p_path:
            continue
        pack_dir = Path(p_path).resolve()
        deps.add(pack_dir)
        for corpus_root in corpus_roots_for(cur, pack_dir):
            deps.update((Path(corpus_root) / f"{doc}.jsonl").resolve() for doc in cur.corpus)
    return sorted(deps)


def _load_dir(pack_dir: Path) -> Any:
    resolved = pack_dir.resolve()
    cached = _PACK_CACHE.get(resolved)
    if cached is not None:
        dep_stamps, pack = cached
        if tuple((d, _stamp(d)) for d, _ in dep_stamps) == dep_stamps:
            return pack
    loaded = load_pack(resolved)
    dep_stamps = tuple((d, _stamp(d)) for d in _dependencies(loaded, resolved))
    _PACK_CACHE[resolved] = (dep_stamps, loaded)
    return loaded


def _load(pack: str):
    return _load_dir(resolve_pack_id(pack))


def _safe(fn: F) -> F:
    """Anticipated failures (unknown pack, bad facts, unknown rule) become a ``ToolError`` the
    model can read, with server paths redacted; results are scrubbed of paths too."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return scrub(fn(*args, **kwargs))
        except KeyError as e:  # unknown rule id
            raise ToolError(public_error(ValueError(e.args[0] if e.args else e))) from None
        except (PackError, PackInvalid, InputError, ValueError) as e:
            raise ToolError(public_error(e)) from None

    return wrapper  # type: ignore[return-value]


@server.tool(title="Check a proposed action against a rule pack", annotations=READ_ONLY)
@_safe
def check_action(
    pack: str, facts: dict[str, Any], require_approved: StrictBool = True
) -> dict[str, Any]:
    """Evaluate `facts` (fact name -> value; omit or null for unknown) against `pack`.

    Returns the full decision record: verdict, findings with citations pinned by sha256, the
    unknown facts and unencoded exceptions behind any escalation, and a content-addressed
    decision_id. Proceed only if verdict == "compliant".
    """
    check_facts_size(facts)
    p = _load(pack)
    return check(p, facts, require_approved=require_approved).to_record()


@server.tool(title="Explain a rule", annotations=READ_ONLY)
@_safe
def explain_rule(pack: str, rule_id: str) -> dict[str, Any]:
    """A rule's conditions, exceptions (with status and reasons) and cited provision text."""
    return _explain_rule(_load(pack), rule_id)


@server.tool(name="list_packs", title="List rule packs", annotations=READ_ONLY)
@_safe
def list_packs_tool() -> list[dict[str, Any]]:
    """Available packs with their title, version, jurisdictions and declared facts."""
    out = []
    for d in list_packs():
        try:
            p = _load_dir(d)
        except PackError as e:
            out.append({"id": d.name, "error": public_error(e)})
            continue
        out.append(
            {
                "id": d.name,
                "pack": p.pack,
                "version": p.version,
                "title": p.title,
                "jurisdictions": p.jurisdictions,
                "rules": len(p.rules),
                "facts": {k: v.model_dump(exclude_none=True) for k, v in p.facts.items()},
            }
        )
    return out


@server.tool(title="Lint a rule pack", annotations=READ_ONLY)
@_safe
def lint_pack(pack: str) -> dict[str, Any]:
    """Run pack lint (markers, citations, hashes, exceptions, scenarios)."""
    p = _load(pack)
    issues = _lint_pack(p)
    return {
        "pack": p.pack,
        "ok": not any(i.severity == "error" for i in issues),
        "issues": [i.to_dict() for i in issues],
    }


@server.tool(title="Describe the facts for a rule pack", annotations=READ_ONLY)
@_safe
def describe_facts(pack: str) -> dict[str, Any]:
    """List inputs for check_action, including delegated facts. Omit unknown facts."""
    p = _load(pack)
    return {
        "pack": p.pack,
        "facts": {
            name: {"source_pack": owner, "type": spec.type, "values": spec.values, "doc": spec.doc}
            for name, (owner, spec) in sorted(p.fact_sources().items())
        },
    }


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
