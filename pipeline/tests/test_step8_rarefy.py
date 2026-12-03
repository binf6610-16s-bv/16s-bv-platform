#!/usr/bin/env python3
"""Step 8 on a small pretend input.  python3 tests/test_step8_rarefy.py"""
import pandas as pd
from helpers import GENUS_COUNTS, SAMPLESHEET, run, workdir, write

p = workdir()
write(p("genus_counts.tsv"), GENUS_COUNTS)
write(p("samplesheet.csv"), SAMPLESHEET + "swab_c,no_bv\n")
run("rarefy.py", p("genus_counts.tsv"), p("samplesheet.csv"), p("rare1.tsv"), p("excl.tsv"))
run("rarefy.py", p("genus_counts.tsv"), p("samplesheet.csv"), p("rare2.tsv"), p("excl2.tsv"))
r1, r2 = pd.read_csv(p("rare1.tsv"), sep="\t"), pd.read_csv(p("rare2.tsv"), sep="\t")
assert r1.equals(r2), "the same seed must give the same table"
assert set(r1.sample_id) == {"swab_a"} and r1.reads.sum() == 10000
e = pd.read_csv(p("excl.tsv"), sep="\t")
assert list(e.sample_id) == ["swab_b", "swab_c"], "a swab with no assigned reads is listed too"
assert list(e.assigned_reads) == [9000, 0]
assert "mock_even" not in set(r1.sample_id) | set(e.sample_id), "controls are not rarefied"
print("step 8 ok: 10,000 reads, same seed same table, short and empty swabs listed, controls left alone")
