# Integrations

Every way to plug carveout into your stack. Each one is proven by a test in this repository, and
every code block on this page is executed by
[`tests/test_integrations_docs.py`](../tests/test_integrations_docs.py), so the page cannot drift
from the code.

| surface | use it when | one-line start | verified by |
|---|---|---|---|
| [Python library](#python-library) | your backend decides in-process | `carveout.check(carveout.load_pack("us-rule-144"), facts)` | `test_python_quickstart_snippet`, `test_gate_promotion_example` |
| [CLI gate](#cli-in-ci-cd-and-scripts) | CI/CD, pre-commit, shell scripts | `carveout check us-rule-144 --facts facts.yaml --json` | `test_shell_gate_snippet`, `test_github_actions_gate`, `test_pre_commit_hook_real` |
| [MCP server](#mcp-server) | an AI agent or assistant should check actions | `claude mcp add carveout -- uvx --from 'carveout[mcp] @ git+https://github.com/esploro-group/carveout' carveout mcp` | `test_mcp_real_client_calls_every_tool`, `test_mcp_config_snippets_start_a_working_server` |
| [Local HTTP API](#local-http-api) | a local tool or another language needs JSON over HTTP | `curl -X POST http://127.0.0.1:8765/api/check ...` | `test_http_snippets` |
| [Decision records](#decision-records-for-audit) | you need an audit trail you can verify later | `carveout.verify_record(record)` | `test_decision_record_snippet_is_real`, `test_decision_id_is_deterministic_across_surfaces` |
| [Lean certificates](#certify-a-decision-in-lean) | a decision must be checked by a proof kernel | `carveout.certify(pack, facts)` | `test_certify_snippet` (Lean job) |
| [Google ADK](#google-adk) | your Google ADK agent's tool calls should pass a rule pack | `CarveoutAdkPlugin("uk-financial-promotion", facts_from)` | `test_adk_plugin_snippet`, `test_adk_plugin_gates_tool_calls` |
| [regulog](#agent-frameworks-regulog) | you use LangChain, LangGraph, CrewAI, AutoGen or the Claude Agent SDK | see [regulog](https://github.com/esploro-group/regulog) | (in regulog) |

> **Draft rules, no legal review.** Every bundled rule is `status: draft`. By default
> (`require_approved`) carveout escalates rather than calling anything compliant, so a gate built
> on it holds everything for a human until rules are reviewed and approved. The examples pass
> `--no-require-approved` / `require_approved=False` only to show what the draft rules say.

All surfaces share one engine and give the same answer: one of four verdicts, and a
`decision_id` that is identical whether the check ran through Python, the CLI, MCP or HTTP.

| verdict | `carveout check` exit code | proceed? |
|---|---:|---|
| `compliant` | 0 | yes: the only pass |
| `violation` | 3 | no: findings cite the provisions breached |
| `escalate` | 4 | no: something is unknown, not encoded or not approved; ask a human |
| `not_applicable` | 5 | no: the pack's scope is not met, so it says nothing about the action |

Exit code 1 is a pack or input error (unknown pack, undeclared fact, ill-typed value), 2 a usage
error. With `--json`, errors are printed on stdout as `{"error": {"type": ..., "message": ...}}`.

## Install

carveout is not on PyPI yet. Either run it without installing, install the command, or use a
clone:

<!-- snippet: install -->
```sh
uvx --from git+https://github.com/esploro-group/carveout carveout --version   # no install
uv tool install git+https://github.com/esploro-group/carveout                 # `carveout` on PATH
uv add git+https://github.com/esploro-group/carveout                          # a Python dependency
```

The packs and the verbatim corpus ship inside the package, so no clone is needed for any of the
surfaces below. In a clone, prefix commands with `uv run` after `uv sync`.

## Python library

The public API is what `carveout.__all__` lists; everything else is internal.

| name | what it is |
|---|---|
| `load_pack(id_or_dir)` | load a pack by id (`"us-rule-144"`) or directory; raises `PackError` |
| `check(pack, facts, *, require_approved=True, approvals=None, evidence=None)` | decide; returns a `Decision`; raises `InputError` for bad facts or bad evidence, `PackInvalid` for a pack with lint errors, `ApprovalsError` for an overlay that is not for this pack version |
| `load_approvals(path)` | read a deployer approval overlay (`ApprovalOverlay`; [SPEC.md](../SPEC.md#approval-overlay)); raises `ApprovalsError` |
| `Decision` | `.verdict` (`Verdict`), `.is_compliant()`, `.findings`, `.reasons`, `.decision_id`, `.to_record()` |
| `Finding` | `.rule`, `.kind` (`violation` or `escalate`), `.cites` (`CiteRef`: provision `id` and `sha256`), `.unknown_facts`, `.marked_exceptions`, `.evidence` (source references for the facts the rule used, when supplied) |
| `Verdict` | enum: `COMPLIANT`, `VIOLATION`, `ESCALATE`, `NOT_APPLICABLE`; it has no truth value, so `if decision.verdict:` raises |
| `verify_record(record)` | a stored record hashes to its `decision_id` |
| `certify(pack, facts, ...)` | Lean 4 kernel check of the decision; returns a `Certificate` |
| `list_packs()` | the pack directories on the search path |
| `scenario_records(pack)` | each scenario with the decision carveout reaches on it, as dicts (the rows `carveout scenarios` prints) |

Facts are a mapping, flat (`"seller.affiliate": False`) or nested (`{"seller": {"affiliate":
False}}`). A missing fact or `None` means unknown, and unknown never passes. Fact names a pack
does not declare, and values of the wrong type, raise `InputError`.

<!-- snippet: python-quickstart -->
```python
import carveout

pack = carveout.load_pack("us-rule-144")  # load once, reuse for every check
facts = {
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

decision = carveout.check(pack, facts)  # default: only approved rules can clear an action
assert decision.verdict is carveout.Verdict.ESCALATE  # every bundled rule is still draft
assert not decision.is_compliant()

draft = carveout.check(pack, facts, require_approved=False)  # what the draft rules say
assert draft.verdict is carveout.Verdict.VIOLATION
for finding in draft.findings:
    print(finding.rule, finding.kind, [c.id for c in finding.cites])
    # us.144.d.holding_period violation ['ecfr:17-CFR-230.144(d)(1)(i)', 'ecfr:17-CFR-230.144(d)(1)(ii)']

record = draft.to_record()  # JSON-ready; store it for audit
assert record["decision_id"] == draft.decision_id
assert carveout.verify_record(record)
```

### Example: gate a promotion in a fintech backend

[`examples/python/gate_promotion.py`](../examples/python/gate_promotion.py) is a typed, minimal
gate: describe a UK financial promotion as facts, send only on `compliant`, and store the decision
record under its `decision_id`.

<!-- snippet: python-example -->
```sh
uv run python examples/python/gate_promotion.py examples/python/promotion.yaml --no-require-approved --audit-dir audit/
```

It prints `"send": false` and `"verdict": "violation"` (an unauthorised firm, FSMA 2000 s21(1)),
writes `audit/<decision_id>.json`, and exits 1 ("hold"). Its core is:

<!-- snippet: python-example-core -->
```python
decision = carveout.check(PACK, facts, require_approved=require_approved)
send = decision.is_compliant()
```

## Scenario export

Every pack ships worked examples in `packs/<id>/scenarios/`. `carveout scenarios <pack>` prints
them with the decision carveout actually reaches on each, as JSON Lines — one object per line, in
the order of the scenario files, so it streams and diffs cleanly:

<!-- snippet: scenario-export -->
```sh
carveout scenarios us-rule-144
```

Add `--json` to get one JSON array instead of one object per line.

The same data is available to Python as `carveout.scenario_records(pack)`. Each decision is
reached with `decided_at` pinned to the epoch, which is what lint L5 checks, so the rows are
deterministic and `matches_expectation` is exactly L5's comparison: the verdict equals the
scenario's `expect.verdict` and the finding set (rule to kind) equals `expect.findings`.

| field | from |
| --- | --- |
| `schema` | the constant `carveout-scenario/1` |
| `pack`, `pack_version`, `pack_digest` | the decision |
| `scenario`, `description` | the scenario's name, and its description when it has one |
| `source_file` | the scenario file, relative to the pack |
| `require_approved` | the scenario's setting, which changes the verdict |
| `facts` | each known fact as `{name, value, type, doc}`, `type` and `doc` from the fact spec of the pack that declares it |
| `unknown_facts` | the declared facts, including those of delegated packs, the scenario leaves `null` (unknown facts never pass) |
| `expected_verdict`, `verdict` | what the pack expects, and what carveout decided |
| `decision_id` | the decision's reproducible id |
| `matches_expectation` | `true` when verdict and findings match the scenario's expectation |
| `findings` | `{rule, kind, title, cites}` per finding, each cite pinned by `sha256` |
| `rules_evaluated` | `{id, title, cites}` per rule the engine evaluated |

A pack with blocking lint errors exits non-zero with the message lint L5 gives, rather than
exporting rows you cannot trust.

This exists so an evaluation tool does not have to import carveout's model classes to read a
pack's examples: `regllm` turns these rows into `compliance_check` test records with known
Yes/No answers ([regllm#32](https://github.com/esploro-group/regllm/issues/32)), and any other
harness can read the same file.

## Compare two pack versions

Before deploying an update, run the same examples against both versions. Each argument can
be a pack id or a directory. Start with the same pack on both sides, then replace the second
argument with a candidate directory:

<!-- snippet: compare-packs -->
```sh
carveout compare us-rule-144 us-rule-144 --json
```

`carveout.compare_packs(old, new)` returns the same object as `--json`. The `old` and `new`
headers identify each pack by `pack`, `pack_version` and `pack_digest`. The `rows` array
is sorted by scenario name. Repeated names are matched by their one-based `occurrence` in
scenario file order, so no example is overwritten. Each side gives its verdict, findings
by rule id and any supplied facts that side does not declare (`unknown_facts`). Those facts
are omitted on that side and no default is assumed.

For a shared name, both runs use the old facts and `require_approved` setting. A change to
either input sets `inputs_changed`. A scenario present on only one side supplies its inputs
to both runs and has `change` set to `only_old` or `only_new`.

A move from `violation` towards `escalate` and then `compliant` or `not_applicable` is
`loosened`. Removing a finding or reducing its severity also counts, even if another rule
tightened. The reverse is `tightened`. A switch between the two equal-ranked verdicts with
unchanged findings is `changed`. Otherwise identical results are `same`.

Exit **3** means at least one row has `loosened: true`, including a one-sided scenario.
Exit **0** means no loosening was found in the examples tested. Invalid packs or scenario
inputs exit **1**. A comparison does not grant approval.

This check addresses policy drift under [FINOS AIGF RI-24](https://air-governance-framework.finos.org/risks/ri-24_agent-action-authorization-bypass.html).
[FINOS issue #477](https://github.com/finos/ai-governance-framework/issues/477) proposes
reviewing changes that loosen decisions before deployment. The proposal has not been merged.

## CLI in CI/CD and scripts

`carveout check` exits 0 only for `compliant`, so any shell, CI system or hook that treats a
non-zero exit as failure gets a fail-closed gate for free. `--json` prints the full decision
record; facts can come from a file or stdin (`--facts -`).

<!-- snippet: shell-gate -->
```sh
carveout check us-rule-144 --facts examples/rule-144-resale.yaml --json > decision.json
case $? in
  0) echo "compliant: proceed" ;;
  3) echo "violation: blocked"; exit 3 ;;
  4) echo "escalate: a human must decide"; exit 4 ;;
  5) echo "not_applicable: this pack does not cover the action"; exit 5 ;;
  *) echo "error: $(jq -r .error.message decision.json)"; exit 1 ;;
esac
```

With the draft rules this prints `escalate: a human must decide` and exits 4.

### GitHub Actions

[`examples/ci/github-actions.yml`](../examples/ci/github-actions.yml): fail a pull request unless
every facts file under `compliance/` is `compliant`, and upload the decision records.

<!-- snippet: github-actions -->
```yaml
# Gate a pull request on carveout: every facts file under compliance/ must be `compliant`.
# Copy to .github/workflows/carveout.yml in your repository and set PACK.
#
# carveout check exits 0 only for compliant (3 violation, 4 escalate, 5 not_applicable,
# 1 pack or input error), so the job fails on anything else. The decision records are uploaded
# as an artifact for audit, whatever the outcome.
#
# Every bundled rule is draft (no legal review), so with the default --require-approved the gate
# escalates (exit 4) on every file. Set REQUIRE_APPROVED to --no-require-approved only to see
# what the draft rules say; never to clear a real promotion.
name: carveout

on:
  pull_request:
    paths: ["compliance/**"]

permissions:
  contents: read

jobs:
  carveout:
    runs-on: ubuntu-latest
    env:
      PACK: uk-financial-promotion
      REQUIRE_APPROVED: --require-approved
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v6
      - name: Install carveout
        id: install
        run: uv tool install git+https://github.com/esploro-group/carveout
      - name: Check every facts file
        id: gate
        run: |
          mkdir -p decisions
          status=0
          for f in compliance/*.yaml; do
            name="$(basename "$f" .yaml)"
            code=0
            carveout check "$PACK" --facts "$f" "$REQUIRE_APPROVED" --json \
              > "decisions/$name.json" || code=$?
            echo "$f: $(jq -r '.verdict // .error.message' "decisions/$name.json") (exit $code)"
            if [ "$code" -ne 0 ]; then status=$code; fi
          done
          exit "$status"
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: carveout-decisions
          path: decisions/
```

### pre-commit

[`examples/ci/pre-commit-config.yaml`](../examples/ci/pre-commit-config.yaml): block a commit
unless every changed facts file under `compliance/` is `compliant`.

<!-- snippet: pre-commit -->
```yaml
# A pre-commit hook that blocks a commit unless every changed facts file under compliance/ is
# `compliant`. Merge into .pre-commit-config.yaml; needs `carveout` on PATH
# (uv tool install git+https://github.com/esploro-group/carveout). pre-commit passes the changed
# files as arguments; carveout check takes one facts file, so the entry loops over them.
repos:
  - repo: local
    hooks:
      - id: carveout-check
        name: carveout check (uk-financial-promotion)
        language: system
        entry: bash -c 'for f in "$@"; do carveout check uk-financial-promotion --facts "$f" || exit $?; done' --
        files: ^compliance/.*\.ya?ml$
        require_serial: true
```

## MCP server

`carveout mcp` is a read-only MCP server on stdio, built on the official MCP Python SDK. Tools:

| tool | arguments | returns |
|---|---|---|
| `check_action` | `pack`, `facts`, `require_approved=true` | the decision record (below) |
| `explain_rule` | `pack`, `rule_id` | conditions, exceptions and the cited provision text |
| `list_packs` | none | packs with title, version, jurisdictions and declared facts |
| `describe_facts` | `pack` | `{pack, facts}` sorted by name with source_pack, type, values and doc |
| `lint_pack` | `pack` | `{pack, ok, issues}` |

All five are annotated read-only, non-destructive, idempotent and closed-world. `pack` is a bare
pack id from `list_packs`; the server rejects paths and keeps its own paths out of results and
errors. Errors come back as tool errors (`isError: true`) with a readable message. An agent
should proceed only when `verdict == "compliant"`.

Pick one way to launch the server and use it in any client below:

| launch | `command` | `args` |
|---|---|---|
| from GitHub, nothing installed (needs [uv](https://docs.astral.sh/uv/)) | `uvx` | `["--from", "carveout[mcp] @ git+https://github.com/esploro-group/carveout", "carveout", "mcp"]` |
| from a clone (after `uv sync`) | `uv` | `["run", "--extra", "mcp", "--directory", "/path/to/carveout", "carveout", "mcp"]` |
| installed (`uv tool install 'carveout[mcp] @ ...'` or `pip install 'carveout[mcp]'`) | `carveout` | `["mcp"]` |

GUI apps such as Claude Desktop may not see your shell's `PATH`; if the server does not start, use
the absolute path of `uvx` or `uv` (`which uvx`) as `command`.

**Claude Code**

<!-- snippet: mcp-claude-code -->
```sh
claude mcp add carveout -- uvx --from 'carveout[mcp] @ git+https://github.com/esploro-group/carveout' carveout mcp
```

From a clone:

<!-- snippet: mcp-claude-code-checkout -->
```sh
claude mcp add carveout -- uv run --extra mcp --directory /path/to/carveout carveout mcp
```

**Claude Desktop**: Settings, Developer, Edit Config (`claude_desktop_config.json`):

<!-- snippet: mcp-claude-desktop -->
```json
{
  "mcpServers": {
    "carveout": {
      "command": "uvx",
      "args": ["--from", "carveout[mcp] @ git+https://github.com/esploro-group/carveout", "carveout", "mcp"]
    }
  }
}
```

**Cursor**: `.cursor/mcp.json` in the project, or `~/.cursor/mcp.json` for every project:

<!-- snippet: mcp-cursor -->
```json
{
  "mcpServers": {
    "carveout": {
      "command": "uv",
      "args": ["run", "--extra", "mcp", "--directory", "/path/to/carveout", "carveout", "mcp"]
    }
  }
}
```

**VS Code** (Copilot agent mode): `.vscode/mcp.json`:

<!-- snippet: mcp-vscode -->
```json
{
  "servers": {
    "carveout": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "carveout[mcp] @ git+https://github.com/esploro-group/carveout", "carveout", "mcp"]
    }
  }
}
```

**Any other MCP client**: a stdio server with the `command` and `args` from the launch table.
For example, from Python with the official MCP SDK (`pip install mcp`):

<!-- snippet: mcp-python-client -->
```python
import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = StdioServerParameters(command="carveout", args=["mcp"])


async def main() -> dict:
    async with stdio_client(SERVER) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        # check_action, explain_rule, list_packs, lint_pack, describe_facts
        print([t.name for t in tools.tools])
        result = await session.call_tool(
            "check_action",
            {"pack": "us-rule-144", "facts": {"seller.affiliate": False}},
        )
        record = result.structured_content
        print(record["verdict"], record["decision_id"])  # escalate: most facts are unknown
        return record


record = anyio.run(main)
assert record["verdict"] == "escalate"
```

## Local HTTP API

`carveout ui` (the `ui` extra) serves the web UI and a small JSON API on 127.0.0.1. It is meant
for local tools and scripts, not as a network service: it binds to loopback, accepts only
loopback `Host` headers, takes pack ids only, and requires `Content-Type: application/json` on
POST.

<!-- snippet: http-start -->
```sh
uv run --extra ui carveout ui --no-browser --port 8765
```

<!-- snippet: http-curl -->
```sh
curl -s -X POST http://127.0.0.1:8765/api/check \
  -H 'Content-Type: application/json' \
  -d '{"pack": "us-rule-144", "facts": {"holding.full_months_elapsed": 5}, "require_approved": true}' \
  | jq '.record | {verdict, decision_id}'
```

| endpoint | returns |
|---|---|
| `GET /api/meta` | version, the draft-rules caveat, every pack |
| `GET /api/packs/{pack}` | a pack: rules, facts, scenarios, delegation |
| `GET /api/packs/{pack}/rules/{rule}` | a rule with its cited provisions |
| `GET /api/packs/{pack}/report` and `/lint` | coverage report and lint issues |
| `POST /api/check` | `{"pack", "facts" or "facts_text", "require_approved"}` to `{"record": <decision record>, "trace", ...}` |
| `POST /api/certify` then `GET /api/jobs/{job}` | a Lean certificate job (409 if Lean is not installed) |

Errors are `{"error": "..."}` with status 400 (bad facts), 404 (unknown pack or rule) or 415
(not JSON). The `record` is the same decision record, with the same `decision_id`, as every
other surface.

## Decision records for audit

Every surface returns the same JSON record (`carveout check --json`, `Decision.to_record()`,
MCP `check_action`, HTTP `record`). This one is
`carveout check us-rule-144 --facts examples/rule-144-resale.yaml --no-require-approved --json`:

<!-- snippet: decision-record -->
```json
{
  "pack": "us-rule-144",
  "pack_version": "0.2.0",
  "pack_digest": "da66d98402e2fa56eb93910b3e5a13b0305ba9b0d286ceb8e4b15ee2f1bd7890",
  "rule_ids_evaluated": [
    "us.144.prelim.evasion_scheme",
    "us.144.c.current_public_information",
    "us.144.d.holding_period",
    "us.144.e.volume_limit",
    "us.144.f.manner_of_sale",
    "us.144.h.form_144_not_filed",
    "us.144.i.shell_company"
  ],
  "inputs": {
    "holding.full_months_elapsed": 5,
    "issuer.filed_reports_12m": true,
    "issuer.reporting": true,
    "issuer.reporting_90d": true,
    "issuer.shell_status": "never_shell",
    "issuer.xbrl_submitted_12m": true,
    "sale.part_of_evasion_plan": false,
    "sale.relies_on_rule_144": true,
    "securities.restricted": true,
    "seller.affiliate": false,
    "seller.capacity": "other"
  },
  "require_approved": false,
  "scope": "yes",
  "scope_unknown_facts": [],
  "verdict": "violation",
  "findings": [
    {
      "rule": "us.144.d.holding_period",
      "kind": "violation",
      "cites": [
        {
          "id": "ecfr:17-CFR-230.144(d)(1)(i)",
          "sha256": "3ff0c7a3b99d12d06ed92dae46ff569415fa777614bfa6bd72314ad8a760acae"
        },
        {
          "id": "ecfr:17-CFR-230.144(d)(1)(ii)",
          "sha256": "33c4230fe968093feef0bbfbaf787b88766b51e09d82829ff6e1b88d33b781cc"
        }
      ],
      "unknown_facts": [],
      "marked_exceptions": [],
      "escalated_packs": [],
      "rule_status": "draft"
    }
  ],
  "unapproved_rules": [],
  "reasons": [
    "us.144.d.holding_period: violation"
  ],
  "sub_decisions": {},
  "engine_version": "0.1.0",
  "decided_at": "2026-12-16T12:00:03Z",
  "decision_id": "8916cd8cfd5d127af1b5b26d5043c687231196accc0c2937b2d3406f41857ef9"
}
```

| field | meaning |
|---|---|
| `pack`, `pack_version`, `pack_digest` | which rules decided; the digest covers every rule, the pack header, the sha256 of every cited provision and the digests of delegated packs |
| `inputs` | the facts as validated: flattened, sorted, unknowns (`null`) dropped |
| `verdict`, `findings`, `reasons` | the answer; each finding cites provision ids with the sha256 of their verbatim text |
| `evidence` | present only when evidence was supplied: fact name to the sources the fact was read from; each finding that used the fact carries its entries under `findings[].evidence` |
| `scope_unknown_facts`, `findings[].unknown_facts`, `findings[].marked_exceptions`, `unapproved_rules` | why it escalated: what a human must supply or review |
| `sub_decisions` | decisions of delegated packs on the same facts, with their own ids |
| `decided_at` | when; the only field not covered by `decision_id` |
| `decision_id` | sha256 of the canonical JSON (sorted keys, no whitespace, UTF-8) of every other field |

**Determinism.** The same facts on the same pack (`pack_digest`) and engine version always give
the same `decision_id`, through any surface, on any machine, in any key order, flat or nested,
with an unknown fact given as `null` or left out. Store records keyed by `decision_id`; two
records with the same id are the same decision.

**Verify a stored record.** Integrity: the record still hashes to its id. Reproducibility:
re-running its inputs gives the same id while the pack and engine are unchanged. If the
`pack_digest` differs, the rules or the cited text changed since the decision; re-check and
review. A record with an `approvals` key was decided with a deployer approval overlay
(`--approvals FILE`, `check(..., approvals=...)`; format in
[SPEC.md](../SPEC.md#approval-overlay)): `approvals.sha256` names the overlay file and
`approvals.in_force` the rules it approved. Rerun such a record with the same overlay. Records
made without an overlay have no `approvals` key and are unchanged.

<!-- snippet: decision-verify -->
```python
import json
from pathlib import Path

import carveout

record = json.loads(Path("decision.json").read_text())  # from `carveout check ... --json`

assert carveout.verify_record(record)  # integrity: nothing was edited

pack = carveout.load_pack(record["pack"])
again = carveout.check(pack, record["inputs"], require_approved=record["require_approved"])
assert again.decision_id == record["decision_id"]  # reproducible on this pack and engine

tampered = {**record, "verdict": "compliant"}
assert not carveout.verify_record(tampered)
```

Without Python: `decision_id` is
`sha256(json.dumps(record minus decided_at and decision_id, sort_keys=True, separators=(",", ":"), ensure_ascii=False))`.

### Evidence for facts

When a fact comes from somewhere checkable — a span of a recorded call, a field in a CRM record —
the record can say so. Supply an optional top-level `evidence` key in the facts file (or
`check(..., evidence=...)`), mapping a fact name to the sources it was read from. One entry per
source: `system: voicegate`, `ref: "call-42"`, optional `span: {start: 12.3, end: 18.9}`, optional
`sha256: "…64 hex chars of the source artefact…"`.

Each entry is closed-world: `system` and `ref` are required, `span` (a `{start, end}` range,
`end >= start`) and `sha256` (64 lowercase hex chars) are optional, and any other key is an
error, so a typo cannot pass silently. The evidence is copied into the record next to each
finding whose rule read the fact (`findings[].evidence`), and the full validated map is kept
under `evidence`.

Evidence is part of the hashed content: the same facts with different evidence are a different
decision, with a different `decision_id`. Facts supplied without evidence behave exactly as
before — no `evidence` key appears in the record, and the `decision_id` is unchanged. Evidence
travels with the top-level pack's decision; delegated packs decide the same facts without it.
The top-level `evidence` key is reserved: a pack cannot declare a fact named `evidence` or
`evidence.*` (lint L2).

### Signing decision records

`decision_id` proves a record was not altered; it does not say who produced it. `carveout check
--sign` adds an optional, offline Ed25519 signature that does: a detached signature over the
record's exact canonical JSON (every field, including `decided_at`, so any later edit, anywhere,
invalidates it). Signing needs the `sign` extra (`pip install 'carveout[sign]'`); nothing else in
carveout does.

**Key handling.** `carveout keygen PREFIX` makes a keypair offline, with no network call and
nothing stored but the two files it writes: `PREFIX.key` (the private key, hex-encoded, written
with mode 0600 where the filesystem allows it) and `PREFIX.pub` (the public key). Keep `PREFIX.key`
secret and out of version control; it is the only way to produce a new valid signature. Hand
`PREFIX.pub`, or just its hex, to whoever will run `verify`, over whatever channel you already
trust them on; carveout has no key server and does not phone home to check one. To rotate a key,
generate a new one and tell verifiers its new public key the same way; signatures already made
with the old key keep verifying against it. `keygen` refuses to overwrite existing key files.

**Verifying needs the trusted public key.** `carveout verify` requires `--public-key` (the
`.pub` file or its hex) and fails unless the signature was made by exactly that key. The
signature file also names the key that made it, but only for information: anyone could edit a
record and sign it again with a fresh key of their own, so that embedded key is never trusted on
its own. In Python: `carveout.provenance.verify_signature(record, signature, public_key)`.

<!-- snippet: decision-sign-cli -->
```sh
carveout keygen audit-key                                 # writes audit-key.key and audit-key.pub
carveout check us-rule-144 --facts examples/rule-144-resale.yaml --no-require-approved \
  --sign audit-key.key --sign-out decision.sig.json --json > decision.json
carveout verify decision.json decision.sig.json --public-key audit-key.pub   # verify: PASSED
sed -i 's/"verdict": "violation"/"verdict": "compliant"/' decision.json      # edit one field
carveout verify decision.json decision.sig.json --public-key audit-key.pub || true   # verify: FAILED
```

`carveout verify` exits 0 only if the record still hashes to its `decision_id` and the signature
was made by the trusted key over the record as it is now; any edit, including one `decision_id`
does not cover, or a signature by any other key, fails it. Leaving out `--public-key` is a usage
error (exit 2).

## Certify a decision in Lean

`carveout certify` (CLI) and `carveout.certify` (Python) export the pack to Lean 4 and have the
kernel check that the pack's semantics give the decision on those facts. They need Lean 4
([elan](https://github.com/leanprover/elan)); the first run per pack builds a cached Lake
project.

<!-- snippet: python-certify -->
```python
import carveout

pack = carveout.load_pack("us-rule-144")
facts = {"sale.relies_on_rule_144": True, "seller.affiliate": False, "securities.restricted": False}
cert = carveout.certify(pack, facts, require_approved=False)
assert cert.passed  # the Lean kernel checked: this pack decides these facts this way
print(cert.decision.verdict, cert.decision.decision_id, cert.cert_sha256)
```

## Google ADK

Install the `google-adk` extra (`pip install 'carveout[google-adk]'`, Python 3.11+) and register
`CarveoutAdkPlugin` on your ADK `App` passed to `Runner` or `InMemoryRunner`. Before a gated tool runs,
`before_tool_callback` turns the tool arguments into facts with `facts_from`, checks them against
`pack`, records `decision_id`, `verdict`, `rule_ids` and `require_approved` in
`tool_context.state["carveout"]`, and blocks anything other than `compliant` or `not_applicable`
(including errors in `facts_from` or `check`). Pass `require_approved=True` (the default) in
production, and `tools={"..."}` to limit which tools are gated.

<!-- snippet: adk-plugin -->
```python
from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.runners import InMemoryRunner

from carveout.adk import CarveoutAdkPlugin


def send_promotion(channel: str) -> dict[str, str]:
    return {"status": "sent", "channel": channel}


def facts_from(tool_name: str, tool_args: dict) -> dict:
    return {"comm.in_course_of_business": True, **tool_args}


plugin = CarveoutAdkPlugin(
    "uk-financial-promotion",
    facts_from,
    tools={"send_promotion"},
)
agent = LlmAgent(name="promo_agent", model="gemini-2.5-flash", tools=[send_promotion])
app = App(name="promo_app", root_agent=agent, plugins=[plugin])
runner = InMemoryRunner(app=app)
```

## Agent frameworks: regulog

carveout is the regulation-accuracy core: rule packs that cite verbatim, hash-pinned text, a
fail-closed engine, decision records and Lean certificates. Beyond `carveout[google-adk]` for
Google ADK above, agents reach it through MCP (any MCP-capable framework), Python, the CLI or
HTTP.

[regulog](https://github.com/esploro-group/regulog) is the agent-framework layer: adapters for
LangChain, LangGraph, CrewAI, AutoGen and the Claude Agent SDK.

- Use **carveout** when you need certified rule packs: a verdict that cites the provision,
  escalation instead of a guess, a reproducible decision id, a Lean certificate.
- Use **regulog** when you want compliance checks wired into an agent framework's tools,
  callbacks or graph nodes.
- Use both: install `regulog[carveout]` and select a pack with `--rules-pack carveout:<pack-id>`
  (or `rules_pack` on regulog's server). regulog extracts the facts from the agent's action, carveout
  decides, and the agent gets carveout's verdict, the verbatim provisions and the `decision_id`
  through regulog's adapters. See
  [regulog's carveout page](https://github.com/esploro-group/regulog/blob/main/documentation/docs/carveout.md).
