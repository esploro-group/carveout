"""US packs on the verbatim eCFR corpus: citations, exception handling, scenario coverage,
fail-closed behaviour, and the tricky exception cases."""

from __future__ import annotations

from functools import cache

import pytest

from carveout.dsl import load_pack
from carveout.engine import check, evaluate_rule
from carveout.lint import fact_handles
from carveout.model import Tri, Verdict

from ...conftest import PACKS

VERBATIM = ["us-reg-bi", "us-ia-marketing", "us-reg-d", "us-market-access", "us-rule-144"]
ALL_US = [*VERBATIM, "us-sec-offerings"]

# Every `excluded` exception must say why it is not a defeater, in one of these ways.
EXCLUDED_KINDS = ("detector false positive", "encoded in fact")
# The remaining excluded entries are structural (relief that belongs to another rule or
# paragraph) and are listed here so that adding one is a deliberate, reviewed change.
STRUCTURAL_EXCLUSIONS = {
    ("us.ia.mkt.b2i.no_reasonable_basis", "no-b4-exemption-reaches-b2i"),
    ("us.ia.mkt.d6.hypothetical", "proviso-relieves-other-paragraphs"),
    ("us.regd.506c2ii.accreditation_not_verified", "methods-non-mandatory"),
    ("us.mktaccess.c1ii.erroneous_orders", "routing-relief-carved-back"),
    ("us.144.e.volume_limit", "except-as-hereinafter-provided"),
}


@cache
def pack(name: str):
    return load_pack(PACKS / name)


@pytest.mark.parametrize("name", VERBATIM)
def test_verbatim_packs_cite_only_the_verbatim_ecfr_corpus(name):
    p = pack(name)
    corpus = p.corpus_index
    assert corpus.missing_docs == []
    assert all(d.startswith("ecfr/17-CFR-") for d in p.corpus)
    assert {prov.licence for prov in corpus.provisions.values()} == {"public-domain"}
    for r in p.rules:
        for c in r.all_cites():
            prov = corpus.get(c)
            assert prov is not None, (r.id, c)
            assert prov.source == "ecfr" and prov.store_text, (r.id, c)


def test_sec_offerings_cites_verbatim_us_code_and_ecfr():
    p = pack("us-sec-offerings")
    corpus = p.corpus_index
    assert corpus.missing_docs == []
    assert set(p.corpus) == {
        "uscode/15-USC-77e",
        "uscode/15-USC-77q",
        "ecfr/17-CFR-240.17a-14",
        "ecfr/17-CFR-275.204-5",
    }
    assert {prov.licence for prov in corpus.provisions.values()} == {"public-domain"}
    cited_docs = set()
    for r in p.rules:
        for c in r.all_cites():
            prov = corpus.get(c)
            assert prov is not None, (r.id, c)
            doc = corpus.doc_of(c)
            assert doc in p.corpus, (r.id, c, doc)
            assert prov.source == doc.split("/", 1)[0] and prov.store_text, (r.id, c)
            assert prov.text.strip(), (r.id, c)
            assert corpus.computed_sha256(c) == prov.sha256, (r.id, c)
            cited_docs.add(doc)
    assert cited_docs == set(p.corpus)


@pytest.mark.parametrize("name", VERBATIM)
def test_rules_cite_provisions_with_text(name):
    """Parent provisions that store only an empty lead-in are never cited: cite the most
    specific provision (lint L1 only sees the markers of what a rule cites)."""
    p = pack(name)
    for r in p.rules:
        for c in r.all_cites():
            assert p.corpus_index.get(c).text.strip(), (r.id, c)


@pytest.mark.parametrize("name", ALL_US)
def test_every_marker_of_every_cited_provision_is_handled(name):
    p = pack(name)
    for r in p.rules:
        handled = {h for ex in r.exceptions for h in ex.handles} | fact_handles(p, r.facts())
        for c in r.all_cites():
            for m in p.corpus_index.get(c).exception_markers:
                assert f"{c}#{m.marker_id}" in handled, (r.id, c, m.marker_id, m.text)


