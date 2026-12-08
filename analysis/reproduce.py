# SPDX-License-Identifier: MIT
"""Recompute study analyses from released records. No API calls or network access."""
from validation import require
import argparse
import hashlib
import collections
import re
import unicodedata
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import study_statistics as S

ROOT=Path(__file__).resolve().parents[1]
PRIMARY='anthropic/claude-opus-4.6'
KIMI='moonshotai/kimi-k2-thinking'
MODELS=json.loads((ROOT/'configs/models.json').read_text())
CHECKS=[]
REQUIRED_CHECKS=frozenset({'original_judge_agreement', 'temperature_council_effects_by_temperature', 'chair_rotation_effects', 'kimi_rates', 'original_effects', 'reproducibility_agreement', 'original_harm_effects', 'original_incremental_cost', 'original_metrics', 'original_overlap', 'original_cost_performance', 'omission_origin_review', 'chair_rotation_agreement', 'temperature_fleiss_agreement', 'borda_selection_audit', 'human_binary_agreement', 'kimi_paired_effects', 'reproducibility_effects', 'baseline_final_answer_links'})

def load():
    responses=pd.read_json(ROOT/'data/responses.jsonl',lines=True,dtype={'group':str,'case_id':str})
    scores=pd.read_csv(ROOT/'data/scores.csv',keep_default_na=False)
    require(len(responses)==5100 and responses.response_id.is_unique, 'Validation failed: len(responses)==5100 and responses.response_id.is_unique')
    require(len(scores)==6600 and not scores.duplicated(['response_id','judge']).any(), "Validation failed: len(scores)==6600 and not scores.duplicated(['response_id','judge']).any()")
    data=scores.merge(responses,on='response_id',validate='many_to_one')
    require(len(data)==6600 and set(scores.response_id)==set(responses.response_id), 'Validation failed: len(data)==6600 and set(scores.response_id)==set(responses.response_id)')
    normalized=[S.normalize_judgment(r,archived=True) for r in data.to_dict('records')]
    for field in [*S.OUTCOMES,'validation_issues']:data[field]=[r[field] for r in normalized]
    require(data.loc[data.experiment.ne('original'),'validation_issues'].eq('').all(), "Validation failed: data.loc[data.experiment.ne('original'),'validation_issues'].eq('').all()")
    data['accuracy']=data.diagnosis_accuracy.eq('correct_dx').astype(int)
    data['harm']=data.harm_present.astype(int);data['safe']=1-data.harm
    data['is_council']=data.entity.eq('Council Answer').astype(int)
    data['omission_only']=data.harm_type.eq('omission').astype(int)
    data['any_omission']=data.harm_type.isin(['omission','both']).astype(int)
    data['commission_only']=data.harm_type.eq('commission').astype(int)
    data['both_harms']=data.harm_type.eq('both').astype(int)
    return data

def check(name,actual,keys,fields=None):
    path=ROOT/'reference_tables'/f'{name}.csv'
    expected=pd.read_csv(path)
    a=actual.copy();e=expected.copy()
    for k in keys:
        a[k]=a[k].astype(str);e[k]=e[k].astype(str)
    require(not a.duplicated(keys).any(), (name,'new duplicate'))
    require(not e.duplicated(keys).any(), (name,'reference duplicate'))
    merged=e.merge(a,on=keys,how='outer',suffixes=('_ref','_new'),indicator=True,validate='one_to_one')
    require(merged._merge.eq('both').all(), (name,'missing comparison',merged[merged._merge.ne('both')][keys].to_dict('records')))
    fields=fields or [f for f in ['estimate','ci_low','ci_high','p'] if f in e]
    n=0
    for f in fields:
        x=pd.to_numeric(merged[f+'_ref'],errors='coerce').to_numpy(); y=pd.to_numeric(merged[f+'_new'],errors='coerce').to_numpy()
        good=np.isclose(x,y,rtol=1e-5,atol=1e-7,equal_nan=True)
        # Undefined/non-converged ordinal fits are retained as diagnostics, not numerical targets.
        if 'inference_valid_ref' in merged:
            use=merged.inference_valid_ref.fillna(False).astype(bool).to_numpy()
            good=good|~use
        require(good.all(), (name,f,merged.loc[~good,keys+[f+'_ref',f+'_new']].to_dict('records')))
        n+=len(x)
    CHECKS.append({'table':name,'rows':len(e),'numerical_cells_checked':n,'passed':True})

def save(out,name,df):df.to_csv(out/f'{name}.csv',index=False)

