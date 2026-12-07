from datetime import datetime, timezone

import pandas as pd
import pytest

from bot.sources.linkedin import client


def test_settings_and_queries():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["python", "dev"], "locations": ["Brazil", "Remote"], "country": "brazil"}, "monitoring": {"interval_minutes": 2}}})
    queries = client.build_queries(settings, False, True)
    assert len(queries) == 4
    assert settings.interval_minutes == 15
    assert all("is_remote" not in q and "job_type" not in q and "easy_apply" not in q for q in queries)
    assert all(q["fetch_description"] for q in queries)


@pytest.mark.parametrize("search", [{}, {"keywords": ["x"], "results_wanted": 201}, {"keywords": ["x"], "country": "unknown"}])
def test_bad_settings(search):
    with pytest.raises(client.ConfigError):
        client.build_settings({"linkedin": {"search": search}})


def test_normalize_missing_values_and_workplace():
    job = client.normalize_row({"id": "li-123", "title": "Dev híbrido", "job_url": "https://x/a/?q=1", "company": pd.NA, "date_posted": "invalid", "emails": "a@x.com, b@y.com"}, datetime.now(timezone.utc))
    assert job["id"] == "li-123" and job["external_id"] == "123"
    assert job["job_url"] == "https://x/a" and job["company"] is None
    assert job["published_at"] is None and job["workplace_type"] == "hybrid"
    assert job["emails"] == ["a@x.com", "b@y.com"]
    assert client.normalize_row({"id": "li-1"}, datetime.now(timezone.utc)) is None


def test_search_retries_and_marks_easy_apply():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["python"]}}})
    waits = []
    calls = []
    def scrape(**kwargs):
        calls.append(kwargs)
        frame = pd.DataFrame([{"id": "li-1", "title": "Dev", "job_url": "https://x/1"}])
        if len(calls) == 1:
            frame.attrs["errors"] = {"linkedin": "temporary upstream failure"}
        return frame
    result = client.search(settings, scrape=scrape, sleep=waits.append)
    assert waits == [15] and not result.blocked
    assert len(result.jobs) == 1 and result.jobs[0]["easy_apply"] is True


def test_application_url():
    class Response:
        text = '<code id="applyUrl"><!--https://linkedin.com/apply?url=https%3A%2F%2Fcompany.com%2Fjob--></code>'
        def raise_for_status(self): pass
    url, error = client.fetch_application_url("https://linkedin.com/job", http_get=lambda *a, **k: Response())
    assert url == "https://company.com/job" and error is None


@pytest.mark.parametrize("value,expected", [("Remoto", "remote"), ("home office", "remote"), ("hybrid remote", "hybrid"), ("São Paulo", None)])
def test_workplace(value, expected):
    assert client.detect_workplace(value, None, None) == expected


def test_missing_values_and_duplicate_records():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["x"], "detect_easy_apply": False}}})
    frame = pd.DataFrame([{"id": "li-1", "title": "Dev", "job_url": "https://x", "min_amount": float("nan"), "date_posted": pd.NaT}, {"id": "li-1", "title": "Dev", "job_url": "https://x"}, {"id": None}])
    result = client.search(settings, scrape=lambda **kw: frame)
    assert result.invalid == 1 and result.duplicates_in_batch == 1
    assert result.jobs[0]["salary_min"] is None and result.jobs[0]["published_at"] is None


def test_value_error_does_not_retry():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["x"], "detect_easy_apply": False}}})
    calls = []
    def scrape(**kwargs):
        calls.append(kwargs)
        raise ValueError("invalid")
    result = client.search(settings, scrape=scrape, sleep=lambda _: pytest.fail("unexpected retry"))
    assert len(calls) == 1 and result.errors == ["invalid"]


def test_external_application_error_and_missing_element():
    class Response:
        text = "<html></html>"
        def raise_for_status(self): pass
    assert client.fetch_application_url("https://x", lambda *a, **k: Response()) == (None, None)
    def fail(*args, **kwargs):
        raise OSError("offline")
    assert client.fetch_application_url("https://x", fail) == (None, "offline")


def test_easy_apply_only_and_empty_result():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["x"], "easy_apply_only": True}}})
    calls = []
    def scrape(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame()
    result = client.search(settings, scrape=scrape)
    assert result.jobs == [] and result.errors == []
    assert len(calls) == 1 and calls[0]["easy_apply"] is True


@pytest.mark.parametrize("row", [{"title": "Dev", "job_url": "https://x"}, {"id": "li-1", "job_url": "https://x"}, {"id": "li-1", "title": "Dev"}])
def test_required_fields_are_checked(row):
    assert client.normalize_row(row, datetime.now(timezone.utc)) is None


def test_block_exhaustion_does_not_retry():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["x"], "detect_easy_apply": False}}})
    waits, calls = [], []
    def scrape(**kwargs):
        calls.append(kwargs)
        frame = pd.DataFrame()
        frame.attrs["errors"] = {"linkedin": "403 blocked"}
        return frame
    result = client.search(settings, scrape=scrape, sleep=waits.append)
    assert waits == [] and len(calls) == 1 and result.blocked and result.errors


def test_application_url_http_error():
    class Response:
        def raise_for_status(self):
            raise RuntimeError("404")
    assert client.fetch_application_url("https://x", lambda *a, **k: Response()) == (None, "404")


def test_easy_apply_only_marks_every_returned_job():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["x"], "easy_apply_only": True}}})
    result = client.search(settings, scrape=lambda **kw: pd.DataFrame([{"id": "li-2", "title": "Dev", "job_url": "https://x/2"}]))
    assert result.jobs[0]["easy_apply"] is True


