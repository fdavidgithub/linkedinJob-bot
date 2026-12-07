"""Conservative application flow for the observed Gupy screens."""
from urllib.parse import urlsplit

from bot.logger_setup import get_logger
from bot.sources.gupy import client, texts
from bot.sources.linkedin import apply_form
from bot.sources.jobboard.answers import normalize_label

log = get_logger(__name__)

CONTINUE = 'Continuar'
SAVE = 'Salvar e continuar'
ANSWER_NOW = 'Responder agora'
PERSONALIZE = 'Personalizar candidatura'
FINISH = 'Finalizar candidatura'
SUCCESS = 'Candidatura finalizada!'
PRESENTATION = '#personalization-step-text-area'
RADIO_GROUPS = ('radioGroupIsIndicatedTitle', 'radioGroupIsCompanyEmployeeTitle')
QUESTION_ATTR = 'data-jmb-q'  # marks each extracted field so filling never depends on its name or id
SESSION_ERROR = 'Sessão da Gupy expirada ou login exigido'
CAPTCHA_ERROR = 'CAPTCHA na Gupy'
NOT_ADVANCING = 'A Gupy não avançou de passo'
UNKNOWN_STEP = 'Passo desconhecido na Gupy'
QUESTIONS_TITLE = 'Perguntas criadas pela empresa'
QUESTIONS_NOT_LOADED = 'Perguntas da empresa não carregaram na Gupy'
LOGGED_IN = '/candidates/applications/'
SESSION_URLS = ('/candidates/signin', '/candidates/auth', '/login')
POLL_MS = 500
POLL_ATTEMPTS = 30  # ~15 s: the SSO and each step transition take a few seconds
QUESTIONS_ATTEMPTS = 20  # ~10 s: the company questions may load after the screen title
STEP_ATTEMPTS = 10  # ~5 s: after a screen change, wait for a known step before giving up
FIRST_STEP_ATTEMPTS = 30  # ~15 s: the SPA renders the first step a few seconds after the SSO URL
# Visible headings and buttons identify the current screen (the URL does not change between steps).
SCREEN = "() => [...document.querySelectorAll('h1,h2,h3,button')].filter(e => e.getClientRects().length > 0).map(e => e.innerText.trim()).join('|')"

# The questions are found by the screen structure, not by field names: the markup varies per company
# (name="additional-question-..." at one, name = the question text at another). Inside <main>, a question
# starts at an element whose own text begins with "N. " and owns the fields that follow, up to the next one.
SCAN_QUESTIONS = r'''
 const scan = (mark) => {
  const root = document.querySelector('main') || document.body;
  const clean = text => text.replace(/^\s*\d+\.\s*/, '').replace(/\s*\*\s*$/, '').replace(/\s+/g, ' ').trim();
  const typeOf = el => el.tagName === 'TEXTAREA' ? 'text' : el.tagName === 'SELECT' ? 'select' : (el.type === 'number' ? 'number' : el.type === 'radio' ? 'radio' : el.type === 'checkbox' ? 'checkbox' : 'text');
  const questions = [];
  let heading = null, groups = new Map();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
  for (let node = walker.currentNode; node; node = walker.nextNode()) {
   const tag = node.tagName;
   if (['TEXTAREA', 'SELECT', 'OPTION', 'SCRIPT', 'STYLE', 'BUTTON'].includes(tag)) {
    if (!heading || tag === 'OPTION' || tag === 'SCRIPT' || tag === 'STYLE' || tag === 'BUTTON') continue;
   } else if (tag !== 'INPUT') {
    const own = [...node.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('');
    if (/^\s*\d+\.\s/.test(own)) { heading = node.textContent; groups = new Map(); }
    continue;
   }
   if (!heading) continue;
   if (tag === 'INPUT' && !['text', 'number', 'email', 'tel', 'url', 'search', 'radio', 'checkbox', ''].includes(node.type)) continue;
   const type = typeOf(node);
   const grouped = type === 'radio' || type === 'checkbox';
   const key = grouped ? node.name : null;
   let question = grouped ? groups.get(key) : null;
   if (!question) {
    question = {qid: 'q' + questions.length, name: node.name || node.id || '', label: clean(heading), type, required: /\*\s*$/.test(heading.trim()), options: [], disabled: true, els: []};
    questions.push(question);
    if (grouped) groups.set(key, question);
   }
   if (node.getAttribute('aria-required') === 'true' || node.closest('[aria-required="true"]')) question.required = true;
   if (node.disabled) continue;
   question.disabled = false;
   question.els.push(node);
   if (grouped) question.options.push(node.closest('label')?.innerText.trim() || '');
   else if (type === 'select') question.options = [...node.options].filter(o => o.value).map(o => o.text.trim());
  }
  if (mark) for (const q of questions) q.els.forEach(el => el.setAttribute('data-jmb-q', q.qid));
  return questions.map(({els, ...q}) => q);
 };
'''
EXTRACT_QUESTIONS = '() => {' + SCAN_QUESTIONS + " return scan(true).filter(q => !q.disabled).map(({disabled, ...q}) => q); }"
COUNT_QUESTIONS = '() => {' + SCAN_QUESTIONS + ' return scan(false).length; }'  # enabled or disabled


