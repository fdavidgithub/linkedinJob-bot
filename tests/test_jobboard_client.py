from datetime import datetime, timezone


def test_jobspy_normalizes_remote_for_another_source():
    from bot.sources.jobboard import jobspy_client
    row = {"id": "in-12", "title": "Developer", "job_url": "https://example.com/12", "is_remote": True}
    job = jobspy_client.normalize_row(row, datetime.now(timezone.utc), "in-")
    assert job["id"] == "in-12"
    assert job["workplace_type"] == "remote"


def _approval(source_cls):
    return source_cls().render_approval({"id": "x-1", "title": "Dev", "company": "Acme", "job_url": "https://example.com"}, {})[0]


def test_easy_apply_line_only_for_sources_that_detect_it():
    from bot.sources.glassdoor.source import GlassdoorSource
    from bot.sources.gupy.source import GupySource
    from bot.sources.indeed.source import IndeedSource
    from bot.sources.linkedin.source import LinkedInSource
    assert "Candidatura simplificada" in _approval(LinkedInSource)
    assert "Candidatura simplificada" in _approval(IndeedSource)
    assert "Candidatura simplificada" not in _approval(GlassdoorSource)
    assert "Candidatura simplificada" not in _approval(GupySource)


def test_dry_run_blocked_hint_mentions_only_real_options():
    from bot.sources.glassdoor.source import GlassdoorSource
    from bot.sources.gupy.source import GupySource
    from bot.sources.indeed.source import IndeedSource
    from bot.sources.linkedin.source import LinkedInSource
    text = lambda cls: cls().views.dry_run_blocked_text(["429"])
    for cls in (LinkedInSource, IndeedSource):
        assert "results_wanted" in text(cls) and "detect_easy_apply" in text(cls)
    assert "results_wanted" in text(GlassdoorSource) and "detect_easy_apply" not in text(GlassdoorSource)
    assert "results_wanted" not in text(GupySource) and "detect_easy_apply" not in text(GupySource)
    assert "menos termos de busca" in text(GupySource)
