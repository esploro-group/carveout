# us-ia-marketing

The Marketing Rule: general prohibitions (a)(1)-(7), testimonials and endorsements (b) with the (b)(4) exemptions, third-party ratings (c) and performance (d)(1)-(7), applied to an advertisement (e)(1) disseminated by an adviser registered or required to be registered under section 203. Cites the verbatim eCFR corpus (corpus/ecfr/17-CFR-275.206-4-1.jsonl). All rules are draft: nobody has done legal review. One check describes one advertisement. Known simplification: the scope uses perf.hypothetical_presented, which does not apply the (e)(8)(ii) carve-outs (interactive tools, compliant predecessor performance); those carve-outs are applied in rule us.ia.mkt.d6.hypothetical only, so the scope can be wider (stricter) than the definition for a one-recipient communication whose only "hypothetical" content is carved out.

## Scope

- Jurisdiction: US
- Corpus: ecfr/17-CFR-275.206-4-1
- Pack version: `0.2.0`

The check is in scope when the following declared scope expression is satisfied:

```yaml
all:
- adviser.sec_registered_or_required
- any:
  - all:
    - comm.offers_advisory_services
    - any:
      - comm.more_than_one_recipient
      - perf.hypothetical_presented
    - not: comm.extemporaneous_live_oral
    - not: comm.required_regulatory_content
    - not:
        all:
        - perf.hypothetical_presented
        - in:
          - comm.hypothetical_delivery
          - - unsolicited_request
            - private_fund_one_on_one
  - all:
    - te.testimonial_or_endorsement
    - gt:
      - te.compensation_usd_cents_12m
      - 0
    - not: comm.required_regulatory_content
```

Every bundled rule is `draft`. The pack can escalate when facts are unknown or when a marked carve-out is possible.

## Rules

- `us.ia.mkt.a1.untrue_or_omission` — Advertisement includes an untrue statement of material fact or a misleading omission
- `us.ia.mkt.a2.unsubstantiated` — Advertisement includes a material statement of fact the adviser cannot reasonably expect to substantiate
- `us.ia.mkt.a3.misleading_implication` — Advertisement likely to cause an untrue or misleading implication about the adviser
- `us.ia.mkt.a4.benefits_without_risks` — Advertisement discusses potential benefits without fair and balanced treatment of material risks
- `us.ia.mkt.a5.specific_advice_unbalanced` — Advertisement references specific investment advice not presented fairly and in a balanced way
- `us.ia.mkt.a6.performance_cherry_picking` — Performance results or periods included, excluded or presented in a manner that is not fair and balanced
- `us.ia.mkt.a7.otherwise_misleading` — Advertisement otherwise materially misleading
- `us.ia.mkt.b1i.testimonial_prominent_disclosures` — Testimonial or endorsement without the clear and prominent (b)(1)(i) disclosures
- `us.ia.mkt.b1ii_iii.compensation_terms_and_conflicts` — Testimonial or endorsement without disclosure of compensation terms and material conflicts ((b)(1)(ii)-(iii))
- `us.ia.mkt.b2i.no_reasonable_basis` — Testimonial or endorsement without a reasonable basis for believing it complies with the rule
- `us.ia.mkt.b2ii.no_written_agreement` — Testimonial or endorsement without a written agreement on scope and compensation
- `us.ia.mkt.b3.ineligible_commission_action` — Adviser compensates a promoter it knows or should know is subject to a disqualifying Commission action
- `us.ia.mkt.b3.ineligible_disqualifying_event` — Adviser compensates a promoter it knows or should know is subject to a disqualifying event
- `us.ia.mkt.c.third_party_rating` — Third-party rating included without the (c)(1) survey basis and (c)(2) disclosures
- `us.ia.mkt.d1.gross_without_net` — Gross performance without net performance of equal prominence over the same period and methodology
- `us.ia.mkt.d2.prescribed_periods` — Portfolio performance without 1-, 5- and 10-year periods (or life of portfolio) ending at the latest calendar year-end
- `us.ia.mkt.d3.sec_approval_claim` — Statement that the Commission approved or reviewed the performance calculation or presentation
- `us.ia.mkt.d4.related_performance` — Related performance that omits related portfolios without meeting the (d)(4) conditions
- `us.ia.mkt.d5.extracted_performance` — Extracted performance without providing or offering the total portfolio's results
- `us.ia.mkt.d6.hypothetical` — Hypothetical performance without the (d)(6) policies, criteria and risk information
- `us.ia.mkt.d7.predecessor` — Predecessor performance without the (d)(7) personnel, similarity, completeness and disclosure conditions

Rule definitions and citations live in the YAML files under [`rules/`](rules/). Each rule lists its encoded, marked and excluded exceptions.

