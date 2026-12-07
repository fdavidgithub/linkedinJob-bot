"""
Infra comum dos testes: isola data/ num tmp_path, troca o Telegram por um fake que grava
as chamadas.

Nenhum teste toca a rede, o Playwright ou o data/ real. O fixture `api` é o ÚNICO lugar
que conhece onde cada função mora no código — se um refactor mover algo de módulo, só ele
muda; os testes em si (e os snapshots) continuam iguais.
"""
import json
import os
import sys
from types import SimpleNamespace

import pytest
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import logging  # noqa: E402

from bot import logger_setup  # noqa: E402

# Antes de importar qualquer outro módulo do bot: loggers sem handler de console/arquivo
# (nada de escrever no logs/bot.log real; o pytest captura via propagação pro root).
logger_setup.real_get_logger = logger_setup.get_logger  # for the logging wiring test (subprocess)
logger_setup.get_logger = logging.getLogger

from bot import approvals, dry_run, email_sender, main, resume, telegram_api
from bot.sources import registry
from bot.sources.linkedin import answers, store
from bot.telegram_dispatcher import TelegramDispatcher

EMAIL_MANUAL = registry.source_of({"source": "email_manual"})

SNAPSHOT_DIR = os.path.join(os.path.dirname(__file__), "snapshots")
CHAT_ID = "4242"


# --- Telegram falso --------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, data: dict):
        self._data = data
        self.status_code = 200 if data.get("ok") else 400
        self.text = json.dumps(data)

    def json(self):
        return self._data


