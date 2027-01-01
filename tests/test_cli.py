import json
import subprocess
import sys
from importlib.metadata import requires

import pytest
import yaml
from typer.testing import CliRunner

from carveout.cli import app
from carveout.dsl import load_facts_yaml

from .conftest import PACKS

runner = CliRunner()
UK = str(PACKS / "uk-crypto-promotions")


@pytest.fixture
def uk_facts(uk_pack):
    sc = next(s for s in uk_pack.scenarios if s.name.startswith("S03 UK"))
    return sc.facts


def write(tmp_path, facts):
    f = tmp_path / "facts.yaml"
    f.write_text(yaml.safe_dump(facts))
    return str(f)


def test_lint_help_lists_all_rule_codes():
    r = runner.invoke(app, ["lint", "--help"])
    assert r.exit_code == 0, r.output
    for code in ("L1", "L2", "L3", "L4", "L5", "L6"):
        assert code in r.output


def test_lint_ok_and_json():
    r = runner.invoke(app, ["lint", UK])
    assert r.exit_code == 0, r.output
    assert "0 error(s) - OK" in r.output
    r = runner.invoke(app, ["lint", "uk-crypto-promotions", "--json"])
    assert r.exit_code == 0 and json.loads(r.output)["ok"] is True


def test_lint_failure_exit_code(tmp_path):
    pk = tmp_path / "bad"
    (pk / "rules").mkdir(parents=True)
    (pk / "pack.yaml").write_text(
        yaml.safe_dump(
            {"pack": "bad", "version": "0", "title": "t", "facts": {"a": {"type": "bool"}}}
        )
    )
    (pk / "rules" / "r.yaml").write_text(
        yaml.safe_dump(
            [{"id": "r1", "title": "t", "cites": ["x:1"], "applies": "a", "violated": "a"}]
        )
    )
    r = runner.invoke(app, ["lint", str(pk)])
    assert r.exit_code == 1
    assert "r.yaml: r1: [L2] citation 'x:1' does not resolve" in r.output


def test_check_exit_codes(tmp_path, uk_facts):
    f = write(tmp_path, uk_facts)
    r = runner.invoke(app, ["check", UK, "--facts", f, "--no-require-approved"])
    assert r.exit_code == 3, r.output
    assert "verdict: VIOLATION" in r.output and "restricted_investor_cap" in r.output
    r = runner.invoke(app, ["check", UK, "--facts", f])
    assert r.exit_code == 4 and "verdict: ESCALATE" in r.output
    r = runner.invoke(app, ["check", UK, "--facts", f, "--json", "--no-require-approved"])
    rec = json.loads(r.output)
    assert rec["verdict"] == "violation" and len(rec["decision_id"]) == 64
    na = write(tmp_path, {"promo.targets_gb": True, "product.kind": "security"})
    r = runner.invoke(app, ["check", UK, "-f", na])
    assert r.exit_code == 5 and "NOT_APPLICABLE" in r.output


def test_check_compliant_exits_zero(tmp_path, uk_pack):
    sc = next(s for s in uk_pack.scenarios if s.name.startswith("S05 UK"))
    r = runner.invoke(app, ["check", UK, "-f", write(tmp_path, sc.facts), "--no-require-approved"])
    assert r.exit_code == 0 and "verdict: COMPLIANT" in r.output


def test_check_escalate_lists_unknowns(tmp_path):
    f = write(tmp_path, {"product.kind": "qualifying_cryptoasset"})
    r = runner.invoke(app, ["check", UK, "-f", f])
    assert r.exit_code == 4 and "scope unknown" in r.output


def test_check_duplicate_fact_paths(tmp_path):
    facts = {
        "sale": {"relies_on_rule_144": True},
        "securities": {"restricted": False},
        "seller": {"affiliate": True},
        "seller.affiliate": False,
    }
    path = tmp_path / "facts.json"
    path.write_text(json.dumps(facts))
    r = runner.invoke(app, ["check", "us-rule-144", "-f", str(path), "--json"])
    assert r.exit_code == 1
    error = json.loads(r.stdout)["error"]
    assert error["type"] == "invalid_facts"
    assert "fact 'seller.affiliate' is given more than once" in error["message"]


