#!/usr/bin/env python3
"""Step 3: remove the primers with cutadapt, and trim and filter the pairs.

    trim_primers.py samplesheet.csv outdir trim_counts.tsv [threads]

For each sample (section 3 of the request):
  - 319F is removed from the start of read 1 and 806R from the start of read 2, each anchored at the first base;
  - a pair is dropped when either primer is missing (--pair-filter=any: with --discard-untrimmed,
    cutadapt's default would drop a pair only when both reads lack their primer);
  - read ends below quality 20 are cut, and a pair is kept only when both reads are still >= 150 nt.

outdir/<sample>_1.fastq.gz, <sample>_2.fastq.gz   the kept pairs
outdir/<sample>.cutadapt.json                       cutadapt's report, as JSON (for our counts)
outdir/<sample>.cutadapt.log                        cutadapt's text report (for MultiQC, step 13)
trim_counts.tsv                                     sample_id, reads_in, pairs_kept
"""
import json
import os
import sys

from samplesheet import read_samplesheet
from tools import run_tool

PRIMER_F = "CCTACGGGNGGCWGCAG"      # 319F, at the start of read 1
PRIMER_R = "GACTACHVGGGTATCTAATCC"  # 806R, at the start of read 2
MIN_QUALITY = 20
MIN_LENGTH = 150


def trim(sample, r1, r2, outdir, threads):
    out1, out2 = (os.path.join(outdir, f"{sample}_{i}.fastq.gz") for i in (1, 2))
    report = os.path.join(outdir, f"{sample}.cutadapt.json")
    run_tool("trim_primers", ["cutadapt", "--cores", str(threads),
                              "-g", f"^{PRIMER_F}", "-G", f"^{PRIMER_R}",
                              "--discard-untrimmed", "--pair-filter=any",
                              "--quality-cutoff", str(MIN_QUALITY), "--minimum-length", str(MIN_LENGTH),
                              "-o", out1, "-p", out2, "--json", report, r1, r2],
             stdout_path=os.path.join(outdir, f"{sample}.cutadapt.log"))
    counts = json.load(open(report))["read_counts"]
    return counts["input"], counts["output"]


def main(samplesheet, outdir, counts_out, threads="2"):
    os.makedirs(outdir, exist_ok=True)
    rows = ["sample_id\treads_in\tpairs_kept"]
    for r in read_samplesheet(samplesheet):
        reads_in, kept = trim(r["sample_id"], r["fastq_1"], r["fastq_2"], outdir, threads)
        rows.append(f"{r['sample_id']}\t{reads_in}\t{kept}")
    with open(counts_out, "w") as f:
        f.write("\n".join(rows) + "\n")
    print(f"trim_primers: {len(rows) - 1} samples trimmed into {outdir}; counts in {counts_out}")


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    main(*sys.argv[1:])
