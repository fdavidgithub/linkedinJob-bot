import pytest
from docx import Document

from bot import resume


def test_resume_uses_only_profile_facts(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    profile = {"name": "Ada Lovelace", "headline": "Developer", "summary": "Engineer", "contact": {}, "positions": [{"title": "Engineer", "company": "Acme", "description": "Built 3 systems", "start": "2020", "end": "2024"}], "skills": ["Python"], "education": [], "certifications": [], "languages": []}
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *a: {"language": "en", "headline": "Developer", "summary": "Engineer", "skills": ["Python", "Invented"], "positions": [{"index": 0, "bullets": ["Built 3 systems", "Built 99 systems"]}]})
    result = resume.build_resume({"id": "li-1", "company": "Acme"}, profile, {})
    text = "\n".join(p.text for p in Document(result["path"]).paragraphs)
    assert "Ada Lovelace" in text and "Acme" in text and "Python" in text
    assert "Invented" not in text and "99" not in text


def test_reuse_keeps_fallback_status(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *args: None)
    profile = {"name": "Ada", "positions": [], "skills": [], "contact": {}}
    job = {"id": "li-3", "company": "Acme"}
    assert not resume.build_resume(job, profile, {})["tailored"]
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *args: (_ for _ in ()).throw(AssertionError("called twice")))
    assert not resume.build_resume(job, profile, {}, tailor=False)["tailored"]


def test_untailored_cache_is_regenerated_when_tailoring_is_enabled(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    profile = {"name": "Ada", "positions": [], "skills": ["Python"], "contact": {}}
    job = {"id": "li-4", "company": "Acme"}
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *args: None)
    assert not resume.build_resume(job, profile, {})["tailored"]
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *args: {"language": "en", "headline": "x", "summary": "y", "skills": ["Python"], "positions": []})
    assert resume.build_resume(job, profile, {})["tailored"]
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *args: (_ for _ in ()).throw(AssertionError("called twice")))
    assert resume.build_resume(job, profile, {})["tailored"]


def test_corrupt_cached_resume_is_regenerated(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *args: None)
    profile = {"name": "Ada", "positions": [], "skills": [], "contact": {}}
    job = {"id": "li-6", "company": "Acme"}
    first = resume.build_resume(job, profile, {}, tailor=False)
    open(first["path"], "wb").write(b"not a docx")
    again = resume.build_resume(job, profile, {}, tailor=False)
    assert again["path"] == first["path"]
    from docx import Document
    Document(again["path"])


def test_document_is_published_atomically(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    operations = []
    original = resume.os.replace
    def replace(src, dest):
        operations.append((str(src), str(dest)))
        return original(src, dest)
    monkeypatch.setattr(resume.os, "replace", replace)
    result = resume.build_resume({"id": "li-99"}, {"name": "Ada", "positions": [], "skills": [], "contact": {}}, {}, tailor=False)
    assert operations and operations[0][0].endswith(".tmp") and operations[0][1] == result["path"]


def test_base_resume_language_follows_job_without_ai(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    profile = {"name": "Ada", "positions": [], "skills": [], "contact": {}}
    cases = [
        ({"id": "li-en", "title": "Software engineer", "description": "We are looking for an engineer to work with our team and build software"}, False, "en", {"Summary", "Skills", "Experience"}),
        ({"id": "li-pt", "title": "Desenvolvedor de software", "description": "Estamos buscando uma pessoa para trabalhar com a equipe e desenvolver aplicações"}, True, "pt", {"Resumo", "Habilidades", "Experiência"}),
    ]
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *args: None)
    for job, tailor, language, expected in cases:
        result = resume.build_resume(job, profile, {}, tailor=tailor)
        headings = {p.text for p in Document(result["path"]).paragraphs}
        assert result["language"] == language
        assert expected <= headings


def test_base_resume_in_english_when_ai_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *args: None)
    profile = {"name": "Ada", "positions": [], "skills": [], "contact": {}}
    job = {"id": "li-en-fail", "title": "Engineer", "description": "We are looking for engineers to work with our team"}
    result = resume.build_resume(job, profile, {}, tailor=True)
    assert not result["tailored"] and result["language"] == "en"
    assert "Experience" in [p.text for p in Document(result["path"]).paragraphs]
    assert resume.detect_job_language({}) == "pt"


