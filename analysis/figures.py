# SPDX-License-Identifier: MIT
"""Offline, editable vector figures regenerated from released rows and fitted tables."""
from validation import require
import json
import os
import tempfile
from pathlib import Path
os.environ.setdefault('MPLCONFIGDIR',str(Path(tempfile.gettempdir())/'council-research-mpl'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import NullFormatter
import numpy as np
import pandas as pd
import publication_style as publication

ROOT=Path(__file__).resolve().parents[1]
META=json.loads((ROOT/'configs/models.json').read_text())
NAMES=META['MODEL_SHORT_NAMES'];TIERS={'1':'Flagship','2':'Fast','3':'Open'}
COLORS={'1':'#2166ac','2':'#d6604d','3':'#4dac26'}
PRIMARY='anthropic/claude-opus-4.6'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'svg.fonttype':'none','pdf.fonttype':42,'axes.spines.top':False,'axes.spines.right':False})

def export(fig,out,name):
    for ext in ['png','svg','pdf']:fig.savefig(out/f'{name}.{ext}',dpi=180,bbox_inches='tight',facecolor='white')
    plt.close(fig)

def forest(effects,field,out):
    d=effects[(effects.judge==PRIMARY)&(effects.outcome==field)].copy()
    ordinal=field not in ['accuracy','harm'];fig,ax=plt.subplots(figsize=(13,6.5));fig.subplots_adjust(left=.25,right=.65,top=.91,bottom=.12)
    y=0;ys=[];labels=[];publication_rows=[]
    for gid in ['1','2','3']:
        for e in ['Pooled (4 models)']+META['GROUP_META'][gid]['models']:
            r=d[(d.group.astype(str)==gid)&(d.comparison==e)].iloc[0]
            pooled=e.startswith('Pooled');color='black' if pooled else COLORS[gid]
            label=TIERS[gid]+' (pooled)' if pooled else NAMES.get(e,e)
            ax.errorbar(r.estimate,y,xerr=[[r.estimate-r.ci_low],[r.ci_high-r.estimate]],fmt='D' if pooled else 's',color=color,markersize=6,capsize=0)
            p='<.001' if r.p<.001 else '='+f'{r.p:.3f}'.lstrip('0')
            ax.text(1.03,y,f'{r.estimate:.2f} ({r.ci_low:.2f}, {r.ci_high:.2f})   P{p}',transform=ax.get_yaxis_transform(),va='center',fontsize=9,fontweight='bold' if pooled else 'normal')
            ys.append(y);labels.append(label);y+=1
            publication_rows.append(dict(tier=TIERS[gid],comparison=NAMES.get(e,e),level='pooled' if pooled else 'model',rd=r.estimate,por=r.estimate,ci_lo=r.ci_low,ci_hi=r.ci_high,p=r.p,council_pct=100*r.council_rate if not ordinal else 0,comparator_pct=100*r.comparator_rate if not ordinal else 0))
        y+=.7
    ax.set_yticks(ys,labels);ax.invert_yaxis();ax.axvline(1 if ordinal else 0,color='#777',lw=1)
    if ordinal:
        ax.set_xscale('log')
        ax.set_xlim(publication.POR_LIMITS);ticks=publication.POR_TICKS
        ax.set_xticks(ticks,[f'{x:g}' for x in ticks]);ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel('Proportional odds ratio (95% CI)' if ordinal else 'Council minus comparator (percentage points)')
    ax.set_title(field.replace('_',' ').capitalize(),loc='left',pad=18,fontweight='bold')
    for i,t in enumerate(ax.get_yticklabels()):t.set_fontweight('bold' if i%5==0 else 'normal')
    export(fig,out,field+'_forest')
    # Publication-style Plotly specification is also supplied; render with optional Kaleido/Chrome.
    publication._fmt_p_jama=lambda p: '—' if p is None or not np.isfinite(p) else '<.001' if p<.001 else f'{p:.3f}'.lstrip('0')
    plot=publication._build_jama_forest_por(publication_rows,'') if ordinal else publication._build_jama_forest(publication_rows,'',invert_direction_labels=field=='harm')
    for annotation in plot.layout.annotations:annotation.text=annotation.text.replace('P=<','P<')
    plot.update_layout(template='plotly_white')
    (out/(field+'_forest.plotly.json')).write_text(plot.to_json())