def _visible(page, name):
    button = page.get_by_role('button', name=name, exact=True)
    return button.first if button.count() and button.first.is_visible() else None


def _question_count(page):
    """Question fields (enabled or disabled) in the company questions screen."""
    return page.evaluate(COUNT_QUESTIONS)


def _questions_screen(page):
    """The company questions form, or its title and save button while the fields have not loaded yet."""
    if _question_count(page):
        return not _visible(page, PERSONALIZE) and not page.locator(PRESENTATION).count()
    return bool(page.get_by_role('heading', name=QUESTIONS_TITLE).count() and _visible(page, SAVE))


def _wait_for_question_fields(page):
    """Fields (enabled or disabled) present in the page; waits up to ~10 s for them to load."""
    for attempt in range(QUESTIONS_ATTEMPTS):
        if _question_count(page):
            return True
        if attempt < QUESTIONS_ATTEMPTS - 1:
            page.wait_for_timeout(POLL_MS)
    return False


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
    log.info("Gupy questions: total=%d from_profile=%d sent_to_ai=%d", len(questions), len(values), len(unknown))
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
        field = page.locator(f'[{QUESTION_ATTR}="{question["qid"]}"]')
        if question.get('type') in ('radio', 'checkbox'):
            field.nth(question['options'].index(value)).check()
        elif question.get('type') == 'select':
            field.select_option(label=str(value))
        else:
            field.fill(str(value))
        fills.append({'label': question['label'], 'value': str(value)})
    skipped = sum(1 for question in questions if not question.get('required') and question['qid'] not in values)
    log.info("Gupy questions filled=%d to_telegram=%d skipped_optional=%d", len(fills), len(missing), skipped)
    return fills, missing


def _wait_for_session(page):
    """The apply URL goes through /candidates/auth (SSO) and takes a few seconds to settle."""
    for _ in range(POLL_ATTEMPTS):
        if LOGGED_IN in page.url:
            log.info("Gupy SSO finished: logged in")
            return
        if '/candidates/signin' in page.url or '/login' in page.url:
            log.info("Gupy SSO finished: session expired")
            return
        if apply_form.has_captcha(page):
            log.info("Gupy SSO finished: CAPTCHA")
            return
        page.wait_for_timeout(POLL_MS)
    log.info("Gupy SSO wait timed out")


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
    if _questions_screen(page):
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


def _wait_for_first_step(page):
    """After the SSO the URL is already the application's, but the SPA renders the first screen later."""
    for attempt in range(1, FIRST_STEP_ATTEMPTS + 1):
        if _known_step(page):
            log.info("Gupy first step rendered after %d attempt(s) (~%.1f s)", attempt, (attempt - 1) * POLL_MS / 1000)
            return True
        if attempt < FIRST_STEP_ATTEMPTS:
            page.wait_for_timeout(POLL_MS)
    log.info("Gupy first step wait timed out after %d attempt(s) (~%.1f s)", FIRST_STEP_ATTEMPTS, (FIRST_STEP_ATTEMPTS - 1) * POLL_MS / 1000)
    return False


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


