"""Single-fact sensitivity of a pack's bundled scenarios.

For each scenario this confirms the expected verdict, then changes one known fact at a time and
re-checks, keeping the scenario's approval setting and every other fact:

- a Boolean is negated;
- an integer takes the values either side of each threshold the pack compares it with (T and T+1
  for ``gt`` and ``le``, T-1 and T for ``ge`` and ``lt``; the value and both neighbours for
  ``eq`` and ``in``; negatives dropped);
- an enum takes every other value the pack allows.

Coverage is the number of distinct scenarios a fact was changed in. Trials grow with the number of
thresholds and allowed values, so they are counted apart and are not coverage.

The bundled scenarios are synthetic and every rule is draft: the counts describe those examples,
not how often a wrong fact will occur. This module serves ``carveout report --sensitivity`` and
the research scripts ``scripts/boolean_sensitivity.py`` and ``scripts/value_sensitivity.py``.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any

from .engine import check
from .model import AllOf, AnyOf, Cmp, Condition, Eq, In, Not, Pack

KINDS = ("boolean", "number", "enum")
COLUMNS = ("tested", "changed", "reversal", "scope", "to_review", "from_review")
COUNTS = COLUMNS[1:]
FACT_COLUMNS = ("scenarios", "scenarios_changed", "trials", *COUNTS)
# Offsets from a threshold T of the two integers either side of each comparison.
SIDES = {"gt": (0, 1), "le": (0, 1), "ge": (-1, 0), "lt": (-1, 0)}
CAVEAT = "Synthetic scenarios, draft rules, one fact changed at a time: not error rates."

Trial = tuple[bool, str, str, str, str, str]  # mode, kind, fact, scenario, before, after


# --- thresholds -------------------------------------------------------------------------------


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

    Negative values are dropped: every integer fact here is a count, a duration or an amount.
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


def perturbations(
    pack: Pack, facts: dict, kinds: tuple[str, ...] = KINDS, limits: dict | None = None
) -> Iterator[tuple[str, str, object]]:
    """One changed fact at a time, in the order the scenario lists its facts."""
    specs = {} if kinds == ("boolean",) else pack.all_fact_specs()
    limits = probes(pack) if limits is None and "number" in kinds else (limits or {})
    for key, value in facts.items():
        if "boolean" in kinds and type(value) is bool:
            yield "boolean", key, not value
            continue
        spec = specs.get(key)
        if spec is None:
            continue
        if "number" in kinds and spec.type == "int" and type(value) is int:
            yield from (("number", key, v) for v in limits.get(key, ()) if v != value)
        elif (
            "enum" in kinds
            and spec.type == "enum"
            and isinstance(value, str)
            and value in (spec.values or ())
        ):
            yield from (("enum", key, v) for v in spec.values if v != value)


def trials(pack: Pack, kinds: tuple[str, ...] = KINDS) -> Iterator[Trial]:
    """Confirm each scenario's verdict first, then change one fact at a time.

    Raises ValueError if a scenario's verdict differs from its fixture."""
    limits = probes(pack) if "number" in kinds else {}
    for sc in pack.scenarios:
        mode = sc.require_approved
        before = check(pack, sc.facts, require_approved=mode).verdict.value
        if before != sc.expect.verdict:
            raise ValueError(f"{sc.name}: expected {sc.expect.verdict}, got {before}")
        for kind, key, value in perturbations(pack, sc.facts, kinds, limits):
            after = check(pack, {**sc.facts, key: value}, require_approved=mode).verdict.value
            yield mode, kind, key, sc.name, before, after


def tally(counts: Counter[str], before: str, after: str) -> None:
    counts["tested"] += 1
    if before == after:
        return
    counts["changed"] += 1
    if "not_applicable" in (before, after):
        counts["scope"] += 1
    elif "escalate" not in (before, after):
        counts["reversal"] += 1
    # Review transitions include those that also changed applicability.
    if before == "escalate":
        counts["from_review"] += 1
    if after == "escalate":
        counts["to_review"] += 1


