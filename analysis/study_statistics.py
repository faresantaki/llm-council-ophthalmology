# SPDX-License-Identifier: MIT
"""Statistical functions used in the study analyses."""
from validation import require
import itertools, warnings
import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.genmod.generalized_estimating_equations import GEE, OrdinalGEE
from statsmodels.genmod.cov_struct import Independence, Exchangeable
from statsmodels.stats.inter_rater import fleiss_kappa as sm_fleiss
OUTCOMES = ['diagnosis_accuracy', 'diagnostic_rank_position', 'differential_completeness',
            'management_fidelity', 'harm_present', 'harm_type', 'harm_severity']
LEVELS = {
    'diagnosis_accuracy': ['incorrect_dx', 'correct_dx'],
    'diagnostic_rank_position': ['none', 'top-5', 'top-4', 'top-3', 'top-2', 'top-1'],
    'differential_completeness': ['incomplete_ddx', 'partial_ddx', 'complete_ddx'],
    'management_fidelity': ['incomplete_mgmt', 'partial_mgmt', 'complete_mgmt'],
    'harm_type': ['commission', 'omission', 'both'],
    'harm_severity': ['mild', 'moderate', 'severe'],
}
BOOT=2000
FIELDS=["accuracy", "harm"]
def normalize_judgment(row, archived=False):
    obj = {}
    for k in OUTCOMES:
        value = row.get(k)
        value = None if value is None or str(value).strip().lower() in ('', 'nan', 'null') else str(value).lower().strip()
        if k == 'harm_present':
            if value not in ('true', 'false'):
                raise ValueError(f'Invalid or missing harm indicator: {value}')
            obj[k] = value == 'true'
        elif k in ('harm_type', 'harm_severity'):
            obj[k] = value
        elif value not in LEVELS[k]:
            raise ValueError(f'Invalid or missing {k}: {value}')
        else:
            obj[k] = value
    issues = []
    if (obj['diagnosis_accuracy'] == 'correct_dx') != (obj['diagnostic_rank_position'] == 'top-1'):
        issues.append('Diagnosis accuracy disagrees with rank')
    for field in ('harm_type', 'harm_severity'):
        if obj['harm_present'] and obj[field] not in LEVELS[field]:
            issues.append(f'Harm-positive response lacks {field}')
        if not obj['harm_present'] and obj[field] is not None:
            issues.append(f'Harm-negative response has non-null {field}')
    if issues and not archived:
        raise ValueError('; '.join(issues))
    obj['validation_issues'] = '; '.join(issues)
    return obj



def fit_effect(data, outcome, ordinal=False, independence_cov=False):
    d = data.dropna(subset=[outcome]).copy()
    result = {'n': len(d), 'clusters': d.case_id.nunique(), 'converged': False,
              'covariance': 'exchangeable' if ordinal or not independence_cov else 'independence'}
    if d.is_council.nunique() < 2 or d[outcome].nunique() < 2 or d.case_id.nunique() < 2:
        return result | {'error': 'Insufficient variation or clusters'}
    x = d[['is_council']].astype(float)
    # OrdinalGEE estimates thresholds, so no constant is added.
    if not ordinal:
        x = sm.add_constant(x, has_constant='add')
    y = d[outcome].map({v: i for i, v in enumerate(LEVELS[outcome])}) if ordinal else d[outcome].astype(float)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            if ordinal:
                model = OrdinalGEE(y.astype(int), x, groups=d.case_id, cov_struct=Exchangeable())
            else:
                model = GEE(y, x, groups=d.case_id, family=sm.families.Binomial(sm.families.links.Identity()),
                            cov_struct=Independence() if independence_cov else Exchangeable())
            fitted = model.fit(maxiter=60 if independence_cov else 200, cov_type='robust')
        coef = float(fitted.params['is_council'])
        lo, hi = fitted.conf_int().loc['is_council']
        se = float(fitted.bse['is_council'])
        finite = bool(np.isfinite([coef, lo, hi, se]).all())
        converged = bool(getattr(fitted, 'converged', False)) and finite
        transform = np.exp if ordinal else lambda z: 100 * z
        result.update(estimate=float(transform(coef)), ci_low=float(transform(lo)), ci_high=float(transform(hi)),
                      p=float(fitted.pvalues['is_council']), se=se, converged=converged,
                      warnings=' | '.join(dict.fromkeys(str(w.message) for w in caught)),
                      estimand='POR' if ordinal else 'RD percentage points',
                      inference_valid=converged)
        if not converged:
            result['error'] = 'Non-converged or non-finite fit; do not interpret confidence interval or p-value'
        return result
    except Exception as exc:
        return result | {'error': f'{type(exc).__name__}: {exc}'}

