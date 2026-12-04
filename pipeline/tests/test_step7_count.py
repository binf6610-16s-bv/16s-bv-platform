#!/usr/bin/env python3
"""Step 7 on a small pretend input.  python3 tests/test_step7_count.py"""
import pandas as pd
from helpers import run, workdir, write

p = workdir()
rows = ["sample_id\tread_id\tgenus\tidentity"]
for sample, genera in {"swab_a": {"Lactobacillus": 15000, "Gardnerella": 5000, "unassigned": 1000},
                       "swab_b": {"Gardnerella": 6000, "Prevotella": 3000, "unassigned": 500}}.items():
    for genus, n in genera.items():
        rows += [f"{sample}\t{sample}.{genus}.{i}\t{genus}\t99.0" for i in range(n)]
write(p("assignments.tsv"), "\n".join(rows) + "\n")
write(p("taxonomy.tsv"), "genus\tlineage\n" + "".join(f"{g}\tBacteria;{g}\n" for g in ["Lactobacillus", "Gardnerella", "Prevotella"]))

run("count_genera.py", p("assignments.tsv"), p("taxonomy.tsv"), p("genus_counts.tsv"), p("assigned.tsv"))
c = pd.read_csv(p("genus_counts.tsv"), sep="\t")
assert list(c.columns) == ["sample_id", "genus", "lineage", "reads", "share"]
assert "unassigned" not in set(c["genus"])
lac = c[(c.sample_id == "swab_a") & (c.genus == "Lactobacillus")].iloc[0]
assert lac.reads == 15000 and abs(lac.share - 15000 / 21000) < 1e-12 and lac.lineage == "Bacteria;Lactobacillus"
a = pd.read_csv(p("assigned.tsv"), sep="\t").set_index("sample_id")
assert a.loc["swab_a", "reads"] == 21000 and a.loc["swab_a", "assigned"] == 20000
print("step 7 ok: counts, lineage, share of all reads, assigned per sample")