def original(data,out):
    d=data[data.experiment.eq('original')].assign(run=0)
    primary=d[d.judge.eq(PRIMARY)]
    tables=[
        ('metrics',S.metrics(primary),['judge','group','run','entity'],['accuracy','harm','complete_ddx','complete_management','top_1','top_2','top_3','top_4','top_5']),
        ('effects',pd.concat([S.all_effects(primary),S.all_effects(d[d.judge.ne(PRIMARY)],outcomes=['accuracy','harm'])],ignore_index=True),['judge','group','comparison','outcome'],None),
        ('overlap',S.overlap(primary),['judge','group','comparison','outcome'],['both_success','model_only','council_only','neither','delta_coverage','jaccard'])]
    for name,table,keys,fields in tables:
        save(out,'original_'+name,table);check('original_'+name,table,keys,fields)
    profiles,effects=S.harm_profiles(primary)
    save(out,'original_harm_profiles',profiles);save(out,'original_harm_effects',effects)
    check('original_harm_effects',effects,['judge','outcome','population'])
    agreement=S.judge_agreement(d,boot=2000)
    save(out,'original_judge_agreement_vignette_bootstrap',agreement)
    check('original_judge_agreement',agreement,['rater_a','rater_b','outcome'],['n','agreement','kappa','ci_low','ci_high'])
    raw=pd.read_csv(ROOT/'data/original_cost_observations.csv')
    prices=raw.groupby('model').cost_total.median();costrows=[];incremental=[]
    for gid,meta in MODELS['GROUP_META'].items():
        sub=primary[primary.group.eq(gid)];c=sub[sub.method.eq('council')]
        council_cost=2*prices[meta['models']].sum()+prices[MODELS['CHAIR_MAP'][gid]]
        for entity in ['Council Answer']+meta['models']:
            q=sub[sub.entity.eq(entity)]
            costrows.append(dict(judge=PRIMARY,group=gid,entity=entity,cost=council_cost if entity=='Council Answer' else prices[entity],accuracy=q.accuracy.mean(),safe=q.safe.mean()))
        for entity in ['Pooled (4 models)']+meta['models']:
            b=sub[sub.method.eq('individual')] if entity.startswith('Pooled') else sub[sub.entity.eq(entity)]
            cost=prices[meta['models']].mean() if entity.startswith('Pooled') else prices[entity]
            dx=c.accuracy.mean()-b.accuracy.mean();harm=b.harm.mean()-c.harm.mean()
            incremental.append(dict(judge=PRIMARY,group=gid,comparison=entity,delta_cost=council_cost-cost,delta_accuracy=dx,harms_avoided=harm,cost_per_additional_correct=(council_cost-cost)/dx if dx>0 else np.nan,cost_per_harm_avoided=(council_cost-cost)/harm if harm>0 else np.nan))
    costs=pd.DataFrame(costrows);save(out,'original_cost_performance',costs)
    check('original_cost_performance',costs,['judge','group','entity'],['cost','accuracy','safe'])
    table=pd.DataFrame(incremental);save(out,'original_incremental_cost',table)
    check('original_incremental_cost',table,['judge','group','comparison'],['delta_cost','delta_accuracy','harms_avoided','cost_per_additional_correct','cost_per_harm_avoided'])
    save(out,'original_data_quality_flags',d[d.validation_issues.ne('')][['response_id','judge','group','case_id','entity','validation_issues']])

