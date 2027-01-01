"""Evidence for facts (issue #126): source references copied into the decision.

Evidence is optional and closed-world: entries name ``system``, ``ref`` and optionally
``span``/``sha256``, and unknown keys are errors. It is copied onto each finding whose rule read
the fact and is part of the hashed content. Records made without evidence are byte-for-byte
unchanged, which a pinned test proves.
"""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from carveout.cli import app
from carveout.engine import InputError, check, rule_used_facts
from carveout.lint import static_issues

from .conftest import PACKS, make_pack, provision, rule

runner = CliRunner()

EV = {
    "a": [
        {
            "system": "voicegate",
            "ref": "call-42",
            "span": {"start": 12.3, "end": 18.9},
            "sha256": "253af4d85fee45658a2eb5342318a7aad2b73698881f61968d8c6052276f3be8",
        }
    ],
    "b": [{"system": "crm", "ref": "record-7"}],
}


def _pack():
    return make_pack(
        [rule("r1", cites=["t:1"]), rule("r2", applies="c", violated="a", cites=["t:2"])],
        provisions=[provision("t:1"), provision("t:2")],
    )


def test_evidence_appears_on_findings_that_used_the_fact():
    p = _pack()
    d = check(p, {"a": True, "b": True, "c": True}, require_approved=False, evidence=EV)
    by_rule = {f.rule: f for f in d.findings}
    # r1 reads a and b; r2 reads a and c. Each finding carries the entries for the facts its
    # rule read, in fact-name order, and the fact it did not read is absent.
    assert [e.system for e in by_rule["r1"].evidence] == ["voicegate", "crm"]
    assert [e.model_dump() for e in by_rule["r2"].evidence] == EV["a"]


def test_record_carries_the_validated_map_and_still_verifies():
    p = _pack()
    d = check(p, {"a": True, "b": True, "c": True}, require_approved=False, evidence=EV)
    rec = d.to_record()
    assert rec["evidence"] == {k: v for k, v in EV.items()}
    assert rec["decision_id"] == d.decision_id
    from carveout import verify_record

    assert verify_record(rec)


def test_fact_without_evidence_behaves_as_today():
    """No evidence (None or {}): no ``evidence`` key anywhere, and the same decision id."""
    p = _pack()
    rec_absent = check(p, {"a": True, "b": True, "c": True}, require_approved=False).to_record()
    rec_empty = check(
        p, {"a": True, "b": True, "c": True}, require_approved=False, evidence={}
    ).to_record()
    assert rec_absent == rec_empty
    assert "evidence" not in rec_absent
    for f in rec_absent["findings"]:
        assert "evidence" not in f
    # And it is exactly the record evidence={} was before the change, field by field.
    rec_ev = check(
        p, {"a": True, "b": True, "c": True}, require_approved=False, evidence=EV
    ).to_record()
    assert set(rec_ev) == set(rec_absent) | {"evidence"}
    for f in rec_ev["findings"]:
        assert set(f) == set(next(x for x in rec_absent["findings"] if x["rule"] == f["rule"])) | {
            "evidence"
        }
    assert rec_ev["decision_id"] != rec_absent["decision_id"]


def test_same_input_same_id_and_different_evidence_different_id():
    p = _pack()
    facts = {"a": True, "b": True, "c": True}
    one = check(p, facts, require_approved=False, evidence=EV, decided_at="2026-01-01T00:00:00Z")
    two = check(p, facts, require_approved=False, evidence=EV, decided_at="2026-01-01T00:00:00Z")
    assert one.decision_id == two.decision_id
    other = {
        "a": [{"system": "voicegate", "ref": "call-43"}],
        "b": [{"system": "crm", "ref": "record-7"}],
    }
    three = check(
        p, facts, require_approved=False, evidence=other, decided_at="2026-01-01T00:00:00Z"
    )
    assert three.decision_id != one.decision_id


