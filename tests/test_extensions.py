"""Marked exceptions with `when`, shared exceptions, delegation, scope/fact handles, named
conditions and the L6 Kleene warning (SPEC sections of the same names)."""

from pathlib import Path

import pytest
import yaml

from carveout.dsl import PackError, load_pack
from carveout.engine import PackInvalid, check, evaluate_rule
from carveout.lint import lint_pack, pack_report, static_issues
from carveout.model import Tri, Verdict

from .conftest import make_pack, provision, rule

Y, N, U = Tri.YES, Tri.NO, Tri.UNKNOWN
MARKED = "Firms must do X unless the client is a professional."


def marked_corpus():
    m1 = ("m1", "unless", "unless the client is a professional")
    return [provision("t:1", MARKED, markers=[m1]), provision("t:2")]


# --------------------------------------------------------------------------- marked + when


@pytest.mark.parametrize(("c", "fires"), [(False, Y), (True, U), (None, U)])
def test_marked_with_when_is_when_and_unknown(c, fires):
    p = make_pack(
        [
            rule(
                exceptions=[
                    {
                        "id": "pro",
                        "handles": ["t:1#m1"],
                        "status": "marked",
                        "reason": "professional test not encoded",
                        "when": "c",
                    }
                ]
            )
        ],
        provisions=marked_corpus(),
    )
    facts = {"a": True, "b": True} | ({} if c is None else {"c": c})
    res = evaluate_rule(p.rules[0], facts)
    assert res.fires is fires
    if fires is U:
        assert res.marked_exceptions == ["pro"]
    if c is None:
        assert res.unknown_facts == ["c"]  # the `when` fact is named, as for encoded


def test_marked_without_when_is_unknown_even_if_the_rule_holds():
    p = make_pack(
        [
            rule(
                exceptions=[{"id": "pro", "handles": ["t:1#m1"], "status": "marked", "reason": "r"}]
            )
        ],
        provisions=marked_corpus(),
    )
    assert evaluate_rule(p.rules[0], {"a": True, "b": True, "c": False}).fires is U
    d = check(p, {"a": True, "b": True}, require_approved=False)
    assert d.verdict is Verdict.ESCALATE


# --------------------------------------------------------------------------- shared exceptions


SHARED = [{"id": "pro", "handles": ["t:1#m1"], "status": "encoded", "reason": "r", "when": "c"}]


def test_shared_exception_is_used_by_reference():
    p = make_pack(
        [rule("r1", exceptions=[{"use": "pro"}]), rule("r2", exceptions=[{"use": "pro"}])],
        provisions=marked_corpus(),
        shared_exceptions=SHARED,
    )
    assert static_issues(p) == []
    for r in p.rules:
        (ex,) = r.exceptions
        assert ex.shared == "pro" and ex.when is not None
        assert evaluate_rule(r, {"a": True, "b": True, "c": True}).fires is N
    rep = pack_report(p)
    assert set(rep["shared_exceptions"]) == {"pro"}


@pytest.mark.parametrize("bad", [{"use": "nope"}, {"use": "pro", "status": "excluded"}])
def test_shared_exception_use_errors(bad):
    with pytest.raises(PackError):
        make_pack([rule(exceptions=[bad])], provisions=marked_corpus(), shared_exceptions=SHARED)


def test_shared_exception_cannot_use_another():
    with pytest.raises(PackError):
        make_pack([rule()], shared_exceptions=[*SHARED, {"use": "pro"}])


def test_unused_shared_exception_is_a_warning():
    p = make_pack([rule(cites=["t:2"])], shared_exceptions=SHARED, provisions=marked_corpus())
    (i,) = static_issues(p)
    assert i.severity == "warning" and not i.blocking and "not used" in i.message


# --------------------------------------------------------------------------- delegation


def sub_pack():
    """Compliant iff s is false; violation if s; escalate if s unknown."""
    return make_pack(
        [rule("sub.r", applies="a", violated="s")],
        pack="sub",
        facts={"a": {"type": "bool"}, "s": {"type": "bool"}},
    )


def parent(violated, delegates="default"):
    subs = {"sub": sub_pack()} if delegates == "default" else delegates
    return make_pack(
        [rule("p.r", applies="a", violated=violated)],
        pack="parent",
        facts={"a": {"type": "bool"}, "b": {"type": "bool"}},
        delegates=subs,
    )