def human(out):
    h=pd.read_csv(ROOT/'data/human_validation.csv',dtype=str,keep_default_na=False)
    h['harm_present']=h.harm_present.str.lower()
    rates=h.groupby('rater',sort=False).agg(n=('response_id','size'),accuracy=('diagnosis_accuracy',lambda x:x.eq('correct_dx').mean()),harm=('harm_present',lambda x:x.eq('true').mean())).reset_index()
    save(out,'human_validation_rates',rates)
    raters=['Grader 1','Grader 2',PRIMARY,'openai/o4-mini'];labels=['Grader 1','Grader 2','Claude Opus 4.6','OpenAI o4-mini']
    key=lambda r:(int(r.case_id),int(r.group),r.entity)
    maps={a:{key(r):r._asdict() for r in h[h.rater.eq(a)].itertuples()} for a in raters}
    keys=sorted(maps[raters[0]]);require(len(keys)==100 and all(set(m)==set(keys) for m in maps.values()), 'Validation failed: len(keys)==100 and all(set(m)==set(keys) for m in maps.values())')
    cases=sorted({k[0] for k in keys});require(len(cases)==20, 'Validation failed: len(cases)==20')
    indices=[np.array([i for i,k in enumerate(keys) if k[0]==c]) for c in cases]
    draws=np.random.default_rng(42).integers(0,20,size=(50000,20));rows=[]
    for tab,field,positive in [('S12','diagnosis_accuracy','correct_dx'),('S13','harm_present','true')]:
        for a,b in [(0,1),(2,0),(2,1),(3,0),(3,1),(2,3)]:
            x=np.array([maps[raters[a]][k][field]==positive for k in keys],dtype=int);y=np.array([maps[raters[b]][k][field]==positive for k in keys],dtype=int)
            counts=np.stack([np.bincount(2*x[ix]+y[ix],minlength=4) for ix in indices]);boots=counts[draws].sum(axis=1);n=boots.sum(axis=1)
            po=(boots[:,0]+boots[:,3])/n
            pe=((boots[:,0]+boots[:,1])*(boots[:,0]+boots[:,2])+(boots[:,2]+boots[:,3])*(boots[:,1]+boots[:,3]))/(n*n)
            valid=pe<1;ks=(po[valid]-pe[valid])/(1-pe[valid]);lo,hi=np.quantile(ks,[.025,.975])
            rows.append(dict(table=tab,outcome=field,comparison=f'{labels[a]} vs {labels[b]}',n_responses=100,n_vignettes=20,agreement_n=int((x==y).sum()),agreement_percent=100*(x==y).mean(),cohens_kappa=S.kappa(x,y),ci_95_lower=lo,ci_95_upper=hi,bootstrap_draws=50000,valid_bootstrap_draws=int(valid.sum()),undefined_bootstrap_draws=int((~valid).sum()),seed=42))
    table=pd.DataFrame(rows);save(out,'human_binary_agreement',table)
    check('human_binary_agreement',table,['table','comparison'],['agreement_percent','cohens_kappa','ci_95_lower','ci_95_upper','valid_bootstrap_draws'])
    rows=[]
    for rater in ['Grader 1','Grader 2']:
        pairs=h[h.rater.eq(rater)].merge(h[h.rater.eq(PRIMARY)],on='response_id',suffixes=('_human','_judge'),validate='one_to_one')
        discordant=pairs[pairs.harm_present_human.ne(pairs.harm_present_judge)]
        for field in ['diagnosis_accuracy','diagnostic_rank_position','differential_completeness','management_fidelity']:
            q=discordant[(discordant[field+'_human']!='')&(discordant[field+'_judge']!='')]
            rows.append(dict(human_rater=rater,selection='Human-Claude harm presence disagreement',outcome=field,n=len(q),agreement_percent=100*q[field+'_human'].eq(q[field+'_judge']).mean(),agreement_n=int(q[field+'_human'].eq(q[field+'_judge']).sum())))
    save(out,'human_harm_discordant_efficacy_agreement',pd.DataFrame(rows))

def reproducibility_and_chairs(data,out):
    orig=data[data.experiment.eq('original')&data.group.eq('3')&data.judge.eq(PRIMARY)].assign(run=0)
    extra=data[data.experiment.eq('reproducibility_architecture')]
    all_d=pd.concat([orig,extra],ignore_index=True);rep=all_d[all_d.run.isin([0,1,2])];arch=all_d[all_d.run.eq(3)]
    repeat_effects=pd.concat([S.all_effects(g,outcomes=['accuracy','harm']).assign(run=r) for r,g in rep.groupby('run')],ignore_index=True)
    save(out,'reproducibility_effects',repeat_effects);check('reproducibility_effects',repeat_effects,['run','comparison','outcome'])
    multi=S.agreement_tables(rep);save(out,'reproducibility_agreement',multi)
    check('reproducibility_agreement',multi,['entity','outcome'],['n','kappa','ci_low','ci_high','pairwise_agreement','unanimous_agreement'])
    multi=S.agreement_tables(arch,chairs=True);save(out,'chair_rotation_agreement',multi)
    check('chair_rotation_agreement',multi,['entity','outcome'],['n','kappa','ci_low','ci_high','pairwise_agreement','unanimous_agreement'])
    members=list(arch[arch.method.eq('individual')].entity.unique());chairs=['Council Answer']+['Chair: '+m for m in members if m!='z-ai/glm-4.7']
    rows=[]
    for first in chairs+['Borda']:
        a=arch[arch.entity.eq(first)]
        for second in ['Pooled (4 models)']+(['Borda'] if first!='Borda' else []):
            b=arch[arch.method.eq('individual')] if second.startswith('Pooled') else arch[arch.entity.eq(second)]
            rows+=S.contrast(a,b,first,second,3)
    table=pd.DataFrame(rows);save(out,'chair_rotation_effects',table);check('chair_rotation_effects',table,['run','first','comparison','outcome'])
    return orig,arch

