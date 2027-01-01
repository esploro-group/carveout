"""carveout demo, guide, the bare-command overview, --version, JSON errors, and the tour data."""

import json
import re
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from carveout.cli import app
from carveout.dsl import load_pack, resolve_pack
from carveout.engine import check
from carveout.tour import STEPS, data_text, step

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("s", STEPS, ids=[s.id for s in STEPS])
def test_tour_step_gives_its_verdict(s):
    d = check(load_pack(resolve_pack(s.pack)), s.facts(), require_approved=s.require_approved)
    assert d.verdict.value == s.expect
    if s.id == "escalate-unknown":
        assert all(f.unknown_facts for f in d.findings)
    if s.id == "escalate-marked":
        assert all(f.marked_exceptions and not f.unknown_facts for f in d.findings)
    if s.id == "delegation":
        assert d.sub_decisions["uk-financial-promotion"].verdict.value == "violation"
    if s.cite:
        assert any(c.id == s.cite for f in d.findings for c in f.cites)


def test_tour_covers_every_verdict():
    assert {s.expect for s in STEPS} == {"compliant", "violation", "escalate", "not_applicable"}


@pytest.mark.parametrize("name", ["eu-mica-promotion.yaml", "rule-144-resale.yaml"])
def test_bundled_examples_match_examples_dir(name):
    assert data_text(name) == (ROOT / "examples" / name).read_text(encoding="utf-8")


def test_bare_command_prints_overview():
    r = runner.invoke(app, [])
    assert r.exit_code == 0
    assert "carveout demo" in r.output and "carveout guide" in r.output
    assert "Draft rules, no legal review" in r.output


def test_version():
    r = runner.invoke(app, ["--version"])
    assert r.exit_code == 0 and r.output.startswith("carveout ")


def test_demo_runs_every_step():
    r = runner.invoke(app, ["demo", "--no-certify"])
    assert r.exit_code == 0, r.output
    for s in STEPS:
        assert s.title in r.output
    assert "UNEXPECTED" not in r.output
    assert "(identical)" in r.output
    assert "issues/1" in r.output  # the facts template is coming


def test_demo_json():
    r = runner.invoke(app, ["demo", "--no-certify", "--json"])
    assert r.exit_code == 0, r.output
    out = json.loads(r.stdout)
    assert out["ok"] is True and out["deterministic_decision_id"] is True
    assert [s["verdict"] for s in out["steps"]] == [s.expect for s in STEPS]


@pytest.mark.parametrize("step_id", ["escalate-unknown", "violation", "nope", ""])
@pytest.mark.parametrize("as_json", [False, True])
def test_demo_step_requires_show_facts(step_id, as_json):
    args = ["demo", "--no-certify", "--step", step_id]
    if as_json:
        args.append("--json")
    r = runner.invoke(app, args)
    assert r.exit_code == 2, r.output
    assert "--step needs --show-facts" in r.stderr
    if as_json:
        error = json.loads(r.stdout)["error"]
        assert error["type"] == "usage"
        assert error["message"] == "--step needs --show-facts"
    else:
        assert r.stdout == ""


def test_demo_show_facts_round_trips_through_check(tmp_path):
    r = runner.invoke(app, ["demo", "--show-facts"])
    assert r.exit_code == 0
    f = tmp_path / "promo.yaml"
    f.write_text(r.stdout)
    r = runner.invoke(
        app, ["check", "uk-financial-promotion", "-f", str(f), "--no-require-approved"]
    )
    assert r.exit_code == 3, r.output
    r = runner.invoke(app, ["demo", "--show-facts", "--step", "escalate-unknown"])
    assert "fpo.a73za.by_registered_person" not in yaml.safe_load(r.stdout)
    assert runner.invoke(app, ["demo", "--show-facts", "--step", "nope"]).exit_code == 2


def test_demo_show_facts_json():
    r = runner.invoke(app, ["demo", "--show-facts", "--json"])
    assert r.exit_code == 0, r.output
    out = json.loads(r.stdout)
    assert out["step"] == "violation"
    assert out["pack"] == step("violation").pack
    assert out["facts"] == step("violation").facts()

    r2 = runner.invoke(app, ["demo", "--show-facts", "--step", "escalate-unknown", "--json"])
    assert r2.exit_code == 0, r2.output
    out2 = json.loads(r2.stdout)
    assert out2["step"] == "escalate-unknown"
    assert out2["pack"] == step("escalate-unknown").pack
    assert out2["facts"] == step("escalate-unknown").facts()


def test_guide_text_and_json_cover_every_command():
    registered = {c.name or c.callback.__name__.replace("_", "-") for c in app.registered_commands}
    registered = {"check" if n == "check-cmd" else n for n in registered}
    registered = {"certify" if n == "certify-cmd" else n for n in registered}
    r = runner.invoke(app, ["guide", "--json"])
    assert r.exit_code == 0
    g = json.loads(r.stdout)
    assert {c["name"] for c in g["commands"]} == registered
    assert {k: v["exit"] for k, v in g["verdicts"].items()} == {
        "compliant": 0,
        "violation": 3,
        "escalate": 4,
        "not_applicable": 5,
    }
    text = runner.invoke(app, ["guide"]).output
    for name in registered:
        assert f"carveout {name}" in text


def test_guide_lists_every_json_error_type_the_cli_can_emit():
    # Every kind="..." the CLI passes to _fail, plus the two kinds that are not
    # written that way: "usage" (positional) and "pack_not_found" (chosen in _load).
    cli_source = (ROOT / "src" / "carveout" / "cli.py").read_text(encoding="utf-8")
    kinds = set(re.findall(r'kind="([a-z_]+)"', cli_source)) | {"usage", "pack_not_found"}
    r = runner.invoke(app, ["guide", "--json"])
    assert r.exit_code == 0
    json_output = json.loads(r.stdout)["json_output"]
    for kind in sorted(kinds):
        assert kind in json_output, f"guide does not list the {kind} error type"


@pytest.mark.parametrize(
    "args,kind",
    [
        (["check", "no-such-pack", "-f", "x.yaml"], "pack_not_found"),
        (["explain", "us-rule-144", "no.such.rule"], "rule_not_found"),
        (["lint", "no-such-pack"], "pack_not_found"),
        (["report", "no-such-pack"], "pack_not_found"),
    ],
)
def test_json_errors_are_json_on_stdout(args, kind):
    r = runner.invoke(app, [*args, "--json"])
    assert r.exit_code == 1
    assert json.loads(r.stdout)["error"]["type"] == kind


def test_json_error_for_bad_facts(tmp_path):
    f = tmp_path / "f.yaml"
    f.write_text("no.such.fact: true\n")
    r = runner.invoke(app, ["check", "us-rule-144", "-f", str(f), "--json"])
    assert r.exit_code == 1
    err = json.loads(r.stdout)["error"]
    assert err["type"] == "invalid_facts" and "no.such.fact" in err["message"]


def test_packs_json_shape():
    r = runner.invoke(app, ["packs", "--json"])
    packs = {p["id"]: p for p in json.loads(r.stdout)}
    assert len(packs) >= 11
    p = packs["uk-crypto-promotions"]
    assert p["delegates"] == ["uk-financial-promotion"] and p["rules"] > 0 and p["title"]
