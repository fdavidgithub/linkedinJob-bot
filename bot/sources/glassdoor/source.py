"""Glassdoor jobs via JobSpy."""
from dataclasses import replace
from bot.sources.jobboard import answers, jobspy_client, store, views
from bot.sources.jobboard.source import JobBoardSource


class _Client:
    ConfigError = jobspy_client.ConfigError
    search = staticmethod(jobspy_client.search)

    @staticmethod
    def build_settings(config):
        settings = jobspy_client.build_settings(config, "glassdoor", "glassdoor")
        return replace(settings, country=settings.country or "brazil", detect_easy_apply=False, easy_apply_only=False)


class GlassdoorSource(JobBoardSource):
    name = section = "glassdoor"
    display_name = "Glassdoor"
    tag = "<b>[Glassdoor]</b>"
    id_prefix = "gd-"
    callback_prefix = "gd"
    client = _Client
    store = store.JobStore(name)
    answers = answers.ApplyQueue(name)
    views = views.JobBoardViews(tag, "Glassdoor", callback_prefix)

    def application_channel(self, job, config):
        job["application_url"] = None
        return "manual"

    def is_enabled(self, config):
        enabled = super().is_enabled(config)
        self._auto_apply_enabled = False
        return enabled
