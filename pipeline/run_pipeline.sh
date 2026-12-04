#!/usr/bin/env bash

# Resolve pipeline directories
PIPELINE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${PIPELINE_DIR}/bin"
DATA_DIR="${PIPELINE_DIR}/data"

# Default parameters
SAMPLESHEET=""
REFERENCE=""
OUTPUT_DIR=""
THREADS=4
RAREFACTION_DEPTH=10000
SEED=6610
MIN_PREVALENCE=0.1

# Display usage information
usage() {
    cat <<EOF
Usage: bash pipeline/run_pipeline.sh [options]

Required arguments:
  --samplesheet FILE    Sample metadata CSV
  --fastq-dir DIR       Directory containing paired FASTQ files
  --reference FILE      SILVA reference FASTA
  --output-dir DIR      Pipeline output directory

Optional arguments:
  --threads INT         Number of threads (default: 4)
  --help                Display this help message

EOF
}

# Error handling
die() {
    echo "ERROR: $*" >&2
    exit 1
}

run_step() {
    local step_number="$1"
    local step_name="$2"
    local step_function="$3"
    local start_time
    local end_time

    CURRENT_STEP="Step ${step_number}: ${step_name}"

    start_time=$(date +%s)

    echo
    echo "========================================"
    log "START: $CURRENT_STEP"
    echo "========================================"

    "$step_function"

    end_time=$(date +%s)

    log "COMPLETE: $CURRENT_STEP"
    log "Duration: $((end_time - start_time)) seconds"
}


# Step 1: Validate samplesheet
validate_samplesheet() {
    log "Validating samplesheet"

    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$BIN_DIR/check_samplesheet.py"

    python3 "$BIN_DIR/check_samplesheet.py" \
        "$SAMPLESHEET"

    log "PASS: Samplesheet validation completed"
}
# Step 2: FastQC
run_fastqc() {
    log "Running FastQC quality assessment"

    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$BIN_DIR/run_fastqc.py"

    python3 "$BIN_DIR/run_fastqc.py" \
        "$SAMPLESHEET" \
        "$QC_DIR/fastqc" \
        "$THREADS"

    log "FastQC reports: $QC_DIR/fastqc"
}

# Step 3: Cutadapt primer trimming
trim_primers() {
    log "Trimming primers and filtering reads"

    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$BIN_DIR/trim_primers.py"

    python3 "$BIN_DIR/trim_primers.py" \
        "$SAMPLESHEET" \
        "$TRIMMED_DIR" \
        "$TRIM_COUNTS" \
        "$THREADS"

    require_nonempty_file "$TRIM_COUNTS"

    log "Trimmed reads: $TRIMMED_DIR"
    log "Trimming statistics: $TRIM_COUNTS"
}

# Step 4: VSEARCH merging and filtering
merge_and_filter_reads() {
    log "Merging paired reads and applying quality filters"

    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$TRIM_COUNTS"
    require_nonempty_file "$BIN_DIR/merge_pairs.py"

    python3 "$BIN_DIR/merge_pairs.py" \
        "$SAMPLESHEET" \
        "$TRIMMED_DIR" \
        "$MERGED_DIR" \
        "$MERGE_COUNTS" \
        "$THREADS"


    require_nonempty_file "$MERGE_COUNTS"

    log "Merged reads: $MERGED_DIR"
    log "Merging statistics: $MERGE_COUNTS"

    prepare_assignment_inputs
}

# Prepare merged sample inputs for genus assignment
prepare_assignment_inputs() {
    log "Preparing inputs for genus assignment"

    local sample_ids
    local sample_id
    local merged_file

    ASSIGNMENT_INPUTS=()

    sample_ids=$(python3 - "$SAMPLESHEET" <<'PY'
import csv
import sys

with open(sys.argv[1], newline="", encoding="utf-8-sig") as file:
    for row in csv.DictReader(file):
        print(row["sample_id"])
PY
    )

    [[ -n "$sample_ids" ]] \
        || die "No samples found in samplesheet"

    while IFS= read -r sample_id; do
        merged_file="${MERGED_DIR}/${sample_id}.fasta"

        require_file "$merged_file"

        ASSIGNMENT_INPUTS+=("${sample_id}=${merged_file}")

    done <<< "$sample_ids"

    log "Prepared ${#ASSIGNMENT_INPUTS[@]} samples for genus assignment"
}

