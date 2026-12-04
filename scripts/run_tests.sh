#!/usr/bin/env bash

set -euo pipefail

# Navigate to the repository root
cd "$(dirname "${BASH_SOURCE[0]}")/.."

TEST_DIR="pipeline/tests"

# Verify the test directory exists
if [[ ! -d "$TEST_DIR" ]]; then
    echo "ERROR: Test directory not found: $TEST_DIR"
    exit 1
fi

# Discover all test scripts
shopt -s nullglob
tests=("$TEST_DIR"/test_*.py)

if [[ ${#tests[@]} -eq 0 ]]; then
    echo "ERROR: No test scripts found."
    exit 1
fi

passed=0
failed=0

echo "========================================"
echo "Running pipeline tests"
echo "Discovered ${#tests[@]} test scripts"
echo "========================================"

for test in "${tests[@]}"; do
    echo
    echo "Running: $test"

    if python3 "$test"; then
        echo "PASS: $test"
        passed=$((passed + 1))
    else
        echo "FAIL: $test"
        failed=$((failed + 1))
    fi
done

echo
echo "========================================"
echo "Test Summary"
echo "Total:  ${#tests[@]}"
echo "Passed: $passed"
echo "Failed: $failed"
echo "========================================"

if [[ $failed -gt 0 ]]; then
    exit 1
fi

exit 0