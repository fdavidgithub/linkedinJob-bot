"""Telegram presentation for LinkedIn jobs."""
from datetime import date

from bot.telegram_api import esc, truncate_escaped

TAG = "<b>[LinkedIn]</b>"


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
    return f"{job.get('currency') or ''} {values} {job.get('salary_interval') or ''}".strip()


def approval_text(job, evaluation, simulated=False):
    def value(key):
        return esc(job.get(key) or "não informado")
    score = f"{esc(evaluation['score'])}/100 — {esc(evaluation['summary'])}" if evaluation else "avaliação indisponível"
    lines = [f"{TAG} <b>{value('title')}</b>", f"<b>Empresa:</b> {value('company')}", "<b>Fonte:</b> LinkedIn", f"<b>Localização:</b> {value('location')}", f"<b>Modalidade:</b> {value('workplace_type')}", f"<b>Contratação:</b> {value('employment_type')}", f"<b>Senioridade:</b> {value('seniority')}", f"<b>Salário:</b> {esc(salary_text(job))}", f"<b>Compatibilidade estimada:</b> {score}", f"<b>Publicação:</b> {published_ago(job.get('published_at'), date.today())}", f"<b>Candidatura simplificada:</b> {'sim' if job.get('easy_apply') else 'a confirmar'}", f"<b>Link:</b> {value('job_url')}"]
    if evaluation:
        lines.extend([f"<b>Pontos fortes:</b> {esc(', '.join(evaluation.get('strengths') or []))}", f"<b>Lacunas:</b> {esc(', '.join(evaluation.get('gaps') or []))}"])
    prefix = "\n".join(lines) + "\n\n"
    return prefix + truncate_escaped(esc(job.get("description") or ""), max(0, 4096 - len(prefix) - 40))


def approval_keyboard(job_id):
    return {"inline_keyboard": [[{"text": "✅ Tenho interesse", "callback_data": f"approve:{job_id}"}, {"text": "❌ Descartar", "callback_data": f"reject:{job_id}"}]]}
