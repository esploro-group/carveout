"""Helpers for the integration tests: a real MCP stdio client, the docs snippet extractor and
the substitutions that let documented commands run against this checkout."""

from __future__ import annotations

import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs" / "integrations.md"
GIT_URL = "git+https://github.com/esploro-group/carveout"
VENV_BIN = Path(sys.executable).parent
CARVEOUT = shutil.which("carveout", path=str(VENV_BIN)) or shutil.which("carveout")

RULE_144_FACTS = {
    "sale.relies_on_rule_144": True,
    "seller.affiliate": False,
    "securities.restricted": True,
    "seller.capacity": "other",
    "issuer.reporting_90d": True,
    "issuer.reporting": True,
    "issuer.filed_reports_12m": True,
    "issuer.xbrl_submitted_12m": True,
    "holding.full_months_elapsed": 5,
    "issuer.shell_status": "never_shell",
    "sale.part_of_evasion_plan": False,
}


def env_with_venv(**extra: str) -> dict[str, str]:
    """The current environment with this venv's bin first on PATH, so `carveout` is this
    checkout's console script."""
    env = dict(os.environ)
    env["PATH"] = str(VENV_BIN) + os.pathsep + env.get("PATH", "")
    env.update(extra)
    return env


def localise(text: str) -> str:
    """A documented command made to run against this checkout: the GitHub URL becomes this
    directory (uvx/uv then build the same wheel, with the packs bundled), and the clone
    placeholder becomes this checkout."""
    return (
        text.replace(f"carveout[mcp] @ {GIT_URL}", f"carveout[mcp] @ file://{REPO}")
        .replace(GIT_URL, str(REPO))
        .replace("/path/to/carveout", str(REPO))
    )


# --- docs snippets -------------------------------------------------------------------------------

_SNIPPET = re.compile(
    r"<!-- snippet: (?P<name>[\w-]+) -->\n```(?P<lang>\w*)\n(?P<body>.*?)\n```", re.S
)
_FENCE = re.compile(r"^```(\w*)$", re.M)


@dataclass(frozen=True)
class Snippet:
    name: str
    lang: str
    body: str


def snippets(path: Path = DOCS) -> dict[str, Snippet]:
    text = path.read_text(encoding="utf-8")
    out: dict[str, Snippet] = {}
    for m in _SNIPPET.finditer(text):
        assert m["name"] not in out, f"duplicate snippet name {m['name']!r}"
        out[m["name"]] = Snippet(m["name"], m["lang"], m["body"])
    return out


def count_fences(path: Path = DOCS) -> int:
    """Number of code blocks (opening fences) in the page."""
    return len(_FENCE.findall(path.read_text(encoding="utf-8"))) // 2


# --- MCP -----------------------------------------------------------------------------------------


def mcp_session_run(command: str, args: list[str], fn: Any, cwd: Path | None = None) -> Any:
    """Spawn an MCP server over stdio with the official SDK client, initialize, and return
    ``await fn(session)``."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=command, args=args, env=env_with_venv(), cwd=str(cwd) if cwd else None
    )

    async def go() -> Any:
        with open(os.devnull, "w") as devnull:
            async with (
                stdio_client(params, errlog=devnull) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                return await fn(session)

    return anyio.run(go)


def tool_result(res: Any) -> Any:
    """Structured content of a tool result (unwrapping ``{"result": ...}`` for lists)."""
    assert not res.is_error, res.content
    sc = res.structured_content
    if isinstance(sc, dict) and set(sc) == {"result"}:
        return sc["result"]
    return sc


async def smoke(session: Any) -> dict[str, Any]:
    """What every MCP config must support: list the four tools and decide a check."""
    tools = await session.list_tools()
    record = tool_result(
        await session.call_tool(
            "check_action",
            {"pack": "us-rule-144", "facts": RULE_144_FACTS, "require_approved": False},
        )
    )
    packs = tool_result(await session.call_tool("list_packs", {}))
    return {"tools": sorted(t.name for t in tools.tools), "record": record, "packs": packs}
