#!/usr/bin/env bash

set -euo pipefail

echo "========================================"
echo "AWS Infrastructure Test"
echo "========================================"

: "${S3_BUCKET:?S3_BUCKET is required}"
: "${AWS_BATCH_JOB_ID:?AWS_BATCH_JOB_ID is required}"

echo "Checking AWS CLI..."
aws --version

echo "Checking AWS identity..."
aws sts get-caller-identity

echo "Checking S3 input access..."

aws s3 cp \
    "s3://${S3_BUCKET}/input/infrastructure-test/test.txt" \
    /tmp/input-test.txt

echo "Verifying downloaded file..."

grep -Fxq "16s-bv infrastructure test" \
    /tmp/input-test.txt

echo "PASS: S3 input read"

echo "Testing S3 output access..."

OUTPUT_URI="s3://${S3_BUCKET}/results/infrastructure-test/${AWS_BATCH_JOB_ID}/test-result.txt"

echo "Infrastructure test successful" \
    > /tmp/test-result.txt

aws s3 cp /tmp/test-result.txt "$OUTPUT_URI"

echo "PASS: S3 output write"

echo "Verifying uploaded result..."

aws s3 cp "$OUTPUT_URI" /tmp/downloaded-result.txt

cmp /tmp/test-result.txt /tmp/downloaded-result.txt

echo "PASS: S3 output verification"

echo "========================================"
echo "ALL INFRASTRUCTURE TESTS PASSED"
echo "========================================"