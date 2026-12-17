"""Rank numeric and enum facts by observed verdict changes in bundled scenarios.

CSV on stdout, one row per pack, approval mode, kind and fact. `--summary` prints one row per
pack, mode and kind instead, with distinct scenario counts.
"""

import csv
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator

from scripts.boolean_sensitivity import COLUMNS, PACKS, tally

from carveout.dsl import load_pack
from carveout.engine import check
from carveout.model import AllOf, AnyOf, Cmp, Condition, Eq, In, Not, Pack

COUNTS = COLUMNS[1:]  # changed, reversal, scope, to_review, from_review; "tested" becomes trials
FACT_COLUMNS = ("scenarios", "scenarios_changed", "trials", *COUNTS)
Trial = tuple[bool, str, str, str, str, str]  # mode, kind, fact, scenario, before, after
# Offsets from the threshold T of the two integers either side of each comparison: x > T and
# x <= T split between T and T+1, x >= T and x < T between T-1 and T.
SIDES = {"gt": (0, 1), "le": (0, 1), "ge": (-1, 0), "lt": (-1, 0)}


def conditions(pack: Pack, seen: set[int] | None = None) -> Iterator[Condition]:
    """Every condition that can decide a verdict, in the pack and in the packs it delegates to."""
    seen = set() if seen is None else seen
    if id(pack) in seen:
        return
    seen.add(id(pack))
    if pack.scope is not None:
        yield pack.scope
    for rule in pack.rules:
        yield rule.applies
        yield rule.violated
        yield from (e.when for e in rule.exceptions if e.when is not None)
    for sub in pack.delegates.values():
        if sub is not None:
            yield from conditions(sub, seen)


def leaves(cond: Condition) -> Iterator[Condition]:
    if isinstance(cond, (AllOf, AnyOf)):
        for part in cond.conds:
            yield from leaves(part)
    elif isinstance(cond, Not):
        yield from leaves(cond.cond)
    else:
        yield cond


def probes(pack: Pack) -> dict[str, list[int]]:
    """Integers on either side of each threshold the pack compares an integer fact with.

    For gt and le the two neighbours are T and T+1, for ge and lt they are T-1 and T, so each
    test value lands on one side of the comparison and the next one on the other. An equality or
    a set of integers adds the value and both neighbours. Negative values are dropped: every
    integer fact here is a count, a duration or an amount, and a negative one is not a case a
    caller can sensibly supply.
    """
    ints = {k for k, s in pack.all_fact_specs().items() if s.type == "int"}
    found: dict[str, set[int]] = defaultdict(set)
    for root in conditions(pack):
        for leaf in leaves(root):
            if isinstance(leaf, Cmp):
                found[leaf.fact] |= {leaf.value + side for side in SIDES[leaf.op]}
            elif isinstance(leaf, (Eq, In)) and leaf.fact in ints:
                for v in (leaf.value,) if isinstance(leaf, Eq) else leaf.values:
                    if isinstance(v, int) and not isinstance(v, bool):
                        found[leaf.fact] |= {v - 1, v, v + 1}
    return {k: sorted(x for x in v if x >= 0) for k, v in found.items() if k in ints}


def perturbations(pack: Pack, facts: dict) -> Iterator[tuple[str, str, object]]:
    """One changed fact at a time: boundary integers, then every other allowed enum value."""
    specs, limits = pack.all_fact_specs(), probes(pack)
    for key, value in facts.items():
        spec = specs.get(key)
        if spec is None:
            continue
        if spec.type == "int" and type(value) is int:
            yield from (("number", key, v) for v in limits.get(key, ()) if v != value)
        elif spec.type == "enum" and isinstance(value, str) and value in (spec.values or ()):
            yield from (("enum", key, v) for v in spec.values if v != value)


def trials(pack: Pack) -> Iterator[Trial]:
    """Confirm each scenario's verdict first, then change one number or enum at a time."""
    for sc in pack.scenarios:
        mode = sc.require_approved
        before = check(pack, sc.facts, require_approved=mode).verdict.value
        if before != sc.expect.verdict:
            raise ValueError(f"{sc.name}: expected {sc.expect.verdict}, got {before}")
        for kind, key, value in perturbations(pack, sc.facts):
            after = check(pack, {**sc.facts, key: value}, require_approved=mode).verdict.value
            yield mode, kind, key, sc.name, before, after


def tested_facts(pack: Pack) -> set[tuple[str, str]]:
    """Facts this analysis can change: enums, and integers some condition compares."""
    specs, limits = pack.all_fact_specs(), probes(pack)
    return {("enum", k) for k, s in specs.items() if s.type == "enum"} | {
        ("number", k) for k in limits
    }


def rows(pack: Pack) -> Iterator[tuple]:
    """Per fact and mode: distinct scenarios, scenarios with a change, then trial counts.

    A scenario that meets several probe values counts once under `scenarios`, so trying more
    values never raises coverage. Facts no scenario tested in a mode appear with zeros."""
    counts: dict[tuple, Counter] = defaultdict(Counter)
    seen: dict[tuple, set[str]] = defaultdict(set)
    moved: dict[tuple, set[str]] = defaultdict(set)
    for mode, kind, key, name, before, after in trials(pack):
        group = (mode, kind, key)
        seen[group].add(name)
        tally(counts[group], before, after)
        if before != after:
            moved[group].add(name)
    modes = {sc.require_approved for sc in pack.scenarios}
    for kind, key in tested_facts(pack):
        for mode in modes:
            counts[mode, kind, key]
    for mode, kind, key in sorted(
        counts,
        key=lambda g: (not g[0], g[1], -counts[g]["reversal"], -counts[g]["changed"], g[2]),
    ):
        group, c = (mode, kind, key), counts[mode, kind, key]
        yield (
            mode,
            kind,
            key,
            len(seen[group]),
            len(moved[group]),
            c["tested"],
            *(c[name] for name in COUNTS),
        )


def summary(pack: Pack) -> Iterator[tuple]:
    """Per mode and kind: scenarios in the mode, scenarios any fact was changed in, trials."""
    totals: dict[tuple, Counter] = defaultdict(Counter)
    seen: dict[tuple, set[str]] = defaultdict(set)
    moved: dict[tuple, set[str]] = defaultdict(set)
    for mode, kind, _key, name, before, after in trials(pack):
        group = (mode, kind)
        seen[group].add(name)
        tally(totals[group], before, after)
        if before != after:
            moved[group].add(name)
    size = Counter(sc.require_approved for sc in pack.scenarios)
    for mode in sorted(size, reverse=True):
        for kind in ("number", "enum"):
            group, c = (mode, kind), totals[mode, kind]
            yield (
                mode,
                kind,
                size[mode],
                len(seen[group]),
                len(moved[group]),
                c["tested"],
                *(c[name] for name in COUNTS),
            )


def main(argv: list[str]) -> None:
    by_pack = "--summary" in argv
    writer = csv.writer(sys.stdout, lineterminator="\n")
    head = ("mode_scenarios", *FACT_COLUMNS) if by_pack else ("fact", *FACT_COLUMNS)
    writer.writerow(("pack", "require_approved", "kind", *head))
    for entry in sorted(PACKS.glob("*/pack.yaml")):
        pack = load_pack(entry.parent)
        for row in summary(pack) if by_pack else rows(pack):
            mode, kind, *rest = row
            writer.writerow((entry.parent.name, mode, kind, *rest))


if __name__ == "__main__":
    main(sys.argv[1:])
