from datetime import datetime, timezone

from bot import approvals
from bot.sources.linkedin import client, store, views
from bot.sources.linkedin.source import LinkedInSource


def test_store_deduplicates_id_url_and_republication():
    job = {"id": "li-1", "title": "Dev", "company": "Ácme", "job_url": "https://x/1"}
    store.register(job, "pending_approval")
    assert store.duplicate_reason(job, 30) == "id"
    assert store.duplicate_reason({**job, "id": "li-2"}, 30) == "url"
    assert store.duplicate_reason({**job, "id": "li-3", "job_url": "https://x/3", "company": "Acme"}, 30) == "fingerprint"


def test_search_queues_only_new_eligible_jobs(monkeypatch, telegram, tmp_path):
    (tmp_path / "Profile.csv").write_text("First Name,Last Name\nAda,Lovelace\n")
    (tmp_path / "Positions.csv").write_text("Company Name,Title\nAcme,Dev\n")
    config = {"profile": {"linkedin_export": str(tmp_path)}, "linkedin": {"enabled": True, "search": {"keywords": ["python"]}, "evaluation": {"enabled": False}}}
    job = client.normalize_row({"id": "li-1", "title": "Dev <script>", "company": "Acme", "job_url": "https://x/1"}, datetime.now(timezone.utc))
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([job], 0, 0, [], False, 1, 0))
    source = LinkedInSource()
    assert source.is_enabled(config) and source.start(None)
    source.run_cycle(config)
    assert approvals.get_pending("li-1") is not None
    assert store.get("li-1")["status"] == "pending_approval"
    assert "&lt;script&gt;" in telegram.last("sendMessage")["text"]
    source.run_cycle(config)
    assert len(telegram.of("sendMessage")) == 1


def test_start_without_profile_fails():
    source = LinkedInSource()
    source.is_enabled({"linkedin": {"enabled": True, "search": {"keywords": ["python"]}}})
    assert not source.start(None)


def test_telegram_failure_does_not_record_job(monkeypatch, telegram, tmp_path):
    (tmp_path / "Profile.csv").write_text("First Name,Last Name\nAda,Lovelace\n")
    (tmp_path / "Positions.csv").write_text("Company Name,Title\nAcme,Dev\n")
    config = {"profile": {"linkedin_export": str(tmp_path)}, "linkedin": {"enabled": True, "search": {"keywords": ["x"]}, "evaluation": {"enabled": False}}}
    job = client.normalize_row({"id": "li-2", "title": "Dev", "job_url": "https://x/2"}, datetime.now(timezone.utc))
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([job], 0, 0, [], False, 1, 0))
    source = LinkedInSource()
    source.is_enabled(config)
    telegram.down = True
    source.run_cycle(config)
    assert store.get("li-2") is None


def test_blocked_search_extends_backoff(monkeypatch, tmp_path):
    (tmp_path / "Profile.csv").write_text("First Name,Last Name\nAda,Lovelace\n")
    (tmp_path / "Positions.csv").write_text("Company Name,Title\nAcme,Dev\n")
    config = {"profile": {"linkedin_export": str(tmp_path)}, "linkedin": {"enabled": True, "search": {"keywords": ["x"]}}}
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([], 0, 0, ["429"], True, 1, 0))
    source = LinkedInSource()
    source.is_enabled(config)
    source.run_cycle(config)
    assert store.last_search()["blocked_streak"] == 1


def test_approval_snapshot(snapshot):
    job = {"id": "li-1", "title": "Dev <script>", "company": "Acme", "job_url": "https://example.com", "description": "Python"}
    snapshot("linkedin_aprovacao", {"text": views.approval_text(job, None), "keyboard": views.approval_keyboard(job["id"])})


def test_approval_text_stays_within_telegram_limit():
    job = {"id": "li-9", "title": "A" * 5000, "company": "X" * 5000, "job_url": "https://example.com", "description": "<long>" * 2000}
    assert len(views.approval_text(job, None)) <= 4096


def test_duplicates_are_not_evaluated_and_low_scores_are_recorded(monkeypatch, tmp_path):
    from bot.sources.linkedin import source as module
    (tmp_path / "Profile.csv").write_text("First Name,Last Name\nAda,Lovelace\n")
    (tmp_path / "Positions.csv").write_text("Company Name,Title\nAcme,Dev\n")
    config = {"profile": {"linkedin_export": str(tmp_path)}, "linkedin": {"enabled": True, "search": {"keywords": ["x"]}, "evaluation": {"min_score": 60}}}
    old = client.normalize_row({"id": "li-old", "title": "Old", "company": "Acme", "job_url": "https://x/old"}, datetime.now(timezone.utc))
    low = client.normalize_row({"id": "li-low", "title": "Junior", "company": "Other", "job_url": "https://x/low"}, datetime.now(timezone.utc))
    store.register(old, "applied")
    calls = []
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([old, low], 0, 0, [], False, 1, 0))
    monkeypatch.setattr(module.ai_writer, "evaluate_job", lambda job, *a: calls.append(job["id"]) or {"score": 20, "summary": "Low", "strengths": [], "gaps": []})
    source = LinkedInSource()
    source.is_enabled(config)
    source.run_cycle(config)
    assert calls == ["li-low"] and store.get("li-low")["status"] == "low_score"
    assert approvals.get_pending("li-low") is None