# Step 5: Build SILVA reference
build_reference() {
    log "Building SILVA reference database"

    require_nonempty_file "$REFERENCE"
    require_nonempty_file "$BIN_DIR/build_reference.py"

    python3 "$BIN_DIR/build_reference.py" \
        "$REFERENCE" \
        "$REFERENCE_FASTA" \
        "$REFERENCE_TAXONOMY" \
        "$THREADS"

    require_nonempty_file "$REFERENCE_FASTA"
    require_nonempty_file "$REFERENCE_TAXONOMY"

    log "Reference FASTA: $REFERENCE_FASTA"
    log "Reference taxonomy: $REFERENCE_TAXONOMY"
}

# Step 6: Assign genera
assign_genera() {
    log "Assigning genera to filtered reads"

    require_nonempty_file "$REFERENCE_FASTA"
    require_nonempty_file "$BIN_DIR/assign_genera.py"

    if [[ ${#ASSIGNMENT_INPUTS[@]} -eq 0 ]]; then
        die "No filtered samples available for genus assignment"
    fi

    python3 "$BIN_DIR/assign_genera.py" \
        "$REFERENCE_FASTA" \
        "$ASSIGNMENTS" \
        "$THREADS" \
        "${ASSIGNMENT_INPUTS[@]}"

    require_nonempty_file "$ASSIGNMENTS"

    log "Genus assignments: $ASSIGNMENTS"
}

# Step 7: Count genera
count_genera() {
    log "Generating genus abundance counts"

    require_nonempty_file "$ASSIGNMENTS"
    require_nonempty_file "$REFERENCE_TAXONOMY"
    require_nonempty_file "$BIN_DIR/count_genera.py"

    python3 "$BIN_DIR/count_genera.py" \
        "$ASSIGNMENTS" \
        "$REFERENCE_TAXONOMY" \
        "$GENUS_COUNTS" \
        "$SAMPLE_ASSIGNED"

    require_nonempty_file "$GENUS_COUNTS"
    require_nonempty_file "$SAMPLE_ASSIGNED"

    log "Genus counts: $GENUS_COUNTS"
    log "Sample assignment summary: $SAMPLE_ASSIGNED"

    # Generate per-sample QC summary
    log "Generating per-sample QC summary"

    python3 "$BIN_DIR/build_sample_qc.py" \
        "$SAMPLESHEET" \
        "$ANALYSIS_DIR/trim_counts.tsv" \
        "$ANALYSIS_DIR/merge_counts.tsv" \
        "$SAMPLE_ASSIGNED" \
        "$ANALYSIS_DIR/sample_qc.tsv"

    require_nonempty_file "$ANALYSIS_DIR/sample_qc.tsv"

    log "Sample QC summary: $ANALYSIS_DIR/sample_qc.tsv"
}

# Step 8: Rarefaction
rarefy_counts() {
    log "Rarefying genus counts"

    require_nonempty_file "$GENUS_COUNTS"
    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$BIN_DIR/rarefy.py"

    python3 "$BIN_DIR/rarefy.py" \
        "$GENUS_COUNTS" \
        "$SAMPLESHEET" \
        "$RAREFIED_COUNTS" \
        "$EXCLUDED_SAMPLES" \
        "$RAREFACTION_DEPTH" \
        "$SEED"

    require_nonempty_file "$RAREFIED_COUNTS"
    require_file "$EXCLUDED_SAMPLES"

    log "Rarefied counts: $RAREFIED_COUNTS"
    log "Excluded samples: $EXCLUDED_SAMPLES"
}

# Step 9: Shannon diversity
calculate_shannon() {
    log "Calculating Shannon alpha diversity"

    require_nonempty_file "$RAREFIED_COUNTS"
    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$BIN_DIR/shannon_diversity.py"

    python3 "$BIN_DIR/shannon_diversity.py" \
        "$RAREFIED_COUNTS" \
        "$SAMPLESHEET" \
        "$SHANNON_DIVERSITY" \
        "$STATISTICAL_TESTS" \
        --depth "$RAREFACTION_DEPTH"

    require_nonempty_file "$SHANNON_DIVERSITY"
    require_nonempty_file "$STATISTICAL_TESTS"

    log "Shannon diversity: $SHANNON_DIVERSITY"
    log "Statistical tests: $STATISTICAL_TESTS"
}

# Step 10: Community comparison
compare_communities() {
    require_nonempty_file "$BIN_DIR/community_diversity.py"
    require_nonempty_file "$RAREFIED_COUNTS"
    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$SHANNON_DIVERSITY"
    require_nonempty_file "$STATISTICAL_TESTS"

    python3 "$BIN_DIR/community_diversity.py" \
        "$RAREFIED_COUNTS" \
        "$SAMPLESHEET" \
        "$SHANNON_DIVERSITY" \
        "$STATISTICAL_TESTS" \
        --depth "$RAREFACTION_DEPTH" \
        --seed "$SEED" \
        --permutations 999 \
        --distances-out "$BRAY_CURTIS_DISTANCES" \
        --ordination-out "$PCOA_ORDINATION"

    require_nonempty_file "$SHANNON_DIVERSITY"
    require_nonempty_file "$STATISTICAL_TESTS"
    require_nonempty_file "$BRAY_CURTIS_DISTANCES"
    require_nonempty_file "$PCOA_ORDINATION"
}

# Step 11: Differential genera
calculate_differential_genera() {
    log "Performing differential genus analysis"

    require_nonempty_file "$GENUS_COUNTS"
    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$SAMPLE_ASSIGNED"
    require_nonempty_file "$BIN_DIR/differential_genera.py"

    python3 "$BIN_DIR/differential_genera.py" \
        "$GENUS_COUNTS" \
        "$SAMPLESHEET" \
        "$SAMPLE_ASSIGNED" \
        "$DIFFERENTIAL_GENERA" \
        --min-prevalence "$MIN_PREVALENCE"

    require_nonempty_file "$DIFFERENTIAL_GENERA"

    log "Differential genera: $DIFFERENTIAL_GENERA"
}

# Step 12: Control validation
check_controls() {
    log "Evaluating mock communities and negative controls"

    require_nonempty_file "$GENUS_COUNTS"
    require_nonempty_file "$SAMPLE_ASSIGNED"
    require_nonempty_file "$SAMPLESHEET"
    require_nonempty_file "$MOCK_EXPECTED_GENERA"
    require_nonempty_file "$BIN_DIR/check_controls.py"

    python3 "$BIN_DIR/check_controls.py" \
        "$GENUS_COUNTS" \
        "$SAMPLE_ASSIGNED" \
        "$SAMPLESHEET" \
        "$MOCK_EXPECTED_GENERA" \
        "$CONTROLS"

    require_nonempty_file "$CONTROLS"

    log "Control validation results: $CONTROLS"
}

# Step 13: MultiQC
run_multiqc() {
    command -v multiqc >/dev/null 2>&1 \
        || die "MultiQC is not installed"

    [[ -d "$QC_DIR/fastqc" ]] \
        || die "FastQC output directory not found"

    log "Aggregating quality control reports"

    multiqc \
        "$QC_DIR" \
        "$TRIMMED_DIR" \
        "$MERGED_DIR" \
        "$LOG_DIR" \
        --outdir "$MULTIQC_DIR" \
        --filename multiqc_report.html \
        --require-logs \
        --module fastqc \
        --module cutadapt \
        --force

    require_nonempty_file "$MULTIQC_REPORT"

    log "MultiQC report: $MULTIQC_REPORT"
}

# Logging
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

# Verify that a required file exists and is readable
require_file() {
    local file="$1"

    [[ -f "$file" && -r "$file" ]] || {
        echo "ERROR: Required file missing or unreadable: $file" >&2
        return 1
    }
}

# Verify that a required file is not empty
require_nonempty_file() {
    local file="$1"

    require_file "$file"

    [[ -s "$file" ]] || {
        echo "ERROR: Required file is empty: $file" >&2
        return 1
    }
}


handle_error() {
    local exit_code="$1"
    local line_number="$2"

    echo "========================================" >&2
    echo "PIPELINE FAILED" >&2
    echo "Step: $CURRENT_STEP" >&2
    echo "Line: $line_number" >&2
    echo "Exit code: $exit_code" >&2
    echo "========================================" >&2

    exit "$exit_code"
}


# Parse command-line arguments
main() {
    set -Eeuo pipefail
    CURRENT_STEP="Initialization"
    PIPELINE_START=$(date +%s)

    trap 'handle_error "$?" "$LINENO"' ERR

    while [[ $# -gt 0 ]]; do
        case "$1" in
            --samplesheet|--reference|--output-dir|--threads|--rarefaction-depth|--seed|--min-prevalence)
                [[ $# -ge 2 && -n "$2" && "$2" != --* ]] \
                    || die "Missing value for $1"

                case "$1" in
                    --samplesheet) SAMPLESHEET="$2" ;;
                    --reference) REFERENCE="$2" ;;
                    --output-dir) OUTPUT_DIR="$2" ;;
                    --threads) THREADS="$2" ;;
                    --rarefaction-depth) RAREFACTION_DEPTH="$2" ;;
                    --seed) SEED="$2" ;;
                    --min-prevalence) MIN_PREVALENCE="$2" ;;
                esac

                shift 2
                ;;
            --help|-h)
                usage
                exit 0
                ;;
            *)
                die "Unknown argument: $1"
                ;;
        esac
    done


    # Validate required arguments
    [[ -n "$SAMPLESHEET" ]] || die "--samplesheet is required"
    [[ -n "$REFERENCE" ]] || die "--reference is required"
    [[ -n "$OUTPUT_DIR" ]] || die "--output-dir is required"

    # Validate input files and directories
    [[ -f "$SAMPLESHEET" && -r "$SAMPLESHEET" && -s "$SAMPLESHEET" ]] \
        || die "Invalid samplesheet: $SAMPLESHEET"

    [[ -f "$REFERENCE" && -r "$REFERENCE" && -s "$REFERENCE" ]] \
        || die "Invalid reference file: $REFERENCE"

    [[ "$THREADS" =~ ^[1-9][0-9]*$ ]] \
        || die "Threads must be a positive integer"

    [[ "$RAREFACTION_DEPTH" =~ ^[1-9][0-9]*$ ]] \
        || die "--rarefaction-depth must be a positive integer"

    [[ "$SEED" =~ ^[0-9]+$ ]] \
        || die "--seed must be a nonnegative integer"

    [[ "$MIN_PREVALENCE" =~ ^(0([.][0-9]+)?|1([.]0+)?)$ ]] \
        || die "--min-prevalence must be a number between 0 and 1"

    # Resolve absolute input paths
    SAMPLESHEET="$(realpath "$SAMPLESHEET")"
    REFERENCE="$(realpath "$REFERENCE")"

    # Create output directory
    mkdir -p "$OUTPUT_DIR"
    OUTPUT_DIR="$(realpath "$OUTPUT_DIR")"

    # Define output subdirectories
    QC_DIR="${OUTPUT_DIR}/qc"
    TRIMMED_DIR="${OUTPUT_DIR}/trimmed"
    MERGED_DIR="${OUTPUT_DIR}/merged"
    REF_DIR="${OUTPUT_DIR}/reference"
    ANALYSIS_DIR="${OUTPUT_DIR}/analysis"
    LOG_DIR="${OUTPUT_DIR}/logs"
    MULTIQC_DIR="${OUTPUT_DIR}/multiqc"
    MULTIQC_REPORT="${MULTIQC_DIR}/multiqc_report.html"


    # Step 3: Primer trimming outputs
    TRIM_COUNTS="${ANALYSIS_DIR}/trim_counts.tsv"

    # Step 4: Merging and filtering outputs
    MERGE_COUNTS="${ANALYSIS_DIR}/merge_counts.tsv"

    # Step 5: Reference building outputs
    REFERENCE_FASTA="${REF_DIR}/reference.fasta"
    REFERENCE_TAXONOMY="${REF_DIR}/reference_taxonomy.tsv"

    # Step 6: Genus assignment outputs
    ASSIGNMENTS="${ANALYSIS_DIR}/assignments.tsv"

    # Step 7: Genus counting outputs
    GENUS_COUNTS="${ANALYSIS_DIR}/genus_counts.tsv"
    SAMPLE_ASSIGNED="${ANALYSIS_DIR}/sample_assigned.tsv"
    SAMPLE_QC="${ANALYSIS_DIR}/sample_qc.tsv"

    # Step 8: Rarefaction outputs
    RAREFIED_COUNTS="${ANALYSIS_DIR}/genus_counts_rarefied.tsv"
    EXCLUDED_SAMPLES="${ANALYSIS_DIR}/rarefaction_excluded.tsv"

    # Step 9: Shannon diversity outputs
    SHANNON_DIVERSITY="${ANALYSIS_DIR}/diversity.tsv"
    STATISTICAL_TESTS="${ANALYSIS_DIR}/tests.tsv"

    # Step 10: Community comparison outputs
    BRAY_CURTIS_DISTANCES="${ANALYSIS_DIR}/bray_curtis_distances.tsv"
    PCOA_ORDINATION="${ANALYSIS_DIR}/pcoa_ordination.tsv"

    # Step 11: Differential genera outputs
    DIFFERENTIAL_GENERA="${ANALYSIS_DIR}/differential_genera.tsv"

    # Step 12: Control validation inputs and outputs
    MOCK_EXPECTED_GENERA="${DATA_DIR}/mock_expected_genera.txt"
    CONTROLS="${ANALYSIS_DIR}/controls.tsv"

    # Pipeline execution log
    PIPELINE_LOG="${LOG_DIR}/pipeline.log"

    # Sample-specific FASTQ collections
    declare -a SAMPLE_IDS=()
    declare -a ASSIGNMENT_INPUTS=()

    mkdir -p \
        "$QC_DIR" \
        "$TRIMMED_DIR" \
        "$MERGED_DIR" \
        "$REF_DIR" \
        "$ANALYSIS_DIR" \
        "$LOG_DIR" \
        "$MULTIQC_DIR"

    # Capture standard output and errors in the pipeline log
    exec > >(tee "$PIPELINE_LOG") 2>&1

    # Display pipeline configuration
    echo "========================================"
    echo "16S BV Scientific Pipeline"
    echo "========================================"

    log "Samplesheet: $SAMPLESHEET"
    log "Reference: $REFERENCE"
    log "Output directory: $OUTPUT_DIR"
    log "Threads: $THREADS"
    log "Rarefaction depth: $RAREFACTION_DEPTH"
    log "Random seed: $SEED"
    log "Minimum genus prevalence: $MIN_PREVALENCE"
    log "Threads: $THREADS"
    log "Rarefaction depth: $RAREFACTION_DEPTH"
    log "Random seed: $SEED"
    log "Minimum prevalence: $MIN_PREVALENCE"

    log "PASS: Initial input validation"
    log "PASS: Output directories created"
    log "Initialization complete"
    log "Starting scientific pipeline"

    # Execute scientific pipeline
    run_step 1 "Validate samplesheet" validate_samplesheet

    run_step 2 "FastQC quality assessment" run_fastqc

    run_step 3 "Cutadapt primer trimming" trim_primers

    run_step 4 "VSEARCH merging and filtering" merge_and_filter_reads

    run_step 5 "Build SILVA reference" build_reference

    run_step 6 "Assign genera" assign_genera

    run_step 7 "Count genera" count_genera

    run_step 8 "Rarefaction" rarefy_counts

    run_step 9 "Shannon diversity" calculate_shannon

    run_step 10 "Community comparison" compare_communities

    run_step 11 "Differential genera" calculate_differential_genera

    run_step 12 "Control validation" check_controls

    run_step 13 "MultiQC reporting" run_multiqc

    # Pipeline completion
    PIPELINE_END=$(date +%s)
    TOTAL_DURATION=$((PIPELINE_END - PIPELINE_START))

    echo
    echo "========================================"
    echo "PIPELINE COMPLETED SUCCESSFULLY"
    echo "========================================"

    log "Total duration: $TOTAL_DURATION seconds"
    log "Results directory: $OUTPUT_DIR"

    return 0
}

# Execute the pipeline only when invoked directly
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi