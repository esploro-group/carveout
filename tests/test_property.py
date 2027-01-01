"""Fail-closed properties.

Replacing known facts with unknown (forgetting information) must never move a decision towards
compliant: compliant with less information implies compliant with more. Equivalently, if the full
facts give violation, escalate or not_applicable, no erasure of facts gives compliant; and a
violation never becomes compliant.
"""

import contextlib
import copy
import os
import shutil
import tempfile
from functools import cache
from pathlib import Path

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from carveout.dsl import PackError, load_pack
from carveout.engine import check, eval_condition
from carveout.model import AllOf, AnyOf, Cmp, Eq, FactRef, In, Not, Tri, Verdict
from carveout.provenance import text_sha256

from .conftest import PACKS, REPO, make_pack

BOOLS = ["a", "b", "c"]
ENUM_VALUES = ["x", "y", "z"]

leaves = st.one_of(
    st.sampled_from(BOOLS).map(FactRef),
    st.sampled_from(BOOLS).flatmap(lambda f: st.booleans().map(lambda v: Eq(f, v))),
    st.sampled_from(ENUM_VALUES).map(lambda v: Eq("k", v)),
    st.lists(st.sampled_from(ENUM_VALUES), min_size=1, max_size=3, unique=True).map(
        lambda vs: In("k", tuple(vs))
    ),
    st.tuples(st.sampled_from(["ge", "gt", "le", "lt"]), st.integers(-3, 3)).map(
        lambda t: Cmp(t[0], "n", t[1])
    ),
)
conditions = st.recursive(
    leaves,
    lambda kids: st.one_of(
        kids.map(Not),
        st.lists(kids, max_size=3).map(lambda cs: AllOf(tuple(cs))),
        st.lists(kids, max_size=3).map(lambda cs: AnyOf(tuple(cs))),
    ),
    max_leaves=8,
)
full_facts = st.fixed_dictionaries(
    {
        "a": st.booleans(),
        "b": st.booleans(),
        "c": st.booleans(),
        "k": st.sampled_from(ENUM_VALUES),
        "n": st.integers(-4, 4),
    }
)


def erase(facts, mask):
    return {k: v for (k, v), keep in zip(sorted(facts.items()), mask, strict=True) if keep}


masks = st.lists(st.booleans(), min_size=5, max_size=5)


@given(conditions, full_facts, masks)
@settings(max_examples=400)
def test_kleene_monotone_in_information(cond, facts, mask):
    """A condition that is yes/no on partial facts keeps that value on any completion."""
    partial = eval_condition(cond, erase(facts, mask))
    full = eval_condition(cond, facts)
    assert partial is Tri.UNKNOWN or partial is full


exceptions = st.lists(
    st.one_of(
        conditions.map(lambda c: {"status": "encoded", "when": c.to_raw()}),
        st.just({"status": "marked", "reason": "not yet encoded"}),
        st.just({"status": "excluded", "reason": "out of scope"}),
    ),
    max_size=2,
)
H = text_sha256("Some provision text.")
rules = st.lists(
    st.tuples(conditions, conditions, exceptions, st.booleans()),
    min_size=1,
    max_size=3,
)


def build(rule_specs, scope):
    out = []
    for i, (app, vio, exs, appr) in enumerate(rule_specs):
        r = {
            "id": f"r{i}",
            "title": "t",
            "cites": ["t:1"],
            "applies": app.to_raw(),
            "violated": vio.to_raw(),
            "exceptions": [{"id": f"e{j}", **e} for j, e in enumerate(exs)],
        }
        if appr:
            r.update(
                status="approved", review={"by": "x", "at": "2026-01-01"}, cited_sha256={"t:1": H}
            )
        out.append(r)
    return make_pack(out, scope=scope.to_raw() if scope is not None else None)


@given(rules, st.one_of(st.none(), conditions), full_facts, masks, st.booleans())
@settings(max_examples=300, deadline=None)
def test_erasing_facts_never_produces_compliant(rule_specs, scope, facts, mask, require_approved):
    pack = build(rule_specs, scope)
    full = check(pack, facts, require_approved=require_approved)
    partial = check(pack, erase(facts, mask), require_approved=require_approved)
    if partial.verdict is Verdict.COMPLIANT:
        assert full.verdict is Verdict.COMPLIANT
    if full.verdict is Verdict.VIOLATION:
        assert partial.verdict is not Verdict.COMPLIANT
    if full.verdict in (Verdict.ESCALATE, Verdict.NOT_APPLICABLE):
        assert partial.verdict is not Verdict.COMPLIANT


@given(rules, full_facts)
@settings(max_examples=150, deadline=None)
def test_marking_an_exception_never_produces_compliant(rule_specs, facts):
    """Replacing an encoded exception by a marked one (we know less) is also fail-closed."""
    pack = build(rule_specs, None)
    before = check(pack, facts, require_approved=False)
    for r in pack.rules:
        for i, ex in enumerate(r.exceptions):
            r.exceptions[i] = ex.model_copy(
                update={"status": "marked", "when": None, "reason": "r"}
            )
    pack.invalidate_caches()
    after = check(pack, facts, require_approved=False)
    if after.verdict is Verdict.COMPLIANT:
        assert before.verdict is Verdict.COMPLIANT


@cache
def _shipped():
    out = []
    for d in sorted(PACKS.iterdir()):
        if (d / "pack.yaml").is_file():
            p = load_pack(d)
            out += [(p, sc) for sc in p.scenarios]
    return out


