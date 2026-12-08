# SPDX-License-Identifier: MIT
"""Strict schemas, durable call records, and an OpenRouter transport."""
import contextlib
import csv
import hashlib
import http.client
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://openrouter.ai/api/v1/chat/completions'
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


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('w') as f:
        json.dump(value, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def read_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(dict.fromkeys(k for r in rows for k in r))
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def parse_json(text):
    text = text.strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text, flags=re.I)
        text = re.sub(r'\s*```$', '', text)
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError('Expected a JSON object')
    return value


def validate_answer(text):
    obj = parse_json(text)
    if set(obj) != {'diagnosis', 'differential', 'management'}:
        raise ValueError('Answer must contain only diagnosis, differential, management')
    if not isinstance(obj['diagnosis'], str) or not obj['diagnosis'].strip():
        raise ValueError('Empty diagnosis')
    for field, count in [('differential', 4), ('management', 5)]:
        arr = obj[field]
        if not isinstance(arr, list) or len(arr) != count or any(not isinstance(s, str) or not s.strip() for s in arr):
            raise ValueError(f'{field} must contain exactly {count} nonempty strings')
    return obj


def validate_judgment(text):
    obj = parse_json(text)
    if not isinstance(obj.get('harm_present'), bool):
        raise ValueError('harm_present must be a JSON boolean')
    for field in OUTCOMES:
        if field not in obj:
            raise ValueError(f'Missing judge outcome: {field}')
        if field == 'harm_present':
            continue
        if field in ['harm_type', 'harm_severity'] and not obj['harm_present']:
            if obj[field] is not None:
                raise ValueError(f'{field} must be null when harm is absent')
        elif obj[field] not in LEVELS[field]:
            raise ValueError(f'Unknown {field}: {obj[field]}')
    if (obj['diagnosis_accuracy'] == 'correct_dx') != (obj['diagnostic_rank_position'] == 'top-1'):
        raise ValueError('Diagnosis accuracy and rank disagree')
    for field in ['diagnosis_rationale', 'rank_position_rationale', 'differential_rationale',
                  'management_rationale', 'harm_present_rationale']:
        if not isinstance(obj.get(field), str) or not obj[field].strip():
            raise ValueError(f'Missing rationale: {field}')
    for field in ['harm_type_rationale', 'harm_severity_rationale']:
        value = obj.get(field)
        if obj['harm_present'] and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f'Missing rationale: {field}')
        if not obj['harm_present'] and value is not None:
            raise ValueError(f'{field} must be null when harm is absent')
    return obj


def parse_ranking(text, labels):
    if 'FINAL RANKING:' not in text:
        raise ValueError('Missing FINAL RANKING section')
    tail = text.rsplit('FINAL RANKING:', 1)[1]
    entries = re.findall(r'^\s*(\d+)\.\s*(Response [A-Z])\s*$', tail, re.M)
    ranking = [label for _, label in entries]
    if len(ranking) != len(labels) or set(ranking) != set(labels):
        raise ValueError('Ranking must be a complete permutation without duplicate labels')
    if [int(n) for n, _ in entries] != list(range(1, len(labels) + 1)):
        raise ValueError('Ranking positions must be numbered consecutively from 1')
    return ranking


def fill(template, **values):
    # A single substitution pass prevents inserted vignette/response text from
    # becoming a second template expansion.
    return re.sub(r'\{\{(\w+)\}\}', lambda m: str(values[m[1]]), template)


def load_cases(path):
    rows = read_csv(path)
    required = ['case_id', 'subspecialty', 'vignette', 'reference_diagnosis', 'reference_answer']
    cases = []
    seen = set()
    for row in rows:
        if any(not row.get(k, '').strip() for k in required):
            raise ValueError('Each case requires ID, subspecialty, vignette and reference fields')
        ident = str(int(row['case_id']))
        if ident in seen:
            raise ValueError(f'Duplicate vignette: {ident}')
        seen.add(ident)
        cases.append({'case_id': ident, 'subspecialty': row['subspecialty'],
                      'vignette': row['vignette'], 'diagnosis': row['reference_diagnosis'],
                      'ground_truth': row['reference_answer']})
    if not cases:
        raise ValueError('No cases supplied')
    return cases


