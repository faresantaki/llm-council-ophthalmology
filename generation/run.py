# SPDX-License-Identifier: MIT
"""Resumable council generation, single-model baselines, and masked evaluation."""
import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .core import (ROOT, CallStore, ResponseValidationExhausted, atomic_json, fill,
                   now, parse_ranking, run_lock, sha, validate_answer, validate_judgment, write_csv)
from .protocol import (ablation_enabled, choose_borda, choose_consistency, entities,
                       judge_prompt, peer_and_chair_prompts, plan, prepare, response_labels)
from .recording import export_stage_responses


def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def checked_directory(directory):
    path = Path(directory).resolve()
    protected = ('data', 'analysis', 'configs', 'prompts', 'figures', 'reference_tables', 'provenance', 'generation')
    if ROOT == path or ROOT.is_relative_to(path) or any(path.is_relative_to(ROOT / part) for part in protected):
        raise ValueError('Use a separate run directory, such as generated_runs/open')
    return path


def parameters(config, model):
    return {k: v for k, v in {**config['generation'], **config.get('model_overrides', {}).get(model, {})}.items() if v is not None}


def output(case, gid, run, entity, method, model, answer, calls, extra=None):
    return {'output_id': sha([gid, run, case['case_id'], entity]), 'case_id': case['case_id'],
            'group': gid, 'run': run, 'entity': entity, 'method': method, 'model': model,
            'response': answer['text'], 'answer': answer['parsed'], 'call_ids': calls,
            'metadata': extra or {}}


class Runner:
    def __init__(self, directory, config, prompts, store):
        self.directory, self.config, self.prompts, self.store = directory, config, prompts, store

    def ask(self, key, model, prompt, validator=validate_answer):
        return self.store.call(key, model, prompt, parameters(self.config, model), validator)

    def parallel(self, work):
        with ThreadPoolExecutor(max_workers=self.config['concurrency']) as pool:
            return list(pool.map(lambda args: self.ask(*args), work))

    def council(self, case, gid, run, save_output):
        group = self.config['groups'][gid]; members, chair = group['members'], group['chair']
        base = [gid, run, case['case_id'], 'council']
        query = fill(self.prompts['stage1'], vignette=case['vignette'])
        answers = self.parallel([(base + ['stage1', i], model, query) for i, model in enumerate(members)])
        for model, answer in zip(members, answers):
            save_output(output(case, gid, run, model, 'individual', model, answer, [answer['call_id']]))
        mapping = response_labels(self.config, gid, run, case['case_id']); labels = list(mapping)
        peer_prompt = peer_and_chair_prompts(self.prompts, query, answers, mapping)
        reviews = self.parallel([(base + ['stage2', i], model, peer_prompt,
                                  lambda text: parse_ranking(text, labels)) for i, model in enumerate(members)])
        synthesis = peer_and_chair_prompts(self.prompts, query, answers, mapping, reviews)
        trace = {'case_id': case['case_id'], 'group': gid, 'run': run,
                 'label_to_slot': mapping, 'label_to_model': {label: members[i] for label, i in mapping.items()},
                 'stage1': answers, 'stage2': reviews, 'chair': chair, 'stage3_by_model': {}}
        trace_path = self.directory / 'traces' / f'{gid}-{run}-{case["case_id"]}-council.json'
        atomic_json(trace_path, trace)
        shared_calls = [a['call_id'] for a in answers + reviews]
        final = self.ask(base + ['stage3', chair], chair, synthesis)
        trace.update(stage3=final); trace['stage3_by_model'][chair] = final
        atomic_json(trace_path, trace)
        save_output(output(case, gid, run, 'Council Answer', 'council', chair, final, shared_calls + [final['call_id']]))
        if ablation_enabled(self.config, run, 'chairless'):
            label, selection = choose_borda([r['parsed'] for r in reviews], labels)
            answer = answers[mapping[label]]; model = members[mapping[label]]
            selection.update(selected_label=label, selected_model=model, selected_call_id=answer['call_id'])
            trace['borda'] = selection; atomic_json(trace_path, trace)
            save_output(output(case, gid, run, 'Borda', 'borda', model, answer, shared_calls, selection))
        if ablation_enabled(self.config, run, 'rotate_chairs'):
            for model in members:
                if model == chair:
                    continue
                answer = self.ask(base + ['stage3', model], model, synthesis)
                trace['stage3_by_model'][model] = answer; atomic_json(trace_path, trace)
                save_output(output(case, gid, run, 'Chair: ' + model, 'chair_rotation', model,
                                   answer, shared_calls + [answer['call_id']]))

    def baselines(self, case, gid, run, save_output):
        model = self.config['baseline_models'][gid]
        query = fill(self.prompts['stage1'], vignette=case['vignette'])
        base = [gid, run, case['case_id'], 'self_consistency']
        samples = []; trace = {'case_id': case['case_id'], 'samples': samples}
        path = self.directory / 'traces' / f'{case["case_id"]}-self_consistency.json'
        for index in range(9):
            samples.append(self.ask(base + ['sample', index + 1], model, query))
            atomic_json(path, trace)
        selected, selection = choose_consistency(samples, self.config['diagnosis_aliases'])
        trace['selection'] = selection; atomic_json(path, trace)
        save_output(output(case, gid, run, 'self_consistency', 'self_consistency', model,
                           samples[selected], [s['call_id'] for s in samples], selection))
        base = [gid, run, case['case_id'], 'self_refine']
        answer = self.ask(base + ['initial', 0], model, query)
        trace = {'case_id': case['case_id'], 'initial': answer, 'cycles': []}
        path = self.directory / 'traces' / f'{case["case_id"]}-self_refine.json'; calls = [answer['call_id']]
        atomic_json(path, trace)
        for index in range(4):
            critique_prompt = fill(self.prompts['refine_critique'], query=query, answer=answer['text'])
            critique = self.ask(base + ['critique', index + 1], model, critique_prompt, lambda text: text)
            cycle = {'round': index + 1, 'critique': critique}; trace['cycles'].append(cycle)
            atomic_json(path, trace)
            prompt = fill(self.prompts['refine_revision'], query=query, answer=answer['text'], critique=critique['text'])
            answer = self.ask(base + ['revision', index + 1], model, prompt)
            cycle['revision'] = answer; atomic_json(path, trace)
            calls.extend([critique['call_id'], answer['call_id']])
        save_output(output(case, gid, run, 'self_refine', 'self_refine', model, answer, calls,
                           {'rounds': 4, 'selection': 'Final revision; no score-based selection'}))


