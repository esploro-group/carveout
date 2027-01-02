"""The public Python API, re-exported from :mod:`carveout` (see ``carveout.__all__``).

    import carveout

    pack = carveout.load_pack("us-rule-144")             # a pack id or a pack directory
    decision = carveout.check(pack, {"seller.affiliate": False, ...})
    decision.is_compliant()                              # True only for "compliant"
    decision.verdict                                     # carveout.Verdict
    decision.findings                                    # each with .rule, .kind, .cites
    decision.decision_id                                 # sha256 of the canonical record
    record = decision.to_record()                        # JSON-ready dict, for audit storage
    carveout.verify_record(record)                       # the record hashes to its decision_id
    overlay = carveout.load_approvals("approvals.yaml")  # deployer approvals, outside the pack
    carveout.check(pack, facts, approvals=overlay)       # its rules count as approved
    carveout.certify(pack, facts)                        # Lean 4 kernel check (needs Lean)

Everything else in the package is internal and may change between versions.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .dsl import load_approvals as load_approvals
from .dsl import load_pack as _load_pack_dir
from .dsl import resolve_pack
from .engine import (
    Decision,
    PackInvalid,
    _cites,
    check,
    effective_statuses,
    normalise_facts,
)
from .lint import blocking_issues
from .model import ApprovalOverlay, Pack
from .provenance import decision_id as _decision_id
from .provenance import pack_digest


def load_pack(
    pack: str | Path,
    *,
    corpus_roots: Sequence[str | Path] = (),
    expect_digest: str | None = None,
) -> Pack:
    """Load a rule pack by id (``"us-rule-144"``, found on the pack search path:
    ``$CARVEOUT_PACKS_PATH``, ``./packs``, the bundled packs) or by directory.

    When ``expect_digest`` is given, fails closed with :class:`carveout.PackError` if
    the computed ``pack_digest`` differs.
    Raises :class:`carveout.PackError` if the pack is not found or cannot be parsed."""
    return _load_pack_dir(
        resolve_pack(pack), corpus_roots=corpus_roots, expect_digest=expect_digest
    )


def _pack(pack: Pack | str | Path) -> Pack:
    return pack if isinstance(pack, Pack) else load_pack(pack)


def verify_record(record: Mapping[str, Any]) -> bool:
    """True if a stored decision record is intact: its ``decision_id`` is the sha256 of its
    canonical JSON (without ``decided_at`` and ``decision_id``). Detects any edit to the verdict,
    findings, inputs, pack digest or anything else the id covers.

    To show the decision is also *reproducible*, re-run it: ``check(load_pack(rec["pack"]),
    rec["inputs"], require_approved=rec["require_approved"]).decision_id == rec["decision_id"]``
    holds while the pack (``pack_digest``) and engine version are unchanged."""
    claimed = record.get("decision_id")
    return isinstance(claimed, str) and claimed == _decision_id(dict(record))


@dataclass
class Certificate:
    """The result of :func:`certify`. ``passed`` is True only if the Lean kernel checked the
    certificate (and the certificate of every delegated pack)."""

    passed: bool
    decision: Decision
    expected: dict[str, Any]
    cert_file: str
    cert_sha256: str
    output: str = ""
    sub_certificates: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready summary (``output`` holds Lean's messages when the check failed)."""
        out: dict[str, Any] = {
            "passed": self.passed,
            "cert_file": self.cert_file,
            "expected": self.expected,
            "cert_sha256": self.cert_sha256,
            "sub_certificates": self.sub_certificates or None,
            "decision_id": self.decision.decision_id,
        }
        if not self.passed:
            out["output"] = self.output
        return out


SCENARIO_SCHEMA = "carveout-scenario/1"