@pytest.mark.parametrize(
    "source",
    [
        "<<: &base {sale.relies_on_rule_144: true, seller.affiliate: true, "
        "securities.restricted: true}\nsecurities.restricted: false\n",
        "<<: [{sale.relies_on_rule_144: true, seller.affiliate: true}, "
        "{sale.relies_on_rule_144: false, securities.restricted: false}]\n",
    ],
)
def test_check_yaml_merge_precedence(tmp_path, source):
    merged = tmp_path / "merged.yaml"
    merged.write_text(source)
    flat = write(
        tmp_path,
        {"sale.relies_on_rule_144": True, "seller.affiliate": True, "securities.restricted": False},
    )
    expected = runner.invoke(app, ["check", "us-rule-144", "-f", flat, "--json"])
    actual = runner.invoke(app, ["check", "us-rule-144", "-f", str(merged), "--json"])
    assert actual.exit_code == expected.exit_code == 4, actual.output
    for field in ("inputs", "verdict", "findings", "unapproved_rules"):
        assert json.loads(actual.stdout)[field] == json.loads(expected.stdout)[field]


def test_yaml_merge_matches_safe_load_for_explicit_override():
    source = "<<: &base {alpha: 1, beta: 2}\nalpha: 3\n"
    assert load_facts_yaml(source) == yaml.safe_load(source) == {"alpha": 3, "beta": 2}


@pytest.mark.parametrize(
    "source",
    [
        "<<: {a: 1}\na: 2\na: 3\n",
        "<<: {a: 1, a: 2}\n",
        "<<: [{a: 1}, {b: 2, b: 3}]\n",
        "nested: {<<: {x: 1, x: 2}, y: 3}\n",
        "outer: {<<: {<<: {a: 1, a: 2}, b: 1}, c: 2}\n",
        '"<<": 1\n"<<": 2\n',
        "=: 1\n'=': 2\n",
        '{"a": 1, "a": 2}',
    ],
)
def test_yaml_merge_does_not_hide_duplicate_explicit_keys(source):
    with pytest.raises(yaml.constructor.ConstructorError, match="duplicate key"):
        load_facts_yaml(source)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "source: &base {<<: {x: 1}, x: 2}\nfirst: {<<: *base}\nsecond: {<<: *base, x: 3}\n",
            {"source": {"x": 2}, "first": {"x": 2}, "second": {"x": 3}},
        ),
        (
            "first: {<<: &base {<<: {x: 1}, x: 2}}\nsecond: *base\n",
            {"first": {"x": 2}, "second": {"x": 2}},
        ),
        (
            "nested: {<<: [{x: 1, y: 2}, {x: 3, z: 4}], x: 5}\n",
            {"nested": {"x": 5, "y": 2, "z": 4}},
        ),
        ("<<: [{x: 1}, {x: 2}]\n", {"x": 1}),
        ("x: 5\n<<: {x: 1, y: 2}\n", {"x": 5, "y": 2}),
        ('"<<": 1\nnormal: 2\n', {"<<": 1, "normal": 2}),
        ("=: 1\nnormal: 2\n", {"=": 1, "normal": 2}),
    ],
)
def test_yaml_merge_precedence_and_reused_anchors(source, expected):
    assert load_facts_yaml(source) == expected


@pytest.mark.parametrize("source", ["<<: 1\n", "<<: [{x: 1}, 2]\n", "&self {<<: *self}\n"])
def test_yaml_merge_rejects_invalid_sources(source):
    with pytest.raises(yaml.constructor.ConstructorError):
        load_facts_yaml(source)


