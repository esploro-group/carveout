"""``carveout guide``: concise, stable usage for people and coding agents (text or ``--json``).

The JSON shape is part of the CLI contract: keys are only ever added, not renamed or removed,
while ``guide_version`` stays 1.
"""

from __future__ import annotations

from typing import Any

from . import __version__

REPO = "https://github.com/esploro-group/carveout"

GUIDE: dict[str, Any] = {
    "guide_version": 1,
    "summary": (
        "carveout checks a proposed financial action (facts about it) against rule packs that "
        "cite verbatim, sha256-pinned regulation, and returns exactly one verdict. It fails "
        "closed: an unknown fact, a carve-out that is not encoded yet, or an unapproved rule can "
        "never produce compliant."
    ),
    "caveat": (
        "Draft rules, no legal review. Every bundled rule is status: draft. By default "
        "(--require-approved) carveout therefore escalates; --no-require-approved lets draft "
        "rules decide. Do not rely on any verdict for a real decision."
    ),
    "verdicts": {
        "compliant": {
            "exit": 0,
            "meaning": "Every applicable counted rule is definitely not breached. The only pass.",
        },
        "violation": {
            "exit": 3,
            "meaning": "At least one counted rule definitely fires. Findings cite the provisions.",
        },
        "escalate": {
            "exit": 4,
            "meaning": "A human must decide: a fact is unknown, a carve-out is marked but not "
            "encoded, a delegated pack escalated, or an applicable rule is not approved. "
            "Never treat as compliant.",
        },
        "not_applicable": {
            "exit": 5,
            "meaning": "The pack's scope is not met; the pack says nothing about this action. "
            "Not compliant.",
        },
    },
    "exit_codes": {
        "0": "compliant (check); success (other commands; lint: no errors; certify: proved)",
        "1": "pack or input error, lint errors, or a certificate that failed",
        "2": "usage error (bad arguments)",
        "3": "violation (check)",
        "4": "escalate (check)",
        "5": "not_applicable (check)",
    },
    "facts": (
        "A YAML or JSON mapping of fact name to value, flat (promo.targets_gb: true) or nested "
        "(promo: {targets_gb: true}). null or missing means unknown. Values: true/false, an "
        "enum string, or an integer (money in integer minor units). Undeclared names and "
        "ill-typed values are rejected (exit 1). Each pack declares its facts in "
        "packs/<id>/pack.yaml; packs/<id>/scenarios/*.yaml are worked examples. A "
        f"`carveout facts <pack>` template command is coming: {REPO}/issues/1. An optional "
        "top-level `evidence` key maps a fact name to where it was read from "
        '(`evidence: {comm.subject_matter: [{system: voicegate, ref: "call-42", span: {start: '
        "12.3, end: 18.9}}]}`; span and sha256 optional, unknown entry keys are errors). It is "
        "copied into the record and onto each finding that used the fact, and is part of the "
        "hashed content: the same facts with different evidence give different decision ids. "
        "Absent evidence changes nothing."
    ),
    "commands": [
        {
            "name": "demo",
            "usage": "carveout demo [--show-facts [--step ID]] [--certify/--no-certify] [--json]",
            "does": "Guided tour on bundled packs, offline: every verdict, the cited verbatim "
            "text, decision ids, delegation, and a Lean certificate if Lean is installed.",
            "json": True,
        },
        {
            "name": "guide",
            "usage": "carveout guide [--json]",
            "does": "This guide.",
            "json": True,
        },
        {
            "name": "packs",
            "usage": "carveout packs [--json]",
            "does": "List the rule packs (id, title, version, rules, scenarios, delegates).",
            "json": True,
        },
        {
            "name": "scenarios",
            "usage": "carveout scenarios <pack> [--json]",
            "does": "Export each scenario with the decision carveout reaches on it, as JSON Lines: "
            "one object per line with its facts, the expected verdict and the actual one, findings "
            "with sha256 cites, and whether they match. Deterministic (decided_at is pinned, as "
            "lint L5 does). --json prints one array instead.",
            "json": True,
        },
        {
            "name": "compare",
            "usage": "carveout compare OLD_PACK NEW_PACK [--json]",
            "does": "Compare both packs on the same scenarios. Exit 3 if a verdict or finding "
            "loosened, 0 otherwise. Invalid packs or inputs exit 1.",
            "json": True,
        },
        {
            "name": "check",
            "usage": "carveout check <pack> --facts FILE|- [--no-require-approved] "
            "[--approvals FILE] [--sign KEYFILE --sign-out SIGFILE] [--json]",
            "does": "Decide a proposed action. Exit code = verdict (see exit_codes). "
            "--approvals applies a deployer approval overlay for this pack digest (SPEC.md, "
            "'Approval overlay'); the record names it. "
            "--sign also writes a detached Ed25519 signature of the record (needs the "
            "`sign` extra); stdout is still exactly the record.",
            "json": True,
        },
        {
            "name": "keygen",
            "usage": "carveout keygen <out-prefix> [--json]",
            "does": "Generate an Ed25519 keypair for `check --sign` / `verify`, offline "
            "(needs the `sign` extra): writes PREFIX.key (secret) and PREFIX.pub.",
            "json": True,
        },
        {
            "name": "verify",
            "usage": "carveout verify <record.json> <signature.json> "
            "--public-key PUBFILE_OR_HEX [--json]",
            "does": "Check a decision record's own decision_id and that a detached signature "
            "over it was made by the trusted --public-key (required; needs the `sign` "
            "extra). Exit 0 only if both hold.",
            "json": True,
        },
        {
            "name": "explain",
            "usage": "carveout explain <pack> <rule-id> [--json]",
            "does": "A rule with its cited provisions (verbatim text, sha256), conditions, "
            "exceptions and carve-out markers.",
            "json": True,
        },
        {
            "name": "report",
            "usage": "carveout report <pack> [--no-scenarios] [--json] "
            "[--sensitivity [--sensitivity-top N]]",
            "does": "Coverage: rules by status, carve-outs encoded/marked/excluded with "
            "reasons, unhandled markers, scenarios, lint.",
            "json": True,
        },
        {
            "name": "lint",
            "usage": "carveout lint <pack> [--no-scenarios] [--json]",
            "does": "Lint L1-L6 (L1: every carve-out marker of every cited provision handled). "
            "Exit 1 on errors.",
            "json": True,
        },
        {
            "name": "certify",
            "usage": "carveout certify <pack> --facts FILE [--expect JSON] "
            "[--no-require-approved] [--approvals FILE] [--json]",
            "does": "Have the Lean 4 kernel check the decision (needs Lean via elan). Exit 0 "
            "only if every certificate checks.",
            "json": True,
        },
        {
            "name": "export-lean",
            "usage": "carveout export-lean <pack> OUT_DIR [--build] [--json]",
            "does": "Export a pack as a Lean 4 Lake project.",
            "json": True,
        },
        {
            "name": "ingest",
            "usage": "carveout ingest <source> <doc> [--as-of YYYY-MM-DD]",
            "does": "Ingest regulation text into corpus/ (needs the ingest extra).",
            "json": False,
        },
        {
            "name": "ui",
            "usage": "carveout ui [--port 8765] [--no-browser]",
            "does": "Local web UI on 127.0.0.1 (needs the ui extra).",
            "json": False,
        },
        {
            "name": "mcp",
            "usage": "carveout mcp",
            "does": "Read-only MCP server on stdio.",
            "json": False,
        },
    ],
    "json_output": (
        "With --json, stdout is one JSON document. On an error it is "
        '{"error": {"type": "...", "message": "..."}} (types: pack_not_found, pack_error, '
        "pack_invalid, invalid_facts, approvals_error, pack_digest_mismatch, rule_not_found, "
        "lean_error, sign_unavailable, sign_error, invalid_record, invalid_signature, usage) "
        "and the exit code is 1 (2 for usage)."
    ),
    "check_json_example": {
        "command": "carveout check us-rule-144 --facts resale.yaml --no-require-approved --json",
        "output": {
            "pack": "us-rule-144",
            "pack_version": "0.2.0",
            "pack_digest": "da66d98402e2fa56...",
            "require_approved": False,
            "scope": "yes",
            "verdict": "violation",
            "findings": [
                {
                    "rule": "us.144.d.holding_period",
                    "kind": "violation",
                    "cites": [{"id": "ecfr:17-CFR-230.144(d)(1)(i)", "sha256": "..."}],
                    "unknown_facts": [],
                    "marked_exceptions": [],
                    "escalated_packs": [],
                    "rule_status": "draft",
                }
            ],
            "unapproved_rules": [],
            "reasons": ["us.144.d.holding_period: violation"],
            "sub_decisions": {},
            "decision_id": "8916cd8c...",
            "...": "also rule_ids_evaluated, inputs, scope_unknown_facts, engine_version, "
            "decided_at, and evidence (facts' source references, when supplied)",
        },
        "read_it": "Proceed only if verdict == 'compliant'. On escalate, collect "
        "findings[].unknown_facts and marked_exceptions and ask a human.",
    },
    "mcp": {
        "run": "carveout mcp",
        "tools": {
            "check_action": "check_action(pack, facts, require_approved=true) -> decision record",
            "explain_rule": "explain_rule(pack, rule_id) -> rule, cited text, exceptions",
            "list_packs": "list_packs() -> packs with their declared facts",
            "describe_facts": "describe_facts(pack) -> declared inputs for check_action",
            "lint_pack": "lint_pack(pack) -> lint issues",
        },
        "notes": "All tools are read-only, idempotent and closed-world. `pack` is a bare pack "
        "id; paths are rejected.",
        "claude_code": (
            f"claude mcp add carveout -- uvx --from 'carveout[mcp] @ git+{REPO}' carveout mcp"
        ),
    },
    "links": {
        "repo": REPO,
        "spec": f"{REPO}/blob/main/SPEC.md",
        "agents": f"{REPO}/blob/main/AGENTS.md",
    },
}


