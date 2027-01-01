"""Core data model: three-valued truth, conditions, rules, packs, findings and verdicts.

Everything here is pure data. Evaluation lives in :mod:`carveout.engine`, loading in
:mod:`carveout.dsl`, corpus access in :mod:`carveout.corpus`.
"""

from __future__ import annotations

import enum
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator

from .provenance import digest

# ---------------------------------------------------------------------------
# Three-valued (Kleene) truth
# ---------------------------------------------------------------------------


class Tri(enum.Enum):
    """Strong Kleene truth value. Ordered NO < UNKNOWN < YES.

    ``and`` is the minimum, ``or`` the maximum, ``not`` swaps YES and NO and fixes UNKNOWN.
    A ``Tri`` has no Python truth value on purpose: ``if tri:`` raises, so an UNKNOWN can never
    be silently read as true or false.
    """

    NO = 0
    UNKNOWN = 1
    YES = 2

    def __and__(self, other: Tri) -> Tri:
        return Tri(min(self.value, other.value))

    def __or__(self, other: Tri) -> Tri:
        return Tri(max(self.value, other.value))

    def __invert__(self) -> Tri:
        return Tri(2 - self.value)

    def __bool__(self) -> bool:
        raise TypeError("Tri has no truth value; compare explicitly with Tri.YES / Tri.NO")

    @classmethod
    def of(cls, value: bool | None) -> Tri:
        if value is None:
            return cls.UNKNOWN
        return cls.YES if value else cls.NO

    @classmethod
    def all_of(cls, values: Iterable[Tri]) -> Tri:
        out = cls.YES
        for v in values:
            out = out & v
        return out

    @classmethod
    def any_of(cls, values: Iterable[Tri]) -> Tri:
        out = cls.NO
        for v in values:
            out = out | v
        return out

    def __str__(self) -> str:
        return self.name.lower()


# ---------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------

CMP_OPS = ("ge", "gt", "le", "lt")


class ConditionError(ValueError):
    """A condition does not match the grammar."""


@dataclass(frozen=True)
class Condition:
    """Base class of the condition AST."""

    def facts(self) -> set[str]:
        raise NotImplementedError

    def packs(self) -> set[str]:
        """Ids of the packs this condition delegates to (``{pack: [id, verdict]}``)."""
        return set()

    def to_raw(self) -> Any:
        raise NotImplementedError

    def render(self) -> str:
        raise NotImplementedError


@dataclass(frozen=True)
class FactRef(Condition):
    """A boolean fact used directly as a condition."""

    fact: str

    def facts(self) -> set[str]:
        return {self.fact}

    def to_raw(self) -> Any:
        return self.fact

    def render(self) -> str:
        return self.fact


@dataclass(frozen=True)
class Not(Condition):
    cond: Condition

    def facts(self) -> set[str]:
        return self.cond.facts()

    def packs(self) -> set[str]:
        return self.cond.packs()

    def to_raw(self) -> Any:
        return {"not": self.cond.to_raw()}

    def render(self) -> str:
        return f"NOT {_paren(self.cond)}"


@dataclass(frozen=True)
class AllOf(Condition):
    conds: tuple[Condition, ...]

    def facts(self) -> set[str]:
        return set().union(*(c.facts() for c in self.conds)) if self.conds else set()

    def packs(self) -> set[str]:
        return set().union(*(c.packs() for c in self.conds)) if self.conds else set()

    def to_raw(self) -> Any:
        return {"all": [c.to_raw() for c in self.conds]}

    def render(self) -> str:
        if not self.conds:
            return "TRUE"
        return " AND ".join(_paren(c) for c in self.conds)


@dataclass(frozen=True)
class AnyOf(Condition):
    conds: tuple[Condition, ...]

    def facts(self) -> set[str]:
        return set().union(*(c.facts() for c in self.conds)) if self.conds else set()

    def packs(self) -> set[str]:
        return set().union(*(c.packs() for c in self.conds)) if self.conds else set()

    def to_raw(self) -> Any:
        return {"any": [c.to_raw() for c in self.conds]}

    def render(self) -> str:
        if not self.conds:
            return "FALSE"
        return " OR ".join(_paren(c) for c in self.conds)


@dataclass(frozen=True)
class Eq(Condition):
    fact: str
    value: bool | int | str

    def facts(self) -> set[str]:
        return {self.fact}

    def to_raw(self) -> Any:
        return {"eq": [self.fact, self.value]}

    def render(self) -> str:
        return f"{self.fact} = {_lit(self.value)}"


