#!/usr/bin/env python3
"""Step 5 on a small pretend SILVA.  python3 tests/test_step5_reference.py  (needs cutadapt and vsearch)"""
import os
import random
import shutil
import subprocess
import sys
import tempfile

BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin")
sys.path.insert(0, BIN)
from build_reference import consensus, genus_of  # noqa: E402

# The parts that need no tools.
assert genus_of("Bacteria;Firmicutes;Bacilli;Lactobacillales;Lactobacillaceae;Lactobacillus;Lactobacillus gasseri") == \
    ("Lactobacillus", "Bacteria;Firmicutes;Bacilli;Lactobacillales;Lactobacillaceae;Lactobacillus")
assert genus_of("Bacteria;Firmicutes;Clostridia;Lachnospirales;Lachnospiraceae;uncultured bacterium") == (None, None)
assert genus_of("Eukaryota;Amorphea;Obazoa;Opisthokonta;Holozoa;Choanozoa;Metazoa;Homo sapiens") == (None, None)
assert genus_of("Bacteria;Firmicutes;Clostridia;Lachnospirales;Lachnospiraceae;uncultured;bacterium")[0] == \
    "Lachnospiraceae (uncultured)"
assert genus_of("Bacteria;Firmicutes;Clostridia;Oscillospirales;Unknown Family;Incertae Sedis;x")[0] == \
    "Oscillospirales (Incertae Sedis)"
assert consensus(["A", "A", "A", "A", "B"]) == "A"            # 80 %
assert consensus(["A", "A", "A", "B"]) == "unassigned"        # 75 %
assert consensus(["A", "A", "A", "A", None]) == "A"           # a record without a genus counts against
assert consensus([None, None]) == "unassigned"

if not (shutil.which("cutadapt") and shutil.which("vsearch")):
    sys.exit("test_step5: the parts without tools pass; the rest needs cutadapt and vsearch")

random.seed(1)
F, R = "CCUACGGGAGGCAGCAG", "GGAUUAGAUACCCUGGUAGUC"   # 319F and 806R's reverse complement, as RNA
def insert():
    return "".join(random.choice("ACGU") for _ in range(80))
def lineage(family, genus):
    return f"Bacteria;Phylum;Class;Order;{family};{genus};species"
A, B, C, E = insert(), insert(), insert(), insert()
records = [  # (id, region, taxonomy)
    ("a1", A, lineage("Lactobacillaceae", "Lactobacillus")),
    ("a2", A, lineage("Lactobacillaceae", "Lactobacillus")),
    ("b1", B, lineage("Bifidobacteriaceae", "Gardnerella")),
    ("b2", B, lineage("Bifidobacteriaceae", "Gardnerella")),
    ("b3", B, lineage("Bifidobacteriaceae", "Gardnerella")),
    ("b4", B, lineage("Bifidobacteriaceae", "Gardnerella")),
    ("b5", B, lineage("Bifidobacteriaceae", "Bifidobacterium")),
    ("c1", C, lineage("Prevotellaceae", "Prevotella")),
    ("c2", C, lineage("Bacteroidaceae", "Bacteroides")),
    ("e1", E, lineage("Lachnospiraceae", "uncultured")),
]
d = tempfile.mkdtemp()
p = lambda name: os.path.join(d, name)
with open(p("silva.fasta"), "w") as f:
    for rid, region, tax in records:
        f.write(f">{rid} {tax}\nAGAGUUUGAUC{F}{region}{R}CUUGUACACACC\n")
    f.write(f">d1 {lineage('Lactobacillaceae', 'Lactobacillus')}\nAGAGUUUGAUC{F}{insert()}CUUGUACACACC\n")  # no 806R

subprocess.run([sys.executable, os.path.join(BIN, "build_reference.py"), p("silva.fasta"),
                p("reference.fasta"), p("reference_taxonomy.tsv")], check=True)

with open(p("reference.fasta")) as f:
    lines = f.read().splitlines()
ref = dict(zip(lines[1::2], lines[0::2]))   # sequence -> header
assert len(ref) == 4, ref                    # A, B, C, E; d1 dropped
dna = lambda s: s.replace("U", "T")
assert ref[dna(A)].endswith(";genus=Lactobacillus")
assert ref[dna(B)].endswith(";genus=Gardnerella")       # 4 of 5 = 80 %
assert ref[dna(C)].endswith(";genus=unassigned")        # 1 of 2
assert ref[dna(E)].endswith(";genus=Lachnospiraceae (uncultured)")
assert not any(F.replace("U", "T") in s for s in ref)   # primers removed

with open(p("reference_taxonomy.tsv")) as f:
    rows = [line.rstrip("\n").split("\t") for line in f]
assert rows[0] == ["genus", "lineage"]
tax = dict(rows[1:])
assert set(tax) == {"Lactobacillus", "Gardnerella", "Lachnospiraceae (uncultured)"}
assert tax["Gardnerella"] == "Bacteria;Phylum;Class;Order;Bifidobacteriaceae;Gardnerella"
print("step 5 ok: U to T, region cut, distinct sequences, 80 % genus, uncultured labelled")
