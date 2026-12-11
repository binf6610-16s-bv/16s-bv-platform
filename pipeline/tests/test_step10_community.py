import tempfile
import unittest
import numpy as np
import pandas as pd
from statistics_test_helpers import diversity_fixture, run

class CommunityTests(unittest.TestCase):
    def test_distances_determinism_and_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            p = diversity_fixture(directory)
            args = [p/'rare.tsv', p/'sheet.csv', p/'d.tsv', p/'t.tsv', '--depth', 10000,
                    '--distances-out', p/'dist.tsv', '--ordination-out', p/'axes.tsv']
            run('community_diversity.py', *args)
            distances = pd.read_csv(p/'dist.tsv', sep='\t', index_col=0)
            self.assertAlmostEqual(distances.loc['b1','b2'], .1)
            self.assertAlmostEqual(distances.loc['b1','n2'], .5)
            self.assertTrue(np.allclose(distances, distances.T))
            self.assertEqual(len(distances), 6)
            original = (p/'t.tsv').read_text()
            run('community_diversity.py', *args)
            self.assertEqual(original, (p/'t.tsv').read_text())
            result = pd.read_csv(p/'t.tsv', sep='\t').iloc[0]
            # Hand-calculated SS_total=0.52, SS_within=0.04; F=(0.48/1)/(0.04/4).
            self.assertAlmostEqual(result.statistic, 24.0)
            self.assertTrue(0 < result.p_value <= 1)
            self.assertIn('proportion_explained', pd.read_csv(p/'axes.tsv', sep='\t'))

    def test_preserves_shannon_and_other_test(self):
        with tempfile.TemporaryDirectory() as directory:
            p = diversity_fixture(directory)
            ids = ['b1','b2','b3','n1','n2','n3']
            pd.DataFrame({'sample_id':ids, 'group':['bv']*3+['no_bv']*3,
                          'shannon':list(range(6)), 'pc1':[None]*6, 'pc2':[None]*6}).to_csv(p/'d.tsv', sep='\t', index=False)
            (p/'t.tsv').write_text('test\tstatistic\tp_value\nshannon_mannwhitney\t9\t0.1\n')
            run('community_diversity.py', p/'rare.tsv', p/'sheet.csv', p/'d.tsv', p/'t.tsv', '--depth', 10000)
            result = pd.read_csv(p/'d.tsv', sep='\t')
            self.assertEqual(result.shannon.tolist(), list(range(6)))
            self.assertTrue(np.isfinite(result[['pc1','pc2']]).all().all())
            self.assertEqual(len(pd.read_csv(p/'t.tsv', sep='\t')), 2)

    def test_identical_communities_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            p = diversity_fixture(directory)
            counts = pd.read_csv(p/'rare.tsv', sep='\t')
            counts = pd.DataFrame([(s,'A',10000) for s in counts.sample_id.unique()], columns=counts.columns)
            counts.to_csv(p/'rare.tsv', sep='\t', index=False)
            result = run('community_diversity.py', p/'rare.tsv', p/'sheet.csv', p/'d.tsv', p/'t.tsv', '--depth', 10000, success=False)
            self.assertIn('identical', result.stderr)

if __name__ == '__main__':
    unittest.main()
