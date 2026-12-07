from pathlib import Path
from types import SimpleNamespace

import pytest

from bot.sources.gupy.client import fetch_job_details


def test_fetch_details_from_public_page():
    html = Path("tests/fixtures/gupy_job_page.html").read_text()
    response = SimpleNamespace(status_code=200, text=html)
    details = fetch_job_details("https://agriness.gupy.io/job/example", http_get=lambda *a, **k: response)
    assert details["job_id"] == 12890684
    assert details["open"]
    assert details["apply_url"].startswith("https://agriness.gupy.io/candidates/jobs/12890684/apply")
    assert [step["order"] for step in details["steps"]] == sorted(step["order"] for step in details["steps"])


def test_fetch_details_returns_none_for_invalid_response():
    assert fetch_job_details("https://agriness.gupy.io/job/x", http_get=lambda *a, **k: SimpleNamespace(status_code=500)) is None


@pytest.mark.parametrize("original,replacement", [('"status": "published"', '"status": "closed"'), ('"registerEndDate": "2027-01-12"', '"registerEndDate": "2000-01-01"')])
def test_closed_or_expired_job_is_not_open(original, replacement):
    html = Path("tests/fixtures/gupy_job_page.html").read_text().replace(original, replacement)
    details = fetch_job_details("https://agriness.gupy.io/job/example", http_get=lambda *a, **k: SimpleNamespace(status_code=200, text=html))
    assert not details["open"]


def test_missing_data_and_network_failure_are_unavailable():
    assert fetch_job_details("https://agriness.gupy.io/job/x", http_get=lambda *a, **k: SimpleNamespace(status_code=200, text="<html></html>")) is None
    def fail(*args, **kwargs):
        raise OSError("offline")
    assert fetch_job_details("https://agriness.gupy.io/job/x", http_get=fail) is None
