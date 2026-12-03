# Step 11: differential genera

```bash
python pipeline/bin/differential_genera.py genus_counts.tsv samplesheet.csv sample_assigned.tsv differential_genera.tsv
python -m unittest discover -s pipeline/tests -p 'test_step11_differential.py' -v
```

Dependencies: Python 3.12, numpy, pandas 3.1.0, scipy 1.18.1 and statsmodels 0.15.0. Keep `statistics_io.py` beside the script. Shared helper files are identical across the three statistics branches.

This step uses **unrarefied** step 7 outputs, never step 8 counts:

- `genus_counts.tsv`: `sample_id, genus, lineage, reads, share`.
- `sample_assigned.tsv`: `sample_id, reads, assigned`. Here `reads` includes assigned and unassigned reads, as in Aarohi's step 7 script.
- `samplesheet.csv`: sample IDs and group labels (additional columns are allowed).

All known-BV swabs are included regardless of rarefaction eligibility; controls and `bv_unknown` are excluded. An absent genus is filled with zero, including in swabs with zero assigned reads. The sample totals file is needed to distinguish a real zero-assigned swab from missing input. Every compared swab must be in that file; a zero-total-read swab causes a clear error because its share is undefined and needs a QC decision. Supplied counts/shares are checked against these totals.

For each genus present in at least 10% of compared swabs, compare its shares using a two-sided Mann-Whitney test (`method='auto'`), then apply Benjamini-Hochberg correction over **all tested genera**. The denominator for each share is all of the swab's reads, including unassigned reads; shares are not renormalized over assigned genera. FDR < 0.05 calls a differential genus.

Output columns: `genus, prevalence, mean_share_bv, mean_share_no_bv, log2_fold_change, p_value, fdr`.

Prevalence is a fraction (0--1). `log2_fold_change = log2(mean_share_bv / mean_share_no_bv)`; positive means higher with BV. No arbitrary pseudocount is added: if one group has zero mean, the output is signed `inf`/`-inf`. The dashboard should display these as infinity or "absent in no-BV/BV", not as missing results. A zero-in-both genus is never tested because it is absent. Rows are sorted by FDR and genus. If no genera meet the threshold, a header-only output is written.

Tests cover the exact prevalence boundary, exclusion of rare/unknown/control genera, unassigned-read denominators, fold-change direction, a known BH result, zero-assigned swabs, zero group means, and rejection of inconsistent shares. These fixtures are synthetic and are not biological findings. The team should add the zero-mean display choice to its Decision record.

All-identical pooled values are explicitly assigned U = n_bv * n_no_bv / 2 and p = 1. This avoids scipy 1.18.1 returning NaN for the all-ties case; ordinary tied data still use scipy’s tie-corrected test.