@pytest.mark.parametrize("name", ALL_US)
def test_excluded_exceptions_are_classified(name):
    for r in pack(name).rules:
        for ex in r.exceptions:
            if ex.status != "excluded":
                continue
            reason = (ex.reason or "").strip()
            assert reason.startswith(EXCLUDED_KINDS) or (r.id, ex.id) in STRUCTURAL_EXCLUSIONS, (
                r.id,
                ex.id,
                reason[:60],
            )


@pytest.mark.parametrize("name", ALL_US)
def test_every_rule_has_violation_escalate_and_no_fire_scenarios(name):
    p = pack(name)
    seen: dict[str, set[str]] = {r.id: set() for r in p.rules}
    for sc in p.scenarios:
        if sc.expect.verdict == "not_applicable":
            continue
        for rid in seen:
            seen[rid].add(sc.expect.findings.get(rid, "none"))
    for rid, kinds in seen.items():
        assert kinds >= {"violation", "escalate", "none"}, (rid, kinds)


@pytest.mark.parametrize("name", ALL_US)
def test_forgetting_a_fact_never_turns_a_finding_into_compliant(name):
    """Fail-closed, per scenario: dropping any single supplied fact from a non-compliant
    scenario never yields `compliant`."""
    p = pack(name)
    for sc in p.scenarios:
        base = check(p, sc.facts, require_approved=False)
        if base.verdict is Verdict.COMPLIANT:
            continue
        for k, v in sc.facts.items():
            if v is None:
                continue
            d = check(p, {**sc.facts, k: None}, require_approved=False)
            assert not d.is_compliant(), (sc.name, k)


def test_all_us_rules_are_draft_and_ids_unique():
    ids = [r.id for n in ALL_US for r in pack(n).rules]
    assert len(ids) == len(set(ids))
    assert {r.status for n in ALL_US for r in pack(n).rules} == {"draft"}


# --------------------------------------------------------------------------- tricky exceptions


def _scenario(name: str, title: str):
    for sc in pack(name).scenarios:
        if sc.name == title:
            return dict(sc.facts)
    raise KeyError(title)


def test_506d_reasonable_care_needs_factual_inquiry():
    p = pack("us-reg-d")
    rule = p.rule("us.regd.506d1i.criminal_conviction")
    facts = _scenario("us-reg-d", "d1i: director convicted of securities fraud 7 years ago")
    cleared = {
        **facts,
        "diligence.issuer_knew": False,
        "diligence.factual_inquiry_made": True,
        "diligence.could_not_have_known": True,
    }
    assert evaluate_rule(rule, cleared).exceptions["d2iv-reasonable-care"] is Tri.YES
    assert evaluate_rule(rule, cleared).fires is Tri.NO
    no_inquiry = {**cleared, "diligence.factual_inquiry_made": False}
    assert evaluate_rule(rule, no_inquiry).fires is Tri.YES
    pending = {**cleared, "diligence.could_not_have_known": None}
    res = evaluate_rule(rule, {k: v for k, v in pending.items() if v is not None})
    assert res.fires is Tri.UNKNOWN
    assert res.unknown_facts == ["diligence.could_not_have_known"]
    assert res.marked_exceptions == []


def test_506d_exceptions_are_shared_by_every_item():
    p = pack("us-reg-d")
    items = [r for r in p.rules if r.id.startswith("us.regd.506d1")]
    assert len(items) == 8
    for r in items:
        assert {ex.id for ex in r.exceptions} >= {
            "d2i-before-2013-09-23",
            "d2ii-commission-waiver",
            "d2iii-authority-advice",
            "d2iv-reasonable-care",
            "d3-affiliated-issuer-pre-affiliation",
        }, r.id