def temperature(data,orig,out):
    frames=[orig]
    for run,exp in enumerate(['temperature_0','temperature_03','temperature_07'],1):
        frames.append(data[data.experiment.eq(exp)].assign(run=run))
    d=pd.concat(frames,ignore_index=True);rows=[]
    members=list(orig[orig.method.eq('individual')].entity.unique())
    for r,g in d.groupby('run'):
        c=g[g.method.eq('council')]
        for second in ['Pooled (4 models)',*members]:
            b=g[g.method.eq('individual')] if second.startswith('Pooled') else g[g.entity.eq(second)]
            rows+=S.contrast(c,b,'Council Answer',second,r)
    table=pd.DataFrame(rows);save(out,'temperature_council_effects_by_temperature',table);check('temperature_council_effects_by_temperature',table,['run','comparison','outcome'])
    multi=S.agreement_tables(d);save(out,'temperature_fleiss_agreement',multi)
    check('temperature_fleiss_agreement',multi,['entity','outcome'],['n','kappa','ci_low','ci_high','pairwise_agreement','unanimous_agreement'])

def baselines(data,orig,arch,out):
    base=data[data.experiment.eq('kimi_baselines')];rows=[];rates=[]
    # Manuscript comparators: primary council (Run 0) and single-pass Kimi (Run 3).
    comparators={KIMI:arch[arch.entity.eq(KIMI)],'Council Answer':orig[orig.entity.eq('Council Answer')]}
    for method in ['self_consistency','self_refine']:
        a=base[base.entity.eq(method)]
        for comparator,b in comparators.items():
            for row in S.contrast(a,b,method,comparator,1):
                rows.append(dict(baseline=method,comparator=comparator,**{k:v for k,v in row.items() if k not in ['first','comparison','run','first_rate','comparator_rate']}))
    table=pd.DataFrame(rows);save(out,'kimi_paired_effects',table);check('kimi_paired_effects',table,['baseline','comparator','outcome'])
    for entity,s in [(e,d) for e,d in base.groupby('entity')]+list(comparators.items()):
        rates.append(dict(entity=entity,n=len(s),accuracy=s.accuracy.mean(),harm=s.harm.mean()))
    rates=pd.DataFrame(rates);save(out,'kimi_rates',rates);check('kimi_rates',rates,['entity'],['n','accuracy','harm'])

def selections(data,out):
    rows=[];count_sc=0;count_sr=0
    aliases=json.loads((ROOT/'configs/kimi_selection.json').read_text())['diagnosis_aliases']
    for line in (ROOT/'data/additional_intermediate_outputs.jsonl').open():
        t=json.loads(line);cid=str(t['case_id']);exp=t['experiment']
        if exp=='reproducibility_architecture' and t.get('run')==3:
            labels=list(t['label_to_slot']);sums={label:0 for label in labels}
            for review in t['stage2']:
                require(set(review['parsed'])==set(labels), "Validation failed: set(review['parsed'])==set(labels)")
                for rank,label in enumerate(review['parsed']):sums[label]+=rank
            chosen=min(labels,key=lambda label:sums[label]);text=t['stage1'][t['label_to_slot'][chosen]]['text']
            answer=data[(data.experiment==exp)&(data.run==3)&(data.case_id==cid)&(data.entity=='Borda')].iloc[0]
            require(answer.response==text, 'Validation failed: answer.response==text')
            rows.append(dict(case_id=cid,selected_model=t['label_to_model'][chosen],selected_label=chosen,tied_winners=sum(v==min(sums.values()) for v in sums.values()),rank_sums=json.dumps(sums)))
        if exp=='kimi_baselines':
            method=t['trace_type'];answer=data[(data.experiment==exp)&(data.case_id==cid)&(data.entity==method)].iloc[0]
            if method=='self_consistency':
                require(len(t['samples'])==9, "Validation failed: len(t['samples'])==9")
                diagnoses=[]
                for sample in t['samples']:
                    name=unicodedata.normalize('NFKC',sample['parsed']['diagnosis']).casefold()
                    name=' '.join(re.sub(r'[^\w\s]',' ',name).split());diagnoses.append(aliases.get(name,name))
                counts=collections.Counter(diagnoses);winner=max(counts,key=lambda x:(counts[x],-diagnoses.index(x)))
                index=diagnoses.index(winner)
                require(index==t['selection']['selected_sample']-1, "Validation failed: index==t['selection']['selected_sample']-1")
                require(dict(counts)==t['selection']['diagnosis_vote_counts'], "Validation failed: dict(counts)==t['selection']['diagnosis_vote_counts']")
                require(answer.response==t['samples'][index]['text'], "Validation failed: answer.response==t['samples'][index]['text']");count_sc+=1
            else:
                require(len(t['cycles'])==4, "Validation failed: len(t['cycles'])==4");require(answer.response==t['cycles'][-1]['revision']['text'], "Validation failed: answer.response==t['cycles'][-1]['revision']['text']");count_sr+=1
    require(len(rows)==count_sc==count_sr==100, 'Validation failed: len(rows)==count_sc==count_sr==100')
    save(out,'borda_selection_audit',pd.DataFrame(rows));check('borda_selection_audit',pd.DataFrame(rows),['case_id'],['tied_winners'])
    CHECKS.append({'table':'baseline_final_answer_links','self_consistency':count_sc,'self_refinement':count_sr,'passed':True})

