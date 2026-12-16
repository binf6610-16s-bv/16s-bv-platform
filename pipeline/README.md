# 16S BV Pipeline

## Overview

The 16S BV pipeline is a containerized bioinformatics workflow developed for the BINF6610 final project. It processes paired-end 16S rRNA V3–V4 amplicon sequencing data from cervical swabs to investigate differences in microbial community composition between bacterial vaginosis (BV) and non-BV samples.

The pipeline performs sequencing quality control, primer trimming, read merging, genus-level taxonomic assignment, diversity analysis, differential abundance testing, and control evaluation.

The complete workflow is packaged into a Docker image and can be executed locally or as a single AWS Batch job through the platform.

## Repository Structure

```text
pipeline/
├── bin/                  # Individual pipeline processing scripts
├── data/                 # Supporting reference and control information
├── docs/                 # Pipeline step documentation
├── tests/                # Component-level tests
├── env.yml               # Scientific software dependencies
└── run_pipeline.sh       # End-to-end pipeline orchestration

scripts/
├── run_tests.sh          # Component test runner
├── run_smoke_test.sh     # End-to-end integration test runner
├── validate_outputs.sh   # Shared output validation
├── run_batch.sh          # AWS Batch execution wrapper
├── deploy_batch.sh       # Batch registration and deployment testing
└── render_job_definition.py

aws/
├── job-definition.json
├── compute-environment.json
└── policies/

.github/workflows/
├── ci.yml                # Continuous integration
└── cd.yml                # Continuous deployment

Dockerfile                # Scientific pipeline container
```

Additional documentation:

- [AWS infrastructure](../aws/README.md)
- [Platform setup and execution](../platform/README.md)
- [Pipeline step documentation](docs/)

## Pipeline Workflow

| Step | Description |
|---|---|
| 1 | Validate the samplesheet and input FASTQ files |
| 2 | Perform sequencing quality control using FastQC |
| 3 | Trim V3–V4 primers using cutadapt |
| 4 | Merge paired-end reads using vsearch |
| 5 | Build the SILVA V3–V4 reference database |
| 6 | Assign reads to genera using vsearch |
| 7 | Generate genus counts and sample-level QC summaries |
| 8 | Rarefy samples to the selected sequencing depth |
| 9 | Calculate Shannon alpha diversity and statistical comparisons |
| 10 | Calculate Bray–Curtis beta diversity, PCoA and PERMANOVA |
| 11 | Perform differential genus abundance testing |
| 12 | Evaluate mock communities and negative controls |
| 13 | Generate the MultiQC report |

## Software Dependencies

The scientific dependencies are defined in `pipeline/env.yml` and installed during the Docker build.

The pipeline uses:

- Python
- FastQC
- cutadapt
- vsearch
- SILVA 138.2
- pandas
- SciPy
- statsmodels
- scikit-bio
- MultiQC
- AWS CLI

Docker provides a consistent execution environment across local development, GitHub Actions and AWS Batch.

## Prerequisites

For local development and testing:

- Git
- Docker
- Bash or Windows Subsystem for Linux (WSL)
- Access to the smoke dataset or another compatible dataset

AWS CLI credentials are only required when directly accessing AWS resources outside the container or GitHub Actions.

## Build the Pipeline

Run the following commands from the repository root.

```bash
docker build \
    --platform linux/amd64 \
    --progress=plain \
    -t 16s-bv-pipeline:local .
```

Verify the installed software:

```bash
docker run --rm 16s-bv-pipeline:local bash -c '
    set -euo pipefail
    python3 --version
    fastqc --version
    cutadapt --version
    vsearch --version
    multiqc --version
    aws --version
'
```

## Input Data

The pipeline requires:

- A CSV samplesheet describing the samples.
- Paired-end FASTQ files referenced by the samplesheet.
- A SILVA 138.2 reference FASTA file.

The samplesheet contains the following columns:

```csv
sample_id,biosample,run,fastq_1,fastq_2,group,sample_type
```

FASTQ paths are resolved relative to the samplesheet.

### Smoke Dataset

