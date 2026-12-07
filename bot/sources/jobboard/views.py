"""Telegram presentation for LinkedIn jobs."""
from datetime import date

from bot.telegram_api import esc, truncate_escaped

TAG = "<b>[LinkedIn]</b>"


def daily_limit_text(job, limit, tag=TAG):
    title = esc(job.get("title") or job.get("id") or "")
    return f"{tag} ⏳ Limite diário de candidaturas automáticas atingido ({limit}/dia). {title} fica na fila e é enviada amanhã."


def simulation_text(job, item, outcome, tag=TAG, hint=''):
    from bot.sources.linkedin.apply_form import classify_field
    lines = [f"[DRY RUN] {tag} Simulação de candidatura: {esc(job.get('title') or '')}"]
    if hint:
        lines.append(hint)
    if item.get('cover_letter'):
        lines.append('Texto de apresentação: ' + esc(item['cover_letter'][:1500]))
    for field in outcome.filled:
        if field.get('label') == 'Texto de apresentação':
            continue
        value = 'pretensão configurada' if classify_field(field) == 'salary_expectation' else field.get('value', '')
        lines.append(f"{esc(field.get('label') or '')}: {esc(value)}")
    for question in outcome.questions:
        lines.append(f"{esc(question.get('label') or '')}: (seria perguntado no Telegram)")
    if outcome.status == 'blocked':
        lines.append(esc(outcome.detail))
    return '\n'.join(lines)


def simulation_skipped_text(reason, tag=TAG):
    return f"[DRY RUN] {tag} Candidatura não simulada: {esc(reason or 'sem canal automático para esta vaga')}"


def published_ago(published_at, today):
    try:
        days = max(0, (today - date.fromisoformat(published_at)).days)
        return "hoje" if days == 0 else f"há {days} dia" + ("s" if days != 1 else "")
    except (TypeError, ValueError):
        return "não informada"


def salary_text(job):
    low, high = job.get("salary_min"), job.get("salary_max")
    if low is None and high is None:
        return "não informado"
    values = " – ".join(f"{value:,.2f}" for value in (low, high) if value is not None)
    return f"{job.get('currency') or ''} {values} {job.get('salary_interval') or ''}".strip() + (" (estimativa do Glassdoor)" if job.get("salary_estimated") else "")


def approval_text(job, evaluation, simulated=False, tag=TAG, source_name="LinkedIn", show_regime_expectation=False, detects_easy_apply=True):
    def value(key):
        limit = 400 if key == "job_url" else 180
        return truncate_escaped(esc(job.get(key) or "não informado"), limit)
    score = f"{esc(evaluation['score'])}/100 — {esc(evaluation['summary'])}" if evaluation else "avaliação indisponível"
    lines = [f"{tag} <b>{value('title')}</b>", f"<b>Empresa:</b> {value('company')}", f"<b>Fonte:</b> {esc(source_name)}", f"<b>Localização:</b> {value('location')}", f"<b>Modalidade:</b> {value('workplace_type')}", f"<b>Contratação:</b> {value('employment_type')}", f"<b>Senioridade:</b> {value('seniority')}", f"<b>Salário:</b> {esc(salary_text(job))}", f"<b>Compatibilidade estimada:</b> {score}", f"<b>Publicação:</b> {published_ago(job.get('published_at'), date.today())}", f"<b>Candidatura simplificada:</b> {'sim' if job.get('easy_apply') else 'a confirmar'}", f"<b>Link:</b> {value('job_url')}"]
    if not detects_easy_apply:
        del lines[-2]
    if show_regime_expectation or job.get("salary_min") is not None or job.get("salary_max") is not None:
        from bot.profile import salary_expectations, format_brl
        from bot.sources.linkedin.apply_form import contract_regime
        salaries = salary_expectations()
        regime = contract_regime(job, "")
        for key in ((regime,) if regime else ("clt", "pj")):
            if salaries.get(key) is not None:
                lines.append(f"Sua pretensão ({key.upper()}): {format_brl(salaries[key])}")
    if evaluation:
        lines.extend([f"<b>Pontos fortes:</b> {truncate_escaped(esc(', '.join(evaluation.get('strengths') or [])), 450)}", f"<b>Lacunas:</b> {truncate_escaped(esc(', '.join(evaluation.get('gaps') or [])), 450)}"])
    prefix = "\n".join(lines) + "\n\n"
    return prefix + truncate_escaped(esc(job.get("description") or ""), max(0, 4096 - len(prefix) - 40))


