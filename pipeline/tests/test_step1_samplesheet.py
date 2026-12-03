#!/usr/bin/env python3
"""Step 1 on small pretend samplesheets.  python3 pipeline/tests/test_step1_samplesheet.py

Self-contained (no helpers import), so it runs on any branch.
"""
import os
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "check_samplesheet.py")
HEADER = "sample_id,biosample,run,fastq_1,fastq_2,group,sample_type\n"
GOOD = [("swab_a", "bv"), ("swab_b", "bv"), ("swab_c", "no_bv"), ("swab_d", "no_bv"),
        ("mock_hm782d", "mock_even"), ("neg_1", "negative_control")]

d = tempfile.mkdtemp()
os.makedirs(os.path.join(d, "fastq"))
for s, _ in GOOD:
    for r in (1, 2):
        open(os.path.join(d, "fastq", f"{s}_{r}.fastq.gz"), "w").close()


def row(s, g, r2=None):
    return f"{s},SAMN0,SRR0,fastq/{s}_1.fastq.gz,{r2 or f'fastq/{s}_2.fastq.gz'},{g},Cervical swab\n"


def sheet(name, text):
    path = os.path.join(d, name)
    with open(path, "w") as f:
        f.write(text)
    return subprocess.run([sys.executable, SCRIPT, path], capture_output=True, text=True)


good = "".join(row(s, g) for s, g in GOOD)

r = sheet("good.csv", HEADER + good)
assert r.returncode == 0, r.stderr
assert "6 samples" in r.stdout, r.stdout

cases = {
    "missing column": (HEADER.replace(",sample_type", "") + good, "missing column: sample_type"),
    "short row": (HEADER + good + "swab_e,SAMN0,SRR0\n", "line 8: 3 fields"),
    "empty field": (HEADER + good + row("swab_e", "bv").replace("SAMN0", ""), "swab_e: empty biosample"),
    "unknown group": (HEADER + good + row("swab_a2", "BV_positive"), "unknown group 'BV_positive'"),
    "missing file": (HEADER + good + row("swab_x", "bv"), "swab_x: fastq_1 not found"),
    "duplicate id": (HEADER + good + row("swab_a", "bv"), "sample_id swab_a appears 2 times"),
    "too few bv": (HEADER + "".join(row(s, g) for s, g in GOOD if s != "swab_b"), "group bv has 1 swab(s)"),
}
for what, (text, expected) in cases.items():
    r = sheet(what.replace(" ", "_") + ".csv", text)
    assert r.returncode == 1, f"{what}: accepted, but should be refused"
    assert expected in r.stderr, f"{what}: expected '{expected}' in:\n{r.stderr}"

print(f"step 1 ok: a good samplesheet passes; {len(cases)} kinds of bad one are refused, each named")
