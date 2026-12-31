"""Deployer approval overlay (issue #79): approve rules without changing the pack."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

import carveout
from carveout.cli import app
from carveout.dsl import approvals_from_data, load_pack
from carveout.engine import check, effective_status, effective_statuses
from carveout.model import ApprovalsError, Verdict
from carveout.provenance import pack_digest

from .conftest import PACKS, make_pack, provision, rule

runner = CliRunner()
T1 = provision("t:1", "Synthetic provision one.")
T2 = provision("t:2", "Synthetic provision two.")
FACTS = {"a": True, "b": False, "c": False}  # r1 applies, is not violated; r2 does not apply


def _pack(text: str = "Synthetic provision one."):
    return make_pack(
        [rule("r1"), rule("r2", applies="c", cites=["t:2"])],
        provisions=[
            provision("t:1", text),
            T2,
        ],
    )


def _overlay(pack, **entry):
    e = {
        "rule": "r1",
        "cited_sha256": {"t:1": pack.corpus_index.sha256_of("t:1")},
        "by": "Deployer compliance",
        "at": "2026-12-30",
    }
    e.update(entry)
    return approvals_from_data(
        {
            "schema": "carveout-approvals/1",
            "pack": pack.pack,
            "pack_digest": pack_digest(pack),
            "approvals": [e],
        }
    )


def test_overlay_lets_an_approved_rule_reach_compliant():
    p = _pack()
    assert check(p, FACTS).verdict is Verdict.ESCALATE
    d = check(p, FACTS, approvals=_overlay(p))
    assert d.verdict is Verdict.COMPLIANT
    assert d.unapproved_rules == []
    assert effective_status(p, p.rule("r1"), _overlay(p)) == "approved"
    assert effective_statuses(p, _overlay(p)) == {"r1": "approved", "r2": "draft"}


def test_overlay_does_not_touch_the_pack():
    p = _pack()
    before = pack_digest(p)
    d = check(p, FACTS, approvals=_overlay(p))
    assert pack_digest(p) == before == d.pack_digest
    assert p.rule("r1").status == "draft"


def test_overlay_approval_still_reports_violations_as_violations():
    p = _pack()
    d = check(p, {"a": True, "b": True, "c": False}, approvals=_overlay(p))
    assert d.verdict is Verdict.VIOLATION
    assert [(f.rule, f.rule_status) for f in d.findings] == [("r1", "approved")]


def test_wrong_cited_hash_leaves_the_rule_draft():
    p = _pack()
    ov = _overlay(p, cited_sha256={"t:1": "0" * 64})
    d = check(p, FACTS, approvals=ov)
    assert d.verdict is Verdict.ESCALATE
    assert d.unapproved_rules == ["r1"]
    rec = d.to_record()["approvals"]
    assert rec["in_force"] == []
    assert rec["not_in_force"] == ["r1"]


def test_approval_must_cover_every_cited_provision():
    p = make_pack(
        [rule("r1", exceptions=[{"id": "e", "status": "encoded", "when": "c", "cites": ["t:2"]}])],
        provisions=[T1, T2],
    )
    partial = _overlay(p)  # pins t:1 only; the exception also cites t:2
    assert check(p, FACTS, approvals=partial).verdict is Verdict.ESCALATE
    full = _overlay(p, cited_sha256={"t:1": T1.sha256, "t:2": T2.sha256})
    assert check(p, FACTS, approvals=full).verdict is Verdict.COMPLIANT


def test_changed_cited_text_refuses_the_overlay():
    """The cited text is part of the pack digest, so an overlay written against the old text no
    longer applies at all: it fails closed instead of carrying an approval forward."""
    old = _pack()
    ov = _overlay(old)
    new = _pack("Synthetic provision one, amended.")
    assert pack_digest(new) != pack_digest(old)
    with pytest.raises(ApprovalsError, match="pack_digest"):
        check(new, FACTS, approvals=ov)
    # and an overlay re-pinned to the new digest but carrying the old text hash stays draft
    stale = approvals_from_data({**ov.model_dump(by_alias=True), "pack_digest": pack_digest(new)})
    d = check(new, FACTS, approvals=stale)
    assert d.verdict is Verdict.ESCALATE
    assert d.to_record()["approvals"]["not_in_force"] == ["r1"]


def test_overlay_for_another_pack_or_unknown_rule_is_refused():
    p = _pack()
    other = approvals_from_data({**_overlay(p).model_dump(by_alias=True), "pack": "other"})
    with pytest.raises(ApprovalsError, match="for pack 'other'"):
        check(p, FACTS, approvals=other)
    with pytest.raises(ApprovalsError, match="does not have: nope"):
        check(p, FACTS, approvals=_overlay(p, rule="nope"))
    with pytest.raises(ApprovalsError, match="pack_digest"):
        effective_statuses(_pack("changed"), _overlay(p))


@pytest.mark.parametrize(
    "change, match",
    [
        ({"schema": "carveout-approvals/2"}, "schema"),
        ({"pack_digest": "ABC"}, "pack_digest"),
        ({"approvals": []}, "approvals"),
        ({"extra": 1}, "extra"),
    ],
)
def test_malformed_overlay_is_rejected(change, match):
    data = {**_overlay(_pack()).model_dump(by_alias=True), **change}
    with pytest.raises(ApprovalsError, match=match):
        approvals_from_data(data)


def test_duplicate_rule_entries_are_rejected():
    data = _overlay(_pack()).model_dump(by_alias=True)
    data["approvals"] = data["approvals"] * 2
    with pytest.raises(ApprovalsError, match="more than once"):
        approvals_from_data(data)


def test_record_names_the_overlay_and_commits_to_it():
    p = _pack()
    ov = _overlay(p)
    rec = check(p, FACTS, approvals=ov, decided_at="2026-12-31T00:00:00Z").to_record()
    assert rec["approvals"] == {
        "sha256": ov.sha256,
        "pack_digest": pack_digest(p),
        "in_force": [{"rule": "r1", "by": "Deployer compliance", "at": "2026-12-30"}],
        "not_in_force": [],
    }
    assert carveout.verify_record(rec)
    tampered = {**rec, "approvals": {**rec["approvals"], "sha256": "0" * 64}}
    assert not carveout.verify_record(tampered)
    plain = check(p, FACTS, decided_at="2026-12-31T00:00:00Z").to_record()
    assert "approvals" not in plain


def test_overlay_is_not_applied_to_delegated_packs():
    sub = make_pack([rule("s1")], pack="sub", provisions=[T1, T2])
    parent = make_pack(
        [rule("r1", applies={"pack": ["sub", "compliant"]})],
        provisions=[T1, T2],
        delegates={"sub": sub},
    )
    ov = _overlay(parent)
    d = check(parent, FACTS, approvals=ov)
    assert "approvals" not in d.sub_decisions["sub"].to_record()
    assert d.sub_decisions["sub"].unapproved_rules == ["s1"]


def test_bundled_decisions_are_unchanged_without_an_overlay():
    for pid in ("us-rule-144", "uk-crypto-promotions"):
        p = load_pack(PACKS / pid)
        for sc in p.scenarios:
            a = check(p, sc.facts, require_approved=sc.require_approved, decided_at="x")
            b = check(
                p, sc.facts, require_approved=sc.require_approved, decided_at="x", approvals=None
            )
            assert json.dumps(a.to_record()) == json.dumps(b.to_record())
            assert "approvals" not in a.to_record()


# --- files and CLI ---------------------------------------------------------------------------

RULE_144 = PACKS / "us-rule-144"
RULE_144_FACTS = Path(__file__).resolve().parents[1] / "examples" / "rule-144-resale.yaml"


def _write_rule_144_overlay(tmp_path: Path, at: str = "2026-12-30") -> Path:
    p = load_pack(RULE_144)
    entries = [
        {
            "rule": r.id,
            "cited_sha256": {c: p.corpus_index.sha256_of(c) for c in r.all_cites()},
            "by": "Deployer compliance",
            "at": at,
        }
        for r in p.rules
    ]
    f = tmp_path / "approvals.yaml"
    f.write_text(
        "# reviewed against the pinned text\n"
        + yaml.safe_dump(
            {
                "schema": "carveout-approvals/1",
                "pack": p.pack,
                "pack_digest": pack_digest(p),
                "approvals": entries,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return f


def test_load_approvals_hashes_the_file_bytes(tmp_path):
    f = _write_rule_144_overlay(tmp_path)
    ov = carveout.load_approvals(f)
    assert ov.sha256 == hashlib.sha256(f.read_bytes()).hexdigest()


def test_load_approvals_rejects_duplicate_keys_and_bad_files(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("schema: carveout-approvals/1\npack: x\npack: y\n", encoding="utf-8")
    with pytest.raises(ApprovalsError, match="duplicate key"):
        carveout.load_approvals(f)
    with pytest.raises(ApprovalsError, match="cannot read"):
        carveout.load_approvals(tmp_path / "missing.yaml")
    f.write_text("- 1\n", encoding="utf-8")
    with pytest.raises(ApprovalsError, match="mapping"):
        carveout.load_approvals(f)


# An unquoted YAML date that does not exist (issue #133): PyYAML raises a plain ValueError while
# parsing, before any validation, so the loader has to turn it into an ApprovalsError.
IMPOSSIBLE_DATE_OVERLAY = (
    "schema: carveout-approvals/1\n"
    "pack: us-rule-144\n"
    "pack_digest: 0000000000000000000000000000000000000000000000000000000000000000\n"
    "approvals:\n"
    "  - rule: us.144.d.holding_period\n"
    "    cited_sha256: {}\n"
    "    by: Deployer compliance\n"
    "    at: 2026-02-30\n"
)


def test_load_approvals_rejects_an_impossible_date(tmp_path):
    f = tmp_path / "ov.yaml"
    f.write_text(IMPOSSIBLE_DATE_OVERLAY, encoding="utf-8")
    with pytest.raises(ApprovalsError, match="day is out of range for month"):
        carveout.load_approvals(f)


def test_cli_check_impossible_date_overlay_is_approvals_error(tmp_path):
    f = tmp_path / "ov.yaml"
    f.write_text(IMPOSSIBLE_DATE_OVERLAY, encoding="utf-8")
    r = runner.invoke(
        app,
        ["check", str(RULE_144), "-f", str(RULE_144_FACTS), "--approvals", str(f), "--json"],
    )
    assert r.exit_code == 1, r.output
    err = json.loads(r.stdout)["error"]
    assert err["type"] == "approvals_error"
    assert "day is out of range for month" in err["message"]
    assert "Traceback" not in r.output


def test_cli_certify_impossible_date_overlay_is_approvals_error(tmp_path):
    f = tmp_path / "ov.yaml"
    f.write_text(IMPOSSIBLE_DATE_OVERLAY, encoding="utf-8")
    r = runner.invoke(
        app,
        ["certify", str(RULE_144), "-f", str(RULE_144_FACTS), "--approvals", str(f), "--json"],
    )
    assert r.exit_code == 1, r.output
    assert json.loads(r.stdout)["error"]["type"] == "approvals_error"
    assert "Traceback" not in r.output


def test_cli_check_valid_date_overlay_still_applies(tmp_path):
    f = _write_rule_144_overlay(tmp_path, at="2026-02-28")
    r = runner.invoke(
        app,
        ["check", str(RULE_144), "-f", str(RULE_144_FACTS), "--approvals", str(f), "--json"],
    )
    rec = json.loads(r.stdout)
    assert r.exit_code == 3, r.output
    assert rec["unapproved_rules"] == []
    assert next(a["at"] for a in rec["approvals"]["in_force"]) == "2026-02-28"


def test_cli_check_with_approvals(tmp_path):
    f = _write_rule_144_overlay(tmp_path)
    base = ["check", str(RULE_144), "-f", str(RULE_144_FACTS), "--json"]
    plain = runner.invoke(app, base)
    assert plain.exit_code == 4, plain.output
    assert "approvals" not in json.loads(plain.stdout)
    r = runner.invoke(app, [*base, "--approvals", str(f)])
    rec = json.loads(r.stdout)
    assert rec["approvals"]["sha256"] == hashlib.sha256(f.read_bytes()).hexdigest()
    assert rec["unapproved_rules"] == []
    # the sale is inside the holding period: with the rules approved, that is a violation
    assert rec["verdict"] == "violation"
    assert r.exit_code == 3, r.output
    text = runner.invoke(app, [*base[:-1], "--approvals", str(f)])
    assert "approvals: sha256 " in text.output


def test_cli_check_refuses_an_overlay_for_another_pack_version(tmp_path):
    f = _write_rule_144_overlay(tmp_path)
    data = yaml.safe_load(f.read_text(encoding="utf-8"))
    data["pack_digest"] = "0" * 64
    f.write_text(yaml.safe_dump(data), encoding="utf-8")
    r = runner.invoke(
        app,
        ["check", str(RULE_144), "-f", str(RULE_144_FACTS), "--json", "--approvals", str(f)],
    )
    assert r.exit_code == 1
    err = json.loads(r.stdout)["error"]
    assert err["type"] == "approvals_error"
    assert "pack_digest" in err["message"]
