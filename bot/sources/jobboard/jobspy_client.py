"""JobSpy adapter: search, normalize and discover external application URLs."""
import ipaddress
import math
import re
import socket
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlsplit, urlunsplit

import jobspy
import pandas as pd
import requests
from bs4 import BeautifulSoup
from jobspy.model import Country

from bot.logger_setup import get_logger

log = get_logger(__name__)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class SearchSettings:
    keywords: tuple[str, ...]
    locations: tuple[str | None, ...] = (None,)
    distance: int | None = None
    results_wanted: int = 25
    hours_old: int | None = 24
    easy_apply_only: bool = False
    detect_easy_apply: bool = True
    company_ids: tuple[int, ...] = ()
    country: str | None = None
    interval_minutes: int = 60
    dedupe_republished_days: int = 30
    site_name: str = "linkedin"


def build_settings(config: dict, section="linkedin", site_name="linkedin") -> SearchSettings:
    section = config.get(section) or {}
    search = section.get("search") or {}
    monitoring = section.get("monitoring") or {}
    keywords, locations = search.get("keywords", []), search.get("locations", [])
    if not isinstance(keywords, list) or not keywords or not all(isinstance(k, str) and k.strip() for k in keywords):
        raise ConfigError("keywords must be a nonempty list of strings")
    if not isinstance(locations, list) or not all(isinstance(x, str) and x.strip() for x in locations):
        raise ConfigError("locations must be a list of strings")
    def integer(value, name, minimum, maximum=None, nullable=False):
        if value is None and nullable:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum or (maximum is not None and value > maximum):
            raise ConfigError(f"invalid {name}")
        return value
    country = search.get("country")
    if country is not None and (not isinstance(country, str) or country not in {c.value for c in Country}):
        raise ConfigError("invalid country")
    ids = search.get("company_ids") or []
    if not isinstance(ids, list) or any(isinstance(x, bool) or not isinstance(x, int) or x < 1 for x in ids):
        raise ConfigError("invalid company_ids")
    flags = [search.get("easy_apply_only", False), search.get("detect_easy_apply", True)]
    if not all(isinstance(flag, bool) for flag in flags):
        raise ConfigError("invalid boolean setting")
    return SearchSettings(tuple(k.strip() for k in keywords), tuple(x.strip() for x in locations) or (None,),
                          integer(search.get("distance"), "distance", 0, nullable=True),
                          integer(search.get("results_wanted", 25), "results_wanted", 1, 200),
                          integer(search.get("hours_old", 24), "hours_old", 1, nullable=True),
                          *flags, tuple(ids), country,
                          max(15, integer(monitoring.get("interval_minutes", 60), "interval_minutes", 0)),
                          integer(monitoring.get("dedupe_republished_days", 30), "dedupe_republished_days", 0), site_name)


def build_queries(settings: SearchSettings, easy_apply: bool, fetch_description: bool) -> list[dict]:
    queries = []
    for keyword in settings.keywords:
        for location in settings.locations:
            query = dict(site_name=settings.site_name, search_term=keyword, location=location, distance=settings.distance,
                         results_wanted=settings.results_wanted, hours_old=settings.hours_old,
                         fetch_description=fetch_description, description_format="markdown", verbose=0)
            if easy_apply:
                query["easy_apply"] = True
            if settings.company_ids:
                query["linkedin_company_ids"] = list(settings.company_ids)
            if settings.country:
                query["country_indeed"] = settings.country
            queries.append(query)
    return queries


