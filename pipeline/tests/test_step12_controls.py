#!/usr/bin/env python3
"""Step 12 on a small pretend input.  python3 tests/test_step12_controls.py"""
import os
import pandas as pd
from helpers import DATA, GENUS_COUNTS, run, workdir, write

# The committed list holds exactly the 17 genera of the request (section 3 step 12, section 6).
REQUEST_GENERA = {"Acinetobacter", "Bacillus", "Bacteroides", "Cereibacter", "Clostridium", "Cutibacterium",
                  "Deinococcus", "Enterococcus", "Escherichia-Shigella", "Helicobacter", "Lactobacillus",
                  "Listeria", "Neisseria", "Pseudomonas", "Schaalia", "Staphylococcus", "Streptococcus"}
with open(os.path.join(DATA, "mock_expected_genera.txt")) as f:
    listed = [line.strip() for line in f if line.strip() and not line.startswith("#")]
assert set(listed) == REQUEST_GENERA and len(listed) == 17, "the expected list must be the request's 17 genera"

p = workdir()
write(p("genus_counts.tsv"), GENUS_COUNTS + "mock_even\tOldname\tBacteria;Oldname\t7\t0.07\n")
write(p("sample_assigned.tsv"), "sample_id\treads\tassigned\nmock_even\t117\t107\nneg_1\t95\t90\nneg_2\t40\t0\n")
write(p("samplesheet.csv"), "sample_id,group\nswab_a,bv\nmock_even,mock_even\nneg_1,negative_control\n"
      "neg_2,negative_control\nneg_3,negative_control\n")
write(p("expected.txt"), "# a pretend list, to test the parts the real list does not use\n"
      "Lactobacillus\nStaphylococcus\nListeria\nNewname | Oldname\n")
run("check_controls.py", p("genus_counts.tsv"), p("sample_assigned.tsv"), p("samplesheet.csv"), p("expected.txt"),
    p("controls.tsv"))
k = pd.read_csv(p("controls.tsv"), sep="\t", keep_default_na=False)
assert list(k.columns) == ["sample_id", "genus", "reads", "expected_in_mock"]

m = k[k.sample_id == "mock_even"].set_index("genus")
assert m.loc["Lactobacillus", "expected_in_mock"] == "yes" and m.loc["Ralstonia", "expected_in_mock"] == "no"
assert m.loc["Listeria", "reads"] == 0 and m.loc["Listeria", "expected_in_mock"] == "yes", "a missing genus at 0"
assert m.loc["Oldname", "expected_in_mock"] == "yes", "another name for an expected genus counts"
assert "Newname" not in m.index, "a genus found under another name is not also listed as missing"
assert m.loc["unassigned", "reads"] == 10
assert len(m) == 6, "Lactobacillus, Staphylococcus, Ralstonia, Oldname, Listeria (0) and unassigned"

b = k[k.sample_id == "neg_1"]
assert list(b.genus) == ["Flavobacterium", "Pseudomonas", "unassigned"] and set(b.expected_in_mock) == {""}
assert k[k.sample_id == "neg_2"].genus.tolist() == ["unassigned"], "an all-unassigned blank keeps one row"
assert k[k.sample_id == "neg_2"].reads.tolist() == [40]
assert k[k.sample_id == "neg_3"].reads.tolist() == [0], "a blank with no reads at all still appears"

run("check_controls.py", p("genus_counts.tsv"), p("sample_assigned.tsv"), p("samplesheet.csv"),
    os.path.join(DATA, "mock_expected_genera.txt"), p("controls_real.tsv"))
r = pd.read_csv(p("controls_real.tsv"), sep="\t", keep_default_na=False)
assert set(r[(r.sample_id == "mock_even") & (r.expected_in_mock == "yes")].genus) == REQUEST_GENERA
print("step 12 ok: the request's 17 genera, other names, missing genera at 0, unassigned rows, empty blanks kept")
