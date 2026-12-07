"""Read a LinkedIn data export as a trusted source of profile facts."""
import copy
import csv
import io
import os
import unicodedata
import zipfile
from pathlib import Path

from bot.logger_setup import get_logger

log = get_logger(__name__)


class ProfileError(Exception):
    pass


_NON_LATIN_SCRIPTS = frozenset((
    "CYRILLIC", "GREEK", "ARABIC", "HEBREW", "CJK", "HIRAGANA", "KATAKANA", "HANGUL", "THAI", "DEVANAGARI", "ARMENIAN",
    "GEORGIAN", "BENGALI", "TAMIL", "TELUGU", "GUJARATI", "GURMUKHI", "KANNADA", "MALAYALAM", "SINHALA", "LAO", "TIBETAN",
    "MYANMAR", "KHMER", "MONGOLIAN", "ETHIOPIC", "SYRIAC", "THAANA", "BOPOMOFO", "COPTIC",
))


def _has_non_latin(text) -> bool:
    """True when a letter belongs to a real non-Latin script (not "º", "µ", fullwidth Latin or modifier letters)."""
    for char in str(text or ""):
        if char.isalpha():
            words = unicodedata.name(char, "").split(" ", 1)
            if words[0] in _NON_LATIN_SCRIPTS:
                return True
    return False


_CACHE = {}
_ROOT = Path(__file__).resolve().parent.parent


def load_profile(config: dict) -> dict:
    settings = config.get("profile") or {}
    raw_path = settings.get("linkedin_export")
    if not raw_path:
        raise ProfileError("LinkedIn export path is missing")
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = _ROOT / path
    if not path.exists():
        raise ProfileError("LinkedIn export does not exist")
    if path.is_dir():
        signature = tuple(sorted((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in path.iterdir() if p.is_file() and p.suffix.casefold() == ".csv"))
    else:
        stat = path.stat()
        signature = (stat.st_mtime_ns, stat.st_size)
    cache_key = (str(path.resolve()), signature, repr(settings.get("contact")), settings.get("linkedin_url"))
    if cache_key in _CACHE:
        return copy.deepcopy(_CACHE[cache_key])
    try:
        if path.is_dir():
            files = {p.name.casefold(): p.read_bytes() for p in path.iterdir() if p.is_file() and p.suffix.casefold() == ".csv"}
        else:
            with zipfile.ZipFile(path) as archive:
                files = {Path(n).name.casefold(): archive.read(n) for n in archive.namelist() if n.casefold().endswith(".csv")}
    except (OSError, zipfile.BadZipFile) as exc:
        raise ProfileError("Cannot read LinkedIn export") from exc
    non_latin = {}  # (file, column) -> 1-based data rows
    def rows(filename, header, required=False):
        data = files.get(filename.casefold())
        if data is None:
            if required:
                raise ProfileError(f"Missing required export file: {filename}")
            return []
        lines = data.decode("utf-8-sig").splitlines()
        for i, line in enumerate(lines):
            if header.casefold() in line.casefold():
                parsed = list(csv.DictReader(io.StringIO("\n".join(lines[i:]))))
                for number, row in enumerate(parsed, 1):
                    for column, value in row.items():
                        if _has_non_latin(value):
                            non_latin.setdefault((filename, column), []).append(number)
                return parsed
        if required:
            raise ProfileError(f"Missing CSV header: {filename}")
        return []
    def get(row, key):
        return (row.get(key) or "").strip()
    person_rows = rows("Profile.csv", "First Name", True)
    position_rows = rows("Positions.csv", "Company Name", True)
    person = person_rows[0] if person_rows else {}
    profile = {"name": " ".join(filter(None, (get(person, "First Name"), get(person, "Last Name")))),
               "headline": get(person, "Headline"), "summary": get(person, "Summary"), "location": get(person, "Geo Location")}
    def mapped(data, mapping):
        return [{target: get(row, key) for target, key in mapping.items()} for row in data]
    profile["positions"] = mapped(position_rows, {"company": "Company Name", "title": "Title", "description": "Description", "location": "Location", "start": "Started On", "end": "Finished On"})
    profile["education"] = mapped(rows("Education.csv", "School Name"), {"school": "School Name", "start": "Start Date", "end": "End Date", "degree": "Degree Name", "notes": "Notes"})
    profile["skills"] = [get(row, "Name") for row in rows("Skills.csv", "Name") if get(row, "Name")]
    profile["languages"] = mapped(rows("Languages.csv", "Name"), {"name": "Name", "proficiency": "Proficiency"})
    profile["certifications"] = mapped(rows("Certifications.csv", "Name"), {"name": "Name", "authority": "Authority", "start": "Started On", "url": "Url"})
    profile["projects"] = mapped(rows("Projects.csv", "Title"), {"title": "Title", "description": "Description", "start": "Started On", "end": "Finished On"})
    emails = rows("Email Addresses.csv", "Email Address")
    primary = next((e for e in emails if get(e, "Primary").lower() in ("yes", "true")), emails[0] if emails else {})
    phones = rows("PhoneNumbers.csv", "Number") or rows("Phone Numbers.csv", "Number")
    profile["contact"] = {"email": get(primary, "Email Address"), "phone": get(phones[0], "Number") if phones else "", "city": profile["location"], "website": get(person, "Websites"), "linkedin": settings.get("linkedin_url") or ""}
    profile["contact"].update(settings.get("contact") or {})
    for (filename, column), numbers in non_latin.items():
        log.warning("Profile export has non-Latin text in %s %s (rows %s): fix it on LinkedIn and export again",
                    filename, column, ", ".join(map(str, numbers)))
    _CACHE.clear()
    _CACHE[cache_key] = copy.deepcopy(profile)
    return profile


def profile_text(profile: dict) -> str:
    parts = [profile.get("name", ""), profile.get("headline", ""), profile.get("summary", ""), "Skills: " + ", ".join(profile.get("skills") or [])]
    for i, position in enumerate(profile.get("positions") or []):
        parts.append(f"{i}: {position.get('title', '')} — {position.get('company', '')}: {position.get('description', '')}")
    for key in ("education", "languages", "certifications", "projects"):
        parts.append(f"{key}: {profile.get(key, [])}")
    return "\n".join(parts)


def parse_money(raw) -> float | None:
    import re
    if raw is None or not isinstance(raw, str):
        return None
    value = raw.strip()
    if not value or not re.fullmatch(r"(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,2})?", value):
        return None
    try:
        return float(value.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def salary_expectations(env=os.environ) -> dict:
    return {"clt": parse_money(env.get("SALARY_EXPECTATION_CLT")), "pj": parse_money(env.get("SALARY_EXPECTATION_PJ"))}


def format_brl(value) -> str:
    return "R$ " + f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