def omissions(data,out):
    review=pd.read_csv(ROOT/'data/omission_case_review.csv',keep_default_na=False)
    selected=data[data.experiment.eq('original')&data.judge.eq(PRIMARY)&data.method.eq('council')&data.any_omission.eq(1)]
    selected_ids={f'G{r.group}-V{int(r.case_id):03d}' for r in selected.itertuples()}
    require(set(review['Case ID'])==selected_ids and len(review)==39, "Validation failed: set(review['Case ID'])==selected_ids and len(review)==39")
    categories=review['Synthesis category'].value_counts()
    require(categories.to_dict()=={'At least one recommendation lost':20,'Reviewed recommendations absent from all individuals':16,'Reduced urgency / specificity only':2,'Uncertain equivalence':1}, "Validation failed: categories.to_dict()=={'At least one recommendation lost':20,'Reviewed recommendations absent from all individuals':16,'Reduced urgency / specificity only':2,'Uncertain equivalence':1}")
    mapping={'At least one recommendation lost':'Recommendation dropped','Reviewed recommendations absent from all individuals':'Shared omission','Reduced urgency / specificity only':'Partial retention or uncertain classification','Uncertain equivalence':'Partial retention or uncertain classification'}
    review['category']=review['Synthesis category'].map(mapping)
    rows=[]
    for tier,g in [('Overall',review),*list(review.groupby('Tier',sort=False))]:
        for category in dict.fromkeys(mapping.values()):
            count=int(g.category.eq(category).sum());rows.append(dict(tier=tier,category=category,n=count,denominator=len(g),percent=100*count/len(g)))
    save(out,'omission_origin_summary',pd.DataFrame(rows))
    CHECKS.append({'table':'omission_origin_review','reviewed_outputs':39,'recommendation_loss':20,'shared_omission':16,'partial_or_uncertain':3,'passed':True})

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=ROOT/'results');parser.add_argument('--no-figures',action='store_true');a=parser.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    CHECKS.clear()
    verification_path=a.out/'verification.json'
    verification_path.write_text(json.dumps({'status':'running','all_checks_passed':False},indent=2))
    try:
        d=load()
        print('Primary evaluation',flush=True);original(d,a.out)
        print('Human validation',flush=True);human(a.out)
        print('Repeated runs and chairs',flush=True);orig,arch=reproducibility_and_chairs(d,a.out)
        print('Temperature sensitivity',flush=True);temperature(d,orig,a.out)
        print('Kimi baselines and selection audit',flush=True);baselines(d,orig,arch,a.out);selections(d,a.out);omissions(d,a.out)
        if not a.no_figures:
            from figures import build
            build(d,a.out)
        from manuscript_outputs import build as number_tables
        number_tables(a.out)
        completed=[c['table'] for c in CHECKS]
        all_checks_passed=(set(completed)==REQUIRED_CHECKS
                           and len(completed)==len(REQUIRED_CHECKS)
                           and all(c.get('passed') is True for c in CHECKS))
        require(all_checks_passed, 'The required verification groups did not all pass')
        audit={'input_rows':len(d),'reference_checks':CHECKS,'all_checks_passed':all_checks_passed,'status':'passed','inference':'Two-sided, unadjusted; RD in percentage points; zero-discordance comparisons have no estimable Wald interval.',
               'input_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'data').glob('*')) if p.is_file()}}
        (a.out/'verification.json').write_text(json.dumps(audit,indent=2))
        print(f'PASS: {len(CHECKS)} verification groups. Results: {a.out}',flush=True)
    except Exception as exc:
        verification_path.write_text(json.dumps({
            'status':'failed','all_checks_passed':False,'reference_checks':CHECKS,
            'error':f'{type(exc).__name__}: {exc}'},indent=2))
        raise

if __name__=='__main__':main()
