"""Three-valued evaluator with defeasible exceptions and fail-closed pack verdicts.

Semantics (SPEC.md, "Semantics"): for each rule, with ``A`` = applies, ``V`` = violated and
``E_i`` the value of each exception (encoded: its ``when``; marked: ``when AND unknown``, i.e.
no if ``when`` is no, else unknown, and unknown without ``when``; excluded: no)::

    fires = A AND V AND NOT (E_1 OR ... OR E_n)        (strong Kleene)

``fires = yes`` gives a ``violation`` finding, ``unknown`` an ``escalate`` finding, ``no`` none.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher, get_close_matches
from typing import Any

from . import __version__
from .dsl import check_pack_digest
from .model import (
    AllOf,
    AnyOf,
    CiteRef,
    Cmp,
    Condition,
    Eq,
    FactRef,
    FactSpec,
    Finding,
    In,
    Not,
    Pack,
    PackRef,
    Rule,
    Tri,
    Verdict,
)
from .provenance import Signature, pack_digest
from .provenance import decision_id as _decision_id

FactValue = bool | int | str
Facts = Mapping[str, FactValue]
SubVerdicts = Mapping[str, Verdict]


class InputError(ValueError):
    """The facts supplied to :func:`check` do not match the pack's fact schema."""


class PackInvalid(ValueError):
    """The pack has blocking lint errors; it cannot be used to decide anything."""

    def __init__(self, issues: list[Any]):
        self.issues = issues
        lines = "\n".join(f"  {i}" for i in issues)
        super().__init__(f"pack has {len(issues)} blocking lint error(s):\n{lines}")


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------


def _flatten(raw: Mapping[str, Any], out: dict[str, Any], prefix: str = "") -> None:
    for k, v in raw.items():
        if not isinstance(k, str):
            raise InputError(f"fact names must be strings, got {k!r}")
        key = f"{prefix}{k}"
        if isinstance(v, Mapping):
            _flatten(v, out, key + ".")
        else:
            if key in out:
                raise InputError(f"fact {key!r} is given more than once")
            out[key] = v


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate_fact_value(name: str, spec: FactSpec, value: Any) -> None:
    if spec.type == "bool" and not isinstance(value, bool):
        raise InputError(f"fact {name!r} must be a boolean; got {value!r}")
    if spec.type == "int" and not _is_int(value):
        raise InputError(f"fact {name!r} must be an integer; got {value!r}")
    if spec.type == "enum" and value not in (spec.values or []):
        raise InputError(f"fact {name!r} must be one of {spec.values}; got {value!r}")


def _fact_hint(name: str, specs: Mapping[str, FactSpec]) -> str:
    """Suggest only a unique close match. Never rewrite a supplied fact."""
    # Include runners-up just below the minimum score to catch near ties.
    matches = get_close_matches(name, specs, n=2, cutoff=0.75)
    if not matches:
        return ""
    first = SequenceMatcher(None, matches[0], name).ratio()
    if first < 0.8:
        return ""
    if len(matches) == 2 and first <= SequenceMatcher(None, matches[1], name).ratio() + 0.05:
        return ""
    # A changed threshold or explicit negation can reverse the user's meaning.
    markers = r"\d+|(?:^|[._])(?:no|not|non)(?=[._]|$)"
    if re.findall(markers, name) != re.findall(markers, matches[0]):
        return ""
    return f" (did you mean {matches[0]!r}?)"


