"""The data behind the web UI: plain functions returning JSON-ready dicts.

Read-only apart from running checks and certificates. Every function takes a pack *id* and
resolves it with :func:`carveout.safety.resolve_pack_id`; nothing here accepts a path. Results are
passed through :func:`carveout.safety.scrub`, so they carry no absolute server paths.
"""

from __future__ import annotations

import threading
from typing import Any

import yaml

from .. import __version__
from ..dsl import load_facts_yaml, load_pack
from ..engine import check, effective_status, evaluate_rule, normalise_facts
from ..lint import explain_rule, lint_pack, pack_report
from ..model import Pack, Verdict
from ..safety import MAX_FACTS_BYTES, available_pack_ids, check_facts_size, resolve_pack_id, scrub
from ..tour import STEPS

CAVEAT = (
    "Draft rules, no legal review. Every rule in the bundled packs has status: draft and no "
    "lawyer has reviewed any of them. By default carveout escalates rather than calling anything "
    "compliant. Do not rely on any verdict for a real decision."
)

SOURCES = {
    "ecfr": "eCFR (US Code of Federal Regulations)",
    "eurlex": "EUR-Lex",
    "legislation-uk": "legislation.gov.uk",
    "uscode": "US Code",
    "fca": "FCA Handbook",
}


_lock = threading.Lock()
_packs: dict[str, Pack] = {}
_reports: dict[str, dict[str, Any]] = {}


