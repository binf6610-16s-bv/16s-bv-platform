#!/usr/bin/env bash

set -Eeuo pipefail

# Resolve repository paths
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
PIPELINE_SCRIPT="${PROJECT_DIR}/pipeline/run_pipeline.sh"
RESULT_URI=""

# Scientific defaults
THREADS="${THREADS:-4}"
RAREFACTION_DEPTH="${RAREFACTION_DEPTH:-10000}"
SEED="${SEED:-6610}"
MIN_PREVALENCE="${MIN_PREVALENCE:-0.1}"

# Input configuration
SAMPLESHEET_RELATIVE_PATH="${SAMPLESHEET_RELATIVE_PATH:-samplesheet.csv}"
S3_REFERENCE_KEY="${S3_REFERENCE_KEY:-}"

# Runtime paths
WORK_DIR=""
INPUT_DIR=""
REFERENCE_DIR=""
OUTPUT_DIR=""
SAMPLESHEET=""
REFERENCE=""

# Logging
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

die() {
    log "ERROR: $*" >&2
    exit 1
}

handle_error() {
    local exit_code="$1"
    local line_number="$2"

    log "========================================"
    log "AWS BATCH EXECUTION FAILED"
    log "Line: $line_number"
    log "Exit code: $exit_code"
    log "========================================"

    exit "$exit_code"
}

create_working_directories() {
    log "Creating temporary working directories"

    WORK_DIR="$(mktemp -d /tmp/16s-bv.XXXXXX)"

    INPUT_DIR="${WORK_DIR}/input"
    REFERENCE_DIR="${WORK_DIR}/reference"
    OUTPUT_DIR="${WORK_DIR}/results"

    mkdir -p \
        "$INPUT_DIR" \
        "$REFERENCE_DIR" \
        "$OUTPUT_DIR"

    log "Working directory: $WORK_DIR"
    log "Input directory: $INPUT_DIR"
    log "Reference directory: $REFERENCE_DIR"
    log "Output directory: $OUTPUT_DIR"
}

upload_failure_logs() {
    if [[ -z "$RESULT_URI" ]]; then
        return 0
    fi

    if [[ ! -d "${OUTPUT_DIR}/logs" ]]; then
        log "No pipeline logs available for upload"
        return 0
    fi

    log "Uploading failure logs"

    if aws s3 sync \
        "${OUTPUT_DIR}/logs/" \
        "${RESULT_URI}logs/" \
        --only-show-errors; then

        log "Failure logs uploaded successfully"
    else
        log "WARNING: Unable to upload failure logs"
    fi

    return 0
}

cleanup() {
    local exit_code=$?

    trap - ERR

    if [[ "$exit_code" -ne 0 ]]; then
        log "Execution failed with exit code: $exit_code"

        upload_failure_logs
    fi

    if [[ -n "$WORK_DIR" && -d "$WORK_DIR" ]]; then
        log "Cleaning up temporary working directory"

        if [[ "$WORK_DIR" == /tmp/16s-bv.* ]]; then
            rm -rf -- "$WORK_DIR" \
                || log "WARNING: Working directory cleanup failed"
        else
            log "WARNING: Refusing to remove unexpected directory"
        fi
    fi

    return "$exit_code"
}

download_inputs() {
    local input_uri

    input_uri="s3://${S3_BUCKET}/${S3_INPUT_PREFIX}"

    log "========================================"
    log "Downloading pipeline inputs"
    log "========================================"

    log "Source: $input_uri"
    log "Destination: $INPUT_DIR"

    aws s3 sync \
        "$input_uri" \
        "$INPUT_DIR/" \
        --only-show-errors

    SAMPLESHEET="${INPUT_DIR}/${SAMPLESHEET_RELATIVE_PATH}"

    [[ -f "$SAMPLESHEET" && -r "$SAMPLESHEET" ]] \
        || die "Samplesheet not found: $SAMPLESHEET"

    [[ -s "$SAMPLESHEET" ]] \
        || die "Samplesheet is empty: $SAMPLESHEET"

    log "Samplesheet: $SAMPLESHEET"
    log "Downloaded input size: $(du -sh "$INPUT_DIR" | cut -f1)"

    log "Input download successful"
}

