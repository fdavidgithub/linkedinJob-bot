"""Gupy public job board."""
from datetime import date
from bot.sources.gupy import client
from bot.sources.jobboard import answers, store, views
from bot.sources.jobboard.source import JobBoardSource


class GupySource(JobBoardSource):
    name = section = "gupy"
    display_name = "Gupy"
    tag = "<b>[Gupy]</b>"
    id_prefix = "gp-"
    callback_prefix = "gp"
    client = client
    store = store.JobStore(name)
    answers = answers.ApplyQueue(name)
    views = views.JobBoardViews(tag, "Gupy", callback_prefix, show_regime_expectation=True, detects_easy_apply=False,
                            blocked_hint="Tente de novo mais tarde e considere usar menos termos de busca.")

    def is_enabled(self, config):
        enabled = super().is_enabled(config)
        self._auto_apply_enabled = False
        return enabled

    def application_channel(self, job, config):
        job["application_url"] = None
        return "manual"

    def accept_job(self, job, settings, now):
        if job.get("employment_type") == "talent_pool" and not settings.include_talent_pool:
            return False
        try:
            deadline = job.get("application_deadline")
            return not deadline or date.fromisoformat(deadline[:10]) >= now.date()
        except (ValueError, TypeError):
            return True
