import pytest

from carveout import load_pack
from carveout.engine import (
    InputError,
    PackInvalid,
    check,
    effective_status,
    evaluate_rule,
    normalise_facts,
)
from carveout.model import Tri, Verdict
from carveout.provenance import text_sha256

from .conftest import make_pack, provision, rule

Y, N, U = Tri.YES, Tri.NO, Tri.UNKNOWN


def approved(rid="r1", **kw):
    """An approved rule with its cited hash pinned to the test corpus."""
    d = rule(rid, **kw)
    d.setdefault("status", "approved")
    d.setdefault("review", {"by": "reviewer", "at": "2026-12-01"})
    cites = d["cites"] + [c for ex in d.get("exceptions", []) for c in ex.get("cites", [])]
    d.setdefault("cited_sha256", {c: text_sha256("Some provision text.") for c in cites})
    return d


# --------------------------------------------------------------------------- rule semantics


def test_fires_yes_no_unknown():
    p = make_pack([rule()])
    r = p.rules[0]
    assert evaluate_rule(r, {"a": True, "b": True}).fires is Y
    assert evaluate_rule(r, {"a": True, "b": False}).fires is N
    assert evaluate_rule(r, {"a": False}).fires is N  # not applicable, b irrelevant
    res = evaluate_rule(r, {"a": True})
    assert res.fires is U and res.unknown_facts == ["b"]


@pytest.mark.parametrize(
    "c,fires",
    [(True, N), (False, Y), (None, U)],
)
def test_encoded_exception_yes_no_unknown(c, fires):
    p = make_pack([rule(exceptions=[{"id": "e", "status": "encoded", "when": "c"}])])
    facts = {"a": True, "b": True}
    if c is not None:
        facts["c"] = c
    res = evaluate_rule(p.rules[0], facts)
    assert res.fires is fires
    if fires is U:
        assert res.unknown_facts == ["c"] and res.marked_exceptions == []


def test_marked_exception_escalates_when_rule_would_fire():
    p = make_pack([rule(exceptions=[{"id": "m", "status": "marked", "reason": "todo"}])])
    res = evaluate_rule(p.rules[0], {"a": True, "b": True})
    assert res.fires is U and res.marked_exceptions == ["m"] and res.unknown_facts == []
    # ... but cannot create a finding where the rule would not fire anyway.
    assert evaluate_rule(p.rules[0], {"a": True, "b": False}).fires is N
    assert evaluate_rule(p.rules[0], {"a": False, "b": True}).fires is N


def test_marked_is_overridden_by_encoded_yes():
    p = make_pack(
        [
            rule(
                exceptions=[
                    {"id": "m", "status": "marked", "reason": "todo"},
                    {"id": "e", "status": "encoded", "when": "c"},
                ]
            )
        ]
    )
    assert evaluate_rule(p.rules[0], {"a": True, "b": True, "c": True}).fires is N
    res = evaluate_rule(p.rules[0], {"a": True, "b": True, "c": False})
    assert res.fires is U and res.marked_exceptions == ["m"]


def test_excluded_exception_is_ignored():
    p = make_pack([rule(exceptions=[{"id": "x", "status": "excluded", "reason": "out of scope"}])])
    res = evaluate_rule(p.rules[0], {"a": True, "b": True})
    assert res.fires is Y and res.exceptions == {"x": N}


def test_encoded_without_when_never_defeats():
    p = make_pack([rule(exceptions=[{"id": "e", "status": "encoded"}])])
    assert evaluate_rule(p.rules[0], {"a": True, "b": True}).fires is U


def test_unknown_facts_collects_applies_violated_and_exceptions():
    p = make_pack(
        [
            rule(
                applies={"any": ["a", "c"]},
                violated={"ge": ["n", 3]},
                exceptions=[{"id": "e", "status": "encoded", "when": {"eq": ["k", "x"]}}],
            )
        ]
    )
    res = evaluate_rule(p.rules[0], {})
    assert res.fires is U and res.unknown_facts == ["a", "c", "k", "n"]
    res = evaluate_rule(p.rules[0], {"a": True, "n": 5, "k": "y"})
    assert res.fires is Y and res.unknown_facts == []


