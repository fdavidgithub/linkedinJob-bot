"""Public Gupy search page adapter."""
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from urllib.parse import quote, urlsplit

import requests
from bs4 import BeautifulSoup

from bot.logger_setup import get_logger
from bot.sources.jobboard.jobspy_client import ConfigError, SearchResult, normalize_url

log = get_logger(__name__)
GUPY_AUTH_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "data", "gupy_auth_state.json")


def fetch_job_details(url, http_get=requests.get):
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not (parsed.hostname or "").endswith(".gupy.io"):
            return None
        response = http_get(url, timeout=30)
        if response.status_code != 200:
            return None
        soup = BeautifulSoup(response.text, "html.parser")
        raw = json.loads(soup.find("script", id="__NEXT_DATA__").string)["props"]["pageProps"]["job"]
        job_id = int(raw["id"])
        deadline = raw.get("registerEndDate")
        is_open = raw.get("status") == "published" and (not deadline or date.fromisoformat(deadline[:10]) >= date.today())
        return {"job_id": job_id, "apply_url": f"{parsed.scheme}://{parsed.netloc}/candidates/jobs/{job_id}/apply?jobBoardSource=gupy_portal", "open": is_open, "steps": sorted(raw.get("jobSteps") or [], key=lambda step: step.get("order", 0))}
    except (AttributeError, KeyError, TypeError, ValueError, OSError, requests.RequestException):
        return None


@dataclass(frozen=True)
class SearchSettings:
    keywords: tuple
    include_talent_pool: bool
    interval_minutes: int
    dedupe_republished_days: int
    max_per_cycle: int


def build_settings(config):
    section = config.get("gupy") or {}
    search = section.get("search") or {}
    monitoring = section.get("monitoring") or {}
    keywords = search.get("keywords")
    if not isinstance(keywords, list) or not keywords or not all(isinstance(k, str) and k.strip() for k in keywords):
        raise ConfigError("keywords must be a nonempty list of strings")
    include = search.get("include_talent_pool", False)
    if not isinstance(include, bool):
        raise ConfigError("invalid include_talent_pool")
    def integer(value, name, minimum):
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
            raise ConfigError(f"invalid {name}")
        return value
    return SearchSettings(tuple(k.strip() for k in keywords), include,
                          max(15, integer(monitoring.get("interval_minutes", 60), "interval_minutes", 0)),
                          integer(monitoring.get("dedupe_republished_days", 30), "dedupe_republished_days", 0),
                          integer(section.get("max_per_cycle", 10), "max_per_cycle", 1))


def _parse_page(html):
    match = re.search(r'<script\b(?=[^>]*\bid=["\']__NEXT_DATA__["\'])[^>]*>(.*?)</script\s*>', html, re.I | re.S)
    if not match:
        raise ValueError("Gupy page is missing __NEXT_DATA__")
    try:
        data = json.loads(match.group(1))["props"]["pageProps"]["initialJobList"]["data"]
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise ValueError("invalid Gupy job list")
        return data
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("invalid Gupy page data") from exc


def parse_page(html):
    try:
        return _parse_page(html)
    except ValueError as exc:
        log.warning("Gupy parsing failed: %s", exc)
        return []


def normalize_job(raw, now):
    external, title = raw.get("id"), raw.get("name")
    url = normalize_url(raw.get("jobUrl"))
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if not external or not title or parsed.scheme not in ("http", "https") or not host.endswith(".gupy.io"):
        return None
    category = str(raw.get("type") or "")
    employment = {"vacancy_type_effective": "clt", "vacancy_legal_entity": "pj", "vacancy_type_internship": "internship", "vacancy_type_talent_pool": "talent_pool"}.get(category)
    if employment is None:
        employment = category.removeprefix("vacancy_type_").removeprefix("vacancy_") or None
    workplace = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite"}.get(raw.get("workplaceType"))
    location = ", ".join(str(raw.get(key)).strip() for key in ("city", "state") if raw.get(key))
    description = BeautifulSoup(raw.get("description") or "", "html.parser").get_text(" ", strip=True)
    return {"id": f"gp-{external}", "external_id": str(external), "source": "gupy", "title": str(title),
            "company": raw.get("careerPageName"), "location": location or None, "description": description,
            "workplace_type": workplace, "employment_type": employment, "published_at": (raw.get("publishedDate") or "")[:10] or None,
            "application_deadline": (raw.get("applicationDeadline") or "")[:10] or None, "discovered_at": now.isoformat(),
            "job_url": url, "application_url": None, "easy_apply": None}


RETRY_DELAY_SECONDS = 15


def search(settings, http_get=requests.get, sleep=time.sleep):
    started = time.monotonic()
    result = SearchResult([], 0, 0, [], False, 0, 0.0)
    seen = set()
    for keyword in settings.keywords:
        result.queries += 1
        for attempt in range(2):
            try:
                response = http_get("https://portal.gupy.io/job-search/term=" + quote(keyword, safe=""), timeout=30)
                if response.status_code in (403, 429):
                    result.blocked = True
                    result.errors.append(f"HTTP {response.status_code}")
                    break
                if response.status_code != 200:
                    raise ValueError(f"HTTP {response.status_code}")
                raw_jobs = _parse_page(response.text)
                for raw in raw_jobs:
                    job = normalize_job(raw, datetime.now(timezone.utc))
                    if job is None:
                        result.invalid += 1
                    elif job["id"] in seen:
                        result.duplicates_in_batch += 1
                    else:
                        seen.add(job["id"])
                        result.jobs.append(job)
                break
            except (ValueError, OSError, requests.RequestException) as exc:
                if attempt == 0:  # one retry for transient errors, never for blocks
                    sleep(RETRY_DELAY_SECONDS)
                    continue
                log.warning("Gupy search failed: %s", exc)
                result.errors.append(str(exc))
        if result.blocked:
            break
    result.duration_s = time.monotonic() - started
    return result