def test_check_bad_input(tmp_path):
    r = runner.invoke(app, ["check", UK, "-f", write(tmp_path, {"nope": 1})])
    assert r.exit_code == 1 and "invalid facts" in r.output
    bad = tmp_path / "list.yaml"
    bad.write_text("- 1\n")
    assert runner.invoke(app, ["check", UK, "-f", str(bad)]).exit_code == 1
    assert runner.invoke(app, ["check", UK, "-f", str(tmp_path / "missing.yaml")]).exit_code == 1
    assert runner.invoke(app, ["check", "no-such-pack", "-f", str(bad)]).exit_code == 1
    empty = tmp_path / "empty.yaml"
    empty.write_text("")
    assert runner.invoke(app, ["check", UK, "-f", str(empty)]).exit_code == 4

    dup_yaml = tmp_path / "dup.yaml"
    dup_yaml.write_text("promo.targets_gb: true\npromo.targets_gb: false\n")
    r_dup_yaml = runner.invoke(app, ["check", UK, "-f", str(dup_yaml)])
    assert r_dup_yaml.exit_code == 1 and "duplicate key" in r_dup_yaml.output

    dup_nested = tmp_path / "dup_nested.yaml"
    dup_nested.write_text("promo:\n  targets_gb: true\n  targets_gb: false\n")
    assert runner.invoke(app, ["check", UK, "-f", str(dup_nested)]).exit_code == 1

    dup_json = tmp_path / "dup.json"
    dup_json.write_text('{"promo.targets_gb": true, "promo.targets_gb": false}')
    r_dup_json = runner.invoke(app, ["check", UK, "-f", str(dup_json), "--json"])
    assert r_dup_json.exit_code == 1
    assert json.loads(r_dup_json.stdout)["error"]["type"] == "invalid_facts"


def test_explain():
    r = runner.invoke(app, ["explain", UK, "uk.perg.8.37.unauthorised_communicator"])
    assert r.exit_code == 0, r.output
    assert "fca:PERG 8.37" in r.output
    assert "s21-not-breached-per-uk-financial-promotion [encoded]" in r.output
    assert "verdict(uk-financial-promotion) = compliant" in r.output
    assert "sha256" in r.output
    r = runner.invoke(app, ["explain", UK, "uk.cobs.4.12A.13R.missing_warning", "--json"])
    assert json.loads(r.output)["cites"][0]["resolved"] is True
    assert runner.invoke(app, ["explain", UK, "no.such.rule"]).exit_code == 1


def test_report():
    r = runner.invoke(app, ["report", UK])
    assert r.exit_code == 0, r.output
    assert "Rules: 14" in r.output and "marked" in r.output and "unhandled: 0" in r.output
    rep = json.loads(runner.invoke(app, ["report", UK, "--json", "--no-scenarios"]).output)
    assert rep["scenarios"] is None and rep["unhandled_markers"] == []


def test_report_blocking_lint_marks_scenarios_not_run(tmp_path):
    pk = tmp_path / "bad"
    (pk / "rules").mkdir(parents=True)
    (pk / "scenarios").mkdir(parents=True)
    (pk / "pack.yaml").write_text(
        yaml.safe_dump(
            {"pack": "bad", "version": "0", "title": "t", "facts": {"a": {"type": "bool"}}}
        )
    )
    (pk / "rules" / "r.yaml").write_text(
        yaml.safe_dump(
            [{"id": "r1", "title": "t", "cites": ["x:1"], "applies": "a", "violated": "a"}]
        )
    )
    (pk / "scenarios" / "s.yaml").write_text(
        yaml.safe_dump(
            [
                {"name": "one", "facts": {"a": True}, "expect": {"verdict": "violation"}},
                {"name": "two", "facts": {"a": False}, "expect": {"verdict": "not_applicable"}},
            ]
        )
    )

    rep_json = json.loads(runner.invoke(app, ["report", str(pk), "--json"]).output)
    assert rep_json["scenarios"] == {"total": 2, "failing": 0, "run": False}

    rep_text = runner.invoke(app, ["report", str(pk)]).output
    assert "not run" in rep_text
    assert "failing: 1" not in rep_text

    clean = json.loads(runner.invoke(app, ["report", UK, "--json"]).output)
    assert clean["scenarios"]["run"] is True
    assert clean["scenarios"]["failing"] == 0