def tested_facts(pack: Pack) -> set[tuple[str, str]]:
    """Numeric and enum facts this analysis can change: enums, and integers some rule compares."""
    specs, limits = pack.all_fact_specs(), probes(pack)
    return {("enum", k) for k, s in specs.items() if s.type == "enum"} | {
        ("number", k) for k in limits
    }


# --- tables for the research scripts ----------------------------------------------------------


def boolean_rows(pack: Pack) -> Iterator[tuple]:
    """Per approval mode and Boolean fact: tested, then the transition counts (see tally)."""
    groups: dict[tuple[bool, str], Counter[str]] = defaultdict(Counter)
    for mode, _kind, key, _name, before, after in trials(pack, ("boolean",)):
        tally(groups[mode, key], before, after)
    for mode, key in sorted(
        groups, key=lambda g: (not g[0], -groups[g]["reversal"], -groups[g]["changed"], g[1])
    ):
        yield mode, key, *(groups[mode, key][column] for column in COLUMNS)


def value_rows(pack: Pack) -> Iterator[tuple]:
    """Per fact and mode: distinct scenarios, scenarios with a change, then trial counts.

    A scenario that meets several values counts once under ``scenarios``. Facts no scenario
    tested in a mode appear with zeros."""
    counts: dict[tuple, Counter] = defaultdict(Counter)
    seen: dict[tuple, set[str]] = defaultdict(set)
    moved: dict[tuple, set[str]] = defaultdict(set)
    for mode, kind, key, name, before, after in trials(pack, ("number", "enum")):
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


def value_summary(pack: Pack) -> Iterator[tuple]:
    """Per mode and kind: scenarios in the mode, scenarios any fact was changed in, trials."""
    totals: dict[tuple, Counter] = defaultdict(Counter)
    seen: dict[tuple, set[str]] = defaultdict(set)
    moved: dict[tuple, set[str]] = defaultdict(set)
    for mode, kind, _key, name, before, after in trials(pack, ("number", "enum")):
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


# --- the report -------------------------------------------------------------------------------


def sensitivity_report(pack: Pack) -> dict[str, Any]:
    """Every fact's direct-reversal counts, per approval mode, for ``carveout report``.

    Each mode lists its facts, most direct reversals first (ties: more distinct scenarios with a
    reversal, then more changes, then name), and the facts nothing could be tested on. ``scenarios``
    is distinct scenarios where the fact was changed; ``scenarios_reversed`` is distinct scenarios
    where some change reversed the verdict. ``trials`` is not coverage."""
    cells: dict[tuple[bool, str], dict[str, Any]] = {}
    kinds: dict[str, str] = {}
    for mode, kind, key, name, before, after in trials(pack):
        kinds[key] = kind
        cell = cells.setdefault(
            (mode, key),
            {"tried": set(), "reversed": set(), "counts": Counter()},
        )
        cell["tried"].add(name)
        tally(cell["counts"], before, after)
        if before != after and not {"not_applicable", "escalate"} & {before, after}:
            cell["reversed"].add(name)
    size = Counter(sc.require_approved for sc in pack.scenarios)
    declared = {
        k: {"bool": "boolean", "int": "number", "enum": "enum"}[s.type]
        for k, s in pack.all_fact_specs().items()
    }
    modes: dict[str, Any] = {}
    for mode in sorted(size, reverse=True):
        rows = []
        for (m, key), c in cells.items():
            if m != mode:
                continue
            n = c["counts"]
            rows.append(
                {
                    "fact": key,
                    "kind": kinds[key],
                    "scenarios": len(c["tried"]),
                    "scenarios_reversed": len(c["reversed"]),
                    "trials": n["tested"],
                    "reversals": n["reversal"],
                    "scope": n["scope"],
                    "to_review": n["to_review"],
                    "from_review": n["from_review"],
                    "changed": n["changed"],
                }
            )
        rows.sort(
            key=lambda r: (-r["reversals"], -r["scenarios_reversed"], -r["changed"], r["fact"])
        )
        done = {r["fact"] for r in rows}
        modes["approved" if mode else "unapproved"] = {
            "require_approved": mode,
            "scenarios": size[mode],
            "facts": rows,
            "untested": sorted(k for k in declared if k not in done),
        }
    return {"caveat": CAVEAT, "modes": modes}
