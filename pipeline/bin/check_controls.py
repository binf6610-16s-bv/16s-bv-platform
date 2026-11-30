#!/usr/bin/env python3
"""Step 12: check the controls.

    check_controls.py genus_counts.tsv samplesheet.csv mock_expected_genera.txt controls.tsv

Mocks (groups mock_even and mock_staggered): every genus they hold, and every expected genus they
lack (with 0 reads), each marked by whether the mock should hold it.
Blanks (group negative_control): every genus they hold; expected_in_mock is left empty.

controls.tsv  sample_id, genus, reads, expected_in_mock
"""
import sys

import pandas as pd

MOCKS, BLANKS = {"mock_even", "mock_staggered"}, {"negative_control"}


def main(counts_in, samplesheet, expected_list, controls_out):
    counts = pd.read_csv(counts_in, sep="\t", dtype={"sample_id": str, "genus": str})
    groups = pd.read_csv(samplesheet, dtype=str).set_index("sample_id")["group"]
    with open(expected_list) as f:
        expected = [line.strip() for line in f if line.strip() and not line.startswith("#")]

    rows = []
    for sample in sorted(s for s, g in groups.items() if g in MOCKS | BLANKS):
        held = counts[counts["sample_id"] == sample].set_index("genus")["reads"]
        if groups[sample] in MOCKS:
            for genus in sorted(set(held.index) | set(expected)):
                rows.append((sample, genus, int(held.get(genus, 0)), "yes" if genus in expected else "no"))
            found = sum(1 for g in expected if held.get(g, 0) > 0)
            print(f"check_controls: {sample} holds {found} of the {len(expected)} expected genera")
        else:
            for genus, n in held.sort_values(ascending=False).items():
                rows.append((sample, genus, int(n), ""))
            top = ", ".join(held.sort_values(ascending=False).index[:3])
            print(f"check_controls: {sample} (blank) holds {int(held.sum())} reads, mostly {top or 'none'}")

    pd.DataFrame(rows, columns=["sample_id", "genus", "reads", "expected_in_mock"]).to_csv(
        controls_out, sep="\t", index=False)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__.strip().splitlines()[2].strip())
    main(*sys.argv[1:])