def test_scan_filters_and_skips_republished_job(monkeypatch, tmp_path):
    from bot.sources.linkedin import source as module
    (tmp_path / "Profile.csv").write_text("First Name,Last Name\nAda,Lovelace\n")
    (tmp_path / "Positions.csv").write_text("Company Name,Title\nAcme,Dev\n")
    config = {"profile": {"linkedin_export": str(tmp_path)}, "linkedin": {"search": {"keywords": ["x"]}, "filters": {"exclude_keywords": ["sales"]}, "evaluation": {"enabled": False}}}
    def make(id, title, company, url):
        return client.normalize_row({"id": id, "title": title, "company": company, "job_url": url}, datetime.now(timezone.utc))
    store.register(make("li-old", "Dev", "Acme", "https://x/old"), "applied")
    jobs = [make("li-repost", "Dev", "Acme", "https://x/new"), make("li-filtered", "Sales", "Other", "https://x/sales"), make("li-queued", "Python", "Third", "https://x/python")]
    calls = []
    monkeypatch.setattr(client, "search", lambda *a, **k: calls.append(True) or client.SearchResult(jobs, 0, 0, [], False, 1, 0))
    source = LinkedInSource()
    source.is_enabled(config)
    source.run_cycle(config)
    source.run_cycle(config)
    assert len(calls) == 1
    assert store.get("li-repost") is None
    assert store.get("li-filtered")["status"] == "filtered"
    assert store.get("li-queued")["status"] == "pending_approval"


def test_views_publication_and_salary():
    from datetime import date
    assert views.published_ago("2026-12-06", date(2026, 12, 6)) == "hoje"
    assert views.published_ago("2026-12-05", date(2026, 12, 6)) == "há 1 dia"
    assert views.published_ago(None, date(2026, 12, 6)) == "não informada"
    assert views.salary_text({}) == "não informado"


def test_approval_snapshot_with_evaluation(snapshot):
    job = {"id": "li-evaluated", "title": "Developer", "company": "Acme", "job_url": "https://example.com", "description": "Python"}
    evaluation = {"score": 80, "summary": "Bom encaixe", "strengths": ["Python"], "gaps": ["Cloud"]}
    snapshot("linkedin_aprovacao_avaliada", {"text": views.approval_text(job, evaluation), "keyboard": views.approval_keyboard(job["id"])})


def test_blocked_backoff_prevents_search(monkeypatch):
    config = {"linkedin": {"search": {"keywords": ["x"]}, "monitoring": {"interval_minutes": 15}}}
    monkeypatch.setattr(store, "last_search", lambda: {"last_search": datetime.now(timezone.utc).isoformat(), "blocked_streak": 2})
    monkeypatch.setattr(client, "search", lambda *a, **k: (_ for _ in ()).throw(AssertionError("unexpected search")))
    LinkedInSource().run_cycle(config)


def test_search_failure_is_returned_without_exception(monkeypatch):
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["x"], "detect_easy_apply": False}}})
    def fail(**kwargs):
        raise OSError("connection failed")
    result = client.search(settings, scrape=fail, sleep=lambda _: None)
    assert result.jobs == [] and result.errors == ["connection failed"]


def _cfg(tmp_path, **section):
    (tmp_path / "Profile.csv").write_text("First Name,Last Name\nAda,Lovelace\n")
    (tmp_path / "Positions.csv").write_text("Company Name,Title\nAcme,Dev\n")
    return {"profile": {"linkedin_export": str(tmp_path)}, "linkedin": {"enabled": True, "search": {"keywords": ["x"]}, "monitoring": {"interval_minutes": 15}, **section}}


def test_ai_is_called_once_when_telegram_fails_then_recovers(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import source as module
    config = _cfg(tmp_path)
    job = client.normalize_row({"id": "li-n", "title": "Dev", "company": "Acme", "job_url": "https://x/n"}, datetime.now(timezone.utc))
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([job], 0, 0, [], False, 1, 0))
    calls = []
    monkeypatch.setattr(module.ai_writer, "evaluate_job", lambda j, *a: calls.append(j["id"]) or {"score": 90, "summary": "ok", "strengths": [], "gaps": []})
    source = LinkedInSource()
    source.is_enabled(config)
    telegram.down = True
    source.run_cycle(config)
    assert store.get("li-n")["status"] == "notify_failed"
    telegram.down = False
    source.run_cycle(config)
    assert calls == ["li-n"]
    assert store.get("li-n")["status"] == "pending_approval"
    assert approvals.get_pending("li-n") is not None
    assert "90/100" in telegram.last("sendMessage")["text"]


def test_cap_is_checked_before_evaluating(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import source as module
    config = _cfg(tmp_path, max_per_cycle=1)
    jobs = [client.normalize_row({"id": f"li-c{i}", "title": f"Dev{i}", "company": f"C{i}", "job_url": f"https://x/c{i}"}, datetime.now(timezone.utc)) for i in range(3)]
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult(jobs, 0, 0, [], False, 1, 0))
    calls = []
    monkeypatch.setattr(module.ai_writer, "evaluate_job", lambda j, *a: calls.append(j["id"]) or {"score": 90, "summary": "ok", "strengths": [], "gaps": []})
    source = LinkedInSource()
    source.is_enabled(config)
    source.run_cycle(config)
    assert calls == ["li-c0"]


def test_blocked_search_logs_warning(monkeypatch, tmp_path, caplog):
    (tmp_path / "Profile.csv").write_text("First Name,Last Name\nAda,Lovelace\n")
    (tmp_path / "Positions.csv").write_text("Company Name,Title\nAcme,Dev\n")
    config = {"profile": {"linkedin_export": str(tmp_path)}, "linkedin": {"enabled": True, "search": {"keywords": ["x"]}}}
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([], 0, 0, ["429"], True, 1, 0))
    source = LinkedInSource()
    source.is_enabled(config)
    with caplog.at_level("WARNING"):
        source.run_cycle(config)
    assert any(r.levelname == "WARNING" and "blocked" in r.getMessage() for r in caplog.records)
