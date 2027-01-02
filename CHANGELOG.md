# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - Unreleased

First public version.

### Added

- `CarveoutAdkPlugin`: gate Google ADK tool calls on rule-pack verdicts ([#195](https://github.com/esploro-group/carveout/issues/195)).
- `carveout compare OLD NEW` runs both versions of a pack on the same scenarios and lists every
  changed verdict, exiting non-zero when a change loosens one (FINOS AIGF RI-24,
  [#189](https://github.com/esploro-group/carveout/issues/189)).
- Evidence for facts ([#126](https://github.com/esploro-group/carveout/issues/126)): an optional
  top-level `evidence` key in a facts file (also `check(..., evidence=...)`) maps a fact name to
  where it was read from (`system`, `ref`, optional `span` `{start, end}` and optional `sha256`;
  unknown entry keys are errors, so typos cannot pass silently). The evidence is copied into the
  decision record next to each finding whose rule read the fact, and is part of the hashed
  content: the same facts with different evidence give different `decision_id`s. Records made
  without evidence are byte-for-byte unchanged. Documented in `docs/integrations.md`
  ("Evidence for facts"); `carveout guide --json` names the field. The top-level `evidence`
  key is reserved: lint L2 refuses a fact named `evidence` or `evidence.*`.
- Deployer approval overlay ([#79](https://github.com/esploro-group/carveout/issues/79)):
  `carveout check --approvals FILE` (also `certify`, and `check(..., approvals=...)` with
  `carveout.load_approvals`) approves rules for a deployment without editing the pack. The overlay
  names the pack and its `pack_digest` and is refused for any other pack version; each entry pins
  the cited hashes it was reviewed against and drops back to the pack's status if they differ. The
  decision record gains an `approvals` key (overlay sha256, approvals in force) only when an
  overlay is given; records without one are byte-for-byte unchanged. Format in SPEC.md.
- `carveout scenarios <pack>` (and `carveout.scenario_records(pack)`) exports each scenario with
  the decision carveout reaches on it, as JSON Lines: facts with their declared type and doc,
  unknown facts, the expected and actual verdict, findings with sha256-pinned cites, and whether
  they match. Deterministic, because decisions use the pinned `decided_at` that lint L5 uses. The
  format is in `docs/integrations.md` ("Scenario export") and is what regllm reads for
  [regllm#32](https://github.com/esploro-group/regllm/issues/32).
- `carveout report --summary` hides individual exceptions while keeping coverage counts,
  unhandled markers and lint errors visible.
- Fail-closed engine with strong-Kleene three-valued evaluation. Verdicts are `compliant`,
  `violation`, `escalate` and `not_applicable`; unknown facts, marked carve-outs and unapproved
  rules can never produce `compliant`.
- Verbatim corpus ingestion from eCFR, EUR-Lex, legislation.gov.uk and the US Code (FCA
  Handbook from a local export), with sha256-pinned provisions and a carve-out marker detector.
- Pack lint (L1 to L6). L1 requires every carve-out marker in a cited provision to be encoded,
  marked or excluded.
- Lean 4 exporter, per-decision certificates checked by the Lean kernel, and differential tests
  between the engine, a reference evaluator and the Lean model.
- Draft rule packs: `eu-mica-crypto`, `eu-mica-casp`, `eu-mica-market-abuse`,
  `uk-financial-promotion`, `uk-crypto-promotions`, `us-reg-bi`, `us-ia-marketing`, `us-reg-d`,
  `us-rule-144`, `us-market-access` and `us-sec-offerings`.
- `carveout` CLI (`packs`, `lint`, `report`, `explain`, `check`, `ingest`, `export-lean`,
  `certify`, `mcp`) and a read-only MCP server.
- Read-only MCP tool `describe_facts(pack)` lists accepted inputs in name order, including
  the declaring pack for delegated facts.
- `carveout report --sensitivity` (`--sensitivity-top N`): per approval mode, the facts whose change
  reverses a bundled scenario's verdict most often, with distinct scenarios tested and the facts no
  scenario tested; `--json` adds a `sensitivity` key. The analysis is `carveout.sensitivity`.
- `carveout demo`: a guided tour of every verdict on bundled UK, EU and US packs, offline, with
  the cited verbatim text, decision ids, delegation and, if Lean is installed, a certificate.
- `carveout guide` (`--json`): stable usage for people and coding agents. Bare `carveout` prints
  an overview; `carveout --version`.
- Claude Code and Codex plugin (`carveout@carveout`): the MCP server, the `carveout-check`,
  `carveout-explain` and `carveout-certify` skills and `/carveout:doctor`; setup for Claude Code,
  Codex, Cursor and Gemini CLI in `docs/agent-harnesses.md`.
- `--json` errors: `{"error": {"type", "message"}}` on stdout. `carveout packs --json` lists
  title, version, rules, scenarios and delegates.
- `carveout ui` (extra `ui`): a local web UI (Vue 3 + Tailwind, prebuilt) over a small JSON API:
  the tour, every pack's rules with verbatim cited text and carve-out handling, checks with a
  strong-Kleene trace, coverage and lint, Lean certification jobs and the MCP view.
- The wheel bundles the packs and the corpus, so `uvx --from git+...` works without a clone.
- AGENTS.md and llms.txt.
- A public Python API (`carveout.__all__`): `load_pack` (by id or directory), `check`,
  `Decision`, `Finding`, `Verdict`, `verify_record` and `certify`.
- docs/integrations.md: every integration surface (Python, CLI in CI and pre-commit, MCP in
  Claude Code, Claude Desktop, Cursor and VS Code, the local HTTP API, decision records, Lean
  certificates, regulog), each verified by a test; every code block on the page is executed by
  the test suite. Examples in `examples/python/` and `examples/ci/`.

- lexcore bridges (docs/lexcore.md). `packs/<id>/lean/LexcoreBridge.lean` imports a lexcore
  formalisation and proves the pack agrees with it. The export copies the vendored lexcore library
  into the pack's project, and every certificate of the pack also proves lexcore's verdict on its
  input (`lexcore_agrees`, reported as `lexcore_verdict`).
  - `us-rule-144` ≡ `Lexcore.US.CFR17.Rule144Conditions` on every input (`decision_eq`), and
    agrees with lexcore's (b)(1) model (`harbour_implies_b1`, `b1_harbour_clears`).
  - `uk-financial-promotion` ≡ `Lexcore.UK.FSMA.S21` in scope, with the pack's FPO exemptions as
    lexcore's Treasury-order input.
- CI checks `vendor/lexcore` with `scripts/sync_lexcore.py --check`.
- CI exports a CycloneDX 1.5 SBOM of the locked runtime dependencies from `uv.lock`, checks it
  with `scripts/check_sbom.py` and uploads it as the `carveout-sbom-cyclonedx` artifact (#42).
- Signed decision records (needs the `sign` extra, offline, no network): `carveout keygen` makes
  an Ed25519 keypair; `carveout check --sign KEYFILE --sign-out SIGFILE` writes a detached
  signature over the record's exact canonical JSON (every field, including `decided_at`);
  `carveout verify RECORD SIGNATURE --public-key PUBFILE_OR_HEX` checks that the signature was
  made by that trusted key (required; the key embedded in a signature is never trusted on its
  own, so a record edited and re-signed with another key fails) and that the record still hashes
  to its own `decision_id`, failing on any edit to either. `keygen` creates the private key with
  mode 0600 and never overwrites an existing key. `Decision.sign()` and
  `carveout.provenance.{sign_record,verify_signature,generate_signing_key}` are the Python
  equivalents (#43).
- `eu-mica-market-abuse`: draft rules for MiCA Art 91(3)(a) (dominant position over supply or
  demand) and Art 91(3)(b)(i)-(iii) (orders that disrupt the trading platform, obscure genuine
  orders, or create a false or misleading signal), with 19 golden scenarios. New facts include
  share of available supply, peak message rate, order-to-trade ratio, cancellations within a
  window and one-sided order-book depth share. Their thresholds are named conditions
  (`illustrative_*`) in `pack.yaml`: illustrative and configurable, not from MiCA and not legal
  guidance; each is combined with a reviewer-judgement fact so a value below the threshold
  escalates rather than passes (#81).
- `eu-mica-market-abuse`: draft rules for attempted insider dealing (MiCA Art 89(2)) and
  attempted market manipulation (Art 91(1)), `eu.mica.art89.2.attempted_insider_dealing` and
  `eu.mica.art91.1.attempted_market_manipulation`, on two reviewer-judgement facts,
  `attempt.insider_dealing` and `attempt.market_manipulation`. Completed-conduct rules are
  unchanged, so a finding names attempted or completed conduct. The design is in the pack's new
  `README.md`; 11 golden scenarios cover attempted, completed, neither and unknown (#118).

### Changed

- Re-vendored lexcore after lexcore#118: container provisions are pinned to their child-derived
  hash, and container markers have a null span (#104). Container rows (such as FPO article 12)
  are marked `container: true` and no longer carry `sha256("")`; marker ids are unchanged. The
  snapshot is lexcore `6a3ab92`, which also moves the Lean toolchain to v4.37.1 and adds eCFR
  Rule 105 and Regulation SHO Rules 200, 203 and 204. Pack digests and decision ids of packs that
  cite a container change; verdicts are unchanged.
- Unknown fact names now suggest a close declared name when unambiguous. Invalid inputs
  still fail validation. Boolean and integer errors state the required type (#2).
- **Decisions:** `us-sec-offerings` 0.3.0 cites the verbatim US Code (15 U.S.C. 77e, 77q(b), via
  lexcore's new GovInfo connector) and Form CRS for brokers and advisers (17 CFR 240.17a-14,
  275.204-5) instead of the paraphrase fixture. Rule ids are unchanged. Two new facts:
  `offering.registration_filed` and `issuer.emerging_growth_company`. An offer with no effective
  registration now escalates rather than reporting a violation in two cases: when it is unknown
  whether a registration statement has been filed (s5(c)), and when an emerging growth company
  tests the waters with accredited investors or QIBs (s5(d)). These are new marked exceptions.
- `uk-crypto-promotions`: its FCA Handbook paraphrases moved from `tests/fixtures/corpus` to
  `packs/uk-crypto-promotions/paraphrase/`, so no shipped pack reads `tests/`, and the wheel no
  longer bundles `tests/fixtures/corpus`. Decisions are unchanged.
- The vendored lexcore snapshot now holds the whole Lean library (`Lexcore/`: core, generated
  corpus modules, formalisations). Its source is lexcore `c10ec98` (Lean v4.37.0).
- Certificate files differ, so their `cert_sha256` values change. Every certificate depends on
  the exporter, and the exporter changed. Certificates of bridged packs also import
  `CarveoutPack.LexcoreBridge` and carry `lexcore_agrees`. Pack digests, decision ids and
  verdicts are unchanged, except for `us-sec-offerings` (above).
- The corpus, the Python code that fetches, parses and verifies it, and the Lean semantics
  (`Carveout.Core`, `Theorems`, `Lits`, `Audit`) moved to lexcore, which carveout vendors in
  `vendor/lexcore/` (source commit in `LEXCORE_COMMIT`, checked `CHECKSUMS`; refresh with
  `scripts/sync_lexcore.py`). The Lean namespace is now `Lexcore`: exported projects import
  `Lexcore.Core`, so certificate files (and their `cert_sha256`) differ from earlier versions.
  Pack digests, decision ids and verdicts are unchanged. `carveout.corpus`, `carveout.ingest.*`
  and `carveout.provenance` keep their import paths. The corpus manifest schema is now
  `lexcore-corpus-manifest/1`.

- `carveout`: draft violation and near-miss scenarios in `uk-crypto-promotions` for `uk.cobs.4.12A.13R.warning_not_compliant` and `uk.cobs.4.12B.appropriateness_failed` (#6).

### Fixed

- The MCP server reloads a cached pack when a corpus file it cites changes, not only when the
  pack's own files do, so an approved rule whose cited text changed drops to draft and
  decision records carry the current `pack_digest` (#193).

- The Lean exporter and reference evaluator read only `rules/*.yaml` and `exceptions/*.yaml`, like
  the engine, instead of also reading `*.yml` files that `carveout check` ignores, and
  `carveout lint` warns when a pack contains ignored `.yml` files (#173).

- The web UI answers `facts_text` that holds a lone surrogate escape (such as `\ud800`) with a
  400 error, instead of a 500 server error (#165).

- MCP `list_packs` and the web UI list each pack under its folder id, the id `check_action` and the UI use to look it up, instead of the pack's header id (#145).

- A pack file (`pack.yaml`, rules, exceptions or scenarios) that is not UTF-8 is reported as a
  pack error with its file name, instead of crashing `carveout` commands and the MCP `list_packs`
  tool with a `UnicodeDecodeError` (#164).
- `carveout report` no longer says "failing: 1" when a pack's blocking lint errors stop every
  scenario from running; it says the scenarios were not run (#155).
- The web UI coverage report shows scenarios as "not run" when blocking lint errors stop them,
  instead of a green "0 failing" result (#163).
- The MCP `check_action` tool rejects a `require_approved` that is not a JSON boolean, instead of
  reading `0`, `"no"`, `"off"` or `"0"` as false and switching the approval requirement off (#159).
- `carveout lint` reports an L2 error, instead of crashing with a `TypeError`, when a compound
  condition uses an int or enum fact bare or compares an enum fact numerically (#158).
- `carveout scenarios` and `carveout.scenario_records` list facts declared by delegated packs in
  `facts` and `unknown_facts`, instead of leaving them out (#152).
- `carveout guide` lists the `approvals_error` and `pack_digest_mismatch` JSON error
  types, and a test keeps the list in step with the kinds the CLI can emit (#149).
- The web UI answers very deeply nested facts or request bodies with a 400
  "nested too deeply" error instead of a 500 server error (#148).

- `carveout verify` reports a record holding a lone surrogate (for example `"\ud800"`) as
  `invalid_record` with exit 1, instead of crashing with a traceback (#144).

- Facts files and approval overlays that use a YAML merge key (`<<: *base`) can override
  merged keys; repeated explicit keys (including inside merge sources) are still refused (#143).

- `carveout certify --expect` refuses a malformed `findings` entry (for example `["r1"]`) or a non-list
  `unapproved_rules` with a clear error, instead of a traceback or silently accepting it (#141).

- `carveout check --sign-out` without `--sign` is a usage error (exit 2) instead of being
  silently ignored, and `--sign-out` refuses to overwrite the facts file or the signing key
  (#135).
- `carveout check --sign-out` also refuses to overwrite the `--approvals` overlay file (#138).
- An approval overlay with an impossible date such as `at: 2026-02-30` is refused with
  `approvals_error` instead of crashing.
- The web UI API rejects a `require_approved` that is not `true` or `false` with a 400 error,
  instead of reading `null`, `0` or `""` as false and letting draft rules decide (#106).
- `carveout demo --step` without `--show-facts` is a usage error (exit 2) instead of being
  silently ignored (#120).
- A facts file or `facts_text` with an impossible date such as `2026-02-30` is reported as invalid
  facts instead of crashing (#119).
- `carveout demo --show-facts --json` prints the step's facts as JSON instead of YAML (#105).
- Facts that give the same name twice, once nested and once dotted (`seller: {affiliate: ...}` and
  `seller.affiliate`), are rejected with `InputError` instead of the last one silently winning (#95).
- The MCP tools accept only bare pack ids and keep server paths out of results and errors
  (part of #28).
- The MCP tool `check_action` refuses `facts` larger than 256 KiB as JSON with a clear error, the
  same limit the web UI applies (#28).
- Lean certificates for large packs (`uk-financial-promotion`) no longer hit the default
  `maxRecDepth`.
- `carveout certify --expect violation`: a bare, unquoted verdict is accepted, as documented,
  instead of failing with a JSON decode error.
- Loading a malformed pack raises `PackError` instead of crashing when a scenario's `name` is
  not a string or a YAML file is nested too deeply to parse; a property test now damages the
  shipped packs and checks this (#47).
- `carveout ingest` no longer holds a whole response in memory: lexcore's fetcher (vendored at
  lexcore `36ce130`) stops reading once a body passes 1 GiB after gzip decompression, with a
  `FetchTooLarge` error. `LEXCORE_INGEST_MAX_BYTES` changes the limit (#46).
- Lean exporter escaping, found by new property tests that fuzz ids, docs and strings (#48):
  - names that are Lean tokens but were missing from the keyword list (`sorry`, `_`,
    `suffices`, `using` and others) are now `«»`-quoted; the list is the token table of Lean
    v4.37.0. A name ending in a newline is quoted too.
  - string literals escape `\r` and every other control character, so a CRLF in a rule id or
    title reads back from Lean exactly (Lean reads a raw CRLF as LF).
  - rule and exception ids written into a `--` line comment in `Checks.lean` (uncited handles,
    unhandled markers) can no longer end the comment with a newline.
  - packs whose facts, enum values or rule ids map to the same Lean name, or use a name Lean
    declares itself (`rec`, `casesOn`, `toNat` and others), and text with a lone surrogate, are
    rejected with a clear `PackError` instead of failing in `lake build`.
- `check` now reports a non-UTF-8 or deeply nested facts file as `invalid_facts` instead of crashing with a traceback.