def manifest_and_outputs(directory):
    manifest = read_json(directory / 'manifest.json', {})
    fields = ('config', 'cases', 'prompts', 'code')
    if not all(k in manifest for k in fields) or sha({k: manifest[k] for k in fields}) != manifest.get('signature_hash'):
        raise ValueError('Missing or inconsistent run manifest')
    code = {p.name: sha(p.read_text()) for p in sorted((ROOT / 'generation').glob('*.py'))}
    if manifest['code'] != code:
        raise ValueError('Generation code changed; preserve this run and use a new directory')
    config = manifest['config']
    outputs = read_json(directory / 'outputs.json', [])
    expected = {sha([gid, run, c['case_id'], e]) for gid in config['groups']
                for run in config['run_numbers'] for c in manifest['cases'] for e in entities(config, gid, run)}
    if len(outputs) != len(expected) or {o['output_id'] for o in outputs} != expected:
        raise ValueError(f'Generation incomplete: {len(outputs)}/{len(expected)} outputs')
    accepted = {}
    for path in (directory / 'calls').glob('*.json'):
        record = read_json(path, {})
        if record.get('validation', {}).get('accepted'):
            accepted[record['fingerprint']] = record
    for o in outputs:
        if o['output_id'] != sha([o['group'], o['run'], o['case_id'], o['entity']]) or validate_answer(o['response']) != o['answer']:
            raise ValueError('Output identity or response does not match its saved record')
        for call_id in o['call_ids']:
            if not isinstance(call_id, str) or call_id not in accepted:
                raise ValueError('Output refers to a missing or unaccepted call')
        if not any(accepted[ident]['response']['choices'][0]['message']['content'] == o['response']
                   for ident in o['call_ids']):
            raise ValueError('Output text does not match a linked accepted call')
    return manifest, outputs


