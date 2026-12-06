from bot import ai_writer, main, profile
from bot.sources import registry
from bot.sources.jobboard.jobspy_client import SearchResult
from bot.telegram_dispatcher import TelegramDispatcher


def test_four_sources_and_dry_run(monkeypatch, telegram, caplog):
    caplog.set_level("INFO")
    boards = [registry.source_of({"source": name}) for name in ("linkedin", "indeed", "glassdoor", "gupy")]
    config = {name: {"enabled": True, "search": {"keywords": ["developer"], "locations": ["Brasil"]}} for name in ("linkedin", "indeed", "glassdoor", "gupy")}
    calls = []
    for index, board in enumerate(boards):
        job = {"id": board.id_prefix + "1", "title": "Developer" if index in (1, 2) else "Role " + str(index), "company": "Acme", "job_url": "https://example.com/" + str(index)}
        def fake_search(settings, board=board, job=job):
            calls.append(board.name)
            if board.name == "linkedin":
                return SearchResult([], 0, 0, ["429"], True, 1, 0)
            return SearchResult([job], 0, 0, [], False, 1, 0)
        monkeypatch.setattr(board, "search", fake_search)
        board.is_enabled(config)
    monkeypatch.setattr(profile, "load_profile", lambda config: {})
    monkeypatch.setattr(profile, "profile_text", lambda person: "profile")
    evaluated = []
    monkeypatch.setattr(ai_writer, "evaluate_job", lambda job, *args: evaluated.append(job["id"]) or {"score": 90, "summary": "ok", "strengths": [], "gaps": []})
    guard = main._CycleGuard()
    for board in boards:
        guard.run(board, config)
    assert calls == [board.name for board in boards]
    assert evaluated == ["in-1", "gp-1"]
    assert "duplicate:indeed" in caplog.text
    assert boards[0].store.last_search()["blocked_streak"] == 1
    assert len(telegram.of("sendMessage")) == 2
    TelegramDispatcher(registry.ALL_SOURCES, config)


def test_dry_run_deduplicates_cross_source_and_sends_four_summaries(monkeypatch, telegram):
    boards = [registry.source_of({"source": name}) for name in ("linkedin", "indeed", "glassdoor", "gupy")]
    config = {board.name: {"enabled": True, "search": {"keywords": ["developer"], "locations": ["Brasil"]}} for board in boards}
    for index, board in enumerate(boards):
        job = {"id": board.id_prefix + "1", "title": "Developer" if index in (0, 1) else "Role " + str(index), "company": "Acme", "job_url": "https://example.com/" + str(index)}
        monkeypatch.setattr(board, "search", lambda settings, job=job: SearchResult([job], 0, 0, [], False, 1, 0))
    monkeypatch.setattr(profile, "load_profile", lambda config: {})
    monkeypatch.setattr(profile, "profile_text", lambda person: "profile")
    evaluated = []
    monkeypatch.setattr(ai_writer, "evaluate_job", lambda job, *args: evaluated.append(job["id"]) or None)
    seen = set()
    for board in boards:
        board.simulate_cycle(config, seen, False)
    assert evaluated == ["li-1", "gd-1", "gp-1"]
    summaries = [message["text"] for message in telegram.of("sendMessage") if "Resumo da rodada" in message["text"]]
    assert len(summaries) == 4
    assert all(any(board.tag in summary for summary in summaries) for board in boards)


def test_blocked_source_log_identifies_source(monkeypatch, caplog):
    source = registry.source_of({"source": "indeed"})
    monkeypatch.setattr(source, "search", lambda settings: SearchResult([], 0, 0, ["429"], True, 1, 0))
    monkeypatch.setattr(profile, "load_profile", lambda config: {})
    source.run_cycle({"indeed": {"search": {"keywords": ["python"]}}})
    assert "Indeed search blocked" in caplog.text


def test_dry_run_allows_cross_source_fingerprint_after_window(monkeypatch, telegram):
    from datetime import datetime, timedelta, timezone
    board = registry.source_of({"source": "indeed"})
    config = {name: {"enabled": True, "search": {"keywords": ["developer"]}, "monitoring": {"dedupe_republished_days": 30}} for name in ("linkedin", "indeed")}
    job = {"id": "in-99", "title": "Developer", "company": "Acme", "job_url": "https://example.com/99"}
    monkeypatch.setattr(board, "search", lambda settings: SearchResult([job], 0, 0, [], False, 1, 0))
    monkeypatch.setattr(profile, "load_profile", lambda config: {})
    monkeypatch.setattr(profile, "profile_text", lambda person: "profile")
    calls = []
    monkeypatch.setattr(ai_writer, "evaluate_job", lambda job, *args: calls.append(job["id"]))
    old = (datetime.now(timezone.utc) - timedelta(days=31)).date().isoformat()
    seen = {f"fingerprint:{old}:acme developer"}
    board.simulate_cycle(config, seen, False)
    assert calls == ["in-99"]
    assert f"fingerprint:{datetime.now(timezone.utc).date().isoformat()}:acme developer" in seen
