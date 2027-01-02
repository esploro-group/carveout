import json
import shutil
from pathlib import Path

import anyio
import pytest
import yaml

from carveout import mcp_server


def call(name, args):
    async def go():
        return await mcp_server.server.call_tool(name, args)

    res = anyio.run(go)
    assert not getattr(res, "is_error", False), res
    if getattr(res, "structured_content", None) is not None:
        sc = res.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    return json.loads(res.content[0].text)


def test_tools_are_registered_read_only():
    async def go():
        return await mcp_server.server.list_tools()

    tools = {t.name: t for t in anyio.run(go)}
    assert set(tools) == {
        "check_action",
        "describe_facts",
        "explain_rule",
        "list_packs",
        "lint_pack",
    }
    for t in tools.values():
        a = t.annotations
        assert a.read_only_hint is True and a.destructive_hint is False
        assert a.idempotent_hint is True and a.open_world_hint is False


def test_check_action():
    rec = call(
        "check_action",
        {
            "pack": "uk-crypto-promotions",
            "facts": {"promo.targets_gb": True, "product.kind": "security"},
        },
    )
    assert rec["verdict"] == "not_applicable"
    rec = call(
        "check_action",
        {
            "pack": "uk-crypto-promotions",
            "facts": {"product.kind": "qualifying_cryptoasset"},
            "require_approved": False,
        },
    )
    assert rec["verdict"] == "escalate"


def test_explain_list_lint():
    info = call(
        "explain_rule",
        {"pack": "uk-crypto-promotions", "rule_id": "uk.cobs.4.12A.13R.missing_warning"},
    )
    assert info["cites"][0]["id"] == "fca:COBS 4.12A.13R"
    packs = call("list_packs", {})
    assert any(p["id"] == "uk-crypto-promotions" for p in packs)
    lint = call("lint_pack", {"pack": "uk-crypto-promotions"})
    assert lint["ok"] is True


# --- issue #28: pack ids only, no server paths in errors or results ----------------------------


def call_error(name, args) -> str:
    from mcp.server.mcpserver.exceptions import ToolError

    async def go():
        return await mcp_server.server.call_tool(name, args)

    with pytest.raises(ToolError) as ei:
        anyio.run(go)
    return str(ei.value)


def _assert_no_server_paths(text: str) -> None:
    root = str(Path(__file__).resolve().parents[1])
    assert root not in text
    assert str(Path.home()) not in text


@pytest.mark.parametrize(
    "pack",
    [
        str(Path(__file__).resolve().parent / "lean" / "fixtures" / "synthetic"),
        "../packs/us-rule-144",
        "packs/us-rule-144",
        "./us-rule-144",
        "..",
        "us-rule-144/../us-reg-d",
        "C:\\packs\\us-rule-144",
        "",
    ],
)
def test_mcp_rejects_paths(pack):
    for tool, extra in [
        ("lint_pack", {}),
        ("describe_facts", {}),
        ("check_action", {"facts": {}}),
        ("explain_rule", {"rule_id": "us.144.d.holding_period"}),
    ]:
        msg = call_error(tool, {"pack": pack, **extra})
        assert "bare pack id" in msg or "not found" in msg
        _assert_no_server_paths(msg)


def test_mcp_unknown_pack_lists_ids_not_dirs():
    msg = call_error("lint_pack", {"pack": "no-such-pack"})
    assert "not found" in msg and "us-rule-144" in msg
    _assert_no_server_paths(msg)


def test_check_action_duplicate_fact_paths():
    facts = {"seller": {"affiliate": True}, "seller.affiliate": False}
    msg = call_error("check_action", {"pack": "us-rule-144", "facts": facts})
    assert "fact 'seller.affiliate' is given more than once" in msg
    _assert_no_server_paths(msg)


def test_mcp_errors_and_results_have_no_server_paths():
    msg = call_error("explain_rule", {"pack": "us-rule-144", "rule_id": "no.such.rule"})
    assert "no.such.rule" in msg
    _assert_no_server_paths(msg)
    msg = call_error("check_action", {"pack": "us-rule-144", "facts": {"no.such.fact": True}})
    assert "no.such.fact" in msg
    _assert_no_server_paths(msg)
    info = call("explain_rule", {"pack": "us-rule-144", "rule_id": "us.144.d.holding_period"})
    assert info["file"] == "packs/us-rule-144/rules/144.yaml"
    _assert_no_server_paths(json.dumps(info))
    _assert_no_server_paths(json.dumps(call("lint_pack", {"pack": "uk-crypto-promotions"})))
    _assert_no_server_paths(json.dumps(call("list_packs", {})))


def test_redact_keeps_provision_ids():
    from carveout.safety import redact

    pid = "legislation-uk:ukpga/2000/8/section/21(1)"
    assert redact(f"cites {pid}") == f"cites {pid}"
    assert redact("cannot read '/srv/secret/packs/x/pack.yaml'") == "cannot read '<path>'"


def test_redact_normalizes_windows_relative_paths(monkeypatch):
    from carveout import safety

    monkeypatch.setattr(
        safety,
        "_roots",
        lambda: [
            (r"C:\work\carveout" + "\\", ""),
            (r"C:\work\carveout", "."),
            (r"C:\Users\dev" + "\\", "<path>/"),
        ],
    )
    assert (
        safety.redact(r"C:\work\carveout\packs\uk-financial-promotion\rules\fsma-s21.yaml")
        == "packs/uk-financial-promotion/rules/fsma-s21.yaml"
    )
    assert (
        safety.redact(r"cannot read 'C:\work\carveout\corpus\en\doc.txt': invalid")
        == "cannot read 'corpus/en/doc.txt': invalid"
    )
    assert safety.redact(r"C:\Users\dev\work\pack.yaml") == "<path>/work/pack.yaml"
    assert safety.redact(r"D:\secret\packs\x\pack.yaml") == "<path>"


def test_mcp_rejects_oversized_facts():
    from carveout.safety import MAX_FACTS_BYTES

    big = {"product.kind": "x" * (MAX_FACTS_BYTES + 1)}
    msg = call_error("check_action", {"pack": "uk-crypto-promotions", "facts": big})
    assert "facts are too large" in msg and f"{MAX_FACTS_BYTES:,}" in msg
    _assert_no_server_paths(msg)


def test_mcp_facts_limit_is_measured_as_json(monkeypatch):
    from carveout import safety

    facts = {"product.kind": "qualifying_cryptoasset"}
    size = len(json.dumps(facts, separators=(",", ":")).encode())
    monkeypatch.setattr(safety, "MAX_FACTS_BYTES", size)
    rec = call(
        "check_action", {"pack": "uk-crypto-promotions", "facts": facts, "require_approved": False}
    )
    assert rec["verdict"] == "escalate"
    monkeypatch.setattr(safety, "MAX_FACTS_BYTES", size - 1)
    msg = call_error("check_action", {"pack": "uk-crypto-promotions", "facts": facts})
    assert f"facts are too large: {size:,} bytes" in msg


def test_facts_nested_too_deeply_are_refused():
    from carveout.safety import check_facts_size

    deep: dict = {}
    node = deep
    for _ in range(100_000):
        node["a"] = {}
        node = node["a"]
    with pytest.raises(ValueError, match="nested too deeply"):
        check_facts_size(deep)


def test_mcp_cache_reuses_loaded_pack(monkeypatch):
    monkeypatch.setattr(mcp_server, "_PACK_CACHE", {})
    calls: list[Path] = []
    real_load = mcp_server.load_pack

    def counting_load(path, *args, **kwargs):
        calls.append(Path(path))
        return real_load(path, *args, **kwargs)

    monkeypatch.setattr(mcp_server, "load_pack", counting_load)

    call("list_packs", {})
    initial_loads = len(calls)
    assert initial_loads >= 1
    calls.clear()

    call(
        "check_action",
        {
            "pack": "us-rule-144",
            "facts": {"seller.affiliate": False},
        },
    )
    call("explain_rule", {"pack": "us-rule-144", "rule_id": "us.144.d.holding_period"})
    call("lint_pack", {"pack": "us-rule-144"})
    assert calls == []


