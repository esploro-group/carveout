"""Scenario export: the JSON Lines regllm reads, and the decision each row carries."""

import json

import pytest
from typer.testing import CliRunner

import carveout
from carveout.cli import app
from carveout.engine import PackInvalid
from carveout.lint import blocking_issues

from .conftest import make_pack, provision, rule

MARKED = "Firms must do X unless the client is a professional."

runner = CliRunner()
PACK = "us-rule-144"


@pytest.fixture
def records():
    return carveout.scenario_records(PACK)


def test_every_scenario_becomes_a_record(records):
    pack = carveout.load_pack(PACK)
    assert len(records) == len(pack.scenarios)
    assert [r["scenario"] for r in records] == [sc.name for sc in pack.scenarios]


def test_rows_carry_the_expected_decision(records):
    # The bundled scenarios pass lint, so L5's comparison must hold for every row.
    assert all(r["matches_expectation"] for r in records)
    for r in records:
        assert r["verdict"] == r["expected_verdict"]


def test_record_shape(records):
    r = records[0]
    assert r["schema"] == "carveout-scenario/1"
    assert r["pack"] == PACK
    assert r["pack_version"] and r["pack_digest"] and r["decision_id"]
    assert set(r) >= {
        "facts",
        "unknown_facts",
        "findings",
        "rules_evaluated",
        "require_approved",
        "source_file",
    }
    # Facts carry the type and the doc from the pack's fact spec, not just the value.
    for fact in r["facts"]:
        assert set(fact) == {"name", "value", "type", "doc"}
        assert fact["value"] is not None
    assert set(r["unknown_facts"]).isdisjoint({f["name"] for f in r["facts"]})


def test_facts_of_a_delegated_pack_are_exported():
    pack = carveout.load_pack("uk-crypto-promotions")
    spec = pack.all_fact_specs()["comm.form"]
    assert "comm.form" not in pack.facts, "only uk-financial-promotion declares it"
    rows = {r["scenario"]: r for r in carveout.scenario_records(pack)}
    supplied = [sc for sc in pack.scenarios if sc.facts.get("comm.form") is not None]
    left_out = [sc for sc in pack.scenarios if sc.facts.get("comm.form") is None]
    assert supplied and left_out, "the pack should have scenarios of both kinds"
    for sc in supplied:
        row = rows[sc.name]
        assert {
            "name": "comm.form",
            "value": sc.facts["comm.form"],
            "type": spec.type,
            "doc": spec.doc,
        } in row["facts"]
        assert "comm.form" not in row["unknown_facts"]
    for sc in left_out:
        row = rows[sc.name]
        assert "comm.form" in row["unknown_facts"]
        assert "comm.form" not in {f["name"] for f in row["facts"]}


def test_every_accepted_fact_is_either_known_or_unknown():
    pack = carveout.load_pack("uk-crypto-promotions")
    for row in carveout.scenario_records(pack):
        names = [f["name"] for f in row["facts"]] + row["unknown_facts"]
        assert sorted(names) == sorted(pack.all_fact_specs())


def test_findings_and_rules_evaluated_carry_sha256_cites(records):
    with_findings = [r for r in records if r["findings"]]
    assert with_findings, "the pack should have a scenario that produces findings"
    for r in with_findings:
        for finding in r["findings"]:
            assert finding["kind"] in {"violation", "escalate"}
            assert finding["title"], "each finding names its rule"
            assert finding["cites"], "each finding cites its provision"
            for cite in finding["cites"]:
                assert cite["id"] and cite["sha256"]
    for r in records:
        for evaluated in r["rules_evaluated"]:
            assert evaluated["id"] and evaluated["title"] is not None


def test_a_pack_with_blocking_lint_errors_is_refused():
    # An unhandled exception marker in a cited provision is a blocking issue, so the
    # engine refuses to decide anything: no row is exported rather than untrustworthy ones.
    provs = [
        provision("t:1", MARKED, markers=[("m1", "unless", "unless the client is a professional")])
    ]
    broken = make_pack([rule(cites=["t:1"])], provisions=provs)
    assert blocking_issues(broken), "the fixture must actually have a blocking issue"
    with pytest.raises(PackInvalid):
        carveout.scenario_records(broken)


def test_cli_prints_one_object_per_line(records):
    result = runner.invoke(app, ["scenarios", PACK])
    assert result.exit_code == 0, result.output
    lines = [line for line in result.output.splitlines() if line.strip()]
    assert len(lines) == len(records)
    rows = [json.loads(line) for line in lines]
    assert [row["scenario"] for row in rows] == [r["scenario"] for r in records]


def test_cli_json_prints_one_array(records):
    result = runner.invoke(app, ["scenarios", PACK, "--json"])
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert isinstance(rows, list)
    assert len(rows) == len(records)


def test_cli_refusal_matches_the_lint_message(monkeypatch):
    provs = [
        provision("t:1", MARKED, markers=[("m1", "unless", "unless the client is a professional")])
    ]
    broken = make_pack([rule(cites=["t:1"])], provisions=provs)
    monkeypatch.setattr("carveout.cli._load", lambda *a, **k: broken)
    result = runner.invoke(app, ["scenarios", "anything"])
    assert result.exit_code == 1
    assert "cannot run scenarios: pack has 1 blocking lint error(s)" in result.output
    # The issues themselves, so the reader does not need a second `carveout lint` run.
    assert "[L1]" in result.output
    assert "not handled by any exception" in result.output
