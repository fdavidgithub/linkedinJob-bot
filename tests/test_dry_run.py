from datetime import datetime, timezone

from bot import approvals, dry_run
from bot.sources.linkedin import client, source, store


def test_simulation_never_queues_or_registers(monkeypatch, telegram, tmp_path):
    job = client.normalize_row({"id": "li-1", "title": "Dev", "company": "Acme", "job_url": "https://example.com"}, datetime.now(timezone.utc))
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([job], 0, 0, [], False, 1, 0))
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "skills": [], "positions": []})
    monkeypatch.setattr(source.ai_writer, "evaluate_job", lambda *a: None)
    monkeypatch.setattr(store, "register", lambda *a, **k: (_ for _ in ()).throw(AssertionError("registered")))
    instance = source.LinkedInSource()
    config = {"linkedin": {"search": {"keywords": ["x"]}}}
    seen = set()
    instance.simulate_cycle(config, seen, with_resume=False)
    assert "[DRY RUN]" in telegram.last("sendMessage")["text"]
    assert "reply_markup" not in telegram.last("sendMessage")
    assert seen == {"li-1"}
    from pathlib import Path
    assert not Path(store.DATA_PATH).exists()
    assert not Path(approvals.DATA_PATH).exists()
    instance.simulate_cycle(config, seen, with_resume=False)
    # job + summary on the first cycle, only the summary on the second (job already seen)
    assert len(telegram.of("sendMessage")) == 3


def test_seen_is_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(dry_run, "SEEN_PATH", str(tmp_path / "seen.json"))
    dry_run.save_seen({"li-1"})
    assert dry_run.load_seen() == {"li-1"}


def test_once_runs_one_cycle_without_delivery(monkeypatch, telegram):
    import sys
    from bot import email_sender
    from bot.sources.linkedin import apply_form
    job = client.normalize_row({"id": "li-2", "title": "Dev", "job_url": "https://example.com/2"}, datetime.now(timezone.utc))
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([job], 0, 0, [], False, 1, 0))
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "skills": [], "positions": []})
    monkeypatch.setattr(dry_run, "load_dotenv", lambda: None)
    monkeypatch.setattr(dry_run.bot_main, "load_config", lambda: {"linkedin": {"enabled": True, "search": {"keywords": ["x"]}, "evaluation": {"enabled": False}}})
    monkeypatch.setattr(sys, "argv", ["dry_run.py", "--once", "--no-resume"])
    monkeypatch.setattr(email_sender, "send", lambda *a, **k: (_ for _ in ()).throw(AssertionError("email sent")))
    monkeypatch.setattr(apply_form, "run_application", lambda *a, **k: (_ for _ in ()).throw(AssertionError("applied")))
    dry_run.main()
    assert dry_run.load_seen() == {"li-2"}
    assert any("[DRY RUN]" in p["text"] for p in telegram.of("sendMessage"))
    assert store.get("li-2") is None


def test_simulation_generates_at_most_one_resume(monkeypatch, telegram, tmp_path):
    from bot import resume
    jobs = [client.normalize_row({"id": f"li-{i}", "title": "Dev", "company": "Acme", "job_url": f"https://example.com/{i}"}, datetime.now(timezone.utc)) for i in (1, 2)]
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult(jobs, 0, 0, [], False, 1, 0))
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "skills": [], "positions": [], "contact": {}})
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    source.LinkedInSource().simulate_cycle({"linkedin": {"search": {"keywords": ["x"]}, "evaluation": {"enabled": False}}, "resume": {"tailor": False}}, set(), True)
    assert len(telegram.of("sendDocument")) == 1
    assert "[DRY RUN]" in telegram.last("sendDocument")["caption"]


def test_simulation_respects_max_per_cycle(monkeypatch, telegram):
    jobs = [client.normalize_row({"id": f"li-{i}", "title": f"Dev{i}", "company": f"C{i}", "job_url": f"https://example.com/{i}"}, datetime.now(timezone.utc)) for i in range(4)]
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult(jobs, 0, 0, [], False, 1, 0))
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "skills": [], "positions": [], "contact": {}})
    counts = source.LinkedInSource().simulate_cycle({"linkedin": {"search": {"keywords": ["x"]}, "evaluation": {"enabled": False}, "max_per_cycle": 2}}, set(), False)
    assert counts["sent"] == 2 and len(telegram.of("sendMessage")) == 3  # 2 jobs + summary


