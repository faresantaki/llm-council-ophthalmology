# SPDX-License-Identifier: MIT
"""Reported experiment definitions, prompt assembly, and answer selection."""
import collections
import json
import random
import re
import unicodedata

from .core import ROOT, fill, load_cases, sha

EXPERIMENTS = ('primary', 'reproducibility_architecture', 'temperature_0',
               'temperature_03', 'temperature_07', 'kimi_baselines')


def load_config(experiment):
    if experiment not in EXPERIMENTS:
        raise ValueError(f'Choose an experiment from {EXPERIMENTS}')
    if experiment == 'primary':
        reported = json.loads((ROOT / 'configs/original_reported_protocol.json').read_text())
        models = json.loads((ROOT / 'configs/models.json').read_text())
        config = dict(experiment='primary', generation=reported['generation'], repeats=1,
                      groups={gid: dict(members=g['models'], chair=models['CHAIR_MAP'][gid])
                              for gid, g in reported['tiers'].items()},
                      judges={j: {k: v for k, v in params.items() if v != 'not supplied'}
                              for j, params in reported['judge_parameters'].items()},
                      baselines=[], randomize_labels=True, chair_anonymized=True,
                      provider={'require_parameters': True}, seed=None)
    else:
        configs = json.loads((ROOT / 'configs/experiments.json').read_text())
        config = next(c for c in configs if c['experiment'] == experiment)
    config.update(timeout_seconds=240, retries=3, retry_invalid_outputs=True, concurrency=4)
    config['run_numbers'] = [0] if experiment == 'primary' else list(range(1, config['repeats'] + 1))
    if experiment == 'kimi_baselines':
        selection = json.loads((ROOT / 'configs/kimi_selection.json').read_text())
        config['diagnosis_aliases'] = selection['diagnosis_aliases']
    return config


def ablation_enabled(config, run, option):
    return bool(config.get(option)) and (config.get('ablation_runs') is None or run in config['ablation_runs'])


def entities(config, gid, run):
    if config['experiment'] == 'kimi_baselines':
        return list(config['baselines'])
    group = config['groups'][gid]
    names = [*group['members'], 'Council Answer']
    if ablation_enabled(config, run, 'rotate_chairs'):
        names += ['Chair: ' + model for model in group['members'] if model != group['chair']]
    if ablation_enabled(config, run, 'chairless'):
        names += ['Borda']
    return names


def plan(config, cases):
    generation = outputs = reusable = 0
    for gid in config['groups']:
        for run in config['run_numbers']:
            calls = 18 if config['experiment'] == 'kimi_baselines' else 9 + 3 * ablation_enabled(config, run, 'rotate_chairs')
            generation += calls * len(cases)
            outputs += len(entities(config, gid, run)) * len(cases)
            if config.get('judge_deduplicate_identical_responses') and ablation_enabled(config, run, 'chairless'):
                reusable += len(cases)
    return {'cases': len(cases), 'runs': config['run_numbers'],
            'generation_calls_without_retries': generation,
            'final_outputs': outputs, 'evaluation_records': outputs * len(config['judges']),
            'judge_calls_without_retries_at_most': (outputs - reusable) * len(config['judges']),
            'note': 'Call counts exclude retries. Identical judging requests may reuse a saved evaluation.'}


