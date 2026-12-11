"""Run Steps 8–10 together on synthetic counts with variable depth."""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from statistics_test_helpers import run


class RarefactionStatisticsTests(unittest.TestCase):
    def make_inputs(self, path):
        vectors = {'b1': (6000, 8500), 'b2': (5000, 6000), 'b3': (6000, 5000),
                   'n1': (12500, 1500), 'n2': (11500, 2500), 'n3': (9000, 2000)}
        pd.DataFrame([(sample, genus, reads) for sample, pair in vectors.items()
                      for genus, reads in zip(('A', 'B'), pair)],
                     columns=['sample_id', 'genus', 'reads']).to_csv(
                         path/'counts.tsv', sep='\t', index=False)
        pd.DataFrame([(sample, 'bv' if sample[0] == 'b' else 'no_bv') for sample in vectors],
                     columns=['sample_id', 'group']).to_csv(path/'sheet.csv', index=False)

    def run_at_depth(self, path, depth):
        run('rarefy.py', path/'counts.tsv', path/'sheet.csv', path/'rare.tsv',
            path/'excluded.tsv', depth)
        args = (path/'rare.tsv', path/'sheet.csv', path/'diversity.tsv',
                path/'tests.tsv', '--depth', depth)
        run('shannon_diversity.py', *args)
        run('community_diversity.py', *args, '--distances-out', path/'distances.tsv',
            '--ordination-out', path/'axes.tsv')

    def test_stats_cli_requires_the_depth_from_step8(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for script in ('shannon_diversity.py', 'community_diversity.py'):
                result = run(script, path/'rare.tsv', path/'sheet.csv', path/'diversity.tsv',
                             path/'tests.tsv', success=False)
                self.assertIn('the following arguments are required: --depth', result.stderr)

    def test_default_depth_still_reports_both_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            self.make_inputs(path)
            self.run_at_depth(path, 10000)
            tests = pd.read_csv(path/'tests.tsv', sep='\t')
            self.assertEqual(list(tests.columns), ['test', 'statistic', 'p_value'])
            self.assertEqual(set(tests.test), {'shannon_mannwhitney', 'permanova'})
            self.assertTrue(tests.p_value.between(0, 1).all())
            self.assertTrue(pd.read_csv(path/'excluded.tsv', sep='\t').empty)

    def test_deeper_depth_skips_inference_but_keeps_descriptive_results(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            self.make_inputs(path)
            self.run_at_depth(path, 13000)
            tests = pd.read_csv(path/'tests.tsv', sep='\t')
            self.assertEqual(set(tests.test), {'shannon_mannwhitney', 'permanova'})
            self.assertTrue(tests.status.eq('skipped').all())
            self.assertTrue(tests.reason.str.contains('bv: 1', regex=False).all())
            self.assertTrue(tests[['statistic', 'p_value']].isna().all().all())
            diversity = pd.read_csv(path/'diversity.tsv', sep='\t')
            self.assertEqual(set(diversity.sample_id), {'b1', 'n1', 'n2'})
            self.assertTrue(diversity[['shannon', 'pc1', 'pc2']].notna().all().all())
            excluded = pd.read_csv(path/'excluded.tsv', sep='\t')
            self.assertEqual(set(excluded.sample_id), {'b2', 'b3', 'n3'})

    def test_one_or_zero_retained_swabs_still_produce_readable_outputs(self):
        for depth, expected_ids in ((14500, ['b1']), (15000, [])):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as directory:
                path = Path(directory)
                self.make_inputs(path)
                self.run_at_depth(path, depth)
                tests = pd.read_csv(path/'tests.tsv', sep='\t')
                self.assertEqual(tests.status.tolist(), ['skipped', 'skipped'])
                diversity = pd.read_csv(path/'diversity.tsv', sep='\t')
                self.assertEqual(diversity.sample_id.tolist(), expected_ids)
                self.assertTrue(diversity.shannon.notna().all())
                self.assertTrue(diversity[['pc1', 'pc2']].isna().all().all())
                self.assertTrue(pd.read_csv(path/'distances.tsv', sep='\t').empty)
                self.assertTrue(pd.read_csv(path/'axes.tsv', sep='\t').empty)


if __name__ == '__main__':
    unittest.main()
