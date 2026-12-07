import pytest
import requests
from bot import ai_writer


class Response:
    def __init__(self, status, payload):
        self.status_code, self.payload = status, payload

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def ok(content):
    return Response(200, {'choices': [{'message': {'content': content}}]})


@pytest.fixture
def api(monkeypatch):
    calls, outcomes = [], []
    monkeypatch.setenv('PROVIDER_API_KEY', 'secret')
    monkeypatch.setenv('AI_REQUEST_TIMEOUT_SECONDS', '17')
    def post(url, **kwargs):
        calls.append((url, kwargs))
        result = outcomes.pop(0)
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(requests, 'post', post)
    return calls, outcomes


def test_payload_and_text(api):
    calls, outcomes = api
    outcomes.append(ok('  hello  '))
    assert ai_writer._generate_with_openrouter('user', 'model', 'system', 123) == 'hello'
    url, args = calls[0]
    assert url == 'https://openrouter.ai/api/v1/chat/completions'
    assert args['headers'] == {'Authorization': 'Bearer secret', 'Content-Type': 'application/json', 'X-Title': 'linkedinJob-bot'}
    assert args['json'] == {'model': 'model', 'messages': [{'role': 'system', 'content': 'system'}, {'role': 'user', 'content': 'user'}], 'max_tokens': 123}
    assert args['timeout'] == 17


def test_content_parts(api):
    api[1].append(ok([{'type': 'text', 'text': ' hello '}, {'type': 'text', 'text': 'world '}]))
    assert ai_writer._generate_with_openrouter('p', 'm') == 'hello world'


@pytest.mark.parametrize('failure', [Response(429, {}), Response(503, {}), requests.Timeout('timeout'), requests.ConnectionError('network')])
def test_retry_transient(api, failure):
    api[1].extend([failure, ok('ok')])
    assert ai_writer._generate_with_openrouter('p', 'm') == 'ok'
    assert len(api[0]) == 2


def test_exhaustion(api):
    api[1].extend([Response(503, {}) for _ in range(4)])
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert len(api[0]) == 4


@pytest.mark.parametrize('response', [Response(400, {}), Response(200, {'error': 'bad'}), Response(200, ValueError('bad json')), Response(200, requests.exceptions.JSONDecodeError('bad json', '', 0)), Response(200, {'choices': []}), ok(None)])
def test_permanent_errors(api, response):
    api[1].append(response)
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert len(api[0]) == 1


def test_error_message_logged_without_secrets(api, caplog):
    api[1].append(Response(401, {'error': {'message': 'No auth credentials', 'code': 401}}))
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert 'HTTP 401' in caplog.text and 'No auth credentials' in caplog.text
    assert 'secret' not in caplog.text and 'Bearer' not in caplog.text


def test_error_field_in_200_logs_value(api, caplog):
    api[1].append(Response(200, {'error': 'quota exceeded'}))
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert 'HTTP 200' in caplog.text and 'quota exceeded' in caplog.text


def test_non_json_error_body_snippet(api, caplog):
    resp = Response(400, ValueError('bad'))
    resp.text = 'x' * 500
    api[1].append(resp)
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert 'HTTP 400' in caplog.text and 'x' * 300 in caplog.text and 'x' * 301 not in caplog.text


@pytest.mark.parametrize('payload', [{'choices': []}, {'choices': [{}]}, {'choices': [{'message': {'content': None}}]}, {'choices': 'x'}, {}])
def test_unexpected_format_logged(api, caplog, payload):
    api[1].append(Response(200, payload))
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert 'OpenRouter response has an unexpected format' in caplog.text
    assert len(api[0]) == 1


def test_parts_without_text_count_as_empty(api):
    api[1].append(ok([{'type': 'text', 'text': 'a'}, {'type': 'image'}, {'type': 'text'}, {'type': 'text', 'text': 'b'}]))
    assert ai_writer._generate_with_openrouter('p', 'm') == 'ab'


def test_non_string_text_part_does_not_raise(api):
    api[1].append(ok([{'type': 'text', 'text': 5}, {'type': 'text', 'text': 'a'}, {'type': 'text', 'text': None}, 'x']))
    assert ai_writer._generate_with_openrouter('p', 'm') == 'a'


@pytest.mark.parametrize('content', [[{'type': 'text', 'text': 5}], [{'type': 'text', 'text': ['a']}, 'x'], [{'type': 'image'}], []])
def test_no_string_text_part_is_unexpected_format(api, content):
    api[1].append(ok(content))
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert len(api[0]) == 1


@pytest.mark.parametrize('payload', [[], ['a'], 'text', None])
def test_non_dict_json_body_returns_none_without_retry(api, payload):
    api[1].append(Response(200, payload))
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert len(api[0]) == 1


def test_missing_key(api, monkeypatch):
    monkeypatch.delenv('PROVIDER_API_KEY')
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert not api[0]


def test_evaluate_job_integration(api):
    api[1].append(ok('{"score":70,"summary":"ok","strengths":[],"gaps":[]}'))
    assert ai_writer.evaluate_job({}, 'profile', {'ai': {'provider': 'openrouter'}})['score'] == 70


def test_effort_sent_as_reasoning(api):
    api[1].append(ok('x'))
    assert ai_writer._generate_with_openrouter('p', 'm', 's', 10, effort='medium') == 'x'
    assert api[0][0][1]['json']['reasoning'] == {'effort': 'medium'}


def test_truncated_response_logs_finish_reason(api, caplog):
    payload = {'model': 'deepseek/x', 'usage': {'completion_tokens': 1200},
               'choices': [{'finish_reason': 'length', 'message': {'content': '{"score": 9'}}]}
    api[1].append(Response(200, payload))
    assert ai_writer._generate_with_openrouter('p', 'm') == '{"score": 9'
    assert 'truncated' in caplog.text and 'deepseek/x' in caplog.text and 'ai.effort' in caplog.text
    assert 'unexpected format' not in caplog.text


def test_truncated_empty_response_is_not_unexpected_format(api, caplog):
    api[1].append(Response(200, {'choices': [{'finish_reason': 'length', 'message': {'content': None}}]}))
    assert ai_writer._generate_with_openrouter('p', 'm') is None
    assert 'truncated' in caplog.text and 'unexpected format' not in caplog.text


def test_evaluate_job_sends_configured_effort(api):
    api[1].append(ok('{"score":70,"summary":"ok","strengths":[],"gaps":[]}'))
    config = {'ai': {'provider': 'openrouter', 'model': 'm', 'effort': 'none'}}
    assert ai_writer.evaluate_job({}, 'profile', config)['score'] == 70
    assert api[0][0][1]['json']['reasoning'] == {'effort': 'none'}
