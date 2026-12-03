#!/usr/bin/env python3
"""Step 6: name each read's genus with vsearch.

    assign_genera.py reference.fasta assignments.tsv threads SAMPLE_ID=merged.fastq[.gz] [...]

reference.fasta  from step 5: ">r000001;genus=<genus>"
merged reads     step 4's merged reads of one sample, FASTQ or FASTA
assignments.tsv  sample_id, read_id, genus ("unassigned" when there's no match >= 97 %), identity

Each read takes the genus of its best match at 97 % identity or more (vsearch --usearch_global).
A read without such a match, or whose best match is a reference sequence without a genus, is "unassigned".
"""
import os
import subprocess
import sys
import tempfile

MIN_ID = "0.97"
MAXACCEPTS, MAXREJECTS = "10", "100"  # look at several candidates, so the best match is found (Decision record)
UNASSIGNED = "unassigned"


def read_id(label):
    return label.split()[0]


def genus_of_target(target):
    return target.split(";genus=", 1)[1] if ";genus=" in target else UNASSIGNED


def fasta_labels(path):
    with open(path) as f:
        return [line[1:].rstrip("\n") for line in f if line.startswith(">")]


def assign(reference, sample_id, reads, threads, tmp):
    hits, nomatch = os.path.join(tmp, f"{sample_id}.hits.tsv"), os.path.join(tmp, f"{sample_id}.nomatch.fasta")
    cmd = ["vsearch", "--usearch_global", reads, "--db", reference, "--id", MIN_ID, "--strand", "plus",
           "--maxaccepts", MAXACCEPTS, "--maxrejects", MAXREJECTS, "--maxhits", "1", "--notrunclabels",
           "--threads", str(threads), "--userout", hits, "--userfields", "query+target+id",
           "--notmatched", nomatch, "--quiet"]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit("assign_genera: vsearch is not installed")
    except subprocess.CalledProcessError as e:
        sys.exit(f"assign_genera: vsearch failed on {sample_id}:\n{e.stderr}")
    rows = []
    with open(hits) as f:
        for line in f:
            query, target, identity = line.rstrip("\n").split("\t")
            rows.append((sample_id, read_id(query), genus_of_target(target), identity))
    rows += [(sample_id, read_id(label), UNASSIGNED, "") for label in fasta_labels(nomatch)]
    return rows


def main(reference, out, threads, *samples):
    if not samples:
        sys.exit("assign_genera: give at least one SAMPLE_ID=merged_reads")
    tmp = tempfile.mkdtemp(prefix="assign_genera_")
    with open(out, "w") as f:
        f.write("sample_id\tread_id\tgenus\tidentity\n")
        for arg in samples:
            sample_id, sep, reads = arg.partition("=")
            if not sep or not os.path.exists(reads):
                sys.exit(f"assign_genera: {arg!r} is not SAMPLE_ID=existing_file")
            rows = assign(reference, sample_id, reads, threads, tmp)
            f.writelines("\t".join(r) + "\n" for r in rows)
            n_named = sum(r[2] != UNASSIGNED for r in rows)
            print(f"assign_genera: {sample_id}: {len(rows)} reads, {n_named} assigned")


if __name__ == "__main__":
    if len(sys.argv) < 5:
        sys.exit(__doc__.strip().splitlines()[2].strip())
    main(*sys.argv[1:])
