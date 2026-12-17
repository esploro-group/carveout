# Numeric and enum sensitivity of the bundled scenarios

This page continues [boolean-sensitivity.md](boolean-sensitivity.md). From the
root run `uv run python -m scripts.value_sensitivity > value-sensitivity.csv`
for one row per pack, approval mode, kind and fact, or add `--summary` for one
row per pack, mode and kind. Both are deterministic.

## Method

The script first checks each scenario's original verdict and stops if one
differs from its fixture. It then changes one fact at a time, leaving every
other input and the scenario's approval setting as they were. One trial is one
scenario, one fact and one new value.

- **Numbers.** For each integer fact that a scope, rule or exception compares
  with a threshold (`gt`, `ge`, `le`, `lt`), the script tests the two integers
  on either side of that threshold. For `gt` and `le` they are T and T+1, for
  `ge` and `lt` they are T-1 and T. A fact compared with several thresholds
  gets the values for each. An integer fact tested with `eq` or `in` gets the
  value and both neighbours. A value equal to the scenario's own is skipped.
  Negative values are dropped, because every integer fact is a count, a
  duration or an amount. Only scenarios that give the fact a known integer are
  tested. Unknowns stay unknown.
- **Categories.** For each enum fact a scenario gives, the script tries every
  other value the pack allows, whether or not a rule mentions it.
- **Booleans** are not repeated here. See #61.

## Reading the tables

Scenarios and trials answer different questions, so they are separate columns.

- *Scenarios in mode* is how many bundled scenarios use that approval setting.
- *Scenarios tried* is how many distinct scenarios had at least one fact of
  that kind changed. A scenario counts once however many values or facts were
  tried in it.
- *Scenarios changed* is how many distinct scenarios had a verdict move in at
  least one trial.
- *Trials* counts every perturbation. It grows with the number of thresholds
  and allowed values, so it is not a coverage measure.
- *Changed* counts trials whose verdict moved. *Reversals* are switches between
  compliant and violation. *Scope* is entry to or exit from not_applicable.
  *To review* and *From review* are transitions into and out of escalate. A
  scope change can also enter or leave review, so those three can overlap.

The two modes use different scenarios, so differences between them cannot be
attributed to the approval setting alone. Totals add distinct scenarios across
packs, which is valid because no scenario belongs to two packs. They do not
add across the number and enum tables, where one scenario can appear in both.

## Results at a8abd4bf

### Numbers, require_approved = True

| Pack | Scenarios in mode | Scenarios tried | Scenarios changed | Trials | Changed | Reversals | Scope | To review | From review |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| eu-mica-casp | 1 | 1 | 0 | 2 | 0 | 0 | 0 | 0 | 0 |
| eu-mica-crypto | 2 | 2 | 0 | 24 | 0 | 0 | 0 | 0 | 0 |
| eu-mica-market-abuse | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| uk-crypto-promotions | 4 | 2 | 0 | 6 | 0 | 0 | 0 | 0 | 0 |
| uk-financial-promotion | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-ia-marketing | 1 | 1 | 0 | 4 | 0 | 0 | 0 | 0 | 0 |
| us-market-access | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-reg-bi | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-reg-d | 1 | 1 | 0 | 6 | 0 | 0 | 0 | 0 | 0 |
| us-rule-144 | 1 | 1 | 0 | 8 | 0 | 0 | 0 | 0 | 0 |
| us-sec-offerings | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Total | 16 | 8 | 0 | 50 | 0 | 0 | 0 | 0 | 0 |

### Enums, require_approved = True

