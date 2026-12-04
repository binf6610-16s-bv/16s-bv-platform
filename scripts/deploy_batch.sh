#!/usr/bin/env bash

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

JOB_DEFINITION_TEMPLATE="${PROJECT_DIR}/aws/job-definition.json"
RENDER_SCRIPT="${SCRIPT_DIR}/render_job_definition.py"

POLL_INTERVAL="${POLL_INTERVAL:-30}"
MAX_WAIT_SECONDS="${MAX_WAIT_SECONDS:-18000}"

WORK_DIR=""
RENDERED_JOB_DEFINITION=""
JOB_DEFINITION_ARN=""
JOB_ID=""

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
    log "AWS BATCH DEPLOYMENT FAILED"
    log "Line: $line_number"
    log "Exit code: $exit_code"
    log "========================================"

    exit "$exit_code"
}

cleanup() {
    local exit_code=$?

    trap - ERR

    if [[ -n "$WORK_DIR" && -d "$WORK_DIR" ]]; then
        if [[ "$WORK_DIR" == /tmp/16s-bv-deploy.* ]]; then
            rm -rf -- "$WORK_DIR" \
                || log "WARNING: Cleanup failed"
        fi
    fi

    return "$exit_code"
}

validate_configuration() {
    : "${AWS_REGION:?AWS_REGION is required}"
    : "${ECR_IMAGE_URI:?ECR_IMAGE_URI is required}"
    : "${EXECUTION_ROLE_ARN:?EXECUTION_ROLE_ARN is required}"
    : "${JOB_ROLE_ARN:?JOB_ROLE_ARN is required}"
    : "${RELEASE_TAG:?RELEASE_TAG is required}"
    : "${SMOKE_REFERENCE_KEY:?SMOKE_REFERENCE_KEY is required}"
    : "${BATCH_JOB_QUEUE:?BATCH_JOB_QUEUE is required}"
    : "${BATCH_JOB_DEFINITION:?BATCH_JOB_DEFINITION is required}"
    : "${GIT_COMMIT_SHA:?GIT_COMMIT_SHA is required}"

    command -v aws >/dev/null 2>&1 \
        || die "AWS CLI is not installed"

    command -v python3 >/dev/null 2>&1 \
        || die "Python is not installed"

    [[ -f "$JOB_DEFINITION_TEMPLATE" ]] \
        || die "Job definition template not found"

    [[ -f "$RENDER_SCRIPT" ]] \
        || die "Job definition renderer not found"

    [[ "$POLL_INTERVAL" =~ ^[1-9][0-9]*$ ]] \
        || die "POLL_INTERVAL must be a positive integer"

    [[ "$MAX_WAIT_SECONDS" =~ ^[1-9][0-9]*$ ]] \
        || die "MAX_WAIT_SECONDS must be a positive integer"

    [[ "$SMOKE_REFERENCE_KEY" == input/* ]] \
        || die "Smoke reference must be under input/"

    [[ "$SMOKE_REFERENCE_KEY" != */ ]] \
        || die "Smoke reference must identify a file"

    [[ "$RELEASE_TAG" =~ ^v[A-Za-z0-9_.-]*$ ]] \
        || die "Invalid release tag"

    [[ "$GIT_COMMIT_SHA" =~ ^[a-f0-9]{40}$ ]] \
        || die "Invalid Git commit SHA"

    log "PASS: Deployment configuration validated"
}

create_working_directory() {
    WORK_DIR="$(mktemp -d /tmp/16s-bv-deploy.XXXXXX)"

    RENDERED_JOB_DEFINITION="${WORK_DIR}/job-definition.json"

    log "PASS: Temporary deployment directory created"
}

