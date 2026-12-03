import tempfile
import unittest
import numpy as np
import pandas as pd
from statistics_test_helpers import diversity_fixture, run

class ShannonTests(unittest.TestCase):
    def test_known_entropy_and_group_exclusions(self):
        with tempfile.TemporaryDirectory() as directory:
            p = diversity_fixture(directory)
            run('shannon_diversity.py', p/'rare.tsv', p/'sheet.csv', p/'diversity.tsv', p/'tests.tsv')
            result = pd.read_csv(p/'diversity.tsv', sep='\t').set_index('sample_id')
            self.assertEqual(set(result.index), {'b1','b2','b3','n1','n2','n3'})
            self.assertAlmostEqual(result.loc['b1','shannon'], np.log(2))
            self.assertAlmostEqual(result.loc['n2','shannon'], 0)
            test = pd.read_csv(p/'tests.tsv', sep='\t').iloc[0]
            self.assertEqual(test['test'], 'shannon_mannwhitney')
            self.assertEqual(test.statistic, 9)
            self.assertTrue(0 <= test.p_value <= 1)
            # Re-running replaces this test rather than appending duplicates.
            run('shannon_diversity.py', p/'rare.tsv', p/'sheet.csv', p/'diversity.tsv', p/'tests.tsv')
            self.assertEqual(len(pd.read_csv(p/'tests.tsv', sep='\t')), 1)

    def test_constant_shannon_has_p_one(self):
        with tempfile.TemporaryDirectory() as directory:
            p = diversity_fixture(directory)
            samples = ['b1','b2','b3','n1','n2','n3']
            pd.DataFrame([(s, g, 5000) for s in samples for g in ['A','B']],
                         columns=['sample_id','genus','reads']).to_csv(p/'rare.tsv', sep='\t', index=False)
            run('shannon_diversity.py', p/'rare.tsv', p/'sheet.csv', p/'d.tsv', p/'t.tsv')
            test = pd.read_csv(p/'t.tsv', sep='\t').iloc[0]
            self.assertEqual(test.p_value, 1)
            self.assertEqual(test.statistic, 4.5)

    def test_invalid_depth_and_missing_group_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            p = diversity_fixture(directory)
            counts = pd.read_csv(p/'rare.tsv', sep='\t')
            counts.loc[0, 'reads'] = 4999
            counts.to_csv(p/'rare.tsv', sep='\t', index=False)
            result = run('shannon_diversity.py', p/'rare.tsv', p/'sheet.csv', p/'d.tsv', p/'t.tsv', success=False)
            self.assertIn('exactly 10000', result.stderr)
            p = diversity_fixture(directory)
            counts = pd.read_csv(p/'rare.tsv', sep='\t')
            counts[~counts.sample_id.isin(['n2','n3'])].to_csv(p/'rare.tsv', sep='\t', index=False)
            result = run('shannon_diversity.py', p/'rare.tsv', p/'sheet.csv', p/'d.tsv', p/'t.tsv', success=False)
            self.assertIn('two eligible swabs', result.stderr)

if __name__ == '__main__':
    unittest.main()