class ApiError(ValueError):
    """A client error: shown to the user as is (it never contains a server path)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def get_pack(pack_id: str) -> Pack:
    """The pack with this id, loaded once per server process (packs are read-only here)."""
    d = resolve_pack_id(pack_id)
    with _lock:
        if pack_id not in _packs:
            _packs[pack_id] = load_pack(d)
        return _packs[pack_id]


def source_of(provision_id: str) -> str:
    return SOURCES.get(provision_id.split(":", 1)[0], provision_id.split(":", 1)[0])


def provision(pack: Pack, pid: str) -> dict[str, Any]:
    corpus = pack.corpus_index
    prov = corpus.get(pid) if corpus is not None else None
    if prov is None:
        return {"id": pid, "resolved": False, "source": source_of(pid)}
    return {
        "id": pid,
        "resolved": True,
        "source": source_of(pid),
        "doc": prov.doc,
        "heading": prov.heading,
        "kind": prov.kind,
        "text": prov.text if prov.store_text else None,
        "sha256": prov.sha256,
        "source_url": prov.source_url,
        "as_of": prov.as_of,
        "licence": prov.licence,
        "paraphrase": (prov.licence or "").startswith("fixture"),
        "markers": [
            {"ref": f"{pid}#{m.marker_id}", "kind": m.kind, "text": m.text}
            for m in prov.exception_markers
        ],
    }


def _summary(p: Pack, pack_id: str) -> dict[str, Any]:
    return {
        "id": pack_id,
        "pack": p.pack,
        "title": p.title,
        "version": p.version,
        "jurisdictions": p.jurisdictions,
        "rules": len(p.rules),
        "scenarios": len(p.scenarios),
        "statuses": sorted({r.status for r in p.rules}),
        "delegates": sorted(p.delegates),
        "sources": sorted({source_of(c) for r in p.rules for c in r.cites}),
    }


def _delegates_of(pack_id: str) -> list[str]:
    try:
        return sorted(get_pack(pack_id).delegates)
    except Exception:
        return []


def meta() -> dict[str, Any]:
    from .lean_jobs import lean_status

    packs = []
    for pid in available_pack_ids():
        try:
            packs.append(_summary(get_pack(pid), pid))
        except Exception as e:  # a broken pack must not take the UI down
            packs.append({"id": pid, "error": str(e)})
    delegated_by: dict[str, list[str]] = {}
    for s in packs:
        for d in s.get("delegates", []):
            delegated_by.setdefault(d, []).append(s["id"])
    for s in packs:
        s["delegated_by"] = sorted(delegated_by.get(s["id"], []))
    return scrub(
        {
            "version": __version__,
            "caveat": CAVEAT,
            "packs": packs,
            "lean": lean_status(),
            "verdicts": {
                "compliant": "Every applicable rule is definitely not breached. Exit 0.",
                "violation": "At least one counted rule definitely fires. Exit 3.",
                "escalate": "Something is unknown, marked or unapproved: a human must decide. "
                "Never treat as compliant. Exit 4.",
                "not_applicable": "The pack's scope is not met; the pack says nothing about this "
                "action. Not compliant. Exit 5.",
            },
        }
    )


def tour() -> list[dict[str, Any]]:
    return [s.to_dict() for s in STEPS]


def pack_detail(pack_id: str) -> dict[str, Any]:
    p = get_pack(pack_id)
    rules = []
    for r in p.rules:
        counts = {"encoded": 0, "marked": 0, "excluded": 0}
        for ex in r.exceptions:
            counts[ex.status] += 1
        rules.append(
            {
                "id": r.id,
                "title": r.title,
                "status": r.status,
                "effective_status": effective_status(p, r),
                "cites": [
                    {"id": c, "source": source_of(c), "resolved": c in (p.corpus_index or {})}
                    for c in r.cites
                ],
                "exceptions": counts,
                "delegates_to": sorted(r.packs()),
            }
        )
    delegated_by = sorted(
        pid for pid in available_pack_ids() if pid != pack_id and pack_id in _delegates_of(pid)
    )
    return scrub(
        {
            **_summary(p, pack_id),
            "delegated_by": delegated_by,
            "description": (p.description or "").strip() or None,
            "facts": {k: v.model_dump(exclude_none=True) for k, v in sorted(p.facts.items())},
            "scope": p.scope.render() if p.scope is not None else None,
            "rules_detail": rules,
            "scenarios_detail": [
                {
                    "name": s.name,
                    "description": (s.description or "").strip() or None,
                    "require_approved": s.require_approved,
                    "expect": s.expect.verdict,
                    "facts": s.facts,
                }
                for s in p.scenarios
            ],
        }
    )


def report(pack_id: str) -> dict[str, Any]:
    p = get_pack(pack_id)
    with _lock:
        cached = _reports.get(pack_id)
    if cached is None:
        cached = scrub(pack_report(p, run_scenarios=True))
        with _lock:
            _reports[pack_id] = cached
    return cached


def rule_detail(pack_id: str, rule_id: str) -> dict[str, Any]:
    p = get_pack(pack_id)
    try:
        info = explain_rule(p, rule_id)
    except KeyError as e:
        raise ApiError(str(e.args[0]) if e.args else "unknown rule", 404) from None
    for c in info["cites"]:
        c["source"] = source_of(c["id"])
        c["paraphrase"] = (c.get("licence") or "").startswith("fixture")
    for ex in info["exceptions"]:
        for c in ex["cites"]:
            c["source"] = source_of(c["id"])
    info["markers"] = [m for m in report(pack_id)["markers"] if m["rule"] == rule_id]
    info.pop("raw", None)
    return scrub(info)


def lint(pack_id: str) -> dict[str, Any]:
    p = get_pack(pack_id)
    issues = [i.to_dict() for i in lint_pack(p)]
    return scrub(
        {"pack": p.pack, "ok": not any(i["severity"] == "error" for i in issues), "issues": issues}
    )


def parse_facts(body: dict[str, Any]) -> dict[str, Any]:
    """Facts from a request body: ``facts`` (an object) or ``facts_text`` (YAML or JSON)."""
    if "facts_text" in body and body["facts_text"] is not None:
        text = body["facts_text"]
        if not isinstance(text, str):
            raise ApiError("facts_text must be a string of YAML or JSON")
        try:
            size = len(text.encode("utf-8"))
        except UnicodeEncodeError:
            raise ApiError(
                "facts_text must be valid Unicode text (it has a lone surrogate)"
            ) from None
        if size > MAX_FACTS_BYTES:
            raise ApiError("facts are too large", 413)
        try:
            data = load_facts_yaml(text)
        except RecursionError:
            raise ApiError("facts are nested too deeply") from None
        except (yaml.YAMLError, ValueError) as e:
            raise ApiError(f"facts are not valid YAML or JSON: {e}") from None
    else:
        data = body.get("facts", {})
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ApiError("facts must be a mapping of fact name to value")
    try:
        check_facts_size(data)
    except ValueError as e:
        raise ApiError(str(e), 413 if "too large" in str(e) else 400) from None
    return data


def require_approved_of(body: dict[str, Any]) -> bool:
    """The `require_approved` flag, which has to be a real JSON boolean.

    ``bool(...)`` would read ``null``, ``0`` and ``""`` as false, which switches the approval
    requirement off and lets draft rules decide, and would read ``"false"`` as true. A missing key
    still means true, as it does everywhere else.
    """
    value = body.get("require_approved", True)
    if not isinstance(value, bool):
        raise ApiError("require_approved must be true or false")
    return value


def _tri(t: Any) -> str:
    return str(t)


def run_check(body: dict[str, Any]) -> dict[str, Any]:
    pack_id = body.get("pack")
    p = get_pack(pack_id)
    facts = parse_facts(body)
    require_approved = require_approved_of(body)
    d = check(p, facts, require_approved=require_approved)
    rec = d.to_record()
    # Per-rule strong-Kleene trace: the same evaluation the engine just ran, shown step by step.
    trace = []
    if rec["scope"] != "no":
        inputs = normalise_facts(p, facts)
        subs: dict[str, Verdict] = {k: sd.verdict for k, sd in d.sub_decisions.items()}
        for r in p.rules:
            res = evaluate_rule(r, inputs, subs)
            trace.append(
                {
                    "rule": r.id,
                    "title": r.title,
                    "status": effective_status(p, r),
                    "applies": _tri(res.applies),
                    "violated": _tri(res.violated),
                    "exceptions": [
                        {"id": ex.id, "status": ex.status, "value": _tri(res.exceptions[ex.id])}
                        for ex in r.exceptions
                    ],
                    "defeated": _tri(res.defeated),
                    "fires": _tri(res.fires),
                    "applies_expr": r.applies.render(),
                    "violated_expr": r.violated.render(),
                }
            )
    cited = sorted({c["id"] for f in rec["findings"] for c in f["cites"]})
    return scrub(
        {
            "record": rec,
            "trace": trace,
            "scope_expr": p.scope.render() if p.scope is not None else None,
            "provisions": {c: provision(p, c) for c in cited},
            "rule_titles": {r.id: r.title for r in p.rules},
            "command": f"carveout check {p.pack} --facts facts.yaml"
            + ("" if require_approved else " --no-require-approved")
            + " --json",
        }
    )


def mcp_info() -> dict[str, Any]:
    """The MCP server's real tool list, and a real call of check_action on the first tour step."""
    import anyio

    from .. import mcp_server

    async def go() -> tuple[Any, Any]:
        tools = await mcp_server.server.list_tools()
        s = STEPS[0]
        res = await mcp_server.server.call_tool(
            "check_action", {"pack": s.pack, "facts": s.facts(), "require_approved": False}
        )
        return tools, res

    tools, res = anyio.run(go)
    sc = getattr(res, "structured_content", None)
    result = sc.get("result", sc) if isinstance(sc, dict) else None
    s = STEPS[0]
    return scrub(
        {
            "tools": [
                {
                    "name": t.name,
                    "title": t.title,
                    "description": (t.description or "").strip(),
                    "input_schema": t.input_schema if hasattr(t, "input_schema") else t.inputSchema,
                    "annotations": t.annotations.model_dump(exclude_none=True)
                    if t.annotations
                    else None,
                }
                for t in tools
            ],
            "instructions": mcp_server.server.instructions,
            "example": {
                "tool": "check_action",
                "arguments": {
                    "pack": s.pack,
                    "facts": {k: v for k, v in list(s.facts().items())[:6]},
                    "require_approved": False,
                },
                "arguments_note": f"facts abbreviated; the call used all {len(s.facts())}",
                "result": result,
            },
            "setup": {
                "claude_code": "claude mcp add carveout -- uvx --from "
                "'carveout[mcp] @ git+https://github.com/esploro-group/carveout' carveout mcp",
                "json": {
                    "mcpServers": {
                        "carveout": {
                            "command": "uvx",
                            "args": [
                                "--from",
                                "carveout[mcp] @ git+https://github.com/esploro-group/carveout",
                                "carveout",
                                "mcp",
                            ],
                        }
                    }
                },
            },
        }
    )