@dataclass(frozen=True)
class In(Condition):
    fact: str
    values: tuple[bool | int | str, ...]

    def facts(self) -> set[str]:
        return {self.fact}

    def to_raw(self) -> Any:
        return {"in": [self.fact, list(self.values)]}

    def render(self) -> str:
        return f"{self.fact} IN {{{', '.join(_lit(v) for v in self.values)}}}"


@dataclass(frozen=True)
class Cmp(Condition):
    op: Literal["ge", "gt", "le", "lt"]
    fact: str
    value: int

    def facts(self) -> set[str]:
        return {self.fact}

    def to_raw(self) -> Any:
        return {self.op: [self.fact, self.value]}

    def render(self) -> str:
        sym = {"ge": ">=", "gt": ">", "le": "<=", "lt": "<"}[self.op]
        return f"{self.fact} {sym} {self.value}"


VERDICT_NAMES = ("compliant", "violation", "escalate", "not_applicable")


@dataclass(frozen=True)
class PackRef(Condition):
    """Delegation: ``{pack: [pack_id, verdict]}``, the verdict of another pack on the same input.

    Value (SPEC.md, "Delegation"): ``unknown`` if the sub-pack escalates (whatever ``verdict``
    is), else ``yes`` if the sub-verdict equals ``verdict`` and ``no`` otherwise."""

    pack: str
    verdict: str

    def facts(self) -> set[str]:
        return set()

    def packs(self) -> set[str]:
        return {self.pack}

    def to_raw(self) -> Any:
        return {"pack": [self.pack, self.verdict]}

    def render(self) -> str:
        return f"verdict({self.pack}) = {self.verdict}"


def _lit(v: object) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _paren(c: Condition) -> str:
    s = c.render()
    return f"({s})" if isinstance(c, (AllOf, AnyOf)) and len(c.conds) > 1 else s


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def parse_condition(raw: Any) -> Condition:
    """Parse the YAML condition grammar into an AST.

    Grammar: a fact name (bool), ``{not: C}``, ``{all: [C...]}``, ``{any: [C...]}``,
    ``{eq: [fact, value]}``, ``{in: [fact, [values]]}``, ``{ge|gt|le|lt: [fact, int]}``,
    ``{pack: [pack_id, verdict]}``.
    """
    if isinstance(raw, Condition):
        return raw
    if isinstance(raw, str):
        if not raw.strip():
            raise ConditionError("empty fact name")
        return FactRef(raw)
    if not isinstance(raw, dict) or len(raw) != 1:
        raise ConditionError(f"condition must be a fact name or a single-key mapping, got {raw!r}")
    ((op, arg),) = raw.items()
    if op == "not":
        return Not(parse_condition(arg))
    if op in ("all", "any"):
        if not isinstance(arg, list):
            raise ConditionError(f"{op}: expects a list of conditions, got {arg!r}")
        conds = tuple(parse_condition(a) for a in arg)
        return AllOf(conds) if op == "all" else AnyOf(conds)
    if op == "pack":
        if (
            not isinstance(arg, list)
            or len(arg) != 2
            or not all(isinstance(x, str) and x for x in arg)
        ):
            raise ConditionError(f"pack: expects [pack_id, verdict], got {arg!r}")
        if arg[1] not in VERDICT_NAMES:
            raise ConditionError(
                f"pack: verdict must be one of {list(VERDICT_NAMES)}, got {arg[1]!r}"
            )
        return PackRef(arg[0], arg[1])
    if op in ("eq", "in", *CMP_OPS):
        if not isinstance(arg, list) or len(arg) != 2 or not isinstance(arg[0], str):
            raise ConditionError(f"{op}: expects [fact, value], got {arg!r}")
        fact, value = arg
        if op == "eq":
            if not isinstance(value, (bool, int, str)):
                raise ConditionError(f"eq: value must be a bool, integer or string, got {value!r}")
            return Eq(fact, value)
        if op == "in":
            if not isinstance(value, list) or not value:
                raise ConditionError(f"in: expects [fact, [values...]], got {arg!r}")
            for v in value:
                if not isinstance(v, (bool, int, str)):
                    raise ConditionError(f"in: values must be scalars, got {v!r}")
            return In(fact, tuple(value))
        if not _is_int(value):
            raise ConditionError(
                f"{op}: numeric comparisons take integers only (money in minor units), "
                f"got {value!r}"
            )
        return Cmp(op, fact, value)  # type: ignore[arg-type]
    raise ConditionError(f"unknown condition operator {op!r}")


# ---------------------------------------------------------------------------
# Pack, rules, scenarios
# ---------------------------------------------------------------------------