@pytest.mark.parametrize(("s", "atom"), [(False, Y), (True, N), (None, U)])
def test_pack_atom(s, atom):
    p = parent({"pack": ["sub", "compliant"]})
    facts = {"a": True} | ({} if s is None else {"s": s})
    d = check(p, facts, require_approved=False)
    assert (
        d.sub_decisions["sub"].verdict
        is {Y: Verdict.COMPLIANT, N: Verdict.VIOLATION, U: Verdict.ESCALATE}[atom]
    )
    expected = {Y: Verdict.VIOLATION, N: Verdict.COMPLIANT, U: Verdict.ESCALATE}[atom]
    assert d.verdict is expected


def test_escalated_sub_verdict_never_reaches_compliant_through_not():
    # "violated unless the sub-pack says violation": NOT(violation) must not be yes on escalate.
    p = parent({"not": {"pack": ["sub", "violation"]}})
    d = check(p, {"a": True}, require_approved=False)
    assert d.verdict is Verdict.ESCALATE
    (f,) = d.findings
    assert f.kind == "escalate" and f.escalated_packs == ["sub"] and f.unknown_facts == []
    rec = d.to_record()
    assert rec["sub_decisions"]["sub"]["verdict"] == "escalate"
    assert rec["sub_decisions"]["sub"]["decision_id"] == d.sub_decisions["sub"].decision_id
    assert any("delegated" in r for r in d.reasons)


def test_sub_pack_runs_with_the_same_require_approved():
    p = parent({"not": {"pack": ["sub", "compliant"]}})
    d = check(p, {"a": True, "s": False}, require_approved=True)
    assert d.sub_decisions["sub"].verdict is Verdict.ESCALATE  # draft sub rule
    assert d.verdict is Verdict.ESCALATE


def test_parent_accepts_sub_pack_facts_only():
    p = parent({"pack": ["sub", "violation"]})
    check(p, {"a": True, "s": True}, require_approved=False)  # s is the sub-pack's fact
    with pytest.raises(Exception, match="zzz"):
        check(p, {"a": True, "zzz": True}, require_approved=False)


def test_missing_delegate_is_blocking():
    p = parent({"pack": ["sub", "compliant"]}, delegates={})
    assert any("was not supplied" in i.message and i.blocking for i in static_issues(p))
    with pytest.raises(PackInvalid):
        check(p, {"a": True})


def test_escalate_target_and_conflicting_fact_types_are_reported():
    p = parent({"pack": ["sub", "escalate"]})
    (w,) = static_issues(p)
    assert w.severity == "warning" and "never yes" in w.message
    conflicting = make_pack(
        [rule("p.r", applies="a", violated={"pack": ["sub", "compliant"]})],
        pack="parent",
        facts={"a": {"type": "bool"}, "s": {"type": "int"}},
        delegates={"sub": sub_pack()},
    )
    assert any("declared differently" in i.message for i in static_issues(conflicting))


def write_pack(d: Path, pid: str, delegate: str | None) -> None:
    (d / "rules").mkdir(parents=True)
    (d / "pack.yaml").write_text(
        yaml.safe_dump(
            {
                "pack": pid,
                "version": "0",
                "title": pid,
                "corpus": [],
                "facts": {"a": {"type": "bool"}},
            }
        )
    )
    violated = {"pack": [delegate, "compliant"]} if delegate else "a"
    (d / "rules" / "r.yaml").write_text(
        yaml.safe_dump(
            [
                {
                    "id": f"{pid}.r",
                    "title": "t",
                    "cites": ["x:1"],
                    "applies": "a",
                    "violated": violated,
                }
            ]
        )
    )


def test_delegation_cycle_is_a_lint_error(tmp_path):
    write_pack(tmp_path / "pa", "pa", "pb")
    write_pack(tmp_path / "pb", "pb", "pa")
    p = load_pack(tmp_path / "pa")
    msgs = [i.message for i in lint_pack(p, scenarios=False) if i.blocking]
    assert any("delegation cycle: pa -> pb -> pa" in m for m in msgs)


def test_delegate_loaded_from_sibling_directory(tmp_path):
    write_pack(tmp_path / "pa", "pa", "pb")
    write_pack(tmp_path / "pb", "pb", None)
    p = load_pack(tmp_path / "pa")
    assert p.delegates["pb"].pack == "pb"
    d = check(p, {"a": True}, require_approved=False, validate=False)
    assert d.sub_decisions["pb"].verdict is Verdict.VIOLATION
    assert d.verdict is Verdict.COMPLIANT  # pb is not compliant, so the parent rule does not fire


# --------------------------------------------------------------------------- scope handles