def generate(experiment, directory, max_calls, case_ids=None, transport=None):
    directory = checked_directory(directory); signature = prepare(experiment, case_ids)
    config, cases, prompts = (signature[k] for k in ('config', 'cases', 'prompts'))
    with run_lock(directory):
        path = directory / 'manifest.json'
        manifest = read_json(path, None)
        if manifest is not None and manifest.get('signature_hash') != sha(signature):
            raise ValueError('Config, prompts, cases, or code changed: use a new run directory')
        if manifest is None:
            if any(p.name != '.lock' for p in directory.iterdir()):
                raise ValueError('Run directory must be empty or contain a matching manifest')
            atomic_json(path, {'created_at': now(), 'signature_hash': sha(signature), **signature, 'plan': plan(config, cases)})
        store = CallStore(directory, config, max_calls, **({'transport': transport} if transport else {}))
        runner = Runner(directory, config, prompts, store)
        saved = {o['output_id']: o for o in read_json(directory / 'outputs.json', [])}
        def save_output(o):
            saved[o['output_id']] = o
            atomic_json(directory / 'outputs.json', list(saved.values()))
        atomic_json(directory / 'generation_status.json', {'status': 'running', 'updated_at': now()})
        try:
            for run in config['run_numbers']:
                for gid in config['groups']:
                    for position, case in enumerate(cases, 1):
                        if experiment == 'kimi_baselines':
                            runner.baselines(case, gid, run, save_output)
                        else:
                            runner.council(case, gid, run, save_output)
                        print(f'Run {run}, tier {gid}: {position}/{len(cases)} cases complete; {len(saved)} outputs saved', flush=True)
            manifest_and_outputs(directory)
            export_tables(directory, list(saved.values()))
            atomic_json(directory / 'generation_status.json', {'status': 'complete', 'updated_at': now()})
            return list(saved.values())
        except Exception as exc:
            atomic_json(directory / 'generation_status.json', {'status': 'failed', 'error': str(exc), 'updated_at': now()})
            raise
        finally:
            export_stage_responses(directory)


def judge(directory, max_calls, transport=None):
    directory = checked_directory(directory)
    with run_lock(directory):
        manifest, outputs = manifest_and_outputs(directory)
        config, prompts = manifest['config'], manifest['prompts']
        cases = {c['case_id']: c for c in manifest['cases']}
        store = CallStore(directory, config, max_calls, **({'transport': transport} if transport else {}))
        records = {(r['judge'], r['output_id']): r for r in read_json(directory / 'judgments.json', [])}
        unresolved = {}; seen = {}; random.Random(42).shuffle(outputs)
        atomic_json(directory / 'judge_status.json', {'status': 'running', 'updated_at': now()})
        try:
            for model, params in config['judges'].items():
                for o in outputs:
                    prompt = judge_prompt(prompts['judge'], cases[o['case_id']], o['response'])
                    identity = sha([model, params, prompt]); deduplicate = config.get('judge_deduplicate_identical_responses', False)
                    key = ['judge', model, 'identical_prompt', identity] if deduplicate else ['judge', model, o['output_id']]
                    try:
                        answer = store.call(key, model, prompt, params, validate_judgment)
                    except ResponseValidationExhausted as exc:
                        unresolved[(model, o['output_id'])] = {'output_id': o['output_id'], 'judge': model,
                            'case_id': o['case_id'], 'reason': str(exc), 'request_key': key, 'scores_changed': False}
                        atomic_json(directory / 'unresolved_judgments.json', list(unresolved.values()))
                        continue
                    records[(model, o['output_id'])] = {**o, 'judge': model, 'judgment': answer['parsed'],
                        'judge_call_id': answer['call_id'], 'judgment_reused_from_output_id': seen.get(identity) if deduplicate else None}
                    seen.setdefault(identity, o['output_id'])
                    atomic_json(directory / 'judgments.json', list(records.values()))
                    print(f'Evaluated {len(records)}/{len(outputs)*len(config["judges"])} outputs', flush=True)
            atomic_json(directory / 'unresolved_judgments.json', list(unresolved.values()))
            expected = {(j, o['output_id']) for j in config['judges'] for o in outputs}
            if unresolved or set(records) != expected:
                raise ValueError('Unresolved evaluations remain; original responses are saved and no ratings were changed')
            for row in records.values():
                validate_judgment(json.dumps(row['judgment']))
            export_tables(directory, outputs, list(records.values()))
            atomic_json(directory / 'judge_status.json', {'status': 'complete', 'updated_at': now()})
            return list(records.values())
        except Exception as exc:
            atomic_json(directory / 'judge_status.json', {'status': 'failed', 'error': str(exc), 'updated_at': now()})
            raise
        finally:
            export_stage_responses(directory)


def export_tables(directory, outputs, judgments=None):
    write_csv(directory / 'exports/responses.csv', [
        {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in o.items()} for o in outputs])
    if judgments is not None:
        write_csv(directory / 'exports/scores.csv', [{
            'output_id': j['output_id'], 'case_id': j['case_id'], 'group': j['group'], 'run': j['run'],
            'entity': j['entity'], 'judge': j['judge'], 'judge_call_id': j['judge_call_id'],
            'judgment_reused_from_output_id': j.get('judgment_reused_from_output_id'), **j['judgment']} for j in judgments])