def guide_data() -> dict[str, Any]:
    return {"carveout_version": __version__, **GUIDE}


def _fill(text: str, indent: str) -> list[str]:
    import textwrap

    return textwrap.wrap(
        text, width=98, initial_indent=indent, subsequent_indent=indent, break_on_hyphens=False
    ) or [""]


def render_text() -> str:
    g = guide_data()
    out = [f"carveout {g['carveout_version']}: agent guide (stable; `carveout guide --json`)", ""]
    out += [*_fill(g["summary"], ""), "", *_fill("CAVEAT: " + g["caveat"], ""), "", "COMMANDS"]
    for c in g["commands"]:
        out.append(f"  {c['usage']}")
        out += _fill(c["does"], "      ")
    out += ["", "VERDICTS (carveout check)"]
    for v, info in g["verdicts"].items():
        out.append(f"  {v:15s} exit {info['exit']}")
        out += _fill(info["meaning"], "      ")
    out += ["", "EXIT CODES"]
    out += [f"  {k}  {v}" for k, v in g["exit_codes"].items()]
    out += ["", "FACTS", *_fill(g["facts"], "  "), "", "JSON", *_fill(g["json_output"], "  ")]
    ex = g["check_json_example"]
    out += ["", "EXAMPLE", f"  $ {ex['command']}"]
    import json

    out += ["  " + line for line in json.dumps(ex["output"], indent=2).splitlines()]
    out += [*_fill(ex["read_it"], "  "), "", "MCP", f"  {g['mcp']['run']}"]
    out += _fill(g["mcp"]["notes"], "  ")
    out += [f"  {sig}" for sig in g["mcp"]["tools"].values()]
    out += [f"  Claude Code: {g['mcp']['claude_code']}", ""]
    out += ["START", "  carveout demo        # see every verdict on bundled packs, offline"]
    return "\n".join(out)
