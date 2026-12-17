from collections import Counter
from types import SimpleNamespace

import pytest
from scripts import value_sensitivity as script

from carveout import sensitivity as vs
from carveout.dsl import pack_from_data

VALUES = ("number", "enum")
HEADER = {
    "pack": "t",
    "version": "1",
    "title": "t",
    "facts": {
        "ok": {"type": "bool"},
        "kind": {"type": "enum", "values": ["a", "b", "c"]},
        "gt": {"type": "int"},
        "ge": {"type": "int"},
        "le": {"type": "int"},
        "lt": {"type": "int"},
        "both": {"type": "int"},
        "equal": {"type": "int"},
        "unused": {"type": "int"},
        "low": {"type": "int"},
    },
    "scope": {"gt": ["gt", 10]},
}


def rule(applies, violated, exceptions=()):
    return {
        "id": "r",
        "title": "r",
        "cites": ["x"],
        "applies": applies,
        "violated": violated,
        "exceptions": list(exceptions),
    }


def make(rules, scenarios=()):
    return pack_from_data(HEADER, rules, scenarios)


def test_probes_land_on_both_sides_of_each_comparison():
    pack = make(
        [
            rule(
                {"all": [{"ge": ["ge", 12]}, {"le": ["le", 5]}, {"lt": ["lt", 6]}]},
                {"all": [{"gt": ["both", 3]}, {"lt": ["both", 8]}]},
            )
        ]
    )
    assert vs.probes(pack) == {
        "gt": [10, 11],
        "ge": [11, 12],
        "le": [5, 6],
        "lt": [5, 6],
        "both": [3, 4, 7, 8],
    }


def test_probes_cover_exceptions_equality_and_drop_negatives():
    pack = make(
        [
            rule(
                {"eq": ["equal", 0]},
                {"in": ["equal", [4, 9]]},
                [{"id": "e", "status": "encoded", "when": {"gt": ["low", 0]}}],
            )
        ]
    )
    found = vs.probes(pack)
    assert found["equal"] == [0, 1, 3, 4, 5, 8, 9, 10]
    assert found["low"] == [0, 1]
    assert "unused" not in found and "ok" not in found and "kind" not in found


def test_perturbations_change_one_known_fact_and_keep_types():
    pack = make([rule({"gt": ["gt", 10]}, "ok")])
    facts = {"ok": True, "kind": "b", "gt": 10, "unused": 7, "missing": None}
    got = sorted(vs.perturbations(pack, facts, VALUES), key=str)
    assert got == [("enum", "kind", "a"), ("enum", "kind", "c"), ("number", "gt", 11)]
    assert facts == {"ok": True, "kind": "b", "gt": 10, "unused": 7, "missing": None}


def test_perturbations_skip_the_current_value_and_unknown_or_bool_inputs():
    pack = make([rule({"gt": ["gt", 10]}, "ok")])
    assert list(vs.perturbations(pack, {"gt": 11}, VALUES)) == [("number", "gt", 10)]
    assert list(vs.perturbations(pack, {"gt": True}, VALUES)) == []
    assert list(vs.perturbations(pack, {"kind": "z"}, VALUES)) == []
    assert list(vs.perturbations(pack, {"gt": None, "kind": None}, VALUES)) == []


@pytest.fixture
def stub(monkeypatch):
    def run(scenarios, answer):
        pack = make([rule({"gt": ["gt", 10]}, "ok")])
        pack.scenarios = [
            SimpleNamespace(
                name=name,
                facts=facts,
                require_approved=mode,
                expect=SimpleNamespace(verdict=verdict),
            )
            for name, facts, mode, verdict in scenarios
        ]
        calls = []

        def check(_pack, facts, require_approved):
            calls.append(dict(facts))
            return SimpleNamespace(verdict=SimpleNamespace(value=answer(facts)))

        monkeypatch.setattr(vs, "check", check)
        return pack, calls

    return run


def test_coverage_counts_scenarios_once_however_many_values_are_tried(stub):
    def answer(facts):
        return "violation" if facts.get("gt") == 11 or facts.get("kind") == "c" else "compliant"

    pack, _ = stub(
        [
            ("s1", {"gt": 10, "kind": "a"}, False, "compliant"),
            ("s2", {"gt": 10}, False, "compliant"),
            ("s3", {"gt": 10}, True, "compliant"),
        ],
        answer,
    )
    got = {(r[0], r[1], r[2]): r[3:] for r in vs.value_rows(pack)}
    # fields: scenarios, scenarios_changed, trials, changed, reversal, scope, to_review, from_review
    assert got[False, "number", "gt"] == (2, 2, 2, 2, 2, 0, 0, 0)
    assert got[False, "enum", "kind"] == (1, 1, 2, 1, 1, 0, 0, 0)
    assert got[True, "number", "gt"] == (1, 1, 1, 1, 1, 0, 0, 0)
    assert got[True, "enum", "kind"] == (0, 0, 0, 0, 0, 0, 0, 0)
    assert pack.scenarios[0].facts == {"gt": 10, "kind": "a"}