def normalise_facts(pack: Pack, raw: Mapping[str, Any] | None) -> dict[str, FactValue]:
    """Validate supplied facts against the pack schema.

    Nested mappings are flattened with dots (``{promo: {targets_gb: true}}`` is
    ``promo.targets_gb``). ``null`` means unknown and is dropped, so an explicit null and an
    absent fact are the same input (and give the same decision id). Duplicate or undeclared names
    and ill-typed values are rejected.
    """
    flat: dict[str, Any] = {}
    _flatten(raw or {}, flat)
    out: dict[str, FactValue] = {}
    specs = pack.all_fact_specs()
    for name in sorted(flat):
        value = flat[name]
        spec = specs.get(name)
        if spec is None:
            raise InputError(
                f"fact {name!r} is not declared by pack {pack.pack!r}"
                + (" or the packs it delegates to" if pack.delegates else "")
                + _fact_hint(name, specs)
            )
        if value is None:
            continue
        validate_fact_value(name, spec, value)
        out[name] = value
    return out


# ---------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------


def _same(a: object, b: object) -> bool:
    """Equality that does not conflate bools and integers."""
    return type(a) is type(b) and a == b


def pack_value(cond: PackRef, subs: SubVerdicts | None) -> Tri:
    """``{pack: [id, v]}``: unknown if the sub-pack escalated (or was not run), else whether its
    verdict is ``v``. So an escalated sub-pack is unknown under ``not`` too (fail closed)."""
    got = (subs or {}).get(cond.pack)
    if got is None or got is Verdict.ESCALATE:
        return Tri.UNKNOWN
    return Tri.of(got.value == cond.verdict)


def eval_condition(cond: Condition, facts: Facts, subs: SubVerdicts | None = None) -> Tri:
    """Evaluate a condition under strong Kleene logic; an absent fact is unknown. ``subs`` are
    the verdicts of delegated packs on the same input."""
    if isinstance(cond, PackRef):
        return pack_value(cond, subs)
    if isinstance(cond, FactRef):
        if cond.fact not in facts:
            return Tri.UNKNOWN
        v = facts[cond.fact]
        if not isinstance(v, bool):
            raise TypeError(f"fact {cond.fact!r} used as a condition but is not bool: {v!r}")
        return Tri.of(v)
    if isinstance(cond, Not):
        return ~eval_condition(cond.cond, facts, subs)
    if isinstance(cond, AllOf):
        return Tri.all_of(eval_condition(c, facts, subs) for c in cond.conds)
    if isinstance(cond, AnyOf):
        return Tri.any_of(eval_condition(c, facts, subs) for c in cond.conds)
    if isinstance(cond, Eq):
        if cond.fact not in facts:
            return Tri.UNKNOWN
        return Tri.of(_same(facts[cond.fact], cond.value))
    if isinstance(cond, In):
        if cond.fact not in facts:
            return Tri.UNKNOWN
        v = facts[cond.fact]
        return Tri.of(any(_same(v, x) for x in cond.values))
    if isinstance(cond, Cmp):
        if cond.fact not in facts:
            return Tri.UNKNOWN
        v = facts[cond.fact]
        if not _is_int(v):
            raise TypeError(f"fact {cond.fact!r} compared numerically but is not an integer: {v!r}")
        res = {
            "ge": v >= cond.value,
            "gt": v > cond.value,
            "le": v <= cond.value,
            "lt": v < cond.value,
        }[cond.op]
        return Tri.of(res)
    raise TypeError(f"not a condition: {cond!r}")


def unknown_causes(cond: Condition, facts: Facts, subs: SubVerdicts | None = None) -> set[str]:
    """Facts responsible for ``cond`` being unknown: descend only into unknown sub-conditions,
    so a fact that cannot change the outcome is not listed. An escalated delegated pack is
    listed as ``pack:<id>``."""
    if eval_condition(cond, facts, subs) is not Tri.UNKNOWN:
        return set()
    if isinstance(cond, PackRef):
        return {f"pack:{cond.pack}"}
    if isinstance(cond, (FactRef, Eq, In, Cmp)):
        return {cond.fact}
    if isinstance(cond, Not):
        return unknown_causes(cond.cond, facts, subs)
    if isinstance(cond, (AllOf, AnyOf)):
        out: set[str] = set()
        for c in cond.conds:
            out |= unknown_causes(c, facts, subs)
        return out
    raise TypeError(f"not a condition: {cond!r}")