The smoke dataset is a reduced dataset intended for development, integration testing and deployment validation.

It contains 17 samples:

- 6 BV swabs
- 6 non-BV swabs
- 2 mock communities
- 3 negative controls

The dataset contains 34 paired-end FASTQ files and a reduced SILVA reference.

Expected local directory structure:

```text
smoke/
├── samplesheet.csv
├── fastq/
│   └── *.fastq.gz
└── ref/
    └── SILVA_138.2_SSURef_NR99_tax_silva_smoke_subset.fasta.gz
```

Authorized users can download the smoke dataset from S3:

```bash
aws s3 sync \
    s3://s3-16s-bv-platform/input/smoke/ \
    smoke/ \
    --region us-east-2 \
    --only-show-errors
```

The smoke dataset is intended for functional testing, not biological conclusions.

### Full Dataset

The full dataset contains 96 samples and uses the full SILVA reference database.

Full dataset execution requires significantly more computational resources than smoke testing and is intended to run through AWS Batch or an appropriately provisioned computing environment.

## Run the Pipeline Locally

The pipeline entry point is `pipeline/run_pipeline.sh`.

The required arguments are:

| Argument | Description |
|---|---|
| `--samplesheet` | Path to the input samplesheet |
| `--reference` | Path to the SILVA reference FASTA |
| `--output-dir` | Directory for pipeline results |

Optional arguments:

| Argument | Default | Description |
|---|---:|---|
| `--threads` | 4 | Number of processing threads |
| `--rarefaction-depth` | 10000 | Assigned reads per swab |
| `--seed` | 6610 | Random seed |
| `--min-prevalence` | 0.1 | Minimum genus prevalence |

Example execution using the smoke dataset:

```bash
mkdir -p results

docker run --rm \
    --platform linux/amd64 \
    -v "$(pwd)/smoke:/data/smoke:ro" \
    -v "$(pwd)/results:/results" \
    16s-bv-pipeline:local \
    bash pipeline/run_pipeline.sh \
    --samplesheet /data/smoke/samplesheet.csv \
    --reference /data/smoke/ref/SILVA_138.2_SSURef_NR99_tax_silva_smoke_subset.fasta.gz \
    --output-dir /results/local-run \
    --threads 4 \
    --rarefaction-depth 10000 \
    --seed 6610 \
    --min-prevalence 0.1
```

Use a new output directory for each execution to avoid mixing results from different runs.

## Testing

### Component Tests

Component tests validate individual pipeline processing steps.

Run the complete component test suite inside the Docker container:

```bash
docker run --rm \
    16s-bv-pipeline:local \
    bash scripts/run_tests.sh
```

The test runner executes the Python test files in `pipeline/tests/` and returns a nonzero exit code if any test fails.

### End-to-End Integration Testing

The integration test executes the complete pipeline against the smoke dataset and validates the required output files.

```bash
mkdir -p results

docker run --rm \
    --platform linux/amd64 \
    -v "$(pwd)/smoke:/data/smoke:ro" \
    -v "$(pwd)/results:/results" \
    16s-bv-pipeline:local \
    bash scripts/run_smoke_test.sh \
    /data/smoke/samplesheet.csv \
    /data/smoke/ref/SILVA_138.2_SSURef_NR99_tax_silva_smoke_subset.fasta.gz \
    /results/smoke-test
```

The output directory must be empty before executing the smoke test.

The default integration test uses a rarefaction depth of 10,000 assigned reads per sample.

To test an alternative depth, pass the `RAREFACTION_DEPTH` environment variable and use a separate output directory:

```bash
docker run --rm \
    --platform linux/amd64 \
    -e RAREFACTION_DEPTH=5000 \
    -v "$(pwd)/smoke:/data/smoke:ro" \
    -v "$(pwd)/results:/results" \
    16s-bv-pipeline:local \
    bash scripts/run_smoke_test.sh \
    /data/smoke/samplesheet.csv \
    /data/smoke/ref/SILVA_138.2_SSURef_NR99_tax_silva_smoke_subset.fasta.gz \
    /results/smoke-test-depth-5000
```

