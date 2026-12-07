"""Runs the real EXTRACT_QUESTIONS JavaScript on the saved Gupy form in a local headless Chromium.

No network: the fixture is loaded with page.set_content. The tests are skipped (not failed)
when Chromium is not installed in the environment.
"""
from pathlib import Path

import pytest

from bot.sources.gupy import apply

FIXTURE = Path(__file__).parent / "fixtures" / "gupy_apply_questions.html"
EMPTY = Path(__file__).parent / "fixtures" / "gupy_apply_questions_empty.html"
NAMED = Path(__file__).parent / "fixtures" / "gupy_apply_questions_named_answered.html"


@pytest.fixture(scope="module")
def chromium_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    playwright = sync_api.sync_playwright().start()
    try:
        try:
            browser = playwright.chromium.launch(headless=True)
        except Exception as exc:
            pytest.skip(f"Chromium is not available for the Playwright in this environment: {str(exc).splitlines()[0]}")
        try:
            yield browser.new_page()
        finally:
            browser.close()
    finally:
        playwright.stop()


def _extract(page, html):
    page.set_content(html)
    return page.evaluate(apply.EXTRACT_QUESTIONS)


def test_extracts_statement_required_and_radio_options(chromium_page):
    questions = _extract(chromium_page, FIXTURE.read_text())
    assert [q["label"] for q in questions] == ["Qual sua área de atuação?", "Para qual área gostaria de se candidatar?"]
    text, radio = questions
    assert text["type"] == "text" and text["required"] is True and text["options"] == []
    assert text["name"].startswith("additional-question-textarea-")
    assert radio["type"] == "radio" and radio["required"] is True
    assert radio["options"] == ["People e Culture", "Tecnologia", "Comercial", "Negócios", "Relacionamento", "Comunicação/Marketing", "Administrativo"]
    assert radio["name"] == "additional-question-input-20719883"
    assert "*" not in text["label"] + radio["label"] and not text["label"][0].isdigit()


def test_disabled_fields_are_ignored(chromium_page):
    html = FIXTURE.read_text().replace("<textarea ", "<textarea disabled ").replace('type="radio"', 'type="radio" disabled')
    assert _extract(chromium_page, html) == []


def test_only_disabled_question_is_skipped(chromium_page):
    html = FIXTURE.read_text().replace("<textarea ", "<textarea disabled ")
    assert [q["type"] for q in _extract(chromium_page, html)] == ["radio"]


def _count(page, html):
    page.set_content(html)
    return page.evaluate(apply.COUNT_QUESTIONS)


def test_count_distinguishes_empty_from_all_disabled(chromium_page):
    assert _count(chromium_page, EMPTY.read_text()) == 0
    assert _count(chromium_page, FIXTURE.read_text()) == 2
    assert _count(chromium_page, FIXTURE.read_text().replace("<textarea ", "<textarea disabled ").replace('type="radio"', 'type="radio" disabled')) == 2


def test_answered_named_question_is_counted_but_not_extracted(chromium_page):
    html = NAMED.read_text()
    assert _extract(chromium_page, html) == []
    assert _count(chromium_page, html) == 1


def test_enabled_named_question_is_extracted_by_structure(chromium_page):
    html = NAMED.read_text().replace(' disabled=""', "")
    html = html.replace("5000 (ficticio)", "")
    (question,) = _extract(chromium_page, html)
    assert question["label"] == "Qual sua pretensão salarial?"
    assert question["required"] is True and question["type"] == "text" and question["options"] == []
    assert question["name"] == "Qual sua pretensão salarial?"
    chromium_page.locator(f'[{apply.QUESTION_ATTR}="{question["qid"]}"]').fill("7000")
    assert chromium_page.input_value("textarea") == "7000"


def test_header_menu_and_cookie_banner_are_not_questions(chromium_page):
    html = NAMED.read_text().replace(' disabled=""', "")
    assert len(_extract(chromium_page, html)) == 1