def _split_causes(causes: set[str]) -> tuple[set[str], set[str]]:
    packs = {c[5:] for c in causes if c.startswith("pack:")}
    return {c for c in causes if not c.startswith("pack:")}, packs


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------


@dataclass
class RuleResult:
    rule: str
    applies: Tri
    violated: Tri
    exceptions: dict[str, Tri]
    defeated: Tri  # E_1 OR ... OR E_n
    fires: Tri
    unknown_facts: list[str] = field(default_factory=list)
    marked_exceptions: list[str] = field(default_factory=list)
    escalated_packs: list[str] = field(default_factory=list)


def exception_value(ex: Any, facts: Facts, subs: SubVerdicts | None = None) -> Tri:
    """encoded: ``when``; marked: ``when AND unknown`` (no if ``when`` is no, else unknown;
    unknown without ``when``); excluded: no."""
    if ex.status == "encoded":
        if ex.when is None:  # lint L4; never let a malformed exception defeat a rule
            return Tri.UNKNOWN
        return eval_condition(ex.when, facts, subs)
    if ex.status == "marked":
        if ex.when is None:
            return Tri.UNKNOWN
        return eval_condition(ex.when, facts, subs) & Tri.UNKNOWN
    if ex.status == "excluded":
        return Tri.NO
    raise ValueError(f"unknown exception status {ex.status!r}")


def evaluate_rule(rule: Rule, facts: Facts, subs: SubVerdicts | None = None) -> RuleResult:
    a = eval_condition(rule.applies, facts, subs)
    v = eval_condition(rule.violated, facts, subs)
    ex_vals = {ex.id: exception_value(ex, facts, subs) for ex in rule.exceptions}
    defeated = Tri.any_of(ex_vals.values())
    fires = a & v & ~defeated
    causes: set[str] = set()
    marked: list[str] = []
    if fires is Tri.UNKNOWN:
        if a is Tri.UNKNOWN:
            causes |= unknown_causes(rule.applies, facts, subs)
        if v is Tri.UNKNOWN:
            causes |= unknown_causes(rule.violated, facts, subs)
        if defeated is Tri.UNKNOWN:
            for ex in rule.exceptions:
                if ex_vals[ex.id] is not Tri.UNKNOWN:
                    continue
                if ex.status == "marked":
                    marked.append(ex.id)
                if ex.when is not None:  # for marked: these facts could rule it out
                    causes |= unknown_causes(ex.when, facts, subs)
    unknown, packs = _split_causes(causes)
    return RuleResult(
        rule=rule.id,
        applies=a,
        violated=v,
        exceptions=ex_vals,
        defeated=defeated,
        fires=fires,
        unknown_facts=sorted(unknown),
        marked_exceptions=marked,
        escalated_packs=sorted(packs),
    )


def stale_cites(pack: Pack, rule: Rule) -> list[str]:
    """Citations whose recorded review hash is missing or differs from the corpus."""
    corpus = pack.corpus_index
    out = []
    for c in rule.all_cites():
        current = corpus.sha256_of(c) if corpus is not None else None
        recorded = rule.cited_sha256.get(c)
        if current is None or recorded != current:
            out.append(c)
    return out


def effective_status(pack: Pack, rule: Rule) -> str:
    """A reviewed/approved rule whose cited text changed (or was never pinned) drops to draft."""
    if rule.status == "draft":
        return "draft"
    return "draft" if stale_cites(pack, rule) else rule.status


def effective_statuses(pack: Pack) -> dict[str, str]:
    """Rule id -> effective status for ``pack`` and, transitively, the packs it delegates to
    (rule ids are global, so one map serves the whole delegation tree)."""
    out: dict[str, str] = {}
    seen: set[str] = set()

    def walk(p: Pack) -> None:
        if p.pack in seen:
            return
        seen.add(p.pack)
        for r in p.rules:
            out.setdefault(r.id, effective_status(p, r))
        for sub in p.delegates.values():
            if sub is not None:
                walk(sub)

    walk(pack)
    return out