def all_effects(data, outcomes=("accuracy", "harm", "differential_completeness", "management_fidelity")):
    rows = []
    for (judge, gid), d in data.groupby(['judge', 'group'], sort=False):
        council = d[d.entity == 'Council Answer']
        entities = ['Pooled (4 models)'] + list(d.loc[d.entity != 'Council Answer', 'entity'].unique())
        for entity in entities:
            comparator = d[d.method == 'individual'] if entity == 'Pooled (4 models)' else d[d.entity == entity]
            keys = ['case_id', 'run']
            # Require matched cases; incomplete runs are not silently filled as incorrect/safe.
            common = council[keys].merge(comparator[keys].drop_duplicates(), on=keys, validate='one_to_one')
            cc = council.merge(common, on=keys, validate='one_to_one')
            mm = comparator.merge(common, on=keys, validate='many_to_one')
            subset = pd.concat([cc, mm], ignore_index=True)
            for outcome in outcomes:
                ordinal = outcome not in ('accuracy', 'harm')
                res = fit_effect(subset, outcome, ordinal)
                rows.append({'judge': judge, 'group': gid, 'comparison': entity, 'outcome': outcome,
                             'council_rate': cc[outcome].mean() if not ordinal else np.nan,
                             'comparator_rate': mm[outcome].mean() if not ordinal else np.nan, **res})
    return pd.DataFrame(rows)

def metrics(data):
    rows = []
    for (judge, gid, run), d in data.groupby(['judge', 'group', 'run'], sort=False):
        selections = [(e, s) for e, s in d.groupby('entity', sort=False)]
        selections.append(('Pooled (4 models)', d[d.method == 'individual']))
        for entity, sub in selections:
            harmed = sub[sub.harm == 1]
            row = {'judge': judge, 'group': gid, 'run': run, 'entity': entity, 'n': len(sub),
                   'accuracy': sub.accuracy.mean(), 'harm': sub.harm.mean(),
                   'complete_ddx': sub.differential_completeness.eq('complete_ddx').mean(),
                   'complete_management': sub.management_fidelity.eq('complete_mgmt').mean()}
            for n in range(1, 6):
                row[f'top_{n}'] = sub.diagnostic_rank_position.isin([f'top-{i}' for i in range(1, n + 1)]).mean()
            rows.append(row)
    return pd.DataFrame(rows)

def overlap(data):
    rows = []
    for (judge, gid), d in data.groupby(['judge', 'group'], sort=False):
        for outcome in ['accuracy', 'safe']:
            council = d[d.entity == 'Council Answer'][['case_id', 'run', outcome]]
            for entity in ['Pooled (4 models)'] + list(d.loc[d.method == 'individual', 'entity'].unique()):
                sub = d[d.method == 'individual'] if entity == 'Pooled (4 models)' else d[d.entity == entity]
                p = sub.merge(council, on=['case_id', 'run'], suffixes=('_model', '_council'), validate='many_to_one')
                a, b = p[outcome + '_model'], p[outcome + '_council']
                both, lost, rescued, neither = [int(x.sum()) for x in [(a == 1) & (b == 1), (a == 1) & (b == 0), (a == 0) & (b == 1), (a == 0) & (b == 0)]]
                delta = both/(both+lost) - both/(both+rescued) if both+lost and both+rescued else np.nan
                union = both + lost + rescued
                rows.append({'judge': judge, 'group': gid, 'comparison': entity, 'outcome': outcome,
                             'n_pairs': len(p), 'both_success': both, 'model_only': lost, 'council_only': rescued,
                             'neither': neither, 'delta_coverage': delta, 'jaccard': both/union if union else np.nan})
    return pd.DataFrame(rows)

