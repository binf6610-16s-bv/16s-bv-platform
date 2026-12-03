"""Synthetic fixtures only: these are not biological study results."""
from pathlib import Path
import os
import subprocess
import sys
import pandas as pd

BIN = Path(__file__).resolve().parents[1] / 'bin'

def run(script, *args, success=True):
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
    result = subprocess.run([sys.executable, str(BIN / script), *map(str, args)],
                            capture_output=True, text=True, env=env)
    if success and result.returncode:
        raise AssertionError(result.stderr)
    if not success and not result.returncode:
        raise AssertionError('invalid input unexpectedly accepted')
    return result

def diversity_fixture(directory):
    root = Path(directory)
    # Two genera; six compared swabs, one unknown and one mock.
    vectors = {'b1': (5000, 5000), 'b2': (6000, 4000), 'b3': (4000, 6000),
               'n1': (9000, 1000), 'n2': (10000, 0), 'n3': (8000, 2000),
               'unknown': (0, 10000), 'mock': (10000, 0)}
    rows = [(sample, genus, count) for sample, counts in vectors.items()
            for genus, count in zip(['A', 'B'], counts) if count]
    pd.DataFrame(rows, columns=['sample_id', 'genus', 'reads']).to_csv(root/'rare.tsv', sep='\t', index=False)
    groups = [(s, 'bv' if s.startswith('b') else 'no_bv' if s.startswith('n') and s != 'unknown'
               else 'bv_unknown' if s == 'unknown' else 'mock_even') for s in vectors]
    groups.append(('excluded', 'bv'))  # Below depth: absent from step 8 output.
    pd.DataFrame(groups, columns=['sample_id', 'group']).to_csv(root/'sheet.csv', index=False)
    return root

def differential_fixture(directory):
    root = Path(directory)
    samples = [f'b{i:02}' for i in range(10)] + [f'n{i:02}' for i in range(10)]
    pd.DataFrame([(s, 'bv' if s[0]=='b' else 'no_bv') for s in samples]
                 + [('unknown', 'bv_unknown'), ('mock', 'mock_even')],
                 columns=['sample_id', 'group']).to_csv(root/'sheet.csv', index=False)
    rows, totals = [], []
    for i, sample in enumerate(samples):
        counts = {'Lactobacillus': 10 if sample[0]=='b' else 80, 'Gardnerella': 10}
        if i in (0, 10):
            counts['Boundary'] = 1
        if i == 0:
            counts['Rare'] = 1
        for genus, count in counts.items():
            rows.append((sample, genus, 'Bacteria;'+genus, count, count/100))
        totals.append((sample, 100, sum(counts.values())))
    rows += [('unknown', 'UnknownOnly', 'Bacteria', 10, 1), ('mock', 'MockOnly', 'Bacteria', 10, 1)]
    pd.DataFrame(rows, columns=['sample_id','genus','lineage','reads','share']).to_csv(root/'counts.tsv', sep='\t', index=False)
    pd.DataFrame(totals, columns=['sample_id','reads','assigned']).to_csv(root/'assigned.tsv', sep='\t', index=False)
    return root
