# us-rule-144

Conditions of the Rule 144 safe harbour, modelled as reasons a proposed resale is NOT eligible for it: current public information (c), holding period (d), volume limit (e), manner of sale (f), Form 144 notice (h), the shell-company unavailability (i) with its (i)(2) cure, and the Preliminary Note's plan-or-scheme-to-evade exclusion. A "violation" means the safe harbour is not available for the sale. Rule 144 is not exclusive (Preliminary Note): another exemption may still be available, which this pack does not assess. Cites the verbatim eCFR corpus (as of 2022-07-11). All rules are draft: nobody has done legal review. One check describes one proposed sale for the account of one person.

## Scope

- Jurisdiction: US
- Corpus: ecfr/17-CFR-230.144
- Pack version: `0.2.0`

The check is in scope when this pack scope is satisfied:

```yaml
all:
- sale.relies_on_rule_144
- any:
  - securities.restricted
  - seller.affiliate
```

All rules are `draft`; a default check escalates when a rule is unapproved or facts are unknown.

## Rules

- `us.144.prelim.evasion_scheme` — Safe harbour unavailable: sale is part of a plan or scheme to evade registration
- `us.144.c.current_public_information` — Safe harbour unavailable: adequate current public information about the issuer is not available
- `us.144.d.holding_period` — Safe harbour unavailable: restricted securities sold before the six-month (reporting) or one-year (non-reporting) holding period
- `us.144.e.volume_limit` — Safe harbour unavailable: affiliate's sales in three months exceed the volume limit
- `us.144.f.manner_of_sale` — Safe harbour unavailable: affiliate's sale not made in a permitted manner, or with solicitation or outside payments
- `us.144.h.form_144_not_filed` — Safe harbour unavailable: affiliate selling over 5,000 units or $50,000 in three months without filing Form 144
- `us.144.i.shell_company` — Safe harbour unavailable: securities of a current or former shell company

Rule files and their verbatim citations are under [`rules/`](rules/).

## Facts needing careful review

- `issuer.filed_reports_12m` — The issuer filed all reports (and, for (i)(2), other materials) required under section 13 or 15(d) during the 12 months before the sale, or the shorter period it was required to file, other than Form 8-K reports. The seller may rely on a statement to that effect in the issuer's latest quarterly or annual report, or a written statement from the issuer, unless it knows or has reason to believe the issuer has not complied (Note to (c)).
- `sale.manner` — How the securities are sold: brokers' transactions under section 4(4) as defined in (g) (broker only executes as agent, receives the usual commission, does not solicit orders other than the (g)(3)(i)-(iv) permitted inquiries and quotations, and after reasonable inquiry is unaware the seller is an underwriter or the sale is a distribution); directly with a market maker (Exchange Act 3(a)(38)); a riskless principal transaction meeting (f)(1)(iii)(A)-(C); or otherwise.
- `form144.filed` — A Form 144 notice was filed with the Commission as (h)(1) or (h)(2) require, signed by the seller, transmitted concurrently with placing the sell order with a broker or executing with a market maker, with a bona fide intention to sell within a reasonable time ((h)(3)).

## Carve-outs and known gaps

Use `carveout report us-rule-144 --summary` to inspect every encoded, marked and excluded exception. Marked exceptions and unknown facts preserve fail-closed escalation.

This pack is a draft implementation and needs legal/domain review before deployment.

## Example

The repository example uses a non-affiliate resale of restricted shares:

```sh
carveout check us-rule-144 --facts examples/rule-144-resale.yaml --no-require-approved
```
