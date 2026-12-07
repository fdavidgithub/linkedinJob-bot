"""Gupy public job board."""
from datetime import date
import os
from zoneinfo import ZoneInfo
from bot import ai_writer, profile, telegram_api
from bot.logger_setup import get_logger
from bot.sources.gupy import apply, client, texts
from bot.sources.jobboard import answers, store, views
from bot.sources.jobboard.source import JobBoardSource

log = get_logger(__name__)


class GupySource(JobBoardSource):
    name = section = "gupy"
    display_name = "Gupy"
    tag = "<b>[Gupy]</b>"
    id_prefix = "gp-"
    callback_prefix = "gp"
    client = client
    auto_channel = "auto_form"
    store = store.JobStore(name)
    answers = answers.ApplyQueue(name)
    views = views.JobBoardViews(tag, "Gupy", callback_prefix, show_regime_expectation=True, detects_easy_apply=False,
                            blocked_hint="Tente de novo mais tarde e considere usar menos termos de busca.",
                            simulation_hint="Ao abrir a vaga, a Gupy cria um rascunho; perguntas da empresa não são salvas no dry run.")

    def start(self, browser):
        if self._auto_apply_enabled and not os.path.exists(client.GUPY_AUTH_PATH) and not getattr(self, '_warned_missing_session', False):
            log.warning('Gupy session not imported')
            self._warned_missing_session = True
        return super().start(browser)

    def application_channel(self, job, config):
        job["application_url"] = None
        if not ((config.get('gupy') or {}).get('application') or {}).get('auto_apply'):
            return 'manual'
        if not os.path.exists(client.GUPY_AUTH_PATH):
            self._application_error = 'Sessão da Gupy não importada'
            return 'manual'
        details = client.fetch_job_details(job['job_url'])
        if not details:
            self._application_error = 'Detalhes da vaga indisponíveis'
            return 'manual'
        if not details['open']:
            self._application_error = 'Inscrições encerradas'
            return 'manual'
        job['application_url'] = details['apply_url']
        job['gupy_steps'] = details['steps']
        return 'auto_form'

    def run_auto_application(self, item, facts, answers, on_submit, dry_run=False):
        person = profile.load_profile(self._config)
        profile_data = profile.profile_text(person)
        job = item.get('job') or {}
        if 'cover_letter' not in item:
            item['cover_letter'] = None
            for attempt in range(1, 3):
                log.info("Gupy generating cover letter (attempt %d/2)", attempt)
                text = ai_writer.write_cover_letter(job, profile_data, self._config)
                text = texts.validate_text(text, profile_data)
                log.info("Gupy cover letter attempt %d: %s", attempt, f"ok chars={len(text)}" if text is not None else "failed")
                if text is not None:
                    item['cover_letter'] = text
                    break
            if not dry_run and job.get('id'):
                self.answers.set_item(job['id'], item)
        def answer_questions(questions):
            log.info("Gupy asking AI to answer %d question(s)", len(questions))
            generated = ai_writer.answer_questions(job, profile_data, questions, self._config)
            options = {question['qid']: question.get('options') or [] for question in questions}
            return {qid: texts.validate_answer(value, profile_data, options.get(qid)) for qid, value in generated.items()}
        return apply.run_application(self._browser, item, facts, answers, answer_questions, profile.salary_expectations(), on_submit, dry_run=dry_run)

    def success_text(self, item):
        return self.views.gupy_success_text(item)

    def _manual(self, job_id, item, reason):
        super()._manual(job_id, item, reason)
        if reason == apply.SESSION_ERROR and item.get('status') == 'manual':
            from datetime import datetime
            today = datetime.now(ZoneInfo('America/Sao_Paulo')).date()
            if getattr(self, '_session_notice_day', None) != today:
                telegram_api.send_message(self.views.gupy_session_text())
                self._session_notice_day = today

    def accept_job(self, job, settings, now):
        if job.get("employment_type") == "talent_pool" and not settings.include_talent_pool:
            return False
        try:
            deadline = job.get("application_deadline")
            return not deadline or date.fromisoformat(deadline[:10]) >= now.date()
        except (ValueError, TypeError):
            return True
