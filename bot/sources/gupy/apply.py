"""Conservative application flow for the observed Gupy screens."""
import re

from bot.sources.gupy import client, texts
from bot.sources.linkedin import apply_form
from bot.sources.jobboard.answers import normalize_label

CONTINUE = 'Continuar'
SAVE = 'Salvar e continuar'
ANSWER_NOW = 'Responder agora'
PERSONALIZE = 'Personalizar candidatura'
FINISH = 'Finalizar candidatura'
SUCCESS = 'Candidatura finalizada!'
PRESENTATION = '#personalization-step-text-area'
RADIO_GROUPS = ('radioGroupIsIndicatedTitle', 'radioGroupIsCompanyEmployeeTitle')
QUESTION_SELECTOR = 'textarea[name^="additional-question-textarea-"], input[name^="additional-question-input-"]'
SESSION_ERROR = 'Sessão da Gupy expirada ou login exigido'

# The label is the question heading, not the first option's label.
EXTRACT_QUESTIONS = r'''() => {
 const result = [];
 for (const el of document.querySelectorAll('textarea[name^="additional-question-textarea-"]')) {
  if (el.disabled) continue;
  const label = document.querySelector(`label[for="${el.id}"]`)?.innerText || '';
  result.push({qid: el.name, name: el.name, label: label.replace(/^\s*\d+\.\s*/, '').replace(/\s*\*\s*$/, '').trim(), type:'text', required:/\*\s*$/.test(label) || el.getAttribute('aria-required') === 'true', options:[]});
 }
 for (const group of document.querySelectorAll('fieldset[name^="additional-question-input-"]')) {
  const inputs = [...group.querySelectorAll('input[type="radio"]')].filter(e => !e.disabled);
  if (!inputs.length) continue;
  const label = group.querySelector(':scope > label')?.innerText || '';
  const options = inputs.map(e => e.closest('label')?.innerText.trim() || '');
  result.push({qid:inputs[0].name, name:inputs[0].name, label:label.replace(/^\s*\d+\.\s*/, '').replace(/\s*\*\s*$/, '').trim(), type:'radio', required:/\*\s*$/.test(label), options});
 }
 return result;
}'''


def _visible(page, name):
    button = page.get_by_role('button', name=name, exact=True)
    return button.first if button.count() and button.first.is_visible() else None


def _fill_questions(page, questions, facts, saved, ai, salaries, job):
    fills, missing, unknown = [], [], []
    values = {}
    for question in questions:
        classification = apply_form.classify_field(question)
        if classification == 'salary_expectation':
            value = apply_form._salary_value(question, job, salaries) or saved.get(normalize_label(question['label']))
        else:
            value = saved.get(normalize_label(question['label'])) or facts.get(classification)
        if value and question.get('options') and value not in question['options']:
            value = None
        if value:
            values[question['qid']] = value
        elif classification != 'salary_expectation':
            unknown.append(question)
    generated = ai(unknown) if unknown else {}
    for question in questions:
        value = values.get(question['qid'])
        if not value and question in unknown:
            value = generated.get(question['qid'])
        if value and question.get('options') and value not in question['options']:
            value = None
        if not value:
            if question.get('required'):
                missing.append({**question, 'message_id': None, 'answer': None})
            continue
        name = question['name']
        if question.get('type') == 'radio':
            # The option's label wraps its input in the captured form.
            page.locator(f'fieldset[name="{name}"]').get_by_label(value, exact=True).check()
        else:
            page.locator(f'textarea[name="{name}"]').fill(str(value))
        fills.append({'label': question['label'], 'value': str(value)})
    return fills, missing


def run_application(browser, item, facts, answers, ai, salaries, on_submit, dry_run=False):
    context = None
    submitting = False
    filled = []
    try:
        context = browser.new_context(storage_state=client.GUPY_AUTH_PATH)
        page = context.new_page()
        page.goto(item['application_url'], timeout=45000, wait_until='domcontentloaded')
        page.wait_for_timeout(5000)
        for _ in range(8):
            if '/candidates/auth' in page.url or '/login' in page.url or apply_form.detect_blockers(page):
                return apply_form.Outcome('blocked', SESSION_ERROR)
            button = _visible(page, CONTINUE)
            if button:
                button.click(timeout=5000)
            elif page.locator('h1').count() and page.get_by_role('heading', name='Dados adicionais', exact=True).count():
                for name in RADIO_GROUPS:
                    if not page.locator(f'input[name="{name}"]:checked').count():
                        page.locator(f'input[name="{name}"][value="no"]').check()
                button = _visible(page, SAVE)
                if not button:
                    return apply_form.Outcome('blocked', 'Passo desconhecido na Gupy')
                button.click(timeout=5000)
            elif _visible(page, ANSWER_NOW):
                _visible(page, ANSWER_NOW).click(timeout=5000)
            elif page.locator(QUESTION_SELECTOR).count() and not _visible(page, PERSONALIZE) and not page.locator(PRESENTATION).count():
                questions = page.evaluate(EXTRACT_QUESTIONS)
                new_filled, missing = _fill_questions(page, questions, facts, answers, ai, salaries, item.get('job') or {})
                filled.extend(new_filled)
                if missing:
                    return apply_form.Outcome('needs_answers', questions=missing, filled=filled)
                if dry_run:
                    return apply_form.Outcome('submitted_unconfirmed', 'Simulation only', filled=filled)
                button = _visible(page, SAVE)
                if not button:
                    return apply_form.Outcome('blocked', 'Passo desconhecido na Gupy')
                button.click(timeout=5000)
            elif _visible(page, PERSONALIZE):
                _visible(page, PERSONALIZE).click(timeout=5000)
            elif page.locator(PRESENTATION).count():
                if item.get('cover_letter') is not None:
                    page.locator(PRESENTATION).fill(item['cover_letter'])
                    filled.append({'label': 'Texto de apresentação', 'value': item['cover_letter']})
                if dry_run:
                    return apply_form.Outcome('submitted_unconfirmed', 'Simulation only', filled=filled)
                button = _visible(page, FINISH)
                if not button or page.get_by_role('heading', name=SUCCESS, exact=True).count():
                    return apply_form.Outcome('blocked', 'Passo desconhecido na Gupy')
                on_submit()
                submitting = True
                button.click(timeout=5000)
                page.wait_for_timeout(2000)
                return apply_form.Outcome('applied' if page.get_by_role('heading', name=SUCCESS, exact=True).count() else 'submitted_unconfirmed', filled=filled)
            else:
                return apply_form.Outcome('blocked', 'Passo desconhecido na Gupy')
            page.wait_for_timeout(500)
        return apply_form.Outcome('blocked', 'Passo desconhecido na Gupy')
    except Exception:
        return apply_form.Outcome('submitted_unconfirmed' if submitting else 'blocked', 'Erro no formulário da Gupy', filled=filled)
    finally:
        if context:
            context.close()
