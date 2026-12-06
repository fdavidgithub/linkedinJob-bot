import json
from datetime import datetime, timedelta, timezone

from bot.sources import registry
from bot.sources.jobboard import store as common_store
from bot.sources.jobboard.source import JobBoardSource
from bot.sources.linkedin import store as linkedin_store
from bot.sources.linkedin.source import LinkedInSource


def test_cross_source_fingerprint_and_age(monkeypatch, tmp_path):
    class Indeed(JobBoardSource):
        name = "indeed"
        store = common_store.JobStore("indeed")

    monkeypatch.setattr(registry, "ALL_SOURCES", [LinkedInSource(), Indeed()])
    job = {"id": "li-old", "company": "Ácme", "title": "Developer", "job_url": "https://example.com/a"}
    linkedin_store.register(job, "filtered")
    candidate = {**job, "id": "in-new", "company": "Acme", "job_url": "https://example.com/b"}
    assert common_store.cross_source_duplicate_reason(candidate, 30, "indeed") == "duplicate:linkedin"
    data = json.loads(open(linkedin_store.DATA_PATH, encoding="utf-8").read())
    data["li-old"]["created_at"] = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    with open(linkedin_store.DATA_PATH, "w", encoding="utf-8") as stream:
        json.dump(data, stream)
    assert common_store.cross_source_duplicate_reason(candidate, 30, "indeed") is None


def test_same_round_duplicate_is_not_evaluated(monkeypatch, tmp_path):
    from bot import ai_writer, profile
    from bot.sources.linkedin.client import SearchResult

    class Board(JobBoardSource):
        def __init__(self, name, job):
            super().__init__()
            self.name = name
            self.store = common_store.JobStore(name)
            self.store.DATA_PATH = str(tmp_path / (name + "_jobs.json"))
            self.store.STATE_PATH = str(tmp_path / (name + "_state.json"))
            self.job = job

        def search(self, settings):
            return SearchResult([self.job], 0, 0, [], False, 1, 0)

        def queue_for_approval(self, job, proposal):
            return True

    job = {"id": "first-1", "company": "Acme", "title": "Developer", "job_url": "https://example.com/1"}
    first = Board("first", job)
    second = Board("second", {**job, "id": "second-1", "job_url": "https://example.com/2"})
    monkeypatch.setattr(registry, "ALL_SOURCES", [first, second])
    monkeypatch.setattr(profile, "load_profile", lambda config: {})
    monkeypatch.setattr(profile, "profile_text", lambda person: "profile")
    calls = []
    monkeypatch.setattr(ai_writer, "evaluate_job", lambda job, *args: calls.append(job["id"]))
    config = {"linkedin": {"search": {"keywords": ["developer"]}}}
    first.run_cycle(config)
    second.run_cycle(config)
    assert calls == ["first-1"]
    assert second.store.get("second-1") is None