# ---------------------------------------------------------------------------
# Decisions
# ---------------------------------------------------------------------------


@dataclass
class Decision:
    pack: str
    pack_version: str
    pack_digest: str
    rule_ids_evaluated: list[str]
    inputs: dict[str, FactValue]
    require_approved: bool
    scope: Tri
    scope_unknown_facts: list[str]
    verdict: Verdict
    findings: list[Finding]
    unapproved_rules: list[str]
    reasons: list[str]
    engine_version: str
    decided_at: str
    decision_id: str = ""
    # Decisions of the delegated packs on the same input, by pack id (SPEC "Delegation").
    sub_decisions: dict[str, Decision] = field(default_factory=dict)

    def is_compliant(self) -> bool:
        """True only for ``compliant``. ``not_applicable`` is *not* compliant."""
        return self.verdict is Verdict.COMPLIANT

    def is_not_applicable(self) -> bool:
        return self.verdict is Verdict.NOT_APPLICABLE

    def to_record(self) -> dict[str, Any]:
        rec: dict[str, Any] = {
            "pack": self.pack,
            "pack_version": self.pack_version,
            "pack_digest": self.pack_digest,
            "rule_ids_evaluated": list(self.rule_ids_evaluated),
            "inputs": dict(self.inputs),
            "require_approved": self.require_approved,
            "scope": str(self.scope),
            "scope_unknown_facts": list(self.scope_unknown_facts),
            "verdict": self.verdict.value,
            "findings": [f.model_dump(mode="json") for f in self.findings],
            "unapproved_rules": list(self.unapproved_rules),
            "reasons": list(self.reasons),
            "sub_decisions": {
                k: {
                    "pack": d.pack,
                    "pack_version": d.pack_version,
                    "pack_digest": d.pack_digest,
                    "verdict": d.verdict.value,
                    "decision_id": d.decision_id,
                }
                for k, d in sorted(self.sub_decisions.items())
            },
            "engine_version": self.engine_version,
            "decided_at": self.decided_at,
        }
        rec["decision_id"] = self.decision_id or _decision_id(rec)
        return rec

    def sign(self, private_key_hex: str) -> Signature:
        """Sign ``self.to_record()`` with a raw-hex Ed25519 private key (see
        :mod:`carveout.provenance`): an opt-in, offline way to bind this decision to a key its
        holder controls. Needs the ``sign`` extra. A verifier checks it against the signer's
        public key, which they must already trust (``verify_signature(record, sig, public_key)``
        or ``carveout verify RECORD SIG --public-key PUB``); the key embedded in the returned
        :class:`~carveout.provenance.Signature` is informational only."""
        from .provenance import sign_record

        return sign_record(self.to_record(), private_key_hex)


def _cached_digest(pack: Pack) -> str:
    if pack._digest_cache is None:
        pack._digest_cache = pack_digest(pack)
    return pack._digest_cache


def _cites(pack: Pack, rule: Rule) -> list[CiteRef]:
    corpus = pack.corpus_index
    return [
        CiteRef(id=c, sha256=corpus.sha256_of(c) if corpus is not None else None)
        for c in rule.cites
    ]


