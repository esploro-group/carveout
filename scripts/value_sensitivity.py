"""Rank numeric and enum facts by observed verdict changes in bundled scenarios.

CSV on stdout, one row per pack, approval mode, kind and fact. `--summary` prints one row per
pack, mode and kind instead, with distinct scenario counts. The analysis lives in
`carveout.sensitivity`; this script only writes the CSV.
"""

import csv
import sys
from pathlib import Path

from carveout.dsl import load_pack
from carveout.sensitivity import FACT_COLUMNS, value_rows, value_summary

PACKS = Path(__file__).resolve().parents[1] / "packs"


def main(argv: list[str]) -> None:
    by_pack = "--summary" in argv
    writer = csv.writer(sys.stdout, lineterminator="\n")
    head = ("mode_scenarios", *FACT_COLUMNS) if by_pack else ("fact", *FACT_COLUMNS)
    writer.writerow(("pack", "require_approved", "kind", *head))
    for entry in sorted(PACKS.glob("*/pack.yaml")):
        pack = load_pack(entry.parent)
        for row in value_summary(pack) if by_pack else value_rows(pack):
            mode, kind, *rest = row
            writer.writerow((entry.parent.name, mode, kind, *rest))


if __name__ == "__main__":
    main(sys.argv[1:])
