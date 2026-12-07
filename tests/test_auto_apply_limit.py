from datetime import datetime, timezone

import pytest

from bot.sources.jobboard import source as module
from bot.sources.linkedin.source import LinkedInSource


def test_daily_limit_defers_once_and_resumes_next_day(monkeypatch, telegram):
    now = datetime(2026, 12, 6, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(module, "_now", lambda: now)
    source = LinkedInSource()
    source._browser = object()
    source.answers.set_item("li-old", {"status": "applied", "submitted_at": now.isoformat()})
    source.answers.set_item("li-new", {"status": "queued", "job": {"title": "Dev"}})
    source.tick({})
    source.tick({})
    assert source.answers.get_item("li-new")["status"] == "queued"
    assert len(telegram.of("sendMessage")) == 1
    monkeypatch.setattr(module, "_now", lambda: datetime(2026, 12, 7, 15, tzinfo=timezone.utc))
    monkeypatch.setattr(module.profile, "load_profile", lambda config: {})
    monkeypatch.setattr(source, "run_auto_application", lambda *args: module.apply_form.Outcome("blocked", detail="blocked"))
    monkeypatch.setattr(source, "_manual", lambda *args: None)
    source.answers.set_item("li-new", {"status": "queued", "job": {"title": "Dev"}, "application_url": "https://example.org", "resume_path": "x"})
    source.tick({})
    assert source.answers.get_item("li-new")["status"] == "processing"


def test_mark_submitting_records_time(monkeypatch):
    now = datetime(2026, 12, 6, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(module, "_now", lambda: now)
    source = LinkedInSource()
    source._mark_submitting("li-1", {})()
    assert source.answers.get_item("li-1")["submitted_at"] == now.isoformat()


@pytest.mark.parametrize("limit", [-1, 1.5, True, "1"])
def test_invalid_limit_prevents_start(limit):
    source = LinkedInSource()
    source.is_enabled({"linkedin": {"enabled": True, "application": {"max_auto_per_day": limit}}})
    assert not source.start(None)


def test_zero_limit_never_processes(monkeypatch, telegram):
    source = LinkedInSource()
    source._browser = object()
    source.answers.set_item("li-1", {"status": "queued", "job": {"title": "Dev"}})
    monkeypatch.setattr(module.profile, "load_profile", lambda config: pytest.fail("must not process"))
    source.tick({"linkedin": {"application": {"max_auto_per_day": 0}}})
    assert source.answers.get_item("li-1")["status"] == "queued"


def test_one_tick_processes_only_one_ready_item(monkeypatch):
    source = LinkedInSource()
    source._browser = object()
    for job_id in ("li-1", "li-2"):
        source.answers.set_item(job_id, {"status": "queued", "job": {"title": "Dev"}, "application_url": "https://example.org", "resume_path": "x"})
    runs = []
    monkeypatch.setattr(module.profile, "load_profile", lambda config: {})
    monkeypatch.setattr(source, "run_auto_application", lambda item, *args, **kwargs: runs.append(item["job"]) or module.apply_form.Outcome("blocked", detail="blocked"))
    monkeypatch.setattr(source, "_manual", lambda *args: None)
    source.tick({"linkedin": {"application": {"max_auto_per_day": 5}}})
    assert len(runs) == 1
    assert source.answers.get_item("li-2")["status"] == "queued"
