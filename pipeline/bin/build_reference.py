#!/usr/bin/env python3
"""Step 5: build the V3-V4 reference from SILVA 138.2.

    build_reference.py silva.fasta[.gz] reference.fasta reference_taxonomy.tsv [threads]

silva.fasta            SILVA's own export: ">ID Domain;Phylum;Class;Order;Family;Genus;Species", RNA
reference.fasta        one record per distinct V3-V4 sequence, ">r000001;genus=<genus>", DNA
reference_taxonomy.tsv genus, lineage (the Output tables page)

1. Each U is turned into a T.
2. cutadapt cuts out the region between 319F and 806R (both required; records missing either are dropped).
3. vsearch keeps each distinct sequence once (--derep_fulllength) and lists which records share it (--uc).
4. Each distinct sequence takes the genus that at least 80 % of its records share. When no genus reaches
   80 %, the sequence is kept as "unassigned", so a read whose best match is that sequence stays unassigned
   (Decision record).
5. "uncultured" and "Incertae Sedis" are not one genus (request, section 6), so they are shown with the
   nearest named rank above them, for example "Lachnospiraceae (uncultured)" (Decision record, SCRUM-32).
"""
import collections
import gzip
import os
import subprocess
import sys
import tempfile

F_PRIMER = "CCTACGGGNGGCWGCAG"         # 319F
R_PRIMER_RC = "GGATTAGATACCCBDGTAGTC"  # reverse complement of 806R (GACTACHVGGGTATCTAATCC)
MIN_SHARE = 0.8
UNASSIGNED = "unassigned"
DOMAINS = {"Bacteria", "Archaea"}
PLACEHOLDERS = {"uncultured", "incertae sedis", "unknown family", "unknown order", "unknown class"}


def read_fasta(path):
    """Yield (header, sequence) from a FASTA file, gzipped or not."""
    opener = gzip.open if path.endswith(".gz") else open
    header, seq = None, []
    with opener(path, "rt") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith(">"):
                if header is not None:
                    yield header, "".join(seq)
                header, seq = line[1:], []
            elif line:
                seq.append(line.strip())
    if header is not None:
        yield header, "".join(seq)


def genus_of(taxonomy):
    """Return (genus, lineage) from a SILVA taxonomy string, or (None, None) when it names no genus.

    SILVA writes Domain;Phylum;Class;Order;Family;Genus;Species for a record classified to genus.
    A record with fewer fields stops above genus: its last field is the organism's name, not a genus.
    """
    ranks = [r.strip() for r in taxonomy.split(";")]
    if ranks[0] not in DOMAINS or len(ranks) < 7:
        return None, None
    genus = ranks[5]
    if not genus:
        return None, None
    if genus.lower() in PLACEHOLDERS:
        above = next((r for r in reversed(ranks[:5]) if r and r.lower() not in PLACEHOLDERS), ranks[0])
        genus = f"{above} ({genus})"
    return genus, ";".join(ranks[:5] + [genus])


def consensus(genera):
    """The genus that at least MIN_SHARE of the records share, else UNASSIGNED. None counts as no genus."""
    named = collections.Counter(g for g in genera if g)
    if not named:
        return UNASSIGNED
    genus, n = named.most_common(1)[0]
    return genus if n / len(genera) >= MIN_SHARE else UNASSIGNED


def read_uc(path):
    """Map each centroid label to the labels of all records with its sequence (itself included)."""
    groups = collections.defaultdict(list)
    with open(path) as f:
        for line in f:
            col = line.rstrip("\n").split("\t")
            if col[0] == "S":
                groups[col[8]].append(col[8])
            elif col[0] == "H":
                groups[col[9]].append(col[8])
    return groups


def run(cmd):
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit(f"build_reference: {cmd[0]} is not installed")
    except subprocess.CalledProcessError as e:
        sys.exit(f"build_reference: {cmd[0]} failed:\n{e.stderr}")


def main(silva, ref_out, tax_out, threads="1"):
    tmp = tempfile.mkdtemp(prefix="build_reference_")
    dna, cut = os.path.join(tmp, "dna.fasta"), os.path.join(tmp, "cut.fasta")
    uniq, uc = os.path.join(tmp, "uniq.fasta"), os.path.join(tmp, "derep.uc")

    # 1. U -> T, and remember each record's genus and lineage.
    taxa, n_records = {}, 0
    with open(dna, "w") as out:
        for header, seq in read_fasta(silva):
            record_id, _, taxonomy = header.partition(" ")
            taxa[record_id] = genus_of(taxonomy)
            out.write(f">{record_id}\n{seq.upper().replace('U', 'T')}\n")
            n_records += 1
    if n_records == 0:
        sys.exit(f"build_reference: {silva} holds no sequences")

    # 2. Cut out V3-V4; both primers are required.
    run(["cutadapt", "-a", f"{F_PRIMER};required...{R_PRIMER_RC};required", "--discard-untrimmed",
         "--minimum-length", "1", "--cores", str(threads), "-o", cut, dna])

    # 3. Keep each distinct sequence once.
    run(["vsearch", "--derep_fulllength", cut, "--output", uniq, "--uc", uc,
         "--minseqlength", "1", "--fasta_width", "0", "--quiet"])
    groups = read_uc(uc)
    sequences = dict(read_fasta(uniq))

    # 4. Genus of each distinct sequence; lineage of each genus.
    lineages = collections.defaultdict(collections.Counter)
    n_unassigned = 0
    with open(ref_out, "w") as out:
        for i, (centroid, members) in enumerate(groups.items(), 1):
            genus = consensus([taxa[m][0] for m in members])
            if genus == UNASSIGNED:
                n_unassigned += 1
            else:
                lineages[genus].update(taxa[m][1] for m in members if taxa[m][0] == genus)
            out.write(f">r{i:06d};genus={genus}\n{sequences[centroid]}\n")

    conflicts = [g for g, c in lineages.items() if len(c) > 1]
    with open(tax_out, "w") as out:
        out.write("genus\tlineage\n")
        for genus in sorted(lineages):
            out.write(f"{genus}\t{lineages[genus].most_common(1)[0][0]}\n")

    n_kept = sum(len(m) for m in groups.values())
    print(f"build_reference: {n_records} records, {n_kept} with both primers, {len(groups)} distinct V3-V4 "
          f"sequences ({n_unassigned} unassigned), {len(lineages)} genera")
    if conflicts:
        print(f"build_reference: {len(conflicts)} genera have more than one lineage; the most common is kept, "
              f"e.g. {conflicts[:3]}")


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__.strip().splitlines()[2].strip())
    main(*sys.argv[1:])
