from datetime import datetime, timezone
from pathlib import Path


def test_fixture_normalization():
    from bot.sources.gupy import client
    html = Path("tests/fixtures/gupy_search.html").read_text(encoding="utf-8")
    jobs = client.parse_page(html)
    assert len(jobs) == 4
    normalized = [client.normalize_job(job, datetime.now(timezone.utc)) for job in jobs]
    assert [job["workplace_type"] for job in normalized] == ["hybrid", "hybrid", "remote", "onsite"]
    assert [job["employment_type"] for job in normalized] == ["clt", "pj", "clt", "clt"]
    assert normalized[0]["id"] == "gp-12982238" and "&nbsp;" not in normalized[0]["description"]
    assert client.normalize_job({**jobs[0], "jobUrl": "https://evil-gupy.io/job/1"}, datetime.now(timezone.utc)) is None


def test_invalid_page_and_blocked_search():
    from bot.sources.gupy import client
    assert client.parse_page("<html></html>") == []
    assert client.parse_page('<script id="__NEXT_DATA__">{broken</script>') == []
    settings = client.build_settings({"gupy": {"search": {"keywords": ["python", "data"]}}})
    calls = []
    class Response:
        status_code = 429
    def get(url, timeout):
        calls.append(url)
        return Response()
    result = client.search(settings, http_get=get)
    assert result.blocked and len(calls) == 1


def test_gupy_filter_and_regime():
    from bot.sources.gupy.source import GupySource
    from bot.sources.linkedin.apply_form import contract_regime
    source = GupySource()
    settings = source.client.build_settings({"gupy": {"search": {"keywords": ["x"]}}})
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    assert not source.accept_job({"employment_type": "talent_pool"}, settings, now)
    assert not source.accept_job({"application_deadline": "2026-12-05"}, settings, now)
    assert contract_regime({"employment_type": "clt"}, "") == "clt"
    assert contract_regime({"employment_type": "pj"}, "") == "pj"
    assert not source.needs_browser


def test_location_filter_ignores_accents_and_allows_remote():
    from bot import filter as job_filter
    now = datetime.now(timezone.utc)
    filters = {"locations": ["Sao Paulo"]}
    assert job_filter.is_match({"location": "São Paulo, SP"}, filters, now)[0]
    assert job_filter.is_match({"location": "Recife", "workplace_type": "remote"}, filters, now)[0]
    assert not job_filter.is_match({"location": "Recife"}, filters, now)[0]


def test_gupy_manual_delivery_snapshot(monkeypatch, tmp_path, telegram, snapshot):
    from bot import profile, resume
    from bot.sources.gupy.source import GupySource
    source = GupySource()
    source.is_enabled({"gupy": {"enabled": True, "application": {"auto_apply": False}}})
    path = tmp_path / "resume.docx"
    path.write_bytes(b"resume")
    monkeypatch.setattr(profile, "load_profile", lambda config: {})
    monkeypatch.setattr(resume, "build_resume", lambda *args, **kwargs: {"path": str(path), "tailored": True})
    job = {"id": "gp-1", "title": "Dev", "job_url": "https://company.gupy.io/job/1"}
    entry = {"project": job, "proposal": {}}
    assert source.deliver(entry)[0]
    assert entry["proposal"]["channel"] == "manual" and not source.needs_browser
    message = telegram.last("sendMessage")
    snapshot("gupy_candidatura_manual", {"text": message["text"], "keyboard": message["reply_markup"]})
    assert telegram.last("sendDocument")["files"]["document"]["content"] == b"resume"


def test_gupy_regime_shows_only_matching_salary_expectation(monkeypatch):
    from bot.sources.gupy.source import GupySource
    monkeypatch.setenv("SALARY_EXPECTATION_CLT", "5000")
    monkeypatch.setenv("SALARY_EXPECTATION_PJ", "9000")
    text, _ = GupySource().render_approval({"id": "gp-1", "title": "Dev", "employment_type": "clt"}, {})
    assert "Sua pretensão (CLT)" in text
    assert "Sua pretensão (PJ)" not in text


def test_label_decides_before_structured_employment_type():
    from bot.sources.linkedin.apply_form import contract_regime
    assert contract_regime({"employment_type": "clt"}, "Pretensão PJ") == "pj"
    assert contract_regime({"employment_type": "pj"}, "Pretensão CLT") == "clt"
    assert contract_regime({"employment_type": "clt"}, "Pretensão salarial") == "clt"


def test_gupy_retries_transient_error_once_after_15s():
    from bot.sources.gupy import client
    settings = client.build_settings({"gupy": {"search": {"keywords": ["python"]}}})
    calls, sleeps = [], []
    class Response:
        def __init__(self, code, text=""):
            self.status_code, self.text = code, text
    html = Path("tests/fixtures/gupy_search.html").read_text(encoding="utf-8")
    def get(url, timeout):
        calls.append(url)
        return Response(500) if len(calls) == 1 else Response(200, html)
    result = client.search(settings, http_get=get, sleep=sleeps.append)
    assert len(calls) == 2 and sleeps == [15] and result.jobs and not result.errors


def test_gupy_retry_is_limited_to_one_and_skipped_when_blocked():
    from bot.sources.gupy import client
    settings = client.build_settings({"gupy": {"search": {"keywords": ["python"]}}})
    sleeps, calls = [], []
    class Response:
        status_code = 500
        text = ""
    def get(url, timeout):
        calls.append(url)
        return Response()
    result = client.search(settings, http_get=get, sleep=sleeps.append)
    assert len(calls) == 2 and sleeps == [15] and len(result.errors) == 1 and not result.blocked
    Response.status_code = 403
    calls.clear(); sleeps.clear()
    result = client.search(settings, http_get=get, sleep=sleeps.append)
    assert len(calls) == 1 and sleeps == [] and result.blocked