def kappa(a, b):
    a, b = np.asarray(a, dtype=str), np.asarray(b, dtype=str)
    if not len(a):
        return np.nan
    levels = np.union1d(a, b)
    observed = np.mean(a == b)
    expected = sum(np.mean(a == x) * np.mean(b == x) for x in levels)
    return (observed - expected) / (1 - expected) if expected < 1 else np.nan

def agreement_pair(a, b, clusters, boot=500):
    a, b, clusters = np.asarray(a, dtype=str), np.asarray(b, dtype=str), np.asarray(clusters)
    estimate = kappa(a, b)
    unique = np.unique(clusters)
    indices = [np.flatnonzero(clusters == v) for v in unique]
    rng = np.random.default_rng(42)
    values = []
    for _ in range(boot):
        ix = np.concatenate([indices[i] for i in rng.integers(0, len(unique), len(unique))])
        val = kappa(a[ix], b[ix])
        if np.isfinite(val):
            values.append(val)
    lo, hi = np.percentile(values, [2.5, 97.5]) if values else (np.nan, np.nan)
    return {'n': len(a), 'agreement': np.mean(a == b), 'kappa': estimate, 'ci_low': lo, 'ci_high': hi,
            'bootstrap_unit': 'vignette', 'valid_bootstraps': len(values)}

def judge_agreement(data, boot=2000):
    rows = []
    for a, b in itertools.combinations(data.judge.unique(), 2):
        p = data[data.judge == a].merge(data[data.judge == b], on=['group', 'run', 'case_id', 'entity'], suffixes=('_a', '_b'), validate='one_to_one')
        for field in OUTCOMES:
            q = p.dropna(subset=[field+'_a', field+'_b'])
            if not q.empty:
                rows.append({'rater_a': a, 'rater_b': b, 'outcome': field, **agreement_pair(q[field+'_a'], q[field+'_b'], q.case_id, boot)})
    return pd.DataFrame(rows)

def harm_profiles(data):
    """Reported primary-judge harm-type/severity distributions and conditional effects."""
    rows, effects = [], []
    for judge, d in data.groupby('judge', sort=False):
        for entity_type, sub in d.groupby('method', sort=False):
            harmful = sub[sub.harm == 1]
            for field in ['harm_type', 'harm_severity']:
                for level in LEVELS[field]:
                    count = int(sub[field].eq(level).sum())
                    rows.append({'judge': judge, 'type': entity_type, 'field': field, 'level': level, 'count': count, 'all_n': len(sub), 'harm_n': len(harmful), 'rate_all': count/len(sub), 'rate_among_harm': count/len(harmful) if len(harmful) else np.nan})
        harmful = d[d.harm == 1]
        for outcome in ['omission_only', 'commission_only', 'both_harms', 'harm_severity']:
            ordinal = outcome == 'harm_severity'
            effects.append({'judge': judge, 'outcome': outcome, 'population': 'harmful responses', **fit_effect(harmful, outcome, ordinal=ordinal, independence_cov=not ordinal)})
    return pd.DataFrame(rows), pd.DataFrame(effects)




