#!/usr/bin/env python3

"""
Generate sample_qc.tsv by combining sample metadata,
primer trimming, merging, and genus assignment statistics.
"""

import argparse
import pandas as pd


def main(samplesheet, trim_counts, merge_counts,
         sample_assigned, output):

    samples = pd.read_csv(samplesheet, dtype={"sample_id": str})
    trimmed = pd.read_csv(trim_counts, sep="\t", dtype={"sample_id": str})
    merged = pd.read_csv(merge_counts, sep="\t", dtype={"sample_id": str})
    assigned = pd.read_csv(sample_assigned, sep="\t", dtype={"sample_id": str})

    # Preserve all samples from the original samplesheet
    qc = samples[["sample_id", "group", "sample_type"]].copy()

    qc = qc.merge(
        trimmed[["sample_id", "reads_in", "pairs_kept"]],
        on="sample_id",
        how="left",
        validate="one_to_one"
    )

    qc = qc.merge(
        merged[["sample_id", "merged"]],
        on="sample_id",
        how="left",
        validate="one_to_one"
    )

    qc = qc.merge(
        assigned[["sample_id", "assigned"]],
        on="sample_id",
        how="left",
        validate="one_to_one"
    )

    # Validate trimming and merging statistics
    if qc[["reads_in", "pairs_kept", "merged"]].isna().any().any():
        raise ValueError("Missing trimming or merging statistics")

    # Detect missing assignments for samples with merged reads
    if (qc["assigned"].isna() & (qc["merged"] > 0)).any():
        raise ValueError("Missing genus assignment statistics")

    # Samples with zero merged reads have zero assigned reads
    qc["assigned"] = qc["assigned"].fillna(0)

    count_columns = ["reads_in", "pairs_kept", "merged", "assigned"]

    qc[count_columns] = qc[count_columns].astype(int)

    # Write the agreed output format
    qc = qc[
        [
            "sample_id",
            "group",
            "sample_type",
            "reads_in",
            "pairs_kept",
            "merged",
            "assigned"
        ]
    ]

    qc.to_csv(output, sep="\t", index=False)

    print(f"build_sample_qc: {len(qc)} samples written to {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate per-sample QC summary"
    )

    parser.add_argument("samplesheet")
    parser.add_argument("trim_counts")
    parser.add_argument("merge_counts")
    parser.add_argument("sample_assigned")
    parser.add_argument("output")

    args = parser.parse_args()

    main(
        args.samplesheet,
        args.trim_counts,
        args.merge_counts,
        args.sample_assigned,
        args.output
    )