class FakeTelegram:
    """Substitui requests.post: grava (method, payload) e responde como a Bot API."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.updates: list[dict] = []
        self.down = False  # True = toda chamada falha (Telegram fora do ar)
        self._next_message_id = 1000
        self._next_update_id = 1

    def post(self, url, json=None, timeout=None, data=None, files=None, **kwargs):
        method = url.rsplit("/", 1)[-1]
        payload = json or dict(data or {})
        if files:  # sendDocument (multipart): grava nome e conteúdo do arquivo
            payload["files"] = {campo: {"name": nome, "content": conteudo} for campo, (nome, conteudo) in files.items()}
        self.calls.append((method, payload))
        if self.down:
            return _FakeResponse({"ok": False, "description": "down"})
        if method == "getUpdates":
            offset = payload.get("offset", 0)
            pendentes = [u for u in self.updates if u["update_id"] >= offset]
            return _FakeResponse({"ok": True, "result": pendentes})
        if method in ("sendMessage", "sendDocument"):
            self._next_message_id += 1
            return _FakeResponse({"ok": True, "result": {"message_id": self._next_message_id}})
        return _FakeResponse({"ok": True, "result": True})

    # helpers pros testes
    def methods(self) -> list[str]:
        return [m for m, _ in self.calls]

    def of(self, method: str) -> list[dict]:
        return [p for m, p in self.calls if m == method]

    def last(self, method: str) -> dict:
        found = self.of(method)
        assert found, f"nenhuma chamada {method}; chamadas: {self.methods()}"
        return found[-1]

    def clear(self):
        self.calls.clear()

    def push_update(self, **kind) -> None:
        self.updates.append({"update_id": self._next_update_id, **kind})
        self._next_update_id += 1

    def push_callback(self, data: str, message_id: int = 555, text: str = "") -> None:
        self.push_update(callback_query={
            "id": f"cb{self._next_update_id}",
            "data": data,
            "message": {"message_id": message_id, "text": text, "chat": {"id": int(CHAT_ID)}},
        })

    def push_message(self, text: str, reply_to: int | None = None, chat_id: str = CHAT_ID, entities=None) -> None:
        message = {"message_id": 9000 + self._next_update_id, "text": text, "chat": {"id": int(chat_id)}}
        if reply_to is not None:
            message["reply_to_message"] = {"message_id": reply_to}
        if entities:
            message["entities"] = entities
        self.push_update(message=message)


@pytest.fixture
def telegram(monkeypatch) -> FakeTelegram:
    fake = FakeTelegram()
    monkeypatch.setattr(requests, "post", fake.post)
    return fake


# --- Isolamento de data/, env e data ----------------------------------------------------


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path, telegram):
    for key in list(os.environ):
        if key.startswith(("SMTP_", "EMAIL_", "TELEGRAM_", "SALARY_")):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "TOKEN")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT_ID)
    monkeypatch.setenv("ACTIVITY_LOG_TELEGRAM", "true")

    # No real DNS in tests: every hostname resolves to a public address.
    from bot.sources.linkedin import client as _client
    monkeypatch.setattr(_client, "_resolve_addresses", lambda host: ["93.184.216.34"])

    for module, attr, name in _data_paths():
        monkeypatch.setattr(module, attr, str(tmp_path / name))

    # Delays de "parecer humano" não têm lugar em teste.
    monkeypatch.setattr("time.sleep", lambda *_: None)
    return tmp_path


def _data_paths():
    from bot.sources.gupy import client as gupy_client
    gupy = registry.source_of({"source": "gupy"})
    glassdoor = registry.source_of({"source": "glassdoor"})
    indeed = registry.source_of({"source": "indeed"})
    return [(gupy_client, "GUPY_AUTH_PATH", "gupy_auth_state.json"),
            (gupy.store, "DATA_PATH", "gupy_jobs.json"),
            (gupy.store, "STATE_PATH", "gupy_state.json"),
            (gupy.answers, "APPLY_PATH", "gupy_apply.json"),
            (glassdoor.store, "DATA_PATH", "glassdoor_jobs.json"),
            (glassdoor.store, "STATE_PATH", "glassdoor_state.json"),
            (glassdoor.answers, "APPLY_PATH", "glassdoor_apply.json"),
            (indeed.store, "DATA_PATH", "indeed_jobs.json"),
            (indeed.store, "STATE_PATH", "indeed_state.json"),
            (indeed.answers, "APPLY_PATH", "indeed_apply.json"),
            (approvals, "DATA_PATH", "pending_approvals.json"),
            (telegram_api, "_OFFSET_PATH", "telegram_offset.json"),
            (resume, "RESUMES_DIR", "resumes"),
            (store, "DATA_PATH", "linkedin_jobs.json"),
            (store, "STATE_PATH", "linkedin_state.json"),
            (answers, "ANSWERS_PATH", "linkedin_answers.json"),
            (answers, "APPLY_PATH", "linkedin_apply.json"),
            (dry_run, "SEEN_PATH", "dry_run_seen.json")]


@pytest.fixture
def api(monkeypatch):
    return SimpleNamespace(
        poll=lambda config: TelegramDispatcher(registry.ALL_SOURCES, config).poll(),
        process_approvals=lambda config: main.process_pending_approvals(),
        patch_email_send=lambda fn: monkeypatch.setattr(email_sender, "send", fn),
    )


# --- Snapshots ---------------------------------------------------------------------------


@pytest.fixture
def snapshot(request):
    """
    snapshot(nome, valor): compara `valor` (serializável em JSON) com
    tests/snapshots/<nome>.json. UPDATE_SNAPSHOTS=1 regrava — só faça isso quando a
    mudança de texto for intencional, nunca pra "consertar" um refactor.
    """
    def check(name: str, value):
        path = os.path.join(SNAPSHOT_DIR, f"{name}.json")
        rendered = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
        if os.environ.get("UPDATE_SNAPSHOTS") == "1":
            os.makedirs(SNAPSHOT_DIR, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(rendered + "\n")
            return
        if not os.path.exists(path):
            pytest.fail(f"snapshot {name} não existe (rode com UPDATE_SNAPSHOTS=1 pra criar)")
        with open(path, "r", encoding="utf-8") as f:
            expected = f.read().rstrip("\n")
        assert rendered == expected, f"snapshot {name} mudou"
    return check