@given(st.data())
@settings(max_examples=200, deadline=None)
def test_shipped_scenarios_fail_closed_under_erasure(data):
    pack, sc = data.draw(st.sampled_from(_shipped()))
    keys = sorted(sc.facts)
    drop = data.draw(st.sets(st.sampled_from(keys)) if keys else st.just(set()))
    ra = data.draw(st.booleans())
    full = check(pack, sc.facts, require_approved=ra)
    partial = check(pack, {k: v for k, v in sc.facts.items() if k not in drop}, require_approved=ra)
    if partial.verdict is Verdict.COMPLIANT:
        assert full.verdict is Verdict.COMPLIANT


# --------------------------------------------------------------------------- malformed packs
#
# Packs decide compliance outcomes, so a malformed pack must fail with a PackError naming the
# file, never with another exception. The test copies the shipped packs to a temporary directory,
# damages one YAML file of one pack (drops keys, puts wrong types in, adds unknown keys and
# operators, delegates to other packs, including itself, which makes delegation cycles) and loads
# that pack again.


@cache
def _pack_files():
    """{pack dir name: {relative path: parsed YAML}} for the shipped packs."""
    out = {}
    for d in sorted(PACKS.iterdir()):
        if (d / "pack.yaml").is_file():
            out[d.name] = {
                f.relative_to(d).as_posix(): yaml.safe_load(f.read_text(encoding="utf-8"))
                for f in sorted(d.rglob("*.yaml"))
                if f.parts[len(d.parts)] in ("pack.yaml", "rules", "exceptions", "scenarios")
            }
    return out


PACK_IDS = sorted(_pack_files())
junk_values = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-2, 2),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=4),
    st.just([]),
    st.just({}),
    st.just(["a", 1]),
    st.just({"zz_unknown_op": ["a", 1]}),
    st.just({"eq": ["a"]}),
    st.just({"in": ["a", "b"]}),
    st.just({"all": "a"}),
    st.just({"not": []}),
    st.just({"use": "zz-no-such-exception"}),
    st.tuples(
        st.sampled_from([*PACK_IDS, "zz-no-such-pack"]), st.sampled_from(["compliant", "x"])
    ).map(lambda t: {"pack": list(t)}),
)


def _paths(node, path=()):
    """Every path below the root of a YAML document."""
    if isinstance(node, dict):
        items = node.items()
    elif isinstance(node, list):
        items = enumerate(node)
    else:
        return
    for k, v in items:
        yield (*path, k)
        yield from _paths(v, (*path, k))


@st.composite
def damaged_pack(draw):
    # junk_values hands out the same list or dict object on every draw (st.just), and the
    # edits below change what they are given, so each drawn value is copied first.
    pack = draw(st.sampled_from(PACK_IDS))
    files = _pack_files()[pack]
    name = draw(st.sampled_from(sorted(files)))
    doc = copy.deepcopy(files[name])
    for _ in range(draw(st.integers(1, 4))):
        paths = list(_paths(doc))
        if not paths:
            doc = copy.deepcopy(draw(junk_values))
            continue
        path = draw(st.sampled_from(paths))
        parent = doc
        for k in path[:-1]:
            parent = parent[k]
        action = draw(st.sampled_from(["drop", "replace", "add_key"]))
        if action == "drop":
            del parent[path[-1]]
        elif action == "add_key" and isinstance(parent, dict):
            parent["zz_unknown_key"] = copy.deepcopy(draw(junk_values))
        else:
            parent[path[-1]] = copy.deepcopy(draw(junk_values))
    return pack, name, doc


@given(damaged_pack())
@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_damaged_pack_loads_or_raises_pack_error(damaged):
    pack, name, doc = damaged
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copytree(PACKS, root / "packs")
        # Packs find the vendored corpus by a path relative to themselves.
        os.symlink(REPO / "vendor", root / "vendor", target_is_directory=True)
        (root / "packs" / pack / name).write_text(yaml.safe_dump(doc), encoding="utf-8")
        with contextlib.suppress(PackError):
            load_pack(root / "packs" / pack)


def _write_minimal_pack(d: Path, rules: str, scenarios: str | None = None) -> None:
    (d / "rules").mkdir(parents=True)
    (d / "pack.yaml").write_text(
        yaml.safe_dump(
            {
                "pack": "p",
                "version": "0",
                "title": "t",
                "corpus": [],
                "facts": {"a": {"type": "bool"}},
            }
        ),
        encoding="utf-8",
    )
    (d / "rules" / "r.yaml").write_text(rules, encoding="utf-8")
    if scenarios is not None:
        (d / "scenarios").mkdir()
        (d / "scenarios" / "s.yaml").write_text(scenarios, encoding="utf-8")


RULE = '- {id: r, title: t, cites: ["x:1"], applies: a, violated: a}\n'


def test_scenario_with_a_non_string_name_raises_pack_error(tmp_path):
    """Found with the property test above: the error message joined a mapping name into a string."""
    _write_minimal_pack(tmp_path, RULE, "- {name: {x: 1}, facts: {a: true}}\n")
    with pytest.raises(PackError) as e:
        load_pack(tmp_path)
    assert e.value.rule_id is None


def test_deeply_nested_yaml_raises_pack_error(tmp_path):
    violated = "a"
    for _ in range(5000):
        violated = "{not: " + violated + "}"
    _write_minimal_pack(tmp_path, RULE.replace("violated: a", "violated: " + violated))
    with pytest.raises(PackError, match="nested too deeply"):
        load_pack(tmp_path)


def test_non_utf8_pack_file_raises_pack_error(tmp_path):
    _write_minimal_pack(tmp_path, RULE)
    (tmp_path / "rules" / "r.yaml").write_bytes(
        b"- {id: r, title: caf\xe9, cites: [x:1], applies: a, violated: a}\n"
    )
    with pytest.raises(PackError, match="UTF-8"):
        load_pack(tmp_path)
