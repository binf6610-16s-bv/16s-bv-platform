#!/usr/bin/env python3
"""Step 1: check the samplesheet before anything runs.

    check_samplesheet.py samplesheet.csv

samplesheet.csv  sample_id, biosample, run, fastq_1, fastq_2, group, sample_type
                 fastq_1 and fastq_2 are relative to the samplesheet's own folder (or absolute).

The samplesheet is refused, with every problem named, when
  - a column is missing, or a row has more or fewer fields than the header, or an empty field;
  - a sample_id appears twice;
  - a group is not one of the six known groups;
  - a FASTQ file does not exist;
  - bv or no_bv holds fewer than two swabs (the comparison needs both groups).
Exit status 0 and a one-line summary when the samplesheet is good; 1 and the list of problems otherwise.
"""
import csv
import os
import sys
from collections import Counter

COLUMNS = ["sample_id", "biosample", "run", "fastq_1", "fastq_2", "group", "sample_type"]
GROUPS = {"bv", "no_bv", "bv_unknown", "mock_even", "mock_staggered", "negative_control"}
COMPARED = ("bv", "no_bv")
MIN_PER_GROUP = 2


def check(path):
    """Return (problems, rows) for the samplesheet at path."""
    if not os.path.isfile(path):
        return [f"no samplesheet at {path}"], []
    base = os.path.dirname(os.path.abspath(path))
    with open(path, newline="") as fh:
        table = [r for r in csv.reader(fh) if any(field.strip() for field in r)]
    if not table:
        return [f"{path} is empty"], []

    header = [h.strip() for h in table[0]]
    problems = [f"missing column: {c}" for c in COLUMNS if c not in header]
    if problems:
        return problems, []

    rows = []
    for line, fields in enumerate(table[1:], start=2):
        if len(fields) != len(header):
            problems.append(f"line {line}: {len(fields)} fields, the header has {len(header)}")
            continue
        row = {h: f.strip() for h, f in zip(header, fields)}
        name = row["sample_id"] or f"line {line}"
        for c in COLUMNS:
            if not row[c]:
                problems.append(f"{name}: empty {c}")
        if row["group"] and row["group"] not in GROUPS:
            problems.append(f"{name}: unknown group '{row['group']}' (known: {', '.join(sorted(GROUPS))})")
        for c in ("fastq_1", "fastq_2"):
            if row[c]:
                f = row[c] if os.path.isabs(row[c]) else os.path.join(base, row[c])
                if not os.path.isfile(f):
                    problems.append(f"{name}: {c} not found: {row[c]}")
        rows.append(row)

    for sample_id, n in Counter(r["sample_id"] for r in rows if r["sample_id"]).items():
        if n > 1:
            problems.append(f"sample_id {sample_id} appears {n} times")
    groups = Counter(r["group"] for r in rows)
    for g in COMPARED:
        if groups[g] < MIN_PER_GROUP:
            problems.append(f"group {g} has {groups[g]} swab(s); the comparison needs at least {MIN_PER_GROUP}")
    return problems, rows


def main(argv):
    if len(argv) != 1:
        sys.exit("usage: check_samplesheet.py samplesheet.csv")
    problems, rows = check(argv[0])
    if problems:
        print(f"check_samplesheet: {argv[0]} refused, {len(problems)} problem(s):", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    groups = Counter(r["group"] for r in rows)
    print(f"check_samplesheet: {argv[0]} ok: {len(rows)} samples ("
          + ", ".join(f"{g} {n}" for g, n in sorted(groups.items())) + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