def _config():
    return {"linkedin": {"search": {"keywords": ["x"]}, "evaluation": {"enabled": False}}}


def test_blocked_search_is_reported(monkeypatch, telegram, snapshot, caplog):
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([], 0, 0, ["response status code 429 (blocked: use a proxy)"], True, 1, 0))
    monkeypatch.setattr(source.profile, "load_profile", lambda config: (_ for _ in ()).throw(AssertionError("evaluated")))
    with caplog.at_level("WARNING"):
        counts = source.LinkedInSource().simulate_cycle(_config(), set(), False)
    assert counts["sent"] == 0
    messages = telegram.of("sendMessage")
    assert len(messages) == 1
    assert "proxy" not in messages[0]["text"].lower()
    snapshot("linkedin_dry_run_bloqueado", messages[0]["text"])
    assert any(r.levelname == "WARNING" and "blocked" in r.getMessage() for r in caplog.records)


def test_failed_search_without_jobs_is_reported(monkeypatch, telegram, snapshot):
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([], 0, 0, ["timeout", "boom"], False, 2, 0))
    source.LinkedInSource().simulate_cycle(_config(), set(), False)
    snapshot("linkedin_dry_run_erro", telegram.last("sendMessage")["text"])
    assert len(telegram.of("sendMessage")) == 1


def test_cycle_summary_is_sent(monkeypatch, telegram, snapshot, caplog):
    jobs = [client.normalize_row({"id": f"li-{i}", "title": f"Dev{i}", "company": f"C{i}", "job_url": f"https://example.com/{i}"}, datetime.now(timezone.utc)) for i in range(3)]
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult(jobs, 0, 0, [], False, 2, 0))
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "skills": [], "positions": [], "contact": {}})
    config = {"linkedin": {"search": {"keywords": ["x"]}, "evaluation": {"enabled": False}, "filters": {"exclude_keywords": ["dev1"]}}}
    with caplog.at_level("INFO"):
        source.LinkedInSource().simulate_cycle(config, {"li-0"}, False)
    snapshot("linkedin_dry_run_resumo", telegram.last("sendMessage")["text"])
    assert any("Dry run summary" in r.getMessage() for r in caplog.records)


def test_main_opens_and_closes_requested_browser(monkeypatch):
    import sys
    from contextlib import nullcontext
    calls = []
    class Browser:
        def close(self): calls.append('close')
    class Chromium:
        def launch(self, headless):
            calls.append(headless)
            return Browser()
    class Engine:
        chromium = Chromium()
    class Source:
        name = 'fake'
        supports_dry_run = True
        needs_browser = True
        def start(self, browser): calls.append('start')
        def simulate_cycle(self, *args): calls.append('cycle')
    monkeypatch.setattr(dry_run, 'sync_playwright', lambda: nullcontext(Engine()))
    monkeypatch.setattr(dry_run, 'load_dotenv', lambda: None)
    monkeypatch.setattr(dry_run.bot_main, 'load_config', lambda: {})
    monkeypatch.setattr(dry_run.registry, 'enabled_sources', lambda config: [Source()])
    monkeypatch.setattr(sys, 'argv', ['dry_run.py', '--once', '--headless'])
    dry_run.main()
    assert calls == [True, 'start', 'cycle', 'close']


def test_default_browser_is_visible(monkeypatch):
    import sys
    from contextlib import nullcontext
    calls = []
    class Browser:
        def close(self): pass
    class Chromium:
        def launch(self, headless):
            calls.append(headless)
            return Browser()
    class Engine:
        chromium = Chromium()
    class Source:
        name = 'fake'
        supports_dry_run = True
        needs_browser = True
        def start(self, browser): pass
        def simulate_cycle(self, *args): pass
    monkeypatch.setattr(dry_run, 'sync_playwright', lambda: nullcontext(Engine()))
    monkeypatch.setattr(dry_run, 'load_dotenv', lambda: None)
    monkeypatch.setattr(dry_run.bot_main, 'load_config', lambda: {})
    monkeypatch.setattr(dry_run.registry, 'enabled_sources', lambda config: [Source()])
    monkeypatch.setattr(sys, 'argv', ['dry_run.py', '--once'])
    dry_run.main()
    assert calls == [False]


