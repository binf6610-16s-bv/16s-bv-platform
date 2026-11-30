#!/usr/bin/env python3
"""Step 12 on a small pretend input.  python3 tests/test_step12_controls.py"""
import os
import pandas as pd
from helpers import DATA, GENUS_COUNTS, SAMPLESHEET, run, workdir, write

p = workdir()
write(p("genus_counts.tsv"), GENUS_COUNTS)
write(p("samplesheet.csv"), SAMPLESHEET)
run("check_controls.py", p("genus_counts.tsv"), p("samplesheet.csv"),
    os.path.join(DATA, "mock_expected_genera.txt"), p("controls.tsv"))
k = pd.read_csv(p("controls.tsv"), sep="\t", keep_default_na=False)
assert list(k.columns) == ["sample_id", "genus", "reads", "expected_in_mock"]
m = k[k.sample_id == "mock_even"].set_index("genus")
assert m.loc["Lactobacillus", "expected_in_mock"] == "yes" and m.loc["Ralstonia", "expected_in_mock"] == "no"
assert m.loc["Listeria", "reads"] == 0 and m.loc["Listeria", "expected_in_mock"] == "yes"
assert len(m) == 17 + 1, "17 expected genera plus 1 stray"
b = k[k.sample_id == "neg_1"]
assert list(b.genus) == ["Flavobacterium", "Pseudomonas"] and set(b.expected_in_mock) == {""}
print("step 12 ok: mock marked yes/no with missing genera at 0, blank listed by reads")
