# us-market-access

Risk management controls and supervisory procedures required of a broker or dealer with market access, or that provides others with access to an exchange or ATS: the (b) system and records, the (c)(1) financial and (c)(2) regulatory controls, (d) direct and exclusive control with the (d)(1) allocation, and the (e) review and CEO certification. Cites the verbatim eCFR corpus. All rules are draft: nobody has done legal review. One check describes one broker-dealer's market access arrangements at a point in time.

## Scope

- Jurisdiction: US
- Corpus: ecfr/17-CFR-240.15c3-5
- Pack version: `0.2.0`

The check is in scope when the following declared scope expression is satisfied:

```yaml
any:
- bd.has_market_access
- bd.provides_access_to_others
```

Every bundled rule is `draft`. The pack can escalate when facts are unknown or when a marked carve-out is possible.

## Rules

- `us.mktaccess.b.no_risk_management_system` — No documented and maintained system of market access risk management controls and supervisory procedures
- `us.mktaccess.b.records_not_preserved` — Supervisory procedures and written description of controls not preserved as books and records
- `us.mktaccess.c1i.credit_capital_thresholds` — No controls rejecting orders that exceed pre-set credit or capital thresholds
- `us.mktaccess.c1ii.erroneous_orders` — No controls rejecting erroneous orders that exceed price or size parameters or are duplicative
- `us.mktaccess.c2i.pre_order_regulatory_checks` — No controls preventing orders unless pre-order-entry regulatory requirements are met
- `us.mktaccess.c2ii.restricted_securities` — No controls preventing orders in securities the person is restricted from trading
- `us.mktaccess.c2iii.unauthorized_access` — Market access not restricted to pre-approved and authorized persons and accounts
- `us.mktaccess.c2iv.post_trade_surveillance` — Surveillance personnel do not receive immediate post-trade execution reports
- `us.mktaccess.d.not_direct_and_exclusive` — Financial and regulatory controls not under the broker-dealer's direct and exclusive control
- `us.mktaccess.e.no_review_system` — No system for regularly reviewing the effectiveness of the controls
- `us.mktaccess.e1.no_annual_review` — Market access business not reviewed, under written procedures and documented, at least annually
- `us.mktaccess.e2.no_ceo_certification` — No annual CEO certification of the controls and the review

Rule definitions and citations live in the YAML files under [`rules/`](rules/). Each rule lists its encoded, marked and excluded exceptions.

## Facts

- `bd.has_market_access` (bool) — The broker or dealer has market access ((a)(1)): access to trading in securities on an exchange or ATS as a member or subscriber, or, as a broker-dealer ATS operator, provides access to trading on its ATS to a non-broker-dealer.
- `bd.provides_access_to_others` (bool) — The broker or dealer provides a customer or any other person with access to an exchange or ATS through use of its market participant identifier or otherwise ((b)).
- `bd.only_exempt_routing` (bool) — The broker-dealer's market access consists only of routing orders on behalf of an exchange or ATS to access other trading centers with protected quotations in compliance with Rule 611 of Regulation NMS (NMS stocks) or a national market system plan for listed options ((b), third sentence).
- `bd.sec_exemptive_order` (bool) — A Commission order under (f) exempts this broker or dealer from the provision in question, and any terms and conditions of the order are met.
- `controls.system_established` (bool) — A system of risk management controls and supervisory procedures reasonably designed to manage the financial, regulatory and other risks of the market access business is established, documented and maintained ((b)).
- `controls.records_preserved` (bool) — A copy of the supervisory procedures and a written description of the risk management controls are preserved as books and records consistent with 240.17a-4(e)(7) ((b)).
- `controls.credit_capital_thresholds` (bool) — Controls reasonably designed to prevent entry of orders exceeding appropriate pre-set credit or capital thresholds in the aggregate for each customer and the firm (and where appropriate by sector, security or otherwise), by rejecting such orders ((c)(1)(i)).
- `controls.erroneous_order_parameters` (bool) — Controls reasonably designed to prevent entry of erroneous orders by rejecting orders that exceed appropriate price or size parameters, order by order or over a short period, or that indicate duplicative orders ((c)(1)(ii)).
- `controls.pre_order_regulatory_checks` (bool) — Controls reasonably designed to prevent entry of orders unless all regulatory requirements to be satisfied on a pre-order entry basis are met ((c)(2)(i)).
- `controls.restricted_securities_block` (bool) — Controls reasonably designed to prevent entry of orders in securities the firm, customer or other person is restricted from trading ((c)(2)(ii)).
- `controls.access_restricted_to_authorized` (bool) — Access to trading systems and technology providing market access is restricted to persons and accounts pre-approved and authorized by the broker or dealer ((c)(2)(iii)).
- `controls.surveillance_post_trade_reports` (bool) — Appropriate surveillance personnel receive immediate post-trade execution reports resulting from market access ((c)(2)(iv)).
- `controls.direct_exclusive_control` (bool) — All (c) financial and regulatory controls and procedures are under the direct and exclusive control of the broker or dealer ((d)).
- `controls.allocation_meets_d1` (bool) — Every control not under the firm's direct and exclusive control is a specific (c)(2) regulatory control allocated by written contract, after a thorough due diligence review, to a customer that is a registered broker or dealer ((d)(1)).
- `controls.allocation_reasonable_basis` (bool) — The firm has a reasonable basis for determining that the customer, from its position in the transaction and relationship with the ultimate customer, has better access to that ultimate customer and its trading information and can implement the controls more effectively ((d)(1) proviso).
- `controls.review_system` (bool) — A system for regularly reviewing the effectiveness of the (b) and (c) controls and procedures and promptly addressing issues is established, documented and maintained ((e)).
- `controls.annual_review_documented` (bool) — The market access business has been reviewed no less frequently than annually under written procedures; the review is documented and the procedures and review documentation preserved consistent with 240.17a-4(e)(7) and (b) ((e)(1)).
- `controls.ceo_annual_certification` (bool) — The CEO (or equivalent) has certified on an annual basis that the controls comply with (b) and (c) and that the review was conducted, and the certification is preserved consistent with 240.17a-4(b) ((e)(2)).

Facts have no defaults. Omit a fact or set it to `null` when the source cannot establish it. Unknown facts preserve the fail-closed escalation behaviour.

## Known gaps

- Marked exceptions requiring human review: 0.
- Excluded exceptions documented as out of scope or structurally handled elsewhere: 2.
- This is a draft rule pack. Regulatory and deployment review remains required.

## Usage

```sh
carveout report us-market-access
carveout check us-market-access --facts facts.yaml --json
```