download_reference() {
    log "========================================"
    log "Downloading reference database"
    log "========================================"

    [[ -n "$S3_REFERENCE_KEY" ]] \
        || die "S3_REFERENCE_KEY is required"

    [[ "$S3_REFERENCE_KEY" == input/* ]] \
        || die "Reference key must be under input/"

    [[ "$S3_REFERENCE_KEY" != */ ]] \
        || die "Reference key must identify a file"

    local reference_uri
    local reference_filename

    reference_uri="s3://${S3_BUCKET}/${S3_REFERENCE_KEY}"
    reference_filename="$(basename "$S3_REFERENCE_KEY")"

    REFERENCE="${REFERENCE_DIR}/${reference_filename}"

    log "Reference source: $reference_uri"

    aws s3 cp \
        "$reference_uri" \
        "$REFERENCE" \
        --only-show-errors

    [[ -f "$REFERENCE" && -r "$REFERENCE" ]] \
        || die "Reference file not found: $REFERENCE"

    [[ -s "$REFERENCE" ]] \
        || die "Reference file is empty: $REFERENCE"

    log "Reference file: $REFERENCE"
    log "Reference size: $(du -h "$REFERENCE" | cut -f1)"

    log "Reference download successful"
}

execute_pipeline() {
    log "========================================"
    log "Executing scientific pipeline"
    log "========================================"

    local start_time
    local end_time

    start_time=$(date +%s)

    bash "$PIPELINE_SCRIPT" \
        --samplesheet "$SAMPLESHEET" \
        --reference "$REFERENCE" \
        --output-dir "$OUTPUT_DIR" \
        --threads "$THREADS" \
        --rarefaction-depth "$RAREFACTION_DEPTH" \
        --seed "$SEED" \
        --min-prevalence "$MIN_PREVALENCE"

    end_time=$(date +%s)

    log "Scientific pipeline completed successfully"
    log "Execution duration: $((end_time - start_time)) seconds"
}

validate_outputs() {
    log "========================================"
    log "Validating pipeline outputs"
    log "========================================"

    local required_files=(
        "analysis/genus_counts.tsv"
        "analysis/sample_assigned.tsv"
        "analysis/genus_counts_rarefied.tsv"
        "analysis/rarefaction_excluded.tsv"
        "analysis/diversity.tsv"
        "analysis/tests.tsv"
        "analysis/differential_genera.tsv"
        "analysis/controls.tsv"
        "analysis/sample_qc.tsv"
        "multiqc/multiqc_report.html"
        "logs/pipeline.log"
    )

    local file

    for file in "${required_files[@]}"; do
        [[ -f "${OUTPUT_DIR}/${file}" ]] \
            || die "Missing required output: $file"

        if [[ "$file" != "analysis/rarefaction_excluded.tsv" ]]; then
            [[ -s "${OUTPUT_DIR}/${file}" ]] \
                || die "Empty required output: $file"
        fi

        log "PASS: $file"
    done

    log "All required outputs validated"
}

configure_result_location() {
    local run_id

    run_id="${AWS_BATCH_JOB_ID:-$(basename "$WORK_DIR")}"

    RESULT_URI="s3://${S3_BUCKET}/${S3_OUTPUT_PREFIX}${run_id}/"

    log "Result destination: $RESULT_URI"
}

upload_results() {
    log "========================================"
    log "Uploading pipeline results"
    log "========================================"

    log "Source: $OUTPUT_DIR"
    log "Destination: $RESULT_URI"

    aws s3 sync \
        "$OUTPUT_DIR/" \
        "$RESULT_URI" \
        --only-show-errors

    log "Results uploaded successfully"
}

