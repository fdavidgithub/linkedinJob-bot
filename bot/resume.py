"""Generate a per-job DOCX from trusted profile facts."""
import json
import os
import re
import threading
from pathlib import Path

from docx import Document

from bot import ai_writer
from bot.profile import profile_text

RESUMES_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "linkedin", "resumes")
_LOCK = threading.RLock()
_NUMBERS = re.compile(r"\d+[\d.,]*%?")


_PT_WORDS = frozenset("a as ao aos da das de do dos e em para por que uma um com sua seu vaga equipe trabalho experiência desenvolvedor engenheiro remoto".split())
_EN_WORDS = frozenset("a an and are as at by for from in is of on our the to we with you your engineer developer development hiring experience team work".split())


def detect_job_language(job):
    """Choose a language from common words; ambiguous postings default to Portuguese."""
    text = " ".join(str(job.get(key) or "") for key in ("title", "description")).casefold()
    words = re.findall(r"[^\W\d_]+", text, re.UNICODE)
    pt = sum(word in _PT_WORDS for word in words)
    en = sum(word in _EN_WORDS for word in words)
    return "en" if en > pt else "pt"


def validate_tailoring(raw, profile):
    warnings = []
    clean = dict(raw)
    skills = {x.casefold(): x for x in profile.get("skills", [])}
    clean["skills"] = []
    for skill in raw.get("skills", []):
        if skill.casefold() in skills:
            clean["skills"].append(skills[skill.casefold()])
        else:
            warnings.append("Unknown skill removed")
    allowed_numbers = set(_NUMBERS.findall(profile_text(profile)))
    for field in ("headline", "summary"):
        if set(_NUMBERS.findall(raw.get(field, ""))) - allowed_numbers:
            clean[field] = profile.get(field, "")
            warnings.append(f"Unsupported number in {field}")
    positions, seen = [], set()
    original = profile.get("positions", [])
    for position in raw.get("positions", []):
        index = position.get("index")
        if type(index) is not int or index < 0 or index >= len(original) or index in seen:
            warnings.append("Invalid position removed")
            continue
        seen.add(index)
        allowed = set(_NUMBERS.findall(original[index].get("description") or ""))
        bullets = []
        for bullet in position.get("bullets", []):
            if set(_NUMBERS.findall(bullet)) - allowed:
                warnings.append("Unsupported number in bullet")
            else:
                bullets.append(bullet)
        positions.append({"index": index, "bullets": bullets})
    clean["positions"] = positions
    return clean, warnings


def render_docx(content, profile, path):
    document = Document()
    document.add_heading(profile.get("name", ""), 0)
    document.add_paragraph(content.get("headline") or profile.get("headline") or "")
    document.add_paragraph(" | ".join(str(x) for x in (profile.get("contact") or {}).values() if x))
    en = content.get("language") == "en"
    def section(pt, english):
        document.add_heading(english if en else pt, level=1)
    section("Resumo", "Summary")
    document.add_paragraph(content.get("summary") or profile.get("summary") or "")
    section("Habilidades", "Skills")
    document.add_paragraph(", ".join(content.get("skills") or []))
    section("Experiência", "Experience")
    by_index = {p["index"]: p["bullets"] for p in content.get("positions", [])}
    for index, item in enumerate(profile.get("positions", [])):
        document.add_paragraph(" — ".join(filter(None, [item.get("title"), item.get("company")])), style="Heading 2")
        document.add_paragraph(" | ".join(filter(None, [item.get("start"), item.get("end"), item.get("location")])))
        for bullet in by_index.get(index, []):
            document.add_paragraph(bullet, style="List Bullet")
    for key, pt, en_title in (("education", "Formação", "Education"), ("certifications", "Certificações", "Certifications"), ("languages", "Idiomas", "Languages")):
        if profile.get(key):
            section(pt, en_title)
            for item in profile[key]:
                document.add_paragraph(" — ".join(str(v) for v in item.values() if v) if isinstance(item, dict) else str(item))
    document.core_properties.comments = json.dumps({"tailored": content.get("_tailored", False), "warnings": content.get("_warnings", []), "language": content.get("language", "pt")})
    with _LOCK:
        temporary = str(path) + ".tmp"
        document.save(temporary)
        os.replace(temporary, path)


def build_resume(job, profile, config, tailor=True):
    with _LOCK:
        return _build_resume(job, profile, config, tailor)


def _build_resume(job, profile, config, tailor):
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(job["id"]))
    directory = Path(RESUMES_DIR) / safe_id
    directory.mkdir(parents=True, exist_ok=True)
    filename = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", f"{profile.get('name') or 'Resume'} - {job.get('company') or 'Company'}.docx")
    path = directory / filename
    if path.exists():
        try:
            metadata = json.loads(Document(str(path)).core_properties.comments)
            if not isinstance(metadata, dict):
                raise ValueError("invalid metadata")
        except Exception:
            metadata = None  # unreadable or corrupt cache: regenerate
        # An untailored cache is only reusable when tailoring is off.
        if metadata is not None and (metadata.get("tailored") or not tailor):
            return {"path": str(path), "filename": filename, "tailored": False, "warnings": [], "language": "pt", **metadata}
    raw = ai_writer.tailor_resume(job, profile_text(profile), config) if tailor else None
    if raw:
        content, warnings = validate_tailoring(raw, profile)
    else:
        content = {"language": detect_job_language(job), "headline": profile.get("headline", ""), "summary": profile.get("summary", ""), "skills": profile.get("skills", []), "positions": [{"index": i, "bullets": [p.get("description", "")] if p.get("description") else []} for i, p in enumerate(profile.get("positions", []))]}
        warnings = ["Tailoring unavailable"] if tailor else []
    content["_tailored"], content["_warnings"] = bool(raw), warnings
    render_docx(content, profile, str(path))
    return {"path": str(path), "filename": filename, "tailored": bool(raw), "warnings": warnings, "language": content.get("language", "pt")}
