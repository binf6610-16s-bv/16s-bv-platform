#!/usr/bin/env python3
"""Step 4: merge each trimmed pair into one V3-V4 sequence with vsearch.

    merge_pairs.py samplesheet.csv trimmed_dir outdir merge_counts.tsv [threads]

A merged read is kept only when it has at most 2 expected errors (section 3 of the request).

outdir/<sample>.fasta   the sample's merged reads, named <sample_id>.<n>, so step 6 can tell each read's sample
outdir/merged.fasta     every sample's merged reads in one file, for step 6's single search
merge_counts.tsv        sample_id, merged
"""
import os
import subprocess
import sys

from samplesheet import read_samplesheet

MAX_EXPECTED_ERRORS = 2


def merge(sample, trimmed_dir, outdir, threads):
    r1, r2 = (os.path.join(trimmed_dir, f"{sample}_{i}.fastq.gz") for i in (1, 2))
    fasta = os.path.join(outdir, f"{sample}.fasta")
    subprocess.run(["vsearch", "--fastq_mergepairs", r1, "--reverse", r2,
                    "--fastq_maxee", str(MAX_EXPECTED_ERRORS),
                    "--fastaout", fasta, "--relabel", f"{sample}.", "--threads", str(threads)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(fasta) as f:
        return sum(1 for line in f if line.startswith(">"))


def main(samplesheet, trimmed_dir, outdir, counts_out, threads="2"):
    os.makedirs(outdir, exist_ok=True)
    samples = [r["sample_id"] for r in read_samplesheet(samplesheet)]
    rows = ["sample_id\tmerged"] + [f"{s}\t{merge(s, trimmed_dir, outdir, threads)}" for s in samples]
    with open(os.path.join(outdir, "merged.fasta"), "w") as out:
        for s in samples:
            with open(os.path.join(outdir, f"{s}.fasta")) as f:
                out.write(f.read())
    with open(counts_out, "w") as f:
        f.write("\n".join(rows) + "\n")
    print(f"merge_pairs: {len(samples)} samples merged into {outdir}; counts in {counts_out}")


if __name__ == "__main__":
    if len(sys.argv) not in (5, 6):
        sys.exit(__doc__)
    main(*sys.argv[1:])