| Pack | Scenarios in mode | Scenarios tried | Scenarios changed | Trials | Changed | Reversals | Scope | To review | From review |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| eu-mica-casp | 1 | 1 | 1 | 13 | 2 | 0 | 2 | 0 | 2 |
| eu-mica-crypto | 2 | 2 | 2 | 8 | 4 | 0 | 4 | 0 | 4 |
| eu-mica-market-abuse | 1 | 1 | 1 | 4 | 2 | 0 | 2 | 0 | 2 |
| uk-crypto-promotions | 4 | 4 | 4 | 35 | 10 | 0 | 10 | 1 | 9 |
| uk-financial-promotion | 2 | 2 | 2 | 10 | 2 | 0 | 2 | 2 | 0 |
| us-ia-marketing | 1 | 1 | 0 | 2 | 0 | 0 | 0 | 0 | 0 |
| us-market-access | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-reg-bi | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-reg-d | 1 | 1 | 1 | 27 | 1 | 0 | 1 | 0 | 1 |
| us-rule-144 | 1 | 1 | 0 | 6 | 0 | 0 | 0 | 0 | 0 |
| us-sec-offerings | 1 | 1 | 0 | 5 | 0 | 0 | 0 | 0 | 0 |
| Total | 16 | 14 | 11 | 110 | 21 | 0 | 21 | 3 | 18 |

### Numbers, require_approved = False

| Pack | Scenarios in mode | Scenarios tried | Scenarios changed | Trials | Changed | Reversals | Scope | To review | From review |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| eu-mica-casp | 83 | 82 | 36 | 187 | 40 | 18 | 0 | 2 | 20 |
| eu-mica-crypto | 137 | 137 | 74 | 1,619 | 128 | 42 | 0 | 12 | 74 |
| eu-mica-market-abuse | 41 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| uk-crypto-promotions | 23 | 11 | 3 | 36 | 3 | 3 | 0 | 0 | 0 |
| uk-financial-promotion | 67 | 19 | 15 | 42 | 16 | 16 | 0 | 0 | 0 |
| us-ia-marketing | 85 | 84 | 12 | 328 | 32 | 19 | 1 | 0 | 12 |
| us-market-access | 35 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-reg-bi | 33 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-reg-d | 69 | 69 | 34 | 257 | 44 | 21 | 0 | 16 | 7 |
| us-rule-144 | 37 | 37 | 23 | 259 | 36 | 27 | 0 | 3 | 6 |
| us-sec-offerings | 17 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Total | 627 | 439 | 197 | 2,728 | 299 | 146 | 1 | 33 | 119 |

### Enums, require_approved = False

| Pack | Scenarios in mode | Scenarios tried | Scenarios changed | Trials | Changed | Reversals | Scope | To review | From review |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| eu-mica-casp | 83 | 83 | 81 | 1,079 | 418 | 124 | 162 | 47 | 137 |
| eu-mica-crypto | 137 | 136 | 133 | 544 | 437 | 4 | 267 | 166 | 90 |
| eu-mica-market-abuse | 41 | 41 | 40 | 164 | 80 | 0 | 80 | 0 | 28 |
| uk-crypto-promotions | 23 | 23 | 23 | 232 | 104 | 24 | 67 | 9 | 22 |
| uk-financial-promotion | 67 | 66 | 66 | 342 | 230 | 27 | 198 | 4 | 16 |
| us-ia-marketing | 85 | 85 | 4 | 170 | 7 | 0 | 7 | 0 | 2 |
| us-market-access | 35 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-reg-bi | 33 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| us-reg-d | 69 | 69 | 68 | 1,961 | 476 | 114 | 69 | 208 | 103 |
| us-rule-144 | 37 | 37 | 22 | 196 | 41 | 13 | 0 | 22 | 6 |
| us-sec-offerings | 17 | 16 | 10 | 76 | 21 | 10 | 0 | 0 | 11 |
| Total | 627 | 556 | 447 | 4,764 | 1,814 | 316 | 850 | 456 | 415 |

### Numeric facts with the most reversals, require_approved = False

