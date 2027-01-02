"""Google ADK plugin that gates tool calls on carveout rule-pack verdicts."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from collections.abc import Set as AbstractSet
from pathlib import Path
from typing import TYPE_CHECKING, Any

try:
    from google.adk.plugins import BasePlugin
except ImportError as exc:  # pragma: no cover - triggered only without the google-adk extra
    raise ImportError(
        "carveout.adk requires the google-adk extra (Python >=3.11): "
        "pip install 'carveout[google-adk]'"
    ) from exc

from .api import load_pack
from .engine import InputError, PackInvalid, check
from .model import ApprovalOverlay, ApprovalsError, Pack, Verdict

if TYPE_CHECKING:
    from google.adk.tools.base_tool import BaseTool
    from google.adk.tools.tool_context import ToolContext

__all__ = ["CarveoutAdkPlugin"]


class CarveoutAdkPlugin(BasePlugin):
    """Gate Google ADK tool executions against a carveout regulatory pack.

    Only ``compliant`` and ``not_applicable`` verdicts allow the tool to run.
    ``violation``, ``escalate``, or any error while extracting facts or checking
    the pack blocks execution and returns a summary dict naming the verdict and
    rule ids. Decision metadata is written to ``tool_context.state["carveout"]``.
    """

    def __init__(
        self,
        pack: Pack | str | Path,
        facts_from: Callable[[str, dict[str, Any]], Mapping[str, Any]],
        tools: AbstractSet[str] | None = None,
        *,
        name: str = "carveout",
        require_approved: bool = True,
        approvals: ApprovalOverlay | None = None,
    ) -> None:
        if not isinstance(require_approved, bool):
            raise TypeError("require_approved must be a bool")
        super().__init__(name=name)
        self._pack = pack if isinstance(pack, Pack) else load_pack(pack)
        self._facts_from = facts_from
        self._tools = set(tools) if tools is not None else None
        self._require_approved = require_approved
        self._approvals = approvals

    def _block_error(self, tool_context: ToolContext, reason: str) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "decision_id": None,
            "verdict": "error",
            "rule_ids": [],
            "require_approved": self._require_approved,
            "reason": reason,
        }
        tool_context.state["carveout"] = payload
        return {
            "blocked": True,
            "verdict": "error",
            "rule_ids": [],
            "require_approved": self._require_approved,
            "reason": reason,
        }

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        if self._tools is not None and tool.name not in self._tools:
            return None

        try:
            facts = self._facts_from(tool.name, dict(tool_args))
        except Exception:
            return self._block_error(tool_context, "fact extraction failed")

        if not isinstance(facts, Mapping):
            return self._block_error(tool_context, "facts must be a mapping")

        try:
            decision = check(
                self._pack,
                facts,
                require_approved=self._require_approved,
                approvals=self._approvals,
            )
        except InputError:
            return self._block_error(tool_context, "invalid facts for rule pack")
        except (PackInvalid, ApprovalsError):
            return self._block_error(tool_context, "rule pack check unavailable")
        except Exception:
            return self._block_error(tool_context, "compliance check failed")

        rule_ids = [finding.rule for finding in decision.findings]
        tool_context.state["carveout"] = {
            "decision_id": decision.decision_id,
            "verdict": decision.verdict.value,
            "rule_ids": rule_ids,
            "require_approved": self._require_approved,
        }
        if decision.verdict in (Verdict.COMPLIANT, Verdict.NOT_APPLICABLE):
            return None

        return {
            "blocked": True,
            "verdict": decision.verdict.value,
            "decision_id": decision.decision_id,
            "rule_ids": rule_ids,
            "require_approved": self._require_approved,
        }