def test_report_summary():
    args = ["report", str(PACKS / "eu-mica-crypto")]
    full = runner.invoke(app, args)
    summary = runner.invoke(app, [*args, "--summary"])
    assert full.exit_code == 0, full.output
    assert summary.exit_code == 0, summary.output
    assert "handles [" in full.output
    assert "handles [" not in summary.output
    assert "Exception markers in cited provisions" in summary.output
    assert len(summary.output.splitlines()) <= 20
    assert summary.output.splitlines() == [
        line for line in full.output.splitlines() if not line.startswith("    ")
    ]


def test_report_summary_keeps_diagnostics(monkeypatch):
    from carveout.cli import pack_report

    def with_diagnostics(pack, **kwargs):
        rep = pack_report(pack, **kwargs)
        rep["unhandled_markers"] = [
            {"rule": "r1", "marker": "m1", "kind": "exception", "text": "unless exempt"}
        ]
        rep["lint"] = [
            {
                "severity": "error",
                "file": "rules.yaml",
                "rule_id": "r1",
                "code": "L1",
                "message": "missing exception",
            }
        ]
        return rep

    monkeypatch.setattr("carveout.cli.pack_report", with_diagnostics)
    result = runner.invoke(app, ["report", UK, "--summary", "--no-scenarios"])
    assert result.exit_code == 0, result.output
    assert "r1: m1 (exception) 'unless exempt'" in result.output
    assert "rules.yaml: r1: [L1] missing exception" in result.output
    assert "Scenarios:" not in result.output


def test_report_summary_preserves_json():
    args = ["report", UK, "--json", "--no-scenarios"]
    full = runner.invoke(app, args)
    summary = runner.invoke(app, [*args, "--summary"])
    assert summary.exit_code == full.exit_code == 0
    assert json.loads(summary.output) == json.loads(full.output)


def test_packs_listing():
    r = runner.invoke(app, ["packs"])
    assert "uk-crypto-promotions" in r.output
    assert any(
        p["id"] == "uk-crypto-promotions"
        for p in json.loads(runner.invoke(app, ["packs", "--json"]).output)
    )


def test_check_shows_delegated_decisions(tmp_path, uk_pack):
    sc = next(
        s for s in uk_pack.scenarios if s.name.startswith("delegation: MLR-registered business")
    )
    r = runner.invoke(app, ["check", UK, "-f", write(tmp_path, sc.facts), "--no-require-approved"])
    assert r.exit_code == 0, r.output
    assert "delegated: uk-financial-promotion 0.1.0 -> compliant" in r.output


def test_export_lean_without_build(tmp_path):
    out = tmp_path / "lean"
    r = runner.invoke(app, ["export-lean", UK, str(out), "--json"])
    assert r.exit_code == 0, r.output
    summary = json.loads(r.output)
    assert summary["subpacks"] == ["uk-financial-promotion"]
    pack_lean = (out / "CarveoutPack" / "Pack.lean").read_text()
    assert "«pack:uk-financial-promotion»" in pack_lean
    assert (out / "Lexcore" / "Theorems.lean").is_file() and (out / "lakefile.toml").is_file()
    assert runner.invoke(app, ["export-lean", "no-such-pack", str(out)]).exit_code == 1


def test_mcp_is_optional_extra_in_package_metadata():
    reqs = requires("carveout") or []
    mcp_reqs = [r for r in reqs if r.split(";")[0].strip().lower().startswith("mcp")]
    assert mcp_reqs, "expected mcp dependency in package metadata"
    assert all("extra ==" in r for r in mcp_reqs), mcp_reqs


