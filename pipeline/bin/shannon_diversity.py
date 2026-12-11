#!/usr/bin/env python3
"""Step 9: Shannon diversity (natural log) and a two-sided BV/no-BV test."""
import argparse
import pandas as pd
from skbio.diversity.alpha import shannon
from statistics_io import count_matrix, group_shortfall, write_diversity, write_test, mann_whitney

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rarefied_counts')
    parser.add_argument('samplesheet')
    parser.add_argument('diversity_out')
    parser.add_argument('tests_out')
    parser.add_argument('--depth', type=int, required=True, help='Assigned reads per swab used by Step 8')
    args = parser.parse_args()
    if args.depth < 1:
        parser.error('--depth must be positive')
    try:
        _, meta, matrix = count_matrix(args.rarefied_counts, args.samplesheet, args.depth,
                                       allow_small_groups=True)
        values = (matrix.apply(lambda row: shannon(row.to_numpy(), base=None), axis=1)
                  if len(matrix) else pd.Series(dtype=float, index=matrix.index))
        reason = group_shortfall(meta, matrix.index)
        if reason is None:
            groups = meta.loc[matrix.index, 'group']
            statistic, pvalue = mann_whitney(values[groups.eq('bv')], values[groups.eq('no_bv')])
        write_diversity(args.diversity_out, meta, matrix, shannon=values)
        if reason is not None:
            write_test(args.tests_out, 'shannon_mannwhitney', skipped_reason=reason)
            print(f'Shannon group comparison skipped: {reason}')
        else:
            write_test(args.tests_out, 'shannon_mannwhitney', statistic, pvalue)
    except ValueError as error:
        parser.error(str(error))

if __name__ == '__main__':
    main()