The automated CI workflow currently executes the smoke test at the default depth only.

### Output Validation

The smoke test and AWS Batch execution wrapper share `scripts/validate_outputs.sh`.

The validator checks that required pipeline outputs exist and that files expected to contain data are not empty.

## Pipeline Outputs

Pipeline results are organized into the following directories:

```text
results/
├── qc/
├── trimmed/
├── merged/
├── reference/
├── analysis/
├── multiqc/
└── logs/
```

Required analytical outputs include:

| File | Description |
|---|---|
| `genus_counts.tsv` | Genus-level read counts and relative abundance |
| `sample_assigned.tsv` | Read assignment summary for each sample |
| `sample_qc.tsv` | Sample-level quality control metrics |
| `genus_counts_rarefied.tsv` | Rarefied genus counts |
| `rarefaction_excluded.tsv` | Samples excluded due to insufficient assigned reads |
| `diversity.tsv` | Diversity analysis results |
| `tests.tsv` | Statistical test results |
| `differential_genera.tsv` | Differential genus abundance results |
| `controls.tsv` | Mock community and negative control results |
| `multiqc_report.html` | Consolidated quality control report |
| `pipeline.log` | Pipeline execution log |

Analytical TSV files are written to `analysis/`, the MultiQC report to `multiqc/`, and the pipeline log to `logs/`.

## Continuous Integration (CI)

The CI workflow is defined in `.github/workflows/ci.yml`.

It runs on pull requests and pushes to `main`.

The workflow:

1. Builds the scientific Docker image.
2. Verifies installed software dependencies.
3. Executes the component test suite.
4. Validates the AWS configuration.
5. Authenticates to AWS using GitHub OIDC.
6. Downloads the smoke dataset from S3.
7. Clears temporary AWS credentials.
8. Executes the complete smoke test.
9. Validates required pipeline outputs.
10. Uploads execution logs as diagnostic artifacts.

AWS-dependent steps are skipped for pull requests originating from forks.

The CI IAM role provides read-only access to the smoke dataset. Temporary AWS credentials are obtained through OIDC rather than stored as permanent CI access keys.

Diagnostic artifacts are retained for seven days.

### CI Configuration

GitHub repository variables:

| Variable | Purpose |
|---|---|
| `AWS_REGION` | AWS deployment region |
| `S3_BUCKET` | Pipeline data bucket |
| `SMOKE_REFERENCE_KEY` | S3 object key for the smoke reference |

GitHub repository secret:

| Secret | Purpose |
|---|---|
| `CI_AWS_ROLE_ARN` | IAM role assumed through GitHub OIDC |

IAM policy templates are maintained in `aws/policies/`.

## AWS Batch Execution

The pipeline runs as a containerized AWS Batch job using AWS Fargate.

The AWS Batch wrapper, `scripts/run_batch.sh`, is responsible for:

1. Downloading the input dataset and reference from S3.
2. Preparing the execution directories.
3. Executing the scientific pipeline.
4. Validating the required outputs.
5. Uploading results and execution logs to S3.
6. Writing a success marker after successful completion.

The full-data job definition has been configured with the following resources:

| Resource | Allocation |
|---|---:|
| vCPUs | 16 |
| Memory | 64 GiB |
| Pipeline threads | 16 |
| Ephemeral storage | 50 GiB |
| Execution timeout | 8 hours |

The compute environment must support at least 16 vCPUs for this job definition.

AWS infrastructure configuration and setup are documented in [aws/README.md](../aws/README.md).

## Continuous Deployment (CD)

The deployment workflow is defined in `.github/workflows/cd.yml`.

Deployment is triggered by pushing a 16S pipeline version tag, such as `v1.1.0`.

The CD workflow:

1. Verifies that the tagged commit belongs to `main`.
2. Validates deployment configuration and required files.
3. Builds the versioned Docker image.
4. Runs component tests.
5. Authenticates to AWS and Amazon ECR.
6. Publishes the versioned Docker image to ECR.
7. Verifies the published image digest.
8. Renders the AWS Batch job definition template.
9. Registers a new AWS Batch job definition revision.
10. Submits and monitors a deployment smoke test.
11. Writes a deployment summary to GitHub Actions.