_STRICT = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class FactSpec(BaseModel):
    model_config = _STRICT

    type: Literal["bool", "enum", "int"]
    values: list[str] | None = None
    doc: str | None = None
    # Definitional carve-outs: provisions that define how this fact is to be answered, and the
    # exception markers in them that the definition (``doc``) accounts for (SPEC "Facts").
    cites: list[str] = Field(default_factory=list)
    handles: list[str] = Field(default_factory=list)

    @field_validator("values")
    @classmethod
    def _values_are_strings(cls, v: list[str] | None) -> list[str] | None:
        if v is not None and len(set(v)) != len(v):
            raise ValueError("enum values must be unique")
        return v

    def model_post_init(self, __context: Any) -> None:
        if self.type == "enum" and not self.values:
            raise ValueError("enum facts need a non-empty 'values' list")
        if self.type != "enum" and self.values is not None:
            raise ValueError(f"'values' is only allowed on enum facts, not {self.type}")


class ScopeHandle(BaseModel):
    """How the pack ``scope`` accounts for an exception marker in a ``scope_cites`` provision:
    ``encoded`` (the scope condition encodes the carve-out; ``reason`` says where) or
    ``excluded`` (deliberately not encoded; ``reason`` says why)."""

    model_config = _STRICT

    id: str
    handles: list[str] = Field(min_length=1)
    status: Literal["encoded", "excluded"]
    reason: str | None = None


class Review(BaseModel):
    model_config = _STRICT

    by: str | None = None
    at: str | None = None
    notes: str | None = None

    @field_validator("at", mode="before")
    @classmethod
    def _date_to_str(cls, v: Any) -> Any:
        return None if v is None else str(v)


ExceptionStatus = Literal["encoded", "marked", "excluded"]
RuleStatus = Literal["draft", "reviewed", "approved"]


def _cond_or_none(v: Any) -> Condition | None:
    if v is None:
        return None
    try:
        return parse_condition(v)
    except ConditionError as e:
        raise ValueError(str(e)) from e


class RuleException(BaseModel):
    """A defeasible exception (carve-out) to a rule."""

    model_config = _STRICT

    id: str
    cites: list[str] = Field(default_factory=list)
    handles: list[str] = Field(default_factory=list)
    status: ExceptionStatus
    when: Condition | None = None
    reason: str | None = None

    _shared: str | None = PrivateAttr(default=None)
    _shared_file: str | None = PrivateAttr(default=None)

    @field_validator("when", mode="before")
    @classmethod
    def _parse_when(cls, v: Any) -> Condition | None:
        return _cond_or_none(v)

    @property
    def shared(self) -> str | None:
        """Id of the pack-level shared exception this entry was included from (``use:``)."""
        return self._shared


class Rule(BaseModel):
    model_config = _STRICT

    id: str
    title: str
    cites: list[str] = Field(min_length=1)
    status: RuleStatus = "draft"
    review: Review = Field(default_factory=Review)
    applies: Condition
    violated: Condition
    exceptions: list[RuleException] = Field(default_factory=list)
    cited_sha256: dict[str, str] = Field(default_factory=dict)
    notes: str | None = None

    _source_file: str | None = PrivateAttr(default=None)

    @field_validator("applies", "violated", mode="before")
    @classmethod
    def _parse_cond(cls, v: Any) -> Condition:
        if v is None:
            raise ValueError("condition is required")
        return _cond_or_none(v)  # type: ignore[return-value]

    @property
    def source_file(self) -> str | None:
        return self._source_file

    def all_cites(self) -> list[str]:
        out = list(self.cites)
        for ex in self.exceptions:
            out.extend(c for c in ex.cites if c not in out)
        return out

    def conditions(self) -> list[Condition]:
        """applies, violated and every exception's ``when``."""
        return [self.applies, self.violated, *(ex.when for ex in self.exceptions if ex.when)]

    def facts(self) -> set[str]:
        return set().union(*(c.facts() for c in self.conditions()))

    def packs(self) -> set[str]:
        """Packs this rule delegates to."""
        return set().union(*(c.packs() for c in self.conditions()))

    def to_raw(self) -> dict[str, Any]:
        """JSON-able form, used for digests and explanations."""
        d = self.model_dump(mode="python", exclude={"applies", "violated", "exceptions"})
        d["applies"] = self.applies.to_raw()
        d["violated"] = self.violated.to_raw()
        d["exceptions"] = [
            {
                **ex.model_dump(exclude={"when"}),
                "when": ex.when.to_raw() if ex.when else None,
                **({"use": ex.shared} if ex.shared else {}),
            }
            for ex in self.exceptions
        ]
        return d


FindingKind = Literal["violation", "escalate"]


