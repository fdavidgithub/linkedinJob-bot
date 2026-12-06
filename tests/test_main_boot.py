from contextlib import nullcontext
from types import SimpleNamespace

from bot import main
from bot.sources.linkedin import client, source


def test_boot_linkedin_without_browser(monkeypatch, telegram):
    config = {"linkedin": {"enabled": True, "search": {"keywords": ["python"]}, "evaluation": {"enabled": False}}}
    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    monkeypatch.setattr(main.notifier, "install_error_forwarding", lambda: None)
    monkeypatch.setattr(main, "load_config", lambda: config)
    monkeypatch.setattr(main.hot_reload, "enabled", lambda: False)
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "positions": [], "skills": []})
    monkeypatch.setattr(client, "search", lambda *a, **k: client.SearchResult([], 0, 0, [], False, 1, 0))
    chromium = SimpleNamespace(launch=lambda **kwargs: (_ for _ in ()).throw(AssertionError("browser opened")))
    monkeypatch.setattr(main, "sync_playwright", lambda: nullcontext(SimpleNamespace(chromium=chromium)))
    monkeypatch.setattr(main.time, "sleep", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    main.main()
    texts = " ".join(call["text"] for call in telegram.of("sendMessage"))
    assert "Bot online" in texts and "Bot parado" in texts