def test_tailoring_discards_invalid_indices_and_unsupported_numbers():
    profile = {"name": "Ada", "headline": "Engineer", "summary": "Software", "skills": ["Python"], "positions": [{"description": "Built 3 systems"}]}
    raw = {"language": "en", "headline": "10 years", "summary": "20 projects", "skills": ["python", "Rust"], "positions": [{"index": 0, "bullets": ["Built 3 systems", "Built 5 systems"]}, {"index": 0, "bullets": []}, {"index": 8, "bullets": []}]}
    clean, warnings = resume.validate_tailoring(raw, profile)
    assert clean["headline"] == "Engineer" and clean["summary"] == "Software"
    assert clean["skills"] == ["Python"] and clean["positions"] == [{"index": 0, "bullets": ["Built 3 systems"]}]
    assert len(warnings) == 6


def test_resume_filename_is_safe(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    profile = {"name": "Ada / Test", "positions": [], "skills": [], "contact": {}}
    result = resume.build_resume({"id": "li-5", "company": "Acme: test"}, profile, {}, tailor=False)
    assert "/" not in result["filename"] and ":" not in result["filename"]


def test_language_heuristic_uses_title_when_description_missing():
    assert resume.detect_job_language({"title": "Senior Backend Developer"}) == "en"
    assert resume.detect_job_language({"title": "Desenvolvedor de software"}) == "pt"


def _position_lines(tmp_path, monkeypatch, language, positions):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *a: {"language": language, "headline": "x", "summary": "y", "skills": [], "positions": []})
    profile = {"name": "Ada", "positions": [{"title": "T", "company": "C", **p} for p in positions], "skills": [], "contact": {}}
    result = resume.build_resume({"id": "li-d", "company": "Acme"}, profile, {})
    return [p.text for p in Document(result["path"]).paragraphs]


@pytest.mark.parametrize("language,start,end,location,expected", [
    ("pt", "Dec 2023", "", "Campinas, SP", "dez 2023 – atual | Campinas, SP"),
    ("en", "Dec 2023", "", "", "Dec 2023 – Present"),
    ("pt", "Jun 2022", "Dec 2023", "", "jun 2022 – dez 2023"),
    ("en", "Jun 2022", "Dec 2023", "Remote", "Jun 2022 – Dec 2023 | Remote"),
    ("pt", "2017", "2019", "", "2017 – 2019"),
    ("pt", "Primavera 2020", "Sometime", "", "Primavera 2020 – Sometime"),
    ("pt", "", "", "Campinas, SP", "Campinas, SP"),
])
def test_position_date_line(tmp_path, monkeypatch, language, start, end, location, expected):
    lines = _position_lines(tmp_path, monkeypatch, language, [{"start": start, "end": end, "location": location}])
    assert expected in lines
    assert "Dec 2023 |" not in lines


def test_education_dates_are_localized(tmp_path, monkeypatch):
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    monkeypatch.setattr(resume.ai_writer, "tailor_resume", lambda *a: {"language": "pt", "headline": "x", "summary": "y", "skills": [], "positions": []})
    profile = {"name": "Ada", "positions": [], "skills": [], "contact": {}, "education": [{"school": "USP", "start": "Feb 2010", "end": "Dec 2014", "degree": "BSc", "notes": ""}]}
    text = "\n".join(p.text for p in Document(resume.build_resume({"id": "li-e", "company": "A"}, profile, {})["path"]).paragraphs)
    assert "USP" in text and "fev 2010 – dez 2014" in text and "BSc" in text


@pytest.mark.parametrize("value,language,expected", [
    ("Marketing 2020", "pt", "Marketing 2020"), ("Mar 2020", "pt", "mar 2020"), ("March 2020", "pt", "mar 2020"),
    ("Sept 2020", "en", "Sep 2020"), ("sep. 2020", "pt", "set 2020"), ("Janeiro 2021", "en", "Jan 2021"),
    ("dez 2021", "en", "Dec 2021"), ("Decor 2020", "pt", "Decor 2020"), ("Mayor 2020", "en", "Mayor 2020"),
    ("2020", "pt", "2020"),
])
def test_format_date_accepts_only_exact_month_tokens(value, language, expected):
    assert resume.format_date(value, language) == expected


@pytest.mark.parametrize("end,language,expected", [
    ("Present", "pt", "jan 2020 – atual"), ("Atual", "en", "Jan 2020 – Present"),
    ("presente", "en", "Jan 2020 – Present"), ("Current", "pt", "jan 2020 – atual"),
])
def test_date_range_localizes_current_end(end, language, expected):
    assert resume.date_range("Jan 2020", end, language, open_end=False) == expected