def test_main_continues_if_browser_fails(monkeypatch, caplog):
    import sys
    from contextlib import nullcontext
    class Chromium:
        def launch(self, **kwargs): raise RuntimeError('no display')
    class Engine:
        chromium = Chromium()
    calls = []
    class Source:
        name = 'fake'
        supports_dry_run = True
        needs_browser = True
        def simulate_cycle(self, *args): calls.append('cycle')
    monkeypatch.setattr(dry_run, 'sync_playwright', lambda: nullcontext(Engine()))
    monkeypatch.setattr(dry_run, 'load_dotenv', lambda: None)
    monkeypatch.setattr(dry_run.bot_main, 'load_config', lambda: {})
    monkeypatch.setattr(dry_run.registry, 'enabled_sources', lambda config: [Source()])
    monkeypatch.setattr(sys, 'argv', ['dry_run.py', '--once'])
    with caplog.at_level('WARNING'):
        dry_run.main()
    assert calls == ['cycle'] and any('browser' in record.message.lower() for record in caplog.records)


def test_gupy_simulation_runs_once_without_persistence(monkeypatch, telegram, snapshot):
    from pathlib import Path
    from bot.sources.gupy.source import GupySource
    from bot.sources.gupy import client as gclient
    from bot.sources.linkedin.apply_form import Outcome
    instance = GupySource()
    config = {'gupy': {'enabled': True, 'search': {'keywords': ['Python']}, 'evaluation': {'enabled': False}, 'application': {'auto_apply': True}}}
    instance.is_enabled(config)
    instance._browser = object()
    jobs = [{'id': 'gp-1', 'source': 'gupy', 'title': 'Dev', 'company': 'Acme', 'job_url': 'https://company.gupy.io/job/1', 'description': 'Python'}]
    monkeypatch.setattr(instance, 'search', lambda settings: gclient.SearchResult(jobs, 0, 0, [], False, 1, 0))
    monkeypatch.setattr(instance, 'application_channel', lambda job, config: 'auto_form')
    monkeypatch.setattr(source.profile, 'load_profile', lambda config: {'name': 'Ada', 'contact': {}, 'positions': []})
    calls = []
    def apply(item, facts, answers, on_submit, dry_run=False):
        calls.append(dry_run)
        item['cover_letter'] = 'Python'
        return Outcome('submitted_unconfirmed', 'Simulation only', filled=[{'label': 'Área', 'value': 'Python'}])
    monkeypatch.setattr(instance, 'run_auto_application', apply)
    instance.simulate_cycle(config, set(), False)
    assert calls == [True]
    assert not Path(instance.store.DATA_PATH).exists() and not Path(instance.answers.APPLY_PATH).exists()
    message = next(m['text'] for m in telegram.of('sendMessage') if 'Simulação de candidatura' in m['text'])
    snapshot('gupy_dry_run_candidatura', message)


def _gupy_dry_run(monkeypatch, channel):
    from bot.sources.gupy.source import GupySource
    from bot.sources.gupy import client as gclient
    instance = GupySource()
    config = {'gupy': {'enabled': True, 'search': {'keywords': ['Python']}, 'evaluation': {'enabled': False}, 'application': {'auto_apply': True}}}
    instance.is_enabled(config)
    instance._browser = object()
    jobs = [{'id': f'gp-{i}', 'source': 'gupy', 'title': f'Dev{i}', 'company': 'Acme', 'job_url': f'https://company.gupy.io/job/{i}', 'description': 'Python'} for i in (1, 2)]
    monkeypatch.setattr(instance, 'search', lambda settings: gclient.SearchResult(jobs, 0, 0, [], False, 1, 0))
    monkeypatch.setattr(source.profile, 'load_profile', lambda config: {'name': 'Ada', 'contact': {}, 'positions': []})
    monkeypatch.setattr(instance, 'application_channel', channel(instance))
    instance.simulate_cycle(config, set(), False)


def test_dry_run_explains_why_the_application_was_not_simulated(monkeypatch, telegram, snapshot):
    def channel(instance):
        def fake(job, config):
            instance._application_error = 'Sessão da Gupy não importada'
            return 'manual'
        return fake
    _gupy_dry_run(monkeypatch, channel)
    notes = [m['text'] for m in telegram.of('sendMessage') if 'não simulada' in m['text']]
    assert len(notes) == 1  # once per cycle, not once per job
    assert 'Sessão da Gupy não importada' in notes[0]
    snapshot('gupy_dry_run_nao_simulada', notes[0])


def test_dry_run_explains_missing_automatic_channel_without_reason(monkeypatch, telegram):
    _gupy_dry_run(monkeypatch, lambda instance: lambda job, config: 'manual')
    assert any('não simulada' in m['text'] for m in telegram.of('sendMessage'))
