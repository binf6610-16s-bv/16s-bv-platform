# variant-call

The germline variant-calling pipeline of the course's assignments, as the platform's second pipeline: a ten-stage bash pipeline (validate, QC, trim, BWA-MEM alignment, postprocess, GATK HaplotypeCaller, joint genotyping, hard filtering, MultiQC, publish) that turns a samplesheet's reads into a filtered cohort VCF and a manifest.

| Path | What it holds |
|---|---|
| `run_pipeline.sh`, `run_sample.sh`, `lib/`, `stages/` | the pipeline |
| `containers/Dockerfile` | the image CI builds and runs the pipeline in |
| `aws/Dockerfile`, `aws/batch_run.sh`, `aws/job-definition.json` | the image CD builds for AWS Batch, the job's entry script, and its job definition |
| `tests/smoke/` | the smoke dataset CI runs on |
| `tools/check_manifest.py`, `tools/manifest.schema.json` | the course's manifest contract check |
| `aws-run/` | a run on AWS Batch with the same tools; CI compares its variant records with each new run |

## Test it

CI (`.github/workflows/variant-call-ci.yml`) runs on every pull request and every push to main that changes `variant-call/`: ShellCheck over the scripts, then the whole pipeline on `tests/smoke/` inside the image built from `containers/Dockerfile`. It checks the manifest against the contract, that the manifest names the commit tested, and that the variant records match `aws-run/`.

To run the same on a laptop with Docker, from the top of the repository:

    docker build -t variant-call:ci variant-call/containers/
    docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/repo -w /repo/variant-call/tests/smoke \
      -e REF=/repo/variant-call/tests/smoke/smoke.fa -e REGION=smoke_1mb -e THREADS=4 \
      variant-call:ci bash /repo/variant-call/run_pipeline.sh samplesheet.csv /repo/variant-call/ci-out
