import pytest

from bot.profile import format_brl, parse_money, salary_expectations
from bot.sources.linkedin import apply_form, views


@pytest.mark.parametrize("raw,expected", [("15000", 15000), ("15.000", 15000), ("15000,00", 15000), ("", None), ("abc", None), ("-1", None)])
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


def test_salary_format_and_environment():
    assert format_brl(15000) == "R$ 15.000,00"
    assert salary_expectations({"SALARY_EXPECTATION_CLT": "15.000", "SALARY_EXPECTATION_PJ": "20000"}) == {"clt": 15000, "pj": 20000}


def test_regime_and_salary_form():
    assert apply_form.contract_regime({"description": "Vaga CLT"}, "Pretensão PJ") == "pj"
    assert apply_form.contract_regime({"employment_type": "contract"}, "Expected salary") == "pj"
    fields = [{"idx": 0, "label": "Pretensão salarial", "type": "text", "required": True}]
    fills, questions, _ = apply_form.plan(fields, {}, {}, job={}, salaries={"clt": 15000, "pj": 20000})
    assert "CLT: R$ 15.000,00" in fills[0]["value"] and "PJ: R$ 20.000,00" in fills[0]["value"] and not questions
    fields[0]["type"] = "number"
    assert apply_form.plan(fields, {}, {}, job={}, salaries={"clt": 15000, "pj": 20000})[1]


def test_salary_select_and_missing_salary():
    fields = [{"idx": 0, "label": "Pretensão salarial CLT", "type": "select", "required": True, "options": ["R$ 10.000 - R$ 15.999", "R$ 16.000 - R$ 20.000"]}]
    fills, questions, _ = apply_form.plan(fields, {}, {}, job={}, salaries={"clt": 15000, "pj": None})
    assert fills[0]["value"] == fields[0]["options"][0] and not questions
    assert apply_form.plan(fields, {}, {}, job={}, salaries={"clt": None, "pj": None})[1]


def test_view_shows_matching_salary(monkeypatch):
    monkeypatch.setenv("SALARY_EXPECTATION_CLT", "15000")
    job = {"id": "li-1", "salary_min": 10000, "currency": "BRL", "employment_type": "CLT"}
    assert "Sua pretensão (CLT): R$ 15.000,00" in views.approval_text(job, None)


def test_salary_prompt_is_not_in_resume(monkeypatch, tmp_path):
    from docx import Document
    from bot import ai_writer, resume
    prompts = []
    monkeypatch.setenv("SALARY_EXPECTATION_CLT", "15000")
    def provider(prompt, model, **kwargs):
        prompts.append(prompt)
        return '{"score": 70, "summary": "ok", "strengths": [], "gaps": []}'
    monkeypatch.setitem(ai_writer._PROVIDERS, "fake", (provider, "model"))
    ai_writer.evaluate_job({"description": "Role"}, "Ada", {"ai": {"provider": "fake"}})
    assert "R$ 15.000,00" in prompts[0].split("<job_posting>")[0]
    monkeypatch.setattr(resume, "RESUMES_DIR", str(tmp_path))
    profile = {"name": "Ada", "positions": [], "skills": [], "contact": {}}
    result = resume.build_resume({"id": "li-1"}, profile, {}, tailor=False)
    assert "15.000" not in " ".join(p.text for p in Document(result["path"]).paragraphs)


def test_regime_explicit_words_beat_generic_contract_in_description():
    assert apply_form.contract_regime({"title": "Dev", "description": "Vaga CLT. Read the contract terms."}, "") == "clt"
    assert apply_form.contract_regime({"description": "See contract terms"}, "") is None
    assert apply_form.contract_regime({"employment_type": "contract"}, "") == "pj"
    assert apply_form.contract_regime({"description": "Contratação PJ (pessoa jurídica)"}, "") == "pj"
    assert apply_form.contract_regime({"description": "Aceitamos CLT ou PJ"}, "") is None
    assert apply_form.contract_regime({"description": "carteira assinada"}, "") == "clt"