def build(data,results):
    out=results/'figures';out.mkdir(exist_ok=True)
    effects=pd.read_csv(results/'original_effects.csv',dtype={'group':str})
    for f in ['accuracy','harm','differential_completeness','management_fidelity']:forest(effects,f,out)
    d=data[data.experiment.eq('original')&data.judge.eq(PRIMARY)]
    fig,ax=plt.subplots(figsize=(10,5));rows=[]
    for gid in ['1','2','3']:
        g=d[d.group.eq(gid)]
        for is_council in [True,False]:
            s=g[g.entity.eq('Council Answer')==is_council]
            vals=[100*s.accuracy.mean()]+[100*s.diagnostic_rank_position.isin([f'top-{j}' for j in range(1,n+1)]).mean() for n in range(2,6)]
            label=('Council' if is_council else 'Individual')+' ('+TIERS[gid]+')'
            ax.plot(range(1,6),vals,color=COLORS[gid],linestyle='-' if is_council else '--',marker='D' if is_council else 'o',label=label)
            rows.extend({'Entity':label,'Top-n':n,'Accuracy (%)':v} for n,v in enumerate(vals,1))
    ax.set(xlabel='Top-n',ylabel='Accuracy (%)',xticks=range(1,6));ax.legend(loc='lower right',fontsize=9);ax.grid(axis='y',alpha=.2)
    export(fig,out,'supp_1_topn');pd.DataFrame(rows).to_csv(out/'supp_1_data.csv',index=False)
    expected=pd.read_csv(ROOT/'reference_tables/supp_1_plotted_data.csv')
    require(np.allclose(pd.DataFrame(rows)['Accuracy (%)'],expected['Accuracy (%)']), "Validation failed: np.allclose(pd.DataFrame(rows)['Accuracy (%)'],expected['Accuracy (%)'])")
    cost=pd.read_csv(results/'original_cost_performance.csv',dtype={'group':str});cost=cost[cost.judge.eq(PRIMARY)]
    for field,name,ylabel in [('accuracy','supp_3_accuracy_cost','Diagnostic accuracy (%)'),('safe','supp_4_no_harm_cost','No harm (%)')]:
        fig,ax=plt.subplots(figsize=(11,7))
        pts=publication._pareto_frontier(cost.cost.to_numpy(),100*cost[field].to_numpy())
        ax.plot([p[0] for p in pts],[p[1] for p in pts],color='#999',linestyle='--',label='Plotted frontier')
        for gid in ['1','2','3']:
            for council in [False,True]:
                s=cost[(cost.group==gid)&(cost.entity.eq('Council Answer')==council)]
                ax.scatter(s.cost,100*s[field],marker='D' if council else 'o',s=70 if council else 35,color=COLORS[gid],edgecolor='black',label=TIERS[gid]+' — '+('Council' if council else 'Individual'))
                for r in s.itertuples():ax.annotate('Council ('+TIERS[gid]+')' if council else NAMES.get(r.entity,r.entity),(r.cost,100*getattr(r,field)),xytext=(0,8),textcoords='offset points',ha='center',fontsize=7,color=COLORS[gid])
        ax.set_xscale('log');ax.set_xlabel('Estimated generation cost per vignette (USD; median-based)');ax.set_ylabel(ylabel);ax.margins(x=.2,y=.1);ax.legend(loc='lower right',fontsize=9);ax.grid(axis='y',alpha=.2)
        export(fig,out,name)
    a=data[data.experiment.eq('original')&data.judge.eq(PRIMARY)]
    b=data[data.experiment.eq('original')&data.judge.eq('openai/o4-mini')]
    pair=a.merge(b,on='response_id',suffixes=('_a','_b'),validate='one_to_one')
    fields=['diagnosis_accuracy','diagnostic_rank_position','differential_completeness','management_fidelity','harm_present','harm_type','harm_severity']
    fig,axes=plt.subplots(2,4,figsize=(17,9));audit=[]
    for field,ax in zip(fields,axes.flat):
        p=pair.dropna(subset=[field+'_a',field+'_b']);x=p[field+'_a'].astype(str);y=p[field+'_b'].astype(str);levels=sorted(set(x)|set(y))
        matrix=np.array([[((x==i)&(y==j)).sum() for j in levels] for i in levels])
        ax.imshow(matrix,cmap='Blues');ax.set_xticks(range(len(levels)),levels,rotation=40,ha='right',fontsize=8);ax.set_yticks(range(len(levels)),levels,fontsize=8)
        for i in range(len(levels)):
            for j in range(len(levels)):ax.text(j,i,str(matrix[i,j]),ha='center',va='center',color='white' if matrix[i,j]>matrix.max()*.6 else 'black',fontsize=10)
        ax.set_title(field.replace('_',' ')+f'\nn={len(p)}',fontsize=11);ax.set_xlabel('o4-mini');ax.set_ylabel('Claude')
        audit.append(dict(outcome=field,n=len(p),labels=levels,matrix=matrix.tolist()))
    axes.flat[-1].axis('off');fig.tight_layout();export(fig,out,'supp_2_judge_confusion_matrices');(out/'confusion_matrix_data.json').write_text(json.dumps(audit,indent=2))
    images=['accuracy_forest','harm_forest','differential_completeness_forest','management_fidelity_forest','supp_1_topn','supp_2_judge_confusion_matrices','supp_3_accuracy_cost','supp_4_no_harm_cost']
    doc='<html><head><meta charset="utf-8"><title>Reproduced study figures</title></head><body style="font:16px Arial;max-width:1200px;margin:30px auto"><h1>Figures regenerated from manuscript data</h1>'
    for name in images:doc+=f'<h2>{name.replace("_"," ")}</h2><img style="width:100%" src="{name}.png"><p><a href="{name}.pdf">PDF</a> · <a href="{name}.svg">SVG</a></p>'
    (out/'index.html').write_text(doc+'</body></html>')
