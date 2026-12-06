"""LinkedIn job source."""
import logging
from datetime import datetime, timezone

from bot import ai_writer, filter as job_filter, profile
from bot.sources.base import JobSource
from bot.sources.linkedin import client, store, views

log = logging.getLogger(__name__)


class LinkedInSource(JobSource):
    name = "linkedin"
    tag = views.TAG
    require_message_id = True

    def __init__(self):
        self._config = {}
        self._browser = None
        self._auto_apply_enabled = False

    @property
    def needs_browser(self):
        return self._auto_apply_enabled

    def is_enabled(self, config):
        self._config = config
        section = config.get("linkedin") or {}
        self._auto_apply_enabled = bool((section.get("application") or {}).get("auto_apply"))
        return bool(section.get("enabled"))

    def owns_id(self, project_id):
        return project_id.startswith("li-")

    def start(self, browser):
        self._browser = browser
        try:
            client.build_settings(self._config)
            profile.load_profile(self._config)
        except (client.ConfigError, profile.ProfileError) as exc:
            log.error("LinkedIn source disabled: %s", exc)
            return False
        return True

    def run_cycle(self, config):
        self._config = config
        settings = client.build_settings(config)
        state = store.last_search()
        now = datetime.now(timezone.utc)
        try:
            last = datetime.fromisoformat(state["last_search"])
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            delay = settings.interval_minutes * 60 * min(8, 2 ** state.get("blocked_streak", 0))
            if (now - last).total_seconds() < delay:
                return
        except (KeyError, ValueError, TypeError):
            pass
        result = client.search(settings)
        streak = state.get("blocked_streak", 0) + 1 if result.blocked else 0
        store.set_last_search(now.isoformat(), streak)
        person = profile.load_profile(config)
        section = config.get("linkedin") or {}
        evaluation_config = section.get("evaluation") or {}
        counts = {"duplicates": 0, "filtered": 0, "low_score": 0, "queued": 0}
        for job in result.jobs:
            if store.duplicate_reason(job, settings.dedupe_republished_days):
                counts["duplicates"] += 1
                continue
            matched, reason = job_filter.is_match(job, section.get("filters") or {}, now)
            if not matched:
                store.register(job, "filtered", reason)
                counts["filtered"] += 1
                continue
            evaluation = ai_writer.evaluate_job(job, profile.profile_text(person), config) if evaluation_config.get("enabled", True) else None
            if evaluation and evaluation["score"] < evaluation_config.get("min_score", 60):
                store.register(job, "low_score", extra={"evaluation": evaluation})
                counts["low_score"] += 1
                continue
            if counts["queued"] >= section.get("max_per_cycle", 10):
                continue
            if self.queue_for_approval(job, {"evaluation": evaluation}):
                store.register(job, "pending_approval", extra={"evaluation": evaluation})
                counts["queued"] += 1
        log.info("LinkedIn search queries=%d results=%d invalid=%d batch_duplicates=%d errors=%d duration=%.2fs counts=%s", result.queries, len(result.jobs), result.invalid, result.duplicates_in_batch, len(result.errors), result.duration_s, counts)

    def render_approval(self, project, proposal):
        return views.approval_text(project, proposal.get("evaluation")), views.approval_keyboard(project["id"])

    def deliver(self, entry):
        return False, "Application delivery is not yet configured"

    def on_delivered(self, entry, success, detail):
        pass

    def on_rejected(self, entry):
        store.update_status(entry["project_id"], "rejected_by_user")

    def already_delivered(self, entry):
        item = store.get(entry["project_id"]) or {}
        return item.get("status") in {"applied", "applied_manually", "submitted_unconfirmed", "email_sent", "manual_pending", "applying", "waiting_answers"}
