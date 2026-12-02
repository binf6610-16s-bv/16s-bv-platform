#!/usr/bin/env python3
"""Step 12 on a small pretend input.  python3 tests/test_step12_controls.py"""
import os
import pandas as pd
from helpers import DATA, GENUS_COUNTS, run, workdir, write

p = workdir()
write(p("genus_counts.tsv"), GENUS_COUNTS.replace("mock_even\tRalstonia\tBacteria;Ralstonia",
                                                  "mock_even\tClostridium sensu stricto 1\tBacteria;Clostridium sensu stricto 1")
      + "mock_even\tRalstonia\tBacteria;Ralstonia\t5\t0.05\n")
write(p("sample_assigned.tsv"), "sample_id\treads\tassigned\nmock_even\t115\t105\nneg_1\t95\t90\nneg_2\t40\t0\n")
write(p("samplesheet.csv"), "sample_id,group\nswab_a,bv\nmock_even,mock_even\nneg_1,negative_control\n"
      "neg_2,negative_control\nneg_3,negative_control\n")
run("check_controls.py", p("genus_counts.tsv"), p("sample_assigned.tsv"), p("samplesheet.csv"),
    os.path.join(DATA, "mock_expected_genera.txt"), p("controls.tsv"))
k = pd.read_csv(p("controls.tsv"), sep="\t", keep_default_na=False)
assert list(k.columns) == ["sample_id", "genus", "reads", "expected_in_mock"]

m = k[k.sample_id == "mock_even"].set_index("genus")
assert m.loc["Lactobacillus", "expected_in_mock"] == "yes"
assert m.loc["Clostridium sensu stricto 1", "expected_in_mock"] == "yes", "a SILVA alias counts as expected"
assert "Clostridium" not in m.index, "a genus found under its alias is not also listed as missing"
assert m.loc["Ralstonia", "expected_in_mock"] == "no"
assert m.loc["Listeria", "reads"] == 0 and m.loc["Listeria", "expected_in_mock"] == "yes"
assert m.loc["unassigned", "reads"] == 10
assert len(m) == 17 + 2, "17 expected genera, 1 stray, and the unassigned row"

b = k[k.sample_id == "neg_1"]
assert list(b.genus) == ["Flavobacterium", "Pseudomonas", "unassigned"] and set(b.expected_in_mock) == {""}
assert k[k.sample_id == "neg_2"].genus.tolist() == ["unassigned"], "an all-unassigned blank keeps one row"
assert k[k.sample_id == "neg_2"].reads.tolist() == [40]
assert k[k.sample_id == "neg_3"].reads.tolist() == [0], "a blank with no reads at all still appears"
print("step 12 ok: aliases, missing genera at 0, unassigned rows, all-unassigned and empty blanks kept")
