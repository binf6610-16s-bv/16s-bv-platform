#!/usr/bin/env python3
"""Step 2: FastQC on every read file of the samplesheet.

    run_fastqc.py samplesheet.csv outdir [threads]

outdir/  one <file>_fastqc.html and <file>_fastqc.zip for each FASTQ (MultiQC, step 13, reads the zips)
"""
import os
import sys

from samplesheet import read_samplesheet
from tools import run_tool


def main(samplesheet, outdir, threads="2"):
    files = [r[c] for r in read_samplesheet(samplesheet) for c in ("fastq_1", "fastq_2")]
    os.makedirs(outdir, exist_ok=True)
    run_tool("run_fastqc", ["fastqc", "--quiet", "--threads", str(threads), "--outdir", outdir, *files])
    missing = [f for f in files
               if not os.path.isfile(os.path.join(outdir, os.path.basename(f).replace(".fastq.gz", "") + "_fastqc.html"))]
    if missing:
        sys.exit(f"run_fastqc: no report for {len(missing)} file(s), e.g. {missing[0]}")
    print(f"run_fastqc: {len(files)} reports in {outdir}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
