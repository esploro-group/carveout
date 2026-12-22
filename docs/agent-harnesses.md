# Coding agents (Claude Code, Codex, Cursor, Gemini CLI)

Install carveout once, connect it to your coding agent, then ask the agent in plain words whether
an action is allowed: "Can I send this promotion to UK retail investors?" The agent picks a rule
pack, turns your description into facts, asks carveout, and reports the verdict with the clause it
relied on. You do not have to explain packs, facts or verdicts to it: the plugin's skills and the
MCP server's instructions do.

> [!WARNING]
> **Draft rules, no legal review.** Every rule in `packs/` has `status: draft`, and no lawyer has
> reviewed any of them. By default carveout escalates rather than calling anything compliant. Do
> not rely on any verdict for a real decision.

## What you get

| Harness | What you get | Setup |
|---|---|---|
| Claude Code | MCP server, three skills, `/carveout:doctor` | [Plugin](#claude-code) |
| OpenAI Codex CLI | MCP server and the same skills | [Plugin or `config.toml`](#codex) |
| Cursor | MCP server | [`.cursor/mcp.json`](#cursor) |
| Gemini CLI | MCP server | [`gemini mcp add`](#gemini-cli) |

The MCP server (`carveout mcp`) is read-only. Its tools are `check_action`, `explain_rule`,
`describe_facts`, `list_packs` and `lint_pack`; see [docs/integrations.md](integrations.md#mcp-server). The skills:

| Skill | Use it for | Example request |
|---|---|---|
| `carveout-check` | whether an action may go ahead: verdict, cited clause, open questions | "Is this promotion allowed to go to UK retail investors?" |
| `carveout-explain` | which provisions apply to an activity, and their verbatim text | "Which MiCA articles apply to a crypto custody service?" |
| `carveout-certify` | a Lean-checked certificate of a decision, for an audit record | "Certify that Rule 144 decision." |

Harnesses without skills get the essentials from the MCP server's instructions: one verdict, and
proceed only on `compliant`.

## Install carveout

The plugin and the MCP configurations below run the `carveout` command on your `PATH`; they do not
download anything. carveout is not published to PyPI or any registry, so install it from GitHub
with [uv](https://docs.astral.sh/uv/):

```sh
uv tool install 'carveout[mcp] @ git+https://github.com/esploro-group/carveout'
carveout --version
```

This needs Python 3.10 or later (uv fetches one if needed) and puts `carveout` in uv's tool
directory (`~/.local/bin` by default) with the `mcp` extra needed by `carveout mcp`. From a clone,
`uv tool install '.[mcp]'` does the same. To use the web UI as well, install
`'carveout[mcp,ui] @ git+https://github.com/esploro-group/carveout'`.
`carveout certify` also needs Lean 4: install [elan](https://github.com/leanprover/elan), which
fetches the pinned toolchain on first use.

If `carveout` is missing, the plugin's MCP server stops with a message that says how to install it,
and `/carveout:doctor` (Claude Code) tells you the same. If `carveout` is installed somewhere that
is not on the agent's `PATH`, set `CARVEOUT_BIN` to its full path.

## Claude Code

From your shell:

```sh
claude plugin marketplace add esploro-group/carveout
claude plugin install carveout@carveout
```

or inside a session:

```text
/plugin marketplace add esploro-group/carveout
/plugin install carveout@carveout
```

The marketplace is the carveout repository itself (`.claude-plugin/marketplace.json`); nothing is
fetched from anywhere else. Start a new session, then run `/carveout:doctor` to check the setup.

The plugin provides:

| Component | Name | Use |
|---|---|---|
| MCP server | `carveout` | `carveout mcp` on stdio: `check_action`, `explain_rule`, `list_packs`, `lint_pack`, `describe_facts` |
| Skill | `carveout-check` | Decide whether an action is allowed, and report the verdict honestly |
| Skill | `carveout-explain` | Find the provisions that apply and quote their text |
| Skill | `carveout-certify` | Run `carveout certify` and report the certificate |
| Command | `/carveout:doctor` | Check that `carveout`, its MCP tools and (optionally) Lean work |

Claude loads the skills when a request matches them, so "can we email this crypto promotion to
UK customers?" is enough.

To try a local checkout of the plugin without installing it: `claude --plugin-dir /path/to/carveout`.
To add only the MCP server, without skills:
`claude mcp add carveout -- carveout mcp`.

## Codex

### Plugin (MCP server and skills)

Codex reads the same marketplace file:

```sh
codex plugin marketplace add esploro-group/carveout
codex plugin add carveout@carveout
```

This installs the `carveout` MCP server and the `carveout-check`, `carveout-explain` and
`carveout-certify` skills (listed as `carveout:carveout-check` and so on). Pick one from `/skills`
or by typing `$`, or just describe the task and let Codex choose it.

### MCP server only

```sh
codex mcp add carveout -- carveout mcp
```

or add this to `~/.codex/config.toml` (or `.codex/config.toml` in a trusted project):

```toml
[mcp_servers.carveout]
command = "carveout"
args = ["mcp"]
startup_timeout_sec = 20
```

Without installing anything, `command = "uvx"` with
`args = ["--from", "carveout[mcp] @ git+https://github.com/esploro-group/carveout", "carveout", "mcp"]` also works.

To add the skills without the plugin, copy them into your user skills folder:

```sh
git clone --depth 1 https://github.com/esploro-group/carveout /tmp/carveout-src
mkdir -p ~/.agents/skills && cp -R /tmp/carveout-src/skills/carveout-* ~/.agents/skills/
```

### AGENTS.md is for contributors

The `AGENTS.md` at the root of the carveout repository tells agents how to use the CLI and how to
change carveout itself. For checking your own actions, use the skills above, or paste this snippet
into your own project's `AGENTS.md`:

```markdown
## Checking actions with carveout

Before a financial promotion, offer, resale, recommendation or order goes out, ask carveout.

1. Call `list_packs` and pick the pack for the action and jurisdiction. If none fits, say so.
2. Call `describe_facts(pack)`. Build facts only from what the user said. Leave unknown
   facts out; never invent one.
3. Call `check_action`. Proceed only if `verdict == "compliant"`. `escalate` means a person must
   decide; `not_applicable` is not a pass.
4. Report the verdict, each finding's rule and cited provision ids, and the `decision_id`, from
   the tool result. Quote provision text only from `explain_rule`.
5. Every bundled rule is a draft with no legal review: say so, and never call a result legal advice.
```

## Cursor

`.cursor/mcp.json` in your project (or `~/.cursor/mcp.json` for every project):

```json
{
  "mcpServers": {
    "carveout": {
      "type": "stdio",
      "command": "carveout",
      "args": ["mcp"]
    }
  }
}
```

Cursor has no carveout rules file yet; add the [project snippet](#agentsmd-is-for-contributors)
to your project's rules or `AGENTS.md`.

## Gemini CLI

User scope (omit `-s user` to add it to the project's `.gemini/settings.json`):

```sh
gemini mcp add -s user carveout carveout mcp
```

or in `~/.gemini/settings.json`:

```json
{
  "mcpServers": {
    "carveout": {
      "command": "carveout",
      "args": ["mcp"]
    }
  }
}
```

## Worked example

A real headless Claude Code session (`claude -p`, Claude Code 2.1.351) with the plugin installed
from a local checkout and `carveout` 0.1.0 on `PATH`. Decision ids are content hashes, so the same
facts on the same pack give the same ids on your machine; the wording of the answer will differ.

**User:** Can I send this promotion to UK retail investors? We are a UK firm, not FCA-authorised,
and we want to email UK retail customers an invitation to buy our crypto token. Nobody authorised
has approved the email.

**Agent** loads the `carveout-check` skill, calls `list_packs`, picks `uk-crypto-promotions`, and
checks the facts the user gave, first with the default approval gate:

```text
check_action {"pack": "uk-crypto-promotions",
              "facts": {"promo.targets_gb": true, "client.in_gb": true,
                        "product.kind": "qualifying_cryptoasset",
                        "promo.communicator_authorised": false,
                        "promo.approved_by_authorised_person": false}}
-> verdict "escalate", decision_id 1270c928...ecc49, unapproved_rules: all 14 rules (drafts)
```

then with `require_approved: false` to see what the draft rules say, adding the facts the
delegated FSMA s21 pack needs, and asks that pack directly:

```text
check_action {"pack": "uk-financial-promotion", "require_approved": false,
              "facts": {"comm.subject_matter": "sch1_paras_3_to_11",
                        "communicator.is_authorised": false,
                        "approval.content_approved_by_authorised_person": false,
                        "comm.form": "non_real_time", ...}}
-> verdict "escalate", decision_id 11998988...dfbfa
   finding uk.fsma.s21.financial_promotion_restriction: escalate,
   cites legislation-uk:ukpga/2000/8/section/21(1), 21(2), 21(2A), ...
```

and answers (first lines, unedited):

```text
No, not as things stand. carveout did not clear this email. Its verdict is escalate: a person has
to decide, because nothing in your description excuses the firm from the UK financial promotion
restriction. All of carveout's rules are unreviewed drafts, so this isn't legal advice. Even a
"compliant" result wouldn't mean you're cleared to send.
…
Questions that could change the answer
1. Is the firm on the FCA's register as an MLR-registered cryptoasset exchange provider or
   custodian wallet provider? …
```

The same plugin installed into Codex (`codex exec`, codex-cli 0.164.0) answered "Which MiCA
articles apply to a crypto custody service offered to clients in the EU?" with the
`carveout-explain` skill: `list_packs`, two `check_action` calls on `eu-mica-casp` and
`explain_rule` on the rules it returned, naming MiCA Articles 59, 66, 70 and 75 with their rule ids.

## Troubleshooting

| Symptom | Fix |
|---|---|
| The `carveout` MCP server shows as failed | Run `carveout --version` in a new shell. If it is missing, install it (see [Install carveout](#install-carveout)). GUI apps may not see your shell's `PATH`: set `CARVEOUT_BIN` (plugin) or use the absolute path from `which carveout` as `command`. |
| Every answer is `escalate` | Expected: every bundled rule is a draft, and the default approval gate escalates on unapproved rules. Ask the agent what "the draft rules say" to see `require_approved: false`; it is never a clearance. |
| `escalate` lists many unknown facts | A missing fact is unknown, never false. Answer the questions the agent lists and ask it to check again. |
| `pack ... not found` | `pack` is a bare id from `list_packs` (for example `us-rule-144`), never a path. |
| `list_packs` output is large | It includes every pack's declared facts (over 100 KB). Claude Code saves it to a file and reads it from there; that is normal. |
| `carveout certify` fails with a Lean error | Install [elan](https://github.com/leanprover/elan). The first certificate of a pack builds a Lean project and takes a few minutes. |