# --------------------------------------------------------------------------- verdicts


def test_verdict_precedence_violation_beats_escalate():
    p = make_pack([approved("r1"), approved("r2", violated="c")])
    d = check(p, {"a": True, "b": True})  # r1 violation, r2 escalate (c unknown)
    assert d.verdict is Verdict.VIOLATION
    assert {f.rule: f.kind for f in d.findings} == {"r1": "violation", "r2": "escalate"}


def test_escalate_without_violation():
    p = make_pack([approved("r1"), approved("r2", violated="c")])
    d = check(p, {"a": True, "b": False})
    assert d.verdict is Verdict.ESCALATE
    assert d.findings[0].unknown_facts == ["c"]


def test_compliant_only_when_everything_known_and_approved():
    p = make_pack([approved("r1"), approved("r2", violated="c")])
    d = check(p, {"a": True, "b": False, "c": False})
    assert d.verdict is Verdict.COMPLIANT and d.is_compliant() and d.findings == []


def test_draft_violation_escalates_under_require_approved():
    p = make_pack([rule()])
    d = check(p, {"a": True, "b": True})
    assert d.verdict is Verdict.ESCALATE
    assert d.findings[0].kind == "violation" and d.findings[0].rule_status == "draft"
    d2 = check(p, {"a": True, "b": True}, require_approved=False)
    assert d2.verdict is Verdict.VIOLATION


def test_applicable_draft_rule_blocks_compliant():
    p = make_pack([rule()])
    d = check(p, {"a": True, "b": False})
    assert d.findings == [] and d.unapproved_rules == ["r1"]
    assert d.verdict is Verdict.ESCALATE
    assert check(p, {"a": True, "b": False}, require_approved=False).is_compliant()


def test_inapplicable_draft_rule_does_not_block():
    p = make_pack([rule(), approved("r2", applies="c", violated="b")])
    d = check(p, {"a": False, "b": False, "c": True})
    assert d.unapproved_rules == [] and d.is_compliant()


def test_reviewed_is_not_approved():
    p = make_pack([approved(status="reviewed")])
    assert check(p, {"a": True, "b": True}).verdict is Verdict.ESCALATE


def test_stale_hash_drops_approved_rule_to_draft():
    good = make_pack([approved()])
    assert effective_status(good, good.rules[0]) == "approved"
    assert check(good, {"a": True, "b": True}).verdict is Verdict.VIOLATION
    stale = make_pack([approved(cited_sha256={"t:1": "0" * 64})])
    assert effective_status(stale, stale.rules[0]) == "draft"
    d = check(stale, {"a": True, "b": True})
    assert d.verdict is Verdict.ESCALATE and d.findings[0].rule_status == "draft"
    unpinned = make_pack([approved(cited_sha256={})])
    assert effective_status(unpinned, unpinned.rules[0]) == "draft"
    changed_corpus = make_pack([approved()], provisions=[provision("t:1", "Amended text.")])
    assert effective_status(changed_corpus, changed_corpus.rules[0]) == "draft"


# --------------------------------------------------------------------------- scope


def test_scope_no_is_not_applicable_and_not_compliant():
    p = make_pack([approved()], scope="c")
    d = check(p, {"c": False, "a": True, "b": True})
    assert d.verdict is Verdict.NOT_APPLICABLE
    assert not d.is_compliant() and d.is_not_applicable()
    assert d.findings == [] and d.rule_ids_evaluated == []


def test_scope_unknown_escalates():
    p = make_pack([approved()], scope={"any": ["c", {"eq": ["k", "x"]}]})
    d = check(p, {"a": True, "b": False})
    assert d.verdict is Verdict.ESCALATE
    assert d.scope is Tri.UNKNOWN and d.scope_unknown_facts == ["c", "k"]
    assert "scope unknown" in d.reasons[0]


