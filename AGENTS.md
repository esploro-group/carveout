# AGENTS.md

Instructions for coding agents (Claude Code, Codex, Cursor, Copilot and others) that use or
change carveout. People are welcome to read it too.

carveout checks a proposed financial action against rule packs that cite verbatim,
sha256-pinned regulation, and returns exactly one verdict. It fails closed: unknown facts,
carve-outs that are not encoded yet, and unapproved rules can never produce `compliant`.

> **Draft rules, no legal review.** Every bundled rule is `status: draft`. Never present a
> carveout verdict as legal advice or as a basis for a real decision.

## Use the CLI

```sh
uvx --from git+https://github.com/esploro-group/carveout carveout demo   # no clone needed
# or, in a clone:
uv sync && uv run carveout demo
```

`carveout guide --json` prints the stable usage contract (commands, verdicts, exit codes, facts
format, a JSON example, MCP tools). Read it instead of scraping `--help`.

| verdict | exit | what to do |
|---|---:|---|
| `compliant` | 0 | the only pass |
| `violation` | 3 | report the findings and the cited provisions |
| `escalate` | 4 | ask a human; list `findings[].unknown_facts` and `marked_exceptions` |
| `not_applicable` | 5 | the pack says nothing about this action; it is **not** compliant |

Other exit codes: 1 pack or input error (or lint errors, or a failed certificate), 2 usage error.

- Every data command takes `--json` and prints one JSON document on stdout. Errors with `--json`
  print `{"error": {"type": ..., "message": ...}}` and exit 1.
- Facts are a YAML or JSON mapping (`--facts FILE`, or `-` for stdin). `null` or missing means
  unknown. Each pack declares its facts in `packs/<id>/pack.yaml`; the scenarios in
  `packs/<id>/scenarios/` are worked examples, and `carveout demo --show-facts` prints a complete
  facts file. A `carveout facts <pack>` template command is planned
  ([issue #1](https://github.com/esploro-group/carveout/issues/1)).
- Leave `--require-approved` at its default when the answer matters. `--no-require-approved` only
  shows what the draft rules would say.

```sh
carveout packs --json
carveout check us-rule-144 --facts examples/rule-144-resale.yaml --no-require-approved --json
carveout explain us-rule-144 us.144.d.holding_period --json
carveout report eu-mica-crypto --json
```

## Use the MCP server

```sh
claude mcp add carveout -- uvx --from git+https://github.com/esploro-group/carveout carveout mcp
```

Tools: `check_action(pack, facts, require_approved=true)`, `explain_rule(pack, rule_id)`,
`describe_facts(pack)`, `list_packs()` and `lint_pack(pack)`. All are read-only, idempotent and closed-world. `pack` is a
bare pack id from `list_packs`; paths are rejected, and results carry no server paths. Proceed only
when `verdict == "compliant"`.

Configs for Claude Desktop, Cursor, VS Code and other clients, the Python API, CI gates and the
decision record format are in [docs/integrations.md](docs/integrations.md).

## Web UI

`uv sync --extra ui && uv run carveout ui` serves a local UI on 127.0.0.1:8765. The API is under
`/api/` (see `src/carveout/ui/app.py`).

## Contribute

Setup and checks (all must pass before you hand back work):

```sh
uv sync --all-extras
uv run ruff check .
uv run ruff format --check .
uv run pytest                                   # Lean tests skip without lake (~/.elan/bin)
for p in packs/*/; do uv run carveout lint "$p"; done
```

The web UI front end is Vue 3 + TypeScript + Tailwind in `ui/`. Its build is committed to
`src/carveout/ui/static/`, so Python users never need Node. If you change `ui/`:

```sh
cd ui && npm ci
npm run dev          # Vite dev server; proxies /api to `uv run carveout ui --no-browser` on :8765
npm run typecheck && npm run build              # then commit src/carveout/ui/static/ too
```

Conventions:

- [SPEC.md](SPEC.md) is the contract between the engine, the ingester and the Lean exporter.
  Change it deliberately and update all three.
- Rules cite provision ids from `vendor/lexcore/corpus/`, never prose. New rules start as `status: draft`. Do not
  change a rule's status in a pull request; only maintainers do that after review.
- Every carve-out marker in a cited provision must be encoded, marked or excluded with a reason
  (lint L1). Add scenarios for each change, including unknown facts (which must escalate).
- Never weaken fail-closed behaviour: no defaults for facts, nothing that can turn an unknown into
  `compliant`. Verdict changes need a test and a citation of the provision text.
- Servers (MCP, web UI) accept pack ids only, never paths, and keep server paths out of
  responses (`src/carveout/safety.py`).
- Python 3.10+, ruff (line length 100), type hints, small functions. Keep dependencies light.
- Commit messages: imperative subject, a short body that says why.

Good first issues are labelled
[`good first issue`](https://github.com/esploro-group/carveout/labels/good%20first%20issue) and
[`agent-ready`](https://github.com/esploro-group/carveout/labels/agent-ready). Each one lists
where to change things and how to test. See [CONTRIBUTING.md](CONTRIBUTING.md) for more.

## Layout

```
src/carveout/cli.py          CLI (typer); demo.py, guide.py and tour.py behind demo/guide
src/carveout/engine.py       three-valued evaluator, verdicts, decision records
src/carveout/dsl.py          pack loading and discovery
src/carveout/lint.py         lint, coverage report, rule explanations
src/carveout/mcp_server.py   MCP server; safety.py: pack-id-only resolution, path redaction
src/carveout/ui/             web UI server (app.py, api.py, lean_jobs.py) and built static/
src/carveout/lean/           Lean 4 exporter and certificates
src/carveout/data/           facts files used by the tour
ui/                          web UI front end source (Vue 3, Tailwind, Vite)
vendor/lexcore/              vendored lexcore snapshot (corpus, corpus tooling, Lean core); never
                             edit by hand: scripts/sync_lexcore.py --from <lexcore checkout>
packs/  examples/  tests/
```
