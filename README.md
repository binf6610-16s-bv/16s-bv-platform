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



- ## Steps 5–6: the reference and each read's genus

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

### Tests

```
python3 pipeline/tests/test_step5_reference.py
python3 pipeline/tests/test_step6_assign.py
```
