#!/usr/bin/env bash

set -Eeuo pipefail

# Resolve repository paths
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
PIPELINE_SCRIPT="${PROJECT_DIR}/pipeline/run_pipeline.sh"
VALIDATION_SCRIPT="${SCRIPT_DIR}/validate_outputs.sh"

# Scientific defaults
THREADS="${THREADS:-4}"
RAREFACTION_DEPTH="${RAREFACTION_DEPTH:-10000}"
SEED="${SEED:-6610}"
MIN_PREVALENCE="${MIN_PREVALENCE:-0.1}"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

die() {
    log "ERROR: $*" >&2
    exit 1
}

main() {
    if [[ "$#" -ne 3 ]]; then
        die "Usage: $0 <samplesheet> <reference> <output-directory>"
    fi

    local samplesheet="$1"
    local reference="$2"
    local output_dir="$3"

    # Validate required inputs
    [[ -s "$samplesheet" && -r "$samplesheet" ]] \
        || die "Invalid samplesheet: $samplesheet"

    [[ -s "$reference" && -r "$reference" ]] \
        || die "Invalid reference: $reference"

    [[ -f "$PIPELINE_SCRIPT" ]] \
        || die "Pipeline script not found: $PIPELINE_SCRIPT"

    [[ -f "$VALIDATION_SCRIPT" ]] \
        || die "Validation script not found: $VALIDATION_SCRIPT"

    # Prevent stale results from passing validation
    mkdir -p "$output_dir"

    [[ -z "$(find "$output_dir" -mindepth 1 -print -quit)" ]] \
        || die "Output directory must be empty: $output_dir"

    log "========================================"
    log "16S-BV END-TO-END SMOKE TEST"
    log "========================================"

    log "Samplesheet: $samplesheet"
    log "Reference: $reference"
    log "Output directory: $output_dir"
    log "Threads: $THREADS"
    log "Rarefaction depth: $RAREFACTION_DEPTH"
    log "Random seed: $SEED"
    log "Minimum prevalence: $MIN_PREVALENCE"

    local start_time
    local end_time

    start_time=$(date +%s)

    # Execute the complete scientific pipeline
    bash "$PIPELINE_SCRIPT" \
        --samplesheet "$samplesheet" \
        --reference "$reference" \
        --output-dir "$output_dir" \
        --threads "$THREADS" \
        --rarefaction-depth "$RAREFACTION_DEPTH" \
        --seed "$SEED" \
        --min-prevalence "$MIN_PREVALENCE"

    log "Scientific pipeline completed successfully"

    # Validate generated outputs
    bash "$VALIDATION_SCRIPT" "$output_dir"

    end_time=$(date +%s)

    log "========================================"
    log "END-TO-END SMOKE TEST PASSED"
    log "Duration: $((end_time - start_time)) seconds"
    log "Results: $output_dir"
    log "========================================"
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi