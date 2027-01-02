"""Offline tests for the Google ADK tool-gating plugin (carveout.adk)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
import yaml

adk = pytest.importorskip("google.adk")
from google.adk.agents import LlmAgent  # noqa: E402
from google.adk.apps import App  # noqa: E402
from google.adk.models.base_llm import BaseLlm  # noqa: E402
from google.adk.models.llm_request import LlmRequest  # noqa: E402
from google.adk.models.llm_response import LlmResponse  # noqa: E402
from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402
from pydantic import PrivateAttr  # noqa: E402

import carveout  # noqa: E402
from carveout.adk import CarveoutAdkPlugin  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
UK_CRYPTO_PROMOTION_FACTS = REPO / "src" / "carveout" / "data" / "uk-crypto-promotion.yaml"
DOCS = REPO / "docs" / "integrations.md"


class _ScriptedToolLlm(BaseLlm):
    """Offline BaseLlm that emits one tool call, then ends with a text response."""

    tool_name: str
    tool_args: dict[str, Any]
    _calls: int = PrivateAttr(default=0)
    _last_function_response: dict[str, Any] | None = PrivateAttr(default=None)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self._calls += 1
        if self._calls == 1:
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_function_call(name=self.tool_name, args=self.tool_args)],
                )
            )
            return

        for content in reversed(llm_request.contents):
            for part in content.parts or []:
                if part.function_response is not None:
                    self._last_function_response = dict(part.function_response.response or {})
                    break
            if self._last_function_response is not None:
                break

        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text="done")],
            )
        )


def _load_uk_crypto_promotion_facts() -> dict[str, Any]:
    return yaml.safe_load(UK_CRYPTO_PROMOTION_FACTS.read_text(encoding="utf-8"))


async def _run_single_tool_turn(
    plugin: CarveoutAdkPlugin,
    tool_name: str = "send_promotion",
    tool_args: dict[str, Any] | None = None,
) -> tuple[list[tuple[str, str]], dict[str, Any] | None, dict[str, Any]]:
    executed: list[tuple[str, str]] = []

    def send_promotion(channel: str = "email") -> dict[str, str]:
        executed.append(("send_promotion", channel))
        return {"status": "sent", "channel": channel}

    def lookup_quote(asset: str = "BTC") -> dict[str, str]:
        executed.append(("lookup_quote", asset))
        return {"asset": asset, "price": "100"}

    llm = _ScriptedToolLlm(
        model="scripted-offline",
        tool_name=tool_name,
        tool_args=tool_args or {},
    )
    agent = LlmAgent(
        name="promo_agent",
        model=llm,
        tools=[send_promotion, lookup_quote],
    )
    app = App(name="carveout_adk_test", root_agent=agent, plugins=[plugin])
    runner = InMemoryRunner(app=app)
    session = await runner.session_service.create_session(
        app_name="carveout_adk_test",
        user_id="user-1",
    )

    events = []
    async for event in runner.run_async(
        user_id="user-1",
        session_id=session.id,
        new_message=types.Content(
            role="user",
            parts=[types.Part.from_text(text="run the tool")],
        ),
    ):
        events.append(event)

    assert events
    updated = await runner.session_service.get_session(
        app_name="carveout_adk_test",
        user_id="user-1",
        session_id=session.id,
    )
    assert updated is not None
    return executed, llm._last_function_response, dict(updated.state)


def test_adk_plugin_gates_tool_calls() -> None:
    base_facts = _load_uk_crypto_promotion_facts()
    compliant_facts = {**base_facts, "communicator.is_authorised": True}
    pack = carveout.load_pack("uk-financial-promotion")
    expected_compliant = carveout.check(pack, compliant_facts, require_approved=False)
    assert expected_compliant.verdict is carveout.Verdict.COMPLIANT

    # 1. Compliant verdict (with require_approved=False in session state) lets the tool run.
    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(
            CarveoutAdkPlugin(
                "uk-financial-promotion",
                lambda _name, _args: compliant_facts,
                tools={"send_promotion"},
                require_approved=False,
            ),
            tool_args={"channel": "email"},
        )
    )
    assert executed == [("send_promotion", "email")]
    assert fn_resp == {"status": "sent", "channel": "email"}
    assert state["carveout"] == {
        "decision_id": expected_compliant.decision_id,
        "verdict": "compliant",
        "rule_ids": [],
        "require_approved": False,
    }

    # 2. Default require_approved=True blocks draft rules even when facts would pass draft rules.
    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(
            CarveoutAdkPlugin(
                REPO / "packs" / "uk-financial-promotion",
                lambda _name, _args: compliant_facts,
            )
        )
    )
    assert executed == []
    assert fn_resp is not None
    assert fn_resp["blocked"] is True
    assert fn_resp["verdict"] == "escalate"
    assert state["carveout"]["verdict"] == "escalate"
    assert state["carveout"]["require_approved"] is True
    assert state["carveout"]["decision_id"]

    # 3. Violation from uk-crypto-promotion.yaml blocks the tool and names verdict & rule id.
    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(
            CarveoutAdkPlugin(
                pack,
                lambda _name, _args: base_facts,
                require_approved=False,
            )
        )
    )
    assert executed == []
    assert fn_resp is not None
    assert fn_resp["blocked"] is True
    assert fn_resp["verdict"] == "violation"
    assert "uk.fsma.s21.financial_promotion_restriction" in fn_resp["rule_ids"]
    assert state["carveout"]["verdict"] == "violation"
    assert state["carveout"]["decision_id"] == fn_resp["decision_id"]
    assert state["carveout"]["require_approved"] is False

    # 4. Unknown fact escalates and blocks execution.
    unknown_facts = {k: v for k, v in compliant_facts.items() if k != "communicator.is_authorised"}
    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(
            CarveoutAdkPlugin(
                "uk-financial-promotion",
                lambda _name, _args: unknown_facts,
                require_approved=False,
            )
        )
    )
    assert executed == []
    assert fn_resp is not None
    assert fn_resp["verdict"] == "escalate"
    assert "uk.fsma.s21.financial_promotion_restriction" in fn_resp["rule_ids"]
    assert state["carveout"]["decision_id"]

    # 5. not_applicable permits execution and still saves decision_id in session state.
    out_of_scope_facts = {**base_facts, "comm.subject_matter": "deposits_or_insurance"}
    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(
            CarveoutAdkPlugin(
                "uk-financial-promotion",
                lambda _name, _args: out_of_scope_facts,
            )
        )
    )
    assert executed == [("send_promotion", "email")]
    assert state["carveout"]["verdict"] == "not_applicable"
    assert state["carveout"]["decision_id"]

    # Also verify uk-crypto-promotions pack scope not_applicable directly.
    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(
            CarveoutAdkPlugin(
                "uk-crypto-promotions",
                lambda _name, _args: {"promo.targets_gb": True, "product.kind": "security"},
            )
        )
    )
    assert executed == [("send_promotion", "email")]
    assert state["carveout"]["verdict"] == "not_applicable"
    assert state["carveout"]["decision_id"]


def test_adk_plugin_blocks_errors_without_leaking_exceptions() -> None:
    def raise_extractor(_name: str, _args: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("internal-secret-extractor-trace")

    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(CarveoutAdkPlugin("uk-financial-promotion", raise_extractor))
    )
    assert executed == []
    assert fn_resp is not None
    assert fn_resp["blocked"] is True
    assert fn_resp["verdict"] == "error"
    assert fn_resp["reason"] == "fact extraction failed"
    assert "internal-secret-extractor-trace" not in str(fn_resp)
    assert "internal-secret-extractor-trace" not in str(state["carveout"])

    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(
            CarveoutAdkPlugin(
                "uk-financial-promotion",
                lambda _name, _args: {"undeclared.internal.flag": True},
            )
        )
    )
    assert executed == []
    assert fn_resp is not None
    assert fn_resp["blocked"] is True
    assert fn_resp["verdict"] == "error"
    assert fn_resp["reason"] == "invalid facts for rule pack"
    assert "undeclared.internal.flag" not in str(fn_resp)
    assert "undeclared.internal.flag" not in str(state["carveout"])


def test_adk_plugin_skips_unlisted_tools_and_validates_init() -> None:
    called_facts = False

    def should_not_run(_name: str, _args: dict[str, Any]) -> dict[str, Any]:
        nonlocal called_facts
        called_facts = True
        return {}

    plugin = CarveoutAdkPlugin(
        "uk-financial-promotion",
        should_not_run,
        tools={"send_promotion"},
    )
    executed, fn_resp, state = asyncio.run(
        _run_single_tool_turn(plugin, tool_name="lookup_quote", tool_args={"asset": "ETH"})
    )
    assert called_facts is False
    assert executed == [("lookup_quote", "ETH")]
    assert fn_resp == {"asset": "ETH", "price": "100"}
    assert "carveout" not in state

    with pytest.raises(TypeError, match="require_approved must be a bool"):
        CarveoutAdkPlugin("uk-financial-promotion", should_not_run, require_approved=0)  # type: ignore[arg-type]


def test_adk_plugin_snippet() -> None:
    import re

    m = re.search(
        r"<!-- snippet: adk-plugin -->\n```python\n(.*?)\n```",
        DOCS.read_text(encoding="utf-8"),
        re.S,
    )
    assert m is not None
    namespace: dict[str, Any] = {}
    exec(compile(m.group(1), "<docs snippet: adk-plugin>", "exec"), namespace)
    plugin = namespace["plugin"]
    assert isinstance(plugin, CarveoutAdkPlugin)
