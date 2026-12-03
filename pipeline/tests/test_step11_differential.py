import tempfile
import unittest
import numpy as np
import pandas as pd
from statistics_test_helpers import differential_fixture, run

class DifferentialTests(unittest.TestCase):
    def test_prevalence_shares_direction_and_fdr(self):
        with tempfile.TemporaryDirectory() as directory:
            p = differential_fixture(directory)
            run('differential_genera.py', p/'counts.tsv', p/'sheet.csv', p/'assigned.tsv', p/'diff.tsv')
            result = pd.read_csv(p/'diff.tsv', sep='\t').set_index('genus')
            self.assertEqual(set(result.index), {'Lactobacillus','Gardnerella','Boundary'})
            row = result.loc['Lactobacillus']
            self.assertAlmostEqual(row.mean_share_bv, .1)
            self.assertAlmostEqual(row.mean_share_no_bv, .8)
            self.assertAlmostEqual(row.log2_fold_change, -3)
            self.assertLess(row.fdr, .05)
            self.assertAlmostEqual(result.loc['Boundary','prevalence'], .1)
            self.assertEqual(result.loc['Gardnerella','p_value'], 1)
            # For this fixture the two null p-values are one: BH = 3*p for Lactobacillus.
            self.assertAlmostEqual(row.fdr, row.p_value*3)

    def test_zero_assigned_swab_and_zero_group_mean(self):
        with tempfile.TemporaryDirectory() as directory:
            p = differential_fixture(directory)
            counts = pd.read_csv(p/'counts.tsv', sep='\t')
            counts = counts[counts.sample_id != 'b09']
            counts = counts[~((counts.genus=='Lactobacillus') & counts.sample_id.str.startswith('n'))]
            counts.to_csv(p/'counts.tsv', sep='\t', index=False)
            summary = pd.read_csv(p/'assigned.tsv', sep='\t')
            summary['assigned'] = summary.sample_id.map(counts.groupby('sample_id').reads.sum()).fillna(0).astype(int)
            summary.to_csv(p/'assigned.tsv', sep='\t', index=False)
            run('differential_genera.py', p/'counts.tsv', p/'sheet.csv', p/'assigned.tsv', p/'diff.tsv')
            row = pd.read_csv(p/'diff.tsv', sep='\t').set_index('genus').loc['Lactobacillus']
            self.assertAlmostEqual(row.prevalence, 9/20)
            self.assertAlmostEqual(row.mean_share_bv, .09)
            self.assertTrue(np.isposinf(row.log2_fold_change))

    def test_bad_shares_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            p = differential_fixture(directory)
            counts = pd.read_csv(p/'counts.tsv', sep='\t')
            counts.loc[0,'share'] = 1
            counts.to_csv(p/'counts.tsv', sep='\t', index=False)
            result = run('differential_genera.py', p/'counts.tsv', p/'sheet.csv', p/'assigned.tsv', p/'diff.tsv', success=False)
            self.assertIn('shares disagree', result.stderr)

if __name__ == '__main__':
    unittest.main()
