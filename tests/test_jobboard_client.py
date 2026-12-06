from datetime import datetime, timezone


def test_jobspy_normalizes_remote_for_another_source():
    from bot.sources.jobboard import jobspy_client
    row = {"id": "in-12", "title": "Developer", "job_url": "https://example.com/12", "is_remote": True}
    job = jobspy_client.normalize_row(row, datetime.now(timezone.utc), "in-")
    assert job["id"] == "in-12"
    assert job["workplace_type"] == "remote"
