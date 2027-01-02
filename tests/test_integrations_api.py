"""The public Python API (carveout.__all__), decision-record determinism across every surface,
and the typed example in examples/python/ (docs/integrations.md)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import carveout
from carveout import mcp_server
from carveout.lean.certify import load_expected
from carveout.tour import data_text

from .conftest import make_pack, rule
from .integration_support import CARVEOUT, REPO, RULE_144_FACTS, env_with_venv

EXAMPLE = REPO / "examples" / "python" / "gate_promotion.py"
PROMOTION = REPO / "examples" / "python" / "promotion.yaml"


# --- the public API ------------------------------------------------------------------------------


def test_public_api_is_exactly_all():
    expected = {
        "ApprovalOverlay",
        "ApprovalsError",
        "Certificate",
        "CiteRef",
        "Decision",
        "Finding",
        "InputError",
        "Pack",
        "PackError",
        "PackInvalid",
        "Provision",
        "Verdict",
        "__version__",
        "certify",
        "check",
        "compare_packs",
        "list_packs",
        "load_approvals",
        "load_pack",
        "scenario_records",
        "verify_record",
    }
    assert set(carveout.__all__) == expected
    for name in carveout.__all__:
        assert getattr(carveout, name) is not None


def test_load_pack_by_id_or_directory():
    by_id = carveout.load_pack("us-rule-144")
    by_dir = carveout.load_pack(REPO / "packs" / "us-rule-144")
    assert by_id.pack == by_dir.pack == "us-rule-144"
    with pytest.raises(carveout.PackError, match="not found"):
        carveout.load_pack("no-such-pack")


def test_load_pack_and_check_expect_digest():
    expected = carveout.check(
        carveout.load_pack("us-rule-144"), RULE_144_FACTS, require_approved=False
    ).pack_digest
    pinned = carveout.load_pack("us-rule-144", expect_digest=f" {expected.upper()} ")
    decision = carveout.check(
        pinned, RULE_144_FACTS, require_approved=False, expect_digest=expected
    )
    assert decision.pack_digest == expected

    wrong = "0" * 64
    with pytest.raises(carveout.PackError) as exc:
        carveout.load_pack("us-rule-144", expect_digest=wrong)
    assert wrong in str(exc.value) and expected in str(exc.value)

    with pytest.raises(carveout.PackError) as exc:
        carveout.check(pinned, RULE_144_FACTS, require_approved=False, expect_digest="")
    assert "<empty>" in str(exc.value) and expected in str(exc.value)


def test_check_decision_findings_and_errors():
    pack = carveout.load_pack("us-rule-144")
    d = carveout.check(pack, RULE_144_FACTS, require_approved=False)
    assert isinstance(d, carveout.Decision)
    assert d.verdict is carveout.Verdict.VIOLATION and not d.is_compliant()
    f = d.findings[0]
    assert isinstance(f, carveout.Finding) and isinstance(f.cites[0], carveout.CiteRef)
    assert f.cites[0].sha256 and len(f.cites[0].sha256) == 64
    seven = carveout.check(
        pack, {**RULE_144_FACTS, "holding.full_months_elapsed": 7}, require_approved=False
    )
    assert seven.is_compliant()
    with pytest.raises(TypeError):
        bool(seven.verdict)  # a Verdict has no truth value
    with pytest.raises(carveout.InputError, match="not declared"):
        carveout.check(pack, {"no.such.fact": True})
    with pytest.raises(carveout.InputError):
        carveout.check(pack, {"holding.full_months_elapsed": "five"})


def test_verify_record_detects_edits():
    d = carveout.check(carveout.load_pack("us-rule-144"), RULE_144_FACTS, require_approved=False)
    assert d.findings
    rec = json.loads(json.dumps(d.to_record()))  # as stored and read back
    assert carveout.verify_record(rec)
    assert carveout.verify_record({**rec, "decided_at": "2000-01-01T00:00:00Z"})  # not covered
    for key, value in [
        ("verdict", "compliant"),
        ("inputs", {}),
        ("pack_digest", "0" * 64),
        ("findings", []),
        ("decision_id", "0" * 64),
    ]:
        assert not carveout.verify_record({**rec, key: value}), key
    assert not carveout.verify_record({k: v for k, v in rec.items() if k != "decision_id"})


def test_certify_needs_a_pack_from_a_directory():
    with pytest.raises(ValueError, match="directory"):
        carveout.certify(make_pack([rule()]), {"a": True})


@pytest.mark.parametrize("bare", ["violation", " escalate\n", "not_applicable"])
def test_certify_expect_accepts_a_bare_verdict(bare):
    """Regression: `carveout certify --expect violation` (documented as "a bare verdict is
    allowed") failed with a JSON decode error; only the quoted '"violation"' worked."""
    assert load_expected(bare) == {"verdict": bare.strip()}
    assert load_expected('"violation"') == {"verdict": "violation"}
    assert load_expected({"verdict": "compliant"}) == {"verdict": "compliant"}


def test_certify_expect_rejects_garbage_with_a_clear_message():
    with pytest.raises(ValueError, match="not a verdict"):
        load_expected("bogus")
    with pytest.raises(ValueError, match="verdict or a JSON object"):
        load_expected("[1, 2]")


@pytest.mark.parametrize(
    "fields",
    [
        {"findings": ["r1"]},
        {"findings": "r1"},
        {"findings": [1]},
        {"findings": None},
        {"findings": [{"rule": 1, "kind": "violation"}]},
        {"findings": [{"rule": "r1", "kind": "unknown"}]},
        {"unapproved_rules": "x"},
        {"unapproved_rules": [1]},
        {"unapproved_rules": None},
    ],
)
def test_certify_expect_rejects_malformed_lists(fields):
    with pytest.raises(ValueError, match=r"bad expected finding|unapproved_rules") as exc:
        load_expected(json.dumps({"verdict": "violation", **fields}))
    value = next(iter(fields.values()))
    assert repr(value[0] if isinstance(value, list) else value) in str(exc.value)


def test_certify_expect_preserves_valid_lists():
    expected = {
        "verdict": "violation",
        "findings": [{"rule": "r1", "kind": "violation"}],
        "unapproved_rules": ["r2"],
    }
    assert load_expected(json.dumps(expected)) == expected


# --- decision ids --------------------------------------------------------------------------------


def _cli_record(facts: dict, *extra: str) -> dict:
    proc = subprocess.run(
        [CARVEOUT, "check", "us-rule-144", "--facts", "-", "--json", *extra],
        input=json.dumps(facts),
        capture_output=True,
        text=True,
        env=env_with_venv(),
        check=False,
    )
    assert proc.returncode in (0, 3, 4, 5), proc.stderr
    return json.loads(proc.stdout)


def _mcp_record(facts: dict, require_approved: bool) -> dict:
    import anyio

    async def go():
        return await mcp_server.server.call_tool(
            "check_action",
            {"pack": "us-rule-144", "facts": facts, "require_approved": require_approved},
        )

    return anyio.run(go).structured_content


def _http_record(facts: dict, require_approved: bool) -> dict | None:
    try:
        from starlette.testclient import TestClient

        from carveout.ui.app import create_app
    except ImportError:  # the `ui` extra is not installed
        return None
    client = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    r = client.post(
        "/api/check",
        json={"pack": "us-rule-144", "facts": facts, "require_approved": require_approved},
    )
    assert r.status_code == 200, r.text
    return r.json()["record"]


@pytest.mark.parametrize("require_approved", [True, False])
def test_decision_id_is_deterministic_across_surfaces(require_approved):
    """Same facts, same pack, same engine: the same decision_id through Python, the CLI, MCP and
    HTTP, whatever the key order, flat or nested, and with unknowns as null or absent."""
    pack = carveout.load_pack("us-rule-144")
    flat = dict(RULE_144_FACTS)
    reordered = dict(reversed(list(flat.items())))
    nested: dict = {}
    for k, v in flat.items():
        head, tail = k.split(".", 1)
        nested.setdefault(head, {})[tail] = v
    with_nulls = {**flat, "volume.exceeds_e1": None}

    ids = set()
    for facts in (flat, reordered, nested, with_nulls):
        ids.add(carveout.check(pack, facts, require_approved=require_approved).decision_id)
        ids.add(carveout.check(pack, facts, require_approved=require_approved).decision_id)
    flags = () if require_approved else ("--no-require-approved",)
    records = [
        _cli_record(flat, *flags),
        _cli_record(nested, *flags),
        _mcp_record(flat, require_approved),
    ]
    http = _http_record(flat, require_approved)
    if http is not None:
        records.append(http)
    for rec in records:
        assert carveout.verify_record(rec)
        ids.add(rec["decision_id"])
    assert len(ids) == 1, ids
    # A different fact is a different decision.
    other = carveout.check(pack, {**flat, "holding.full_months_elapsed": 6})
    assert other.decision_id not in ids


def test_unknown_null_and_absent_are_the_same_decision():
    pack = carveout.load_pack("us-rule-144")
    facts = {k: v for k, v in RULE_144_FACTS.items() if k != "holding.full_months_elapsed"}
    a = carveout.check(pack, facts)
    b = carveout.check(pack, {**facts, "holding.full_months_elapsed": None})
    assert a.decision_id == b.decision_id
    assert a.verdict is carveout.Verdict.ESCALATE


def test_delegated_decision_records_verify():
    pack = carveout.load_pack("uk-crypto-promotions")
    facts = yaml.safe_load(data_text("uk-crypto-delegation.yaml"))
    d = carveout.check(pack, facts, require_approved=False)
    assert d.sub_decisions
    rec = json.loads(json.dumps(d.to_record()))
    assert carveout.verify_record(rec)
    for sid, sub in rec["sub_decisions"].items():
        again = carveout.check(
            carveout.load_pack(sid), d.sub_decisions[sid].inputs, require_approved=False
        )
        assert again.decision_id == sub["decision_id"]


# --- examples/python/gate_promotion.py -----------------------------------------------------------


def _load_example():
    spec = importlib.util.spec_from_file_location("gate_promotion", EXAMPLE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(mod)
    return mod


def test_promotion_facts_match_the_tour():
    """examples/python/promotion.yaml is the tour's UK promotion (only a comment differs)."""
    assert yaml.safe_load(PROMOTION.read_text()) == yaml.safe_load(
        data_text("uk-crypto-promotion.yaml")
    )


def test_gate_promotion_example(tmp_path):
    gate = _load_example()
    facts = yaml.safe_load(PROMOTION.read_text())

    held = gate.gate_promotion(facts, require_approved=False)
    assert held.send is False and held.verdict is carveout.Verdict.VIOLATION
    assert "legislation-uk:ukpga/2000/8/section/21(1)" in held.citations
    assert carveout.verify_record(held.record)

    authorised = gate.gate_promotion(
        {**facts, "communicator.is_authorised": True}, require_approved=False
    )
    assert authorised.send is True and authorised.verdict is carveout.Verdict.COMPLIANT

    unknown = gate.gate_promotion(
        {k: v for k, v in facts.items() if k != "fpo.a73za.by_registered_person"},
        require_approved=False,
    )
    assert unknown.send is False and unknown.verdict is carveout.Verdict.ESCALATE

    # The default refuses draft rules: even the authorised firm is held for a human.
    assert gate.gate_promotion({**facts, "communicator.is_authorised": True}).send is False

    path = gate.store_record(held, tmp_path / "audit")
    assert path.name == f"{held.decision_id}.json"
    assert carveout.verify_record(json.loads(path.read_text()))


def test_gate_promotion_script(tmp_path):
    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(EXAMPLE), *args],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            check=False,
        )

    proc = run(str(PROMOTION), "--no-require-approved", "--audit-dir", "audit")
    assert proc.returncode == 1, proc.stderr  # hold
    out = json.loads(proc.stdout)
    assert out["send"] is False and out["verdict"] == "violation"
    assert (tmp_path / "audit" / f"{out['decision_id']}.json").is_file()

    ok = tmp_path / "ok.yaml"
    facts = yaml.safe_load(PROMOTION.read_text())
    ok.write_text(yaml.safe_dump({**facts, "communicator.is_authorised": True}))
    proc = run(str(ok), "--no-require-approved")
    assert proc.returncode == 0 and json.loads(proc.stdout)["verdict"] == "compliant"

    bad = tmp_path / "bad.yaml"
    bad.write_text("no.such.fact: true\n")
    assert run(str(bad)).returncode == 2


def test_example_files_exist():
    for p in (EXAMPLE, PROMOTION):
        assert Path(p).is_file()
