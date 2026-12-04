"""Read the samplesheet: one dict per row, with fastq_1 and fastq_2 as absolute paths.

Shared by steps 2-4. Paths in the samplesheet are relative to its own folder (or absolute).
Run check_samplesheet.py (step 1) first; this module assumes a good samplesheet.
"""
import csv
import os


def read_samplesheet(path):
    base = os.path.dirname(os.path.abspath(path))
    rows = []
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            row = {k.strip(): v.strip() for k, v in row.items()}
            for c in ("fastq_1", "fastq_2"):
                if not os.path.isabs(row[c]):
                    row[c] = os.path.join(base, row[c])
            rows.append(row)
    return rows