@pytest.mark.parametrize("cents,fires", [(0, Tri.NO), (100000, Tri.NO), (100001, Tri.YES)])
def test_marketing_de_minimis_boundary(cents, fires):
    """(e)(2): $1,000 or less in the preceding 12 months is de minimis; (b)(4)(i) then lifts the
    written-agreement condition (b)(2)(ii)."""
    p = pack("us-ia-marketing")
    rule = p.rule("us.ia.mkt.b2ii.no_written_agreement")
    facts = {
        **_scenario("us-ia-marketing", "compliant: every feature present and compliant"),
        "te.b2ii_written_agreement": False,
        "te.compensation_usd_cents_12m": cents,
    }
    assert evaluate_rule(rule, facts).fires is fires


def test_marketing_de_minimis_does_not_lift_disclosures():
    p = pack("us-ia-marketing")
    facts = {
        **_scenario("us-ia-marketing", "compliant: every feature present and compliant"),
        "te.compensation_usd_cents_12m": 0,
        "te.b1i_disclosures": False,
    }
    assert (
        evaluate_rule(p.rule("us.ia.mkt.b1i.testimonial_prominent_disclosures"), facts).fires
        is Tri.YES
    )


def test_marketing_extracted_performance():
    p = pack("us-ia-marketing")
    rule = p.rule("us.ia.mkt.d5.extracted_performance")
    base = _scenario("us-ia-marketing", "compliant: every feature present and compliant")
    offered = {
        **base,
        "perf.extracted_presented": True,
        "perf.total_portfolio_provided_or_offered": True,
    }
    assert evaluate_rule(rule, offered).fires is Tri.NO
    withheld = {**offered, "perf.total_portfolio_provided_or_offered": False}
    assert evaluate_rule(rule, withheld).fires is Tri.YES
    model_only = {**withheld, "perf.all_hypothetical": True}
    assert evaluate_rule(rule, model_only).fires is Tri.NO  # (d)(6)(iii) proviso
    # ...but the hypothetical conditions of (d)(6) still apply to it.
    d6 = p.rule("us.ia.mkt.d6.hypothetical")
    assert evaluate_rule(d6, {**model_only, "perf.hypo_risks_limitations": False}).fires is Tri.YES


def test_market_access_routing_relief_carves_back_erroneous_order_controls():
    p = pack("us-market-access")
    facts = {
        **_scenario("us-market-access", "compliant: member firm with every control in place"),
        "bd.only_exempt_routing": True,
    }
    for r in p.rules:
        off = {**facts, r.violated.cond.fact: False}  # every violated is {not: <control>}
        expected = Tri.YES if r.id == "us.mktaccess.c1ii.erroneous_orders" else Tri.NO
        assert evaluate_rule(r, off).fires is expected, r.id


def test_rule_144_non_affiliate_one_year_drops_current_information():
    p = pack("us-rule-144")
    rule = p.rule("us.144.c.current_public_information")
    na = _scenario(
        "us-rule-144",
        "non-affiliate selling restricted shares of a reporting issuer after 8 months",
    )
    stale = {**na, "issuer.filed_reports_12m": False}
    assert evaluate_rule(rule, stale).fires is Tri.YES
    assert evaluate_rule(rule, {**stale, "holding.full_months_elapsed": 12}).fires is Tri.NO
    # An affiliate gets no such relief, however long it has held.
    aff = {**stale, "seller.affiliate": True, "holding.full_months_elapsed": 60}
    assert evaluate_rule(rule, aff).fires is Tri.YES


def test_residual_pack_cannot_fail_open_on_an_unconfirmed_506_offering():
    """Rule 506 moved to us-reg-d; naming it here without confirming its conditions escalates."""
    p = pack("us-sec-offerings")
    facts = _scenario(
        "us-sec-offerings",
        "S16 US Reg D 506(c) general solicitation, conditions confirmed via us-reg-d",
    )
    facts.pop("offering.exemption_confirmed")
    d = check(p, facts, require_approved=False)
    assert d.verdict is Verdict.ESCALATE
    assert [f.rule for f in d.findings] == ["us.sa.5.unregistered_offer"]
