# How carveout uses lexcore

lexcore is a library of financial regulation. It pins every provision to its verbatim source text
by sha256, formalises provisions in Lean 4, and records an observation for each interpretive
choice. carveout builds on it in four places. Both repositories are private for now, so carveout
vendors a snapshot of lexcore in `vendor/lexcore/` instead of fetching it.

**Vendored lexcore commit: `36ce130a2ae2a9fb4975d60f287772b9300d2f88`**
(`vendor/lexcore/LEXCORE_COMMIT`; `tests/test_vendor_lexcore.py` checks that this line matches).

## 1. The corpus

Every bundled pack cites provisions from `vendor/lexcore/corpus/`, which is lexcore's corpus. That
covers eCFR, EUR-Lex, legislation.gov.uk, and the US Code from GovInfo. A pack's `corpus_roots`
point there, and lint L1 checks every exception marker of every provision a pack cites.

There is one exception. `uk-crypto-promotions` still cites FCA Handbook paraphrases, kept in
`packs/uk-crypto-promotions/paraphrase/`. lexcore cannot ingest the Handbook yet: it cannot be
fetched online, and its licence allows hash-only pins (see lexcore's `register/gb.yml`). The s21
part of that pack is delegated to `uk-financial-promotion`.

No shipped pack reads `tests/`. The paraphrases in `tests/fixtures/corpus/` are test data only.

## 2. Python

`carveout.corpus`, `carveout.provenance` and `carveout.ingest` re-export lexcore's corpus model,
hashing and ingestion. `carveout ingest` runs lexcore's connectors. Their fetcher streams each
response and stops once the body passes 1 GiB, counted after gzip is decompressed, with a
`FetchTooLarge` error. Set `LEXCORE_INGEST_MAX_BYTES` to change the limit.

## 3. The Lean semantics

Every exported pack project includes lexcore's `Lexcore.Core`, `Lexcore.Theorems` and
`Lexcore.Lits`, which hold the three-valued semantics and its generic proofs. The generated
`CarveoutPack.Pack` defines `pack : Lexcore.Pack`. Every certificate is a theorem about
`Lexcore.Pack.decision`.

## 4. lexcore bridges: a pack proved equal to lexcore's formalisation

When lexcore formalises the same law as a pack, the pack carries a hand-written Lean file at
`packs/<id>/lean/LexcoreBridge.lean`. That file imports the lexcore module and proves the pack
agrees with it. `carveout export-lean` and `carveout certify` copy it into the pack's project as
`CarveoutPack/LexcoreBridge.lean`, together with the whole vendored lexcore library. The exporter
rejects a bridge that contains `sorry`, `admit`, `native_decide` or an axiom. The bridge's
theorems are listed in `CarveoutPack/Audit.lean`.

The contract each bridge must meet:

```lean
namespace CarveoutPack.LexcoreBridge
def lexcoreVerdict (ρ : Env) : Verdict          -- lexcore's model on the pack's input
theorem agrees (ρ : Env) (h : eval ρ pack.scope = .yes) :
    ({ pack with requireApproved := false }).verdict ρ = lexcoreVerdict ρ
```

`requireApproved := false` takes away the approval gate, because every bundled rule is a draft. A
gated `compliant` implies the ungated one (`Lexcore.Pack.compliant_ungated`), so every
pass-direction theorem also holds for the gated pack.

Each certificate of a bridged pack also proves, when the input is in scope, what lexcore's model
says on that input. It derives this through `agrees`:

```lean
theorem lexcore_agrees : LexcoreBridge.lexcoreVerdict input.toEnv = .violation := by
  rw [← LexcoreBridge.agrees input.toEnv (by first | rfl | decide +kernel)]
  first | rfl | decide +kernel
```

The result reports it as `lexcore_verdict`. If the pack and lexcore stop agreeing, the bridge does
not build, and so neither does any certificate of that pack.
`tests/lean/test_lexcore_bridge.py` checks this by changing the pack's Form 144 threshold.

| pack | lexcore module | what is proved |
|---|---|---|
| `us-rule-144` | `Lexcore.US.CFR17.Rule144Conditions` (and through it `Lexcore.US.CFR17.Rule144`) | `decision_eq`: for every input, the ungated pack makes lexcore's decision: the same verdict, the same findings in the same order, and the same rule ids. `harbour_implies_b1` and `harbour_implies_b1_gated`: a pass for a non-affiliate is a pass in lexcore's (b)(1) model. `b1_harbour_clears`: lexcore's (b)(1) harbour clears the pack's (c), (d) and (i) rules. |
| `uk-financial-promotion` | `Lexcore.UK.FPO.Investors` (FPO 2005 arts 48, 50 and 50A on top of `Lexcore.UK.FSMA.S21`) | `agrees`: in scope, the ungated pack gives the verdict of lexcore's combined s21 and FPO model. The pack's art 48, 50 and 50A facts feed lexcore's FPO facts 10-25 (`toFpo`); every other FPO exemption of the pack is lexcore's s21(5) Treasury-order input, fact 9. `art48_value`, `art50_value`, `art50A_value`: each article's exception is lexcore's. `fires_eq_fpo` and `fires_fpo` (lexcore's FPO rule on `toFpo` is its s21 rule on `toS21`), `fires_eq` and `agrees_s21` (against the s21 model alone, all FPO exemptions as fact 9), `lexcore_fpo_eq_s21`. `lexcore_exempt_implies_pack_exempt`, `fpo_exempt_implies_pack_exempt`, `pack_pass_implies_lexcore_compliant`, `pack_pass_has_known_basis` and `pack_pass_has_fpo_known_basis` (lexcore's fail-closed theorems carried over to the pack), and `lexcore_violation_implies_pack_violation`. |

`uk-crypto-promotions` delegates s21 to `uk-financial-promotion`, so its sub-certificate carries
the lexcore clause too.

lexcore's `Rule144Conditions` uses the pack's rule ids, fact names and fact indices. This lets the
bridge be a rule-by-rule identity (`fires_*`, then `Lexcore.Pack.decision_congr`). The pack's
extra `excluded` exceptions only record handled detector markers. They evaluate to `no`, so they
drop out of the comparison.

### Adding a bridge

1. Add whatever the pack needs to lexcore first, with pins and observations, and get `lake build`
   and the axiom audit passing there. Then bump the vendored copy (see below). Do not fork lexcore
   modules inside carveout.
2. Write `packs/<id>/lean/LexcoreBridge.lean` to the contract above. The two existing bridges show
   the two patterns. One is an identity (Rule 144). The other is a fact translation with a Kleene
   identity (s21 with the FPO articles).
3. Add the pack to `BRIDGED` in `tests/lean/test_lexcore_bridge.py`.

## Bumping the vendored lexcore

```sh
cd ../lexcore && git pull                              # the commit to vendor, clean
cd ../carveout
uv run python scripts/sync_lexcore.py --from ../lexcore
uv run python scripts/sync_lexcore.py --check          # CHECKSUMS match (CI runs this too)
# update the commit line at the top of this file and in README.md, then:
uv run pytest && uv run pytest tests/lean               # bridges and certificates still build
```

Commit `vendor/lexcore/` together with the doc lines. CI fails in three cases: if `vendor/lexcore/`
differs from its `CHECKSUMS` (`sync_lexcore.py --check`, `tests/test_vendor_lexcore.py`), if
`LEXCORE_COMMIT` is not a clean 40-hex commit, or if this page and the README name another
commit. carveout's CI cannot see lexcore while both repositories are private, so a vendored copy
that falls behind is not detected automatically.
