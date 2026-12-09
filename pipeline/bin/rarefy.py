#!/usr/bin/env python3
"""Step 8: rarefy each swab to the same number of assigned reads, with a fixed random seed.

    rarefy.py genus_counts.tsv samplesheet.csv genus_counts_rarefied.tsv rarefaction_excluded.tsv depth [seed]

depth is the rarefaction depth in assigned reads per swab, a positive whole number. It has no
default here: the main script sets it once per run (10,000 unless the run chooses another) and
passes the same value to steps 8, 9 and 10, so the default is written in one place.

Only swabs are rarefied (groups bv, no_bv and bv_unknown); the mocks and the blanks are not.
Each swab keeps exactly `depth` reads, drawn without replacement. The swabs are taken from the
samplesheet, so a swab with no assigned reads at all is listed too. A swab with fewer assigned
reads than `depth` is left out and listed, for the results page.

genus_counts_rarefied.tsv  sample_id, genus, reads
rarefaction_excluded.tsv   sample_id, group, assigned_reads
"""
import sys

import numpy as np
import pandas as pd

SWABS = {"bv", "no_bv", "bv_unknown"}


def positive_whole_number(text):
    """The depth as an int, or None when it isn't a positive whole number."""
    text = str(text).strip()
    return int(text) if text.isdigit() and int(text) > 0 else None


def main(counts_in, samplesheet, rarefied_out, excluded_out, depth, seed="6610"):
    reads = positive_whole_number(depth)
    if reads is None:
        sys.exit(f"rarefy: the depth must be a positive whole number of reads, not {depth!r}")
    depth, rng = reads, np.random.default_rng(int(seed))
    counts = pd.read_csv(counts_in, sep="\t", dtype={"sample_id": str, "genus": str})
    groups = pd.read_csv(samplesheet, dtype=str).set_index("sample_id")["group"]
    swabs = sorted(s for s, g in groups.items() if g in SWABS)

    kept, excluded = [], []
    for sample in swabs:
        rows = counts[counts["sample_id"] == sample].sort_values("genus")
        total = int(rows["reads"].sum())
        if total < depth:
            excluded.append((sample, groups[sample], total))
            continue
        drawn = rng.multivariate_hypergeometric(rows["reads"].to_numpy(dtype=np.int64), depth)
        kept.append(pd.DataFrame({"sample_id": sample, "genus": rows["genus"].to_numpy(), "reads": drawn}))

    rarefied = pd.concat(kept) if kept else pd.DataFrame(columns=["sample_id", "genus", "reads"])
    rarefied[rarefied["reads"] > 0].to_csv(rarefied_out, sep="\t", index=False)
    pd.DataFrame(excluded, columns=["sample_id", "group", "assigned_reads"]).to_csv(excluded_out, sep="\t", index=False)
    print(f"rarefy: {len(kept)} swabs at {depth} reads, {len(excluded)} left out (seed {seed})")


if __name__ == "__main__":
    if len(sys.argv) not in (6, 7):
        sys.exit(__doc__.strip().splitlines()[2].strip())
    main(*sys.argv[1:])