write_success_marker() {
    local marker="${WORK_DIR}/_SUCCESS"

    {
        echo "status=SUCCEEDED"
        echo "pipeline_version=$PIPELINE_VERSION"
        echo "pipeline_commit=$PIPELINE_COMMIT"
        echo "job_id=${AWS_BATCH_JOB_ID:-local}"
        echo "completed_at=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
        echo "threads=$THREADS"
        echo "rarefaction_depth=$RAREFACTION_DEPTH"
        echo "seed=$SEED"
        echo "min_prevalence=$MIN_PREVALENCE"
    } > "$marker"

    aws s3 cp \
        "$marker" \
        "${RESULT_URI}_SUCCESS" \
        --only-show-errors

    log "Success marker uploaded"
}

main() {
    trap 'handle_error "$?" "$LINENO"' ERR
    trap cleanup EXIT

    log "========================================"
    log "16S-BV AWS Batch Execution"
    log "========================================"

    # Required AWS environment variables
    : "${S3_BUCKET:?S3_BUCKET is required}"
    : "${S3_INPUT_PREFIX:?S3_INPUT_PREFIX is required}"
    : "${S3_OUTPUT_PREFIX:?S3_OUTPUT_PREFIX is required}"
    : "${S3_REFERENCE_KEY:?S3_REFERENCE_KEY is required}"

    # Required pipeline version information
    : "${PIPELINE_VERSION:?PIPELINE_VERSION is required}"
    : "${PIPELINE_COMMIT:?PIPELINE_COMMIT is required}"

    # Verify required tools
    command -v aws >/dev/null 2>&1 \
        || die "AWS CLI is not installed"

    # Verify pipeline entry point
    [[ -f "$PIPELINE_SCRIPT" ]] \
        || die "Pipeline script not found: $PIPELINE_SCRIPT"

    # Normalize S3 prefixes
    S3_INPUT_PREFIX="${S3_INPUT_PREFIX%/}/"
    S3_OUTPUT_PREFIX="${S3_OUTPUT_PREFIX%/}/"

    [[ "$S3_INPUT_PREFIX" == input/*/ ]] \
        || die "Input prefix must be under input/"

    [[ "$S3_OUTPUT_PREFIX" == results/*/ ]] \
        || die "Output prefix must be under results/"

    # Execution configuration
    log "S3 bucket: $S3_BUCKET"
    log "Input prefix: $S3_INPUT_PREFIX"
    log "Output prefix: $S3_OUTPUT_PREFIX"
    log "Batch job ID: ${AWS_BATCH_JOB_ID:-local}"
    log "Pipeline version: $PIPELINE_VERSION"
    log "Pipeline commit: $PIPELINE_COMMIT"
    log "Threads: $THREADS"
    log "Rarefaction depth: $RAREFACTION_DEPTH"
    log "Random seed: $SEED"
    log "Minimum prevalence: $MIN_PREVALENCE"

    log "Initialization successful"

    # Remaining execution steps will be implemented next.
    # Prepare execution environment
    create_working_directories
    configure_result_location

    # Record pipeline version information
    mkdir -p "$OUTPUT_DIR/logs"

    printf 'pipeline_version=%s\npipeline_commit=%s\n' \
        "$PIPELINE_VERSION" \
        "$PIPELINE_COMMIT" \
        > "$OUTPUT_DIR/logs/run_metadata.txt"

    # Retrieve scientific inputs
    download_inputs
    download_reference

    log "All pipeline inputs are ready"

    # Execute scientific analysis
    execute_pipeline

    # Validate generated results
    validate_outputs

    # Upload results to S3
    upload_results

    # Mark execution as successful
    write_success_marker

    log "========================================"
    log "AWS BATCH EXECUTION SUCCESSFUL"
    log "Results: $RESULT_URI"
    log "========================================"
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi