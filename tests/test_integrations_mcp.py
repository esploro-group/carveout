"""The MCP server as a real client sees it: the official MCP SDK's stdio client spawns
`carveout mcp`, lists the tools and calls each one (docs/integrations.md, "MCP server")."""

from __future__ import annotations

import shutil

import pytest

import carveout

from .integration_support import (
    CARVEOUT,
    REPO,
    RULE_144_FACTS,
    mcp_session_run,
    smoke,
    tool_result,
)

TOOLS = ["check_action", "describe_facts", "explain_rule", "lint_pack", "list_packs"]


def test_mcp_real_client_calls_every_tool(tmp_path):
    assert CARVEOUT, "the carveout console script is not installed in this environment"

    async def session_calls(s):
        init_tools = await s.list_tools()
        out = {"tools": {t.name: t for t in init_tools.tools}}
        out["check"] = tool_result(
            await s.call_tool(
                "check_action",
                {"pack": "us-rule-144", "facts": RULE_144_FACTS, "require_approved": False},
            )
        )
        out["check_default"] = tool_result(
            await s.call_tool("check_action", {"pack": "us-rule-144", "facts": RULE_144_FACTS})
        )
        out["explain"] = tool_result(
            await s.call_tool(
                "explain_rule", {"pack": "us-rule-144", "rule_id": "us.144.d.holding_period"}
            )
        )
        out["packs"] = tool_result(await s.call_tool("list_packs", {}))
        out["schema"] = tool_result(
            await s.call_tool("describe_facts", {"pack": "uk-crypto-promotions"})
        )
        out["lint"] = tool_result(await s.call_tool("lint_pack", {"pack": "us-rule-144"}))
        # Errors are tool errors with a readable message, not protocol failures.
        out["bad_pack"] = await s.call_tool("check_action", {"pack": "../etc", "facts": {}})
        out["bad_fact"] = await s.call_tool(
            "check_action", {"pack": "us-rule-144", "facts": {"no.such.fact": True}}
        )
        out["bad_rule"] = await s.call_tool(
            "explain_rule", {"pack": "us-rule-144", "rule_id": "no.such.rule"}
        )
        return out

    # From a directory with no packs/, as an MCP client launches it.
    out = mcp_session_run(CARVEOUT, ["mcp"], session_calls, cwd=tmp_path)

    assert sorted(out["tools"]) == TOOLS
    for t in out["tools"].values():
        a = t.annotations
        assert a.read_only_hint is True and a.destructive_hint is False
        assert a.idempotent_hint is True and a.open_world_hint is False

    facts = out["schema"]["facts"]
    assert list(facts) == sorted(facts)
    assert {spec["source_pack"] for spec in facts.values()} == {
        "uk-crypto-promotions",
        "uk-financial-promotion",
    }
    rec = out["check"]
    assert rec["verdict"] == "violation"
    assert [f["rule"] for f in rec["findings"]] == ["us.144.d.holding_period"]
    assert rec["findings"][0]["cites"][0]["id"] == "ecfr:17-CFR-230.144(d)(1)(i)"
    # The record a client gets is intact and is the same decision as the Python API's.
    assert carveout.verify_record(rec)
    local = carveout.check(
        carveout.load_pack("us-rule-144"), RULE_144_FACTS, require_approved=False
    )
    assert rec["decision_id"] == local.decision_id
    assert out["check_default"]["verdict"] == "escalate"  # draft rules: fail closed

    assert out["explain"]["rule"] == "us.144.d.holding_period"
    assert any(p["id"] == "us-rule-144" for p in out["packs"])
    assert len(out["packs"]) == len(carveout.list_packs())
    assert out["lint"] == {"pack": "us-rule-144", "ok": True, "issues": out["lint"]["issues"]}

    for key, needle in [
        ("bad_pack", "bare pack id"),
        ("bad_fact", "not declared"),
        ("bad_rule", "no.such.rule"),
    ]:
        res = out[key]
        assert res.is_error, key
        text = res.content[0].text
        assert needle in text, (key, text)
        assert str(REPO) not in text


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not installed")
def test_mcp_from_a_checkout_with_uv_run_directory(tmp_path):
    """The documented checkout launch, run from an unrelated directory."""
    out = mcp_session_run(
        "uv",
        ["run", "--extra", "mcp", "--directory", str(REPO), "carveout", "mcp"],
        smoke,
        cwd=tmp_path,
    )
    assert out["tools"] == TOOLS
    assert out["record"]["verdict"] == "violation"


@pytest.mark.skipif(shutil.which("uvx") is None, reason="uvx not installed")
def test_mcp_with_uvx_from_a_built_package(tmp_path):
    """`uvx --from 'carveout[mcp] @ <source>' carveout mcp` builds a wheel and runs it outside any
    checkout, so the packs and corpus must come from the package itself. The source is this
    checkout, standing in for git+https://github.com/esploro-group/carveout."""
    out = mcp_session_run(
        "uvx", ["--from", f"carveout[mcp] @ file://{REPO}", "carveout", "mcp"], smoke, cwd=tmp_path
    )
    assert out["tools"] == TOOLS
    assert len(out["packs"]) == 11
    local = carveout.check(
        carveout.load_pack("us-rule-144"), RULE_144_FACTS, require_approved=False
    )
    # Same pack digest and decision id from the installed wheel as from the checkout.
    assert out["record"]["pack_digest"] == local.pack_digest
    assert out["record"]["decision_id"] == local.decision_id