Deployment smoke test results are written under:

```text
s3://s3-16s-bv-platform/results/smoke/<release-tag>/
```

### CD Configuration

GitHub repository variables:

| Variable | Purpose |
|---|---|
| `AWS_REGION` | AWS deployment region |
| `S3_BUCKET` | Pipeline data bucket |
| `ECR_REPOSITORY` | Scientific Docker image repository |
| `BATCH_JOB_QUEUE` | AWS Batch job queue |
| `BATCH_JOB_DEFINITION` | AWS Batch job definition name |
| `BATCH_EXECUTION_ROLE_NAME` | Container execution IAM role |
| `BATCH_JOB_ROLE_NAME` | Pipeline execution IAM role |
| `SMOKE_REFERENCE_KEY` | Smoke reference S3 object key |

GitHub repository secrets:

- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`

AWS account IDs, image URIs and role ARNs are resolved during deployment rather than hard-coded into the repository.

## Release a New Pipeline Version

Pipeline releases should follow semantic versioning.

Before releasing:

- Merge the reviewed changes into `main`.
- Confirm that CI passes.
- Select a new version tag that has not previously been published.

Synchronize the local branch:

```bash
git status --short
git fetch --prune --tags
git switch main
git pull --ff-only origin main
```

Inspect existing version tags:

```bash
git tag --list 'v*' --sort=-version:refname
```

Create and push an annotated release tag:

```bash
VERSION=v1.2.0

git tag -a "$VERSION" -m "Release $VERSION"
git push origin "$VERSION"
```

The version above is an example. Select the appropriate unused version for the actual release.

Pushing the tag automatically triggers the CD workflow.

Monitor the deployment through the GitHub Actions tab and verify:

- The Docker image was successfully published to ECR.
- A new AWS Batch job definition revision was registered.
- The deployment smoke test completed successfully.
- The expected outputs were uploaded to S3.

Do not reuse or overwrite an existing published release tag.

## Pipeline Version Registration

The platform maintains pipeline version information in its SQLite database.

After deploying a new version, its metadata must be registered in the platform, including:

- Pipeline version
- Git tag
- Docker image tag
- AWS Batch job definition revision
- Version-specific settings

The AWS Batch job definition revision must correspond to the intended Docker image version.

Version registration allows the platform to submit runs using the appropriate pipeline version and supports reproducible analysis.

See [platform/README.md](../platform/README.md) for platform setup and registration information.

### Infrastructure-Only Updates

Changes to AWS Batch resource allocation do not necessarily require a new scientific pipeline release.

An authorized AWS administrator can register a new job definition revision referencing an existing Docker image version.

When performing infrastructure-only updates:

1. Update the repository configuration templates.
2. Apply any necessary changes to the live compute environment.
3. Register a new job definition revision using the existing image.
4. Verify the deployed configuration.
5. Update the platform registration to reference the new revision.

Merging configuration changes into `main` does not automatically update the live AWS compute environment.

## Troubleshooting

| Issue | Recommended Action |
|---|---|
| Docker build fails | Review the build logs and dependency configuration |
| Component tests fail | Inspect the failing test and its pipeline step |
| OIDC authentication fails | Verify the IAM trust policy and repository secret |
| Smoke dataset download fails | Verify S3 permissions, object keys and dataset availability |
| Smoke test fails | Inspect the uploaded diagnostic logs |
| Required output is missing | Inspect the pipeline log and output validation errors |
| AWS Batch job remains runnable | Verify compute environment capacity and resource requirements |
| AWS Batch job exceeds timeout | Review execution logs and resource allocation |
| Platform uses an older job definition | Verify the registered pipeline version and revision |

## Development Guidelines

- Associate development changes with a Jira ticket.
- Work on a dedicated feature branch.
- Submit changes through a reviewed pull request.
- Run relevant tests before merging.
- Keep credentials and AWS account identifiers out of the repository.
- Update documentation when pipeline parameters, outputs or deployment procedures change.