def scenario_records(pack: Pack | str | Path) -> list[dict[str, Any]]:
    """One record per scenario: its facts, what the pack expects, and what carveout decides.

    Each scenario is run the way lint L5 runs it — ``decided_at`` pinned to the epoch — so the
    output is deterministic and ``matches_expectation`` is the same comparison L5 makes. Records
    keep the order of the scenario files. The format is documented in ``docs/integrations.md``
    ("Scenario export") and consumed by regllm, which should not need to import these model
    classes to read it.

    Raises :class:`carveout.PackInvalid` when the pack has blocking lint errors, carrying those
    issues, and :class:`carveout.InputError` when a scenario's facts cannot be checked.
    """
    p = _pack(pack)
    # Refuse before deciding anything: with no scenarios the loop below would never reach
    # check(), and an empty export would look like a pack that is fine.
    blocking = blocking_issues(p)
    if blocking:
        raise PackInvalid(blocking)
    rules = {r.id: r for r in p.rules}
    specs = p.all_fact_specs()
    out: list[dict[str, Any]] = []
    for sc in p.scenarios:
        d = check(
            p, sc.facts, require_approved=sc.require_approved, decided_at="1970-01-01T00:00:00Z"
        )
        facts: list[dict[str, Any]] = []
        unknown: list[str] = []
        for name, spec in specs.items():
            value = sc.facts.get(name)
            if value is None:
                unknown.append(name)
            else:
                facts.append({"name": name, "value": value, "type": spec.type, "doc": spec.doc})
        got = {f.rule: f.kind for f in d.findings}
        record: dict[str, Any] = {
            "schema": SCENARIO_SCHEMA,
            "pack": d.pack,
            "pack_version": d.pack_version,
            "pack_digest": d.pack_digest,
            "scenario": sc.name,
            "source_file": sc.source_file,
            "require_approved": sc.require_approved,
            "facts": facts,
            "unknown_facts": unknown,
            "expected_verdict": sc.expect.verdict,
            "verdict": d.verdict.value,
            "decision_id": d.decision_id,
            "matches_expectation": d.verdict.value == sc.expect.verdict
            and got == sc.expect.findings,
            "findings": [
                {
                    "rule": f.rule,
                    "kind": f.kind,
                    "title": rules[f.rule].title if f.rule in rules else None,
                    "cites": [{"id": c.id, "sha256": c.sha256} for c in f.cites],
                }
                for f in d.findings
            ],
            "rules_evaluated": [
                {
                    "id": rid,
                    "title": rules[rid].title if rid in rules else None,
                    "cites": (
                        [{"id": c.id, "sha256": c.sha256} for c in _cites(p, rules[rid])]
                        if rid in rules
                        else []
                    ),
                }
                for rid in d.rule_ids_evaluated
            ],
        }
        if sc.description:
            record["description"] = sc.description
        out.append(record)
    return out


def _classify_change(
    old: str, new: str, old_findings: dict[str, str], new_findings: dict[str, str]
) -> str:
    """Compare the overall verdict and each rule. A relaxation always needs review."""
    rank = {"compliant": 0, "not_applicable": 0, "escalate": 1, "violation": 2}
    shifts = [rank[new] - rank[old]]
    for rule in old_findings.keys() | new_findings.keys():
        before = rank[old_findings[rule]] if rule in old_findings else 0
        after = rank[new_findings[rule]] if rule in new_findings else 0
        shifts.append(after - before)
    if min(shifts) < 0:
        return "loosened"
    if max(shifts) > 0:
        return "tightened"
    return "same" if old == new else "changed"


def _comparison_inputs(pack: Pack) -> dict[tuple[str, int], tuple[dict[str, Any], bool]]:
    issues = blocking_issues(pack)
    if issues:
        raise PackInvalid(issues)
    # Names can repeat even within a single scenario file (e.g. us-market-access).
    counts: Counter[str] = Counter()
    cases = {}
    for sc in pack.scenarios:
        counts[sc.name] += 1
        cases[sc.name, counts[sc.name]] = (normalise_facts(pack, sc.facts), sc.require_approved)
    return cases