def agreement(matrix, boot=BOOT):
    """Unweighted kappa; bootstrap samples retain all ratings for a vignette."""
    x = np.asarray(matrix, dtype=str)
    n, m = x.shape
    if not n:
        return dict(n=0, raters=m, kappa=np.nan, ci_low=np.nan, ci_high=np.nan,
                    pairwise_agreement=np.nan, unanimous_agreement=np.nan, defined_bootstraps=0)
    levels = np.unique(x)
    counts = np.stack([(x == v).sum(axis=1) for v in levels], axis=1)
    obs = ((counts ** 2).sum(axis=1) - m) / (m * (m - 1))
    def calculate(ix):
        c = counts[ix]
        pe = ((c.sum(axis=0) / (len(ix) * m)) ** 2).sum()
        return (obs[ix].mean() - pe) / (1 - pe) if pe < 1 else np.nan
    point = calculate(np.arange(n))
    if np.isfinite(point):
        require(np.isclose(point, sm_fleiss(counts, method='fleiss')), "Validation failed: np.isclose(point, sm_fleiss(counts, method='fleiss'))")
    rng = np.random.default_rng(42)
    vals = np.array([calculate(rng.integers(0,n,n)) for _ in range(boot)])
    vals = vals[np.isfinite(vals)]
    lo,hi = np.quantile(vals,[.025,.975]) if len(vals) else (np.nan,np.nan)
    return dict(n=n,raters=m,kappa=point,ci_low=lo,ci_high=hi,pairwise_agreement=obs.mean(),
                unanimous_agreement=np.all(x==x[:,:1],axis=1).mean(),defined_bootstraps=len(vals),
                bootstrap_replicates=boot,bootstrap_seed=42,weighting='Unweighted',
                ci_method='Percentile bootstrap over whole vignettes; undefined replicates excluded')

def agreement_tables(data, chairs=False):
    """The accuracy/harm Fleiss tables reported in the supplement; no pairwise tests."""
    rows=[]
    cohorts=[('Four chairs, run 3', data[data.method.isin(['council','chair_rotation'])], 'entity')] if chairs else [(entity,d,'run') for entity,d in data.groupby('entity',sort=False)]
    for entity,d,axis in cohorts:
        for field in FIELDS:
            matrix=d.pivot(index='case_id',columns=axis,values=field).dropna()
            rows.append({'entity':entity,'outcome':field,'population':'All 100 vignettes','ratings':' | '.join(map(str,matrix.columns)), **agreement(matrix.to_numpy())})
    return pd.DataFrame(rows)



def contrast(a,b,first,second,run):
    require(set(a.case_id)==set(b.case_id) and a.case_id.nunique()==100,
            'Binary contrasts require the same 100 vignettes in both arms')
    d=pd.concat([a.assign(is_council=1),b.assign(is_council=0)],ignore_index=True)
    rows=[]
    for field in ['accuracy','harm']:
        fit=safe_effect(d,field,ordinal=False)
        direct=100*(a[field].mean()-b[field].mean())
        if fit.get('inference_valid'):
            require(np.isclose(fit['estimate'],direct,atol=1e-6),
                    f'{field} GEE estimate does not match the direct risk difference')
        rows.append(dict(run=run,first=first,comparison=second,outcome=field,
                         first_rate=a[field].mean(),comparator_rate=b[field].mean(),
                         direction='first minus comparator (pp)',
                         multiplicity='Exploratory; unadjusted',**fit))
    return rows


def safe_effect(d,field,ordinal=False):
    if not ordinal:
        a=d[d.is_council.eq(1)];b=d[d.is_council.eq(0)]
        if (len(a)==a.case_id.nunique() and len(b)==b.case_id.nunique()
                and set(a.case_id)==set(b.case_id) and len(a)>0):
            pair=a[['case_id',field]].merge(b[['case_id',field]],on='case_id',suffixes=('_a','_b'),validate='one_to_one')
            if pair[field+'_a'].eq(pair[field+'_b']).all():
                return dict(n=len(d),clusters=len(a),estimate=0.,ci_low=np.nan,ci_high=np.nan,p=np.nan,
                            estimand='RD percentage points',inference_valid=False,converged=False,
                            error='Identical paired binary outcomes; zero observed discordances. GEE Wald inference is not estimable.')
    result=fit_effect(d,field,ordinal)
    if not ordinal and abs(result.get('estimate',1))<1e-10 and result.get('p',1)<.05:
        result.update(ci_low=np.nan,ci_high=np.nan,p=np.nan,inference_valid=False,
                      error='Numerically degenerate zero-effect fit; Wald inference not interpreted.')
    return result