def check(
    pack: Pack,
    facts: Mapping[str, Any] | None,
    *,
    require_approved: bool = True,
    decided_at: str | None = None,
    validate: bool = True,
    expect_digest: str | None = None,
) -> Decision:
    """Decide a proposed action against a pack. Returns exactly one verdict.

    Fail-closed: unknown facts, marked exceptions, digest mismatches (when
    ``expect_digest`` is given), and (when ``require_approved``) any applicable
    rule that is not approved can never yield ``compliant``.
    """
    if expect_digest is not None:
        check_pack_digest(pack, expect_digest, computed=_cached_digest(pack))
    if validate:
        from .lint import blocking_issues  # local import: lint depends on engine

        issues = blocking_issues(pack)
        if issues:
            raise PackInvalid(issues)
    inputs = normalise_facts(pack, facts)
    when = decided_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Delegated packs run first, on the same input (restricted to the facts each declares).
    sub_decisions: dict[str, Decision] = {}
    for pid in pack.referenced_packs():
        sub = pack.delegates.get(pid)
        if sub is None:  # lint L2 (blocking); fail closed if validation was skipped
            continue
        sub_specs = sub.all_fact_specs()
        sub_decisions[pid] = check(
            sub,
            {k: v for k, v in inputs.items() if k in sub_specs},
            require_approved=require_approved,
            decided_at=when,
            validate=False,
        )
    subs = {k: d.verdict for k, d in sub_decisions.items()}
    scope = eval_condition(pack.scope, inputs, subs) if pack.scope is not None else Tri.YES
    findings: list[Finding] = []
    reasons: list[str] = []
    unapproved: list[str] = []
    evaluated: list[str] = []
    scope_unknown: list[str] = []

    if scope is Tri.NO:
        verdict = Verdict.NOT_APPLICABLE
        reasons.append("pack scope is not met: the pack says nothing about this action")
    elif scope is Tri.UNKNOWN:
        verdict = Verdict.ESCALATE
        scope_unknown = sorted(unknown_causes(pack.scope, inputs, subs)) if pack.scope else []
        reasons.append("scope unknown: missing " + ", ".join(scope_unknown))
    else:
        counted: dict[str, bool] = {}
        for rule in pack.rules:
            evaluated.append(rule.id)
            status = effective_status(pack, rule)
            counts = status == "approved" or not require_approved
            counted[rule.id] = counts
            res = evaluate_rule(rule, inputs, subs)
            if res.fires is not Tri.NO:
                kind = "violation" if res.fires is Tri.YES else "escalate"
                findings.append(
                    Finding(
                        rule=rule.id,
                        kind=kind,
                        cites=_cites(pack, rule),
                        unknown_facts=res.unknown_facts,
                        marked_exceptions=res.marked_exceptions,
                        escalated_packs=res.escalated_packs,
                        rule_status=status,  # type: ignore[arg-type]
                    )
                )
            if require_approved and status != "approved" and res.applies is not Tri.NO:
                unapproved.append(rule.id)

        if any(f.kind == "violation" and counted[f.rule] for f in findings):
            verdict = Verdict.VIOLATION
        elif findings or unapproved:
            verdict = Verdict.ESCALATE
        else:
            verdict = Verdict.COMPLIANT

        for f in findings:
            if f.kind == "violation":
                tail = "" if counted[f.rule] else f" (rule is {f.rule_status}, not approved)"
                reasons.append(f"{f.rule}: violation{tail}")
            else:
                bits = []
                if f.unknown_facts:
                    bits.append("unknown facts " + ", ".join(f.unknown_facts))
                if f.marked_exceptions:
                    bits.append("unencoded exceptions " + ", ".join(f.marked_exceptions))
                if f.escalated_packs:
                    bits.append("delegated packs escalated " + ", ".join(f.escalated_packs))
                reasons.append(f"{f.rule}: escalate ({'; '.join(bits)})")
        for rid in unapproved:
            if rid not in {f.rule for f in findings}:
                reasons.append(f"{rid}: applicable rule is not approved")

    d = Decision(
        pack=pack.pack,
        pack_version=pack.version,
        pack_digest=_cached_digest(pack),
        rule_ids_evaluated=evaluated,
        inputs=inputs,
        require_approved=require_approved,
        scope=scope,
        scope_unknown_facts=scope_unknown,
        verdict=verdict,
        findings=findings,
        unapproved_rules=unapproved,
        reasons=reasons,
        engine_version=__version__,
        decided_at=when,
        sub_decisions=sub_decisions,
    )
    d.decision_id = _decision_id(d.to_record())
    return d