DEFAULT_BLOCKED_HINT = ("Tente de novo mais tarde e considere reduzir <code>results_wanted</code> "
                        "ou desligar <code>detect_easy_apply</code>.")


def dry_run_blocked_text(errors, tag=TAG, source_name="LinkedIn", hint=DEFAULT_BLOCKED_HINT):
    joined = " ".join(errors or []).lower()
    code = next((c for c in ("429", "403") if c in joined), None)
    reason = f"erro {code}" if code else "bloqueio"
    return (f"[DRY RUN] {tag} ⚠️ O {source_name} limitou a busca ({reason}). Nenhuma vaga foi avaliada. "
            + hint)


def dry_run_errors_text(error_count, tag=TAG):
    return (f"[DRY RUN] {tag} ⚠️ A busca falhou ({esc(error_count)} erro(s)) e não retornou vagas. "
            "Veja os logs do bot para os detalhes.")


def dry_run_summary_text(queries, returned, counts, tag=TAG):
    return "\n".join([
        f"[DRY RUN] {tag} Resumo da rodada",
        f"Buscas feitas: {esc(queries)}",
        f"Vagas retornadas: {esc(returned)}",
        f"Já vistas/duplicadas: {esc(counts['duplicates'])}",
        f"Filtradas: {esc(counts['filtered'])}",
        f"Nota baixa: {esc(counts['low_score'])}",
        f"Enviadas: {esc(counts['sent'])}",
    ])


def approval_keyboard(job_id):
    return {"inline_keyboard": [[{"text": "✅ Tenho interesse", "callback_data": f"approve:{job_id}"}, {"text": "❌ Descartar", "callback_data": f"reject:{job_id}"}]]}


def send_manual_application(job, resume_path, detail="", tag=TAG, callback_prefix="li"):
    from pathlib import Path
    from bot import telegram_api
    try:
        path = Path(resume_path)
        document_id = telegram_api.send_document(path.name, path.read_bytes(), "Currículo para candidatura manual")
    except OSError:
        return False
    if not document_id:
        return False
    text = f"{tag} 📝 Currículo pronto — candidatura manual\n{esc(job.get('application_url') or job.get('job_url') or '')}"
    if detail:
        text += f"\n{esc(detail)}"
    return bool(telegram_api.send_with_keyboard(text, telegram_api.single_button_keyboard("✅ Já me candidatei", f"{callback_prefix}done:{job['id']}")))


MAX_BUTTON_OPTIONS = 20
MAX_LISTED_OPTIONS = 30


def uses_buttons(question):
    options = question.get("options") or []
    return 0 < len(options) <= MAX_BUTTON_OPTIONS


