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
    carveout.certify(pack, facts)                        # Lean 4 kernel check (needs Lean)

Everything else in the package is internal and may change between versions.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .dsl import load_pack as _load_pack_dir
from .dsl import resolve_pack
from .engine import Decision, check, effective_statuses
from .model import Pack
from .provenance import decision_id as _decision_id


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


def certify(
    pack: Pack | str | Path,
    facts: Mapping[str, Any] | None,
    *,
    require_approved: bool = True,
    expect: str | Mapping[str, Any] | None = None,
    project: Path | None = None,
) -> Certificate:
    """Have the Lean 4 kernel check a decision: export ``pack`` to Lean (cached by pack digest),
    and prove that its semantics give ``expect`` on ``facts``. ``expect`` defaults to the engine's
    own decision (verdict, findings and unapproved rules); a bare verdict such as ``"violation"``
    or a partial ``{"verdict": ...}`` mapping pins only what it names.

    Needs Lean 4 (``lake`` on PATH or in ``~/.elan/bin``); raises :class:`RuntimeError` or
    :class:`FileNotFoundError` if it is missing or the build fails, :class:`carveout.InputError`
    for facts the pack does not declare, :class:`carveout.PackInvalid` for a pack with lint errors.
    """
    from .lean import certify as lean_certify

    p = _pack(pack)
    if p.path is None:
        raise ValueError("certify needs a pack loaded from a directory (carveout.load_pack)")
    raw = dict(facts or {})
    d = check(p, raw, require_approved=require_approved)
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
        status_overrides=effective_statuses(p),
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
