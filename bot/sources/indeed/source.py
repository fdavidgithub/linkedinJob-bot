"""Indeed jobs via JobSpy."""
from urllib.parse import urlsplit

from bot.sources.jobboard import answers, jobspy_client, store, views
from bot.sources.jobboard.source import JobBoardSource


class _Client:
    ConfigError = jobspy_client.ConfigError
    search = staticmethod(jobspy_client.search)

    @staticmethod
    def build_settings(config):
        settings = jobspy_client.build_settings(config, "indeed", "indeed")
        if settings.country is None:
            from dataclasses import replace
            settings = replace(settings, country="brazil")
        return settings


class IndeedSource(JobBoardSource):
    name = section = "indeed"
    display_name = "Indeed"
    tag = "<b>[Indeed]</b>"
    id_prefix = "in-"
    callback_prefix = "in"
    client = _Client
    store = store.JobStore(name)
    answers = answers.ApplyQueue(name)
    views = views.JobBoardViews(tag, "Indeed", callback_prefix)

    def application_channel(self, job, config):
        link = job.get("job_url_direct")
        parsed = urlsplit(link or "")
        host = (parsed.hostname or "").lower()
        if parsed.scheme in ("http", "https") and host and not (host == "indeed.com" or host.endswith(".indeed.com")) and jobspy_client._public_host(host):
            job["application_url"] = link
            return "external_form"
        job["application_url"] = None
        app = (config.get(self.section) or {}).get("application") or {}
        if app.get("apply_by_email") and job.get("emails"):
            return "email"
        return "manual"
