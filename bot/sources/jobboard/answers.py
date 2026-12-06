"""Persistent reusable answers and application queue."""
import json
import os
import re
import threading
import unicodedata
from datetime import datetime, timezone

from bot.sources.jobboard.store import _ROOT

ANSWERS_PATH = os.path.join(_ROOT, "data", "linkedin_answers.json")
_LOCK = threading.RLock()


def normalize_label(label):
    text = unicodedata.normalize("NFKD", label.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _read(path):
    try:
        with open(path, encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return {}


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


def save_answer(label, answer):
    with _LOCK:
        data = _read(ANSWERS_PATH)
        data[normalize_label(label)] = {"label": label, "answer": answer, "updated_at": datetime.now(timezone.utc).isoformat()}
        _write(ANSWERS_PATH, data)


def get_answers():
    with _LOCK:
        return {key: value["answer"] for key, value in _read(ANSWERS_PATH).items()}


class ApplyQueue:
    normalize_label = staticmethod(normalize_label)
    save_answer = staticmethod(save_answer)
    get_answers = staticmethod(get_answers)

    def __init__(self, name):
        self.APPLY_PATH = os.path.join(_ROOT, "data", f"{name}_apply.json")
        self._lock = threading.RLock()

    def get_queue(self):
        with self._lock:
            return _read(self.APPLY_PATH)


    def set_item(self, job_id, item):
        with self._lock:
            queue = _read(self.APPLY_PATH)
            queue[job_id] = item
            _write(self.APPLY_PATH, queue)


    def get_item(self, job_id):
        return self.get_queue().get(job_id)
