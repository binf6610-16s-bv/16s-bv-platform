#!/usr/bin/env python3
"""Step 8 on a small pretend input, at the default depth and at a deeper one.  python3 tests/test_step8_rarefy.py"""
import os
import subprocess
import sys

import pandas as pd
from helpers import BIN, GENUS_COUNTS, SAMPLESHEET, run, workdir, write

p = workdir()
write(p("genus_counts.tsv"), GENUS_COUNTS)
write(p("samplesheet.csv"), SAMPLESHEET + "swab_c,no_bv\n")

# At the default depth, 10,000: the same as version 1.0.0.
run("rarefy.py", p("genus_counts.tsv"), p("samplesheet.csv"), p("rare1.tsv"), p("excl.tsv"), "10000")
run("rarefy.py", p("genus_counts.tsv"), p("samplesheet.csv"), p("rare2.tsv"), p("excl2.tsv"), "10000")
r1, r2 = pd.read_csv(p("rare1.tsv"), sep="\t"), pd.read_csv(p("rare2.tsv"), sep="\t")
assert r1.equals(r2), "the same seed must give the same table"
assert set(r1.sample_id) == {"swab_a"} and r1.reads.sum() == 10000
e = pd.read_csv(p("excl.tsv"), sep="\t")
assert list(e.sample_id) == ["swab_b", "swab_c"], "a swab with no assigned reads is listed too"
assert list(e.assigned_reads) == [9000, 0]
assert "mock_even" not in set(r1.sample_id) | set(e.sample_id), "controls are not rarefied"

# At a deeper depth, 13,000: swab_a (20,000 reads) still reaches it; swab_b and swab_c are left out.
run("rarefy.py", p("genus_counts.tsv"), p("samplesheet.csv"), p("rare13.tsv"), p("excl13.tsv"), "13000")
r13, e13 = pd.read_csv(p("rare13.tsv"), sep="\t"), pd.read_csv(p("excl13.tsv"), sep="\t")
assert set(r13.sample_id) == {"swab_a"} and r13.reads.sum() == 13000
assert list(e13.sample_id) == ["swab_b", "swab_c"]

# A depth above every swab's reads leaves every swab out, and the step still finishes.
run("rarefy.py", p("genus_counts.tsv"), p("samplesheet.csv"), p("rare99.tsv"), p("excl99.tsv"), "99000")
assert pd.read_csv(p("rare99.tsv"), sep="\t").empty
assert list(pd.read_csv(p("excl99.tsv"), sep="\t").sample_id) == ["swab_a", "swab_b", "swab_c"]

# A depth that isn't a positive whole number is refused with a clear message, and so is no depth at all.
for bad in ["0", "-5", "12.5", "abc", ""]:
    done = subprocess.run([sys.executable, os.path.join(BIN, "rarefy.py"), p("genus_counts.tsv"), p("samplesheet.csv"),
                           p("x.tsv"), p("y.tsv"), bad], capture_output=True, text=True)
    assert done.returncode != 0 and "positive whole number" in done.stderr, f"depth {bad!r} must be refused"
done = subprocess.run([sys.executable, os.path.join(BIN, "rarefy.py"), p("genus_counts.tsv"), p("samplesheet.csv"),
                       p("x.tsv"), p("y.tsv")], capture_output=True, text=True)
assert done.returncode != 0, "the depth is required"
print("step 8 ok: 10,000 and 13,000, same seed same table, short and empty swabs listed, bad depths refused")