def test_mcp_lists_folder_id(tmp_path, monkeypatch):
    src_pack = Path(__file__).resolve().parents[1] / "packs" / "us-rule-144"
    dst_packs = tmp_path / "packs"
    dst_pack = dst_packs / "my-fork"
    shutil.copytree(src_pack, dst_pack)
    corpus_src = Path(__file__).resolve().parents[1] / "vendor" / "lexcore" / "corpus"
    shutil.copytree(corpus_src, tmp_path / "vendor" / "lexcore" / "corpus")
    monkeypatch.setenv("CARVEOUT_PACKS_PATH", str(dst_packs))
    monkeypatch.setattr(mcp_server, "_PACK_CACHE", {})

    assert any(
        p["id"] == "my-fork" and p.get("pack") == "us-rule-144" for p in call("list_packs", {})
    )
    result = call("check_action", {"pack": "my-fork", "facts": {"seller.affiliate": False}})
    assert result["verdict"] == "escalate"


def test_mcp_cache_invalidates_when_pack_files_change(tmp_path, monkeypatch):
    src_pack = Path(__file__).resolve().parents[1] / "packs" / "us-rule-144"
    dst_packs = tmp_path / "packs"
    dst_pack = dst_packs / "us-rule-144"
    shutil.copytree(src_pack, dst_pack)
    corpus_src = Path(__file__).resolve().parents[1] / "vendor" / "lexcore" / "corpus"
    shutil.copytree(corpus_src, tmp_path / "vendor" / "lexcore" / "corpus")
    monkeypatch.setenv("CARVEOUT_PACKS_PATH", str(dst_packs))
    monkeypatch.setattr(mcp_server, "_PACK_CACHE", {})

    calls: list[Path] = []
    real_load = mcp_server.load_pack

    def counting_load(path, *args, **kwargs):
        calls.append(Path(path))
        return real_load(path, *args, **kwargs)

    monkeypatch.setattr(mcp_server, "load_pack", counting_load)

    call(
        "check_action",
        {"pack": "us-rule-144", "facts": {"seller.affiliate": False}},
    )
    assert len(calls) == 1
    call(
        "check_action",
        {"pack": "us-rule-144", "facts": {"seller.affiliate": False}},
    )
    assert len(calls) == 1

    pack_yaml = dst_pack / "pack.yaml"
    pack_yaml.write_text(
        pack_yaml.read_text(encoding="utf-8") + "\n# edited to invalidate cache\n",
        encoding="utf-8",
    )

    call(
        "check_action",
        {"pack": "us-rule-144", "facts": {"seller.affiliate": False}},
    )
    assert len(calls) == 2


RULE_144_NON_AFFILIATE = {
    "sale.relies_on_rule_144": True,
    "seller.affiliate": False,
    "securities.restricted": True,
    "seller.capacity": "other",
    "issuer.reporting_90d": True,
    "issuer.reporting": True,
    "issuer.filed_reports_12m": True,
    "issuer.xbrl_submitted_12m": True,
    "holding.full_months_elapsed": 8,
    "issuer.shell_status": "never_shell",
    "sale.part_of_evasion_plan": False,
}


def _copy_rule_144(tmp_path, monkeypatch) -> tuple[Path, Path]:
    """A copy of us-rule-144 and the vendored corpus, served from a fresh MCP cache."""
    repo = Path(__file__).resolve().parents[1]
    dst_pack = tmp_path / "packs" / "us-rule-144"
    shutil.copytree(repo / "packs" / "us-rule-144", dst_pack)
    corpus = tmp_path / "vendor" / "lexcore" / "corpus"
    shutil.copytree(repo / "vendor" / "lexcore" / "corpus", corpus)
    monkeypatch.setenv("CARVEOUT_PACKS_PATH", str(tmp_path / "packs"))
    monkeypatch.delenv("CARVEOUT_CORPUS_PATH", raising=False)
    monkeypatch.setattr(mcp_server, "_PACK_CACHE", {})
    return dst_pack, corpus


