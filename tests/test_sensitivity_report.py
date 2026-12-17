import json
import subprocess
import sys
from pathlib import Path

import pytest
from scripts import boolean_sensitivity, value_sensitivity
from typer.testing import CliRunner

from carveout import sensitivity as sens
from carveout.cli import app
from carveout.dsl import load_pack

RULE144 = "packs/us-rule-144"
REPO = Path(__file__).resolve().parents[1]
runner = CliRunner()


@pytest.fixture(scope="module")
def pack():
    return load_pack(REPO / RULE144)


@pytest.fixture(scope="module")
def report(pack):
    return sens.sensitivity_report(pack)


def facts(report, mode):
    return {r["fact"]: r for r in report["modes"][mode]["facts"]}


def test_report_matches_the_value_csv_for_a_threshold_fact(report, pack):
    """The counts in `carveout report` are the ones in docs/value-sensitivity.md."""
    csv_row = next(
        r
        for r in sens.value_rows(pack)
        if r[:3] == (False, "number", "holding.full_months_elapsed")
    )
    # mode, kind, fact, scenarios, scenarios_changed, trials, changed, reversal, scope, to, from
    row = facts(report, "unapproved")["holding.full_months_elapsed"]
    assert (row["scenarios"], row["trials"], row["changed"], row["reversals"]) == (
        csv_row[3],
        csv_row[5],
        csv_row[6],
        csv_row[7],
    )
    assert (row["scope"], row["to_review"], row["from_review"]) == csv_row[8:11]


def test_report_matches_the_boolean_rows(report, pack):
    for mode, fact, tested, changed, reversal, scope, to_review, from_review in sens.boolean_rows(
        pack
    ):
        row = facts(report, "approved" if mode else "unapproved")[fact]
        assert (row["trials"], row["changed"], row["reversals"]) == (tested, changed, reversal)
        assert (row["scope"], row["to_review"], row["from_review"]) == (
            scope,
            to_review,
            from_review,
        )


def test_report_ranks_by_reversals_and_separates_modes(report):
    assert list(report["modes"]) == ["approved", "unapproved"]
    for mode in report["modes"].values():
        counts = [r["reversals"] for r in mode["facts"]]
        assert counts == sorted(counts, reverse=True)
    assert report["modes"]["approved"]["scenarios"] == 1
    assert report["modes"]["unapproved"]["scenarios"] == 37


def test_scenarios_are_distinct_not_trials(report):
    rows = report["modes"]["unapproved"]["facts"]
    assert all(r["scenarios"] <= 37 and r["scenarios_reversed"] <= r["scenarios"] for r in rows)
    assert any(r["trials"] > r["scenarios"] for r in rows)


def test_untested_facts_are_named(report, pack):
    mode = report["modes"]["approved"]
    tested = {r["fact"] for r in mode["facts"]}
    assert mode["untested"] and not tested & set(mode["untested"])
    assert tested | set(mode["untested"]) == set(pack.all_fact_specs())


def test_report_is_deterministic(report, pack):
    assert sens.sensitivity_report(pack) == report


def test_cli_text_top_and_caveat():
    out = runner.invoke(
        app, ["report", RULE144, "--sensitivity", "--sensitivity-top", "3", "--no-scenarios"]
    )
    assert out.exit_code == 0, out.output
    text = out.output
    assert text.count("Sensitivity, require_approved=") == 2
    assert "holding.full_months_elapsed" in text.split("require_approved=false")[1]
    assert "more facts in --json" in text and "Not tested in any scenario" in text
    assert sens.CAVEAT in text
    shown = [ln for ln in text.splitlines() if ln.startswith("  ") and " boolean " in ln[40:60]]
    assert len(shown) <= 6  # three per mode at most


def test_cli_json_has_all_rows(report):
    out = runner.invoke(
        app,
        ["report", RULE144, "--sensitivity", "--sensitivity-top", "1", "--json", "--no-scenarios"],
    )
    assert out.exit_code == 0, out.output
    assert json.loads(out.output)["sensitivity"] == report


def test_without_the_flag_the_report_is_unchanged():
    plain = runner.invoke(app, ["report", RULE144, "--no-scenarios"]).output
    assert "Sensitivity" not in plain
    assert "sensitivity" not in json.loads(
        runner.invoke(app, ["report", RULE144, "--json", "--no-scenarios"]).output
    )


def test_top_must_be_positive():
    assert runner.invoke(app, ["report", RULE144, "--sensitivity-top", "0"]).exit_code == 2


def test_scripts_still_write_the_csv_the_module_produces(capsys, tmp_path, monkeypatch):
    (tmp_path / "us-rule-144").symlink_to(REPO / RULE144)
    for script in (boolean_sensitivity, value_sensitivity):
        monkeypatch.setattr(script, "PACKS", tmp_path)
    boolean_sensitivity.main()
    lines = capsys.readouterr().out.splitlines()
    assert (
        lines[0] == "pack,require_approved,fact,tested,changed,reversal,scope,to_review,from_review"
    )
    assert len(lines) - 1 == len(list(sens.boolean_rows(load_pack(REPO / RULE144))))


def test_module_imports_without_the_scripts_folder():
    code = (
        "import sys; sys.modules['scripts'] = None; "
        "import carveout.sensitivity, carveout.cli; print('ok')"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "ok"


def test_only_compliant_violation_switches_count_as_reversals(monkeypatch):
    from types import SimpleNamespace

    flipped = iter(["violation", "escalate"])  # first scenario reverses, second enters review
    pack = SimpleNamespace(
        scenarios=[
            SimpleNamespace(
                name=f"s{i}",
                facts={"x": True},
                require_approved=False,
                expect=SimpleNamespace(verdict="compliant"),
            )
            for i in range(2)
        ],
        all_fact_specs=lambda: {"x": SimpleNamespace(type="bool")},
    )

    def check(_pack, facts, require_approved):
        verdict = "compliant" if facts["x"] else next(flipped)
        return SimpleNamespace(verdict=SimpleNamespace(value=verdict))

    monkeypatch.setattr(sens, "check", check)
    monkeypatch.setattr(sens, "probes", lambda _pack: {})
    row = sens.sensitivity_report(pack)["modes"]["unapproved"]["facts"][0]
    assert (row["scenarios"], row["trials"], row["changed"]) == (2, 2, 2)
    assert row["reversals"] == 1 and row["scenarios_reversed"] == 1
    assert row["to_review"] == 1
