"""Comparisons use the same inputs on both sides, even when the examples change."""

import json
import shutil

import pytest
from typer.testing import CliRunner

import carveout
from carveout.cli import app

from .conftest import PACKS, REPO, make_pack, rule

runner = CliRunner()
PACK = "us-rule-144"


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("violation", "escalate", "loosened"),
        ("escalate", "compliant", "loosened"),
        ("not_applicable", "escalate", "tightened"),
        ("escalate", "violation", "tightened"),
        ("compliant", "not_applicable", "changed"),
        ("not_applicable", "compliant", "changed"),
        ("violation", "violation", "same"),
    ],
)
def test_compare_verdict_order(old, new, expected):
    from carveout.api import _classify_change

    assert _classify_change(old, new, {}, {}) == expected


def test_compare_findings_even_when_another_violation_remains():
    from carveout.api import _classify_change

    one = {"a": "violation"}
    two = {**one, "b": "escalate"}
    assert _classify_change("violation", "violation", two, one) == "loosened"
    assert _classify_change("violation", "violation", one, two) == "tightened"
    assert _classify_change("violation", "violation", two, {**one, "c": "escalate"}) == "loosened"
    assert _classify_change("violation", "violation", two, {**one, "b": "violation"}) == "tightened"


def test_compare_same_pack_is_deterministic():
    args = ["compare", PACK, PACK, "--json"]
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    assert runner.invoke(app, args).output == first.output
    report = json.loads(first.output)
    assert report == carveout.compare_packs(PACK, carveout.load_pack(PACK))
    assert report["old"] == report["new"]
    assert report["rows"] and all(row["change"] == "same" for row in report["rows"])


def test_compare_relaxed_threshold(tmp_path, monkeypatch):
    monkeypatch.setenv("CARVEOUT_CORPUS_PATH", str(REPO / "vendor/lexcore/corpus"))
    new = shutil.copytree(PACKS / PACK, tmp_path / "new")
    path = new / "rules/144.yaml"
    path.write_text(
        path.read_text().replace("holding.full_months_elapsed, 6", "holding.full_months_elapsed, 5")
    )
    args = ["compare", PACK, str(new)]
    result = runner.invoke(app, [*args, "--json"])
    assert result.exit_code == 3, result.output
    data = json.loads(result.output)
    assert data["old"]["pack_digest"] != data["new"]["pack_digest"]
    row = next(
        r for r in data["rows"] if r["scenario"] == "d: reporting issuer, sold after 5 months"
    )
    assert row["change"] == "loosened"
    assert row["old"]["findings"] == {"us.144.d.holding_period": "violation"}
    assert row["new"]["findings"] == {}
    human = runner.invoke(app, args)
    assert human.exit_code == 3
    for side in ("old", "new"):
        assert data[side]["pack_digest"] in human.output
        assert data[side]["pack_version"] in human.output
    assert row["scenario"] in human.output and "loosened" in human.output


def scenario(name, **facts):
    return {
        "name": name,
        "facts": facts,
        "require_approved": False,
        "expect": {"verdict": "compliant"},
    }


def test_compare_union_and_changed_inputs():
    old = make_pack(
        [rule()], scenarios=[scenario("removed", a=True, b=True), scenario("both", a=True, b=True)]
    )
    new = make_pack(
        [rule(violated="c")],
        scenarios=[scenario("added", a=True, c=True), scenario("both", a=True, c=True)],
    )
    rows = {r["scenario"]: r for r in carveout.compare_packs(old, new)["rows"]}
    assert rows["removed"]["change"] == "only_old"
    assert rows["added"]["change"] == "only_new"
    assert rows["both"]["inputs_changed"]
    assert rows["both"]["old"]["verdict"] == "violation"
    assert rows["both"]["new"]["verdict"] == "escalate"
    assert rows["both"]["change"] == "loosened"


def test_compare_fact_not_declared_by_other_version():
    old = make_pack([rule()], scenarios=[scenario("case", a=True, b=True)])
    new = make_pack([rule(violated="a")], facts={"a": {"type": "bool"}})
    (row,) = carveout.compare_packs(old, new)["rows"]
    assert row["new"]["unknown_facts"] == ["b"]
    assert row["old"]["unknown_facts"] == []


def test_compare_refuses_invalid_pack_even_without_scenarios():
    with pytest.raises(carveout.PackInvalid):
        carveout.compare_packs(make_pack([]), make_pack([rule(cites=["t:missing"])]))


def test_compare_duplicate_names_are_not_silently_overwritten():
    pack = make_pack(
        [rule()], scenarios=[scenario("dup", a=True, b=True), scenario("dup", a=True, b=False)]
    )
    rows = carveout.compare_packs(pack, pack)["rows"]
    assert [(r["scenario"], r["occurrence"], r["old"]["verdict"]) for r in rows] == [
        ("dup", 1, "violation"),
        ("dup", 2, "compliant"),
    ]


def test_compare_scenarios_removed_and_added_on_disk(tmp_path, monkeypatch):
    monkeypatch.setenv("CARVEOUT_CORPUS_PATH", str(REPO / "vendor/lexcore/corpus"))
    new = shutil.copytree(PACKS / PACK, tmp_path / "new")
    path = new / "scenarios/144.yaml"
    name = "d: reporting issuer, sold after 5 months"
    path.write_text(path.read_text().replace(name, "renamed"))
    report = carveout.compare_packs(PACK, new)
    changed = {r["scenario"]: r["change"] for r in report["rows"] if r["change"] != "same"}
    assert changed == {name: "only_old", "renamed": "only_new"}


def test_compare_one_sided_case_can_still_require_review(monkeypatch):
    old = make_pack([rule()], scenarios=[scenario("removed", a=True, b=True)])
    new = make_pack([rule(violated="c")])
    monkeypatch.setattr("carveout.cli._load", lambda name, *_: {"old": old, "new": new}[name])
    result = runner.invoke(app, ["compare", "old", "new", "--json"])
    assert result.exit_code == 3
    (row,) = json.loads(result.output)["rows"]
    assert row["change"] == "only_old" and row["loosened"]


def test_compare_cli_reports_invalid_inputs_as_json(monkeypatch):
    pack = make_pack([rule()], scenarios=[scenario("invalid", typo=True)])
    monkeypatch.setattr("carveout.cli._load", lambda *_: pack)
    result = runner.invoke(app, ["compare", "old", "new", "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["error"]["type"] == "invalid_facts"