class ScenarioExpect(BaseModel):
    model_config = _STRICT

    verdict: Literal["compliant", "violation", "escalate", "not_applicable"]
    findings: dict[str, FindingKind] = Field(default_factory=dict)


class Scenario(BaseModel):
    model_config = _STRICT

    name: str
    description: str | None = None
    require_approved: bool = True
    facts: dict[str, Any] = Field(default_factory=dict)
    expect: ScenarioExpect

    _source_file: str | None = PrivateAttr(default=None)

    @property
    def source_file(self) -> str | None:
        return self._source_file


class Pack(BaseModel):
    """A rule pack: header (pack.yaml) plus rules and scenarios.

    The corpus the pack cites is attached after loading (see :func:`carveout.dsl.load_pack`).
    """

    model_config = _STRICT

    pack: str
    version: str
    title: str
    description: str | None = None
    jurisdictions: list[str] = Field(default_factory=list)
    corpus: list[str] = Field(default_factory=list)
    corpus_roots: list[str] = Field(default_factory=list)
    facts: dict[str, FactSpec] = Field(default_factory=dict)
    scope: Condition | None = None
    scope_cites: list[str] = Field(default_factory=list)
    scope_handles: list[ScopeHandle] = Field(default_factory=list)
    # Named reusable conditions, used as {ref: name}; expanded when the pack is loaded.
    conditions: dict[str, Any] = Field(default_factory=dict)
    rules: list[Rule] = Field(default_factory=list)
    scenarios: list[Scenario] = Field(default_factory=list)

    _corpus: Any = PrivateAttr(default=None)
    _path: str | None = PrivateAttr(default=None)
    _header_file: str | None = PrivateAttr(default=None)
    _blocking_cache: Any = PrivateAttr(default=None)
    _digest_cache: Any = PrivateAttr(default=None)
    # Pack-level shared exception definitions (exceptions/*.yaml), by id.
    _shared_exceptions: dict[str, RuleException] = PrivateAttr(default_factory=dict)
    # Delegated packs ({pack: [id, verdict]}), by id; None if it could not be loaded.
    _delegates: dict[str, Any] = PrivateAttr(default_factory=dict)
    _delegation_errors: list[str] = PrivateAttr(default_factory=list)

    def invalidate_caches(self) -> None:
        """Call after mutating a loaded pack (rules, facts or corpus)."""
        self._blocking_cache = None
        self._digest_cache = None

    @field_validator("scope", mode="before")
    @classmethod
    def _parse_scope(cls, v: Any) -> Condition | None:
        return _cond_or_none(v)

    @property
    def path(self) -> str | None:
        return self._path

    @property
    def header_file(self) -> str | None:
        return self._header_file

    @property
    def corpus_index(self) -> Any:
        """The loaded :class:`carveout.corpus.Corpus` (``None`` if not attached)."""
        return self._corpus

    @property
    def shared_exceptions(self) -> dict[str, RuleException]:
        return self._shared_exceptions

    @property
    def delegates(self) -> dict[str, Any]:
        """Packs referenced by ``{pack: [id, verdict]}`` conditions (``Pack`` or ``None``)."""
        return self._delegates

    def referenced_packs(self) -> list[str]:
        """Pack ids this pack delegates to directly (scope and rules), sorted."""
        out: set[str] = self.scope.packs() if self.scope is not None else set()
        for r in self.rules:
            out |= r.packs()
        return sorted(out)

    def all_fact_specs(self) -> dict[str, FactSpec]:
        """Facts accepted as input: this pack's, then those of every (transitively) delegated
        pack. The first declaration wins; lint L2 rejects conflicting declarations."""
        return {name: spec for name, (_, spec) in self.fact_sources().items()}

    def fact_sources(self) -> dict[str, tuple[str, FactSpec]]:
        """Map each accepted fact to its first declaring pack and specification."""
        out: dict[str, tuple[str, FactSpec]] = {}
        seen: set[int] = set()

        def walk(p: Pack) -> None:
            if id(p) in seen:
                return
            seen.add(id(p))
            for k, v in p.facts.items():
                out.setdefault(k, (p.pack, v))
            for sub in p.delegates.values():
                if sub is not None:
                    walk(sub)

        walk(self)
        return out

    def rule(self, rule_id: str) -> Rule:
        for r in self.rules:
            if r.id == rule_id:
                return r
        raise KeyError(f"rule {rule_id!r} not in pack {self.pack!r}")

    def header_raw(self) -> dict[str, Any]:
        d = self.model_dump(mode="python", exclude={"rules", "scenarios", "scope", "corpus_roots"})
        d["scope"] = self.scope.to_raw() if self.scope else None
        return d