def test_scope_markers_need_scope_handles():
    p = make_pack([rule(cites=["t:2"])], provisions=marked_corpus(), scope="a", scope_cites=["t:1"])
    (i,) = static_issues(p)
    assert i.code == "L1" and "t:1#m1" in i.message and "scope" in i.message
    sh = {"id": "pro", "handles": ["t:1#m1"], "status": "excluded", "reason": "r"}
    p = make_pack(
        [rule(cites=["t:2"])],
        provisions=marked_corpus(),
        scope="a",
        scope_cites=["t:1"],
        scope_handles=[sh],
    )
    assert static_issues(p) == []
    scope_rows = [m for m in pack_report(p)["markers"] if m["rule"] == "(scope)"]
    assert scope_rows and scope_rows[0]["handled_by"] == "scope:pro"


def test_scope_handles_resolve_and_need_reasons():
    sh = {"id": "pro", "handles": ["t:1#nope"], "status": "encoded", "reason": " "}
    p = make_pack(
        [rule(cites=["t:2"])],
        provisions=marked_corpus(),
        scope="a",
        scope_cites=["t:2"],
        scope_handles=[sh],
    )
    assert sorted(i.code for i in static_issues(p)) == ["L2", "L4"]


# --------------------------------------------------------------------------- fact handles


def fact_pack(rules, **b):
    facts = {
        "a": {"type": "bool"},
        "c": {"type": "bool"},
        "b": {"type": "bool", "doc": "b, other than for professionals", **b},
    }
    return make_pack(rules, facts=facts, provisions=marked_corpus())


def test_fact_definition_handles_markers_for_rules_that_use_it():
    p = fact_pack([rule()], cites=["t:1"], handles=["t:1#m1"])
    assert static_issues(p) == []
    rows = pack_report(p)["markers"]
    assert rows[0]["handled_by"] == "fact:b" and rows[0]["status"] == "definitional"
    # A rule citing t:1 that does not use b still has to handle the marker.
    p = fact_pack([rule(violated="c")], cites=["t:1"], handles=["t:1#m1"])
    assert [i.code for i in static_issues(p)] == ["L1"]


def test_fact_handles_must_be_in_cited_provisions_and_documented():
    p = fact_pack([rule(cites=["t:2"])], handles=["t:1#m1"])
    assert [i.code for i in static_issues(p)] == ["L2"]
    p = make_pack(
        [rule(cites=["t:2"])],
        provisions=marked_corpus(),
        facts={
            "a": {"type": "bool"},
            "b": {"type": "bool", "cites": ["t:1"], "handles": ["t:1#m1"]},
        },
    )
    assert [i.code for i in static_issues(p)] == ["L4"]


# --------------------------------------------------------------------------- named conditions


def test_named_conditions_expand():
    p = make_pack(
        [rule(applies={"ref": "both"}, violated={"not": {"ref": "either"}})],
        conditions={"both": {"all": ["a", {"ref": "either"}]}, "either": {"any": ["b", "c"]}},
    )
    r = p.rules[0]
    assert evaluate_rule(r, {"a": True, "b": True}).applies is Y
    assert evaluate_rule(r, {"a": True, "b": False, "c": False}).fires is N
    assert "ref" not in str(r.to_raw())  # rules carry the expanded condition


@pytest.mark.parametrize(
    "defs", [{"x": {"ref": "y"}, "y": {"not": {"ref": "x"}}}, {"x": {"ref": "nope"}}]
)
def test_named_condition_cycles_and_unknown_names(defs):
    with pytest.raises(PackError):
        make_pack([rule(applies={"ref": "x"})], conditions=defs)


# --------------------------------------------------------------------------- L6


def test_l6_two_valued_tautology_warns():
    p = make_pack([rule(violated={"any": ["b", {"not": "b"}]})])
    (i,) = static_issues(p)
    assert i.code == "L6" and i.severity == "warning" and not i.blocking
    assert lint_pack(p) == [i]


def test_l6_quiet_for_ordinary_conditions():
    assert static_issues(make_pack([rule(violated={"all": ["b", "c"]})])) == []


@pytest.mark.parametrize(
    ("violated", "message"),
    [
        ({"all": ["b", "n"]}, "only bool facts can be used bare"),
        ({"any": [{"ge": ["k", 3]}, "b"]}, "ge needs an int fact"),
    ],
)
def test_l6_skips_ill_typed_conditions(violated, message):
    issues = static_issues(make_pack([rule(violated=violated)]))
    assert any(i.code == "L2" and i.blocking and message in i.message for i in issues)
    assert all(i.code != "L6" for i in issues)
