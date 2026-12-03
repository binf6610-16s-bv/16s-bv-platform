#!/usr/bin/env python3
"""Step 6 on a small pretend reference.  python3 tests/test_step6_assign.py  (needs vsearch)"""
import os
import random
import shutil
import subprocess
import sys
import tempfile

BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin")
sys.path.insert(0, BIN)
from assign_genera import genus_of_target, read_id  # noqa: E402

assert genus_of_target("r000001;genus=Lactobacillus") == "Lactobacillus"
assert genus_of_target("r000002;genus=Lachnospiraceae (uncultured)") == "Lachnospiraceae (uncultured)"
assert read_id("SRR123.1 1 length=420") == "SRR123.1"

if not shutil.which("vsearch"):
    sys.exit("test_step6: the parts without tools pass; the rest needs vsearch")

random.seed(2)
seq = lambda: "".join(random.choice("ACGT") for _ in range(200))
lac, gar, amb = seq(), seq(), seq()
def mutate(s, n):   # change n bases: 200 - n identical, so 2 changes = 99 %, 20 changes = 90 %
    s = list(s)
    for i in range(n):
        s[i * 9] = "A" if s[i * 9] != "A" else "C"
    return "".join(s)

d = tempfile.mkdtemp()
p = lambda name: os.path.join(d, name)
with open(p("reference.fasta"), "w") as f:
    f.write(f">r000001;genus=Lactobacillus\n{lac}\n>r000002;genus=Gardnerella\n{gar}\n"
            f">r000003;genus=unassigned\n{amb}\n")
reads = {"read1": lac, "read2": mutate(gar, 2), "read3": mutate(lac, 20), "read4": seq(), "read5": amb}
with open(p("s1.fastq"), "w") as f:
    for rid, s in reads.items():
        f.write(f"@{rid} 1 length={len(s)}\n{s}\n+\n{'I' * len(s)}\n")

subprocess.run([sys.executable, os.path.join(BIN, "assign_genera.py"), p("reference.fasta"),
                p("assignments.tsv"), "1", f"s1={p('s1.fastq')}"], check=True)

with open(p("assignments.tsv")) as f:
    rows = [line.rstrip("\n").split("\t") for line in f]
assert rows[0] == ["sample_id", "read_id", "genus", "identity"]
got = {r[1]: r for r in rows[1:]}
assert set(got) == set(reads), got                      # every read has a row
assert got["read1"][2] == "Lactobacillus" and float(got["read1"][3]) == 100.0
assert got["read2"][2] == "Gardnerella" and float(got["read2"][3]) >= 97
assert got["read3"][2] == "unassigned"                  # 90 %: below 97 %
assert got["read4"][2] == "unassigned"                  # no match at all
assert got["read5"][2] == "unassigned"                  # best match has no genus
assert all(r[0] == "s1" for r in rows[1:])
print("step 6 ok: best match at 97 % or more, otherwise unassigned")
