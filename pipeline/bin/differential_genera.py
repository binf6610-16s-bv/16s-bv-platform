#!/usr/bin/env python3
"""Step 11: unrarefied genus shares, two-sided Mann-Whitney and BH correction."""
import argparse
import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests
from statistics_io import count_matrix, read_table, mann_whitney

COLUMNS = ['genus', 'prevalence', 'mean_share_bv', 'mean_share_no_bv',
           'log2_fold_change', 'p_value', 'fdr']

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('genus_counts')
    parser.add_argument('samplesheet')
    parser.add_argument('sample_assigned', help='Step 7 sample_assigned.tsv, including zero-assigned swabs')
    parser.add_argument('differential_out')
    parser.add_argument('--min-prevalence', type=float, default=0.1)
    args = parser.parse_args()
    if not 0 <= args.min_prevalence <= 1:
        parser.error('--min-prevalence must be between zero and one')
    try:
        counts, meta, matrix = count_matrix(args.genus_counts, args.samplesheet)
        if 'share' not in counts:
            raise ValueError('genus_counts.tsv requires the unrarefied share column from step 7')
        summary = read_table(args.sample_assigned, ['sample_id', 'reads', 'assigned'])
        if summary.sample_id.duplicated().any():
            raise ValueError('sample_assigned.tsv has duplicate sample IDs')
        summary = summary.set_index('sample_id')
        if not set(matrix.index) <= set(summary.index):
            raise ValueError('sample_assigned.tsv must include every BV/no-BV swab')
        summary = summary.loc[matrix.index, ['reads', 'assigned']].apply(pd.to_numeric, errors='raise')
        values = summary.to_numpy(dtype=float)
        if (not np.isfinite(values).all() or (values < 0).any()
                or (values != np.floor(values)).any()):
            raise ValueError('sample totals must be finite nonnegative integers')
        if (summary.reads <= 0).any():
            raise ValueError('swabs with zero total reads have undefined shares; resolve sample QC first')
        if (summary.assigned > summary.reads).any() or not np.array_equal(
                summary.assigned.to_numpy(), matrix.sum(axis=1).to_numpy()):
            raise ValueError('assigned totals disagree with genus counts')
        selected = counts[counts.sample_id.isin(matrix.index)].copy()
        selected['share'] = pd.to_numeric(selected.share, errors='raise')
        expected = selected.reads / selected.sample_id.map(summary.reads)
        if not np.allclose(selected.share, expected, rtol=1e-6, atol=1e-8):
            raise ValueError('shares disagree with reads / all reads from sample_assigned.tsv')
        # Zero-fill all compared swabs, including those with zero assigned reads.
        shares = matrix.div(summary.reads, axis=0)
        groups = meta.loc[matrix.index, 'group']
        rows = []
        for genus in matrix.columns:
            prevalence = float(matrix[genus].gt(0).mean())
            if prevalence < args.min_prevalence:
                continue
            bv, no_bv = shares.loc[groups.eq('bv'), genus], shares.loc[groups.eq('no_bv'), genus]
            mean_bv, mean_no = float(bv.mean()), float(no_bv.mean())
            # No pseudocount: an absent group has a signed infinite fold change.
            fold = (np.log2(mean_bv / mean_no) if mean_bv > 0 and mean_no > 0
                    else np.inf if mean_bv > 0 else -np.inf)
            _, pvalue = mann_whitney(bv, no_bv)
            rows.append([genus, prevalence, mean_bv, mean_no, fold, pvalue])
        out = pd.DataFrame(rows, columns=COLUMNS[:-1])
        out['fdr'] = multipletests(out.p_value, method='fdr_bh')[1] if len(out) else []
        out[COLUMNS].sort_values(['fdr', 'genus']).to_csv(args.differential_out, sep='\t', index=False)
    except ValueError as error:
        parser.error(str(error))

if __name__ == '__main__':
    main()
