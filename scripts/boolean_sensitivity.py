"""Rank Boolean facts by observed verdict changes in bundled scenarios. CSV on stdout."""

import csv
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

from carveout.dsl import load_pack
from carveout.engine import check
from carveout.model import Pack

PACKS = Path(__file__).resolve().parents[1] / "packs"
COLUMNS = ("tested", "changed", "reversal", "scope", "to_review", "from_review")


def transitions(pack: Pack) -> Iterator[tuple[bool, str, str, str]]:
    """Change one known Boolean at a time, preserving each scenario's approval setting."""
    for sc in pack.scenarios:
        mode = sc.require_approved
        before = check(pack, sc.facts, require_approved=mode).verdict.value
        if before != sc.expect.verdict:
            raise ValueError(f"{sc.name}: expected {sc.expect.verdict}, got {before}")
        for key, value in sc.facts.items():
            if type(value) is bool:
                facts = {**sc.facts, key: not value}
                after = check(pack, facts, require_approved=mode).verdict.value
                yield mode, key, before, after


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


def rows(pack: Pack) -> Iterator[tuple]:
    groups: dict[tuple[bool, str], Counter[str]] = defaultdict(Counter)
    for mode, key, before, after in transitions(pack):
        tally(groups[mode, key], before, after)
    for mode, key in sorted(
        groups, key=lambda g: (not g[0], -groups[g]["reversal"], -groups[g]["changed"], g[1])
    ):
        yield mode, key, *(groups[mode, key][column] for column in COLUMNS)


def main() -> None:
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("pack", "require_approved", "fact", *COLUMNS))
    for entry in sorted(PACKS.glob("*/pack.yaml")):
        for row in rows(load_pack(entry.parent)):
            writer.writerow((entry.parent.name, *row))


if __name__ == "__main__":
    main()