def test_carveout_check_works_without_mcp():
    code = (
        "import sys\n"
        "class _BlockMcp:\n"
        "    def find_spec(self, name, *a, **kw):\n"
        "        if name == 'mcp' or name.startswith('mcp.'):\n"
        "            raise ModuleNotFoundError(\"No module named 'mcp'\")\n"
        "sys.meta_path.insert(0, _BlockMcp())\n"
        "import carveout\n"
        "p = carveout.load_pack('us-rule-144')\n"
        "d = carveout.check(p, {'seller.affiliate': False})\n"
        "assert d.verdict.value == 'escalate'\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_cli_mcp_without_extra_shows_install_hint(monkeypatch):
    monkeypatch.delitem(sys.modules, "carveout.mcp_server", raising=False)
    for name in list(sys.modules):
        if name == "mcp" or name.startswith("mcp."):
            monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setitem(sys.modules, "mcp", None)

    r = runner.invoke(app, ["mcp"])
    assert r.exit_code == 1
    assert "carveout[mcp]" in r.output


def test_check_pack_digest_pin(tmp_path, uk_pack):
    from carveout.provenance import pack_digest

    sc = next(s for s in uk_pack.scenarios if s.name.startswith("S05 UK"))
    f = write(tmp_path, sc.facts)
    digest = pack_digest(uk_pack)

    ok = runner.invoke(
        app, ["check", UK, "-f", f, "--no-require-approved", "--pack-digest", digest]
    )
    assert ok.exit_code == 0, ok.output
    assert "verdict: COMPLIANT" in ok.output

    wrong = "f" * 64
    bad = runner.invoke(
        app, ["check", UK, "-f", f, "--no-require-approved", "--pack-digest", wrong]
    )
    assert bad.exit_code == 1
    assert wrong in bad.output and digest in bad.output

    bad_json = runner.invoke(
        app, ["check", UK, "-f", f, "--no-require-approved", "--pack-digest", wrong, "--json"]
    )
    assert bad_json.exit_code == 1
    payload = json.loads(bad_json.stdout)
    assert payload["error"]["type"] == "pack_digest_mismatch"
    assert wrong in payload["error"]["message"] and digest in payload["error"]["message"]


def test_check_misspelled_fact_still_fails(tmp_path):
    f = write(tmp_path, {"seller.afiliate": False})
    r = runner.invoke(app, ["check", "us-rule-144", "-f", f])
    assert r.exit_code == 1
    assert "did you mean 'seller.affiliate'?" in r.output


def test_explain_misspelled_rule_suggests_close_ids():
    r = runner.invoke(app, ["explain", "us-rule-144", "us.144.d.holding_perod"])
    assert r.exit_code == 1
    assert "us.144.d.holding_period" in r.output
    assert "carveout report us-rule-144" in r.output


def test_check_non_utf8_facts_is_invalid_facts(tmp_path):
    facts = tmp_path / "facts.yaml"
    facts.write_bytes(b"\xff\xfe not utf-8")
    r = runner.invoke(app, ["check", UK, "-f", str(facts), "--json"])
    assert r.exit_code == 1, r.output
    assert json.loads(r.stdout)["error"]["type"] == "invalid_facts"
    assert "Traceback" not in r.output


def test_check_deeply_nested_facts_is_invalid_facts(tmp_path):
    facts = tmp_path / "facts.yaml"
    facts.write_text("x: " + "{a: " * 5000 + "1" + "}" * 5000 + "\n")
    r = runner.invoke(app, ["check", UK, "-f", str(facts), "--json"])
    assert r.exit_code == 1, r.output
    assert json.loads(r.stdout)["error"]["type"] == "invalid_facts"
    assert "Traceback" not in r.output


def test_check_impossible_date_facts_is_invalid_facts(tmp_path):
    facts = tmp_path / "facts.yaml"
    facts.write_text("some.fact: 2026-02-30\n")
    r = runner.invoke(app, ["check", UK, "-f", str(facts), "--json"])
    assert r.exit_code == 1, r.output
    payload = json.loads(r.stdout)
    assert payload["error"]["type"] == "invalid_facts"
    assert "Traceback" not in r.output