def _safe_url(url):
    parts = urlsplit(str(url or ''))
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _blocked(reason):
    log.info("Gupy application blocked: %s", reason)
    return apply_form.Outcome('blocked', reason)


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

    job_info = item.get('job') or {}
    log.info("Gupy application start job=%s title=%s url=%s dry_run=%s", job_info.get('id'), job_info.get('title'), _safe_url(item.get('application_url')), dry_run)
    try:
        context = browser.new_context(storage_state=client.GUPY_AUTH_PATH)
        page = context.new_page()
        page.goto(item['application_url'], timeout=45000, wait_until='domcontentloaded')
        _wait_for_session(page)
        if LOGGED_IN in page.url:
            _wait_for_first_step(page)
        for _ in range(8):
            blocked = _blocker(page)
            if blocked:
                log.info("Gupy application blocked: %s", blocked.detail)
                return blocked
            button = _visible(page, CONTINUE)
            if button:
                log.info("Gupy step: welcome")
            elif page.locator('h1').count() and page.get_by_role('heading', name='Dados adicionais', exact=True).count():
                log.info("Gupy step: additional data")
                for name in RADIO_GROUPS:
                    if not page.locator(f'input[name="{name}"]:checked').count():
                        page.locator(f'input[name="{name}"][value="no"]').check()
                button = _visible(page, SAVE)
                if not button:
                    return _blocked(UNKNOWN_STEP)
            elif _visible(page, ANSWER_NOW):
                log.info("Gupy step: questions intro")
                button = _visible(page, ANSWER_NOW)
            elif _questions_screen(page):
                log.info("Gupy step: questions")
                if not _wait_for_question_fields(page):
                    # Never save an empty form: the answers cannot be edited afterwards.
                    return _blocked(QUESTIONS_NOT_LOADED)
                questions = page.evaluate(EXTRACT_QUESTIONS)
                if not questions:
                    log.info("Gupy questions: all fields are disabled (already answered); saving and continuing")
                new_filled, missing = _fill_questions(page, questions, facts, answers, ai_once, salaries, item.get('job') or {})
                filled.extend(new_filled)
                if missing:
                    log.info("Gupy application needs answers: %d question(s) sent to Telegram", len(missing))
                    return apply_form.Outcome('needs_answers', questions=missing, filled=filled)
                if dry_run and questions:
                    log.info("Gupy dry run: stopping before saving the questions (%d enabled field(s) would be recorded)", len(questions))
                    return apply_form.Outcome('submitted_unconfirmed', 'Simulation only', filled=filled)
                if dry_run:
                    log.info("Gupy dry run: all company questions are disabled, nothing new would be saved; saving and continuing to the personalization")
                button = _visible(page, SAVE)
                if not button:
                    return _blocked(UNKNOWN_STEP)
            elif _visible(page, PERSONALIZE):
                log.info("Gupy step: personalize modal")
                button = _visible(page, PERSONALIZE)
            elif page.locator(PRESENTATION).count():
                log.info("Gupy step: personalization")
                if item.get('cover_letter') is not None:
                    log.info("Gupy personalization filled chars=%d", len(item['cover_letter']))
                    page.locator(PRESENTATION).fill(item['cover_letter'])
                    filled.append({'label': 'Texto de apresentação', 'value': item['cover_letter']})
                if dry_run:
                    log.info("Gupy dry run: stopping before finishing the application")
                    return apply_form.Outcome('submitted_unconfirmed', 'Simulation only', filled=filled)
                button = _visible(page, FINISH)
                if not button or page.get_by_role('heading', name=SUCCESS, exact=True).count():
                    return _blocked(UNKNOWN_STEP)
                log.info("Gupy clicking finish")
                on_submit()
                submitting = True
                button.click(timeout=5000)
                try:
                    page.get_by_role('heading', name=SUCCESS, exact=True).wait_for(timeout=15000)
                except Exception:
                    log.info("Gupy application submitted_unconfirmed: success heading not found")
                    return apply_form.Outcome('submitted_unconfirmed', filled=filled)
                log.info("Gupy application succeeded")
                return apply_form.Outcome('applied', filled=filled)
            else:
                return _blocked(UNKNOWN_STEP)
            if not advance(button):
                return _blocked(NOT_ADVANCING)
        return _blocked(UNKNOWN_STEP)
    except Exception as exc:
        log.warning("Gupy application error (%s): %s", type(exc).__name__, 'submitted_unconfirmed' if submitting else 'blocked')
        return apply_form.Outcome('submitted_unconfirmed' if submitting else 'blocked', 'Erro no formulário da Gupy', filled=filled)
    finally:
        if context:
            context.close()