| Pack | Fact | Scenarios | Scenarios changed | Trials | Reversals | Changed |
|---|---|---:|---:|---:|---:|---:|
| us-rule-144 | `holding.full_months_elapsed` | 36 | 21 | 140 | 23 | 31 |
| us-ia-marketing | `te.compensation_usd_cents_12m` | 84 | 12 | 328 | 19 | 32 |
| eu-mica-crypto | `white_paper.notification_working_days_before_publication` | 136 | 48 | 270 | 17 | 48 |
| eu-mica-crypto | `withdrawal.days_to_reimburse` | 136 | 49 | 270 | 13 | 49 |
| eu-mica-casp | `suitability.months_since_last_assessment` | 82 | 30 | 162 | 13 | 30 |
| us-reg-d | `purchaser.net_worth_usd_cents` | 66 | 25 | 131 | 8 | 25 |
| eu-mica-crypto | `withdrawal.days_after_agreement` | 137 | 10 | 272 | 7 | 10 |
| us-reg-d | `offering.purchasers_counted_90d` | 9 | 7 | 14 | 5 | 7 |
| us-reg-d | `purchaser.income_min_2y_usd_cents` | 28 | 6 | 56 | 4 | 6 |
| us-reg-d | `purchaser.joint_income_min_2y_usd_cents` | 28 | 6 | 56 | 4 | 6 |

The CSV has the same columns for every fact, including facts no scenario
exercised in a mode, which appear with zero scenarios.

## Caveats

- These are synthetic scenarios under draft rules with no legal validation.
  The counts describe the bundled examples, not how often anyone will supply a
  wrong value, or how serious a mistake would be.
- A changed value can contradict other facts in the same scenario. A month
  count moved across a threshold may no longer agree with a date fact, and a
  changed `kind` may make a conditional fact meaningless. The script does not
  repair that, so some changes are impossible inputs rather than realistic
  mistakes.
- Boundary values come from the rules as written. A threshold the pack does
  not encode, or one reached only through a delegated pack that the scenario
  does not exercise, is not tested.
- A zero over few scenarios is weak evidence of stability. Compare *Scenarios
  tried* with *Trials* before reading a zero as robustness.
- Many scenarios may be variants of one another, so the changed counts can
  repeat fixtures.
- Changing a number can stay inside the same side of every threshold the rules
  use. Values far from any threshold are not tested.
- With `require_approved = True` an applicable draft rule cannot produce
  compliant, and that mode has 16 scenarios. No trial there produced a
  reversal, which says little about the value tested.

## In `carveout report`

The analysis lives in `carveout.sensitivity`, so an installed `carveout` has it.
The two scripts above only write its CSV.

```sh
carveout report us-rule-144 --sensitivity              # top 10 facts per approval mode
carveout report us-rule-144 --sensitivity --sensitivity-top 5
carveout report us-rule-144 --sensitivity --json       # every fact, under "sensitivity"
```

It is off by default because it runs every scenario once for each value tried
(about seven seconds for `eu-mica-crypto`). Without the flag the report, text
and JSON, is unchanged. Each mode lists its facts by direct reversals, then by
distinct scenarios with a reversal. Booleans, numbers and enums share one
table. The columns are:

- `scen`: distinct scenarios the fact was changed in, not trials.
- `rev.in`: distinct scenarios whose verdict reversed in some trial.
- `rev`: reversing trials. `scope`: trials entering or leaving not_applicable.
- `->rev` and `rev->`: trials entering and leaving review.

Facts no scenario of a mode changed are listed as not tested. Example, with
`--sensitivity-top 5`:

```
Sensitivity, require_approved=false (37 scenarios): facts with the most direct reversals
  fact                                         kind      scen rev.in   rev scope ->rev rev->
  holding.full_months_elapsed                  number      36     15    23     0     2     6
  sale.part_of_evasion_plan                    boolean     36     13    13     0     0     6
  issuer.filed_reports_12m                     boolean     36     11    11     0     0     7
  issuer.reporting_90d                         boolean     36     10    10     0     0     7
  form144.filed                                boolean     29      9     9     0     0     6
  ... 19 more facts in --json
  scen: distinct scenarios the fact was changed in. rev.in: distinct scenarios whose verdict reversed.
  rev: reversing trials. ->rev, rev->: trials entering and leaving review.
  Synthetic scenarios, draft rules, one fact changed at a time: not error rates.
```
