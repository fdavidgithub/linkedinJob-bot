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
    assert not resume.build_resume(job, profile, {})["tailored"]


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
