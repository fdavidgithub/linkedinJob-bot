"""Filters for normalized job postings."""
from datetime import datetime, timezone


def excluded_keyword(text: str, keywords: list[str]) -> str | None:
    lower = text.casefold()
    return next((word for word in keywords if word.casefold() in lower), None)


def is_match(job: dict, filters: dict, now: datetime) -> tuple[bool, str]:
    text = " ".join(str(job.get(k) or "") for k in ("title", "description", "company", "location")).casefold()
    date = job.get("published_at")
    if filters.get("max_age_hours") and date:
        try:
            published = datetime.fromisoformat(date.replace("Z", "+00:00"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            if (now - published).total_seconds() > filters["max_age_hours"] * 3600:
                return False, "vaga antiga"
        except (ValueError, TypeError):
            pass
    if any(word.casefold() not in text for word in filters.get("require_all") or []):
        return False, "palavra obrigatória ausente"
    required = filters.get("require_any") or []
    if required and not any(word.casefold() in text for word in required):
        return False, "palavras desejadas ausentes"
    if excluded_keyword(text, filters.get("exclude_keywords") or []):
        return False, "palavra excluída"
    if excluded_keyword(str(job.get("company") or ""), filters.get("exclude_companies") or []):
        return False, "empresa excluída"
    workplace = job.get("workplace_type")
    accept_unknown = filters.get("accept_unknown_workplace", True)
    if filters.get("remote_only") and not (workplace == "remote" or workplace is None and accept_unknown):
        return False, "modalidade incompatível"
    workplaces = filters.get("workplace_types") or []
    if workplaces and not (workplace in workplaces or workplace is None and accept_unknown):
        return False, "modalidade incompatível"
    for setting, field, reason in (("employment_types", "employment_type", "contratação incompatível"), ("seniority", "seniority", "senioridade incompatível")):
        wanted = filters.get(setting) or []
        if wanted and not any(word.casefold() in str(job.get(field) or "").casefold() for word in wanted):
            return False, reason
    minimum = filters.get("min_salary")
    currency = filters.get("min_salary_currency")
    salary = job.get("salary_max") or job.get("salary_min")
    if minimum is not None and salary is not None and currency and str(currency).casefold() == str(job.get("currency") or "").casefold() and salary < minimum:
        return False, "salário abaixo do mínimo"
    return True, ""
