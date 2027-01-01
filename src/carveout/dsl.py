"""Load and validate YAML rule packs.

A pack directory looks like::

    packs/<pack-id>/pack.yaml            # header and fact schema
    packs/<pack-id>/exceptions/*.yaml    # shared exception definitions (optional), used from
                                         # rules as ``- use: <id>``
    packs/<pack-id>/rules/*.yaml         # a list of rules per file
    packs/<pack-id>/scenarios/*.yaml     # a list of golden scenarios per file

Delegated packs (``{pack: [id, verdict]}`` conditions) are loaded with the pack: a sibling
directory ``<pack-dir>/../<id>`` first, then the pack search path.

Structural problems (bad YAML, unknown keys, malformed conditions) raise :class:`PackError`
with the offending file and rule id. Semantic problems (dangling citations, undeclared facts,
unhandled exception markers...) are reported by :mod:`carveout.lint`.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .corpus import Corpus
from .model import ApprovalOverlay, ApprovalsError, Pack, Rule, RuleException, Scenario
from .provenance import pack_digest, sha256_hex

PACK_FILE = "pack.yaml"
ENV_PACKS = "CARVEOUT_PACKS_PATH"
ENV_CORPUS = "CARVEOUT_CORPUS_PATH"


class PackError(ValueError):
    """A pack file could not be parsed. ``file`` and ``rule_id`` locate the problem."""

    def __init__(self, message: str, file: str | None = None, rule_id: str | None = None):
        self.file = file
        self.rule_id = rule_id
        self.detail = message
        where = ": ".join(x for x in (file, rule_id) if x)
        super().__init__(f"{where}: {message}" if where else message)


class _NoDuplicateKeyLoader(yaml.SafeLoader):
    """YAML/JSON SafeLoader that refuses duplicate mapping keys."""


def _construct_no_dup_mapping(
    loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    # Resolve sources as mappings before merging, so duplicates within an anchor are
    # checked too. Flattening first loses the distinction between explicit and merged keys.
    merged: dict[Any, Any] = {}
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        if key_node.tag == "tag:yaml.org,2002:merge":
            sources = (
                value_node.value if isinstance(value_node, yaml.SequenceNode) else [value_node]
            )
            # YAML gives earlier mappings in a merge sequence precedence over later ones.
            for source in reversed(sources):
                if isinstance(source, yaml.MappingNode):
                    inherited = loader.construct_object(source, deep=deep)
                    if isinstance(inherited, dict):
                        merged.update(inherited)
                        continue
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    "expected a mapping for merging",
                    source.start_mark,
                )
            continue
        # Match SafeLoader's handling of the YAML value key (=).
        if key_node.tag == "tag:yaml.org,2002:value":
            key_node.tag = "tag:yaml.org,2002:str"
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as e:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "found unhashable key",
                key_node.start_mark,
            ) from e
        if duplicate:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    merged.update(mapping)
    return merged


_NoDuplicateKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_no_dup_mapping
)


def load_facts_yaml(text: str) -> Any:
    """Parse a YAML or JSON facts payload, rejecting duplicate mapping keys."""
    return yaml.load(text, Loader=_NoDuplicateKeyLoader)


def _read_yaml(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except UnicodeDecodeError as e:
        raise PackError(
            f"not valid UTF-8 text (byte {e.start}): save the file as UTF-8", file=str(path)
        ) from e
    except yaml.YAMLError as e:
        raise PackError(f"invalid YAML: {e}", file=str(path)) from e
    except RecursionError as e:
        raise PackError("invalid YAML: nested too deeply", file=str(path)) from e


def _fmt_validation(e: ValidationError) -> str:
    parts = []
    for err in e.errors():
        loc = ".".join(str(x) for x in err["loc"])
        parts.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return "; ".join(parts)


def _items(data: Any, path: Path, what: str) -> list[dict[str, Any]]:
    if data is None:
        return []
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
        raise PackError(f"expected a list of {what} mappings", file=str(path))
    return data


def expand_refs(raw: Any, defs: dict[str, Any], where: str = "", _stack: tuple = ()) -> Any:
    """Expand ``{ref: name}`` (pack-level named conditions, pack.yaml ``conditions:``) inside a
    raw condition. A name may use other names; a cycle or an unknown name is a PackError."""
    if isinstance(raw, dict) and len(raw) == 1:
        ((op, arg),) = raw.items()
        if op == "ref":
            if not isinstance(arg, str) or arg not in defs:
                raise PackError(
                    f"{where}: {{ref: {arg!r}}} names no condition in pack.yaml "
                    f"'conditions' (defined: {sorted(defs)})"
                )
            if arg in _stack:
                raise PackError(f"{where}: named condition cycle: " + " -> ".join((*_stack, arg)))
            return expand_refs(defs[arg], defs, where, (*_stack, arg))
        if op == "not":
            return {"not": expand_refs(arg, defs, where, _stack)}
        if op in ("all", "any") and isinstance(arg, list):
            return {op: [expand_refs(x, defs, where, _stack) for x in arg]}
    return raw


def _expand_rule_refs(raw: dict[str, Any], defs: dict[str, Any], where: str) -> dict[str, Any]:
    if not defs:
        return raw
    out = dict(raw)
    for k in ("applies", "violated"):
        if k in out:
            out[k] = expand_refs(out[k], defs, where)
    if isinstance(out.get("exceptions"), list):
        out["exceptions"] = [
            {**e, "when": expand_refs(e["when"], defs, where)}
            if isinstance(e, dict) and e.get("when") is not None
            else e
            for e in out["exceptions"]
        ]
    return out


def parse_shared_exceptions(
    data: Any,
    file: str | None = None,
    into: dict[str, RuleException] | None = None,
    conditions: dict[str, Any] | None = None,
) -> dict[str, RuleException]:
    """Pack-level shared exception definitions (``exceptions/*.yaml``): a list of exception
    mappings, each with a pack-unique ``id``, in the same schema as an inline exception."""
    out = into if into is not None else {}
    for raw in _items(data, Path(file or "<memory>"), "exception"):
        eid = raw.get("id") if isinstance(raw.get("id"), str) else None
        if "use" in raw:
            raise PackError(
                "a shared exception cannot itself 'use' another", file=file, rule_id=eid
            )
        if conditions and raw.get("when") is not None:
            raw = {**raw, "when": expand_refs(raw["when"], conditions, f"{file}: {eid}")}
        try:
            ex = RuleException.model_validate(raw)
        except ValidationError as e:
            raise PackError(_fmt_validation(e), file=file, rule_id=eid) from e
        if ex.id in out:
            raise PackError(
                f"shared exception id {ex.id!r} is defined twice", file=file, rule_id=ex.id
            )
        ex._shared = ex.id
        ex._shared_file = file
        out[ex.id] = ex
    return out


def _expand_uses(
    raw: dict[str, Any], shared: dict[str, RuleException], file: str | None, rid: str | None
) -> tuple[dict[str, Any], list[str | None]]:
    """Replace ``{use: <id>}`` entries of a raw rule's exceptions by the shared definitions."""
    excs = raw.get("exceptions")
    if not isinstance(excs, list):
        return raw, []
    out, origin = [], []
    for e in excs:
        if isinstance(e, dict) and "use" in e:
            if set(e) != {"use"}:
                raise PackError(
                    f"exception {{use: {e.get('use')!r}}} takes no other keys (got "
                    f"{sorted(set(e) - {'use'})}); a shared exception is used as defined",
                    file=file,
                    rule_id=rid,
                )
            sid = e["use"]
            if not isinstance(sid, str) or sid not in shared:
                raise PackError(
                    f"exception 'use: {sid}' names no shared exception (defined: {sorted(shared)})",
                    file=file,
                    rule_id=rid,
                )
            out.append(
                shared[sid].model_dump(mode="python", exclude={"when"}) | {"when": shared[sid].when}
            )
            origin.append(sid)
        else:
            out.append(e)
            origin.append(None)
    return {**raw, "exceptions": out}, origin


def parse_rules(
    data: Any,
    file: str | None = None,
    shared: dict[str, RuleException] | None = None,
    conditions: dict[str, Any] | None = None,
) -> list[Rule]:
    out = []
    for raw in _items(data, Path(file or "<memory>"), "rule"):
        rid = raw.get("id") if isinstance(raw.get("id"), str) else None
        raw = _expand_rule_refs(raw, conditions or {}, f"{file}: {rid}")
        raw, origin = _expand_uses(raw, shared or {}, file, rid)
        try:
            rule = Rule.model_validate(raw)
        except ValidationError as e:
            raise PackError(_fmt_validation(e), file=file, rule_id=rid) from e
        for ex, sid in zip(rule.exceptions, origin, strict=False):
            if sid is not None:
                ex._shared = sid
                ex._shared_file = (shared or {})[sid]._shared_file
        rule._source_file = file
        out.append(rule)
    return out


def parse_scenarios(data: Any, file: str | None = None) -> list[Scenario]:
    out = []
    for raw in _items(data, Path(file or "<memory>"), "scenario"):
        name = raw.get("name") if isinstance(raw.get("name"), str) else None
        try:
            sc = Scenario.model_validate(raw)
        except ValidationError as e:
            raise PackError(_fmt_validation(e), file=file, rule_id=name) from e
        sc._source_file = file
        out.append(sc)
    return out


def pack_from_data(
    header: dict[str, Any],
    rules: Sequence[dict[str, Any]] = (),
    scenarios: Sequence[dict[str, Any]] = (),
    corpus: Corpus | None = None,
    file: str | None = None,
    shared_exceptions: Sequence[dict[str, Any]] = (),
    delegates: dict[str, Pack | None] | None = None,
) -> Pack:
    """Build a pack from Python data (used by tests and by :func:`load_pack`).

    ``delegates`` supplies the packs that ``{pack: [id, verdict]}`` conditions refer to; one
    that is not supplied is recorded as a (blocking) lint error."""
    pack = _build_pack(header, rules, scenarios, corpus, file, shared_exceptions)
    pack._delegates = dict(delegates or {})
    for pid in pack.referenced_packs():
        if pid not in pack._delegates:
            pack._delegates[pid] = None
            pack._delegation_errors.append(f"delegated pack {pid!r} was not supplied")
    return pack


def _build_pack(
    header: dict[str, Any],
    rules: Sequence[dict[str, Any]],
    scenarios: Sequence[dict[str, Any]],
    corpus: Corpus | None,
    file: str | None,
    shared_exceptions: Sequence[dict[str, Any]],
) -> Pack:
    header = dict(header)
    inline_rules = header.pop("rules", None) or []
    inline_scen = header.pop("scenarios", None) or []
    defs = header.get("conditions") or {}
    if not isinstance(defs, dict):
        raise PackError("'conditions' must be a mapping of name to condition", file=file)
    if defs and header.get("scope") is not None:
        header["scope"] = expand_refs(header["scope"], defs, f"{file}: scope")
    for name, c in defs.items():  # every named condition must expand (cycles, unknown refs)
        expand_refs(c, defs, f"{file}: conditions.{name}", (name,))
    try:
        pack = Pack.model_validate(header)
    except ValidationError as e:
        raise PackError(_fmt_validation(e), file=file) from e
    parse_shared_exceptions(list(shared_exceptions), None, pack._shared_exceptions, defs)
    pack.rules = parse_rules(list(inline_rules), file, pack._shared_exceptions, defs) + parse_rules(
        list(rules), None, pack._shared_exceptions, defs
    )
    pack.scenarios = parse_scenarios(list(inline_scen), file) + parse_scenarios(
        list(scenarios), None
    )
    pack._header_file = file
    pack._corpus = corpus if corpus is not None else Corpus()
    return pack


def corpus_roots_for(
    pack: Pack, pack_dir: Path | None, extra: Sequence[str | Path] = ()
) -> list[Path]:
    """Corpus roots in lookup order: explicit ``extra``, then ``$CARVEOUT_CORPUS_PATH``, then the
    pack's own ``corpus_roots`` (relative to the pack dir), else ``<pack_dir>/../../corpus`` and
    ``<pack_dir>/../../vendor/lexcore/corpus`` (the lexcore corpus carveout vendors)."""
    roots: list[Path] = [Path(r) for r in extra]
    env = os.environ.get(ENV_CORPUS)
    if env:
        roots += [Path(r) for r in env.split(os.pathsep) if r]
    base = pack_dir or Path.cwd()
    if pack.corpus_roots:
        roots += [(base / r).resolve() for r in pack.corpus_roots]
    else:
        roots.append((base / ".." / ".." / "corpus").resolve())
        roots.append((base / ".." / ".." / "vendor" / "lexcore" / "corpus").resolve())
    return roots


def check_pack_digest(pack: Pack, expect_digest: str, *, computed: str | None = None) -> str:
    """Fail closed unless ``pack`` matches ``expect_digest`` (case-insensitive hex sha256)."""
    want = expect_digest.strip().lower()
    actual = computed if computed is not None else pack_digest(pack)
    if not want or actual != want:
        raise PackError(
            f"pack digest mismatch for {pack.pack!r}: expected {want or '<empty>'}, got {actual}",
            file=pack._path,
        )
    return actual


def approvals_from_data(data: Any, *, sha256: str | None = None) -> ApprovalOverlay:
    """Build an :class:`ApprovalOverlay` from a parsed mapping. ``sha256`` is the digest that
    names it in decision records (default: the sha256 of its canonical JSON)."""
    if not isinstance(data, dict):
        raise ApprovalsError("an approval overlay must be a mapping")
    try:
        overlay = ApprovalOverlay.model_validate(data)
    except ValidationError as e:
        raise ApprovalsError(f"invalid approval overlay: {_fmt_validation(e)}") from e
    if sha256 is not None:
        overlay._sha256 = sha256
    return overlay


def load_approvals(path: str | Path) -> ApprovalOverlay:
    """Read a deployer approval overlay (YAML or JSON; SPEC.md, "Approval overlay"). Its
    ``sha256`` is the sha256 of the file's bytes. Raises :class:`ApprovalsError`."""
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as e:
        raise ApprovalsError(f"cannot read approval overlay {p}: {e}") from e
    try:
        data = load_facts_yaml(raw.decode("utf-8"))
    except (ValueError, yaml.YAMLError, RecursionError) as e:
        raise ApprovalsError(f"{p}: invalid approval overlay: {e}") from e
    try:
        return approvals_from_data(data, sha256=sha256_hex(raw))
    except ApprovalsError as e:
        raise ApprovalsError(f"{p}: {e}") from e


def load_pack(
    path: str | Path,
    corpus_roots: Sequence[str | Path] = (),
    *,
    expect_digest: str | None = None,
) -> Pack:
    """Load a pack directory (or its ``pack.yaml``), attach its corpus, and load the packs it
    delegates to (recursively; a delegation cycle is recorded for lint, not followed).

    When ``expect_digest`` is given, raises :class:`PackError` unless the computed
    ``pack_digest`` matches.
    """
    pack = _load_pack(Path(path), corpus_roots, {}, ())
    if expect_digest is not None:
        check_pack_digest(pack, expect_digest)
    return pack


def _load_pack(
    p: Path,
    corpus_roots: Sequence[str | Path],
    loaded: dict[Path, Pack],
    stack: tuple[str, ...],
) -> Pack:
    pack_dir = p.parent if p.is_file() else p
    header_path = pack_dir / PACK_FILE
    if not header_path.is_file():
        raise PackError("no pack.yaml found", file=str(pack_dir))
    header = _read_yaml(header_path)
    if not isinstance(header, dict):
        raise PackError("pack.yaml must be a mapping", file=str(header_path))
    pack = _build_pack(header, (), (), None, str(header_path), ())
    for f in sorted((pack_dir / "exceptions").glob("*.yaml")):
        parse_shared_exceptions(_read_yaml(f), str(f), pack._shared_exceptions, pack.conditions)
    for f in sorted((pack_dir / "rules").glob("*.yaml")):
        pack.rules += parse_rules(_read_yaml(f), str(f), pack._shared_exceptions, pack.conditions)
    for f in sorted((pack_dir / "scenarios").glob("*.yaml")):
        pack.scenarios += parse_scenarios(_read_yaml(f), str(f))
    pack._path = str(pack_dir)
    pack._corpus = Corpus.load(pack.corpus, corpus_roots_for(pack, pack_dir, corpus_roots))
    loaded[pack_dir.resolve()] = pack
    chain = (*stack, pack.pack)
    for pid in pack.referenced_packs():
        if pid in chain:
            cyc = " -> ".join((*chain[chain.index(pid) :], pid))
            pack._delegates[pid] = None
            pack._delegation_errors.append(f"delegation cycle: {cyc}")
            continue
        try:
            sub_dir = resolve_delegate(pid, pack_dir)
            sub = loaded.get(sub_dir.resolve())
            if sub is None:
                sub = _load_pack(sub_dir, corpus_roots, loaded, chain)
            if sub.pack != pid:
                raise PackError(f"directory {sub_dir} holds pack {sub.pack!r}, not {pid!r}")
            pack._delegates[pid] = sub
        except PackError as e:
            pack._delegates[pid] = None
            pack._delegation_errors.append(f"delegated pack {pid!r} cannot be loaded: {e}")
    return pack


def resolve_delegate(pack_id: str, from_dir: Path) -> Path:
    """Directory of a delegated pack: ``<from_dir>/../<id>`` if it holds a pack, else the pack
    search path."""
    sib = from_dir.parent / pack_id
    if (sib / PACK_FILE).is_file():
        return sib
    if Path(pack_id).name != pack_id:
        raise PackError(f"delegated pack id {pack_id!r} must be a bare pack id")
    return resolve_pack(pack_id)


# ---------------------------------------------------------------------------
# Pack discovery
# ---------------------------------------------------------------------------


def pack_search_dirs() -> list[Path]:
    dirs: list[Path] = []
    env = os.environ.get(ENV_PACKS)
    if env:
        dirs += [Path(d) for d in env.split(os.pathsep) if d]
    dirs.append(Path.cwd() / "packs")
    # Source checkout / editable install: <repo>/packs next to <repo>/src/carveout.
    dirs.append(Path(__file__).resolve().parents[2] / "packs")
    # Installed wheel (pip, uv tool, uvx): packs and corpus bundled as package data, with the
    # repository layout kept so that the packs' relative corpus_roots still resolve.
    bundled = Path(__file__).resolve().parent / "_bundled" / "packs"
    if bundled.is_dir():
        dirs.append(bundled)
    seen, out = set(), []
    for d in dirs:
        r = d.resolve()
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def resolve_pack(name_or_path: str | Path) -> Path:
    """A pack directory from a path or a pack id found in the pack search dirs."""
    p = Path(name_or_path)
    if (p / PACK_FILE).is_file():
        return p
    if p.is_file() and p.name == PACK_FILE:
        return p.parent
    if p.name == str(name_or_path):  # bare id: no path separators
        for d in pack_search_dirs():
            if (d / p.name / PACK_FILE).is_file():
                return d / p.name
    raise PackError(
        f"pack {str(name_or_path)!r} not found (searched: "
        + ", ".join(str(d) for d in pack_search_dirs())
        + ")"
    )


def list_packs() -> list[Path]:
    found: dict[str, Path] = {}
    for d in pack_search_dirs():
        if not d.is_dir():
            continue
        for sub in sorted(d.iterdir()):
            if (sub / PACK_FILE).is_file() and sub.name not in found:
                found[sub.name] = sub
    return list(found.values())
