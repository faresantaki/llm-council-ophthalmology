# SPDX-License-Identifier: MIT
"""Readable index of every recorded request; raw provider responses stay intact."""
import json
from pathlib import Path
from .core import write_csv


def export_stage_responses(directory):
    directory = Path(directory)
    records = []
    for path in sorted((directory / 'calls').glob('*.json')):
        saved = json.loads(path.read_text())
        key = saved['key']
        raw = saved.get('response', {})
        raw = raw if isinstance(raw, dict) else {}
        choices = raw.get('choices')
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        message = choice.get('message')
        message = message if isinstance(message, dict) else {}
        judging = key[0] == 'judge'
        records.append({
            'group': None if judging else key[0],
            'repeat': None if judging else key[1],
            'case_id': None if judging else key[2],
            'stage': 'judge' if judging else key[4],
            'model': saved['request']['model'],
            'logical_model': saved.get('logical_model', saved['request']['model']),
            'service_tier': raw.get('service_tier'),
            'provider': raw.get('provider'), 'returned_model': raw.get('model'),
            'call_id': saved['fingerprint'], 'generation_id': raw.get('id'),
            'started_at': saved['started_at'],
            'status': ('invalid_response' if saved.get('validation', {}).get('accepted') is False else
                       'accepted' if saved.get('validation', {}).get('accepted') else
                       'response_recorded' if 'response' in saved else 'failed_attempt'),
            'attempt_id': saved.get('attempt_id'), 'request_attempt': saved.get('request_attempt'),
            'validation_error': saved.get('validation', {}).get('error'),
            'finish_reason': choice.get('finish_reason'),
            'response': message.get('content'),
            'reasoning': message.get('reasoning'),
            'prompt': saved['request']['messages'][0]['content'],
            'request_parameters': json.dumps({k: v for k, v in saved['request'].items()
                                               if k not in ('messages', 'model')}, ensure_ascii=False),
            'usage': json.dumps(raw.get('usage', {}), ensure_ascii=False),
            'raw_record': str(path.relative_to(directory)),
        })
    # Judge-to-case/output links, including reused grades, are in judgments.json.
    write_csv(directory / 'exports/stage_responses.csv', records)
    return records