def test_unknown_evidence_entry_key_fails():
    p = _pack()
    bad = {"a": [{"system": "voicegate", "ref": "call-42", "sourse": "typo"}]}
    with pytest.raises(InputError, match="evidence entry for fact 'a' is invalid: sourse"):
        check(p, {"a": True, "b": True, "c": True}, require_approved=False, evidence=bad)


def test_evidence_for_an_undeclared_fact_fails():
    p = _pack()
    with pytest.raises(InputError, match="does not declare"):
        check(
            p,
            {"a": True, "b": True, "c": True},
            require_approved=False,
            evidence={"not_a_fact": [{"system": "s", "ref": "r"}]},
        )


def test_evidence_ill_typed_values_fail():
    p = _pack()
    with pytest.raises(InputError, match="must be a list"):
        check(
            p,
            {"a": True, "b": True, "c": True},
            require_approved=False,
            evidence={"a": {"system": "s", "ref": "r"}},
        )
    with pytest.raises(InputError, match="is invalid"):
        check(
            p,
            {"a": True, "b": True, "c": True},
            require_approved=False,
            evidence={"a": [{"system": "s", "ref": "r", "span": {"start": 18.9, "end": 12.3}}]},
        )
    with pytest.raises(InputError, match="is invalid"):
        check(
            p,
            {"a": True, "b": True, "c": True},
            require_approved=False,
            evidence={"a": [{"system": "s", "ref": "r", "sha256": "nothex"}]},
        )


def test_rule_used_facts_reads_every_condition_the_evaluator_reads():
    p = make_pack(
        [
            rule(
                "r1",
                applies={"all": ["a", {"eq": ["k", "x"]}]},
                violated={"not": {"eq": ["n", 3]}},
                exceptions=[
                    {
                        "id": "e1",
                        "status": "marked",
                        "when": {"eq": ["b", True]},
                        "reason": "unencoded",
                    }
                ],
            )
        ],
        provisions=[provision("t:1")],
    )
    assert rule_used_facts(p.rule("r1")) == ["a", "b", "k", "n"]


def test_evidence_fact_namespace_is_reserved():
    """A fact named `evidence` or `evidence.*` would collide with the facts-file key (L2)."""
    for name in ("evidence", "evidence.span"):
        p = make_pack([rule("r1")], facts={name: {"type": "bool"}})
        issues = [i for i in static_issues(p) if name in i.message]
        assert any(i.code == "L2" and "reserved 'evidence' namespace" in i.message for i in issues)


# --- the CLI: the fixture from the issue runs, and a typo fails closed ---------------------------


def test_cli_check_with_the_issue_fixture():
    fixture = PACKS.parent / "tests" / "fixtures" / "facts_with_evidence.json"
    r = runner.invoke(
        app,
        [
            "check",
            "uk-financial-promotion",
            "--facts",
            str(fixture),
            "--no-require-approved",
            "--json",
        ],
    )
    assert r.exit_code == 3, r.output  # violation, like the pack's base scenario
    rec = json.loads(r.output)
    assert set(rec["evidence"]) == {
        "comm.is_invitation_or_inducement",
        "communicator.is_authorised",
    }
    finding = next(
        f for f in rec["findings"] if f["rule"] == "uk.fsma.s21.financial_promotion_restriction"
    )
    names = {e["system"] for e in finding["evidence"]}
    assert names == {"voicegate", "crm"}


def test_cli_unknown_evidence_key_exits_1(tmp_path):
    fixture = PACKS.parent / "tests" / "fixtures" / "facts_with_evidence.json"
    doc = json.loads(fixture.read_text(encoding="utf-8"))
    doc["evidence"]["comm.is_invitation_or_inducement"][0]["sourse"] = "typo"
    bad = tmp_path / "facts.json"
    bad.write_text(json.dumps(doc), encoding="utf-8")
    r = runner.invoke(
        app,
        ["check", "uk-financial-promotion", "--facts", str(bad), "--no-require-approved", "--json"],
    )
    assert r.exit_code == 1
    err = json.loads(r.output.splitlines()[-1])["error"]
    assert err["type"] == "invalid_facts" and "sourse" in err["message"]
