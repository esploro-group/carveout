"""Pack loading, condition typing, reference evaluator goldens (no Lean needed)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from carveout.lean import packio, reference
from carveout.lean.export import export_pack, lean_name

FIXTURES = Path(__file__).parent / "fixtures"
PACKS = ["synthetic", "uk-crypto-promotions", "no-approval"]


def write_pack(tmp: Path, rules: list[dict], facts: dict | None = None, **head) -> Path:
    (tmp / "rules").mkdir(parents=True, exist_ok=True)
    head = {
        "pack": "t",
        "facts": facts
        or {
            "a": {"type": "bool"},
            "k": {"type": "enum", "values": ["p", "q"]},
            "n": {"type": "int"},
        },
        **head,
    }
    (tmp / "pack.yaml").write_text(yaml.safe_dump(head))
    (tmp / "rules" / "r.yaml").write_text(yaml.safe_dump(rules))
    return tmp


@pytest.mark.parametrize("name", PACKS)
def test_fixture_packs_load(name):
    p = packio.load_pack(FIXTURES / name)
    assert p.rules and not packio.structural_errors(p)
    assert len({r.id for r in p.rules}) == len(p.rules)


def test_synthetic_exercises_every_form():
    p = packio.load_pack(FIXTURES / "synthetic")
    seen: set[str] = set()

    def walk(c):
        seen.add(type(c).__name__)
        if isinstance(c, packio.CCmp):
            seen.add("cmp:" + c.op)
        for x in getattr(c, "cs", ()):
            walk(x)
        if isinstance(c, packio.CNot):
            walk(c.c)

    walk(p.scope)
    for r in p.rules:
        walk(r.applies)
        walk(r.violated)
        for e in r.exceptions:
            if e.when is not None:
                walk(e.when)
    assert {"CBool", "CEnumIn", "CIntIn", "CNot", "CAll", "CAny"} <= seen
    assert {"cmp:ge", "cmp:gt", "cmp:le", "cmp:lt"} <= seen
    assert {e.status for r in p.rules for e in r.exceptions} == {"encoded", "marked", "excluded"}
    assert {r.status for r in p.rules} == {"draft", "reviewed", "approved"}


@pytest.mark.parametrize(
    "cond, msg",
    [
        ("nope", "undeclared fact"),
        ("k", "not bool"),
        ({"eq": ["k", "r"]}, "not one of"),
        ({"eq": ["k", True]}, "YAML boolean"),
        ({"ge": ["a", 1]}, "comparisons need an int"),
        ({"eq": ["n", True]}, "not an integer"),
        ({"lt": ["n", 1.5]}, "not an integer"),
        ({"all": "a"}, "expects a list"),
        ({"xor": ["a", "a"]}, "unknown condition operator"),
        ({"not": "a", "all": []}, "one-key mapping"),
    ],
)
def test_condition_type_errors(tmp_path, cond, msg):
    write_pack(tmp_path, [{"id": "r", "cites": ["x"], "violated": cond}])
    with pytest.raises(packio.PackError, match=msg):
        packio.load_pack(tmp_path)


def test_structural_errors_block_export(tmp_path):
    write_pack(
        tmp_path,
        [
            {
                "id": "r",
                "cites": [],
                "violated": "a",
                "exceptions": [{"id": "e", "status": "marked"}],
            }
        ],
    )
    p = packio.load_pack(tmp_path)
    errs = packio.structural_errors(p)
    assert any("cites nothing" in e for e in errs) and any("reason" in e for e in errs)
    with pytest.raises(packio.PackError, match="structural"):
        export_pack(tmp_path, tmp_path / "out")


def test_duplicate_rule_ids(tmp_path):
    write_pack(tmp_path, [{"id": "r", "cites": ["x"], "violated": "a"}] * 2)
    with pytest.raises(packio.PackError, match="duplicate rule id"):
        packio.load_pack(tmp_path)


def test_load_pack_and_digest_ignore_yml_files(tmp_path):
    write_pack(
        tmp_path,
        [{"id": "r", "cites": ["x"], "violated": "a", "exceptions": [{"use": "e"}]}],
    )
    (tmp_path / "exceptions").mkdir(exist_ok=True)
    (tmp_path / "exceptions" / "e.yaml").write_text(
        yaml.safe_dump([{"id": "e", "status": "marked", "reason": "valid"}])
    )
    digest_before = packio.pack_digest(tmp_path)

    (tmp_path / "rules" / "extra.yml").write_text(
        yaml.safe_dump([{"id": "s", "cites": ["x"], "violated": "a"}])
    )
    (tmp_path / "exceptions" / "extra.yml").write_text(
        yaml.safe_dump([{"id": "e", "status": "marked", "reason": "ignored"}])
    )

    loaded = packio.load_pack(tmp_path)
    ref = reference.RefPack(tmp_path)
    assert [r.id for r in loaded.rules] == ["r"]
    assert loaded.rules[0].exceptions[0].reason == "valid"
    assert [r["id"] for r in ref.rules] == ["r"]
    assert ref.rules[0]["exceptions"][0]["reason"] == "valid"
    assert not any(p.suffix == ".yml" for p in packio.pack_files(tmp_path))
    assert not any(p.suffix == ".yml" for p in packio.exception_files(tmp_path))
    assert packio.pack_digest(tmp_path) == digest_before


def test_lean_name_quoting():
    assert lean_name("retail") == "retail"
    assert lean_name("promo.targets_gb") == "«promo.targets_gb»"
    assert lean_name("end") == "«end»"
    assert lean_name("yes") == "yes" and lean_name("true") == "«true»"


def scenarios(name: str) -> list[dict]:
    out = []
    for f in sorted((FIXTURES / name / "scenarios").glob("*.yaml")):
        out += yaml.safe_load(f.read_text())
    return out


@pytest.mark.parametrize("name", ["synthetic", "uk-crypto-promotions"])
def test_reference_matches_scenario_goldens(name):
    pdir = FIXTURES / name
    for s in scenarios(name):
        got = reference.decide(pdir, s["facts"], s.get("require_approved"))
        assert got["verdict"] == s["expect"]["verdict"], s["name"]
        assert {f["rule"]: f["kind"] for f in got["findings"]} == s["expect"]["findings"], s["name"]


def test_reference_semantics_spot_checks():
    pdir = FIXTURES / "no-approval"
    ref = reference.RefPack(pdir)
    # no scope -> always in scope; empty input: draft rule x∧¬y unknown -> escalate
    assert ref.decide({})["verdict"] == "escalate"
    # require_approved (default): the draft and reviewed rules block compliant when they may apply
    d = ref.decide({"x": True, "y": False, "level": "low", "n": 0})
    assert d["verdict"] == "escalate" and d["unapproved_rules"] == ["na.draft"]
    # ... but `applies = no` does not block
    d = ref.decide({"x": False, "y": False, "level": "low", "n": 0})
    assert d == {"verdict": "compliant", "findings": [], "unapproved_rules": []}
    # without require_approved, a draft rule's definite finding is a violation
    assert (
        ref.decide({"x": True, "y": False, "level": "low", "n": 0}, False)["verdict"] == "violation"
    )
    # marked exception: the approved rule can only escalate
    d = ref.decide({"x": True, "y": True, "level": "low", "n": -5}, False)
    assert d == {
        "verdict": "escalate",
        "findings": [{"rule": "na.approved", "kind": "escalate"}],
        "unapproved_rules": [],
    }
    # nested input is flattened; null is unknown
    assert ref.decide({"x": None}) == ref.decide({})
    with pytest.raises(ValueError):
        ref.decide({"level": "nope"})
    with pytest.raises(KeyError):
        ref.decide({"undeclared": 1})


def test_lits_conflict_mirror():
    p = packio.load_pack(FIXTURES / "uk-crypto-promotions")
    by_id = {r.id: packio.rule_yes_lits(r) for r in p.rules}
    assert packio.lits_conflict(
        by_id["uk.cobs.4.12B.appropriateness_missing"],
        by_id["uk.cobs.4.12B.appropriateness_failed"],
    )
    assert not packio.lits_conflict(
        by_id["uk.cobs.4.12B.appropriateness_missing"], by_id["uk.cobs.4.12A.22R.incentive_ban"]
    )