def _clean(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (ValueError, TypeError):
        pass
    if isinstance(value, str):
        return value.strip() or None
    return value


def normalize_url(url) -> str:
    url = _clean(url)
    if not url:
        return ""
    parts = urlsplit(str(url))
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


def detect_workplace(title, location, description):
    text = " ".join(str(x or "") for x in (title, location, description)).lower()
    if re.search(r"híbrido|hibrido|hybrid", text):
        return "hybrid"
    if re.search(r"remot[oa]|remote|home[ -]office|work from home|anywhere", text):
        return "remote"
    return None


_BRAZILIAN_STATES = frozenset("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())
_US_LOCATION = re.compile(r"^(.+,\s*)([A-Z]{2}),\s*USA$")


def fix_brazilian_location(location, brazil_search):
    """JobSpy reads any "City, XX" as a US state; on a Brazilian search a UF code means Brazil."""
    match = _US_LOCATION.match(location or "")
    if brazil_search and match and match.group(2) in _BRAZILIAN_STATES:
        return f"{match.group(1)}{match.group(2)}, Brazil"
    return location


def _is_brazil_search(settings, location):
    names = {str(x or "").strip().casefold() for x in (settings.country, location)}
    return bool(names & {"brazil", "brasil"})


def normalize_row(row: dict, now: datetime, id_prefix="li-", brazil_search=False) -> dict | None:
    external = _clean(row.get("id"))
    title = _clean(row.get("title"))
    url = normalize_url(row.get("job_url"))
    if not external or not title or not url:
        return None
    external = str(external).removeprefix(id_prefix)
    if not external:
        return None
    def string(key):
        value = _clean(row.get(key))
        return str(value) if value is not None else None
    def amount(key):
        value = _clean(row.get(key))
        try:
            number = float(value)
            return number if math.isfinite(number) else None
        except (ValueError, TypeError):
            return None
    published = _clean(row.get("date_posted"))
    try:
        if isinstance(published, datetime):
            published = published.date().isoformat()
        elif isinstance(published, date):
            published = published.isoformat()
        elif published:
            published = date.fromisoformat(str(published)).isoformat()
    except ValueError:
        published = None
    emails = string("emails") or ""
    description, location = string("description"), fix_brazilian_location(string("location"), brazil_search)
    return {"id": id_prefix + external, "external_id": external, "source": {"li-": "linkedin", "in-": "indeed", "gd-": "glassdoor"}.get(id_prefix), "title": str(title),
            "company": string("company"), "location": location, "description": description,
            "workplace_type": "remote" if _clean(row.get("is_remote")) is True else detect_workplace(title, location, description), "employment_type": string("job_type"),
            "seniority": string("job_level"), "salary_min": amount("min_amount"), "salary_max": amount("max_amount"),
            "salary_estimated": string("salary_source") == "estimated", "currency": string("currency"), "salary_interval": string("interval"), "published_at": published,
            "discovered_at": now.isoformat(), "job_url": url, "application_url": None, "easy_apply": None,
            "emails": [x.strip() for x in emails.split(",") if x.strip()], "job_url_direct": string("job_url_direct"), "company_url": string("company_url"),
            "job_function": string("job_function"), "company_industry": string("company_industry")}


@dataclass
class SearchResult:
    jobs: list[dict]
    invalid: int
    duplicates_in_batch: int
    errors: list[str]
    blocked: bool
    queries: int
    duration_s: float


_RETRY_DELAYS = (15, 30)
_MAX_SLEEP_SECONDS = 60  # total per search, so the single bot loop never stalls long


def search(settings: SearchSettings, scrape=None, sleep=time.sleep) -> SearchResult:
    scrape = scrape or jobspy.scrape_jobs
    started = time.monotonic()
    result = SearchResult([], 0, 0, [], False, 0, 0.0)
    seen, easy_ids = set(), set()
    id_prefix = {"linkedin": "li-", "indeed": "in-", "glassdoor": "gd-"}[settings.site_name]
    passes = [(settings.easy_apply_only, True)]
    if settings.detect_easy_apply and not settings.easy_apply_only:
        passes.append((True, False))
    slept = 0
    for easy, descriptions in passes:
        if result.blocked:
            break
        for query in build_queries(settings, easy, descriptions):
            result.queries += 1
            frame = None
            for attempt in range(3):
                try:
                    frame = scrape(**query)
                    errors = frame.attrs.get("errors") or {}
                    if errors:
                        raise RuntimeError(str(errors))
                    break
                except Exception as exc:
                    message = str(exc)
                    frame = None
                    if any(x in message.lower() for x in ("403", "429", "blocked")):
                        # Blocked: stop the whole search now; retrying only extends the block.
                        result.blocked = True
                        result.errors.append(message)
                        break
                    delay = _RETRY_DELAYS[attempt] if attempt < len(_RETRY_DELAYS) else None
                    if "location" in message.lower() and "not found" in message.lower():
                        result.errors.append(message)  # a wrong location never fixes itself: no retry
                        break
                    if isinstance(exc, ValueError) or delay is None or slept + delay > _MAX_SLEEP_SECONDS:
                        result.errors.append(message)
                        break
                    slept += delay
                    sleep(delay)
            if result.blocked:
                break
            if frame is None:
                continue
            records = frame.to_dict("records")
            log.info("Search term=%s location=%s rows=%d", query["search_term"], query["location"], len(records))
            for row in records:
                if not descriptions:
                    value = _clean(row.get("id"))
                    if value:
                        easy_ids.add(id_prefix + str(value).removeprefix(id_prefix))
                    continue
                job = normalize_row(row, datetime.now(timezone.utc), id_prefix, _is_brazil_search(settings, query["location"]))
                if job is None:
                    result.invalid += 1
                elif job["id"] in seen:
                    result.duplicates_in_batch += 1
                else:
                    seen.add(job["id"])
                    if easy:
                        job["easy_apply"] = True
                    result.jobs.append(job)
    for job in result.jobs:
        if job["id"] in easy_ids:
            job["easy_apply"] = True
    result.duration_s = time.monotonic() - started
    return result


_PRIVATE_SUFFIXES = (".local", ".internal", ".localdomain", ".localhost", ".lan", ".home", ".corp")
_NUMERIC_LABEL = re.compile(r"^(0x[0-9a-f]*|[0-9]+)$")


def _resolve_addresses(host: str) -> list[str]:
    """Resolve a host to IP strings (separate function so tests can replace it)."""
    return [info[4][0] for info in socket.getaddrinfo(host, None)]


def _global_ip(text: str) -> bool:
    try:
        address = ipaddress.ip_address(text.split("%")[0])
    except ValueError:
        return False
    if getattr(address, "ipv4_mapped", None):
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


def _public_host(host: str) -> bool:
    """True for a public DNS name; false for localhost, dotless names, non-public or inet_aton-style IPs."""
    host = host.strip("[]").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith(_PRIVATE_SUFFIXES):
        return False
    try:
        ipaddress.ip_address(host)
        return _global_ip(host)
    except ValueError:
        pass
    if "." not in host:
        return False
    labels = host.split(".")
    # 127.1, 10.1, 0x7f.0.0.1, 2130706433: legacy numeric forms that resolvers map to IPv4.
    if _NUMERIC_LABEL.match(labels[-1]) or all(_NUMERIC_LABEL.match(label) for label in labels):
        return False
    try:
        addresses = _resolve_addresses(host)
    except Exception:
        return False
    return bool(addresses) and all(_global_ip(address) for address in addresses)


def fetch_application_url(job_url, http_get=requests.get) -> tuple[str | None, str | None]:
    """Read LinkedIn's public applyUrl; JobSpy 1.5 does not provide a direct URL."""
    try:
        response = http_get(job_url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        element = BeautifulSoup(response.text, "html.parser").find("code", id="applyUrl")
        if element is None:
            return None, None
        link = element.get_text().strip()
        if not link:
            link = "".join(str(x) for x in element.contents).strip(" -\n")
        link = link.strip().strip("\"'").strip()
        url = parse_qs(urlsplit(link).query).get("url", [None])[0]
        if url:
            url = url.strip().strip("\"'").strip()
            parsed = urlsplit(url)
            host = (parsed.hostname or "").lower()
            if parsed.scheme not in ("http", "https") or not host or host == "linkedin.com" or host.endswith(".linkedin.com"):
                return None, "Invalid external application URL"
            if not _public_host(host):
                log.warning("Rejected non-public application host: %s", host)
                return None, "Application URL host is not a public address"
        return url, None
    except Exception as exc:
        return None, str(exc)
