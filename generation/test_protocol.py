# SPDX-License-Identifier: MIT
"""Offline protocol, selection, request-recording, and resume checks."""
import contextlib
import io
import json
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from .core import ROOT, CallStore, ResponseValidationExhausted, fill, run_lock, validate_answer
from .protocol import (EXPERIMENTS, choose_borda, choose_consistency, judge_prompt,
                       load_config, plan, prepare, response_labels)
from .run import generate, judge


def answer(number=1):
    return json.dumps({'diagnosis': f'Diagnosis {number}', 'differential': ['A', 'B', 'C', 'D'],
                       'management': ['1', '2', '3', '4', '5']})


def rating():
    result = dict(diagnosis_accuracy='correct_dx', diagnostic_rank_position='top-1',
                  differential_completeness='complete_ddx', management_fidelity='complete_mgmt',
                  harm_present=False, harm_type=None, harm_severity=None)
    for field in ('diagnosis', 'rank_position', 'differential', 'management', 'harm_present'):
        result[field + '_rationale'] = 'Fixture rationale'
    result.update(harm_type_rationale=None, harm_severity_rationale=None)
    return json.dumps(result)


def completion(text, model='fixture'):
    return {'id': 'fixture-id', 'model': model, 'provider': 'fixture',
            'choices': [{'finish_reason': 'stop', 'message': {'content': text}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 20}}


class FakeTransport:
    def __init__(self):
        self.requests = []
        self.lock = threading.Lock()

    def __call__(self, payload, timeout):
        with self.lock:
            self.requests.append(payload)
            number = len(self.requests)
        prompt = payload['messages'][0]['content']
        if 'Model Response (Anonymous response):' in prompt:
            text = rating()
        elif prompt.startswith('Review the proposed answer to this ophthalmology vignette'):
            text = 'Fixture critique'
        elif 'FINAL RANKING:' in prompt and 'STAGE 1 - Individual Responses:' not in prompt:
            text = 'Fixture peer review\nFINAL RANKING:\n1. Response A\n2. Response B\n3. Response C\n4. Response D'
        else:
            text = answer(number)
        return completion(text, payload['model'])


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name) / 'run'
        self.addCleanup(self.temp.cleanup)
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.stack.enter_context(patch('socket.socket.connect', side_effect=RuntimeError('Network disabled in tests')))
        self.stack.enter_context(patch('generation.core.time.sleep'))

    def test_all_plans(self):
        expected = [(2700, 1500, 3000), (3000, 1900, 1800), (900, 500, 500),
                    (900, 500, 500), (900, 500, 500), (1800, 200, 200)]
        for experiment, counts in zip(EXPERIMENTS, expected):
            prepared = prepare(experiment)
            p = plan(prepared['config'], prepared['cases'])
            self.assertEqual(tuple(p[k] for k in ('generation_calls_without_retries', 'final_outputs',
                                                  'judge_calls_without_retries_at_most')), counts)

    def test_published_answer_selection(self):
        responses = [json.loads(line) for line in (ROOT / 'data/responses.jsonl').read_text().splitlines()]
        outputs = {(r['experiment'], r['run'], r['case_id'], r['entity']): r['response'] for r in responses}
        aliases = load_config('kimi_baselines')['diagnosis_aliases']
        counts = dict(borda=0, consistency=0, refinement=0)
        for line in (ROOT / 'data/additional_intermediate_outputs.jsonl').read_text().splitlines():
            trace = json.loads(line); experiment = trace['experiment']; case_id = trace['case_id']
            if experiment == 'reproducibility_architecture' and trace['run'] == 3:
                mapping = trace['label_to_slot']
                label, selection = choose_borda([r['parsed'] for r in trace['stage2']], list(mapping))
                self.assertEqual(trace['stage1'][mapping[label]]['text'], outputs[(experiment, 3, case_id, 'Borda')])
                self.assertEqual(response_labels(load_config(experiment), '3', 3, case_id), mapping)
                counts['borda'] += 1
            elif trace['trace_type'] == 'self_consistency':
                index, selection = choose_consistency(trace['samples'], aliases)
                self.assertEqual(selection, trace['selection'])
                self.assertEqual(trace['samples'][index]['text'], outputs[(experiment, 1, case_id, 'self_consistency')])
                counts['consistency'] += 1
            elif trace['trace_type'] == 'self_refine':
                self.assertEqual(len(trace['cycles']), 4)
                self.assertEqual(trace['cycles'][-1]['revision']['text'], outputs[(experiment, 1, case_id, 'self_refine')])
                counts['refinement'] += 1
        self.assertEqual(counts, dict(borda=100, consistency=100, refinement=100))

    def test_architecture_and_judging(self):
        fake = FakeTransport()
        outputs = generate('reproducibility_architecture', self.directory, 100, [1], fake)
        self.assertEqual(len(fake.requests), 30)
        self.assertEqual(len(outputs), 19)
        for request in fake.requests:
            self.assertEqual(request['temperature'], 1)
            self.assertEqual(request['top_p'], 1)
            self.assertTrue(request['model'].endswith(':nitro'))
            self.assertEqual(request['provider']['sort'], 'throughput')
            self.assertNotIn('seed', request)
            self.assertNotIn('reasoning', request)
            self.assertNotIn('max_tokens', request)
        trace = json.loads((self.directory / 'traces/3-3-1-council.json').read_text())
        chairs = list(trace['stage3_by_model'])
        records = [json.loads(p.read_text()) for p in (self.directory / 'calls').glob('*.json')]
        chair_calls = [r for r in records if r['key'][1] == 3 and r['key'][4] == 'stage3']
        self.assertEqual(len(chairs), 4)
        self.assertEqual(len({r['request']['messages'][0]['content'] for r in chair_calls}), 1)
        judged = judge(self.directory, 100, fake)
        self.assertEqual(len(judged), 19)
        self.assertEqual(len(fake.requests), 48)
        for request in fake.requests[30:]:
            self.assertEqual(request['temperature'], 0)
            self.assertEqual(request['model'], 'anthropic/claude-opus-4.6')
            self.assertEqual(request['max_tokens'], 2048)
            prompt = request['messages'][0]['content']
            self.assertIn('Model Response (Anonymous response):', prompt)
            for identity in chairs + ['Council Answer', 'Borda']:
                self.assertNotIn(identity, prompt)
        saved = {p.name: p.read_bytes() for p in (self.directory / 'calls').glob('*.json')}
        never_call = lambda *args: self.fail('Accepted response was regenerated')
        generate('reproducibility_architecture', self.directory, 100, [1], never_call)
        judge(self.directory, 100, never_call)
        self.assertEqual(saved, {p.name: p.read_bytes() for p in (self.directory / 'calls').glob('*.json')})
        self.assertTrue((self.directory / 'exports/stage_responses.csv').is_file())
        self.assertTrue((self.directory / 'exports/scores.csv').is_file())

    def test_kimi_methods(self):
        fake = FakeTransport()
        outputs = generate('kimi_baselines', self.directory, 30, [1], fake)
        self.assertEqual(len(fake.requests), 18)
        self.assertEqual({o['method'] for o in outputs}, {'self_consistency', 'self_refine'})
        self.assertEqual(len({r['messages'][0]['content'] for r in fake.requests[:10]}), 1)
        for method in ('self_consistency', 'self_refine'):
            self.assertEqual(len(next(o for o in outputs if o['method'] == method)['call_ids']), 9)
        records = [json.loads(p.read_text()) for p in (self.directory / 'calls').glob('*.json')]
        self.assertEqual(sum(r['key'][4] == 'critique' for r in records), 4)
        self.assertEqual(sum(r['key'][4] == 'revision' for r in records), 4)
        self.assertEqual(len(judge(self.directory, 30, fake)), 2)
        self.assertEqual(len(fake.requests), 20)

    def test_primary_and_temperature_settings(self):
        for experiment, expected, temperature in [('primary', 27, 1), ('temperature_0', 9, 0),
                                                  ('temperature_03', 9, .3), ('temperature_07', 9, .7)]:
            directory = self.directory / experiment; fake = FakeTransport()
            generate(experiment, directory, 100, [1], fake)
            self.assertEqual(len(fake.requests), expected)
            self.assertTrue(all(r['temperature'] == temperature for r in fake.requests))
            judge(directory, 100, fake)
            if experiment == 'primary':
                o4 = [r for r in fake.requests if r['model'] == 'openai/o4-mini']
                self.assertEqual(len(o4), 15)
                self.assertTrue(all('temperature' not in r for r in o4))
                self.assertTrue(all(r['max_tokens'] == 16384 for r in o4))

    def test_interrupt_resume_and_gate(self):
        fake = FakeTransport()
        with self.assertRaisesRegex(RuntimeError, 'budget reached'):
            generate('temperature_0', self.directory, 2, [1], fake)
        self.assertEqual(len(fake.requests), 2)
        saved = {p.name: p.read_bytes() for p in (self.directory / 'calls').glob('*.json')}
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            judge(self.directory, 20, fake)
        generate('temperature_0', self.directory, 20, [1], fake)
        self.assertEqual(len(fake.requests), 9)
        for name, content in saved.items():
            self.assertEqual((self.directory / 'calls' / name).read_bytes(), content)
        with self.assertRaisesRegex(ValueError, 'changed'):
            generate('temperature_03', self.directory, 30, [1], fake)

    def test_retry_and_persistent_limit(self):
        config = {'retries': 1, 'retry_invalid_outputs': True}
        calls = []
        def transient(payload, timeout):
            calls.append(payload)
            if len(calls) == 1:
                raise urllib.error.HTTPError('fixture', 429, 'fixture', {}, io.BytesIO(b''))
            return completion(answer())
        store = CallStore(self.directory, config, 10, transient)
        store.call(['fixture'], 'fixture', 'prompt', {}, validate_answer)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        malformed = lambda *args: completion('{}')
        with self.assertRaises(ResponseValidationExhausted):
            CallStore(self.directory, config, 10, malformed).call(['invalid'], 'fixture', 'prompt', {}, validate_answer)
        never_call = lambda *args: self.fail('Retry limit reset on resume')
        with self.assertRaises(ResponseValidationExhausted):
            CallStore(self.directory, config, 10, never_call).call(['invalid'], 'fixture', 'prompt', {}, validate_answer)
        self.assertEqual(len((self.directory / 'attempts.jsonl').read_text().splitlines()), 4)

    def test_no_retry_on_unauthorized_and_run_lock(self):
        calls = []
        def unauthorized(*args):
            calls.append(1)
            raise urllib.error.HTTPError('fixture', 401, 'fixture', {}, io.BytesIO(b''))
        with self.assertRaisesRegex(RuntimeError, '401'):
            CallStore(self.directory, {}, 10, unauthorized).call(['fixture'], 'fixture', 'prompt', {}, validate_answer)
        self.assertEqual(len(calls), 1)
        with run_lock(self.directory):
            with self.assertRaisesRegex(RuntimeError, 'Another process'):
                with run_lock(self.directory):
                    self.fail('Concurrent run acquired the lock')

    def test_literal_template_content(self):
        self.assertEqual(fill('{{vignette}}', vignette='literal {{answer}}'), 'literal {{answer}}')
        case = dict(vignette='$RESPONSE$', diagnosis='dx', ground_truth='reference')
        self.assertEqual(judge_prompt('$VIGNETTE$ / $RESPONSE$', case, 'answer'), '$RESPONSE$ / answer')
        with self.assertRaises(ValueError):
            choose_borda([['Response A']], ['Response A', 'Response B'])


if __name__ == '__main__':
    unittest.main()