def test_scope_yes_evaluates_rules():
    p = make_pack([approved()], scope="c")
    d = check(p, {"c": True, "a": True, "b": False})
    assert d.is_compliant() and d.rule_ids_evaluated == ["r1"]


def test_verdict_cannot_be_read_as_bool_or_string():
    p = make_pack([approved()], scope="c")
    d = check(p, {"c": False})
    with pytest.raises(TypeError):
        bool(d.verdict)
    assert d.verdict != "compliant" and d.verdict != "not_applicable"
    assert str(d.verdict) == "not_applicable"


# --------------------------------------------------------------------------- inputs


def test_normalise_facts():
    p = make_pack([rule()])
    assert normalise_facts(p, {"a": True, "b": None, "k": "x", "n": 3}) == {
        "a": True,
        "k": "x",
        "n": 3,
    }
    nested = make_pack([], facts={"promo.x": {"type": "bool"}, "promo.y.z": {"type": "int"}})
    assert normalise_facts(nested, {"promo": {"x": True, "y": {"z": 2}}}) == {
        "promo.x": True,
        "promo.y.z": 2,
    }
    assert normalise_facts(p, None) == {}


@pytest.mark.parametrize(
    "facts",
    [
        {"seller": {"affiliate": True}, "seller.affiliate": False},
        {"seller.affiliate": False, "seller": {"affiliate": True}},
        {"seller": {"affiliate": True}, "seller.affiliate": True},
        {"seller.affiliate": None, "seller": {"affiliate": True}},
    ],
)
def test_duplicate_fact_paths(facts):
    pack = load_pack("us-rule-144")
    with pytest.raises(InputError) as exc:
        check(pack, facts)
    assert str(exc.value) == "fact 'seller.affiliate' is given more than once"


def test_duplicate_fact_paths_in_nested_mappings():
    pack = load_pack("uk-financial-promotion")
    facts = {
        "fpo": {"a12.made_only_to_recipients_outside_uk": True},
        "fpo.a12": {"made_only_to_recipients_outside_uk": False},
    }
    with pytest.raises(InputError) as exc:
        normalise_facts(pack, facts)
    assert (
        str(exc.value)
        == "fact 'fpo.a12.made_only_to_recipients_outside_uk' is given more than once"
    )


def test_equivalent_fact_paths_have_same_decision_id():
    pack = load_pack("us-rule-144")
    nested = check(pack, {"seller": {"affiliate": False}})
    dotted = check(pack, {"seller.affiliate": False})
    assert nested.decision_id == dotted.decision_id


@pytest.mark.parametrize(
    "facts",
    [
        {"zzz": True},
        {"a": "yes"},
        {"a": 1},
        {"n": "3"},
        {"n": True},
        {"n": 1.5},
        {"k": "w"},
        {1: True},
    ],
)
def test_invalid_inputs_rejected(facts):
    p = make_pack([rule()])
    with pytest.raises(InputError):
        check(p, facts)


def test_pack_with_blocking_lint_errors_refuses_to_decide():
    p = make_pack([rule(cites=["t:missing"])])
    with pytest.raises(PackInvalid) as e:
        check(p, {"a": True, "b": True})
    assert "t:missing" in str(e.value)
    assert check(p, {"a": True, "b": True}, validate=False).verdict is Verdict.ESCALATE


# --------------------------------------------------------------------------- decision records


