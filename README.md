<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/banner-dark.svg">
  <img src="docs/assets/readme/banner-light.svg" width="100%" alt="carveout: a rulebook your agent checks before it acts. Allowed, not allowed, or ask a person, with the exact clause of the regulation it relied on. UK, EU and US financial rules. Draft rules, no legal review.">
</picture>

<h3 align="center">Check a financial action against the exact text of the regulation.</h3>

<p align="center">
  A verdict that cites the provision, escalation instead of a false "compliant", and a
  reproducible decision id for audit, optionally proved by the Lean 4 kernel.
</p>

<p align="center">
  <a href="https://github.com/esploro-group/carveout/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/esploro-group/carveout/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-14324f.svg"></a>
  <a href="pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-14324f.svg"></a>
  <a href="#quickstart"><img alt="MCP server: stdio" src="https://img.shields.io/badge/MCP-stdio-14324f.svg"></a>
  <a href="#status"><img alt="Status: draft rules, no legal review" src="https://img.shields.io/badge/status-draft-b79b52.svg"></a>
</p>

**carveout is a rulebook your AI agent checks before it acts.** Ask it "can I send this
promotion to UK retail investors?" and it answers: allowed, not allowed, ask a person, or "this
rulebook doesn't cover that". With every answer it quotes the exact clause of the regulation it
relied on, word for word. If a fact is missing, it asks rather than guesses. It can also produce a certificate that a
proof checker has verified: a machine-checked record that the rules were applied correctly.

Before a crypto promotion goes out, a private placement opens, restricted shares are resold or an
order hits the market, carveout gives a compliance team one of four answers: `compliant`,
`violation`, `escalate` or `not_applicable`. Every finding cites the provision behind it.

<a id="status"></a>

> [!WARNING]
> **Draft rules, no legal review.** Every rule in `packs/` has `status: draft`, and no lawyer
> has reviewed any of them. By default carveout therefore escalates rather than calling anything
> compliant. Do not rely on any verdict for a real decision.

## How a decision is made

```mermaid
flowchart LR
    A["Proposed action (e.g. email a crypto promotion to UK retail investors)"] --> B["Facts about it (missing = unknown, never assumed)"]
    B --> C["Rule pack: rules that quote the regulation word for word"]
    C --> D{"Decision"}
    D --> E["Allowed / not allowed / ask a person"]
    D --> F["The exact clause relied on, pinned by a hash of its text"]
    D --> G["Optional certificate, checked by the Lean proof checker"]
    classDef ink fill:#14324f,stroke:#b79b52,color:#fbfaf7
    class C,D ink
```

1. **Your agent describes the action as facts.** Anything nobody knows stays unknown.
2. **A rule pack decides.** Each rule cites the regulation's own text; an unknown fact or an
   unhandled carve-out means "ask a person", never "allowed".
3. **You get the answer with its evidence:** the clause, a reproducible decision id and, if you
   want one, a certificate.

<p align="center">
  <img src="docs/assets/readme/ui-first-screen.png" width="900" alt="The carveout web UI on tour step 1, under a 'Draft rules, no legal review' banner: an unauthorised UK firm emails UK retail investors a crypto promotion; the verdict is VIOLATION (exit code 3) on pack uk-financial-promotion, the finding uk.fsma.s21.financial_promotion_restriction, an explanation of why the rule fires, and the decision id">
</p>

## Use it from Claude Code or Codex