render_job_definition() {
    log "Rendering AWS Batch job definition"

    python3 "$RENDER_SCRIPT" \
        --template "$JOB_DEFINITION_TEMPLATE" \
        --output "$RENDERED_JOB_DEFINITION"

    [[ -s "$RENDERED_JOB_DEFINITION" ]] \
        || die "Rendered job definition is missing or empty"

    python3 -m json.tool \
        "$RENDERED_JOB_DEFINITION" > /dev/null

    local rendered_name

    rendered_name=$(python3 -c '
import json
import sys

with open(sys.argv[1]) as file:
    print(json.load(file)["jobDefinitionName"])
' "$RENDERED_JOB_DEFINITION")

    [[ "$rendered_name" == "$BATCH_JOB_DEFINITION" ]] \
        || die "Job definition name does not match configuration"

    log "PASS: Job definition rendered and validated"
}

register_job_definition() {
    log "Registering AWS Batch job definition"

    JOB_DEFINITION_ARN=$(aws batch register-job-definition \
        --region "$AWS_REGION" \
        --cli-input-json "file://${RENDERED_JOB_DEFINITION}" \
        --query 'jobDefinitionArn' \
        --output text)

    if [[ ! "$JOB_DEFINITION_ARN" =~ ^arn:aws:batch:[^:]+:[0-9]{12}:job-definition/[^:]+:[0-9]+$ ]]; then
        die "Invalid job definition ARN returned"
    fi

    if [[ "$JOB_DEFINITION_ARN" != *":job-definition/${BATCH_JOB_DEFINITION}:"* ]]; then
        die "Unexpected registered job definition"
    fi

    local revision="${JOB_DEFINITION_ARN##*:}"

    log "Job definition: $BATCH_JOB_DEFINITION"
    log "Registered revision: $revision"

    log "PASS: Batch job definition registered"
}

submit_batch_job() {
    log "Submitting AWS Batch smoke test job"

    local job_name

    job_name="16s-bv-smoke-${RELEASE_TAG//./-}-${GITHUB_RUN_ID:-$(date +%s)}"

    JOB_ID=$(aws batch submit-job \
        --region "$AWS_REGION" \
        --job-name "$job_name" \
        --job-queue "$BATCH_JOB_QUEUE" \
        --job-definition "$JOB_DEFINITION_ARN" \
        --query 'jobId' \
        --output text)

    [[ -n "$JOB_ID" && "$JOB_ID" != "None" ]] \
        || die "AWS Batch did not return a job ID"

    log "Job name: $job_name"
    log "Job ID: $JOB_ID"

    log "PASS: Batch job submitted"
}

monitor_batch_job() {
    log "Monitoring AWS Batch job: $JOB_ID"

    local start_time
    local elapsed
    local status
    local reason
    local previous_status=""

    start_time=$(date +%s)

    while true; do
        elapsed=$(( $(date +%s) - start_time ))

        if (( elapsed >= MAX_WAIT_SECONDS )); then
            die "Maximum Batch monitoring time exceeded"
        fi

        status=$(aws batch describe-jobs \
            --region "$AWS_REGION" \
            --jobs "$JOB_ID" \
            --query 'jobs[0].status' \
            --output text)

        if [[ "$status" != "$previous_status" ]]; then
            log "Job status: $status"
            previous_status="$status"
        fi

        case "$status" in
            SUCCEEDED)
                log "PASS: Batch job completed successfully"
                log "Elapsed time: ${elapsed} seconds"
                return 0
                ;;

            FAILED)
                reason=$(aws batch describe-jobs \
                    --region "$AWS_REGION" \
                    --jobs "$JOB_ID" \
                    --query 'jobs[0].statusReason' \
                    --output text)

                log "Batch failure reason: $reason"

                die "AWS Batch job failed"
                ;;

            SUBMITTED|PENDING|RUNNABLE|STARTING|RUNNING)
                sleep "$POLL_INTERVAL"
                ;;

            *)
                die "Unexpected Batch job status: $status"
                ;;
        esac
    done
}

main() {
    trap 'handle_error "$?" "$LINENO"' ERR
    trap cleanup EXIT

    log "========================================"
    log "16S-BV AWS BATCH DEPLOYMENT"
    log "========================================"

    validate_configuration

    create_working_directory

    render_job_definition

    register_job_definition

    submit_batch_job

    monitor_batch_job

    log "========================================"
    log "AWS BATCH DEPLOYMENT SUCCESSFUL"
    log "Release: $RELEASE_TAG"
    log "Job ID: $JOB_ID"
    log "========================================"
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
