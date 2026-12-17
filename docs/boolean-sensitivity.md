# Boolean sensitivity of the bundled scenarios

From the root run `uv run python scripts/boolean_sensitivity.py > sensitivity.csv`.
The CSV ranks facts within each pack and approval mode by direct reversals,
then by all changes. The denominator is the number of scenarios with a known
Boolean for that fact. A zero over one scenario is weak evidence of stability.

The script first checks each original verdict. It then negates each known
Boolean separately, leaving all other inputs and the scenario's approval setting
unchanged. Each trial is one scenario and one fact. Unknowns, numbers and
enums are untouched. The script stops if an original verdict differs from the
fixture. These draft rules and synthetic examples have no legal validation.

## Results at b1120e8f

A reversal is a switch between compliant and violation. Scope means entry to
or exit from not_applicable. Review means escalate. A scope change can also
enter or leave review, so the last three counts can overlap. Changed counts
any transition once. The two modes use different scenarios. Differences across
modes cannot be attributed to the setting alone.

### require_approved = True

| Pack | Tested | Changed | Reversals | Scope | To review | From review |
|---|---:|---:|---:|---:|---:|---:|
| eu-mica-casp | 29 | 4 | 0 | 3 | 0 | 4 |
| eu-mica-crypto | 118 | 6 | 0 | 6 | 0 | 6 |
| eu-mica-market-abuse | 31 | 3 | 0 | 3 | 0 | 3 |
| uk-crypto-promotions | 63 | 0 | 0 | 0 | 0 | 0 |
| uk-financial-promotion | 80 | 0 | 0 | 0 | 0 | 0 |
| us-ia-marketing | 53 | 2 | 0 | 2 | 0 | 2 |
| us-market-access | 17 | 0 | 0 | 0 | 0 | 0 |
| us-reg-bi | 18 | 4 | 0 | 4 | 0 | 4 |
| us-reg-d | 6 | 0 | 0 | 0 | 0 | 0 |
| us-rule-144 | 13 | 1 | 0 | 1 | 0 | 1 |
| us-sec-offerings | 9 | 1 | 0 | 1 | 0 | 1 |
| Total | 437 | 21 | 0 | 20 | 0 | 21 |

### require_approved = False

| Pack | Tested | Changed | Reversals | Scope | To review | From review |
|---|---:|---:|---:|---:|---:|---:|
| eu-mica-casp | 2559 | 1030 | 341 | 244 | 100 | 422 |
| eu-mica-crypto | 8107 | 2358 | 690 | 403 | 152 | 1248 |
| eu-mica-market-abuse | 1297 | 450 | 145 | 120 | 63 | 163 |
| uk-crypto-promotions | 464 | 151 | 69 | 0 | 34 | 48 |
| uk-financial-promotion | 2785 | 1061 | 518 | 0 | 465 | 78 |
| us-ia-marketing | 4526 | 1533 | 676 | 172 | 118 | 616 |
| us-market-access | 583 | 248 | 72 | 2 | 1 | 173 |
| us-reg-bi | 580 | 337 | 74 | 125 | 5 | 184 |
| us-reg-d | 604 | 229 | 112 | 0 | 56 | 61 |
| us-rule-144 | 447 | 211 | 94 | 44 | 17 | 65 |
| us-sec-offerings | 153 | 52 | 14 | 16 | 10 | 20 |
| Total | 22105 | 7660 | 2805 | 1126 | 1021 | 3078 |

## Suggested report view

In `carveout report`, offer a separate optional table per approval mode.
Show each fact with its reversal count, scenarios tested, applicability changes
and transitions into and out of review. Mark untested facts explicitly.
Link to the affected examples for inspection. A high count may reflect repeated
fixtures or logically inconsistent inputs after a flip. It does not estimate how
often anyone will supply an incorrect fact, or how serious a mistake would be.
No change to the engine or report command is included.

Numeric thresholds and enum alternatives are in [value-sensitivity.md](value-sensitivity.md).