With [uv](https://docs.astral.sh/uv/) installed, install carveout, then add the plugin. The plugin
brings carveout's MCP server (MCP is the standard way an agent calls outside tools) and three
skills that tell the agent how to ask carveout and how to report its answer honestly:

```sh
uv tool install git+https://github.com/esploro-group/carveout

claude plugin marketplace add esploro-group/carveout    # Claude Code
claude plugin install carveout@carveout

codex plugin marketplace add esploro-group/carveout     # Codex
codex plugin add carveout@carveout
```

Then ask in plain words, for example:

- "Can I send this crypto promotion to UK retail investors? We're not FCA-authorised."
- "Which MiCA articles apply to a crypto custody service offered in the EU?"
- "We bought restricted shares five months ago. Can we resell them under Rule 144?"
- "Does this investment adviser ad with a client testimonial meet the SEC Marketing Rule?"
- "Certify that decision so our auditor can check it."

The agent picks a rule pack, turns your description into facts, asks carveout and reports the
verdict with the clause behind it. Here is a real session, trimmed:

<p align="center">
  <img src="docs/assets/readme/session.svg" width="860" alt="A real Claude Code session with the carveout plugin. The user asks whether a UK firm that is not FCA-authorised can email UK retail customers an invitation to buy its crypto token. The agent runs the carveout-check skill and the MCP tools list_packs, check_action and explain_rule, and answers: No, not as things stand; carveout's verdict is escalate, a person has to decide; all rules are unreviewed drafts, so this isn't legal advice. The deciding rule is uk.perg.8.37.unauthorised_communicator, citing fca:PERG 8.37.">
</p>

Setup for Cursor and Gemini CLI, the skills, a full worked example and troubleshooting:
**[docs/agent-harnesses.md](docs/agent-harnesses.md)**.

## Which one do I need?

**carveout is the rulebook; regulog is the guard that consults it from inside an agent.**

| | [carveout](https://github.com/esploro-group/carveout) | [regulog](https://github.com/esploro-group/regulog) |
|---|---|---|
| Question it answers | Is this action compliant with these provisions, given these facts? | May my agent take this action now? |
| Input | Typed facts (a flat mapping; a missing fact is unknown) | The agent's tool call or draft text, plus a client profile |
| Rules | Rule packs citing verbatim, sha256-pinned regulation; drafts, no legal review yet | carveout packs (`carveout:<pack-id>`), or regulog's own illustrative paraphrased sample rules |
| Output | `compliant`, `violation`, `escalate` or `not_applicable`, with cited provisions and a reproducible `decision_id` | `released`, `blocked`, `escalated` or `refused`, delivered inside LangChain, LangGraph, CrewAI, AutoGen or the Claude Agent SDK, with a replayable proof record |
| Use it when | You need the verdict itself: a backend check, a CI gate, an audit record, a Lean certificate | You want an agent's actions checked before they happen, in the framework you already use |

Use them together: carveout decides, regulog wires the decision into the agent.
[lexcore](https://github.com/esploro-group/lexcore) supplies the regulation text both rest on.

```mermaid
flowchart LR
    L["lexcore: regulation text word for word, hash-pinned, plus Lean models"] -->|"vendored corpus and Lean core"| C["carveout: rule packs, verdicts, certificates"]
    C -->|"carveout:pack-id backend"| R["regulog: the guard inside agent frameworks"]
    A["Claude Code, Codex, any MCP client"] -->|"plugin / MCP"| C
    F["LangChain, LangGraph, CrewAI, AutoGen, Claude Agent SDK"] --> R
    classDef ink fill:#14324f,stroke:#b79b52,color:#fbfaf7
    class C ink
```

carveout on its own, with only carveout installed:

```python
# carveout on its own: this snippet needs carveout and nothing else
import carveout

pack = carveout.load_pack("uk-financial-promotion")  # a pack id, or a directory holding one
decision = carveout.check(pack, {"communicator.is_authorised": False})  # all other facts unknown

print(decision.verdict, decision.is_compliant())  # escalate False: unknown never passes
print(decision.decision_id)  # sha256 of the decision record, the same on every re-run
```

and the two of them together, from a regulog checkout:

```python
# in a regulog checkout: uv sync --all-packages --all-extras
from regulog_carveout import CarveoutVerifier  # carveout: the rulebook
from regulog_integrations.base import ComplianceGate  # regulog: the guard

gate = ComplianceGate(
    verifier=CarveoutVerifier("uk-financial-promotion"), client_profile={"is_retail": True}
)
```

`regulog[carveout]` makes a carveout pack a regulog backend (`--rules-pack carveout:<pack-id>`
on its CLI, `rules_pack` on its server): a guarded tool runs only when carveout says `compliant`
(`released` in regulog), and anything else comes back to the agent as `blocked` or `escalated`,
with the statute text and the `decision_id`. carveout also ships a first-party
[Google ADK plugin](docs/integrations.md#google-adk) (`carveout[google-adk]`, Python 3.11+);
[regulog](https://github.com/esploro-group/regulog) provides the adapters for the other frameworks.
Install it with `uv sync --all-packages --all-extras` in a regulog checkout (carveout
needs Python 3.10+). Both projects are experimental: carveout's packs have had no legal review,
and regulog's sample rules are paraphrases.

<a id="quickstart"></a>

## Try it in a minute

With [uv](https://docs.astral.sh/uv/) installed, no clone and no setup:

```sh
uvx --from git+https://github.com/esploro-group/carveout carveout demo
```

`carveout demo` runs every verdict on bundled UK, EU and US packs, offline, in a few seconds,
then shows what to try next. From a clone:

```sh
git clone https://github.com/esploro-group/carveout.git && cd carveout
uv sync
uv run carveout demo       # the tour
uv run carveout ui         # the same tour, and every pack, in a local web UI
uv run carveout guide      # commands, verdicts, exit codes and JSON, for people and agents
```

![Real output of carveout demo: the draft-rules caveat, then the nine tour steps and their verdicts. 1 an unauthorised UK crypto promotion: VIOLATION (exit 3); 2 one fact unknown: ESCALATE (4); 3 a carve-out known but not yet encoded: ESCALATE (4); 4 the communicator is authorised: COMPLIANT (0); 5 the default refuses draft rules: ESCALATE (4); 6 outside the pack's scope: NOT_APPLICABLE (5); 7 delegation: VIOLATION (3); 8 an EU MiCA marketing communication: VIOLATION (3); 9 a US Rule 144 resale: VIOLATION (3)](docs/assets/readme/demo.svg)

<sub>The step-by-step output, with the cited verbatim text and its sha256, is in
[the full screenshot](docs/assets/screenshots/demo.png).</sub>

## What carveout can do

Every picture below is a real run of this repository; `scripts/screenshots/generate.py`
regenerates them.

**One verdict, with the exact provision behind it.** An unauthorised firm emails UK retail
investors a crypto promotion: `violation` of FSMA 2000 s21(1), cited against the verbatim
legislation.gov.uk text, each provision pinned by the sha256 of its text. The decision gets a
`decision_id` (the sha256 of the canonical record), so the same facts on the same pack always
give the same id, and the Lean 4 kernel can check the decision.

![The web UI showing tour step 1: VIOLATION (exit code 3) for uk-financial-promotion with its decision id; the finding uk.fsma.s21.financial_promotion_restriction; a strong-Kleene trace (applies YES AND violated YES AND NOT exception NO = fires YES); the cited provisions from legislation.gov.uk with verbatim text, sha256 and source links; and "Certify with Lean: certificate PASSED" with the certificate's sha256](docs/assets/screenshots/ui-violation-certify.png)

**Escalation instead of a false "compliant".** Remove one fact and the answer is `escalate`,
naming the facts a human must supply. Strong Kleene logic, no defaults: YES AND UNKNOWN is
UNKNOWN.

![The same promotion with fpo.a73za.by_registered_person removed: ESCALATE (exit code 4), "Why it escalated" lists the five unknown FPO art 73ZA facts, and the decision id differs](docs/assets/screenshots/ui-escalate-unknown.png)

**Every carve-out handled or escalated.** Regulation is full of "unless" and "does not apply
if". The ingester flags each one, and lint L1 fails until every rule that cites the provision
encodes it, marks it (known, not encoded yet, so it escalates) or excludes it with a reason.

![Rule detail for uk.fsma.s21.financial_promotion_restriction: 608 carve-out markers in the cited text (183 encoded, 340 marked, 85 excluded, all handled, so L1 passes), and each cited provision with its verbatim text, the highlighted marker ("But subsection (1) does not apply if") and the exception that handles it](docs/assets/screenshots/ui-rule.png)

![Tour step 3: the firm relies on an FPO exemption that the pack marks but does not encode yet, so the verdict is ESCALATE and the marked carve-outs (fpo-art-20-journalists and others) are listed for a human to check](docs/assets/screenshots/ui-escalate-marked.png)

**Packs that ask other packs.** `uk-crypto-promotions` asks `uk-financial-promotion` for its
s21 verdict on the same facts; the decision record carries the delegated decision and its id.

![Tour step 7: uk-crypto-promotions gives VIOLATION because the delegated uk-financial-promotion decision is violation (FPO art 73ZA(2): the exchange is in breach of an FCA s137S direction)](docs/assets/screenshots/ui-delegation.png)

**Coverage you can audit.** Rules by status, every exception with its reason, carve-out
markers handled and unhandled, scenarios and lint, for each of the 11 packs.

![Coverage tab for eu-mica-crypto: 38 draft rules, exceptions encoded, marked and excluded with reasons, every marker handled, scenarios passing and lint clean](docs/assets/screenshots/ui-coverage.png)

![The packs page: 11 packs across UK FSMA/FCA, EU MiCA and US SEC rules, with their sources (legislation.gov.uk, EUR-Lex, eCFR), rule and scenario counts, and delegation badges](docs/assets/screenshots/ui-packs.png)

**The same data for agents.** The read-only MCP server exposes `check_action`, `explain_rule`,
`describe_facts`, `list_packs` and `lint_pack`; the UI shows the real tool list and a real call.

![The MCP page: setup commands, the four tools with their read-only, idempotent, closed-world annotations and input schemas, and a real check_action call with its result](docs/assets/screenshots/ui-mcp.png)

## What a compliance team gets

- **A verdict that cites the exact provision.** Rules cite provision ids in a verbatim corpus
  ingested from eCFR, EUR-Lex and legislation.gov.uk, and each provision is pinned by the sha256
  of its text. If the text changes, a reviewed or approved rule drops back to draft.
- **Escalation instead of a false "compliant".** Verdicts use strong Kleene three-valued logic
  with no defaults. An unknown fact, a carve-out that is known but not yet encoded, or a rule
  nobody has approved can never produce `compliant`; the tool asks a human instead.
- **Every carve-out handled or escalated.** Regulation is full of "unless", "except" and "does
  not apply to". The ingester flags each one, and lint L1 fails until every rule that cites the
  provision encodes it, marks it as unknown (so it escalates) or excludes it with a reason.
- **Decisions checked by the Lean 4 kernel.** `carveout certify` exports the pack to Lean 4 and
  has the kernel check that the pack's semantics give that decision on those facts.
- **A reproducible decision id for audit.** `decision_id` is the sha256 of the canonical decision
  record, so the same facts on the same pack version always give the same id.
- **Rule packs across EU MiCA, UK FSMA/FCA and US SEC rules**, listed below, plus a CLI and a
  read-only MCP server.

## Jobs the packs cover today

| job | pack | rules | scenarios |
|-----|------|------:|----------:|
| Clear a UK financial promotion: FSMA s21 and the FPO 2005 exemptions | `uk-financial-promotion` | 1 | 69 |
| Clear a UK cryptoasset promotion: COBS 4.12A/B, PERG 8.37 (delegates s21 to the pack above) | `uk-crypto-promotions` | 14 | 27 |
| Clear an EU crypto offer, admission or marketing communication: MiCA Title II, Arts 4-14 | `eu-mica-crypto` | 38 | 139 |
| Check a crypto-asset service provider's conduct: MiCA Title V | `eu-mica-casp` | 23 | 84 |
| Screen for crypto market abuse: MiCA Title VI | `eu-mica-market-abuse` | 17 | 72 |
| Check a Reg D 506(b) or 506(c) offering, with Rule 501 definitions and 506(d)/(e) | `us-reg-d` | 13 | 70 |
| Check a Rule 144 resale of restricted or control securities | `us-rule-144` | 7 | 38 |
| Pre-trade market-access controls for broker-dealers (17 CFR 240.15c3-5) | `us-market-access` | 12 | 36 |
| Check a broker-dealer recommendation under Reg BI (17 CFR 240.15l-1) | `us-reg-bi` | 12 | 34 |
| Check an investment adviser ad under the Marketing Rule (17 CFR 275.206(4)-1) | `us-ia-marketing` | 21 | 86 |
| Securities Act s5 and s17(b) anti-touting, Form CRS | `us-sec-offerings` | 3 | 18 |

Every pack cites the verbatim corpus in `vendor/lexcore/corpus/` (see
[Where the corpus and the Lean core come from](#where-the-corpus-and-the-lean-core-come-from)),
except that `uk-crypto-promotions` still cites FCA Handbook paraphrases kept with the pack
(`packs/uk-crypto-promotions/paraphrase/`) until a Handbook export can be ingested into lexcore.
`us-rule-144` and `uk-financial-promotion` are proved in Lean to agree with lexcore's own
formalisations of the same law ([docs/lexcore.md](docs/lexcore.md)).

## Worked example: a Rule 144 resale

A non-affiliate wants to resell restricted shares of a reporting issuer, five months after
buying them. Facts go in a YAML file (this one is
[`examples/rule-144-resale.yaml`](examples/rule-144-resale.yaml)). A `null` or missing fact means
"unknown".

```yaml
sale.relies_on_rule_144: true
seller.affiliate: false
securities.restricted: true
seller.capacity: other
issuer.reporting_90d: true
issuer.reporting: true
issuer.filed_reports_12m: true
issuer.xbrl_submitted_12m: true
holding.full_months_elapsed: 5
issuer.shell_status: never_shell
sale.part_of_evasion_plan: false
```

`--no-require-approved` lets the draft rules decide, so you can see what they say:

```console
$ carveout check us-rule-144 --facts examples/rule-144-resale.yaml --no-require-approved
verdict: VIOLATION
pack: us-rule-144 0.2.0 (digest da66d98402e2fa56)
decision_id: 8916cd8cfd5d127af1b5b26d5043c687231196accc0c2937b2d3406f41857ef9
note: --no-require-approved: draft/reviewed rules counted as approved
  [violation] us.144.d.holding_period (draft) cites ecfr:17-CFR-230.144(d)(1)(i), ecfr:17-CFR-230.144(d)(1)(ii)
  - us.144.d.holding_period: violation
$ echo $?
3
```

The six-month holding period for a reporting issuer hasn't run, and the finding cites
17 CFR 230.144(d)(1). With seven months the verdict is `COMPLIANT` (exit code 0). If the holding
period is unknown (`holding.full_months_elapsed: null`), the verdict is `ESCALATE` and lists
`unknown facts: holding.full_months_elapsed`; it is never `COMPLIANT`. Without
`--no-require-approved`, the default, all three cases escalate, because no rule in the pack has
been approved.

## Use it from a coding agent

For Claude Code and Codex, the plugin above is the easiest route
([docs/agent-harnesses.md](docs/agent-harnesses.md)). Otherwise, point your agent at [AGENTS.md](AGENTS.md), or let it run `carveout guide --json`, which prints
the stable usage contract: commands, verdict meanings, exit codes, the facts format and a JSON
example. Every data command takes `--json`; with `--json`, errors are
`{"error": {"type": ..., "message": ...}}` on stdout.

| verdict | exit code | meaning |
|---|---:|---|
| `compliant` | 0 | every applicable rule is definitely not breached: the only pass |
| `violation` | 3 | at least one rule definitely fires; findings cite the provisions |
| `escalate` | 4 | something is unknown, marked or unapproved: ask a human |
| `not_applicable` | 5 | the pack's scope is not met; not compliant |

Exit code 1 is a pack or input error, 2 a usage error. To give an agent the MCP server:

```sh
claude mcp add carveout -- uvx --from 'carveout[mcp] @ git+https://github.com/esploro-group/carveout' carveout mcp
```

The tools are `check_action(pack, facts, require_approved=True)`, `explain_rule(pack, rule_id)`,
`describe_facts(pack)`, `list_packs()` and `lint_pack(pack)`, all read-only, idempotent and closed-world.
`pack` is a bare pack id. Use `describe_facts(pack)` before `check_action` to get fact names, types,
allowed enum values and documentation. Facts are sorted by name. Each `source_pack` identifies the declaring
pack, including delegated inputs. Leave unknown inputs out. The server rejects paths and keeps its
own paths out of results and errors.

Facts are a YAML or JSON mapping, flat (`promo.targets_gb: true`) or nested
(`promo: {targets_gb: true}`); `null` or a missing fact means unknown. Each pack declares its
facts in `packs/<id>/pack.yaml`, its scenarios are worked examples, and
`carveout demo --show-facts` prints a complete facts file. A `carveout facts <pack>` template
command is coming ([#1](https://github.com/esploro-group/carveout/issues/1)).

## Integrations

Every way to plug carveout into your stack, each proven by a test. Copy-paste setup for each,
including Claude Desktop, Cursor and VS Code, is in **[docs/integrations.md](docs/integrations.md)**,
and every code block there is run by the test suite.

| surface | use it when | one-line start | verified by |
|---|---|---|---|
| [Python library](docs/integrations.md#python-library) | your backend decides in-process | `carveout.check(carveout.load_pack("us-rule-144"), facts)` | `test_python_quickstart_snippet`, `test_gate_promotion_example` |
| [CLI gate](docs/integrations.md#cli-in-ci-cd-and-scripts) | CI/CD, pre-commit, shell scripts (exit 0 only for `compliant`) | `carveout check us-rule-144 --facts facts.yaml --json` | `test_shell_gate_snippet`, `test_github_actions_gate`, `test_pre_commit_hook_real` |
| [MCP server](docs/integrations.md#mcp-server) | an AI agent or assistant should check actions | `claude mcp add carveout -- uvx --from 'carveout[mcp] @ git+https://github.com/esploro-group/carveout' carveout mcp` | `test_mcp_real_client_calls_every_tool`, `test_mcp_config_snippets_start_a_working_server` |
| [Local HTTP API](docs/integrations.md#local-http-api) | a local tool or another language needs JSON over HTTP | `curl -X POST http://127.0.0.1:8765/api/check ...` | `test_http_snippets` |
| [Decision records](docs/integrations.md#decision-records-for-audit) | you need an audit trail you can verify later | `carveout.verify_record(record)` | `test_decision_record_snippet_is_real`, `test_decision_id_is_deterministic_across_surfaces` |
| [Lean certificates](docs/integrations.md#certify-a-decision-in-lean) | a decision must be checked by a proof kernel | `carveout.certify(pack, facts)` | `test_certify_snippet` (Lean job) |
| [Google ADK](docs/integrations.md#google-adk) | your Google ADK agent's tool calls should pass a rule pack | `CarveoutAdkPlugin("uk-financial-promotion", facts_from)` | `test_adk_plugin_snippet`, `test_adk_plugin_gates_tool_calls` |
| [regulog](docs/integrations.md#agent-frameworks-regulog) | you use LangChain, LangGraph, CrewAI, AutoGen or the Claude Agent SDK | see [regulog](https://github.com/esploro-group/regulog) | (in regulog) |
| [shadowdesk](https://github.com/esploro-group/shadowdesk) | a trading agent's crypto orders should be checked for market abuse | `shadowdesk setup` installs carveout; the stack desk runs `eu-mica-market-abuse` on every crypto proposal | (in shadowdesk) |

shadowdesk uses the pack as an **advisory** check: it journals the full decision record, but the verdict never changes its risk gate's answer while the pack's rules are drafts.

Beyond `CarveoutAdkPlugin` (`carveout[google-adk]`) for Google ADK, frameworks reach carveout
through MCP, Python, the CLI or HTTP, and [regulog](https://github.com/esploro-group/regulog)
provides adapters for the other frameworks
(`regulog[carveout]` runs carveout packs as a regulog backend: see
[regulog's carveout page](https://github.com/esploro-group/regulog/blob/main/documentation/docs/carveout.md)).

**Related: [regllm](https://github.com/esploro-group/regllm).** regllm turns regulation text into
cited training and test data for fine-tuning services, and scores a tuned model's answers. It is
planned to turn carveout's golden scenarios into test cases with known Yes/No answers
([regllm#32](https://github.com/esploro-group/regllm/issues/32)), so a team can check whether a
model reaches the same verdict as a pack on the same facts and cites the same provision. Because the
rules are drafts, that measures agreement with a draft rulebook, not legal correctness.

## Web UI

```sh
uv run carveout ui                      # in a clone, after `uv sync`
uvx --from 'carveout[ui] @ git+https://github.com/esploro-group/carveout' carveout ui
```

It serves a local UI on <http://127.0.0.1:8765/> and opens your browser: the guided tour, all 11
packs with their rules, the verbatim cited text, the carve-out markers and how each is handled,
coverage and lint, a check page that takes YAML or JSON facts and explains the verdict rule by
rule, Lean certification of any result when Lean is installed, and the MCP view. It is read-only
apart from running checks and certificates, binds to 127.0.0.1, accepts pack ids only, and needs
no Node: the Vue front end is prebuilt into the package (source in `ui/`).

![The tour page of the web UI: the four verdicts and their exit codes, then a card per tour step (violation, escalate on an unknown fact, escalate on a marked carve-out, compliant, the default approval gate, not applicable, delegation, MiCA, Rule 144), under a "Draft rules, no legal review" banner](docs/assets/screenshots/ui-tour.png)

## Install

carveout is not on PyPI yet. Run it with `uvx` as above, or install it from a clone with
[uv](https://docs.astral.sh/uv/):

```sh
git clone https://github.com/esploro-group/carveout.git
cd carveout
uv sync --all-extras        # extras: `ingest` (httpx, lxml), `mcp` (mcp) and `ui` (starlette, uvicorn)
uv run carveout packs       # list the bundled packs
```

`carveout certify` and `carveout export-lean --build` also need Lean 4. Install
[elan](https://github.com/leanprover/elan); it fetches the pinned toolchain
(`leanprover/lean4:v4.37.1`) on first use.

## CLI

```sh
uv run carveout demo                                  # guided tour (--json, --show-facts)
uv run carveout guide                                 # usage for people and agents (--json)
uv run carveout packs                                 # list packs
uv run carveout lint us-rule-144                      # L1-L6, blocking in CI (L6 warns only)
uv run carveout report us-rule-144                    # coverage: rule/exception status, markers
uv run carveout report us-rule-144 --sensitivity      # + facts whose change reverses a scenario's verdict
uv run carveout explain us-rule-144 us.144.d.holding_period
uv run carveout check us-rule-144 --facts examples/rule-144-resale.yaml [--no-require-approved] [--pack-digest HEX] [--approvals FILE] [--json]
uv run carveout certify us-rule-144 --facts examples/rule-144-resale.yaml   # needs Lean 4
uv run carveout ui                                    # local web UI
uv run carveout mcp                                   # read-only MCP server on stdio
```

See [SPEC.md: lint codes](SPEC.md#lint-blocking-in-ci) for the L1-L6 checks and their severities.

Only `compliant` exits 0, so a script can't mistake any other answer for a pass.
Undeclared fact names and ill-typed values are rejected, and `--pack-digest HEX`
(or `expect_digest=...` in `load_pack()` / `check()`) fails closed if the pack
digest differs. `--approvals FILE` lets your own compliance function approve rules for your
deployment without editing the pack: a separate file, tied to one `pack_digest`, that the decision
record names ([SPEC.md: approval overlay](SPEC.md#approval-overlay)).

![carveout check on an EU crypto marketing communication. The verdict is VIOLATION: rule eu.mica.art7.1d.white_paper_not_stated_published fires and cites MiCA Art 7(1) and 7(1)(d) (eurlex:32023R1114:art7(1)(d)), with the decision id, and the command exits with code 3](docs/assets/screenshots/check-violation.png)

![The same check after the fact promo.states_white_paper_published_with_contacts is deleted from the facts file. The verdict is ESCALATE, not COMPLIANT: the same rule and MiCA Art 7(1)(d) citation are listed with "unknown facts: promo.states_white_paper_published_with_contacts", and the command exits with code 4](docs/assets/screenshots/check-escalate.png)

<sub>The CLI on <code>examples/eu-mica-promotion.yaml</code>, with <code>--no-require-approved</code>
so the draft rules can decide; remove one fact and the answer becomes <code>escalate</code>, never
<code>compliant</code>.</sub>

## How it works

```mermaid
flowchart LR
    A["Regulation text<br/>eCFR, EUR-Lex,<br/>legislation.gov.uk"] -->|carveout ingest| B["Verbatim corpus<br/>sha256 per provision,<br/>carve-out markers"]
    B --> C["Rule pack<br/>YAML rules citing<br/>provision ids"]
    C -->|carveout lint| D["Lint<br/>every marker handled (L1)"]
    D --> E["carveout check<br/>verdict + decision id"]
    E -->|carveout certify| F["Lean 4 kernel<br/>checks the decision"]
```

1. **Ingest the regulation verbatim.** `uv run carveout ingest ecfr "17 CFR 230.144"` (also
   `legislation-uk uksi/2005/1529`, `eurlex 32023R1114`, `fca-handbook "COBS 4"`; add
   `--as-of YYYY-MM-DD` for a point-in-time version) writes `corpus/<source>/<doc>.jsonl`: one
   provision per line, with its sha256 and the carve-out markers the detector found ("unless",
   "except", "does not apply to", ...). The bundled packs read the corpus vendored from lexcore
   (`vendor/lexcore/corpus/`), so a document they cite is added there, through lexcore.
2. **Write rules** in `packs/<id>/` that cite provision ids, and **lint** until clean with
   `uv run carveout lint <id>`. Lint L1 fails until every carve-out marker of every cited
   provision is handled.
3. **Check** an action with `uv run carveout check <id> --facts facts.yaml`.
4. **Certify** the decision in Lean 4 with `uv run carveout certify <id> --facts facts.yaml`. It
   exports the pack as a Lake project, builds it, and has the Lean kernel check that the pack's
   semantics give the engine's decision on those facts (or `--expect '{"verdict": "violation"}'`).
   Delegated packs are certified first. `uv run carveout export-lean <id> out/ --build` exports
   the project on its own. The project includes generic theorems (fail-closed properties,
   monotonicity in the facts) and per-pack checks such as "every marker is handled".

![carveout report for the eu-mica-crypto pack: 38 rules, all draft; 216 exceptions (184 encoded, 1 marked, 31 excluded); 537 exception markers in cited provisions with 0 unhandled; 139 scenarios with 0 failing; lint 0 errors](docs/assets/screenshots/report.png)

<sub><code>carveout report</code> shows how every carve-out in the cited MiCA text is handled
(detail lines filtered out).</sub>

![carveout certify on the EU crypto promotion example. The output reads "certificate: PASSED", with the expected verdict violation matching the engine's verdict and decision id, the certificate's sha256, and exit code 0](docs/assets/screenshots/certify.png)

<sub><code>carveout certify</code> exports the pack to Lean 4, and the Lean kernel checks that the
pack's semantics give <code>violation</code> on those facts.</sub>

### Fail-closed semantics

- There is exactly one answer: `compliant`, `violation`, `escalate` or `not_applicable` (the
  pack's scope is definitely not met). `not_applicable` is not compliant:
  `Decision.is_compliant()` is true only for `compliant`, and a `Verdict` has no truth value.
- Evaluation uses strong Kleene three-valued logic with no defaults. An absent fact is unknown.
- With `require_approved` (the default), any rule that is not `approved` and might apply forces
  `escalate`: a draft rule that did not fire cannot vouch for compliance.
- A hypothesis property test checks that forgetting facts never turns a non-compliant answer into
  `compliant`. Differential tests compare the engine, an independent reference evaluator and the
  Lean model on random inputs.
- A reviewed or approved rule whose cited text changes drops back to draft.

### Carve-outs: handled or escalated

Regulation is full of carve-outs. The ingest detector flags each one as a marker, and lint L1
makes every rule that cites the provision account for every marker in one of three ways:

- **encoded**: the carve-out is a condition (`when`). If it holds, the rule does not fire.
- **marked**: the carve-out is known but not encoded yet. It counts as *unknown*, so a rule that
  would otherwise fire escalates instead. An optional `when` limits it to the cases it can reach.
- **excluded**: it is not a carve-out from this rule (a detector false positive, or relief
  handled elsewhere). It needs a reason and is listed in `carveout report`.

A pack's scope (`scope_handles`) or a fact whose definition absorbs the carve-out (fact
`cites`/`handles`) can also handle markers. Exceptions shared by many rules live in
`exceptions/*.yaml` and are used as `- use: <id>`. A rule can ask another pack for its verdict
(`{pack: [uk-financial-promotion, compliant]}`). If that pack escalates, the answer is unknown.

## Writing rules

[SPEC.md](SPEC.md) is the contract and has the full grammar. A rule
`fires = applies AND violated AND NOT (any exception)`. Every exception marker in a provision a
rule cites, including through its exceptions, must be listed in some exception's `handles` (L1).
Reusable conditions go in `pack.yaml` under `conditions:` and are used as `{ref: name}`.
Scenarios (`scenarios/*.yaml`) are golden tests: `facts`, an optional `require_approved`, and
`expect: {verdict, findings: {rule_id: violation|escalate}}`, matched exactly.

Packs find their corpus through `corpus_roots` in `pack.yaml` (relative to the pack), after any
`--corpus DIR` and `$CARVEOUT_CORPUS_PATH`. Packs are found by id under `$CARVEOUT_PACKS_PATH`,
`./packs` and the repository's `packs/`.

## Layout

```
src/carveout/model.py        Tri, conditions, FactSpec, Rule, RuleException, Pack, Finding, Verdict
src/carveout/dsl.py          YAML pack loading, pack discovery, corpus roots
src/carveout/api.py          public Python API (carveout.__all__): load_pack, check, load_approvals, verify_record, certify
src/carveout/engine.py       evaluator, verdicts, Decision record
src/carveout/lint.py         lint, coverage report, rule explanations
src/carveout/provenance.py   text hashes, pack digest, decision ids
src/carveout/corpus.py       corpus JSONL and provision lookup
src/carveout/cli.py          typer CLI
src/carveout/mcp_server.py   MCP server (official MCP Python SDK)
src/carveout/safety.py       pack-id-only resolution and path redaction for the servers
src/carveout/demo.py         carveout demo; tour.py holds the steps, data/ their facts
src/carveout/guide.py        carveout guide
src/carveout/ui/             web UI server (Starlette) and the prebuilt front end (static/)
ui/                          web UI front end source (Vue 3, TypeScript, Tailwind, Vite)
src/carveout/ingest/         `carveout ingest` (the connectors and detector are lexcore's)
src/carveout/lean/           Lean 4 exporter, certificates, reference evaluator, differential tests
packs/                       rule packs
examples/                    example facts files
scripts/screenshots/         regenerates the README screenshots from real runs
vendor/lexcore/              vendored lexcore snapshot: corpus/ (verbatim provisions, MANIFEST.json),
                             src/lexcore/ (corpus tooling), Lexcore/ (Lean core); see below
scripts/sync_lexcore.py      refreshes vendor/lexcore from a lexcore checkout
tests/fixtures/corpus/       paraphrase corpus for tests (regenerate: uv run python tests/fixtures/build_corpus.py)
packs/<id>/lean/             lexcore bridge: proof that the pack agrees with a lexcore formalisation
```

## Where the corpus and the Lean core come from

The verbatim regulation corpus, the Python code that fetches, parses and verifies it, and the Lean
semantics with its generic proofs (`Lexcore.Core`, `Lexcore.Theorems`, `Lexcore.Lits`) come from
[lexcore](https://github.com/esploro-group/lexcore), a separate library of pinned regulation.
carveout vendors a checksummed snapshot of it in `vendor/lexcore/` rather than depending on it
directly; moving to a pinned dependency is
[lexcore#11](https://github.com/esploro-group/lexcore/issues/11). `vendor/lexcore/LEXCORE_COMMIT`
records the source commit, and `vendor/lexcore/CHECKSUMS` covers every file (a test and a CI step
check it). Exported Lean projects import `Lexcore.Core`. The `us-rule-144` and
`uk-financial-promotion` projects also import lexcore's formalisations
(`Lexcore.US.CFR17.Rule144Conditions`, and `Lexcore.UK.FSMA.S21` with
`Lexcore.UK.FPO.Investors`). They prove the pack agrees with
them, and every certificate of those packs proves lexcore's verdict too. See
[docs/lexcore.md](docs/lexcore.md).

Vendored lexcore commit: `6a3ab92623841034fa84893ed3317dd140dc2a56`. To bump it, pull lexcore and
run `uv run python scripts/sync_lexcore.py --from <lexcore checkout>`. Then update this line and
the one in docs/lexcore.md, and commit. Do not edit `vendor/lexcore/` by hand.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, tests and how to add a rule or a pack, and
[AGENTS.md](AGENTS.md) if you work with a coding agent. Good first issues are labelled
[`good first issue`](https://github.com/esploro-group/carveout/labels/good%20first%20issue).
Corrections that cite the provision text are especially welcome. Please follow the
[Code of Conduct](CODE_OF_CONDUCT.md), and report vulnerabilities as described in
[SECURITY.md](SECURITY.md).

<!-- contributors:start -->
## Contributors

Thank you to everyone who has contributed:

<a href="https://github.com/sunny-chokshi" title="sunny-chokshi"><img src="https://github.com/sunny-chokshi.png?size=96" width="48" height="48" alt="sunny-chokshi"></a> <a href="https://github.com/suirindo" title="suirindo"><img src="https://github.com/suirindo.png?size=96" width="48" height="48" alt="suirindo"></a><a href="https://github.com/Aaryanvyas" title="Aaryanvyas"><img src="https://github.com/Aaryanvyas.png?size=96" width="48" height="48" alt="Aaryanvyas"></a><a href="https://github.com/Yurii201811" title="Yurii201811"><img src="https://github.com/Yurii201811.png?size=96" width="48" height="48" alt="Yurii201811"></a><a href="https://github.com/anjalisrgi" title="anjalisrgi"><img src="https://github.com/anjalisrgi.png?size=96" width="48" height="48" alt="anjalisrgi"></a><a href="https://github.com/DEMONCODEX" title="DEMONCODEX"><img src="https://github.com/DEMONCODEX.png?size=96" width="48" height="48" alt="DEMONCODEX"></a><a href="https://github.com/dantebo3010" title="dantebo3010"><img src="https://github.com/dantebo3010.png?size=96" width="48" height="48" alt="dantebo3010"></a><a href="https://github.com/KangW1201" title="KangW1201"><img src="https://github.com/KangW1201.png?size=96" width="48" height="48" alt="KangW1201"></a><a href="https://github.com/kunaltaydetayde7552-ship-it" title="kunaltaydetayde7552-ship-it"><img src="https://github.com/kunaltaydetayde7552-ship-it.png?size=96" width="48" height="48" alt="kunaltaydetayde7552-ship-it"></a><a href="https://github.com/pawanshrivas7" title="pawanshrivas7"><img src="https://github.com/pawanshrivas7.png?size=96" width="48" height="48" alt="pawanshrivas7"></a><a href="https://github.com/zigma51" title="zigma51"><img src="https://github.com/zigma51.png?size=96" width="48" height="48" alt="zigma51"></a><a href="https://github.com/Ganeshredd" title="Ganeshredd"><img src="https://github.com/Ganeshredd.png?size=96" width="48" height="48" alt="Ganeshredd"></a><a href="https://github.com/Fr0styBox" title="Fr0styBox"><img src="https://github.com/Fr0styBox.png?size=96" width="48" height="48" alt="Fr0styBox"></a><a href="https://github.com/WTFitsmemyself" title="WTFitsmemyself"><img src="https://github.com/WTFitsmemyself.png?size=96" width="48" height="48" alt="WTFitsmemyself"></a><a href="https://github.com/mzbgq29-ui" title="mzbgq29-ui"><img src="https://github.com/mzbgq29-ui.png?size=96" width="48" height="48" alt="mzbgq29-ui"></a><a href="https://github.com/aswinprem77" title="aswinprem77"><img src="https://github.com/aswinprem77.png?size=96" width="48" height="48" alt="aswinprem77"></a><a href="https://github.com/NirbhaySirsikar" title="NirbhaySirsikar"><img src="https://github.com/NirbhaySirsikar.png?size=96" width="48" height="48" alt="NirbhaySirsikar"></a><a href="https://github.com/GodBoii" title="GodBoii"><img src="https://github.com/GodBoii.png?size=96" width="48" height="48" alt="GodBoii"></a><a href="https://github.com/liu-yanhwr" title="liu-yanhwr"><img src="https://github.com/liu-yanhwr.png?size=96" width="48" height="48" alt="liu-yanhwr"></a><a href="https://github.com/nourddinak" title="nourddinak"><img src="https://github.com/nourddinak.png?size=96" width="48" height="48" alt="nourddinak"></a><a href="https://github.com/77sorryz" title="77sorryz"><img src="https://github.com/77sorryz.png?size=96" width="48" height="48" alt="77sorryz"></a><a href="https://github.com/sanda-tt" title="sanda-tt"><img src="https://github.com/sanda-tt.png?size=96" width="48" height="48" alt="sanda-tt"></a><a href="https://github.com/EnKoRevenge" title="EnKoRevenge"><img src="https://github.com/EnKoRevenge.png?size=96" width="48" height="48" alt="EnKoRevenge"></a><a href="https://github.com/pxf0rge" title="pxf0rge"><img src="https://github.com/pxf0rge.png?size=96" width="48" height="48" alt="pxf0rge"></a><a href="https://github.com/kindragos" title="kindragos"><img src="https://github.com/kindragos.png?size=96" width="48" height="48" alt="kindragos"></a><a href="https://github.com/uniplanck" title="uniplanck"><img src="https://github.com/uniplanck.png?size=96" width="48" height="48" alt="uniplanck"></a><a href="https://github.com/Jignesh5049" title="Jignesh5049"><img src="https://github.com/Jignesh5049.png?size=96" width="48" height="48" alt="Jignesh5049"></a><a href="https://github.com/alessiocapelli9-max" title="alessiocapelli9-max"><img src="https://github.com/alessiocapelli9-max.png?size=96" width="48" height="48" alt="alessiocapelli9-max"></a><a href="https://github.com/rajatkolhapure" title="rajatkolhapure"><img src="https://github.com/rajatkolhapure.png?size=96" width="48" height="48" alt="rajatkolhapure"></a><a href="https://github.com/nikexiaobai" title="nikexiaobai"><img src="https://github.com/nikexiaobai.png?size=96" width="48" height="48" alt="nikexiaobai"></a><a href="https://github.com/SHREYASJHA148" title="SHREYASJHA148"><img src="https://github.com/SHREYASJHA148.png?size=96" width="48" height="48" alt="SHREYASJHA148"></a><a href="https://github.com/ihprokinguni2042-crypto" title="ihprokinguni2042-crypto"><img src="https://github.com/ihprokinguni2042-crypto.png?size=96" width="48" height="48" alt="ihprokinguni2042-crypto"></a><a href="https://github.com/rajkksns" title="rajkksns"><img src="https://github.com/rajkksns.png?size=96" width="48" height="48" alt="rajkksns"></a>

Want to join them? Pick a [good first issue](https://github.com/esploro-group/carveout/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22+no%3Aassignee), comment to claim it, and see [CONTRIBUTING.md](CONTRIBUTING.md).
Your merged work also counts toward **[Esploro talent](https://github.com/esploro-group/talent)**, the hub where organisations find and hire people who have shipped esploro-group projects.
<!-- contributors:end -->

## License

Apache-2.0; see [LICENSE](LICENSE). The regulatory text under `vendor/lexcore/corpus/` keeps its
source licence, recorded per document in its `MANIFEST.json`:
UK legislation under the Open Government Licence v3.0, EU law under the Commission reuse policy
(Decision 2011/833/EU), and US federal regulations in the public domain.
