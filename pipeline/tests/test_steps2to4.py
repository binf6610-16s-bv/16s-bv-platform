#!/usr/bin/env python3
"""Steps 2-4 on a tiny made-up pair of samples.  python3 pipeline/tests/test_steps2to4.py

Needs fastqc, cutadapt and vsearch on PATH (they are in the pipeline image); without them it says SKIP.
Sample a's pairs carry both primers; sample b's read 2 lacks 806R, so step 3 must drop all of b's pairs.
"""
import gzip
import os
import random
import shutil
import subprocess
import sys
import tempfile

BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin")
missing = [t for t in ("fastqc", "cutadapt", "vsearch") if shutil.which(t) is None]
if missing:
    print(f"SKIP steps 2-4: {', '.join(missing)} not on PATH (run inside the pipeline image)")
    sys.exit(0)

random.seed(1)
F, R = "CCTACGGGAGGCAGCAG", "GACTACCAGGGTATCTAATCC"   # concrete forms of 319F and 806R
COMP = str.maketrans("ACGT", "TGCA")
d = tempfile.mkdtemp()
os.makedirs(os.path.join(d, "fastq"))


def fastq(path, seqs):
    with gzip.open(path, "wt") as f:
        for i, s in enumerate(seqs):
            f.write(f"@r{i}\n{s}\n+\n{'F' * len(s)}\n")


amplicon = "".join(random.choice("ACGT") for _ in range(420))      # the region between the primers
for sample, r2_primer in (("a", R), ("b", "TTTTTTTTTTTTTTTTTTTTT")):
    r1 = [F + amplicon[:250] for _ in range(20)]
    r2 = [r2_primer + amplicon[-250:].translate(COMP)[::-1] for _ in range(20)]
    fastq(os.path.join(d, "fastq", f"{sample}_1.fastq.gz"), r1)
    fastq(os.path.join(d, "fastq", f"{sample}_2.fastq.gz"), r2)
with open(os.path.join(d, "samplesheet.csv"), "w") as f:
    f.write("sample_id,biosample,run,fastq_1,fastq_2,group,sample_type\n")
    for s, g in (("a", "bv"), ("b", "no_bv")):
        f.write(f"{s},B,R,fastq/{s}_1.fastq.gz,fastq/{s}_2.fastq.gz,{g},Cervical swab\n")


def run(script, *args):
    subprocess.run([sys.executable, os.path.join(BIN, script), *args], check=True)


ss = os.path.join(d, "samplesheet.csv")
run("run_fastqc.py", ss, os.path.join(d, "fastqc"), "1")
assert len([f for f in os.listdir(os.path.join(d, "fastqc")) if f.endswith(".html")]) == 4

run("trim_primers.py", ss, os.path.join(d, "trimmed"), os.path.join(d, "trim_counts.tsv"), "1")
trim = dict(l.split("\t")[0:3:2] for l in open(os.path.join(d, "trim_counts.tsv")).read().split("\n")[1:] if l)
assert trim == {"a": "20", "b": "0"}, trim
assert all(os.path.getsize(os.path.join(d, "trimmed", f"{s}.cutadapt.log")) > 0 for s in "ab")  # for MultiQC

run("merge_pairs.py", ss, os.path.join(d, "trimmed"), os.path.join(d, "merged"), os.path.join(d, "merge_counts.tsv"), "1")
merged = dict(l.split("\t") for l in open(os.path.join(d, "merge_counts.tsv")).read().split("\n")[1:] if l)
assert merged == {"a": "20", "b": "0"}, merged
headers = [l for l in open(os.path.join(d, "merged", "a.fasta")) if l.startswith(">")]
assert len(headers) == 20 and all(h.startswith(">a.") for h in headers), headers[:3]
assert not os.path.exists(os.path.join(d, "merged", "merged.fasta"))   # step 6 takes the per-sample files

# a failing tool's error reaches stderr: give vsearch a file that does not exist
r = subprocess.run([sys.executable, os.path.join(BIN, "merge_pairs.py"), ss, os.path.join(d, "nowhere"),
                    os.path.join(d, "merged2"), os.path.join(d, "mc2.tsv"), "1"], capture_output=True, text=True)
assert r.returncode == 1 and "vsearch failed" in r.stderr and len(r.stderr.splitlines()) > 1, r.stderr

print("steps 2-4 ok: 4 FastQC reports; a pair missing a primer is dropped; cutadapt text reports kept; "
      "pairs merge into per-sample FASTA named by sample; a failing tool's error is shown")
