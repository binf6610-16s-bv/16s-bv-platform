"""Validated input and shared output tables for pipeline steps 9--11."""
from pathlib import Path
import numpy as np
import pandas as pd

GROUPS = ('bv', 'no_bv')
DIVERSITY_COLUMNS = ['sample_id', 'group', 'shannon', 'pc1', 'pc2']
TEST_COLUMNS = ['test', 'statistic', 'p_value']
TEST_DETAIL_COLUMNS = ['status', 'reason']

def read_table(path, columns, sep='\t'):
    table = pd.read_csv(path, sep=sep, keep_default_na=False, dtype=str)
    missing = set(columns) - set(table.columns)
    if missing:
        raise ValueError(f'{path}: missing columns {sorted(missing)}')
    if table[list(columns)].eq('').any().any():
        raise ValueError(f'{path}: required fields cannot be empty')
    return table

def metadata(path):
    table = read_table(path, ['sample_id', 'group'], sep=',')
    if table.sample_id.duplicated().any():
        raise ValueError('samplesheet: duplicate sample_id')
    return table.set_index('sample_id')

def group_shortfall(meta, ids):
    groups = meta.loc[ids, 'group']
    short = [f'{group}: {int(groups.eq(group).sum())}' for group in GROUPS
             if groups.eq(group).sum() < 2]
    if short:
        return 'At least two eligible swabs per group are required; retained ' + ', '.join(short)
    return None


def count_matrix(counts_path, sheet_path, depth=None, *, allow_small_groups=False):
    meta = metadata(sheet_path)
    counts = read_table(counts_path, ['sample_id', 'genus', 'reads'])
    if counts.duplicated(['sample_id', 'genus']).any():
        raise ValueError('counts: duplicate sample/genus rows')
    if not set(counts.sample_id) <= set(meta.index):
        raise ValueError('counts: sample IDs not in samplesheet')
    counts['reads'] = pd.to_numeric(counts.reads, errors='raise')
    values = counts.reads.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any() or (values != np.floor(values)).any():
        raise ValueError('counts: reads must be finite nonnegative integers')
    if counts.genus.eq('unassigned').any():
        raise ValueError('counts: unassigned is not a genus; use assigned genus counts')
    if depth is not None:
        ids = sorted(set(counts.sample_id) & set(meta.index[meta.group.isin(GROUPS)]))
    else:
        ids = sorted(meta.index[meta.group.isin(GROUPS)])
    if not allow_small_groups:
        selected = meta.loc[ids]
        for group in GROUPS:
            if selected.group.eq(group).sum() < 2:
                raise ValueError(f'at least two eligible swabs in {group} are required')
    matrix = counts.pivot(index='sample_id', columns='genus', values='reads').reindex(ids).fillna(0)
    matrix = matrix.loc[:, matrix.sum(axis=0) > 0].astype(np.int64)
    if depth is not None and not matrix.sum(axis=1).eq(depth).all():
        raise ValueError(f'rarefied counts: each eligible swab must have exactly {depth} reads')
    return counts, meta, matrix

def write_diversity(path, meta, matrix, **measurements):
    ids = matrix.index
    out = pd.DataFrame({'sample_id': ids, 'group': meta.loc[ids, 'group'].to_numpy()}).set_index('sample_id')
    for column in ['shannon', 'pc1', 'pc2']:
        out[column] = np.nan
    if Path(path).exists():
        previous = pd.read_csv(path, sep='\t', dtype={'sample_id': str, 'group': str}).set_index('sample_id')
        if not previous.index.is_unique or set(previous.index) != set(ids):
            raise ValueError('existing diversity.tsv sample IDs differ; use a fresh run directory')
        if previous.loc[ids, 'group'].tolist() != out.group.tolist():
            raise ValueError('existing diversity.tsv groups differ')
        for column in ['shannon', 'pc1', 'pc2']:
            out[column] = previous.loc[ids, column]
    for column, values in measurements.items():
        out[column] = np.asarray(values)
    out.reset_index()[DIVERSITY_COLUMNS].to_csv(path, sep='\t', index=False)

def write_test(path, name, statistic=None, pvalue=None, *, skipped_reason=None):
    """Keep the original TSV schema for runs with no skipped tests."""
    out = pd.DataFrame(columns=TEST_COLUMNS)
    if Path(path).exists():
        out = pd.read_csv(path, sep='\t')
        if (set(out.columns) not in (set(TEST_COLUMNS), set(TEST_COLUMNS + TEST_DETAIL_COLUMNS))
                or out.test.duplicated().any()):
            raise ValueError('invalid existing tests.tsv')
        out = out.copy()
        out = out[out.test != name]
    row = {'test': name, 'statistic': statistic, 'p_value': pvalue}
    columns = TEST_COLUMNS
    if skipped_reason is not None or 'status' in out:
        columns = TEST_COLUMNS + TEST_DETAIL_COLUMNS
        if 'status' not in out:
            out = out.assign(status='completed', reason='')
        row.update(status='skipped' if skipped_reason is not None else 'completed',
                   reason=skipped_reason or '')
    new = pd.DataFrame([row])
    result = new if out.empty else pd.concat([out, new], ignore_index=True)
    result.sort_values('test').to_csv(path, columns=columns, sep='\t', index=False)


def mann_whitney(first, second):
    """Two-sided test; constant pooled values have U=n1*n2/2 and p=1.

    scipy 1.18.1 returns NaN for that degenerate all-ties case. Handle it
    explicitly so a constant genus cannot poison every BH-adjusted p-value.
    """
    from scipy.stats import mannwhitneyu
    first, second = np.asarray(first), np.asarray(second)
    pooled = np.concatenate([first, second])
    if np.all(pooled == pooled[0]):
        return len(first) * len(second) / 2, 1.0
    result = mannwhitneyu(first, second, alternative='two-sided', method='auto')
    if not np.isfinite(result.pvalue):
        raise ValueError('Mann-Whitney produced an undefined p-value')
    return float(result.statistic), float(result.pvalue)
