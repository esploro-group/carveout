"""Load a SPEC-format rule pack from YAML into a typed, index-resolved form for the Lean exporter.

This deliberately does not import ``carveout.model``: the exporter must work from the pack YAML
alone (SPEC.md § "Rule pack YAML"). Validation here is the minimum the Lean encoding needs (fact
declared, types match, enum values exist, ids unique); the full lint lives in ``carveout.lint``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Union

import yaml

FACT_TYPES = ("bool", "enum", "int")
RULE_STATUSES = ("draft", "reviewed", "approved")
EXC_STATUSES = ("encoded", "marked", "excluded")
CMP_OPS = ("ge", "gt", "le", "lt")
COND_KEYS = ("not", "all", "any", "eq", "in", *CMP_OPS)
VERDICTS = ("compliant", "violation", "escalate", "not_applicable")


class PackError(ValueError):
    """The pack cannot be encoded (malformed YAML or a condition that does not type-check)."""


@dataclass(frozen=True)
class Fact:
    name: str
    index: int
    type: str  # bool | enum | int
    values: tuple[str, ...] = ()
    doc: str | None = None


# Typed condition AST (mirrors `Lexcore.Cond`); facts by index, enum values by index.
@dataclass(frozen=True)
class CBool:
    fact: int
    value: bool


@dataclass(frozen=True)
class CEnumIn:
    fact: int
    values: tuple[int, ...]


@dataclass(frozen=True)
class CIntIn:
    fact: int
    values: tuple[int, ...]


@dataclass(frozen=True)
class CCmp:
    op: str
    fact: int
    n: int


@dataclass(frozen=True)
class CNot:
    c: Cond


@dataclass(frozen=True)
class CAll:
    cs: tuple[Cond, ...]


@dataclass(frozen=True)
class CAny:
    cs: tuple[Cond, ...]


@dataclass(frozen=True)
class CPack:
    """``{pack: [id, verdict]}``: ``pack`` indexes ``Pack.subpacks``."""

    pack: int
    verdict: str


Cond = Union[CBool, CEnumIn, CIntIn, CCmp, CNot, CAll, CAny, CPack]  # noqa: UP007 (runtime alias, py3.10)
TRUE_COND: Cond = CAll(())


@dataclass(frozen=True)
class Exception_:
    id: str
    status: str
    when: Cond | None
    reason: str
    cites: tuple[str, ...]
    handles: tuple[tuple[str, str], ...]  # (provision id, marker id)
    raw_handles: tuple[str, ...]


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    cites: tuple[str, ...]
    status: str
    applies: Cond
    violated: Cond
    exceptions: tuple[Exception_, ...]
    source_file: str


@dataclass
class Pack:
    id: str
    version: str
    title: str
    facts: list[Fact]
    scope: Cond
    require_approved: bool
    rules: list[Rule]
    digest: str
    path: Path
    by_name: dict[str, Fact] = field(default_factory=dict)
    subpacks: list[str] = field(default_factory=list)  # delegated pack ids, by index
    # FactSpec ``handles`` (definitional carve-outs), by fact name.
    fact_handles: dict[str, tuple[tuple[str, str], ...]] = field(default_factory=dict)


def _read_yaml(p: Path) -> Any:
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:  # pragma: no cover - message passthrough
        raise PackError(f"{p}: invalid YAML: {e}") from e


def pack_files(pack_dir: Path) -> list[Path]:
    """pack.yaml followed by rules/*.yaml in sorted order (this order defines rule order)."""
    pack_dir = Path(pack_dir)
    files = [pack_dir / "pack.yaml"]
    rules_dir = pack_dir / "rules"
    if rules_dir.is_dir():
        files += sorted(rules_dir.glob("*.yaml"))
    return files


def exception_files(pack_dir: Path) -> list[Path]:
    """Shared exception definitions, exceptions/*.yaml, sorted."""
    d = Path(pack_dir) / "exceptions"
    return sorted(d.glob("*.yaml")) if d.is_dir() else []


def pack_digest(pack_dir: Path) -> str:
    h = hashlib.sha256()
    for f in pack_files(pack_dir) + exception_files(pack_dir):
        rel = f.relative_to(pack_dir).as_posix()
        data = f.read_bytes()
        h.update(f"{rel}\0{len(data)}\0".encode())
        h.update(data)
    return h.hexdigest()


class _CondParser:
    def __init__(
        self,
        facts: dict[str, Fact],
        where: str,
        defs: dict[str, Any] | None = None,
        subpacks: list[str] | None = None,
    ):
        self.facts = facts
        self.where = where
        self.defs = defs or {}  # pack.yaml `conditions` (named conditions, {ref: name})
        self.subpacks = subpacks if subpacks is not None else []
        self._stack: tuple[str, ...] = ()

    def err(self, msg: str) -> PackError:
        return PackError(f"{self.where}: {msg}")

    def fact(self, name: Any) -> Fact:
        if not isinstance(name, str):
            raise self.err(f"expected a fact name, got {name!r}")
        f = self.facts.get(name)
        if f is None:
            raise self.err(f"undeclared fact {name!r}")
        return f

    def value(self, f: Fact, v: Any) -> Any:
        if f.type == "bool":
            if not isinstance(v, bool):
                raise self.err(f"fact {f.name!r} is bool; value {v!r} is not true/false")
            return v
        if f.type == "int":
            if isinstance(v, bool) or not isinstance(v, int):
                raise self.err(f"fact {f.name!r} is int; value {v!r} is not an integer")
            return v
        # enum
        if isinstance(v, bool):
            raise self.err(
                f"fact {f.name!r} is enum; value {v!r} parsed as a YAML boolean "
                f"(quote it, e.g. '\"yes\"')"
            )
        if not isinstance(v, str) or v not in f.values:
            raise self.err(f"value {v!r} is not one of {list(f.values)} for enum fact {f.name!r}")
        return f.values.index(v)

    def parse(self, c: Any) -> Cond:
        if isinstance(c, str):
            f = self.fact(c)
            if f.type != "bool":
                raise self.err(f"bare fact {c!r} used as a condition but it is {f.type}, not bool")
            return CBool(f.index, True)
        if not isinstance(c, dict) or len(c) != 1:
            raise self.err(f"a condition is a fact name or a one-key mapping, got {c!r}")
        ((k, arg),) = c.items()
        if k == "ref":
            if not isinstance(arg, str) or arg not in self.defs:
                raise self.err(f"{{ref: {arg!r}}} names no condition in pack.yaml 'conditions'")
            if arg in self._stack:
                raise self.err("named condition cycle: " + " -> ".join((*self._stack, arg)))
            self._stack = (*self._stack, arg)
            try:
                return self.parse(self.defs[arg])
            finally:
                self._stack = self._stack[:-1]
        if k == "pack":
            if (
                not isinstance(arg, list)
                or len(arg) != 2
                or not all(isinstance(x, str) for x in arg)
                or arg[1] not in VERDICTS
            ):
                raise self.err(f"pack: expects [pack_id, one of {list(VERDICTS)}], got {arg!r}")
            if arg[0] not in self.subpacks:
                self.subpacks.append(arg[0])
            return CPack(self.subpacks.index(arg[0]), arg[1])
        if k == "not":
            return CNot(self.parse(arg))
        if k in ("all", "any"):
            if not isinstance(arg, list):
                raise self.err(f"{k}: expects a list, got {arg!r}")
            cs = tuple(self.parse(x) for x in arg)
            return CAll(cs) if k == "all" else CAny(cs)
        if k not in COND_KEYS:
            raise self.err(f"unknown condition operator {k!r}")
        if not isinstance(arg, list) or len(arg) != 2:
            raise self.err(f"{k}: expects [fact, value], got {arg!r}")
        f = self.fact(arg[0])
        if k == "eq":
            v = self.value(f, arg[1])
            if f.type == "bool":
                return CBool(f.index, v)
            return CEnumIn(f.index, (v,)) if f.type == "enum" else CIntIn(f.index, (v,))
        if k == "in":
            if not isinstance(arg[1], list):
                raise self.err(f"in: second argument must be a list, got {arg[1]!r}")
            vs = tuple(self.value(f, v) for v in arg[1])
            if f.type == "bool":
                return CAny(tuple(CBool(f.index, v) for v in vs))
            return CEnumIn(f.index, vs) if f.type == "enum" else CIntIn(f.index, vs)
        # comparison
        if f.type != "int":
            raise self.err(f"{k}: fact {f.name!r} is {f.type}, comparisons need an int fact")
        return CCmp(k, f.index, self.value(f, arg[1]))


def _str_list(x: Any, where: str) -> tuple[str, ...]:
    if x is None:
        return ()
    if not isinstance(x, list) or not all(isinstance(s, str) for s in x):
        raise PackError(f"{where}: expected a list of strings, got {x!r}")
    return tuple(x)


def split_marker(h: str) -> tuple[str, str]:
    """``"fca:COBS 4.12A.13R#m1"`` -> ``("fca:COBS 4.12A.13R", "m1")``."""
    prov, sep, marker = h.rpartition("#")
    if not sep or not prov or not marker:
        raise PackError(f"handles entry {h!r} is not of the form '<provision id>#<marker id>'")
    return prov, marker


def load_pack(pack_dir: Path | str) -> Pack:
    pack_dir = Path(pack_dir)
    head_path = pack_dir / "pack.yaml"
    if not head_path.is_file():
        raise PackError(f"{pack_dir}: no pack.yaml")
    head = _read_yaml(head_path)
    if not isinstance(head, dict):
        raise PackError(f"{head_path}: expected a mapping")
    for key in ("pack", "facts"):
        if key not in head:
            raise PackError(f"{head_path}: missing required key {key!r}")

    facts: list[Fact] = []
    raw_facts = head["facts"] or {}
    if not isinstance(raw_facts, dict):
        raise PackError(f"{head_path}: facts must be a mapping")
    for i, (name, spec) in enumerate(raw_facts.items()):
        if not isinstance(spec, dict) or spec.get("type") not in FACT_TYPES:
            raise PackError(f"{head_path}: fact {name!r} needs type one of {FACT_TYPES}")
        values: tuple[str, ...] = ()
        if spec["type"] == "enum":
            values = _str_list(spec.get("values"), f"{head_path}: fact {name!r} values")
            if not values or len(set(values)) != len(values):
                raise PackError(f"{head_path}: enum fact {name!r} needs distinct, non-empty values")
        facts.append(Fact(str(name), i, spec["type"], values, spec.get("doc")))
    by_name = {f.name: f for f in facts}
    fact_handles = {
        str(name): tuple(
            split_marker(h)
            for h in _str_list(spec.get("handles"), f"{head_path}: fact {name!r} handles")
        )
        for name, spec in raw_facts.items()
        if spec.get("handles")
    }
    defs = head.get("conditions") or {}
    if not isinstance(defs, dict):
        raise PackError(f"{head_path}: conditions must be a mapping")
    subpacks: list[str] = []

    def parser(where: str) -> _CondParser:
        return _CondParser(by_name, where, defs, subpacks)

    scope = TRUE_COND
    if head.get("scope") is not None:
        scope = parser(f"{head_path}: scope").parse(head["scope"])
    shared: dict[str, dict] = {}
    for ef in exception_files(pack_dir):
        doc = _read_yaml(ef) or []
        if isinstance(doc, dict):
            doc = [doc]
        if not isinstance(doc, list):
            raise PackError(f"{ef}: expected a list of exceptions")
        for e in doc:
            if not isinstance(e, dict) or not isinstance(e.get("id"), str) or "use" in e:
                raise PackError(f"{ef}: every shared exception needs a string id (and no 'use')")
            if e["id"] in shared:
                raise PackError(f"{ef}: shared exception {e['id']!r} defined twice")
            shared[e["id"]] = e
    require_approved = head.get("require_approved", True)
    if not isinstance(require_approved, bool):
        raise PackError(f"{head_path}: require_approved must be a boolean")

    rules: list[Rule] = []
    seen: set[str] = set()
    for rf in pack_files(pack_dir)[1:]:
        doc = _read_yaml(rf)
        if doc is None:
            continue
        if isinstance(doc, dict):
            doc = [doc]
        if not isinstance(doc, list):
            raise PackError(f"{rf}: expected a list of rules")
        for raw in doc:
            rules.append(_parse_rule(raw, parser, rf, pack_dir, shared))
            if rules[-1].id in seen:
                raise PackError(f"{rf}: duplicate rule id {rules[-1].id!r}")
            seen.add(rules[-1].id)

    return Pack(
        id=str(head["pack"]),
        version=str(head.get("version", "")),
        title=str(head.get("title", "")),
        facts=facts,
        scope=scope,
        require_approved=require_approved,
        rules=rules,
        digest=pack_digest(pack_dir),
        path=pack_dir,
        by_name=by_name,
        subpacks=subpacks,
        fact_handles=fact_handles,
    )


def _parse_rule(raw: Any, parser: Any, rf: Path, pack_dir: Path, shared: dict[str, dict]) -> Rule:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
        raise PackError(f"{rf}: every rule needs a string id")
    rid = raw["id"]
    where = f"{rf.name}: rule {rid}"
    status = raw.get("status", "draft")
    if status not in RULE_STATUSES:
        raise PackError(f"{where}: status must be one of {RULE_STATUSES}")
    if "violated" not in raw:
        raise PackError(f"{where}: missing 'violated'")
    p = parser(where)
    applies = p.parse(raw["applies"]) if raw.get("applies") is not None else TRUE_COND
    violated = p.parse(raw["violated"])
    excs: list[Exception_] = []
    seen: set[str] = set()
    for e in raw.get("exceptions") or []:
        if isinstance(e, dict) and "use" in e:
            if set(e) != {"use"} or e["use"] not in shared:
                raise PackError(f"{where}: bad shared exception reference {e!r}")
            e = shared[e["use"]]
        if not isinstance(e, dict) or not isinstance(e.get("id"), str):
            raise PackError(f"{where}: every exception needs a string id")
        ew = f"{where}: exception {e['id']}"
        if e["id"] in seen:
            raise PackError(f"{ew}: duplicate exception id")
        seen.add(e["id"])
        st = e.get("status")
        if st not in EXC_STATUSES:
            raise PackError(f"{ew}: status must be one of {EXC_STATUSES}")
        when = parser(ew).parse(e["when"]) if e.get("when") is not None else None
        reason = e.get("reason") or ""
        if not isinstance(reason, str):
            raise PackError(f"{ew}: reason must be a string")
        raw_handles = _str_list(e.get("handles"), f"{ew}: handles")
        excs.append(
            Exception_(
                id=e["id"],
                status=st,
                when=when,
                reason=reason.strip(),
                cites=_str_list(e.get("cites"), f"{ew}: cites"),
                handles=tuple(split_marker(h) for h in raw_handles),
                raw_handles=raw_handles,
            )
        )
    return Rule(
        id=rid,
        title=str(raw.get("title") or ""),
        cites=_str_list(raw.get("cites"), f"{where}: cites"),
        status=status,
        applies=applies,
        violated=violated,
        exceptions=tuple(excs),
        source_file=rf.relative_to(pack_dir).as_posix(),
    )


# --- structural checks mirrored by the generated Lean theorems -------------------------------


def exception_wf(e: Exception_) -> bool:
    return e.when is not None if e.status == "encoded" else bool(e.reason)


def handles_cited(r: Rule) -> list[str]:
    """Handled markers whose provision is not cited by the rule or the exception."""
    bad = []
    for e in r.exceptions:
        for (prov, _m), raw in zip(e.handles, e.raw_handles, strict=True):
            if prov not in r.cites and prov not in e.cites:
                bad.append(f"{r.id}/{e.id}: {raw}")
    return bad


def structural_errors(p: Pack) -> list[str]:
    """Problems that make the pack unsound to export (each is re-proved in Lean)."""
    errs = []
    for r in p.rules:
        if not r.cites:
            errs.append(f"rule {r.id}: cites nothing")
        for e in r.exceptions:
            if not exception_wf(e):
                need = "when" if e.status == "encoded" else "a non-empty reason"
                errs.append(f"rule {r.id}: {e.status} exception {e.id} lacks {need}")
    return errs


# --- literal abstraction (mirrors Lexcore/Lits.lean) used to find lint-theorem candidates -------


def _yes_lits(c: Cond) -> list[tuple]:
    if isinstance(c, CBool):
        return [("bool", c.fact, c.value)]
    if isinstance(c, CEnumIn):
        return [("enumIn", c.fact, c.values)]
    if isinstance(c, CIntIn):
        return [("intIn", c.fact, c.values)]
    if isinstance(c, CCmp):
        lo, hi = {
            "ge": (c.n, None),
            "gt": (c.n + 1, None),
            "le": (None, c.n),
            "lt": (None, c.n - 1),
        }[c.op]
        return [("intRange", c.fact, lo, hi)]
    if isinstance(c, CNot):
        return _no_lits(c.c)
    if isinstance(c, CAll):
        return [lit for x in c.cs for lit in _yes_lits(x)]
    return []


def _no_lits(c: Cond) -> list[tuple]:
    if isinstance(c, CBool):
        return [("bool", c.fact, not c.value)]
    if isinstance(c, CEnumIn):
        return [("enumNotIn", c.fact, c.values)]
    if isinstance(c, CIntIn):
        return [("intNotIn", c.fact, c.values)]
    if isinstance(c, CCmp):
        lo, hi = {
            "ge": (None, c.n - 1),
            "gt": (None, c.n),
            "le": (c.n + 1, None),
            "lt": (c.n, None),
        }[c.op]
        return [("intRange", c.fact, lo, hi)]
    if isinstance(c, CNot):
        return _yes_lits(c.c)
    if isinstance(c, CAny):
        return [lit for x in c.cs for lit in _no_lits(x)]
    return []


def rule_yes_lits(r: Rule) -> list[tuple]:
    out = _yes_lits(r.applies) + _yes_lits(r.violated)
    for e in r.exceptions:
        if e.status in ("encoded", "marked") and e.when is not None:
            out += _no_lits(e.when)
    return out


def _in_range(lo, hi, k) -> bool:
    return (lo is None or lo <= k) and (hi is None or k <= hi)


def _conflict1(a: tuple, b: tuple) -> bool:
    if a[1] != b[1]:
        return False
    ka, kb = a[0], b[0]
    if ka == "bool" and kb == "bool":
        return a[2] != b[2]
    if (ka, kb) in (("enumIn", "enumIn"), ("intIn", "intIn")):
        return all(x not in b[2] for x in a[2])
    if (ka, kb) in (("enumIn", "enumNotIn"), ("intIn", "intNotIn")):
        return all(x in b[2] for x in a[2])
    if ka == "intIn" and kb == "intRange":
        return all(not _in_range(b[2], b[3], x) for x in a[2])
    if ka == "intRange" and kb == "intRange":
        return (a[2] is not None and b[3] is not None and b[3] < a[2]) or (
            b[2] is not None and a[3] is not None and a[3] < b[2]
        )
    return False


def lits_conflict(xs: list[tuple], ys: list[tuple]) -> bool:
    return any(_conflict1(a, b) or _conflict1(b, a) for a in xs for b in ys)


def has_marked(r: Rule) -> bool:
    return any(e.status == "marked" for e in r.exceptions)


def has_pending_marked(r: Rule) -> bool:
    """A marked exception without ``when``: the rule can never fire ``yes``."""
    return any(e.status == "marked" and e.when is None for e in r.exceptions)
