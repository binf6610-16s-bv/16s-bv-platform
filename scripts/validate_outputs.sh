#!/usr/bin/env bash

set -Eeuo pipefail

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

die() {
    log "ERROR: $*" >&2
    exit 1
}

main() {
    if [[ "$#" -ne 1 ]]; then
        die "Usage: $0 <output-directory>"
    fi

    local output_dir="$1"

    [[ -d "$output_dir" ]] \
        || die "Output directory not found: $output_dir"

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
        [[ -f "${output_dir}/${file}" ]] \
            || die "Missing required output: $file"

        if [[ "$file" != "analysis/rarefaction_excluded.tsv" ]]; then
            [[ -s "${output_dir}/${file}" ]] \
                || die "Empty required output: $file"
        fi

        log "PASS: $file"
    done

    log "All required outputs validated"
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi