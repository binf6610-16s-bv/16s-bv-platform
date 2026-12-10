# Step 10: community comparison

```bash
python pipeline/bin/community_diversity.py genus_counts_rarefied.tsv samplesheet.csv diversity.tsv tests.tsv --depth 10000 --distances-out bray_curtis.tsv --ordination-out pcoa_axes.tsv
python -m unittest discover -s pipeline/tests -p 'test_step10_community.py' -v
```

Dependencies: Python 3.12, numpy, pandas 3.1.0 and scikit-bio 0.7.4. Keep `statistics_io.py` beside the script. The helper and test-helper files are identical across the three statistics branches, allowing independent development and clean merging.

Inputs: step 8's `sample_id, genus, reads` TSV and the samplesheet CSV. Only rarefied swabs in `bv` or `no_bv` are compared. No mocks, blanks or unknown-BV samples enter PCoA or PERMANOVA. Missing rarefied swabs stay excluded. Counts for each included swab must total the supplied `--depth`, which must match Step 8. The wrapper passes its default of 10,000 unless another value is selected. With fewer than two eligible swabs in either group, PERMANOVA is skipped; distances and PCoA are written when possible.

The script uses scikit-bio for Bray-Curtis distances, full eigendecomposition PCoA, and PERMANOVA on the **full distance matrix**, not the first two plotted axes. Defaults are 999 permutations and seed 6610; both are recorded here for reproducibility and exposed as CLI options. A community difference is called at p < 0.05. Smoke results do not establish study findings.

Outputs:

- `diversity.tsv`: `sample_id, group, shannon, pc1, pc2`, filled with the first two PCoA coordinates.
- `tests.tsv`: `test, statistic, p_value`, containing a `permanova` row with pseudo-F and p-value.
- Optional `bray_curtis.tsv`: full distance matrix, indexed by sample ID.
- Optional `pcoa_axes.tsv`: axis eigenvalues and proportions explained, for dashboard axis labels.

If a comparison is skipped, `tests.tsv` also includes `status` and `reason`: the skipped row has blank numeric fields, `status=skipped`, and the reason. Runs with no skipped comparisons keep the original three-column format.

The shared tables preserve step 9's Shannon values and test row. Steps 9 and 10 can run in either order **serially**, using the same files, in a fresh per-run directory. If step 10 runs first, Shannon is temporarily empty until step 9 runs. No concurrent writes to the shared tables.

Bray-Curtis may yield negative eigenvalues; scikit-bio's standard warning is retained. Check the ordination diagnostics before interpreting the plot. With enough eligible swabs, all-identical communities or an undefined PERMANOVA produce an explicit error rather than a misleading p-value. PCoA axis signs can differ between implementations without changing distances.

Tests check hand-computed distances and pseudo-F (24), deterministic permutations, metadata output, preservation of existing step 9 fields, and a degenerate all-identical input.
