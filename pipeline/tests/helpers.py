"""Shared helpers for the tests of steps 7, 8 and 12: run a script, write a small file."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, "..", "bin")
DATA = os.path.join(HERE, "..", "data")


def run(script, *args):
    subprocess.run([sys.executable, os.path.join(BIN, script), *args], check=True, capture_output=True, text=True)


def workdir():
    d = tempfile.mkdtemp()
    return lambda name: os.path.join(d, name)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


SAMPLESHEET = "sample_id,group\nswab_a,bv\nswab_b,no_bv\nmock_even,mock_even\nneg_1,negative_control\n"

GENUS_COUNTS = ("sample_id\tgenus\tlineage\treads\tshare\n"
                "swab_a\tLactobacillus\tBacteria;Lactobacillus\t15000\t0.714\n"
                "swab_a\tGardnerella\tBacteria;Gardnerella\t5000\t0.238\n"
                "swab_b\tGardnerella\tBacteria;Gardnerella\t6000\t0.632\n"
                "swab_b\tPrevotella\tBacteria;Prevotella\t3000\t0.316\n"
                "mock_even\tLactobacillus\tBacteria;Lactobacillus\t50\t0.5\n"
                "mock_even\tStaphylococcus\tBacteria;Staphylococcus\t40\t0.4\n"
                "mock_even\tRalstonia\tBacteria;Ralstonia\t10\t0.1\n"
                "neg_1\tFlavobacterium\tBacteria;Flavobacterium\t60\t0.667\n"
                "neg_1\tPseudomonas\tBacteria;Pseudomonas\t30\t0.333\n")
