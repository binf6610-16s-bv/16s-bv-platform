#!/usr/bin/env python3
"""Step 4: merge each trimmed pair into one V3-V4 sequence with vsearch.

    merge_pairs.py samplesheet.csv trimmed_dir outdir merge_counts.tsv [threads]

A merged read is kept only when it has at most 2 expected errors (section 3 of the request).

outdir/<sample>.fasta        the sample's merged reads, named <sample_id>.<n>. Step 6 takes one
                             SAMPLE_ID=outdir/<sample>.fasta per sample (there is no combined file on purpose:
                             step 6 takes each read's sample from that argument)
outdir/<sample>.vsearch.log  vsearch's merging report
merge_counts.tsv             sample_id, merged
"""
import os
import sys

from samplesheet import read_samplesheet
from tools import run_tool

MAX_EXPECTED_ERRORS = 2


def merge(sample, trimmed_dir, outdir, threads):
    r1, r2 = (os.path.join(trimmed_dir, f"{sample}_{i}.fastq.gz") for i in (1, 2))
    fasta = os.path.join(outdir, f"{sample}.fasta")
    run_tool("merge_pairs", ["vsearch", "--fastq_mergepairs", r1, "--reverse", r2,
                             "--fastq_maxee", str(MAX_EXPECTED_ERRORS),
                             "--fastaout", fasta, "--relabel", f"{sample}.", "--threads", str(threads)],
             stderr_path=os.path.join(outdir, f"{sample}.vsearch.log"))
    with open(fasta) as f:
        return sum(1 for line in f if line.startswith(">"))


def main(samplesheet, trimmed_dir, outdir, counts_out, threads="2"):
    os.makedirs(outdir, exist_ok=True)
    samples = [r["sample_id"] for r in read_samplesheet(samplesheet)]
    rows = ["sample_id\tmerged"] + [f"{s}\t{merge(s, trimmed_dir, outdir, threads)}" for s in samples]
    with open(counts_out, "w") as f:
        f.write("\n".join(rows) + "\n")
    print(f"merge_pairs: {len(samples)} samples merged into {outdir}; counts in {counts_out}")


if __name__ == "__main__":
    if len(sys.argv) not in (5, 6):
        sys.exit(__doc__)
    main(*sys.argv[1:])