def _amend_provision(corpus: Path, provision_id: str) -> None:
    """Change a provision's text (and its recorded hash), as a corpus refresh would."""
    from carveout.provenance import text_sha256

    path = corpus / "ecfr" / "17-CFR-230.144.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    (row,) = [r for r in rows if r["id"] == provision_id]
    row["text"] += " (amended)"
    row["sha256"] = text_sha256(row["text"])
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_mcp_cache_invalidates_when_cited_corpus_changes(tmp_path, monkeypatch):
    from carveout.dsl import load_pack
    from carveout.engine import check

    dst_pack, corpus = _copy_rule_144(tmp_path, monkeypatch)
    args = {"pack": "us-rule-144", "facts": RULE_144_NON_AFFILIATE}
    before = call("check_action", args)

    _amend_provision(corpus, "ecfr:17-CFR-230.144(d)(1)(ii)")

    after = call("check_action", args)
    fresh = check(load_pack(dst_pack), RULE_144_NON_AFFILIATE).to_record()
    assert after["pack_digest"] != before["pack_digest"]
    assert after["pack_digest"] == fresh["pack_digest"]
    assert after["decision_id"] == fresh["decision_id"]


def test_mcp_approved_rule_drops_to_draft_when_cited_text_changes(tmp_path, monkeypatch):
    """An approved rule whose cited text changed no longer counts as approved, even when the
    pack was loaded (and cached) before the change."""
    from carveout.dsl import load_pack

    dst_pack, corpus = _copy_rule_144(tmp_path, monkeypatch)
    rules_file = dst_pack / "rules" / "144.yaml"
    index = load_pack(dst_pack).corpus_index
    rules = yaml.safe_load(rules_file.read_text(encoding="utf-8"))
    for rule in rules:
        cites = list(rule["cites"])
        for ex in rule.get("exceptions") or []:
            cites += [c for c in ex.get("cites") or [] if c not in cites]
        rule["status"] = "approved"
        rule["review"] = {"by": "test", "at": "2027-01-01", "notes": None}
        rule["cited_sha256"] = {c: index.sha256_of(c) for c in cites}
    rules_file.write_text(yaml.safe_dump(rules, sort_keys=False), encoding="utf-8")

    args = {"pack": "us-rule-144", "facts": RULE_144_NON_AFFILIATE}
    assert call("check_action", args)["verdict"] == "compliant"

    _amend_provision(corpus, "ecfr:17-CFR-230.144(d)(1)(ii)")

    after = call("check_action", args)
    assert after["verdict"] == "escalate"
    assert after["unapproved_rules"] == ["us.144.d.holding_period"]


def test_describe_facts_matches_declarations():
    pack = "us-rule-144"
    path = Path(__file__).resolve().parents[1] / "packs" / pack / "pack.yaml"
    specs = yaml.safe_load(path.read_text(encoding="utf-8"))["facts"]
    expected = {
        name: {"source_pack": pack} | {key: spec.get(key) for key in ("type", "values", "doc")}
        for name, spec in specs.items()
    }
    assert call("describe_facts", {"pack": pack}) == {"pack": pack, "facts": expected}


def test_describe_facts_includes_delegated_inputs():
    root = Path(__file__).resolve().parents[1] / "packs"
    pack = "uk-crypto-promotions"
    origins = {}
    for name in (pack, "uk-financial-promotion"):
        specs = yaml.safe_load((root / name / "pack.yaml").read_text(encoding="utf-8"))["facts"]
        for key in specs:
            origins.setdefault(key, name)
    facts = call("describe_facts", {"pack": pack})["facts"]
    assert list(facts) == sorted(origins)
    assert {key: spec["source_pack"] for key, spec in facts.items()} == origins


def test_check_action_suggests_declared_name():
    msg = call_error("check_action", {"pack": "us-rule-144", "facts": {"seller.afiliate": False}})
    assert "did you mean 'seller.affiliate'?" in msg
    _assert_no_server_paths(msg)


@pytest.mark.parametrize("bad_value", [0, 1, "no", "off", "0", "false", "true"])
def test_check_action_requires_strict_boolean_require_approved(bad_value):
    msg = call_error(
        "check_action",
        {"pack": "us-rule-144", "facts": {}, "require_approved": bad_value},
    )
    assert "require_approved" in msg


def test_check_action_accepts_explicit_false_require_approved():
    rec = call(
        "check_action",
        {"pack": "us-rule-144", "facts": {}, "require_approved": False},
    )
    assert rec["require_approved"] is False
