# Step 9: Shannon diversity

From the repository root, using the pipeline's Python environment:

```bash
python pipeline/bin/shannon_diversity.py genus_counts_rarefied.tsv samplesheet.csv diversity.tsv tests.tsv --depth 10000
python -m unittest discover -s pipeline/tests -p 'test_step9_shannon.py' -v
```

Dependencies: Python 3.12, numpy, pandas 3.1.0, scipy 1.18.1 and scikit-bio 0.7.4 (the course versions). `statistics_io.py` must stay beside the script. It and `statistics_test_helpers.py` are identical shared files included in all three statistics branches, so each task can be tested independently.

Input: Aarohi's step 8 long table (`sample_id, genus, reads`) and the original CSV samplesheet. Only `bv` and `no_bv` enter the calculations and tests. Unknown BV status and controls are excluded. Swabs absent from the rarefied table remain excluded; step 8's `rarefaction_excluded.tsv` is the source for the page's exclusion list. Each included swab must total the supplied `--depth`, which must match Step 8. The pipeline wrapper passes its default of 10,000 unless another value is selected. With fewer than two eligible swabs in either group, the comparison is skipped but available per-swab Shannon values are still written. Aarohi's tiny step-8 unit fixture has only one retained swab, so use this task's fixtures to test the comparison.

Shannon uses natural logarithms, with scikit-bio. The Mann-Whitney test is two-sided (`scipy`, method `auto`); its statistic is for BV as the first group. Report the observed direction from group summaries, and call a diversity difference at p < 0.05. Do not assume significance on the smoke data.

Outputs follow the team roles document:

- `diversity.tsv`: `sample_id, group, shannon, pc1, pc2`.
- `tests.tsv`: `test, statistic, p_value`, with a `shannon_mannwhitney` row.

If a comparison is skipped, `tests.tsv` also includes `status` and `reason`: the skipped row has blank numeric fields, `status=skipped`, and the reason. Runs with no skipped comparisons keep the original three-column format.

Step 9 fills Shannon values and preserves any coordinates already written by step 10. Step 10 fills coordinates and preserves Shannon values. They update their own test row without deleting the other test. **Run them serially**, with the same inputs and output paths, in a fresh directory for each run. Intermediate or unavailable fields are empty. Existing sample/group mismatches cause an error instead of mixing runs.

Tests check analytical entropy values, comparison direction, exclusion of unknown/control/low-depth samples, rejection of incorrect depth and skip reporting for insufficient groups, and rerun idempotency. These are synthetic fixtures, not study findings.

All-identical pooled values are explicitly assigned U = n_bv * n_no_bv / 2 and p = 1. This avoids scipy 1.18.1 returning NaN for the all-ties case; ordinary tied data still use scipy’s tie-corrected test.
