"""Minimal client for an Anthropic-compatible Messages API (standard library only).

Configuration comes only from environment variables, read at call time:
  ANTHROPIC_BASE_URL    gateway base URL (default: https://api.anthropic.com)
  CODE_CHAT_MODEL       model ID for this feature (optional, takes precedence)
  ANTHROPIC_MODEL       model ID (used if CODE_CHAT_MODEL is not set)
  ANTHROPIC_AUTH_TOKEN  sent as "Authorization: Bearer ..." (or)
  ANTHROPIC_API_KEY     sent as "x-api-key: ..."
Credentials are never logged, stored or included in error messages.
"""
import json
import os
import urllib.error
import urllib.request

TIMEOUT_SECONDS = 60
MAX_RESPONSE_TOKENS = 800


class LLMNotConfigured(Exception):
    pass


class LLMError(Exception):
    pass


def complete(system: str, user: str) -> str:
    base = os.environ.get('ANTHROPIC_BASE_URL', 'https://api.anthropic.com').rstrip('/')
    model = os.environ.get('CODE_CHAT_MODEL') or os.environ.get('ANTHROPIC_MODEL')
    bearer = os.environ.get('ANTHROPIC_AUTH_TOKEN')
    api_key = os.environ.get('ANTHROPIC_API_KEY')
    if not model or not (bearer or api_key):
        raise LLMNotConfigured('ANTHROPIC_MODEL and a credential env var are required.')
    if not base.startswith(('https://', 'http://')):
        raise LLMNotConfigured('ANTHROPIC_BASE_URL must be an http(s) URL.')

    url = base + ('/messages' if base.endswith('/v1') else '/v1/messages')
    headers = {'content-type': 'application/json', 'anthropic-version': '2023-06-01'}
    if bearer:
        headers['authorization'] = f'Bearer {bearer}'
    else:
        headers['x-api-key'] = api_key
    body = json.dumps({
        'model': model,
        'max_tokens': MAX_RESPONSE_TOKENS,
        'system': system,
        'messages': [{'role': 'user', 'content': user}],
    }).encode()

    request = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        hint = (
            ' Check that CODE_CHAT_MODEL (or ANTHROPIC_MODEL) is a full model ID the '
            'gateway accepts, not a shorthand alias.'
            if e.code in (400, 404) else ''
        )
        raise LLMError(f'AI service returned HTTP {e.code}.{hint}') from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise LLMError('Could not reach the AI service.') from None
    except ValueError:
        raise LLMError('AI service returned an unreadable response.') from None

    text = ''.join(
        block.get('text', '') for block in data.get('content', []) if block.get('type') == 'text'
    )
    if not text.strip():
        raise LLMError('AI service returned an empty answer.')
    return text