# ---------------------------------------------------------------------------
# Findings, verdicts, decisions
# ---------------------------------------------------------------------------


class Verdict(enum.Enum):
    """Pack-level answer.

    ``NOT_APPLICABLE`` is distinct from ``COMPLIANT``: it means the pack's scope is definitely not
    met, so the pack says nothing about the action. A ``Verdict`` has no truth value (``if v:``
    raises) and is not a ``str``, so ``verdict == "compliant"`` is always False; use
    :meth:`Decision.is_compliant`.
    """

    COMPLIANT = "compliant"
    VIOLATION = "violation"
    ESCALATE = "escalate"
    NOT_APPLICABLE = "not_applicable"

    def __bool__(self) -> bool:
        raise TypeError("Verdict has no truth value; use Decision.is_compliant()")

    def __str__(self) -> str:
        return self.value


class CiteRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    sha256: str | None


class EvidenceSpan(BaseModel):
    """A span of a recorded artefact (e.g. seconds of a recorded call) a fact was read from."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    start: float
    end: float

    @field_validator("end")
    @classmethod
    def _end_not_before_start(cls, v: float, info: Any) -> float:
        start = info.data.get("start")
        if start is not None and v < start:
            raise ValueError(f"span end {v} is before its start {start}")
        return v


class EvidenceRef(BaseModel):
    """One source a fact was read from: a ``system`` and a reference within it (``ref``),
    optionally narrowed to a ``span`` and pinned by the ``sha256`` of the source artefact.

    Entries are closed-world: a key that is not ``system``, ``ref``, ``span`` or ``sha256`` is an
    error, so a typo cannot pass silently."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    system: str = Field(min_length=1)
    ref: str = Field(min_length=1)
    span: EvidenceSpan | None = None
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: str
    kind: FindingKind
    cites: list[CiteRef]
    unknown_facts: list[str] = Field(default_factory=list)
    marked_exceptions: list[str] = Field(default_factory=list)
    escalated_packs: list[str] = Field(default_factory=list)
    rule_status: RuleStatus = "draft"
    # Source references for the facts this finding's rule used. None (and omitted from the
    # record) when no evidence was supplied, so records stay byte-for-byte as they were.
    evidence: list[EvidenceRef] | None = None


# ---------------------------------------------------------------------------
# Deployer approval overlay (SPEC.md, "Approval overlay")
# ---------------------------------------------------------------------------

APPROVALS_SCHEMA = "carveout-approvals/1"
_SHA256_HEX = r"^[0-9a-f]{64}$"


class ApprovalsError(ValueError):
    """An approval overlay cannot be read, or does not belong to the pack it was given with."""


class Approval(BaseModel):
    """One deployer approval: rule ``rule`` was reviewed against the cited text whose hashes are
    ``cited_sha256`` (one entry per provision in ``rule.all_cites()``)."""

    model_config = _STRICT

    rule: str = Field(min_length=1)
    cited_sha256: dict[str, str] = Field(min_length=1)
    by: str = Field(min_length=1)
    at: str = Field(min_length=1)
    notes: str | None = None

    @field_validator("at", mode="before")
    @classmethod
    def _date_to_str(cls, v: Any) -> Any:
        return None if v is None else str(v)


class ApprovalOverlay(BaseModel):
    """A deployer's approvals for one pack, kept outside the pack so the pack (and its
    ``pack_digest``) never changes. It applies only to the pack named ``pack`` whose digest is
    ``pack_digest``. ``sha256`` identifies the overlay in decision records: the sha256 of the
    file's bytes when it was read with :func:`carveout.load_approvals` (so ``sha256sum FILE``
    matches), otherwise the sha256 of the canonical JSON of its fields."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_: Literal["carveout-approvals/1"] = Field(alias="schema")
    pack: str = Field(min_length=1)
    pack_digest: str = Field(pattern=_SHA256_HEX)
    approvals: list[Approval] = Field(min_length=1)

    _sha256: str | None = PrivateAttr(default=None)

    @field_validator("approvals")
    @classmethod
    def _unique_rules(cls, v: list[Approval]) -> list[Approval]:
        seen: set[str] = set()
        for a in v:
            if a.rule in seen:
                raise ValueError(f"rule {a.rule!r} is approved more than once")
            seen.add(a.rule)
        return v

    @property
    def sha256(self) -> str:
        if self._sha256 is None:
            self._sha256 = digest(self.model_dump(mode="json", by_alias=True))
        return self._sha256

    def entry(self, rule_id: str) -> Approval | None:
        return next((a for a in self.approvals if a.rule == rule_id), None)
