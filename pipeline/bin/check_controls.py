#!/usr/bin/env python3
"""Step 12: check the controls.

    check_controls.py genus_counts.tsv sample_assigned.tsv samplesheet.csv mock_expected_genera.txt controls.tsv

Mocks (groups mock_even and mock_staggered): every genus they hold, and every expected genus they
lack (with 0 reads), each marked by whether the mock should hold it.
Blanks (group negative_control): every genus they hold; expected_in_mock is left empty.
Every control also gets one "unassigned" row with its reads that matched no genus, so a control
whose reads are all unassigned (or that has no reads at all) still appears, with its read count.

mock_expected_genera.txt holds one expected genus per line, in SILVA's names. A line may also give
other names for the same genus, separated by "|", should a reference ever use another name: a genus
matching any of them counts as that expected genus. The first name is used when the mock lacks it.

controls.tsv  sample_id, genus, reads, expected_in_mock
"""
import sys

import pandas as pd

MOCKS, BLANKS = {"mock_even", "mock_staggered"}, {"negative_control"}
UNASSIGNED = "unassigned"


def read_expected(path):
    expected = []
    with open(path) as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                expected.append([name.strip() for name in line.split("|") if name.strip()])
    return expected


def main(counts_in, assigned_in, samplesheet, expected_list, controls_out):
    counts = pd.read_csv(counts_in, sep="\t", dtype={"sample_id": str, "genus": str})
    assigned = pd.read_csv(assigned_in, sep="\t", dtype={"sample_id": str}).set_index("sample_id")
    groups = pd.read_csv(samplesheet, dtype=str).set_index("sample_id")["group"]
    expected = read_expected(expected_list)
    alias = {name: names[0] for names in expected for name in names}

    rows = []
    for sample in sorted(s for s, g in groups.items() if g in MOCKS | BLANKS):
        held = counts[counts["sample_id"] == sample].set_index("genus")["reads"]
        total = int(assigned["reads"].get(sample, 0))
        unassigned = total - int(assigned["assigned"].get(sample, 0))
        if groups[sample] in MOCKS:
            found = set()
            for genus, n in held.sort_values(ascending=False).items():
                if genus in alias and n > 0:
                    found.add(alias[genus])
                rows.append((sample, genus, int(n), "yes" if genus in alias else "no"))
            for names in expected:
                if not any(name in held.index for name in names):
                    rows.append((sample, names[0], 0, "yes"))
            print(f"check_controls: {sample} holds {len(found)} of the {len(expected)} expected genera")
        else:
            for genus, n in held.sort_values(ascending=False).items():
                rows.append((sample, genus, int(n), ""))
            top = ", ".join(held.sort_values(ascending=False).index[:3])
            print(f"check_controls: {sample} (blank) holds {total} reads, {unassigned} unassigned,"
                  f" mostly {top or 'none assigned'}")
        rows.append((sample, UNASSIGNED, unassigned, ""))

    pd.DataFrame(rows, columns=["sample_id", "genus", "reads", "expected_in_mock"]).to_csv(
        controls_out, sep="\t", index=False)


if __name__ == "__main__":
    if len(sys.argv) != 6:
        sys.exit(__doc__.strip().splitlines()[2].strip())
    main(*sys.argv[1:])
