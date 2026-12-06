import pytest

from bot import approvals
from bot.sources import registry
from bot.telegram_dispatcher import TelegramDispatcher
from tests.fakes import _FonteFake


@pytest.fixture
def flow(monkeypatch):
    source = _FonteFake()
    monkeypatch.setattr(registry, "_BY_NAME", {**registry._BY_NAME, "fake": source})
    monkeypatch.setattr(registry, "ALL_SOURCES", registry.ALL_SOURCES + [source])
    source.run_cycle({})
    return TelegramDispatcher(registry.ALL_SOURCES, {})


@pytest.mark.parametrize("action,decision", [("approve", "approved"), ("reject", "rejected")])
def test_decision_recorded_once(flow, telegram, action, decision):
    telegram.push_callback(f"{action}:fk-1")
    flow.poll()
    flow.poll()
    assert approvals.get_pending("fk-1")["decision"] == decision
    assert len(telegram.of("answerCallbackQuery")) == 1


@pytest.mark.parametrize("callback", ["noop", "approve", "unknown:x", "approve:a:b"])
def test_unknown_callback_is_acknowledged(flow, telegram, callback):
    telegram.push_callback(callback)
    flow.poll()
    assert telegram.of("answerCallbackQuery")
    assert approvals.get_pending("fk-1")["decision"] is None


def test_invalid_edit_keeps_pending_request(flow, telegram):
    telegram.push_callback("editf:v:fk-1")
    flow.poll()
    message_id = approvals.get_pending("fk-1")["pending_edit"]["prompt_message_id"]
    telegram.push_message("  ", reply_to=message_id)
    flow.poll()
    assert approvals.get_pending("fk-1")["pending_edit"] is not None


def test_retry_pending_and_approved(flow, telegram):
    telegram.push_callback("retry:fk-1")
    flow.poll()
    assert "aguardando" in telegram.last("answerCallbackQuery")["text"]
    approvals.record_decision("fk-1", "approved")
    telegram.push_callback("retry:fk-1")
    flow.poll()
    assert "sendo enviado" in telegram.last("answerCallbackQuery")["text"]


def test_unknown_id_and_edit_field_are_acknowledged(flow, telegram):
    telegram.push_callback("approve:missing")
    telegram.push_callback("editf:z:fk-1")
    flow.poll()
    assert len(telegram.of("answerCallbackQuery")) == 2
    assert approvals.get_pending("fk-1")["decision"] is None


def test_edit_after_decision_is_refused(flow, telegram):
    approvals.record_decision("fk-1", "approved")
    telegram.push_callback("editf:v:fk-1")
    flow.poll()
    assert "decidido" in telegram.last("answerCallbackQuery")["text"]
    assert approvals.get_pending("fk-1")["pending_edit"] is None


def test_decision_during_edit_and_unrelated_reply(flow, telegram):
    telegram.push_callback("editf:v:fk-1")
    flow.poll()
    prompt = approvals.get_pending("fk-1")["pending_edit"]["prompt_message_id"]
    telegram.push_message("wrong", reply_to=prompt + 100)
    flow.poll()
    assert approvals.get_pending("fk-1")["proposal"]["valor"] == "a"
    approvals.record_decision("fk-1", "approved")
    telegram.push_message("new", reply_to=prompt)
    flow.poll()
    assert approvals.get_pending("fk-1")["proposal"]["valor"] == "a"


def test_retry_failed_delivery_requeues_approval(flow, telegram):
    approvals.record_decision("fk-1", "approved")
    approvals.mark_failed("fk-1")
    telegram.push_callback("retry:fk-1")
    flow.poll()
    assert approvals.get_pending("fk-1")["decision"] == "approved"
