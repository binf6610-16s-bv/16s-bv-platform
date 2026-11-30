#!/usr/bin/env python3
"""Step 7: count the reads of each genus in each sample.

    count_genera.py assignments.tsv reference_taxonomy.tsv genus_counts.tsv sample_assigned.tsv

assignments.tsv        sample_id, read_id, genus ("unassigned" when no match >= 97 %), identity
reference_taxonomy.tsv genus, lineage
genus_counts.tsv       sample_id, genus, lineage, reads, share
sample_assigned.tsv    sample_id, reads, assigned

share is a genus's reads divided by all of the sample's reads, the unassigned ones included,
as step 11 of the request asks ("its share of all of the swab's reads").
"""
import sys

import pandas as pd

UNASSIGNED = "unassigned"


def main(assignments, taxonomy, counts_out, assigned_out):
    reads = pd.read_csv(assignments, sep="\t", dtype=str, keep_default_na=False)
    missing = {"sample_id", "genus"} - set(reads.columns)
    if missing:
        sys.exit(f"count_genera: {assignments} has no column {', '.join(sorted(missing))}")
    lineage = pd.read_csv(taxonomy, sep="\t", dtype=str, keep_default_na=False)
    lineage = dict(zip(lineage["genus"], lineage["lineage"]))

    totals = reads.groupby("sample_id").size().rename("reads")
    named = reads[reads["genus"] != UNASSIGNED]
    assigned = named.groupby("sample_id").size().reindex(totals.index, fill_value=0).rename("assigned")

    counts = named.groupby(["sample_id", "genus"]).size().rename("reads").reset_index()
    unknown = sorted(set(counts["genus"]) - set(lineage))
    if unknown:
        sys.exit(f"count_genera: {len(unknown)} genera have no lineage in {taxonomy}, e.g. {unknown[:3]}")
    counts["lineage"] = counts["genus"].map(lineage)
    counts["share"] = counts["reads"] / counts["sample_id"].map(totals)
    counts = counts.sort_values(["sample_id", "reads", "genus"], ascending=[True, False, True])
    counts[["sample_id", "genus", "lineage", "reads", "share"]].to_csv(counts_out, sep="\t", index=False)

    pd.concat([totals, assigned], axis=1).reset_index().to_csv(assigned_out, sep="\t", index=False)
    print(f"count_genera: {len(totals)} samples, {len(reads)} reads, {int(assigned.sum())} assigned, "
          f"{counts['genus'].nunique()} genera")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__.strip().splitlines()[2].strip())
    main(*sys.argv[1:])
