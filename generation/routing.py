# SPDX-License-Identifier: MIT
"""Provider routing for study generation requests."""


def routed_request(config, key, payload):
    """Logical model IDs stay unchanged; the API routing variant is logged in full."""
    if key[0] == 'judge':
        return payload
    result = dict(payload)
    if config.get('generation_provider') is not None:
        result['provider'] = config['generation_provider']
    if config.get('generation_routing_variant') == 'nitro':
        if ':' in result['model']:
            raise ValueError('Nitro routing requires an unmodified base model ID')
        result['model'] += ':nitro'
    return result