def _comparison_result(pack: Pack, facts: dict[str, Any], require_approved: bool) -> dict[str, Any]:
    specs = pack.all_fact_specs()
    decision = check(
        pack,
        {key: value for key, value in facts.items() if key in specs},
        require_approved=require_approved,
        decided_at="1970-01-01T00:00:00Z",
    )
    return {
        "verdict": decision.verdict.value,
        "findings": dict(sorted((f.rule, f.kind) for f in decision.findings)),
        "unknown_facts": sorted(facts.keys() - specs.keys()),
    }


def compare_packs(old: Pack | str | Path, new: Pack | str | Path) -> dict[str, Any]:
    """Run the union of named scenarios on both packs, holding the inputs fixed.

    For shared names the old inputs win, so editing an example cannot hide a changed
    decision. A one-sided example keeps its presence label even if the verdict weakens.
    """
    before, after = _pack(old), _pack(new)
    left, right = _comparison_inputs(before), _comparison_inputs(after)
    rows = []
    for key in sorted(left.keys() | right.keys()):
        facts, require_approved = left[key] if key in left else right[key]
        a = _comparison_result(before, facts, require_approved)
        b = _comparison_result(after, facts, require_approved)
        change = _classify_change(a["verdict"], b["verdict"], a["findings"], b["findings"])
        label = change
        if key not in left:
            label = "only_new"
        elif key not in right:
            label = "only_old"
        rows.append(
            {
                "scenario": key[0],
                "occurrence": key[1],
                "old": a,
                "new": b,
                "inputs_changed": key in left and key in right and left[key] != right[key],
                "change": label,
                "loosened": change == "loosened",
            }
        )

    def identity(pack: Pack) -> dict[str, str]:
        return {"pack": pack.pack, "pack_version": pack.version, "pack_digest": pack_digest(pack)}

    return {"old": identity(before), "new": identity(after), "rows": rows}


def certify(
    pack: Pack | str | Path,
    facts: Mapping[str, Any] | None,
    *,
    require_approved: bool = True,
    expect: str | Mapping[str, Any] | None = None,
    project: Path | None = None,
    approvals: ApprovalOverlay | None = None,
    evidence: Mapping[str, Any] | None = None,
) -> Certificate:
    """Have the Lean 4 kernel check a decision: export ``pack`` to Lean (cached by pack digest),
    and prove that its semantics give ``expect`` on ``facts``. ``expect`` defaults to the engine's
    own decision (verdict, findings and unapproved rules); a bare verdict such as ``"violation"``
    or a partial ``{"verdict": ...}`` mapping pins only what it names. ``approvals`` is a deployer
    approval overlay, applied as in :func:`carveout.check`. ``evidence`` travels with the decision
    (see :func:`carveout.check`) but is not exported to Lean: evidence does not change semantics.

    Needs Lean 4 (``lake`` on PATH or in ``~/.elan/bin``); raises :class:`RuntimeError` or
    :class:`FileNotFoundError` if it is missing or the build fails, :class:`carveout.InputError`
    for facts the pack does not declare, :class:`carveout.PackInvalid` for a pack with lint errors.
    """
    from .lean import certify as lean_certify

    p = _pack(pack)
    if p.path is None:
        raise ValueError("certify needs a pack loaded from a directory (carveout.load_pack)")
    raw = dict(facts or {})
    d = check(p, raw, require_approved=require_approved, approvals=approvals, evidence=evidence)
    exp: Any = (
        dict(expect)
        if isinstance(expect, Mapping)
        else expect
        if expect is not None
        else {
            "verdict": d.verdict.value,
            "findings": [{"rule": f.rule, "kind": f.kind} for f in d.findings],
            "unapproved_rules": list(d.unapproved_rules),
        }
    )
    res = lean_certify.certify(
        p.path,
        raw,
        exp,
        project=project,
        require_approved=require_approved,
        status_overrides=effective_statuses(p, approvals),
    )
    return Certificate(
        passed=res.passed,
        decision=d,
        expected=res.expected,
        cert_file=res.cert_file,
        cert_sha256=res.cert_sha256,
        output=res.output,
        sub_certificates=res.sub_certificates or {},
    )
