from bot.sources.gupy import source as module
from bot.sources.gupy.source import GupySource
from bot.sources.linkedin.apply_form import Outcome


def test_auto_channel_requires_session(monkeypatch):
    source = GupySource()
    job = {'job_url': 'https://company.gupy.io/job/1'}
    assert source.application_channel(job, {}) == 'manual'
    monkeypatch.setattr(module.os.path, 'exists', lambda path: False)
    assert source.application_channel(job, {'gupy': {'application': {'auto_apply': True}}}) == 'manual'
    assert source._application_error == 'Sessão da Gupy não importada'


def test_auto_channel_records_details(monkeypatch):
    source = GupySource()
    monkeypatch.setattr(module.os.path, 'exists', lambda path: True)
    monkeypatch.setattr(module.client, 'fetch_job_details', lambda url: {'open': True, 'apply_url': 'https://company.gupy.io/apply', 'steps': [{'name': 'Interview'}]})
    job = {'job_url': 'https://company.gupy.io/job/1'}
    assert source.application_channel(job, {'gupy': {'application': {'auto_apply': True}}}) == 'auto_form'
    assert job['application_url'] == 'https://company.gupy.io/apply'
    assert job['gupy_steps'] == [{'name': 'Interview'}]


def test_failed_cover_letter_is_cached_and_does_not_block(monkeypatch):
    source = GupySource()
    source._config = {}
    source._browser = object()
    calls = []
    monkeypatch.setattr(module.profile, 'load_profile', lambda config: {})
    monkeypatch.setattr(module.profile, 'profile_text', lambda person: 'Python')
    monkeypatch.setattr(module.ai_writer, 'write_cover_letter', lambda *args: calls.append(1) or None)
    seen = []
    monkeypatch.setattr(module.apply, 'run_application', lambda browser, item, *args, **kwargs: seen.append(item.copy()) or Outcome('needs_answers'))
    item = {'job': {}, 'status': 'processing'}
    source.run_auto_application(item, {}, {}, lambda: None)
    source.run_auto_application(item, {}, {}, lambda: None)
    assert len(calls) == 2 and item['cover_letter'] is None
    assert all('cover_letter' in x and x['cover_letter'] is None for x in seen)


def test_success_text_names_next_steps_and_no_letter():
    source = GupySource()
    item = {'job': {'title': 'Dev', 'company': 'Acme', 'gupy_steps': [{'name': 'Cadastro', 'category': 'registration'}, {'name': 'Entrevista', 'category': 'interview'}, {'name': 'Contratação', 'category': 'hiring'}]}, 'cover_letter': None}
    text = source.success_text(item)
    assert 'Dev' in text and 'Entrevista' in text and 'Contratação' not in text
    assert 'Enviada sem texto de apresentação gerado' in text


def test_delivery_queues_and_tick_confirms(monkeypatch, tmp_path, telegram):
    from bot.sources.jobboard import source as base
    source = GupySource()
    source._config = {'gupy': {'application': {'auto_apply': True}}}
    source._browser = object()
    monkeypatch.setattr(module.os.path, 'exists', lambda path: True)
    monkeypatch.setattr(module.client, 'fetch_job_details', lambda url: {'open': True, 'apply_url': 'https://company.gupy.io/apply', 'steps': []})
    monkeypatch.setattr(base.profile, 'load_profile', lambda config: {})
    monkeypatch.setattr(base.resume, 'build_resume', lambda *args, **kwargs: {'path': str(tmp_path / 'cv'), 'tailored': True})
    monkeypatch.setattr(module.profile, 'profile_text', lambda person: 'Python')
    monkeypatch.setattr(module.ai_writer, 'write_cover_letter', lambda *args: 'Python')
    def send(browser, item, facts, answers, ai, salaries, on_submit, dry_run=False):
        on_submit()
        return Outcome('applied')
    monkeypatch.setattr(module.apply, 'run_application', send)
    job = {'id': 'gp-1', 'title': 'Dev', 'company': 'Acme', 'job_url': 'https://company.gupy.io/job/1'}
    source.store.register(job, 'pending_approval')
    assert source.deliver({'project': job, 'proposal': {}})[0]
    assert source.answers.get_item('gp-1')['status'] == 'queued'
    source.tick(source._config)
    assert source.answers.get_item('gp-1')['status'] == 'applied'
    assert source.answers.get_item('gp-1')['cover_letter'] == 'Python'
    assert 'Candidatura enviada' in telegram.last('sendMessage')['text']


def test_success_and_session_snapshots(snapshot):
    source = GupySource()
    item = {'job': {'title': 'Dev', 'company': 'Acme', 'gupy_steps': [{'name': 'Entrevista', 'category': 'interview'}]}, 'cover_letter': None}
    snapshot('gupy_candidatura_enviada', {'text': source.success_text(item)})
    snapshot('gupy_sessao_expirada', {'text': source.views.gupy_session_text()})


def test_closed_job_is_manual(monkeypatch):
    source = GupySource()
    monkeypatch.setattr(module.os.path, 'exists', lambda path: True)
    monkeypatch.setattr(module.client, 'fetch_job_details', lambda url: {'open': False})
    assert source.application_channel({'job_url': 'https://company.gupy.io/job/1'}, {'gupy': {'application': {'auto_apply': True}}}) == 'manual'
    assert source._application_error == 'Inscrições encerradas'


def test_telegram_answer_is_shared():
    source = GupySource()
    source.answers.set_item('gp-1', {'status': 'waiting_answers', 'questions': [{'qid': 'q1', 'label': 'Área de atuação?', 'options': [], 'answer': None}]})
    assert source._answer_question('gp-1', 'q1', 'Python')
    assert source.answers.get_answers()['area de atuacao'] == 'Python'


def test_session_notice_is_sent_once_per_day(monkeypatch, telegram):
    source = GupySource()
    monkeypatch.setattr(source.views, 'send_manual_application', lambda *args: True)
    for job_id in ('gp-1', 'gp-2'):
        item = {'job': {'id': job_id}, 'resume_path': 'unused'}
        source._manual(job_id, item, module.apply.SESSION_ERROR)
    assert len([message for message in telegram.of('sendMessage') if 'Reimporte' in message['text']]) == 1


def test_captcha_does_not_send_cookie_notice(monkeypatch, telegram):
    source = GupySource()
    monkeypatch.setattr(source.views, 'send_manual_application', lambda *args: True)
    item = {'job': {'id': 'gp-1'}, 'resume_path': 'unused'}
    source._manual('gp-1', item, module.apply.CAPTCHA_ERROR)
    assert not [message for message in telegram.of('sendMessage') if 'Reimporte' in message['text']]
