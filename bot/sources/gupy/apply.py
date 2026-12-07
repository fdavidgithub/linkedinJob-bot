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
CAPTCHA_ERROR = 'CAPTCHA na Gupy'
NOT_ADVANCING = 'A Gupy não avançou de passo'
UNKNOWN_STEP = 'Passo desconhecido na Gupy'
LOGGED_IN = '/candidates/applications/'
SESSION_URLS = ('/candidates/signin', '/candidates/auth', '/login')
POLL_MS = 500
POLL_ATTEMPTS = 30  # ~15 s: the SSO and each step transition take a few seconds
STEP_ATTEMPTS = 10  # ~5 s: after a screen change, wait for a known step before giving up
# Visible headings and buttons identify the current screen (the URL does not change between steps).
SCREEN = "() => [...document.querySelectorAll('h1,h2,h3,button')].filter(e => e.getClientRects().length > 0).map(e => e.innerText.trim()).join('|')"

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
        saved_value = saved.get(normalize_label(question['label']))
        # Optional and sensitive questions never reach the AI; optional ones never reach Telegram.
        restricted = not question.get('required') or texts.is_sensitive(question['label'])
        if restricted:
            value = saved_value
        elif classification == 'salary_expectation':
            value = apply_form._salary_value(question, job, salaries) or saved_value
        else:
            value = saved_value or facts.get(classification)
        if value and question.get('options') and value not in question['options']:
            value = None
        if value:
            values[question['qid']] = value
        elif not restricted and classification != 'salary_expectation':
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


def _wait_for_session(page):
    """The apply URL goes through /candidates/auth (SSO) and takes a few seconds to settle."""
    for _ in range(POLL_ATTEMPTS):
        if LOGGED_IN in page.url or '/candidates/signin' in page.url or '/login' in page.url or apply_form.has_captcha(page):
            return
        page.wait_for_timeout(POLL_MS)


def _blocker(page):
    if any(part in page.url for part in SESSION_URLS) or apply_form.has_password_field(page):
        return apply_form.Outcome('blocked', SESSION_ERROR)
    if apply_form.has_captcha(page):
        return apply_form.Outcome('blocked', CAPTCHA_ERROR)
    return None


def _screen(page):
    """The visible screen text, or None while the page is navigating (the context may be destroyed)."""
    try:
        return page.evaluate(SCREEN)
    except Exception:
        return None


def _step(page):
    """Name of the current step, or None when the screen is not a known one."""
    if _visible(page, CONTINUE):
        return 'welcome'
    if page.locator('h1').count() and page.get_by_role('heading', name='Dados adicionais', exact=True).count():
        return 'additional_data'
    if _visible(page, ANSWER_NOW):
        return 'answer_now'
    if page.locator(QUESTION_SELECTOR).count() and not _visible(page, PERSONALIZE) and not page.locator(PRESENTATION).count():
        return 'questions'
    if _visible(page, PERSONALIZE):
        return 'personalize'
    if page.locator(PRESENTATION).count():
        return 'presentation'
    return None


def _known_step(page):
    try:
        return _step(page) is not None or _blocker(page) is not None
    except Exception:
        return False  # the page is still navigating


def _advance(page, button):
    """Click and wait for the screen to change and settle on a known step; False when Gupy stayed on the same step."""
    before = _screen(page)
    button.click(timeout=5000)
    for _ in range(POLL_ATTEMPTS):
        current = _screen(page)
        if current is not None and current != before:
            for _ in range(STEP_ATTEMPTS):
                if _known_step(page):
                    break
                page.wait_for_timeout(POLL_MS)
            return True
        page.wait_for_timeout(POLL_MS)
    return False


def run_application(browser, item, facts, answers, ai, salaries, on_submit, dry_run=False):
    context = None
    submitting = False
    filled = []
    ai_calls = []

    def ai_once(questions):
        # The question AI runs at most once per execution, even if a screen repeats.
        if ai_calls:
            return {}
        ai_calls.append(True)
        return ai(questions)

    def advance(button):
        return _advance(page, button)

    try:
        context = browser.new_context(storage_state=client.GUPY_AUTH_PATH)
        page = context.new_page()
        page.goto(item['application_url'], timeout=45000, wait_until='domcontentloaded')
        _wait_for_session(page)
        for _ in range(8):
            blocked = _blocker(page)
            if blocked:
                return blocked
            button = _visible(page, CONTINUE)
            if button:
                pass
            elif page.locator('h1').count() and page.get_by_role('heading', name='Dados adicionais', exact=True).count():
                for name in RADIO_GROUPS:
                    if not page.locator(f'input[name="{name}"]:checked').count():
                        page.locator(f'input[name="{name}"][value="no"]').check()
                button = _visible(page, SAVE)
                if not button:
                    return apply_form.Outcome('blocked', UNKNOWN_STEP)
            elif _visible(page, ANSWER_NOW):
                button = _visible(page, ANSWER_NOW)
            elif page.locator(QUESTION_SELECTOR).count() and not _visible(page, PERSONALIZE) and not page.locator(PRESENTATION).count():
                questions = page.evaluate(EXTRACT_QUESTIONS)
                new_filled, missing = _fill_questions(page, questions, facts, answers, ai_once, salaries, item.get('job') or {})
                filled.extend(new_filled)
                if missing:
                    return apply_form.Outcome('needs_answers', questions=missing, filled=filled)
                if dry_run:
                    return apply_form.Outcome('submitted_unconfirmed', 'Simulation only', filled=filled)
                button = _visible(page, SAVE)
                if not button:
                    return apply_form.Outcome('blocked', UNKNOWN_STEP)
            elif _visible(page, PERSONALIZE):
                button = _visible(page, PERSONALIZE)
            elif page.locator(PRESENTATION).count():
                if item.get('cover_letter') is not None:
                    page.locator(PRESENTATION).fill(item['cover_letter'])
                    filled.append({'label': 'Texto de apresentação', 'value': item['cover_letter']})
                if dry_run:
                    return apply_form.Outcome('submitted_unconfirmed', 'Simulation only', filled=filled)
                button = _visible(page, FINISH)
                if not button or page.get_by_role('heading', name=SUCCESS, exact=True).count():
                    return apply_form.Outcome('blocked', UNKNOWN_STEP)
                on_submit()
                submitting = True
                button.click(timeout=5000)
                try:
                    page.get_by_role('heading', name=SUCCESS, exact=True).wait_for(timeout=15000)
                except Exception:
                    return apply_form.Outcome('submitted_unconfirmed', filled=filled)
                return apply_form.Outcome('applied', filled=filled)
            else:
                return apply_form.Outcome('blocked', UNKNOWN_STEP)
            if not advance(button):
                return apply_form.Outcome('blocked', NOT_ADVANCING)
        return apply_form.Outcome('blocked', UNKNOWN_STEP)
    except Exception:
        return apply_form.Outcome('submitted_unconfirmed' if submitting else 'blocked', 'Erro no formulário da Gupy', filled=filled)
    finally:
        if context:
            context.close()
