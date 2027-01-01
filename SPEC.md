# carveout: specification (v0 contract)

carveout is the regulation-accuracy core of the Esploro compliance tools. For wiring checks into
agent frameworks, see [regulog](https://github.com/esploro-group/regulog).

This file is the contract between the core engine, the ingestion pipeline and the Lean exporter.
Change it deliberately, and update all three when you do.

## Goal

Deterministic, auditable checks of a proposed action (for example a financial promotion, an order, or
an agent's tool call) against encoded regulation, which:

1. return exactly one verdict: `compliant`, `violation` or `escalate`;
2. **fail closed**: an unknown input, an unhandled or merely-marked exception, or an unapproved
   rule can never produce `compliant`;
3. cite the provision behind every finding, pinned by a content hash of the verbatim source text;
4. can be re-checked independently in Lean 4.

LLMs may *draft* rules and *extract* facts. They never decide a verdict.

## Layout

```
pyproject.toml            # dist `carveout`, import `carveout` (src layout), Python >= 3.10, uv
src/carveout/
  model.py                # Tri, FactSpec, Condition, Rule, RuleException, Pack, Finding, Verdict
  dsl.py                  # load + validate YAML packs (pydantic v2), resolve citations against corpus
  engine.py               # three-valued evaluator with defeasible exceptions
  lint.py                 # pack lint: unhandled exception markers, dangling citations, stale hashes...
  provenance.py           # sha256 helpers, pack digest, decision record
  corpus.py               # read/write corpus JSONL, provision lookup
  ingest/                 # `carveout ingest`: lexcore's connectors, segmenter and marker detector
  lean/                   # pack -> Lean 4 project exporter
  cli.py                  # `carveout ingest|lint|check|explain|report|export-lean|certify`
  mcp_server.py           # MCP tools: check_action, explain_rule, list_packs, lint_pack, describe_facts
vendor/lexcore/               # vendored lexcore snapshot (scripts/sync_lexcore.py; CHECKSUMS checked)
  corpus/<source>/<doc>.jsonl #   ingested provisions (one JSON object per line), MANIFEST.json
  src/lexcore/                #   corpus model, hashing, fetchers (imported as `lexcore`)
  Lexcore/                    #   Lean core: Core, Theorems, Lits, Audit (copied into exports)
packs/<pack-id>/pack.yaml     # pack header, fact schema, named conditions, scope handles
packs/<pack-id>/exceptions/*.yaml  # shared exception entries, used from rules as `- use: <id>`
packs/<pack-id>/rules/*.yaml  # rules
packs/<pack-id>/scenarios/*.yaml  # input + expected verdict/findings (golden tests)
tests/
```

## Corpus provision (one JSONL line)

```json
{
  "id": "ecfr:17-CFR-240.15l-1(a)(2)(ii)",       // stable, human-readable, source-prefixed
  "source": "ecfr",                                 // ecfr | fca-handbook | legislation-uk | eurlex | uscode
  "doc": "17 CFR 240.15l-1",                        // parent document
  "path": ["240.15l-1", "(a)", "(2)", "(ii)"],      // hierarchy within doc
  "kind": "rule",                                   // rule | guidance | evidential | definition | recital | other
  "heading": "Regulation Best Interest",
  "text": "verbatim text of this provision only",
  "sha256": "hex of UTF-8 text after whitespace normalisation: Python re.sub(r\"\\s+\", \" \", text).strip()  (Unicode \\s)",
  "source_url": "https://...",
  "as_of": "2026-12-01",                            // version/point-in-time of the source
  "retrieved_at": "2026-12-14T10:00:00Z",
  "licence": "public-domain | OGL-3.0 | EUR-Lex-reuse | FCA-copyright-check | ...",
  "store_text": true,                               // false when the licence doesn't allow redistribution:
                                                    //   then text is "" in the committed file and is fetched at build time
  "exception_markers": [                            // detected carve-outs; every one must be handled by rules citing this provision
    {"marker_id": "m1", "kind": "unless", "span": [120, 188], "text": "unless the firm ...",
     "refs": ["ecfr:17-CFR-240.15l-1(b)"]}        // resolved cross-references, if any
  ],
  "refs": ["..."]                                   // all cross-references found in the text
}
```

Marker `kind` is one of: `unless`, `except`, `does_not_apply`, `other_than`, `subject_to`,
`notwithstanding`, `provided_that`, `save_where`, `exemption`, `cross_ref_exception`
("except as provided in paragraph (c)"), and the detector-v2 kinds:

- `derogation`: "by way of derogation from".
- `without_prejudice`: "without prejudice to", "shall not affect".
- `transitional`: date-bound or grandfathering text: "before/until/on or after <date>", "shall apply
  from <date>", "may continue to".
- `reasonable_belief`: "reasonably believes", "believes on reasonable grounds", "knows or ought to
  know".
- `member_state_option`: "Member States may" followed by exempt/derogate/waive/not to ….

`exemption` is emitted once at the provision that owns an exemption heading (such as an article of the
UK Financial Promotion Order 2005), on provisions whose own text grants or disapplies, and on items
under an excluding lead-in. Other paragraphs of the same provision do not inherit it.

## Rule pack YAML

```yaml
# packs/<pack-id>/pack.yaml
pack: uk-crypto-promotions
version: 0.1.0
title: UK cryptoasset financial promotions
jurisdictions: [GB]
corpus: [fca-handbook/COBS-4]                # corpus docs this pack may cite
facts:                                       # every fact is three-valued at runtime (yes/no/unknown)
  # The top-level `evidence` key of a facts file is reserved for source references;
  # no fact may be named `evidence` or `evidence.*` (lint L2).
  promo.targets_gb:      {type: bool, doc: "Promotion is communicated to persons in the UK"}
  client.category:       {type: enum, values: [retail, professional, eligible_counterparty]}
  product.kind:          {type: enum, values: [qualifying_cryptoasset, security, fund, other]}
  promo.headline_warning_present: {type: bool}
```

```yaml
# packs/<pack-id>/rules/cobs-4-12a-13r.yaml
- id: uk.cobs.4.12A.13R.missing_warning
  title: Cryptoasset promotion must carry the prescribed risk warning
  cites: ["fca:COBS 4.12A.13R"]
  status: draft                 # draft | reviewed | approved
  review: {by: null, at: null, notes: null}
  applies: {all: [promo.targets_gb, {eq: [product.kind, qualifying_cryptoasset]}]}
  violated: {not: promo.headline_warning_present}
  exceptions:
    - id: excl-professional
      cites: ["fca:COBS 4.12A.5R"]
      handles: ["fca:COBS 4.12A.13R#m1"]     # marker ids this entry accounts for
      status: encoded                       # encoded | marked | excluded
      when: {eq: [client.category, professional]}
    - id: perg-8-37-exemptions
      cites: ["fca:PERG 8.37"]
      handles: ["fca:COBS 4.12A.13R#m2"]
      status: marked                        # known, not yet encoded -> engine escalates when the rule would fire
      reason: "Financial Promotion Order exemptions not yet encoded"
    - id: non-uk-only
      handles: ["fca:COBS 4.12A.13R#m3"]
      status: excluded                      # deliberately out of scope; needs a reason and shows in the pack report
      reason: "Overseas-persons carve-out is outside this pack's scope (UK-targeted promotions only)"
```

Condition grammar: a fact name (bool), `{not: C}`, `{all: [C...]}`, `{any: [C...]}`,
`{eq: [fact, value]}`, `{in: [fact, [values]]}`, `{ge|gt|le|lt: [fact, number]}` (numeric facts:
integers only, money as integer minor units), `{ref: name}` (a named condition, below) and
`{pack: [pack-id, verdict]}` (delegation, below).

A `marked` exception may carry a `when` (see Semantics): the carve-out is only *pending* while
`when` is not `no`. Use it to say "this unencoded exemption can only matter if ...", so that a
case it plainly cannot reach is still decided.

### Named conditions

`pack.yaml` may declare `conditions: {name: C, ...}`; any condition in the pack (scope, `applies`,
`violated`, `when`, shared exceptions, other named conditions) may use `{ref: name}`. References
are expanded at load time, so a rule means exactly what it would mean with the condition written
out; a cycle or an unknown name is a load error. YAML anchors (`&x` / `*x`) remain valid and are
expanded by the YAML parser; both forms reach the engine, the reference evaluator and the Lean
exporter as plain conditions.

### Shared exceptions

`packs/<id>/exceptions/*.yaml` holds a list of exception entries in the rule-exception schema
(`id`, `cites`, `handles`, `status`, `when`, `reason`). Ids are unique across the pack's exception
files, and an entry may not itself `use` another. A rule references one with an entry that is
exactly `{use: <id>}`: no overrides and no extra keys (an unknown id, or extra keys, is a load
error). The reference stands for the whole entry, so the rule's exception has that id, cites,
handles, status, `when` and reason. Rationale: one carve-out (for example MiCA Art 4(3), or the
Art 143 transitional measures) applies identically to many rules; per-rule copies drift, and
overrides would make "the same exception" mean different things in different rules. If a rule
needs a variant, it writes its own entry with a different id. A shared entry's `handles` count for
L1 in every rule that uses it, and its markers must still be in provisions that rule's L1 checks.
`carveout report` shows the shared id per exception and lists shared entries with their users; an
unused shared entry is a lint warning.

### Scope handles

Markers in `scope_cites` are checked by L1 too. `pack.yaml` accounts for them with
`scope_handles: [{id, handles: [marker refs], status: encoded|excluded, reason}]`: `encoded` means
the scope condition encodes the carve-out (the reason says how), `excluded` that it is not a scope
carve-out (for example it narrows a single rule, where it is handled). Each needs a reason. There
is no `marked` status: a pending carve-out of the scope belongs in the scope condition as an
unknown-valued fact, so that the scope becomes unknown and the pack escalates.

### Fact definitions that absorb a carve-out

A fact may declare `cites: [provision ids]` and `handles: [marker refs]` when its definition (its
`doc`) folds a carve-out in, for example "filed all reports ... other than Form 8-K reports". The
handled markers must lie in provisions the fact cites, and the fact must have a `doc`. They count
as handled (status `definitional` in `carveout report`) for every rule that uses the fact in any of
its conditions, and for the scope if the scope uses it. Rules that cite the provision but do not
use the fact still have to handle the marker themselves. The fact's other markers are not its
business; they stay with the rules that cite the provision.

### Delegation

`{pack: [P, v]}`, with `v` one of `compliant | violation | escalate | not_applicable`, asks for the
verdict of pack `P` on the same input:

| verdict of P             | `{pack: [P, v]}`              |
|--------------------------|-------------------------------|
| `escalate`, or not run   | `unknown` (whatever `v` is)   |
| `w` ≠ `escalate`         | `yes` if `w = v`, else `no`   |

So `{not: {pack: [P, v]}}` is `unknown` when P escalates: an escalated sub-verdict can never be
turned into `yes`/`no` by negation, and a parent cannot reach `compliant` through it.
`{pack: [P, escalate]}` is never `yes` (lint warning). `P` runs first, on the parent's input
restricted to the facts P (and its own delegates) declare, with the same `require_approved` and
`decided_at`. The parent accepts its own facts plus those of every pack it delegates to,
transitively; a fact declared by both must have the same type and enum values (L2). `P` is found
in the sibling directory `../P` first, then on the pack search path. Delegation must be acyclic
(L2 error, "delegation cycle: a -> b -> a"); a delegated pack that cannot be loaded or has
blocking lint issues is an L2 error in the parent. The parent's `pack_digest` includes the
digests of its delegates. A finding whose value was made unknown by a delegated pack lists it in
`escalated_packs`; the decision record has `sub_decisions` (below).

Lean: the sub-verdict is an *input*. The generated `Input` has a field `pack:P : Option Verdict`
(`none` = not supplied, which evaluates like `escalate`), and `Env.pack` carries it. A parent
certificate states the sub-verdict it was given and names the sub-certificate (file, sha256,
theorem `CarveoutCert.certified`) that proves P decides that verdict on the same facts; `carveout
certify` builds and checks the sub-certificates first and passes only if all pass. Trust boundary:
the parent proof is conditional on the sub-verdict; the link between the two certificates is the
recorded sha256 and the identical input facts, checked by `carveout certify`, not by the Lean kernel.

## Semantics (engine and Lean must agree exactly)

Three-valued Kleene logic over facts; an absent fact is `unknown`.

For each rule:
- `A` = applies, `V` = violated, `E_i` = each exception's value:
  - `encoded`: value of `when`;
  - `marked`: `when ∧ unknown` if it has a `when` (so `no` if `when` is `no`, else `unknown`);
    `unknown` if it has none;
  - `excluded`: `no` (ignored at runtime, listed in reports).
- `fires = A ∧ V ∧ ¬(E_1 ∨ … ∨ E_n)` (Kleene).
- `fires = yes` → finding of kind `violation`; `unknown` → finding of kind `escalate`, listing the
  unknown facts, the marked exceptions and the delegated packs (`escalated_packs`) that caused it
  (the unknown facts include those of a marked exception's `when`); `no` → no finding.

Pack verdict:
- any `violation` finding from an `approved` rule → `violation`;
- otherwise any `escalate` finding → `escalate`;
- otherwise, when `require_approved` (default true): any non-approved rule whose `applies` is not
  definitely `no` → `escalate` (listed as `unapproved_rules`). A draft rule that merely didn't fire
  can't vouch for compliance;
- otherwise `compliant`.
- Pack scope (pack.yaml `scope: C`, a condition) is evaluated first: `no` → `not_applicable`;
  `unknown` → `escalate` ("scope unknown"); `yes` → evaluate the rules as above.

`not_applicable` is a fourth pack-level answer, used only when scope is definitely `no`. The API must make
it impossible to read `not_applicable` as `compliant`.

## Lint (blocking in CI)

The codes emitted by `carveout lint` are:

| Code | What it checks | Severity |
| --- | --- | --- |
| L1 | Every exception marker in cited provisions is handled by an exception or fact; scope markers are handled too. | Error |
| L2 | Citations, facts (including the reserved `evidence` namespace), enum values, marker handles and delegated packs are valid. | Error (some cases warn) |
| L3 | Review hashes match the cited corpus text; stale or missing review hashes make a rule count as draft. | Error. Stale or missing review hashes do not block `engine.check`; uncited entries and corpus hashes that do not match the text do. |
| L4 | Exceptions and scope handles have the required reasons/conditions, and review metadata is present. | Error |
| L5 | Scenario files produce their expected verdict and finding set. | Error |
| L6 | A condition is constant in two-valued logic but can become unknown under Kleene logic, causing a spurious escalation. | Warning |

1. Every `exception_markers` entry of every provision a rule cites *anywhere* (its own `cites`
   and every exception's `cites`, i.e. `rule.all_cites()`) is listed in some exception's
   `handles` for that rule, or in the `handles` of a fact the rule uses. Every marker of every
   `scope_cites` provision is in some `scope_handles` entry or in the `handles` of a fact the
   scope uses.
2. Every `cites` entry (rule, exception, scope, fact) resolves to a corpus provision; every fact
   used is declared, every enum value exists; every `handles` entry names a marker of a provision
   cited by the same rule/exception (scope handles: `scope_cites`; fact handles: the fact's
   `cites`). Delegation: delegated packs load, are lint-clean, acyclic, and agree on shared fact
   types. Warnings: an unused shared exception; `{pack: [P, escalate]}`.
3. Stale: a rule's recorded `cited_sha256` (written on review) differs from the current corpus hash.
   The rule then drops to `draft` until re-reviewed.
4. `marked` and `excluded` exceptions and every `scope_handles` entry have a non-empty `reason`;
   `encoded` exceptions have `when`; a fact with `cites`/`handles` has a `doc`.
5. Scenario files pass: expected verdict and finding set match.
6. Warning only: a condition that is constant in two-valued logic (a tautology or contradiction
   such as `R ∨ ¬R`) but `unknown` under Kleene logic when its facts are unknown, so it escalates
   spuriously. Checked on compound sub-conditions (innermost first; delegation atoms are
   skipped), and, for a rule without marked exceptions, on `A ∧ V ∧ ¬(E_1 ∨ … ∨ E_n)` over its
   encoded exceptions (a rule that can never fire in two-valued logic). Bounded: at most 4096
   two-valued assignments; int facts range over the constants they are compared with, ±1.

## Decision record

`{pack, pack_version, pack_digest, rule_ids_evaluated, inputs, require_approved, scope,
scope_unknown_facts, verdict, findings[{rule, kind, cites[{id, sha256}], unknown_facts,
marked_exceptions, escalated_packs, rule_status}], unapproved_rules, reasons,
sub_decisions{P: {pack, pack_version, pack_digest, verdict, decision_id}}, engine_version,
decided_at}`. `sub_decisions` names the decision of each delegated pack on the same input, so the
parent's `decision_id` commits to them.
`decision_id = sha256(canonical JSON of everything except decided_at)`. It's content-addressed, so the same
inputs on the same pack give the same id.

When the decision used an approval overlay (below), the record also has
`approvals{sha256, pack_digest, in_force[{rule, by, at}], not_in_force[rule]}`, so the
`decision_id` commits to the approvals that were in force. Without an overlay the key is absent
and the record is exactly as described above.

## Approval overlay

A deployer approves rules for its own use without changing the pack: the pack, its rule
statuses and its `pack_digest` stay as published, so the deployer can keep taking pack updates.
The overlay is a separate YAML or JSON file, given as `carveout check PACK --approvals FILE`
(also `carveout certify`), `carveout.check(pack, facts, approvals=carveout.load_approvals(FILE))`
or `carveout.certify(..., approvals=...)`:

```yaml
schema: carveout-approvals/1        # required, exactly this value
pack: us-rule-144                   # the pack id
pack_digest: 5f1c...                # the pack_digest the reviewer saw (64 lowercase hex)
approvals:                          # at least one; each rule at most once
  - rule: us.144.d.holding_period   # a rule of this pack
    cited_sha256:                   # one entry per provision in the rule's cites and its
      ecfr:17-CFR-230.144(d)(1)(i): 3ff0c7a3...   # exceptions' cites, with the hash reviewed
      ecfr:17-CFR-230.144(d)(1)(ii): 33c4230f...
    by: Deployer compliance         # required
    at: 2026-12-30                  # required
    notes: optional
```

`carveout explain PACK RULE --json` lists each cited provision with its current `sha256`;
`carveout check ... --json` prints the `pack_digest`. Unknown keys are rejected, and so are
duplicate keys in the file.

- **Bound to one pack version.** If `pack` is not the pack being checked, `pack_digest` is not its
  current digest, or an entry names a rule the pack does not have, the overlay is refused:
  `ApprovalsError`, CLI exit 1 with error type `approvals_error`. The digest covers every rule and
  the hash of every cited provision, so any change to the pack or the cited text refuses the
  overlay; nothing carries over to a version nobody reviewed.
- **Effective status.** A rule with an entry counts as `approved` when the entry's
  `cited_sha256` has exactly the provisions of `rule.all_cites()`, each with its current corpus
  hash. Otherwise the entry is not in force and the rule keeps its status from the pack (draft,
  or the pack's own review with the staleness rule of L3). The overlay can only add approvals,
  never remove the pack's own.
- **Scope.** The overlay applies to the rules of the pack it names. Delegated packs are decided
  without it (their `sub_decisions` have no `approvals`).
- **Record.** The decision record names the overlay by `sha256`: the sha256 of the file's bytes
  when read from a file (so `sha256sum FILE` matches), otherwise of the canonical JSON of its
  fields. `in_force` lists the entries that took effect (with `by`, `at`); `not_in_force` the
  entries whose hashes did not match. To rerun a stored decision, give the same overlay.
- **Lean.** `certify` passes the effective statuses to the exported model as overrides, as it
  already does for staleness.
