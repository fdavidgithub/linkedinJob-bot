"""Atomic persistent job and search state."""
import json
import os
import re
import threading
import unicodedata
from datetime import datetime, timezone

from bot.sources.jobboard.jobspy_client import normalize_url

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))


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


class JobStore:
    def __init__(self, name):
        self.DATA_PATH = os.path.join(_ROOT, "data", f"{name}_jobs.json")
        self.STATE_PATH = os.path.join(_ROOT, "data", f"{name}_state.json")
        self._lock = threading.RLock()

    def get(self, job_id):
        with self._lock:
            return _load(self.DATA_PATH).get(job_id)


    def register(self, job, status, detail="", extra=None):
        with self._lock:
            data = _load(self.DATA_PATH)
            now = datetime.now(timezone.utc).isoformat()
            data[job["id"]] = {"id": job["id"], "title": job.get("title"), "company": job.get("company"), "url": job.get("job_url"), "normalized_url": normalize_url(job.get("job_url")), "fingerprint": fingerprint(job.get("company"), job.get("title")), "status": status, "detail": detail, "created_at": now, "updated_at": now, **(extra or {})}
            _save(self.DATA_PATH, data)


    def update_status(self, job_id, status, detail="", **extra):
        with self._lock:
            data = _load(self.DATA_PATH)
            if job_id not in data:
                return
            data[job_id].update(status=status, detail=detail, updated_at=datetime.now(timezone.utc).isoformat(), **extra)
            _save(self.DATA_PATH, data)


    def by_status(self, status):
        with self._lock:
            return [item for item in _load(self.DATA_PATH).values() if item.get("status") == status]


    def duplicate_reason(self, job, days):
        with self._lock:
            data = _load(self.DATA_PATH)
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


    def last_search(self):
        with self._lock:
            return _load(self.STATE_PATH)


    def set_last_search(self, ts, blocked_streak):
        with self._lock:
            _save(self.STATE_PATH, {"last_search": ts, "blocked_streak": blocked_streak})


# Records another source rejected with its own filters say nothing about this source's filters.
_OWN_FILTER_STATUSES = frozenset({"filtered"})


def load_cross_source_index(days, current_name):
    """Map fingerprint -> source name for recent records of the other job boards (read once per cycle)."""
    from bot.sources.jobboard.source import JobBoardSource
    from bot.sources.registry import ALL_SOURCES

    index = {}
    now = datetime.now(timezone.utc)
    for source in ALL_SOURCES:
        if not isinstance(source, JobBoardSource) or source.name == current_name:
            continue
        with source.store._lock:
            records = _load(source.store.DATA_PATH)
        for record in records.values():
            if record.get("status") in _OWN_FILTER_STATUSES or not record.get("fingerprint"):
                continue
            try:
                created = datetime.fromisoformat(record["created_at"])
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                if (now - created).total_seconds() < days * 86400:
                    index.setdefault(record["fingerprint"], source.name)
            except (KeyError, TypeError, ValueError):
                continue
    return index


def cross_source_duplicate_reason(job, days, current_name, index=None):
    """Find a recent matching company and title in another registered job board."""
    candidate = fingerprint(job.get("company"), job.get("title"))
    if not candidate:
        return None
    if index is None:
        index = load_cross_source_index(days, current_name)
    found = index.get(candidate)
    return f"duplicate:{found}" if found else None