def test_decision_id_is_content_addressed():
    p = make_pack([rule()])
    d1 = check(p, {"a": True, "b": True}, decided_at="2026-01-01T00:00:00Z")
    d2 = check(p, {"b": True, "a": True, "c": None}, decided_at="2027-06-01T00:00:00Z")
    assert d1.decision_id == d2.decision_id
    assert d1.to_record()["decision_id"] == d1.decision_id
    d3 = check(p, {"a": True, "b": False})
    assert d3.decision_id != d1.decision_id
    d4 = check(p, {"a": True, "b": True}, require_approved=False)
    assert d4.decision_id != d1.decision_id
    other = make_pack([rule(violated="c")])
    assert check(other, {"a": True, "b": True}).pack_digest != d1.pack_digest


def test_decision_record_shape():
    p = make_pack([approved()])
    rec = check(p, {"a": True, "b": True}).to_record()
    for key in (
        "pack",
        "pack_digest",
        "rule_ids_evaluated",
        "inputs",
        "verdict",
        "findings",
        "engine_version",
        "decided_at",
        "decision_id",
    ):
        assert key in rec
    f = rec["findings"][0]
    assert f["rule"] == "r1" and f["kind"] == "violation"
    assert f["cites"] == [{"id": "t:1", "sha256": text_sha256("Some provision text.")}]
    assert f["unknown_facts"] == [] and f["marked_exceptions"] == []


def test_reasons_cover_each_finding():
    p = make_pack(
        [
            rule("r1"),
            rule("r2", violated="c", exceptions=[{"id": "m", "status": "marked", "reason": "x"}]),
        ]
    )
    d = check(p, {"a": True, "b": True})
    text = "\n".join(d.reasons)
    assert "r1: violation (rule is draft, not approved)" in text
    assert "r2: escalate (unknown facts c; unencoded exceptions m)" in text


def test_unknown_fact_hints_are_advisory():
    pack = make_pack([], facts={"seller.affiliate": {"type": "bool"}})
    with pytest.raises(InputError) as exc:
        check(pack, {"seller": {"afiliate": False}})
    assert str(exc.value).endswith("(did you mean 'seller.affiliate'?)")
    with pytest.raises(InputError) as exc:
        check(pack, {"unrelated": True})
    assert str(exc.value) == "fact 'unrelated' is not declared by pack 'test'"


def test_ambiguous_fact_has_no_hint():
    pack = make_pack([], facts={f"seller.kind_{i}": {"type": "bool"} for i in (1, 2)})
    with pytest.raises(InputError) as exc:
        normalise_facts(pack, {"seller.kind_": True})
    assert "did you mean" not in str(exc.value)


def test_hint_includes_delegated_fact(uk_pack):
    with pytest.raises(InputError) as exc:
        normalise_facts(uk_pack, {"comm.subject_mater": None})
    assert "did you mean 'comm.subject_matter'?" in str(exc.value)


@pytest.mark.parametrize(("kind", "expected"), [("int", "an integer"), ("bool", "a boolean")])
def test_type_errors_state_requirement(kind, expected):
    pack = make_pack([], facts={"amount": {"type": kind}})
    with pytest.raises(InputError) as exc:
        normalise_facts(pack, {"amount": "five"})
    assert str(exc.value) == f"fact 'amount' must be {expected}; got 'five'"


@pytest.mark.parametrize("name", ["not_seller.affiliate", "seller.not_affiliate", "limit.30_days"])
def test_fact_hint_does_not_change_negation_or_threshold(name):
    pack = make_pack(
        [], facts={"seller.affiliate": {"type": "bool"}, "limit.60_days": {"type": "bool"}}
    )
    with pytest.raises(InputError) as exc:
        normalise_facts(pack, {name: False})
    assert "did you mean" not in str(exc.value)


@pytest.mark.parametrize(
    "declared, supplied",
    [
        ("transfer.allowed", "transfer.not_allowed"),
        ("transfer.not_allowed", "transfer.allowed"),
    ],
)
def test_opposite_permission_never_suggested(declared, supplied):
    pack = make_pack([], facts={declared: {"type": "bool"}})
    with pytest.raises(InputError) as exc:
        normalise_facts(pack, {supplied: True})
    assert "did you mean" not in str(exc.value)
