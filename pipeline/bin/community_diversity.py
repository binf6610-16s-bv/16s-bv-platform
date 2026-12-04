#!/usr/bin/env python3
"""Step 10: Bray-Curtis, PCoA and PERMANOVA (999 permutations by default)."""
import argparse
import numpy as np
from skbio.diversity import beta_diversity
from skbio.stats.distance import permanova
from skbio.stats.ordination import pcoa
from statistics_io import count_matrix, write_diversity, write_test

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rarefied_counts')
    parser.add_argument('samplesheet')
    parser.add_argument('diversity_out')
    parser.add_argument('tests_out')
    parser.add_argument('--depth', type=int, default=10000)
    parser.add_argument('--seed', type=int, default=6610)
    parser.add_argument('--permutations', type=int, default=999)
    parser.add_argument('--distances-out', help='Optional Bray-Curtis matrix TSV')
    parser.add_argument('--ordination-out', help='Optional PCoA eigenvalues/proportion explained TSV')
    args = parser.parse_args()
    if args.depth < 1 or args.permutations < 1:
        parser.error('--depth and --permutations must be positive')
    try:
        _, meta, matrix = count_matrix(args.rarefied_counts, args.samplesheet, args.depth)
        distances = beta_diversity('braycurtis', matrix.to_numpy(), ids=list(matrix.index))
        if not np.any(distances.data):
            raise ValueError('all communities are identical; PCoA/PERMANOVA are undefined')
        ordination = pcoa(distances)
        test = permanova(distances, meta.loc[matrix.index, 'group'].tolist(),
                         permutations=args.permutations, seed=args.seed)
        if not np.isfinite(test['test statistic']) or not np.isfinite(test['p-value']):
            raise ValueError('PERMANOVA is undefined (check within-group variation)')
        positions = ordination.samples.reindex(matrix.index)
        write_diversity(args.diversity_out, meta, matrix,
                        pc1=positions.iloc[:, 0], pc2=positions.iloc[:, 1])
        write_test(args.tests_out, 'permanova', test['test statistic'], test['p-value'])
        if args.distances_out:
            distances.to_data_frame().to_csv(args.distances_out, sep='\t', index_label='sample_id')
        if args.ordination_out:
            import pandas as pd
            pd.DataFrame({'eigenvalue': ordination.eigvals,
                          'proportion_explained': ordination.proportion_explained}).to_csv(
                              args.ordination_out, sep='\t', index_label='axis')
    except ValueError as error:
        parser.error(str(error))

if __name__ == '__main__':
    main()
