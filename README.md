# 16s-bv-platform

BINF6610 final project. A small computing platform with two pipelines:

- **16s-bv**: 16S V3–V4 amplicons of cervical swabs, BV vs no BV (FastQC, cutadapt, vsearch, SILVA 138.2, scikit-bio, MultiQC), in one image, run as one AWS Batch job.
- **variant-call**: the course's germline variant-calling pipeline.

A Dash app with SQLite (`platform/`) registers both pipelines and their versions, submits runs to AWS Batch, keeps the run history and shows each run's results.

## Working agreement
- Every task has a Jira ticket. Work on its own branch; PR title starts with the ticket key (e.g. `BV-12 Add cutadapt stage`).
- A teammate reviews each PR; merge only when CI passes.
- No keys, passwords or AWS account IDs in this repository. CD's key lives only in GitHub secrets.

## Layout
- `pipeline/`: the 16S pipeline, scientific scripts, dependencies,
  tests and documentation. See [pipeline/README.md](pipeline/README.md).
- `Dockerfile`: container definition for the 16S pipeline.
- `scripts/`: pipeline testing, output validation and AWS Batch deployment.
- `variant-call/`: the variant-call pipeline
- `platform/`: the Dash app, the SQLite schema, the register scripts. How to set it up and run it: [platform/README.md](platform/README.md)
- `aws/`: job-definition templates
- `.github/workflows/`: CI and CD


## Steps 5–6: the reference and each read's genus

Tools: cutadapt 5.2 and vsearch 2.32.0 (in `pipeline/env.yml`).

### Step 5: build the V3–V4 reference (`pipeline/bin/build_reference.py`)

```
python3 pipeline/bin/build_reference.py SILVA.fasta.gz reference.fasta reference_taxonomy.tsv [threads]
```

- Reads SILVA 138.2 in SILVA's own format (`>ID Domain;Phylum;Class;Order;Family;Genus;Species`) and turns each U into a T.
- cutadapt cuts out the region between 319F and 806R. A record missing either primer is dropped.
- vsearch keeps each distinct V3–V4 sequence once. Each sequence takes the genus that at least 80 % of its SILVA records share; otherwise it is kept as `unassigned`.
- "uncultured" and "Incertae Sedis" are labeled with the nearest named rank above them, e.g. `Lachnospiraceae (uncultured)` (Decision record).
- Writes `reference.fasta` (`>r000001;genus=<genus>`) and `reference_taxonomy.tsv` (genus, lineage).

Smoke set: 2,125 distinct sequences. Full SILVA: 298,279 sequences and 5,046 genera, built in 26 s with 0.4 GB of memory (reference.fasta is 129 MB).

### Step 6: name each read's genus (`pipeline/bin/assign_genera.py`)

```
python3 pipeline/bin/assign_genera.py reference.fasta assignments.tsv threads SAMPLE_ID=merged_reads.fastq [SAMPLE_ID=...]
```

- Takes one `SAMPLE_ID=file` per sample: step 4's merged reads, FASTQ or FASTA.
- vsearch finds each read's best match at 97 % identity or more. A read without one, or whose best match has no genus, is `unassigned`.
- Writes `assignments.tsv` (sample_id, read_id, genus, identity), which step 7 reads with `reference_taxonomy.tsv`.
- Full data (96 samples): about 2 h 50 min on 16 cores.

### Tests

```
python3 pipeline/tests/test_step5_reference.py
python3 pipeline/tests/test_step6_assign.py
```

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