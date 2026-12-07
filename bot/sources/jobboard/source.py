"""LinkedIn job source."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from bot.logger_setup import get_logger
from bot import ai_writer, email_sender, filter as job_filter, profile, resume, telegram_api
from bot.sources.base import CallbackRoute, JobSource
from bot.sources.linkedin import answers, apply_form, client, store, views
from bot.sources.jobboard.store import cross_source_duplicate_reason, fingerprint, load_cross_source_index

log = get_logger(__name__)


def _now():
    return datetime.now(timezone.utc)


class JobBoardSource(JobSource):
    name = "linkedin"
    display_name = "LinkedIn"
    tag = views.TAG
    section = "linkedin"
    id_prefix = "li-"
    callback_prefix = "li"
    client = client
    store = store
    answers = answers
    views = views
    require_message_id = True
    supports_dry_run = True
    auto_channel = "external_form"

    def __init__(self):
        self._config = {}
        self._browser = None
        self._auto_apply_enabled = False
        # Salary answers typed on Telegram, kept in memory only (job id -> {normalized label: value}).
        # They must never reach data/ or logs; after a restart the question is simply asked again.
        self._salary_answers = {}

    @property
    def needs_browser(self):
        return self._auto_apply_enabled

    def is_enabled(self, config):
        self._config = config
        section = config.get(self.section) or {}
        self._auto_apply_enabled = bool((section.get("application") or {}).get("auto_apply"))
        return bool(section.get("enabled"))

    def owns_id(self, project_id):
        return project_id.startswith(self.id_prefix)

    def start(self, browser):
        self._browser = browser
        try:
            limit = ((self._config.get(self.section) or {}).get("application") or {}).get("max_auto_per_day", 1)
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
                raise self.client.ConfigError("invalid max_auto_per_day")
            self.client.build_settings(self._config)
            profile.load_profile(self._config)
            import os
            for name in ("SALARY_EXPECTATION_CLT", "SALARY_EXPECTATION_PJ"):
                raw = os.environ.get(name)
                if raw and profile.parse_money(raw) is None:
                    log.warning("Invalid salary expectation setting: %s", name)
        except (self.client.ConfigError, profile.ProfileError) as exc:
            log.error("%s source disabled: %s", self.display_name, exc)
            return False
        return True

    def search(self, settings):
        return self.client.search(settings)

    def application_channel(self, job, config):
        application_url, error = (None, None) if job.get("easy_apply") else self.client.fetch_application_url(job["job_url"])
        job["application_url"] = application_url
        self._application_error = error
        if application_url:
            return "external_form"
        app_config = (config.get(self.section) or {}).get("application") or {}
        if not job.get("easy_apply") and not error and app_config.get("apply_by_email") and job.get("emails"):
            return "email"
        return "manual"

    def accept_job(self, job, settings, now):
        return True

    def _requeue_notify_failed(self, section):
        """Send again the jobs already evaluated whose Telegram message failed (no new AI call)."""
        limit = section.get("max_per_cycle", 10)
        queued = 0
        for record in self.store.by_status("notify_failed"):
            job = record.get("job")
            if not job or queued >= limit:
                continue
            if self.queue_for_approval(job, {"evaluation": record.get("evaluation")}):
                self.store.register(job, "pending_approval", extra={"evaluation": record.get("evaluation")})
                queued += 1
            else:
                break
        return queued

    def _evaluate(self, job, person, config, evaluation_config):
        if not evaluation_config.get("enabled", True):
            return None
        log.info("%s evaluating job %s with AI", self.display_name, job["id"])
        evaluation = ai_writer.evaluate_job(job, profile.profile_text(person), config)
        log.info("%s job %s evaluated: score=%s", self.display_name, job["id"], evaluation["score"] if evaluation else "unavailable")
        return evaluation

    def run_cycle(self, config):
        self._config = config
        settings = self.client.build_settings(config)
        retried = self._requeue_notify_failed(config.get(self.section) or {})
        state = self.store.last_search()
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
        result = self.search(settings)
        streak = state.get("blocked_streak", 0) + 1 if result.blocked else 0
        self.store.set_last_search(now.isoformat(), streak)
        if result.blocked:
            log.warning("%s search blocked (blocked_streak=%d); backing off before the next search", self.display_name, streak)
        person = profile.load_profile(config)
        section = config.get(self.section) or {}
        evaluation_config = section.get("evaluation") or {}
        counts = {"duplicates": 0, "filtered": 0, "low_score": 0, "queued": retried}
        cross_index = load_cross_source_index(settings.dedupe_republished_days, self.name)
        for job in result.jobs:
            if not self.accept_job(job, settings, now):
                continue
            duplicate = (self.store.duplicate_reason(job, settings.dedupe_republished_days)
                         or cross_source_duplicate_reason(job, settings.dedupe_republished_days, self.name, cross_index))
            if duplicate:
                log.info("Skipping job %s: %s", job["id"], duplicate)
                counts["duplicates"] += 1
                continue
            matched, reason = job_filter.is_match(job, job_filter.effective_filters(section.get("filters") or {}, config), now)
            if not matched:
                self.store.register(job, "filtered", reason)
                counts["filtered"] += 1
                continue
            if counts["queued"] >= section.get("max_per_cycle", 10):
                continue  # checked before the AI call; the job is not recorded and returns next search
            evaluation = self._evaluate(job, person, config, evaluation_config)
            if evaluation and evaluation["score"] < evaluation_config.get("min_score", 60):
                self.store.register(job, "low_score", extra={"evaluation": evaluation})
                counts["low_score"] += 1
                continue
            if self.queue_for_approval(job, {"evaluation": evaluation}):
                self.store.register(job, "pending_approval", extra={"evaluation": evaluation})
                counts["queued"] += 1
            elif evaluation:
                # Keep the paid evaluation: the next cycle re-sends without calling the AI again.
                self.store.register(job, "notify_failed", extra={"evaluation": evaluation, "job": job})
        log.info("%s search queries=%d results=%d invalid=%d batch_duplicates=%d errors=%d duration=%.2fs counts=%s", self.display_name, result.queries, len(result.jobs), result.invalid, result.duplicates_in_batch, len(result.errors), result.duration_s, counts)

    def simulate_cycle(self, config, seen, with_resume):
        settings = self.client.build_settings(config)
        result = self.search(settings)
        counts = {"seen": 0, "duplicates": 0, "filtered": 0, "low_score": 0, "sent": 0}
        if result.blocked:
            log.warning("Dry run: %s search blocked, nothing evaluated (queries=%d errors=%d)", self.display_name, result.queries, len(result.errors))
            telegram_api.send_message(self.views.dry_run_blocked_text(result.errors))
            return counts
        if result.errors and not result.jobs:
            log.warning("Dry run: search failed without results (queries=%d errors=%s)", result.queries, result.errors)
            telegram_api.send_message(self.views.dry_run_errors_text(len(result.errors)))
            return counts
        person = profile.load_profile(config)
        section = config.get(self.section) or {}
        evaluation_config = section.get("evaluation") or {}
        resume_sent = False
        application_simulated = False
        skip_noted = False
        cross_index = load_cross_source_index(settings.dedupe_republished_days, self.name)
        from bot.sources.registry import ALL_SOURCES
        multi_source = sum(isinstance(source, JobBoardSource) and bool((config.get(source.section) or {}).get("enabled")) for source in ALL_SOURCES) > 1
        for job in result.jobs:
            if not self.accept_job(job, settings, datetime.now(timezone.utc)):
                continue
            if counts["sent"] >= section.get("max_per_cycle", 10):
                break
            impression = fingerprint(job.get("company"), job.get("title"))
            today = datetime.now(timezone.utc).date()
            fingerprint_key = f"fingerprint:{today.isoformat()}:{impression}" if multi_source and impression else None
            recent_fingerprint = False
            if fingerprint_key:
                for marker in seen:
                    if not isinstance(marker, str) or not marker.startswith("fingerprint:"):
                        continue
                    try:
                        _, day, saved = marker.split(":", 2)
                        recent_fingerprint = saved == impression and 0 <= (today - datetime.fromisoformat(day).date()).days < settings.dedupe_republished_days
                    except ValueError:
                        continue
                    if recent_fingerprint:
                        break
            if (job["id"] in seen or recent_fingerprint
                    or self.store.duplicate_reason(job, settings.dedupe_republished_days)
                    or cross_source_duplicate_reason(job, settings.dedupe_republished_days, self.name, cross_index)):
                counts["duplicates"] += 1
                continue
            seen.add(job["id"])
            if fingerprint_key is not None:
                seen.add(fingerprint_key)
            counts["seen"] += 1
            matched, _ = job_filter.is_match(job, job_filter.effective_filters(section.get("filters") or {}, config), datetime.now(timezone.utc))
            if not matched:
                counts["filtered"] += 1
                continue
            evaluation = self._evaluate(job, person, config, evaluation_config)
            if evaluation and evaluation["score"] < evaluation_config.get("min_score", 60):
                counts["low_score"] += 1
                continue
            telegram_api.send_message("[DRY RUN] " + self.views.approval_text(job, evaluation, simulated=True))
            counts["sent"] += 1
            if self._browser is not None and self._auto_apply_enabled and not application_simulated:
                self._application_error = None
                channel = self.application_channel(job, config)
                log.info("%s simulating application for job %s channel=%s", self.display_name, job["id"], channel)
                if channel != self.auto_channel:
                    if not skip_noted:
                        telegram_api.send_message(self.views.simulation_skipped_text(self._application_error))
                        skip_noted = True
                else:
                    contact = person.get('contact') or {}
                    names = (person.get('name') or '').split()
                    current = (person.get('positions') or [{}])[0]
                    facts = {'full_name': person.get('name'), 'first_name': names[0] if names else '', 'last_name': ' '.join(names[1:]), 'email': contact.get('email'), 'phone': contact.get('phone'), 'linkedin': contact.get('linkedin'), 'city': contact.get('city'), 'website': contact.get('website'), 'current_title': current.get('title'), 'current_company': current.get('company')}
                    item = {'job': job, 'application_url': job.get('application_url'), 'resume_path': ''}
                    outcome = self.run_auto_application(item, facts, self.answers.get_answers(), lambda: None, dry_run=True)
                    telegram_api.send_message(self.views.simulation_text(job, item, outcome))
                    application_simulated = True
            if with_resume and not resume_sent:
                result_resume = resume.build_resume(job, person, config, tailor=(config.get("resume") or {}).get("tailor", True))
                with open(result_resume["path"], "rb") as stream:
                    telegram_api.send_document(result_resume["filename"], stream.read(), "[DRY RUN] currículo gerado — nada foi enviado")
                resume_sent = True
        log.info("Dry run summary queries=%d results=%d counts=%s", result.queries, len(result.jobs), counts)
        telegram_api.send_message(self.views.dry_run_summary_text(result.queries, len(result.jobs), counts))
        return counts

    def render_approval(self, project, proposal):
        return self.views.approval_text(project, proposal.get("evaluation")), self.views.approval_keyboard(project["id"])

    def deliver(self, entry):
        job = entry["project"]
        proposal = entry["proposal"]
        try:
            person = profile.load_profile(self._config)
            result = resume.build_resume(job, person, self._config, tailor=(self._config.get("resume") or {}).get("tailor", True))
            proposal["resume_path"] = result["path"]
            self._application_error = None
            channel = self.application_channel(job, self._config)
            application_url, error = job.get("application_url"), self._application_error
            app_config = ((self._config.get(self.section) or {}).get("application") or {})
            if channel == self.auto_channel and app_config.get("auto_apply"):
                proposal["channel"] = "queued"
                self.answers.set_item(job["id"], {"status": "queued", "rounds": 0, "resume_path": result["path"], "application_url": application_url, "questions": [], "job": job})
                self.store.update_status(job["id"], "applying")
                return True, "Queued"
            if channel == "email":
                ok, detail = email_sender.send(job["emails"][0], job.get("title") or "Candidatura", app_config.get("email_texto") or "Olá, envio meu currículo em anexo.", result["path"])
                if ok:
                    proposal["channel"] = "email"
                    self.store.update_status(job["id"], "email_sent")
                return ok, detail
            proposal["channel"] = "manual"
            details = [error] if error else []
            if not result.get("tailored"):
                details.append("Currículo sem personalização por IA.")
            if self.views.send_manual_application(job, result["path"], " ".join(details)):
                self.store.update_status(job["id"], "manual_pending")
                return True, "Manual application"
            return False, "Could not deliver resume to Telegram"
        except Exception as exc:
            log.exception("Could not prepare application")
            return False, str(exc)

    def delivered_outcome(self, entry):
        return {"manual": "manual", "queued": "queued"}.get(entry["proposal"].get("channel"), "sent")

    def on_delivered(self, entry, success, detail):
        if not success:
            self.views.notify_failure(entry["project_id"], detail)

    def _manual(self, job_id, item, reason):
        job = item["job"]
        job["application_url"] = item.get("application_url")
        if self.views.send_manual_application(job, item["resume_path"], reason):
            item["status"] = "manual"
            self.answers.set_item(job_id, item)
            self.store.update_status(job_id, "manual_pending")
        else:
            # Keep it retryable ("manual_failed"); never leave it in "processing".
            item["status"] = "manual_failed"
            self.answers.set_item(job_id, item)
            self.store.update_status(job_id, "failed", "Manual package not delivered")
            self.views.notify_failure(job_id, "Não foi possível enviar o currículo.")

    def _mark_submitting(self, job_id, item):
        def mark():
            item["status"] = "submitting"
            item["submitted_at"] = _now().isoformat()
            self.answers.set_item(job_id, item)
        return mark

    def run_auto_application(self, item, facts, answers, on_submit, dry_run=False):
        return apply_form.run_application(self._browser, item["application_url"], item["resume_path"], facts, answers, dry_run=dry_run, job=item.get("job") or {}, salaries=profile.salary_expectations(), on_submit=on_submit)

    def success_text(self, item):
        return f"{self.views.TAG} ✅ Candidatura enviada"

    def tick(self, config):
        if self._browser is None:
            return
        queue = self.answers.get_queue()
        limit = ((config.get(self.section) or {}).get("application") or {}).get("max_auto_per_day", 1)
        today = _now().astimezone(ZoneInfo("America/Sao_Paulo")).date()
        def submitted_today(entry):
            try:
                return datetime.fromisoformat(entry["submitted_at"]).astimezone(ZoneInfo("America/Sao_Paulo")).date() == today
            except (KeyError, ValueError, TypeError):
                return False
        count = sum(submitted_today(entry) for entry in queue.values())
        for job_id, item in queue.items():
            if item.get("status") == "submitting":
                # The process died after the submit click was about to happen: unknown result.
                item["status"] = "submitted_unconfirmed"
                self.answers.set_item(job_id, item)
                self.store.update_status(job_id, "submitted_unconfirmed")
                telegram_api.send_message(f"{self.views.TAG} ⚠️ Envio interrompido; confira no site antes de tentar novamente.")
                break
            if item.get("status") == "processing":
                # Never reached the submit click (it is persisted first): safe to run again.
                item["status"] = "ready"
                self.answers.set_item(job_id, item)
            if item.get("status") == "waiting_answers":
                self._ask_pending(job_id, item)
                continue
            if item.get("status") not in ("queued", "ready"):
                continue
            if count >= limit:
                if not item.get("limit_notified"):
                    telegram_api.send_message(self.views.daily_limit_text(item.get("job") or {"id": job_id}, limit))
                    item["limit_notified"] = True
                    self.answers.set_item(job_id, item)
                continue
            person = profile.load_profile(config)
            contact = person.get("contact") or {}
            names = (person.get("name") or "").split()
            current = (person.get("positions") or [{}])[0]
            facts = {"full_name": person.get("name"), "first_name": names[0] if names else "", "last_name": " ".join(names[1:]), "email": contact.get("email"), "phone": contact.get("phone"), "linkedin": contact.get("linkedin"), "city": contact.get("city"), "website": contact.get("website"), "current_title": current.get("title"), "current_company": current.get("company")}
            item["status"] = "processing"
            self.answers.set_item(job_id, item)
            outcome = self.run_auto_application(item, facts, {**self.answers.get_answers(), **self._salary_answers.get(job_id, {})}, self._mark_submitting(job_id, item))
            if outcome.status != "needs_answers" and outcome.status != "failed":
                self._salary_answers.pop(job_id, None)  # finished; "failed" stays retryable with its answers
            if outcome.status in ("applied", "submitted_unconfirmed"):
                item["status"] = outcome.status
                self.answers.set_item(job_id, item)
                self.store.update_status(job_id, outcome.status)
                text = self.success_text(item) if outcome.status == "applied" else f"{self.views.TAG} ⚠️ Envio sem confirmação; confira no site."
                telegram_api.send_message(text)
            elif outcome.status == "needs_answers":
                item["rounds"] = item.get("rounds", 0) + 1
                if item["rounds"] > 3:
                    self._manual(job_id, item, "Limite de perguntas atingido.")
                else:
                    item["questions"] = outcome.questions
                    item["status"] = "waiting_answers"
                    item["ask_attempts"] = 0
                    self.answers.set_item(job_id, item)
                    self.store.update_status(job_id, "waiting_answers")
                    self._ask_pending(job_id, item)
            elif outcome.status == "failed":
                # Validation error after the attempt: retry the automatic application.
                item["status"] = "failed"
                self.answers.set_item(job_id, item)
                self.store.update_status(job_id, "failed", outcome.detail)
                self.views.notify_failure(job_id, outcome.detail)
            else:
                self._manual(job_id, item, outcome.detail)
            break

    MAX_ASK_ATTEMPTS = 5

    def _ask_pending(self, job_id, item):
        """Send the questions that never reached Telegram; give up to manual after a few tries."""
        pending = [q for q in item.get("questions", []) if not q.get("message_id") and not q.get("answer") and not q.get("answered")]
        for question in pending:
            question["message_id"] = self.views.ask_question(job_id, question, item.get("job"))
        if any(not q.get("message_id") for q in pending):
            item["ask_attempts"] = item.get("ask_attempts", 0) + 1
            log.warning("Could not send question to Telegram for %s (attempt %d)", job_id, item["ask_attempts"])
            if item["ask_attempts"] >= self.MAX_ASK_ATTEMPTS:
                self._manual(job_id, item, "Não foi possível enviar as perguntas do formulário.")
                return
        self.answers.set_item(job_id, item)

    def retry_preparation(self, cb):
        job_id, = cb.args
        item = self.answers.get_item(job_id)
        if not item or item.get("status") not in ("failed", "manual_failed"):
            return super().retry_preparation(cb)
        if item["status"] == "manual_failed":
            self._manual(job_id, item, "Candidatura manual (nova tentativa).")
            return "Reenviando o currículo...", "⏳ Reenviando..."
        item["status"] = "queued"
        self.answers.set_item(job_id, item)
        self.store.update_status(job_id, "applying")
        return "Tentando a candidatura de novo...", "⏳ Tentando de novo..."

    def _answer_question(self, job_id, qid, value):
        item = self.answers.get_item(job_id)
        if not item or item.get("status") != "waiting_answers":
            return False
        question = next((q for q in item["questions"] if q["qid"] == qid), None)
        if question is None or not value:
            return False
        if apply_form.classify_field({"label": question["label"]}) == "salary_expectation":
            # Memory only: never written to data/. The persisted question just records "answered".
            self._salary_answers.setdefault(job_id, {})[self.answers.normalize_label(question["label"])] = value
            question["answered"] = True
        else:
            question["answer"] = value
            self.answers.save_answer(question["label"], value)
        if all(q.get("answer") or q.get("answered") for q in item["questions"]):
            item["status"] = "ready"
        self.answers.set_item(job_id, item)
        return True

    def _done(self, cb):
        job_id, = cb.args
        self.store.update_status(job_id, "applied_manually")
        if cb.message.get("message_id"):
            telegram_api.edit_reply_markup(cb.message["message_id"], telegram_api.static_label_keyboard("✅ Candidatura registrada"))
        cb.answer("Candidatura registrada")

    def _option(self, cb):
        job_id, qid, option = cb.args
        item = self.answers.get_item(job_id) or {}
        question = next((q for q in item.get("questions", []) if q["qid"] == qid), None)
        try:
            value = question["options"][int(option)]
            ok = self._answer_question(job_id, qid, value)
        except (ValueError, IndexError, TypeError):
            ok = False
        cb.answer("Resposta registrada" if ok else "Resposta indisponível")

    def _choose_manual(self, cb):
        job_id, = cb.args
        item = self.answers.get_item(job_id)
        if not item or item.get("status") not in ("waiting_answers", "manual_failed"):
            cb.answer("Essa candidatura já foi encaminhada.")
            return
        self._manual(job_id, item, "Candidatura manual solicitada.")
        cb.answer()

    def callback_routes(self):
        return {self.callback_prefix + "done": CallbackRoute(1, self._done), self.callback_prefix + "qa": CallbackRoute(3, self._option), self.callback_prefix + "manual": CallbackRoute(1, self._choose_manual)}

    def handle_reply(self, message, config):
        if str(message.get("chat", {}).get("id")) != str(telegram_api.chat_id()):
            return False
        reply = message.get("reply_to_message", {}).get("message_id")
        for job_id, item in self.answers.get_queue().items():
            if item.get("status") == "waiting_answers":
                for question in item.get("questions", []):
                    if reply and question.get("message_id") == reply and not self.views.uses_buttons(question):
                        typed = (message.get("text") or "").strip()
                        match = next((o for o in question.get("options") or [] if str(o).casefold() == typed.casefold()), None)
                        return self._answer_question(job_id, question["qid"], match or typed)
        return False

    def on_rejected(self, entry):
        self.store.update_status(entry["project_id"], "rejected_by_user")

    def already_delivered(self, entry):
        item = self.store.get(entry["project_id"]) or {}
        return item.get("status") in {"applied", "applied_manually", "submitted_unconfirmed", "email_sent", "manual_pending", "applying", "waiting_answers"}
