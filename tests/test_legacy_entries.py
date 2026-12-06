import pytest

from bot import approvals, main
from bot.sources import registry
from bot.telegram_dispatcher import TelegramDispatcher


def test_removed_sources_are_not_assigned_to_an_active_source():
    assert registry.source_of({}) is None
    assert registry.source_of({"source": "99freelas"}) is None
    assert registry.source_of({"source": "github"}) is None
    assert registry.source_for_id("785400") is None


@pytest.mark.parametrize("source", [None, "99freelas", "github", "workana"])
def test_approved_legacy_entries_remain_in_the_queue(source):
    project = {"id": "old-1", "title": "old"}
    if source is not None:
        project["source"] = source
    approvals.add_pending(project, {}, 123)
    approvals.record_decision("old-1", "approved")
    main.process_pending_approvals()
    assert approvals.get_pending("old-1")["decision"] == "approved"


def test_legacy_callback_does_not_change_decision_or_keyboard(telegram):
    approvals.add_pending({"id": "old-1", "title": "old"}, {}, 123)
    telegram.push_callback("approve:old-1", message_id=123)
    TelegramDispatcher(registry.ALL_SOURCES, {}).poll()
    assert "fonte foi removida" in telegram.last("answerCallbackQuery")["text"]
    assert approvals.get_pending("old-1")["decision"] is None
    assert not telegram.of("editMessageReplyMarkup")


def test_retry_legacy_failed_does_not_change_history(telegram):
    approvals.add_pending({"id": "old-1", "title": "old"}, {}, 123)
    approvals.record_decision("old-1", "approved")
    approvals.mark_failed("old-1")
    telegram.push_callback("retry:old-1", message_id=123)
    TelegramDispatcher(registry.ALL_SOURCES, {}).poll()
    assert approvals.get_pending("old-1")["decision"] == "failed"
    assert "Nada pra tentar" in telegram.last("answerCallbackQuery")["text"]


def test_failure_purge_never_deletes_legacy_entries():
    from datetime import datetime, timedelta
    approvals.add_pending({"id": "old-9", "title": "old", "source": "99freelas"}, {}, 1)
    approvals.add_pending({"id": "li-old", "title": "x", "source": "linkedin"}, {}, 2)
    approvals.add_pending({"id": "li-new", "title": "y", "source": "linkedin"}, {}, 3)
    for pid in ("old-9", "li-old"):
        approvals.record_decision(pid, "approved")
        approvals.mark_failed(pid, purge_sources={"linkedin"})
    data = approvals._load()
    old = (datetime.utcnow() - timedelta(days=30)).isoformat()
    data["old-9"]["decided_at"] = data["li-old"]["decided_at"] = old
    approvals._save(data)
    approvals.record_decision("li-new", "approved")
    approvals.mark_failed("li-new", purge_sources={"linkedin"})
    assert approvals.get_pending("old-9") is not None
    assert approvals.get_pending("li-old") is None
    assert approvals.get_pending("li-new") is not None
