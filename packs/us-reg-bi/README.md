# us-reg-bi

Regulation Best Interest: the general best interest obligation in 240.15l-1(a)(1) and the four component obligations of (a)(2) (disclosure, care, conflict of interest, compliance), scoped to a recommendation by a broker, dealer or natural-person associated person to a retail customer as defined in (b)(1). Cites the verbatim eCFR corpus (corpus/ecfr/17-CFR-240.15l-1.jsonl). All rules are draft: nobody has done legal review. One check describes one recommendation.

## Scope

- Jurisdiction: US
- Corpus: ecfr/17-CFR-240.15l-1
- Pack version: `0.2.0`

The check is in scope when the following declared scope expression is satisfied:

```yaml
all:
- rec.by_bd_or_associated_person
- rec.is_securities_recommendation
- customer.natural_person_or_legal_representative
- customer.uses_primarily_for_personal_family_household
```

Every bundled rule is `draft`. The pack can escalate when facts are unknown or when a marked carve-out is possible.

## Rules

- `us.regbi.a1.best_interest` — Recommendation to a retail customer not in the customer's best interest
- `us.regbi.a2i.disclosure_not_written_or_late` — Reg BI disclosure not given in writing prior to or at the time of the recommendation
- `us.regbi.a2iA.relationship_disclosure_incomplete` — Material facts on the scope and terms of the relationship not fully and fairly disclosed
- `us.regbi.a2iB.conflicts_not_disclosed` — Material facts about conflicts of interest associated with the recommendation not disclosed
- `us.regbi.a2iiA.no_reasonable_basis_any_customer` — No reasonable basis that the recommendation could be in the best interest of at least some retail customers
- `us.regbi.a2iiB.not_in_this_customers_best_interest` — No reasonable basis that the recommendation is in this retail customer's best interest
- `us.regbi.a2iiC.excessive_series` — Series of recommended transactions excessive or not in the customer's best interest taken together
- `us.regbi.a2iiiA.conflicts_pp` — No written policies and procedures to identify and disclose or eliminate conflicts of interest
- `us.regbi.a2iiiB.incentive_conflicts_pp` — No written policies and procedures to identify and mitigate associated-person incentive conflicts
- `us.regbi.a2iiiC.material_limitations_pp` — No written policies and procedures on material limitations on recommendable products
- `us.regbi.a2iiiD.sales_contests_pp` — No written policies and procedures to identify and eliminate time-limited sales contests, quotas, bonuses and non-cash compensation
- `us.regbi.a2iv.compliance_pp` — No written policies and procedures reasonably designed to achieve compliance with Regulation Best Interest

Rule definitions and citations live in the YAML files under [`rules/`](rules/). Each rule lists its encoded, marked and excluded exceptions.

## Facts

- `rec.by_bd_or_associated_person` (bool) — The recommendation is made by a broker, a dealer, or a natural person who is an associated person of a broker or dealer (240.15l-1(a)(1), (b)(1)(i)).
- `rec.is_securities_recommendation` (bool) — The communication is a recommendation of a securities transaction or of an investment strategy involving securities, including an account recommendation (240.15l-1(a)(1)).
- `customer.natural_person_or_legal_representative` (bool) — The recipient is a natural person, or the legal representative of a natural person (240.15l-1(b)(1)).
- `customer.uses_primarily_for_personal_family_household` (bool) — The recipient uses the recommendation primarily for personal, family, or household purposes (240.15l-1(b)(1)(ii)).
- `rec.best_interest` (bool) — Reviewer judgment: at the time the recommendation is made the recommender acts in the retail customer's best interest without placing its own financial or other interest ahead of the customer's (240.15l-1(a)(1)). No default.
- `disclosure.in_writing_at_or_before_recommendation` (bool) — The disclosures required by (a)(2)(i) were provided to the retail customer in writing prior to or at the time of the recommendation.
- `disclosure.capacity` (bool) — Full and fair disclosure that the recommender is acting as a broker, dealer or associated person with respect to the recommendation ((a)(2)(i)(A)(1)).
- `disclosure.fees_and_costs` (bool) — Full and fair disclosure of the material fees and costs that apply to the retail customer's transactions, holdings and accounts ((a)(2)(i)(A)(2)).
- `disclosure.services_and_limitations` (bool) — Full and fair disclosure of the type and scope of services provided, including any material limitations on the securities or strategies that may be recommended ((a)(2)(i)(A)(3)).
- `disclosure.conflicts` (bool) — Full and fair disclosure of all material facts relating to conflicts of interest associated with the recommendation ((a)(2)(i)(B)).
- `care.reasonable_basis_some_customers` (bool) — Reasonable diligence, care and skill exercised to understand the risks, rewards and costs of the recommendation and to have a reasonable basis to believe it could be in the best interest of at least some retail customers ((a)(2)(ii)(A)).
- `care.reasonable_basis_this_customer` (bool) — Reasonable basis to believe the recommendation is in the best interest of this retail customer based on their investment profile ((b)(2)) and the risks, rewards and costs, and does not place the recommender's interest ahead of the customer's ((a)(2)(ii)(B)).
- `rec.part_of_series` (bool) — The recommendation is one of a series of recommended transactions ((a)(2)(ii)(C)).
- `care.series_not_excessive` (bool) — Reasonable basis to believe the series of recommended transactions, taken together, is not excessive and is in the retail customer's best interest in light of their investment profile, and does not place the recommender's interest ahead of the customer's ((a)(2)(ii)(C)).
- `firm.pp_conflicts_disclose_or_eliminate` (bool) — The broker or dealer establishes, maintains and enforces written policies and procedures reasonably designed to identify and at a minimum disclose (per (a)(2)(i)), or eliminate, all conflicts of interest associated with such recommendations ((a)(2)(iii)(A)).
- `firm.pp_conflicts_mitigate_associated_person_incentives` (bool) — Written policies and procedures reasonably designed to identify and mitigate conflicts that create an incentive for an associated natural person to place the firm's or their own interest ahead of the retail customer's ((a)(2)(iii)(B)).
- `firm.pp_limitations_disclose_and_prevent` (bool) — Written policies and procedures reasonably designed to identify and disclose material limitations on recommendable securities or strategies and associated conflicts ((a)(2)(iii)(C)(1)), and to prevent those limitations and conflicts from causing recommendations that place the firm's or associated person's interest ahead of the customer's ((a)(2)(iii)(C)(2)).
- `firm.pp_sales_contests_eliminate` (bool) — Written policies and procedures reasonably designed to identify and eliminate sales contests, sales quotas, bonuses and non-cash compensation based on the sales of specific securities or types of securities within a limited period of time ((a)(2)(iii)(D)).
- `firm.pp_regbi_compliance` (bool) — In addition to (a)(2)(iii), the broker or dealer establishes, maintains and enforces written policies and procedures reasonably designed to achieve compliance with Regulation Best Interest ((a)(2)(iv)).

Facts have no defaults. Omit a fact or set it to `null` when the source cannot establish it. Unknown facts preserve the fail-closed escalation behaviour.

## Known gaps

- Marked exceptions requiring human review: 0.
- Excluded exceptions documented as out of scope or structurally handled elsewhere: 0.
- This is a draft rule pack. Regulatory and deployment review remains required.

## Usage

```sh
carveout report us-reg-bi
carveout check us-reg-bi --facts facts.yaml --json
```