def stratified_order(cases, seed=42):
    """Prespecified first-half ordering for the 100-case Kimi baseline cohort."""
    if len(cases) != 100:
        raise ValueError('Kimi ordering requires the complete 100-case source before subsetting')
    groups = collections.defaultdict(list)
    for case in sorted(cases, key=lambda c: int(c['case_id'])):
        groups[case['subspecialty']].append(case)
    rng = random.Random(seed)
    for key in sorted(groups):
        rng.shuffle(groups[key])
    allocation = {key: len(rows) // 2 for key, rows in groups.items()}
    odd = sorted(key for key, rows in groups.items() if len(rows) % 2)
    rng.shuffle(odd)
    for key in odd[:50 - sum(allocation.values())]:
        allocation[key] += 1
    first, rest = [], []
    for key in sorted(groups):
        first.extend(groups[key][:allocation[key]])
        rest.extend(groups[key][allocation[key]:])
    rng.shuffle(first); rng.shuffle(rest)
    if len(first) != 50 or len(rest) != 50:
        raise ValueError('Invalid stratified cohort allocation')
    return first + rest


def prepare(experiment, case_ids=None):
    config = load_config(experiment)
    cases = load_cases(ROOT / 'data/vignettes.csv')
    if experiment == 'kimi_baselines':
        cases = stratified_order(cases)
    if case_ids:
        wanted = {str(int(x)) for x in case_ids}
        if wanted - {c['case_id'] for c in cases}:
            raise ValueError('Unknown vignette ID')
        cases = [c for c in cases if c['case_id'] in wanted]
    prompts = {p.stem: p.read_text().strip() for p in sorted((ROOT / 'prompts').glob('*.txt'))}
    signature = {'config': config, 'cases': cases, 'prompts': prompts,
                 'code': {p.name: sha(p.read_text()) for p in sorted((ROOT / 'generation').glob('*.py'))}}
    return signature


def response_labels(config, gid, run, case_id):
    order = list(range(4))
    if config.get('randomize_labels'):
        base = [gid, run, case_id, 'council']
        random.Random(sha([config.get('seed'), base])).shuffle(order)
    return dict(zip([f'Response {chr(65+i)}' for i in range(4)], order))


def peer_and_chair_prompts(prompts, query, answers, mapping, reviews=None):
    responses = '\n\n'.join(f'{label}:\n{answers[slot]["text"]}' for label, slot in mapping.items())
    peer = fill(prompts['stage2'], userQuery=query, responsesText=responses)
    if reviews is None:
        return peer
    rankings = '\n\n'.join(f'Reviewer {i+1}:\n{review["text"]}' for i, review in enumerate(reviews))
    return fill(prompts['stage3'], userQuery=query, stage1Text=responses, stage2Text=rankings) + '\n\n' + prompts['stage3_instructions']


def choose_borda(rankings, labels):
    for ranking in rankings:
        if len(ranking) != len(labels) or set(ranking) != set(labels):
            raise ValueError('Incomplete ranking cannot enter Borda aggregation')
    sums = {label: sum(r.index(label) for r in rankings) for label in labels}
    selected = min(labels, key=lambda label: (sums[label], label))
    return selected, {'rank_sums': sums, 'tie_rule': 'earliest anonymous response label',
                      'tied_winners': [label for label in labels if sums[label] == sums[selected]]}


def normalize_diagnosis(text, aliases):
    text = unicodedata.normalize('NFKC', text).casefold()
    text = ' '.join(re.sub(r'[^\w\s]', ' ', text).split())
    return aliases.get(text, text)


def choose_consistency(answers, aliases):
    diagnoses = [normalize_diagnosis(a['parsed']['diagnosis'], aliases) for a in answers]
    counts = collections.Counter(diagnoses)
    winner = max(counts, key=lambda d: (counts[d], -diagnoses.index(d)))
    index = diagnoses.index(winner)
    return index, {'diagnosis_vote_counts': dict(counts), 'selected_sample': index + 1,
                   'tied_groups': [d for d, count in counts.items() if count == counts[winner]],
                   'rule': 'Plurality diagnosis; earliest sampled answer breaks ties and supplies the full unchanged response'}


def judge_prompt(template, case, response):
    values = {'VIGNETTE': case['vignette'], 'DIAGNOSIS': case['diagnosis'],
              'GROUND_TRUTH': case['ground_truth'], 'RESPONSE': response}
    return re.sub(r'\$(VIGNETTE|DIAGNOSIS|GROUND_TRUTH|RESPONSE)\$', lambda m: values[m[1]], template)