## Facts

- `adviser.sec_registered_or_required` (bool) — The investment adviser is registered, or required to be registered, under section 203 of the Advisers Act (preamble).
- `comm.offers_advisory_services` (bool) — The communication offers the adviser's investment advisory services with regard to securities to prospective clients or private fund investors, or offers new such services to current clients or investors ((e)(1)(i)).
- `comm.more_than_one_recipient` (bool) — The communication is made to more than one person ((e)(1)(i)).
- `comm.extemporaneous_live_oral` (bool) — The communication is an extemporaneous, live, oral communication ((e)(1)(i)(A)).
- `comm.required_regulatory_content` (bool) — The communication is information contained in a statutory or regulatory notice, filing or other required communication, reasonably designed to satisfy its requirements ((e)(1)(i)(B), (e)(1)(ii)).
- `comm.hypothetical_delivery` (enum values: `unsolicited_request, private_fund_one_on_one, other`) — How hypothetical performance in the communication is provided: in response to an unsolicited request from a prospective or current client or private fund investor ((e)(1)(i)(C)(1)); to a prospective or current private fund investor in a one-on-one communication ((e)(1)(i)(C)(2)); or otherwise.
- `ad.untrue_or_misleading_omission` (bool) — The advertisement includes an untrue statement of a material fact, or omits a material fact necessary to make a statement made not misleading in the circumstances ((a)(1)).
- `ad.unsubstantiated_material_fact` (bool) — The advertisement includes a material statement of fact that the adviser has no reasonable basis for believing it can substantiate on demand by the Commission ((a)(2)).
- `ad.misleading_implication` (bool) — The advertisement includes information reasonably likely to cause an untrue or misleading implication or inference about a material fact relating to the adviser ((a)(3)).
- `ad.discusses_benefits` (bool) — The advertisement discusses potential benefits to clients or investors connected with or resulting from the adviser's services or methods of operation ((a)(4)).
- `ad.benefits_risks_fair_balanced` (bool) — Material risks and material limitations associated with those benefits are given fair and balanced treatment ((a)(4)).
- `ad.references_specific_advice` (bool) — The advertisement refers to specific investment advice provided by the adviser ((a)(5)).
- `ad.specific_advice_fair_balanced` (bool) — That specific investment advice is presented in a manner that is fair and balanced ((a)(5)).
- `ad.performance_selection_not_fair_balanced` (bool) — Performance results are included or excluded, or performance time periods presented, in a manner that is not fair and balanced ((a)(6)).
- `ad.otherwise_materially_misleading` (bool) — The advertisement is otherwise materially misleading ((a)(7)).
- `te.testimonial_or_endorsement` (bool) — The advertisement includes a testimonial ((e)(17)) or an endorsement ((e)(5)), or the adviser provides compensation, directly or indirectly, for one ((b)).
- `te.compensation_usd_cents_12m` (int) — Total compensation (cash plus the equivalent value of non-cash compensation), in US cents, paid by the adviser directly or indirectly to the person giving the testimonial or endorsement for providing testimonials or endorsements during the preceding 12 months, including this one. 0 = uncompensated; <= 100000 is de minimis ((e)(2)).
- `te.b1i_disclosures` (bool) — Clearly and prominently disclosed at dissemination (by the adviser, or as the adviser reasonably believes, by the promoter): (A) client/investor status of the person (testimonial vs endorsement), (B) that compensation was provided, if applicable, (C) a brief statement of material conflicts ((b)(1)(i)).
- `te.b1ii_b1iii_disclosures` (bool) — Disclosed at dissemination: the material terms of any compensation arrangement including a description of the compensation ((b)(1)(ii)) and a description of material conflicts of interest from the relationship or compensation ((b)(1)(iii)). True when there is no compensation arrangement and no conflict to describe.
- `te.b2i_reasonable_basis` (bool) — The adviser has a reasonable basis for believing the testimonial or endorsement complies with the requirements of 275.206(4)-1 ((b)(2)(i)).
- `te.b2ii_written_agreement` (bool) — A written agreement with the person giving the testimonial or endorsement describes the scope of the agreed activities and the terms of compensation ((b)(2)(ii)).
- `te.giver_is_adviser_affiliate` (bool) — The person giving it is a partner, officer, director or employee of the adviser, or a person that controls, is controlled by or is under common control with the adviser, or a partner, officer, director or employee of such a person ((b)(4)(ii)).
- `te.affiliation_apparent_or_disclosed` (bool) — The affiliation is readily apparent to, or disclosed to, the client or investor at dissemination ((b)(4)(ii)).
- `te.affiliate_status_documented` (bool) — The adviser documents the person's status at dissemination ((b)(4)(ii)).
- `te.giver_is_registered_bd` (bool) — The person giving it is a broker or dealer registered with the Commission under Exchange Act section 15(b) ((b)(4)(iii)).
- `te.is_regbi_recommendation` (bool) — The testimonial or endorsement is a recommendation subject to Regulation Best Interest, 240.15l-1 ((b)(4)(iii)(A)).
- `te.audience_not_retail_customers` (bool) — The testimonial or endorsement is provided only to persons that are not retail customers as defined in 240.15l-1(b)(1) ((b)(4)(iii)(B)).
- `te.bd_statutorily_disqualified` (bool) — The broker-dealer giving it is subject to statutory disqualification under Exchange Act section 3(a)(39) ((b)(4)(iii)(C)).
- `te.giver_506d_covered_not_disqualifying` (bool) — The person is covered by Rule 506(d) with respect to a Rule 506 offering and their involvement would not disqualify the offering under that rule ((b)(4)(iv)).
- `te.giver_disqualifying_commission_action` (bool) — At dissemination, the person (or a person of whom they are an employee, officer, director, general partner or elected manager, (e)(9)) is subject to a Commission opinion or order barring, suspending or prohibiting them from acting in any capacity under the federal securities laws ((e)(3), (e)(9)).
- `te.giver_disqualifying_event` (bool) — The person (or a person related as in (e)(9)(i)-(iii)) is subject to a disqualifying event under (e)(4)(i)-(v) that occurred within ten years before dissemination, before applying the (e)(4)(vi) carve-out ((e)(4), (e)(9)).
- `te.adviser_knew_or_should_have_known` (bool) — The adviser knows, or in the exercise of reasonable care should know, that the person is ineligible at dissemination ((b)(3)).
- `te.matters_all_before_2021_05_04` (bool) — Every matter making the person ineligible occurred prior to May 4, 2021 ((b)(3), second sentence).
- `te.matters_not_disqualifying_under_former_206_4_3` (bool) — Counsel's determination: those matters would not have disqualified the person under 275.206(4)-3(a)(1)(ii) as in effect prior to May 4, 2021 ((b)(3), second sentence).
- `te.event_relief_order` (bool) — For each disqualifying event, the person is also subject to an order under Investment Company Act section 9(c), or a Commission opinion or order that is not a disqualifying Commission action, with respect to that event ((e)(4)(vi)(A)-(B)).
- `te.relief_order_terms_complied` (bool) — The person is in compliance with the terms of each such order or opinion, including payment of disgorgement, prejudgment interest, penalties and fines ((e)(4)(vi)(B)(1)).
- `te.relief_order_statement_included` (bool) — For ten years after each such order or opinion, the advertisement states that the person is subject to a Commission order or opinion regarding disciplinary action(s) and includes it or a link to it on the Commission's website (true if every such order is more than ten years old) ((e)(4)(vi)(B)(2)).
- `rating.included` (bool) — The advertisement includes a third-party rating ((e)(18)).
- `rating.survey_reasonable_basis` (bool) — Reasonable basis for believing any questionnaire or survey used is structured to make favourable and unfavourable responses equally easy and is not designed to produce a predetermined result ((c)(1)).
- `rating.disclosures` (bool) — Clearly and prominently disclosed (by the adviser, or as it reasonably believes, by the rating): the date of the rating and the period it is based on, the identity of the third party, and any compensation provided by the adviser for obtaining or using it ((c)(2)(i)-(iii)).
- `perf.gross_presented` (bool) — The advertisement presents gross performance ((e)(7)).
- `perf.net_equal_prominence_comparable` (bool) — Net performance ((e)(10)) is also presented, with at least equal prominence to the gross performance and in a format designed to facilitate comparison ((d)(1)(i)). Net performance may exclude custodian fees ((e)(10)(i)) and must follow (e)(10)(ii) if a model fee is used.
- `perf.net_same_period_and_methodology` (bool) — The net performance is calculated over the same time period, and using the same type of return and methodology, as the gross performance ((d)(1)(ii)).
- `perf.portfolio_results_presented` (bool) — The advertisement presents performance results of a portfolio ((e)(11)) or a composite aggregation of related portfolios ((d)(2)).
- `perf.only_private_fund_portfolios` (bool) — Every portfolio or composite whose performance results are presented is a private fund ((e)(13)) ((d)(2), 'other than any private fund').
- `perf.periods_1_5_10_presented` (bool) — Results of the same portfolio or composite are presented for one-, five- and ten-year periods ((d)(2)).
- `perf.life_substituted_for_missing_periods` (bool) — For each prescribed period the portfolio did not exist for, the life of the portfolio is substituted, and every prescribed period for which it did exist is presented ((d)(2), 'except that').
- `perf.periods_equal_prominence_recent_year_end` (bool) — Each prescribed period is presented with equal prominence and ends on a date no less recent than the most recent calendar year-end ((d)(2)).
- `perf.all_hypothetical` (bool) — All performance in the advertisement is hypothetical performance ((e)(8)) (engages the (d)(6)(iii) proviso: (d)(2), (4) and (5) need not be complied with).
- `perf.claims_sec_approval` (bool) — The advertisement states or implies that the calculation or presentation of performance has been approved or reviewed by the Commission ((d)(3)).
- `perf.related_presented` (bool) — The advertisement presents related performance ((e)(14)).
- `perf.related_includes_all` (bool) — The related performance includes all related portfolios ((e)(15)) ((d)(4)).
- `perf.related_exclusion_not_materially_higher` (bool) — The advertised results are not materially higher than if all related portfolios had been included ((d)(4)(i)).
- `perf.related_exclusion_preserves_periods` (bool) — Excluding the related portfolios does not alter the presentation of the (d)(2) time periods ((d)(4)(ii)).
- `perf.extracted_presented` (bool) — The advertisement presents extracted performance: results of a subset of investments extracted from a portfolio ((e)(6)).
- `perf.total_portfolio_provided_or_offered` (bool) — The advertisement provides, or offers to provide promptly, the performance results of the total portfolio from which the performance was extracted ((d)(5)).
- `perf.hypothetical_presented` (bool) — The advertisement includes hypothetical performance: results not actually achieved by any portfolio of the adviser, including model, backtested, and targeted or projected returns ((e)(8)(i)). Report interactive-tool output and predecessor performance here too; their (e)(8)(ii) carve-outs are applied by rule us.ia.mkt.d6.hypothetical.
- `perf.hypo_pp_relevance` (bool) — The adviser adopts and implements policies and procedures reasonably designed to ensure the hypothetical performance is relevant to the likely financial situation and investment objectives of the intended audience ((d)(6)(i)).
- `perf.hypo_criteria_assumptions` (bool) — Sufficient information is provided to enable the intended audience to understand the criteria used and assumptions made in calculating the hypothetical performance ((d)(6)(ii)).
- `perf.hypo_risks_limitations` (bool) — Sufficient information is provided (or, for a private fund investor audience, provided or offered promptly) to enable the intended audience to understand the risks and limitations of using the hypothetical performance in making investment decisions ((d)(6)(iii)).
- `perf.hypo_only_interactive_tool` (bool) — The only hypothetical performance is the output of an interactive analysis tool that the client or investor uses to produce simulations and statistical analyses of investment outcomes ((e)(8)(ii)(A)).
- `perf.interactive_tool_conditions` (bool) — For the tool, the adviser describes the criteria, methodology, limitations and key assumptions; explains results may vary with each use and over time; if applicable describes the universe of investments, how investments are selected, any favouring and why, and that other investments may be similar or superior; and discloses that outcomes are hypothetical ((e)(8)(ii)(A)(1)-(4)).
- `perf.hypo_only_predecessor` (bool) — The only performance reported as hypothetical is predecessor performance ((e)(12)) ((e)(8)(ii)(B)).
- `perf.predecessor_presented` (bool) — The advertisement presents predecessor performance ((e)(12)).
- `pred.personnel_manage_at_adviser` (bool) — The person(s) primarily responsible for the prior results manage accounts at the advertising adviser ((d)(7)(i)).
- `pred.accounts_sufficiently_similar` (bool) — The predecessor accounts are sufficiently similar to the accounts managed at the advertising adviser that the results provide relevant information ((d)(7)(ii)).
- `pred.all_similar_accounts_advertised` (bool) — All accounts managed in a substantially similar manner are advertised ((d)(7)(iii)).
- `pred.exclusion_not_higher_and_periods_preserved` (bool) — Excluding the omitted accounts would not result in materially higher performance and does not alter the presentation of the (d)(2) time periods ((d)(7)(iii), 'unless').
- `pred.disclosures` (bool) — The advertisement clearly and prominently includes all relevant disclosures, including that the results were from accounts managed at another entity ((d)(7)(iv)).

Facts have no defaults. Omit a fact or set it to `null` when the source cannot establish it. Unknown facts preserve the fail-closed escalation behaviour.

## Known gaps

- Marked exceptions requiring human review: 0.
- Excluded exceptions documented as out of scope or structurally handled elsewhere: 4.
- This is a draft rule pack. Regulatory and deployment review remains required.

## Usage

```sh
carveout report us-ia-marketing
carveout check us-ia-marketing --facts facts.yaml --json
```
