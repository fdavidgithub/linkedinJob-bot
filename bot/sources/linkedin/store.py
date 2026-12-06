"""Atomic persistent job and search state."""
import json
import os
import re
import threading
import unicodedata
from datetime import datetime, timezone

from bot.sources.linkedin.client import normalize_url

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
DATA_PATH = os.path.join(_ROOT, "data", "linkedin_jobs.json")
STATE_PATH = os.path.join(_ROOT, "data", "linkedin_state.json")
_LOCK = threading.RLock()


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def fingerprint(company, title):
    raw = unicodedata.normalize("NFKD", f"{company or ''} {title or ''}".casefold())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in raw if not unicodedata.combining(c))).split())


def get(job_id):
    with _LOCK:
        return _load(DATA_PATH).get(job_id)


def register(job, status, detail="", extra=None):
    with _LOCK:
        data = _load(DATA_PATH)
        now = datetime.now(timezone.utc).isoformat()
        data[job["id"]] = {"id": job["id"], "title": job.get("title"), "company": job.get("company"), "url": job.get("job_url"), "normalized_url": normalize_url(job.get("job_url")), "fingerprint": fingerprint(job.get("company"), job.get("title")), "status": status, "detail": detail, "created_at": now, "updated_at": now, **(extra or {})}
        _save(DATA_PATH, data)


def update_status(job_id, status, detail="", **extra):
    with _LOCK:
        data = _load(DATA_PATH)
        if job_id not in data:
            return
        data[job_id].update(status=status, detail=detail, updated_at=datetime.now(timezone.utc).isoformat(), **extra)
        _save(DATA_PATH, data)


def by_status(status):
    with _LOCK:
        return [item for item in _load(DATA_PATH).values() if item.get("status") == status]


def duplicate_reason(job, days):
    with _LOCK:
        data = _load(DATA_PATH)
    if job["id"] in data:
        return "id"
    url = normalize_url(job.get("job_url"))
    fp = fingerprint(job.get("company"), job.get("title"))
    now = datetime.now(timezone.utc)
    for old in data.values():
        if url and old.get("normalized_url") == url:
            return "url"
        try:
            created = datetime.fromisoformat(old["created_at"])
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if fp and old.get("fingerprint") == fp and (now - created).total_seconds() < days * 86400:
                return "fingerprint"
        except (ValueError, KeyError):
            pass
    return None


def last_search():
    with _LOCK:
        return _load(STATE_PATH)


def set_last_search(ts, blocked_streak):
    with _LOCK:
        _save(STATE_PATH, {"last_search": ts, "blocked_streak": blocked_streak})
