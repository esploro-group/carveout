"""Rank Boolean facts by observed verdict changes in bundled scenarios. CSV on stdout.

The analysis lives in `carveout.sensitivity`; this script only writes the CSV.
"""

import csv
import sys
from pathlib import Path

from carveout.dsl import load_pack
from carveout.sensitivity import COLUMNS, boolean_rows

PACKS = Path(__file__).resolve().parents[1] / "packs"


def main() -> None:
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("pack", "require_approved", "fact", *COLUMNS))
    for entry in sorted(PACKS.glob("*/pack.yaml")):
        for row in boolean_rows(load_pack(entry.parent)):
            writer.writerow((entry.parent.name, *row))


if __name__ == "__main__":
    main()
