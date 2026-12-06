from datetime import datetime, timezone

from bot import dry_run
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
    instance.simulate_cycle(config, seen, with_resume=False)
    assert len(telegram.of("sendMessage")) == 1


def test_seen_is_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(dry_run, "SEEN_PATH", str(tmp_path / "seen.json"))
    dry_run.save_seen({"li-1"})
    assert dry_run.load_seen() == {"li-1"}