def test_date_objects_are_normalized():
    from datetime import date
    for value in (date(2026, 12, 5), datetime(2026, 12, 5, tzinfo=timezone.utc), pd.Timestamp("2026-12-05")):
        job = client.normalize_row({"id": "li-1", "title": "Dev", "job_url": "https://x", "date_posted": value}, datetime.now(timezone.utc))
        assert job["published_at"] == "2026-12-05"


def _apply_response(link):
    class Response:
        text = f'<code id="applyUrl" style="display: none"><!--{link}--></code>'
        def raise_for_status(self): pass
    return lambda *a, **k: Response()


def test_quoted_apply_url_is_unquoted():
    quoted = '"https://www.linkedin.com/jobs/view/externalApply/1?url=https%3A%2F%2Fboards.greenhouse.io%2Facme%2Fjobs%2F1&urlHash=abc"'
    assert client.fetch_application_url("https://x", _apply_response(quoted)) == ("https://boards.greenhouse.io/acme/jobs/1", None)
    last = '"https://www.linkedin.com/jobs/view/externalApply/1?urlHash=abc&url=https%3A%2F%2Fboards.greenhouse.io%2Facme%2Fjobs%2F1"'
    assert client.fetch_application_url("https://x", _apply_response(last)) == ("https://boards.greenhouse.io/acme/jobs/1", None)


@pytest.mark.parametrize("target", ["http://127.0.0.1/admin", "http://10.0.0.5/x", "http://169.254.169.254/latest", "http://localhost/x", "http://intranet/x", "http://[::1]/x", "http://192.168.1.1/", "ftp://example.com/x", "http://0.0.0.0/"])
def test_non_public_application_hosts_are_rejected(target):
    from urllib.parse import quote
    url, error = client.fetch_application_url("https://x", _apply_response(f"https://linkedin.com/a?url={quote(target, safe='')}"))
    assert url is None and error


def test_blocked_stops_whole_search_without_sleeping():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["a", "b"], "detect_easy_apply": True}}})
    calls, sleeps = [], []
    def scrape(**kwargs):
        calls.append(kwargs)
        raise RuntimeError("HTTP 429 too many requests")
    result = client.search(settings, scrape=scrape, sleep=sleeps.append)
    assert result.blocked and len(calls) == 1 and sleeps == []


def test_transient_errors_retry_with_capped_sleep_and_do_not_flag_blocked():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["a", "b", "c"], "detect_easy_apply": False}}})
    sleeps = []
    def scrape(**kwargs):
        raise OSError("connection reset")
    result = client.search(settings, scrape=scrape, sleep=sleeps.append)
    assert not result.blocked and sum(sleeps) <= 60 and len(result.errors) == 3


def test_blocked_reflects_final_state_after_recovery():
    settings = client.build_settings({"linkedin": {"search": {"keywords": ["a"], "detect_easy_apply": False}}})
    attempts = []
    def scrape(**kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("timeout")
        return pd.DataFrame([{"id": "li-1", "title": "Dev", "job_url": "https://x/1"}])
    result = client.search(settings, scrape=scrape, sleep=lambda _: None)
    assert not result.blocked and len(result.jobs) == 1


@pytest.mark.parametrize("host", ["127.1", "10.1", "192.168.1", "0x7f.0.0.1", "2130706433", "printer.local", "db.internal", "host.localdomain", "a.localhost", "localhost", "1.2.3.4.5", "0x7f.1"])
def test_numeric_and_internal_hostnames_are_not_public(host):
    assert not client._public_host(host)


def test_public_host_checks_resolution(monkeypatch):
    assert client._public_host("boards.greenhouse.io")
    monkeypatch.setattr(client, "_resolve_addresses", lambda host: ["10.0.0.7"])
    assert not client._public_host("sneaky.example.com")
    monkeypatch.setattr(client, "_resolve_addresses", lambda host: ["93.184.216.34", "127.0.0.1"])
    assert not client._public_host("mixed.example.com")
    def fail(host):
        raise OSError("nxdomain")
    monkeypatch.setattr(client, "_resolve_addresses", fail)
    assert not client._public_host("gone.example.com")


def _row(location):
    return {"id": "li-9", "title": "Dev", "job_url": "https://example.com/9", "location": location}


@pytest.mark.parametrize("location,brazil,expected", [
    ("Campinas, SP, USA", True, "Campinas, SP, Brazil"),
    ("Salvador, BA, USA", True, "Salvador, BA, Brazil"),
    ("New York, NY, USA", True, "New York, NY, USA"),
    ("Campinas, SP, USA", False, "Campinas, SP, USA"),
    ("Campinas, SP, Brazil", True, "Campinas, SP, Brazil"),
])
def test_brazilian_state_codes_are_not_read_as_usa(location, brazil, expected):
    job = client.normalize_row(_row(location), datetime.now(timezone.utc), brazil_search=brazil)
    assert job["location"] == expected


def test_search_detects_brazilian_search_from_country_or_location():
    seen = []
    def scrape(**kwargs):
        return pd.DataFrame([_row("Campinas, SP, USA")])
    for settings, expected in (
        (client.SearchSettings(("dev",), ("Brasil",), detect_easy_apply=False), "Campinas, SP, Brazil"),
        (client.SearchSettings(("dev",), ("Paris",), detect_easy_apply=False, country="brazil"), "Campinas, SP, Brazil"),
        (client.SearchSettings(("dev",), ("Texas",), detect_easy_apply=False), "Campinas, SP, USA"),
    ):
        seen.append(client.search(settings, scrape=scrape).jobs[0]["location"])
        assert seen[-1] == expected
