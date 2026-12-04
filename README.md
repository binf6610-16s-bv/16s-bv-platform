# 16s-bv-platform

BINF6610 final project. A small computing platform with two pipelines:

- **16s-bv**: 16S V3–V4 amplicons of cervical swabs, BV vs no BV (FastQC, cutadapt, vsearch, SILVA 138.2, scikit-bio, MultiQC), in one image, run as one AWS Batch job.
- **variant-call**: the course's germline variant-calling pipeline.

A Dash app with SQLite (`platform/`) registers both pipelines and their versions, submits runs to AWS Batch, keeps the run history and shows each run's results.

## Working agreement
- Every task has a Jira ticket. Work on its own branch; PR title starts with the ticket key (e.g. `BV-12 Add cutadapt stage`).
- A teammate reviews each PR; merge only when CI passes.
- No keys, passwords or AWS account IDs in this repository. CD's key lives only in GitHub secrets.

## Layout (to be filled in)
- `pipeline/`: the 16S pipeline and its Dockerfile
- `variant-call/`: the variant-call pipeline
- `platform/`: the Dash app, the SQLite schema, the register scripts
- `aws/`: job-definition templates
- `.github/workflows/`: CI and CD


### Step 7: count the reads of each genus (count_genera.py)
    count_genera.py assignments.tsv reference_taxonomy.tsv genus_counts.tsv sample_assigned.tsv
Reads step 6's assignments.tsv and step 5's reference_taxonomy.tsv. Writes genus_counts.tsv (sample_id, genus, lineage, reads, share) and sample_assigned.tsv (sample_id, reads, assigned). share is a genus's reads divided by all of the sample's reads, unassigned included.

### Step 8: rarefy each swab to 10,000 assigned reads (rarefy.py)
    rarefy.py genus_counts.tsv samplesheet.csv genus_counts_rarefied.tsv rarefaction_excluded.tsv [depth] [seed]
Rarefies only the swabs (bv, no_bv, bv_unknown) to 10,000 reads, without replacement, with a fixed seed (6610). Swabs with fewer reads, including swabs with none, are listed in rarefaction_excluded.tsv. Steps 9 and 10 read genus_counts_rarefied.tsv.

### Step 12: check the controls (check_controls.py)
    check_controls.py genus_counts.tsv sample_assigned.tsv samplesheet.csv pipeline/data/mock_expected_genera.txt controls.tsv
Compares each mock with the 17 expected genera in SILVA 138.2's names, listing missing genera at 0 reads, and lists each blank's genera. Every control also gets an "unassigned" row. Writes controls.tsv (sample_id, genus, reads, expected_in_mock).

Tests: python3 pipeline/tests/test_step7_count.py, test_step8_rarefy.py, test_step12_controls.py (or scripts/run_tests.sh).