def ask_question(job_id, question, job=None, tag=TAG, callback_prefix="li"):
    """Ask a missing form answer. Few options -> buttons; many or none -> typed reply."""
    from bot import telegram_api
    job = job or {}
    header = f"{tag} Vaga: <b>{esc(job.get('title') or job_id)}</b>"
    if job.get("company"):
        header += f" — {esc(job['company'])}"
    text = f"{header}\n{esc(question['label'])}"
    options = question.get("options") or []
    if uses_buttons(question):
        rows = [[{"text": str(option)[:64], "callback_data": f"{callback_prefix}qa:{job_id}:{question['qid']}:{i}"}] for i, option in enumerate(options)]
        rows.append([{"text": "📝 Fazer manualmente", "callback_data": f"{callback_prefix}manual:{job_id}"}])
        keyboard = {"inline_keyboard": rows}
    else:
        if options:
            listed = "\n".join(f"- {esc(str(option)[:80])}" for option in options[:MAX_LISTED_OPTIONS])
            more = f"\n(+{len(options) - MAX_LISTED_OPTIONS} opções)" if len(options) > MAX_LISTED_OPTIONS else ""
            text += f"\nResponda esta mensagem digitando uma das opções:\n{listed}{more}"
        keyboard = {"force_reply": True, "selective": True}
        message_id = telegram_api.send_with_keyboard(text, keyboard)
        if message_id:
            # force_reply messages cannot carry inline buttons: offer the manual escape separately.
            telegram_api.send_with_keyboard("Ou, se preferir, faça esta candidatura manualmente:", {"inline_keyboard": [[{"text": "📝 Fazer manualmente", "callback_data": f"{callback_prefix}manual:{job_id}"}]]})
        return message_id
    return telegram_api.send_with_keyboard(text, keyboard)


def notify_failure(job_id, detail, tag=TAG):
    from bot import telegram_api
    telegram_api.send_message(f"{tag} ⚠️ Falha: {esc(detail)}", telegram_api.single_button_keyboard("🔄 Tentar de novo", f"retry:{job_id}"))


class JobBoardViews:
    approval_keyboard = staticmethod(approval_keyboard)
    uses_buttons = staticmethod(uses_buttons)

    def daily_limit_text(self, job, limit):
        return daily_limit_text(job, limit, self.TAG)

    def simulation_text(self, job, item, outcome):
        return simulation_text(job, item, outcome, self.TAG, self.simulation_hint)

    def simulation_skipped_text(self, reason):
        return simulation_skipped_text(reason, self.TAG)

    def gupy_success_text(self, item):
        job = item.get('job') or {}
        text = f"{self.TAG} ✅ Candidatura enviada: {esc(job.get('title') or '')} — {esc(job.get('company') or '')}"
        steps = [esc(step.get('name') or '') for step in job.get('gupy_steps') or [] if step.get('category') not in ('registration', 'hiring')]
        if steps:
            text += '\nPróximas etapas: ' + ', '.join(steps)
        if item.get('cover_letter') is None:
            text += '\nEnviada sem texto de apresentação gerado'
        return text

    def gupy_session_text(self):
        return f'{self.TAG} 🔑 Sessão da Gupy expirada. Reimporte os cookies (python bot/import_cookies.py --site gupy). Vaga enviada pro manual.'

    def __init__(self, tag, source_name, callback_prefix, show_regime_expectation=False, detects_easy_apply=True, blocked_hint=DEFAULT_BLOCKED_HINT, simulation_hint=''):
        self.TAG = tag
        self.source_name = source_name
        self.callback_prefix = callback_prefix
        self.show_regime_expectation = show_regime_expectation
        self.detects_easy_apply = detects_easy_apply
        self.blocked_hint = blocked_hint
        self.simulation_hint = simulation_hint

    def approval_text(self, job, evaluation, simulated=False):
        return approval_text(job, evaluation, simulated, self.TAG, self.source_name, self.show_regime_expectation, self.detects_easy_apply)

    def dry_run_blocked_text(self, errors):
        return dry_run_blocked_text(errors, self.TAG, self.source_name, self.blocked_hint)

    def dry_run_errors_text(self, count):
        return dry_run_errors_text(count, self.TAG)

    def dry_run_summary_text(self, queries, returned, counts):
        return dry_run_summary_text(queries, returned, counts, self.TAG)

    def send_manual_application(self, job, path, detail=""):
        return send_manual_application(job, path, detail, self.TAG, self.callback_prefix)

    def ask_question(self, job_id, question, job=None):
        return ask_question(job_id, question, job, self.TAG, self.callback_prefix)

    def notify_failure(self, job_id, detail):
        return notify_failure(job_id, detail, self.TAG)
