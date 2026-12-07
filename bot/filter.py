"""Filters for normalized job postings."""
from datetime import date as date_type, datetime
import unicodedata


# Multipliers to a monthly amount; an unknown interval is assumed to be monthly already.
_MONTHLY_FACTOR = {"yearly": 1 / 12, "hourly": 160, "daily": 21, "weekly": 4.33}


def excluded_keyword(text: str, keywords: list[str]) -> str | None:
    lower = text.casefold()
    return next((word for word in keywords if word.casefold() in lower), None)


def _as_list(value) -> list:
    if not value:
        return []
    return [value] if isinstance(value, str) else list(value)


def effective_filters(filters: dict, config: dict) -> dict:
    """Source filters plus the companies from the top-level `global_filters.exclude_companies`."""
    global_filters = config.get("global_filters") or {}
    companies = _as_list(filters.get("exclude_companies")) + _as_list(global_filters.get("exclude_companies"))
    return {**filters, "exclude_companies": companies}


_COUNTRY_ALIASES = {
    "brasil": "brazil", "usa": "united states", "us": "united states", "eua": "united states",
    "estados unidos": "united states", "united states of america": "united states",
    "uk": "united kingdom", "reino unido": "united kingdom", "mexico": "mexico", "alemanha": "germany",
    "espanha": "spain", "franca": "france", "italia": "italy", "canada": "canada", "colombia": "colombia",
    "holanda": "netherlands", "paises baixos": "netherlands", "irlanda": "ireland", "india": "india",
    "japao": "japan", "australia": "australia",
}


_KNOWN_COUNTRIES = frozenset(name.strip() for name in (
    "brazil, united states, portugal, argentina, chile, uruguay, paraguay, bolivia, peru, colombia, ecuador, venezuela, "
    "mexico, canada, united kingdom, ireland, spain, france, germany, italy, netherlands, belgium, switzerland, austria, "
    "poland, sweden, norway, denmark, finland, india, china, japan, singapore, australia, new zealand, israel, south africa"
).split(","))


def _fold(value) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(value).casefold()) if not unicodedata.combining(c)).strip()


def _country(value) -> str:
    name = _fold(value)
    return _COUNTRY_ALIASES.get(name, name)


def is_match(job: dict, filters: dict, now: datetime) -> tuple[bool, str]:
    text = " ".join(str(job.get(k) or "") for k in ("title", "description", "company", "location")).casefold()
    date = job.get("published_at")
    if filters.get("max_age_hours") and date:
        try:
            # published_at is a calendar date: compare whole days, never drop today/yesterday.
            age_days = (now.date() - date_type.fromisoformat(str(date)[:10])).days
            if age_days * 24 > filters["max_age_hours"] + 24:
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
    locations = filters.get("locations") or []
    if locations and workplace != "remote":
        def normalize(value):
            return "".join(c for c in unicodedata.normalize("NFKD", str(value).casefold()) if not unicodedata.combining(c))
        location = normalize(job.get("location") or "")
        if not any(normalize(value) in location for value in locations):
            return False, "localização incompatível"
    configured = filters.get("countries") or []
    if isinstance(configured, str):
        configured = [configured]
    countries = {_country(c) for c in configured}
    if countries:
        # Only a last comma part that is a known country name identifies the country: "Campinas, SP" or
        # "Campinas, São Paulo" pass because we cannot tell where they are for sure.
        last = str(job.get("location") or "").rsplit(",", 1)[-1]
        job_country = _country(last)
        if job_country in _KNOWN_COUNTRIES | countries and job_country not in countries:
            return False, "país incompatível"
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
    if salary is not None:
        salary *= _MONTHLY_FACTOR.get(str(job.get("salary_interval") or "").casefold(), 1)
    if not job.get("salary_estimated") and minimum is not None and salary is not None and currency and str(currency).casefold() == str(job.get("currency") or "").casefold() and salary < minimum:
        return False, "salário abaixo do mínimo"
    return True, ""
