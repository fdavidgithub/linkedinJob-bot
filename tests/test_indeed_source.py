import pytest
import pandas as pd

from bot.sources.jobboard import jobspy_client


def test_indeed_search_and_external_channel(monkeypatch):
    from bot.sources.indeed.source import IndeedSource
    source = IndeedSource()
    settings = source.client.build_settings({"indeed": {"search": {"keywords": ["Python"]}}})
    queries = []
    def scrape(**query):
        queries.append(query)
        return pd.DataFrame([{"id": "in-42", "title": "Developer", "job_url": "https://indeed.com/42", "job_url_direct": "https://employer.example/apply", "is_remote": True, "job_type": "fulltime", "min_amount": 1000}])
    result = jobspy_client.search(settings, scrape=scrape)
    assert len(queries) == 2 and all(q["site_name"] == "indeed" and q["country_indeed"] == "brazil" for q in queries)
    job = result.jobs[0]
    assert job["id"] == "in-42" and job["workplace_type"] == "remote"
    assert job["employment_type"] == "fulltime" and job["salary_min"] == 1000 and job["easy_apply"]
    monkeypatch.setattr(jobspy_client, "_public_host", lambda host: True)
    assert source.application_channel(job, {}) == "external_form"
    job["job_url_direct"] = None
    assert source.application_channel(job, {}) == "manual"


def test_indeed_429_is_blocked():
    from bot.sources.indeed.source import IndeedSource
    settings = IndeedSource().client.build_settings({"indeed": {"search": {"keywords": ["Python"]}}})
    def blocked(**kwargs):
        raise RuntimeError("429")
    result = jobspy_client.search(settings, scrape=blocked)
    assert result.blocked and result.queries == 1


def test_indeed_approval_snapshot(snapshot):
    from bot.sources.indeed.source import IndeedSource
    job = {"id": "in-1", "title": "Dev", "company": "Acme", "job_url": "https://example.com", "description": "Python"}
    text, keyboard = IndeedSource().render_approval(job, {})
    snapshot("indeed_aprovacao", {"text": text, "keyboard": keyboard})


def test_indeed_backoff_is_independent(monkeypatch):
    from bot import profile
    from bot.sources.indeed.source import IndeedSource
    from bot.sources.linkedin import store as linkedin_store
    source = IndeedSource()
    result = jobspy_client.SearchResult([], 0, 0, ["429"], True, 1, 0)
    monkeypatch.setattr(source, "search", lambda settings: result)
    monkeypatch.setattr(profile, "load_profile", lambda config: {})
    config = {"indeed": {"search": {"keywords": ["Python"]}}}
    source.run_cycle(config)
    assert source.store.last_search()["blocked_streak"] == 1
    assert linkedin_store.last_search() == {}


def test_global_exclude_companies_filters_in_run_cycle(monkeypatch):
    from bot import ai_writer, profile
    from bot.sources.indeed.source import IndeedSource
    source = IndeedSource()
    job = {"id": "in-7", "title": "Dev", "company": "Hays Recruitment", "job_url": "https://indeed.com/7", "description": "Python"}
    monkeypatch.setattr(source, "search", lambda settings: jobspy_client.SearchResult([job], 1, 0, [], False, 1, 1))
    monkeypatch.setattr(profile, "load_profile", lambda config: {})
    monkeypatch.setattr(ai_writer, "evaluate_job", lambda *a, **k: pytest.fail("filtered job must not reach the AI"))
    config = {"global_filters": {"exclude_companies": ["hays"]}, "indeed": {"search": {"keywords": ["Python"]}}}
    source.run_cycle(config)
    assert source.store.get("in-7")["status"] == "filtered"
