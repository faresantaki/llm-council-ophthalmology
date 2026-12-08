# SPDX-License-Identifier: MIT
"""Number the reported numerical tables using the manuscript supplement."""
import json
from pathlib import Path
import pandas as pd

def build(results):
    results=Path(results)
    def read(name): return pd.read_csv(results/(name+'.csv'))
    metrics=read('original_metrics');overlap=read('original_overlap')
    effects=read('original_effects');profiles=read('original_harm_profiles');harm=read('original_harm_effects')
    human=read('human_binary_agreement');repeat=read('reproducibility_effects')
    temp=read('temperature_council_effects_by_temperature');chairs=read('chair_rotation_effects')
    sensitivity=effects[effects.judge.eq('openai/o4-mini')]
    tables={
        1:metrics[['group','entity','n','accuracy','harm']],
        2:overlap[overlap.outcome.eq('accuracy')],
        3:overlap[overlap.outcome.eq('safe')],
        4:profiles[profiles.field.eq('harm_type')].assign(outcome=lambda d:d.level.map({'omission':'omission_only','commission':'commission_only','both':'both_harms'})).merge(harm.drop(columns=['judge']),on='outcome',validate='many_to_one'),
        5:profiles[profiles.field.eq('harm_severity')].assign(outcome='harm_severity').merge(harm.drop(columns=['judge']),on='outcome',validate='many_to_one'),
        6:read('omission_origin_summary'),
        7:metrics[['group','entity','n','complete_ddx','complete_management']],
        8:read('original_judge_agreement_vignette_bootstrap'),
        9:sensitivity[sensitivity.outcome.eq('accuracy')],
        10:sensitivity[sensitivity.outcome.eq('harm')],
        11:read('human_validation_rates'),
        12:human[human.outcome.eq('diagnosis_accuracy')],
        13:human[human.outcome.eq('harm_present')],
        14:read('human_harm_discordant_efficacy_agreement'),
        15:read('original_incremental_cost'),
        16:repeat[repeat.outcome.eq('accuracy')],
        17:repeat[repeat.outcome.eq('harm')],
        18:read('reproducibility_agreement'),
        19:temp[temp.outcome.eq('accuracy')],
        20:temp[temp.outcome.eq('harm')],
        21:read('temperature_fleiss_agreement'),
        22:chairs[chairs.comparison.eq('Pooled (4 models)')&chairs['first'].ne('Borda')],
        23:read('chair_rotation_agreement'),
        24:chairs[chairs['first'].eq('Borda')|chairs.comparison.eq('Borda')],
        25:read('kimi_rates'),
        26:read('kimi_paired_effects'),
    }
    manifest={}
    for number,table in tables.items():
        filename=f'supplemental_table_{number:02}.csv'
        table.to_csv(results/filename,index=False)
        manifest[str(number)]={'file':filename,'rows':len(table)}
    (results/'manuscript_table_index.json').write_text(json.dumps(manifest,indent=2))
