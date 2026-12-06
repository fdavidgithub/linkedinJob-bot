from datetime import datetime, timezone
import pandas as pd

from bot import filter as job_filter
from bot.sources.jobboard import jobspy_client


def test_glassdoor_salary_estimate_and_manual():
    from bot.sources.glassdoor.source import GlassdoorSource
    source = GlassdoorSource()
    settings = source.client.build_settings({"glassdoor": {"search": {"keywords": ["Python"], "locations": ["Brasil"]}}})
    calls = []
    def scrape(**query):
        calls.append(query)
        return pd.DataFrame([{"id": "gd-1", "title": "Developer", "job_url": "https://glassdoor.com/1", "min_amount": 100, "currency": "BRL", "salary_source": "estimated"}])
    result = jobspy_client.search(settings, scrape=scrape)
    assert len(calls) == 1 and calls[0]["fetch_description"] and calls[0]["site_name"] == "glassdoor"
    job = result.jobs[0]
    assert job["salary_estimated"] is True
    assert job_filter.is_match(job, {"min_salary": 1000, "min_salary_currency": "BRL"}, datetime.now(timezone.utc))[0]
    assert "estimativa do Glassdoor" in source.render_approval(job, {})[0]
    assert source.application_channel(job, {}) == "manual"


def test_glassdoor_requires_locations():
    import pytest
    from bot.sources.glassdoor.source import GlassdoorSource
    client = GlassdoorSource().client
    for search in ({"keywords": ["Python"]}, {"keywords": ["Python"], "locations": []}):
        with pytest.raises(client.ConfigError, match="locations"):
            client.build_settings({"glassdoor": {"search": search}})
    assert client.build_settings({"glassdoor": {"search": {"keywords": ["Python"], "locations": ["Brasil"]}}}).locations == ("Brasil",)


def test_glassdoor_location_not_found_is_not_retried():
    from bot.sources.glassdoor.source import GlassdoorSource
    settings = GlassdoorSource().client.build_settings({"glassdoor": {"search": {"keywords": ["Python"], "locations": ["Nowhere", "Brasil"]}}})
    calls, sleeps = [], []
    def scrape(**kwargs):
        calls.append(kwargs["location"])
        frame = pd.DataFrame()
        frame.attrs["errors"] = {"glassdoor": "location 'Nowhere' not found"}
        return frame
    result = jobspy_client.search(settings, scrape=scrape, sleep=sleeps.append)
    assert calls == ["Nowhere", "Brasil"] and sleeps == []
    assert len(result.errors) == 2 and not result.blocked


def test_glassdoor_approval_snapshot(snapshot):
    from bot.sources.glassdoor.source import GlassdoorSource
    job = {"id": "gd-1", "title": "Dev", "company": "Acme", "job_url": "https://example.com", "salary_min": 1000, "currency": "BRL", "salary_estimated": True}
    text, keyboard = GlassdoorSource().render_approval(job, {})
    snapshot("glassdoor_aprovacao", {"text": text, "keyboard": keyboard})