def test_each_trial_differs_from_its_scenario_in_exactly_one_fact(stub):
    pack, calls = stub(
        [("s1", {"gt": 10, "kind": "a", "ok": True}, True, "compliant")], lambda f: "compliant"
    )
    list(vs.value_rows(pack))
    base = {"gt": 10, "kind": "a", "ok": True}
    original = [c for c in calls if c == base]
    assert len(original) == 1  # the verdict check
    for call in calls:
        if call != base:
            assert sum(call[k] != base[k] for k in base) == 1


def test_summary_counts_distinct_scenarios_per_mode_and_kind(stub):
    pack, _ = stub(
        [
            ("s1", {"gt": 10, "kind": "a"}, False, "compliant"),
            ("s2", {"kind": "b"}, False, "compliant"),
            ("s3", {"gt": 10}, True, "compliant"),
        ],
        lambda f: "compliant",
    )
    got = {(r[0], r[1]): r[2:5] for r in vs.value_summary(pack)}
    # fields: scenarios in the mode, scenarios tried, scenarios changed
    assert got[False, "number"] == (2, 1, 0)
    assert got[False, "enum"] == (2, 2, 0)
    assert got[True, "number"] == (1, 1, 0)
    assert got[True, "enum"] == (1, 0, 0)


def test_stops_when_an_original_verdict_differs_from_the_fixture(stub):
    pack, _ = stub([("s1", {"gt": 10}, True, "violation")], lambda f: "compliant")
    with pytest.raises(ValueError, match="s1: expected violation, got compliant"):
        list(vs.value_rows(pack))


def test_untested_facts_appear_with_zeros(stub):
    pack, _ = stub([("s1", {"ok": True}, True, "compliant")], lambda f: "compliant")
    got = {(r[0], r[1], r[2]): r[3:] for r in vs.value_rows(pack)}
    assert got[True, "number", "gt"] == (0,) * 8


def test_transition_counts_reuse_the_boolean_rules():
    counts = Counter()
    vs.tally(counts, "escalate", "not_applicable")
    assert counts == Counter(["tested", "changed", "scope", "from_review"])


def test_every_bundled_pack_probe_is_a_non_negative_neighbour_of_a_threshold():
    from carveout.dsl import load_pack

    for entry in sorted(script.PACKS.glob("*/pack.yaml")):
        pack = load_pack(entry.parent)
        thresholds: dict[str, set[int]] = {}
        for root in vs.conditions(pack):
            for leaf in vs.leaves(root):
                if hasattr(leaf, "op"):
                    thresholds.setdefault(leaf.fact, set()).add(leaf.value)
        for fact, values in vs.probes(pack).items():
            assert values == sorted(set(values)) and min(values) >= 0
            for v in values:
                assert any(abs(v - t) <= 1 for t in thresholds.get(fact, {v}))


def test_csv_output_for_a_bundled_pack(tmp_path, monkeypatch, capsys):
    (tmp_path / "us-rule-144").symlink_to(script.PACKS / "us-rule-144")
    monkeypatch.setattr(script, "PACKS", tmp_path)
    script.main([])
    first = capsys.readouterr().out.splitlines()
    script.main([])
    assert capsys.readouterr().out.splitlines() == first
    assert first[0] == (
        "pack,require_approved,kind,fact,scenarios,scenarios_changed,trials,"
        "changed,reversal,scope,to_review,from_review"
    )
    cells = [line.split(",") for line in first[1:]]
    assert {c[0] for c in cells} == {"us-rule-144"}
    assert {c[2] for c in cells} == {"number", "enum"}
    holding = next(c for c in cells if c[1] == "False" and c[3] == "holding.full_months_elapsed")
    assert int(holding[8]) > 0  # a reversal either side of the 6 and 12 month thresholds
    script.main(["--summary"])
    summary = capsys.readouterr().out.splitlines()
    assert summary[0].split(",")[3] == "mode_scenarios"
    assert len(summary) == 5  # header, then two modes by two kinds
