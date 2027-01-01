# us-reg-d

Conditions of the Rule 506 exemption: the 506(b) purchaser limit and sophistication condition, the 506(c) accredited-purchaser and verification conditions (with the 501(a) accredited investor categories and the 506(c)(2)(ii) deemed verification methods), and the 506(d) "bad actor" disqualification with its (d)(2) and (d)(3) exceptions and the 506(e) disclosure of pre-2013 events. A finding means the exemption is not available for the sale. Cites the verbatim eCFR corpus. All rules are draft: nobody has done legal review. One check describes one proposed sale to one purchaser in a Rule 506 offering, and at most one potentially disqualifying event (purchaser.*, verify.*, badactor.*). Evaluate each event and each purchaser separately; any violation means the exemption is lost for that sale. Not covered (text not in the corpus): Rule 502 (integration, 502(b) information, 502(c) general solicitation, 502(d) resale limits) and Rule 503 (Form D).

## Scope

- Jurisdiction: US
- Corpus: ecfr/17-CFR-230.506, ecfr/17-CFR-230.501
- Pack version: `0.2.0`

The check is in scope when this pack scope is satisfied:

```yaml
in:
- offering.exemption_claimed
- - rule_506b
  - rule_506c
```

All rules are `draft`; a default check escalates when a rule is unapproved or facts are unknown.

## Rules

- `us.regd.506b2i.purchaser_limit` — 506(b): more than 35 non-accredited purchasers in a 90-day period
- `us.regd.506b2ii.unsophisticated_purchaser` — 506(b): sale to a non-accredited purchaser who is not sophisticated (alone or with a purchaser representative)
- `us.regd.506c2i.non_accredited_purchaser` — 506(c): sale to a purchaser who is not an accredited investor
- `us.regd.506c2ii.accreditation_not_verified` — 506(c): issuer did not take reasonable steps to verify the purchaser's accredited status
- `us.regd.506d1i.criminal_conviction` — 506(d)(1)(i): covered person convicted of a securities-related felony or misdemeanor within 10 (issuers: 5) years
- `us.regd.506d1ii.court_injunction` — 506(d)(1)(ii): covered person subject to a court injunction entered within 5 years and in effect at the sale
- `us.regd.506d1iii.regulator_final_order` — 506(d)(1)(iii): covered person subject to a state, banking, CFTC or NCUA final order that bars, or is fraud-based within 10 years
- `us.regd.506d1iv.commission_registration_order` — 506(d)(1)(iv): covered person subject to a Commission 15(b)/15B(c)/203(e)-(f) order in effect at the sale
- `us.regd.506d1v.commission_cease_and_desist` — 506(d)(1)(v): covered person subject to a Commission cease-and-desist order (anti-fraud or section 5) entered within 5 years
- `us.regd.506d1vi.sro_suspension` — 506(d)(1)(vi): covered person suspended or expelled from, or barred by, an exchange or securities association
- `us.regd.506d1vii.stop_order` — 506(d)(1)(vii): covered person's registration or Reg A statement subject to a stop/refusal/suspension order within 5 years, or a pending proceeding
- `us.regd.506d1viii.usps_order` — 506(d)(1)(viii): covered person subject to a USPS false representation order within 5 years, or a current TRO/preliminary injunction
- `us.regd.506e.pre2013_matters_not_disclosed` — 506(e): pre-September 23, 2013 disqualifying matters not described in writing to purchasers

Rule files and their verbatim citations are under [`rules/`](rules/).

## Facts needing careful review

- `issuer.reasonably_believes_35_or_fewer` — The issuer reasonably believes there are no more than 35 such purchasers (506(b)(2)(i)).
- `issuer.reasonably_believes_sophisticated` — Immediately prior to the sale the issuer reasonably believes the purchaser comes within the 506(b)(2)(ii) description.
- `purchaser.expects_same_income_current_year` — The purchaser has a reasonable expectation of reaching the same income level in the current year (501(a)(6)).
- `issuer.reasonably_believes_accredited` — At the time of sale the issuer reasonably believes the purchaser comes within a 501(a) category (501(a) lead-in).
- `verify.reasonable_steps` — Judgment: the issuer took reasonable steps to verify that the purchaser is an accredited investor (506(c)(2)(ii), principles-based test; the listed methods are non-exclusive).
- `verify.method` — Verification method used for a natural-person purchaser: (A) IRS forms reporting income for the two most recent years plus a written representation of expected current-year income; (B) asset documents (B)(1) and a consumer report (B)(2) dated within the prior three months plus a written representation that all liabilities are disclosed; (C) written confirmation, from a registered BD, SEC-registered adviser, licensed attorney or registered CPA in good standing, of reasonable steps taken within the prior three months; (D) certification at sale by a person who bought as an accredited investor in the issuer's 506(b) offering before September 23, 2013 and still holds; (E) written representation at sale from a person the issuer previously verified under (c)(2)(ii), while unaware of contrary information.
- `badactor.within_5y_before_sale` — The conviction, order, judgment, decree or refusal/stop/suspension order was entered within five years before the sale.
- `badactor.before_2013_09_23` — The conviction, order, judgment, decree, suspension, expulsion or bar occurred or was issued before September 23, 2013 (506(d)(2)(i)).
- `badactor.authority_advised_no_disqualification` — Before the sale, the court or regulatory authority that entered the order, judgment or decree advised in writing that disqualification under 506(d)(1) should not arise (506(d)(2)(iii)).
- `diligence.could_not_have_known` — Judgment: in the exercise of reasonable care the issuer could not have known of the disqualification or matter.
- `badactor.pre2013_matter_disclosed` — Each purchaser was furnished, a reasonable time prior to sale, a written description of every such matter (506(e)).

## Carve-outs and known gaps

Use `carveout report us-reg-d --summary` to inspect every encoded, marked and excluded exception. Marked exceptions and unknown facts preserve fail-closed escalation.

This pack is a draft implementation and needs legal/domain review before deployment.

## Example

Start with a facts file that declares the offering exemption, issuer, persons covered by Rule 506(d), purchaser status and solicitation conditions. Then run:

```sh
carveout check us-reg-d --facts facts.yaml --no-require-approved
```
