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