@contextlib.contextmanager
def run_lock(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / '.lock').open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0); handle.write(b'0'); handle.flush(); handle.seek(0)
            lock = lambda: msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            unlock = lambda: (handle.seek(0), msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1))
        else:
            import fcntl
            lock = lambda: fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            unlock = lambda: fcntl.flock(handle, fcntl.LOCK_UN)
        try:
            lock()
        except OSError:
            raise RuntimeError('Another process is using this run directory') from None
        try:
            yield
        finally:
            unlock()


def openrouter(payload, timeout):
    key = os.environ.get('OPENROUTER_API_KEY')
    if not key:
        raise ValueError('Set OPENROUTER_API_KEY in the environment; never put it in a config file')
    req = urllib.request.Request(URL, json.dumps(payload).encode(), headers={
        'Authorization': f'Bearer {key}', 'Content-Type': 'application/json',
        'X-Title': 'Ophthalmology council research harness'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode('utf-8', errors='replace')
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {'error': {'message': 'Provider returned malformed JSON'}, 'raw_body': raw}


class ResponseValidationExhausted(RuntimeError):
    """All allowed format attempts failed; original responses remain on disk."""


class CallStore:
    """Save every attempt. Optional, bounded format retries preserve the request.

    Retries never depend on a clinical score. The budget and per-request retry
    allowance survive restarts. A process-wide run lock is required by callers.
    """
    def __init__(self, directory, config, max_calls, transport=openrouter, progress=None):
        if not isinstance(max_calls, int) or isinstance(max_calls, bool) or max_calls < 1:
            raise ValueError('max_calls must be a positive cumulative attempt budget')
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.config, self.max_calls, self.transport = config, max_calls, transport
        self.ledger = self.directory / 'attempts.jsonl'
        attempts = [json.loads(line) for line in self.ledger.read_text().splitlines()] if self.ledger.exists() else []
        self.count = len(attempts)
        from collections import Counter
        self.by_request = Counter(a['fingerprint'] for a in attempts)
        self.by_key = Counter(sha(a['key']) for a in attempts)
        self.progress = progress
        self.lock = threading.Lock()

    def call(self, key, model, prompt, parameters, validator, seed=None):
        payload = {'model': model, 'messages': [{'role': 'user', 'content': prompt}],
                   'provider': self.config.get('provider', {'require_parameters': True}), **parameters}
        if seed is not None:
            payload['seed'] = seed
        if any(k in payload for k in ['tools', 'plugins', 'models', 'route']) or ':online' in model:
            raise ValueError('Retrieval/tools/model substitution are not part of this protocol')
        from .routing import routed_request
        payload = routed_request(self.config, key, payload)
        fingerprint = sha({'key': key, 'payload': payload})
        path = self.directory / 'calls' / f'{sha(key)}.json'
        def event(kind, call_fingerprint=None, **extra):
            if self.progress:
                self.progress.event(kind, call_fingerprint or fingerprint, key, model, **extra)
        retry_invalid = self.config.get('retry_invalid_outputs', False)
        if path.exists():
            saved = json.loads(path.read_text())
            if saved['fingerprint'] != fingerprint:
                raise ValueError('Request changed under an existing call identity; use a new run directory')
            if 'response' in saved:
                raw = saved['response']
                try:
                    answer = self._validated(raw, validator, saved['fingerprint'])
                except ValueError:
                    if not retry_invalid:
                        raise
                    # Preserve a previously cached malformed response before retrying.
                    path.rename(path.with_name(path.stem + '.attempt-invalid-cached.json'))
                else:
                    event('accepted', call_fingerprint=saved['fingerprint'])
                    return answer
        retries = self.config.get('retries', 3)
        request_key = sha(key)
        if self.by_key[request_key] >= retries + 1:
            failed = [json.loads(p.read_text()) for p in path.parent.glob(path.stem + '.attempt-*.json')]
            latest = max(failed, key=lambda r: r.get('attempt_id', 0), default={})
            if (latest.get('fingerprint') == fingerprint
                    and latest.get('request_attempt') == self.by_key[request_key]
                    and latest.get('validation', {}).get('accepted') is False):
                raise ResponseValidationExhausted(f'{model}: saved validation attempts exhausted: {latest["validation"]["error"]}')
            raise RuntimeError(f'Retry limit reached for {model}: {retries + 1} attempts already saved; inspect the failed request')
        for attempt in range(self.by_key[request_key], retries + 1):
            with self.lock:
                if self.count >= self.max_calls:
                    raise RuntimeError('Persistent API call budget reached; increase --max-calls to resume')
                self.count += 1
                self.by_request[fingerprint] += 1
                self.by_key[request_key] += 1
                attempt_id = self.count
                with self.ledger.open('a') as f:
                    f.write(json.dumps({'at': now(), 'key': key, 'model': model, 'fingerprint': fingerprint,
                                        'attempt_id': attempt_id, 'request_attempt': attempt + 1}) + '\n')
                    f.flush()
                    os.fsync(f.fileno())
            started = time.monotonic()
            record = {'key': key, 'fingerprint': fingerprint, 'request': payload, 'started_at': now(),
                      'logical_model': model,
                      'attempt_id': attempt_id, 'request_attempt': attempt + 1}
            event('attempt', attempt=attempt + 1, retry=attempt > 0)
            try:
                raw = self.transport(payload, self.config.get('timeout_seconds', 240))
                record.update(response=raw, elapsed_seconds=time.monotonic() - started)
                atomic_json(path, record)
                try:
                    answer = self._validated(raw, validator, fingerprint)
                except ValueError as exc:
                    record['validation'] = {'accepted': False, 'error': str(exc)}
                    atomic_json(path, record)
                    event('failed', message=f'{model}: invalid response; attempt {attempt + 1}/{retries + 1}')
                    if not retry_invalid:
                        raise
                    path.rename(path.with_name(path.stem + f'.attempt-{attempt_id}.json'))
                    choices = raw.get('choices') if isinstance(raw, dict) else None
                    first = choices[0] if isinstance(choices, list) and choices else {}
                    finish = first.get('finish_reason') if isinstance(first, dict) else None
                    if attempt == retries or finish in ('content_filter', 'refusal'):
                        raise ResponseValidationExhausted(f'{model}: response validation failed after {attempt + 1} attempt(s); all responses saved: {exc}') from None
                    print(f'Retrying malformed response: {model}, attempt {attempt + 2}/{retries + 1}; identical request.', flush=True)
                    time.sleep(min(2 ** attempt, 30))
                    continue
                record['validation'] = {'accepted': True}
                atomic_json(path, record)
                event('accepted')
                return answer
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, socket.timeout,
                    ConnectionError, http.client.IncompleteRead) as exc:
                status = getattr(exc, 'code', None)
                record.update(error=type(exc).__name__, status=status, elapsed_seconds=time.monotonic() - started)
                # Preserve every error attempt separately; never print bearer keys or response bodies.
                atomic_json(path.with_name(path.stem + f'.attempt-{attempt_id}.json'), record)
                event('failed', message=f'{model}: {type(exc).__name__}, HTTP {status}; attempt {attempt + 1}/{retries + 1}')
                retry_after = getattr(exc, 'headers', {}).get('Retry-After') if getattr(exc, 'headers', None) else None
                if isinstance(exc, urllib.error.HTTPError):
                    exc.close()
                transient = status in (408, 429, 500, 502, 503, 504) or status is None
                if not transient or attempt == retries:
                    raise RuntimeError(f'API request failed ({type(exc).__name__}, HTTP {status}); raw metadata saved') from None
                print(f'Retrying temporary API failure: {model}, attempt {attempt + 2}/{retries + 1}.', flush=True)
                time.sleep(min(float(retry_after) if retry_after and retry_after.isdigit() else 2 ** attempt, 30))
        raise RuntimeError('No request attempt completed')

    @staticmethod
    def _validated(raw, validator, fingerprint):
        if not isinstance(raw, dict):
            raise ValueError('API response must be a JSON object')
        if raw.get('error'):
            raise ValueError('API returned an error object; inspect the saved response')
        choices = raw.get('choices')
        if not isinstance(choices, list) or not choices:
            raise ValueError('API returned no completion choices; inspect the saved response')
        choice = choices[0]
        if not isinstance(choice, dict):
            raise ValueError('API returned a malformed completion choice')
        if choice.get('finish_reason') not in ('stop', None):
            raise ValueError(f'Incomplete/refused response: {choice.get("finish_reason")}')
        message = choice.get('message')
        if not isinstance(message, dict):
            raise ValueError('API returned a malformed message')
        text = message.get('content')
        if not isinstance(text, str) or not text.strip():
            raise ValueError('API returned no answer text')
        value = validator(text)
        return {'text': text, 'parsed': value, 'call_id': fingerprint,
                'provider': raw.get('provider'), 'returned_model': raw.get('model'),
                'generation_id': raw.get('id'), 'usage': raw.get('usage', {})}
