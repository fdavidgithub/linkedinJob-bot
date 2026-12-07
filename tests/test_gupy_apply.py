from pathlib import Path
from bs4 import BeautifulSoup
from bot.sources.gupy import apply


class Locator:
    def __init__(self, page, selector, role=None, exact=True):
        self.page, self.selector, self.role, self.exact = page, selector, role, exact

    @property
    def first(self):
        return self

    def count(self):
        if self.role:
            tag = 'h1' if self.role == 'heading' else 'button'
            texts = [b.get_text(strip=True) for b in self.page.soup.select(tag)]
            return len([t for t in texts if (t == self.selector if self.exact else self.selector.lower() in t.lower())])
        return len(self.page.soup.select(self.selector.replace(':visible', '')))

    def is_visible(self):
        return bool(self.count())

    def fill(self, value):
        self.page.filled.append((self.selector, value))

    def check(self):
        self.page.filled.append((self.selector, 'checked'))

    def nth(self, index):
        return Locator(self.page, f'{self.selector}[{index}]')

    def select_option(self, **kwargs):
        self.page.filled.append((self.selector, kwargs))

    def get_by_label(self, label, **kwargs):
        return Locator(self.page, self.selector + ':' + label)

    def click(self, **kwargs):
        self.page.clicks.append(self.selector)
        if self.selector == 'Finalizar candidatura' and self.page.fail_submit:
            raise RuntimeError('click failed')
        if not self.page.stuck:
            self.page.index += 1

    def wait_for(self, **kwargs):
        if not self.count():
            raise TimeoutError('not found')


class Page:
    def __init__(self, stages):
        self.stages, self.index, self.clicks, self.filled = stages, 0, [], []
        self.fail_submit = False
        self.stuck = False
        self.extra = ''
        self.url_steps = []
        self.waits = 0
        self.url = 'https://company.gupy.io/candidates/applications/1/steps/1/curriculum'

    @property
    def soup(self):
        html = Path('tests/fixtures/gupy_apply_' + self.stages[self.index] + '.html').read_text()
        return BeautifulSoup(html + self.extra, 'html.parser')

    def goto(self, *args, **kwargs):
        pass

    def locator(self, selector):
        return Locator(self, selector)

    def get_by_role(self, role, name, **kwargs):
        return Locator(self, name, role, kwargs.get('exact', False))

    def evaluate(self, script):
        if script == apply.SCREEN:
            return '|'.join(tag.get_text(strip=True) for tag in self.soup.select('h1,h2,h3,button'))
        if script == apply.COUNT_QUESTIONS:
            return len(self.soup.select('main textarea, main input, main select'))
        return self.questions if hasattr(self, 'questions') else []

    def wait_for_timeout(self, *args):
        self.waits += 1
        if self.url_steps:
            self.url = self.url_steps.pop(0)


class Context:
    def __init__(self, page):
        self.page, self.closed = page, False
    def new_page(self):
        return self.page
    def close(self):
        self.closed = True


class Browser:
    def __init__(self, page):
        self.context, self.storage = Context(page), None
    def new_context(self, **kwargs):
        self.storage = kwargs.get('storage_state')
        return self.context


def run(page, *, dry_run=False, cover='Hello', answers=None, ai=None):
    browser = Browser(page)
    submitted = []
    result = apply.run_application(browser, {'application_url': 'https://company.gupy.io/apply', 'cover_letter': cover, 'job': {}}, {}, answers or {}, ai or (lambda questions: {}), {}, lambda: submitted.append(len(page.clicks)), dry_run=dry_run)
    assert browser.context.closed
    return result, submitted


def test_complete_application_calls_submit_before_click():
    page = Page(['welcome', 'additional_data', 'personalize_modal', 'personalization', 'finished'])
    result, submitted = run(page)
    assert result.status == 'applied'
    assert submitted == [len(page.clicks) - 1]
    assert ('#personalization-step-text-area', 'Hello') in page.filled


def test_no_cover_letter_does_not_modify_textarea():
    page = Page(['personalize_modal', 'personalization', 'finished'])
    result, _ = run(page, cover=None)
    assert result.status == 'applied'
    assert not page.filled


def test_submit_failure_is_unconfirmed():
    page = Page(['personalize_modal', 'personalization'])
    page.fail_submit = True
    result, submitted = run(page)
    assert submitted and result.status == 'submitted_unconfirmed'


def test_missing_answer_stops_before_saving():
    page = Page(['questions'])
    page.questions = [{'qid': 'q1', 'name': 'additional-question-textarea-1', 'label': 'Why?', 'type': 'text', 'required': True, 'options': []}]
    result, submitted = run(page)
    assert result.status == 'needs_answers' and result.questions[0]['label'] == 'Why?'
    assert not page.clicks and not submitted


def test_dry_run_does_not_save_company_answers():
    page = Page(['questions'])
    page.questions = [{'qid': 'q1', 'name': 'additional-question-textarea-1', 'label': 'Why?', 'type': 'text', 'required': True, 'options': []}]
    result, submitted = run(page, dry_run=True, answers={'why': 'Python'})
    assert result.status == 'submitted_unconfirmed' and result.filled
    assert not page.clicks and not submitted


def test_salary_never_sent_to_ai():
    page = Page(['questions'])
    page.questions = [{'qid': 'q1', 'name': 'additional-question-textarea-1', 'label': 'Pretensão salarial', 'type': 'text', 'required': True, 'options': []}]
    calls = []
    result, _ = run(page, ai=lambda questions: calls.append(questions) or {})
    assert result.status == 'needs_answers'
    assert calls == []


def test_login_is_blocked():
    page = Page(['welcome'])
    page.url = 'https://company.gupy.io/candidates/auth'
    result, submitted = run(page)
    assert result.status == 'blocked' and 'Sessão' in result.detail
    assert not submitted


def test_signin_redirect_is_session_error():
    page = Page(['welcome'])
    page.url = 'https://company.gupy.io/candidates/signin'
    result, submitted = run(page)
    assert result.status == 'blocked' and result.detail == apply.SESSION_ERROR
    assert not page.clicks and not submitted


def test_password_field_is_session_error():
    page = Page(['welcome'])
    page.extra = '<input type="password">'
    result, _ = run(page)
    assert result.status == 'blocked' and result.detail == apply.SESSION_ERROR
    assert not page.clicks


def test_slow_sso_that_ends_logged_in_continues():
    page = Page(['personalize_modal', 'personalization', 'finished'])
    page.url = 'https://company.gupy.io/candidates/auth'
    page.url_steps = ['https://company.gupy.io/candidates/auth'] * 6 + ['https://company.gupy.io/candidates/applications/1/steps/1/curriculum']
    result, _ = run(page)
    assert result.status == 'applied'
    assert page.waits >= 6


def test_sso_that_never_finishes_is_session_error():
    page = Page(['welcome'])
    page.url = 'https://company.gupy.io/candidates/auth'
    result, _ = run(page)
    assert result.detail == apply.SESSION_ERROR
    assert page.waits <= 40


def test_captcha_is_not_a_session_error():
    page = Page(['welcome'])
    page.extra = '<iframe src="https://www.google.com/recaptcha/api2/anchor"></iframe>'
    result, _ = run(page)
    assert result.status == 'blocked' and result.detail == apply.CAPTCHA_ERROR == 'CAPTCHA na Gupy'
    assert not page.clicks


def test_unknown_step_is_blocked():
    page = Page(['finished'])
    result, submitted = run(page)
    assert result.status == 'blocked' and 'Passo desconhecido' in result.detail
    assert not submitted


def test_complete_sequence_with_saved_and_generated_answers():
    page = Page(['welcome', 'additional_data', 'questions_intro', 'questions', 'personalize_modal', 'personalization', 'finished'])
    page.questions = [
        {'qid': 'one', 'name': 'additional-question-textarea-1', 'label': 'Area?', 'type': 'text', 'required': True, 'options': []},
        {'qid': 'two', 'name': 'additional-question-input-2', 'label': 'Team?', 'type': 'radio', 'required': True, 'options': ['Technology', 'Sales']},
    ]
    result, submitted = run(page, answers={'area': 'Python'}, ai=lambda questions: {'two': 'Technology'})
    assert result.status == 'applied' and submitted
    assert [entry['value'] for entry in result.filled] == ['Python', 'Technology', 'Hello']
    assert page.clicks == ['Continuar', 'Salvar e continuar', 'Responder agora', 'Salvar e continuar', 'Personalizar candidatura', 'Finalizar candidatura']


def test_screen_that_does_not_change_is_blocked_without_repeating_the_ai():
    page = Page(['questions'])
    page.stuck = True
    page.questions = [{'qid': 'q1', 'name': 'additional-question-textarea-1', 'label': 'Area?', 'type': 'text', 'required': True, 'options': []}]
    calls = []
    result, submitted = run(page, ai=lambda questions: calls.append(questions) or {'q1': 'Python'})
    assert result.status == 'blocked' and result.detail == apply.NOT_ADVANCING
    assert len(calls) == 1
    assert page.clicks == ['Salvar e continuar']
    assert not submitted


def test_stuck_welcome_screen_is_blocked():
    page = Page(['welcome'])
    page.stuck = True
    result, _ = run(page)
    assert result.status == 'blocked' and result.detail == apply.NOT_ADVANCING
    assert page.clicks == ['Continuar']
    assert page.waits >= 1


def test_ai_is_called_at_most_once_per_run():
    page = Page(['questions', 'questions', 'personalization', 'finished'])
    page.questions = [{'qid': 'q1', 'name': 'additional-question-textarea-1', 'label': 'Area?', 'type': 'text', 'required': True, 'options': []}]
    calls = []
    result, _ = run(page, ai=lambda questions: calls.append(questions) or {'q1': 'Dados'})
    assert len(calls) == 1


def test_missing_success_heading_is_unconfirmed():
    page = Page(['personalization', 'personalization'])
    result, submitted = run(page)
    assert result.status == 'submitted_unconfirmed' and submitted


def _question(label, required=True, qid='q1', options=()):
    return {'qid': qid, 'name': 'additional-question-textarea-1', 'label': label, 'type': 'text', 'required': required, 'options': list(options)}


def test_optional_question_is_not_sent_to_ai_nor_telegram():
    page = Page(['questions', 'personalize_modal'])
    page.questions = [_question('Algo mais a dizer?', required=False)]
    calls = []
    result, _ = run(page, dry_run=True, ai=lambda questions: calls.append(questions) or {'q1': 'x'})
    assert result.status == 'submitted_unconfirmed' and not result.questions
    assert calls == [] and result.filled == []


def test_optional_question_uses_saved_answer():
    page = Page(['questions'])
    page.questions = [_question('Algo mais a dizer?', required=False)]
    result, _ = run(page, dry_run=True, answers={'algo mais a dizer': 'Nada'})
    assert [entry['value'] for entry in result.filled] == ['Nada']


def test_sensitive_question_goes_to_telegram_and_never_to_ai():
    page = Page(['questions'])
    page.questions = [_question('Você é pessoa com deficiência (PcD)?'), _question('Qual sua área?', qid='q2')]
    calls = []
    result, _ = run(page, ai=lambda questions: calls.append(questions) or {'q2': 'Dados'})
    assert result.status == 'needs_answers'
    assert [q['qid'] for q in result.questions] == ['q1']
    assert [[q['qid'] for q in call] for call in calls] == [['q2']]


def test_sensitive_question_reuses_saved_answer():
    page = Page(['questions'])
    page.questions = [_question('Qual a sua religião?')]
    calls = []
    result, _ = run(page, dry_run=True, answers={'qual a sua religiao': 'Prefiro não informar'}, ai=lambda questions: calls.append(questions) or {})
    assert result.status == 'submitted_unconfirmed' and not result.questions
    assert calls == [] and [entry['value'] for entry in result.filled] == ['Prefiro não informar']


class TransitionPage(Page):
    """After the click the page shows a screen with no known step, then the next one."""
    def __init__(self, stages, settle_after, raise_once=False):
        super().__init__(stages)
        self.settle_after, self.raise_once, self.ticks = settle_after, raise_once, 0

    def evaluate(self, script):
        if script == apply.SCREEN and self.raise_once and self.stages[self.index] == 'loading':
            self.raise_once = False
            raise RuntimeError('Execution context was destroyed')
        return super().evaluate(script)

    def wait_for_timeout(self, *args):
        super().wait_for_timeout(*args)
        if self.stages[self.index] == 'loading':
            self.ticks += 1
            if self.ticks >= self.settle_after:
                self.index += 1


def test_unknown_intermediate_screen_waits_for_the_next_step():
    page = TransitionPage(['welcome', 'loading', 'personalize_modal', 'personalization', 'finished'], settle_after=3)
    result, _ = run(page)
    assert result.status == 'applied'


def test_screen_that_stays_unknown_is_blocked_as_unknown_step():
    page = TransitionPage(['welcome', 'loading', 'personalize_modal'], settle_after=10**6)
    result, _ = run(page)
    assert result.status == 'blocked' and result.detail == apply.UNKNOWN_STEP
    assert page.waits <= apply.STEP_ATTEMPTS + 2


def test_evaluate_error_during_navigation_is_retried():
    page = TransitionPage(['welcome', 'loading', 'personalize_modal', 'personalization', 'finished'], settle_after=1, raise_once=True)
    result, _ = run(page)
    assert result.status == 'applied'


def test_dry_run_logs_steps_without_content(caplog):
    import logging
    caplog.set_level(logging.INFO, logger='bot.sources.gupy.apply')
    page = Page(['personalize_modal', 'personalization'])
    browser = Browser(page)
    item = {'application_url': 'https://company.gupy.io/apply?token=SECRET', 'cover_letter': 'PRIVATE COVER LETTER', 'job': {'id': 'gp-9', 'title': 'Dev'}}
    result = apply.run_application(browser, item, {}, {}, lambda q: {}, {}, lambda: None, dry_run=True)
    assert result.status == 'submitted_unconfirmed'
    text = caplog.text
    for expected in ('gp-9', 'dry_run=True', 'https://company.gupy.io/apply ', 'logged in', 'personalize modal', 'personalization', 'chars=20', 'stopping before finishing'):
        assert expected in text
    assert 'SECRET' not in text and 'PRIVATE COVER LETTER' not in text


def test_question_logs_have_counts_but_no_answers(caplog):
    import logging
    caplog.set_level(logging.INFO, logger='bot.sources.gupy.apply')
    page = Page(['questions'])
    page.questions = [{'qid': 'q1', 'name': 'additional-question-textarea-1', 'label': 'Why?', 'type': 'text', 'required': True, 'options': []},
                      {'qid': 'q2', 'name': 'additional-question-textarea-2', 'label': 'Extra', 'type': 'text', 'required': False, 'options': []}]
    result, _ = run(page, dry_run=True, ai=lambda questions: {'q1': 'SECRET ANSWER'})
    assert result.status == 'submitted_unconfirmed'
    assert 'total=2' in caplog.text and 'sent_to_ai=1' in caplog.text and 'skipped_optional=1' in caplog.text
    assert 'stopping before saving' in caplog.text
    assert 'SECRET ANSWER' not in caplog.text


def test_blocked_and_error_are_logged(caplog):
    import logging
    caplog.set_level(logging.INFO, logger='bot.sources.gupy.apply')
    page = Page(['welcome'])
    page.url = 'https://company.gupy.io/candidates/signin'
    run(page)
    assert 'session expired' in caplog.text and apply.SESSION_ERROR in caplog.text


def test_empty_company_questions_block_without_saving():
    page = Page(['questions_empty'])
    result, submitted = run(page)
    assert result.status == 'blocked' and result.detail == apply.QUESTIONS_NOT_LOADED == 'Perguntas da empresa não carregaram na Gupy'
    assert not page.clicks and not submitted
    assert page.waits >= apply.QUESTIONS_ATTEMPTS - 1


def test_empty_company_questions_log_the_reason(caplog):
    import logging
    with caplog.at_level(logging.INFO):
        run(Page(['questions_empty']))
    assert any(apply.QUESTIONS_NOT_LOADED in r.getMessage() and r.levelno == logging.INFO for r in caplog.records)


def test_company_questions_that_load_late_are_used():
    class Late(Page):
        def wait_for_timeout(self, *args):
            super().wait_for_timeout(*args)
            self.index = 1
    page = Late(['questions_empty', 'questions'])
    page.questions = [{'qid': 'q1', 'name': 'additional-question-textarea-1', 'label': 'Why?', 'type': 'text', 'required': True, 'options': []}]
    result, _ = run(page)
    assert result.status == 'needs_answers' and not page.clicks


def test_all_disabled_company_questions_are_saved_and_the_flow_continues():
    page = Page(['questions', 'personalize_modal', 'personalization', 'finished'])
    page.questions = []  # fields exist in the page but are all disabled (already answered)
    result, _ = run(page)
    assert result.status == 'applied'
    assert page.clicks[0] == 'Salvar e continuar'


def test_dry_run_with_all_disabled_questions_reaches_personalization_and_never_finishes(caplog):
    caplog.set_level('INFO')
    page = Page(['questions', 'personalize_modal', 'personalization', 'finished'])
    page.questions = []
    result, submitted = run(page, dry_run=True)
    assert result.status == 'submitted_unconfirmed'
    assert page.clicks[0] == 'Salvar e continuar'
    assert 'Finalizar candidatura' not in page.clicks and not submitted
    assert any(f['label'] == 'Texto de apresentação' for f in result.filled)
    assert 'nothing new would be saved' in caplog.text and 'stopping before finishing' in caplog.text


def test_dry_run_with_an_enabled_question_still_stops_before_saving(caplog):
    caplog.set_level('INFO')
    page = Page(['questions'])
    page.questions = [{'qid': 'q1', 'name': 'x', 'label': 'Why?', 'type': 'text', 'required': True, 'options': []}]
    result, _ = run(page, dry_run=True, answers={'why': 'Python'})
    assert result.status == 'submitted_unconfirmed' and not page.clicks
    assert 'stopping before saving the questions' in caplog.text


def test_first_step_that_renders_late_after_sso_is_awaited():
    page = TransitionPage(['loading', 'welcome', 'personalize_modal', 'personalization', 'finished'], settle_after=4)
    result, _ = run(page)
    assert result.status == 'applied'
    assert 4 <= page.waits < apply.FIRST_STEP_ATTEMPTS


def test_first_step_that_never_renders_is_unknown_step_after_the_wait(caplog):
    page = TransitionPage(['loading'], settle_after=10**6)
    with caplog.at_level('INFO'):
        result, _ = run(page)
    assert result.status == 'blocked' and result.detail == apply.UNKNOWN_STEP
    assert apply.FIRST_STEP_ATTEMPTS - 1 <= page.waits <= apply.FIRST_STEP_ATTEMPTS + 2
    assert 'Gupy first step wait timed out' in caplog.text


def test_questions_are_filled_through_the_marker_attribute_not_the_name():
    page = Page(['questions'])
    page.questions = [_question('Algo?', qid='q0'), {**_question('Time?', qid='q1', options=['A', 'B']), 'type': 'radio'}]
    run(page, dry_run=True, answers={'algo': 'x', 'time': 'B'})
    assert page.filled == [('[data-jmb-q="q0"]', 'x'), ('[data-jmb-q="q1"][1]', 'checked')]


def test_softexpert_screen_with_only_answered_questions_is_saved_and_continues(caplog):
    caplog.set_level('INFO')
    page = Page(['questions_named_answered', 'personalize_modal', 'personalization', 'finished'])
    page.questions = []
    result, _ = run(page)
    assert result.status == 'applied'
    assert page.clicks[0] == 'Salvar e continuar'
    assert 'all fields are disabled' in caplog.text


def test_enabled_softexpert_salary_question_is_filled_by_the_salary_rule_without_ai():
    page = Page(['questions_named_answered'])
    page.questions = [{'qid': 'q0', 'name': 'Qual sua pretensão salarial?', 'label': 'Qual sua pretensão salarial?', 'type': 'text', 'required': True, 'options': []}]
    calls = []
    browser = Browser(page)
    item = {'application_url': 'https://company.gupy.io/apply', 'cover_letter': 'x', 'job': {'salary_min': 5000, 'salary_max': 7000}}
    result = apply.run_application(browser, item, {}, {}, lambda q: calls.append(q) or {}, {'clt': 6000, 'pj': 8000}, lambda: None, dry_run=True)
    assert calls == []
    assert result.status == 'submitted_unconfirmed'
    assert [entry['label'] for entry in result.filled] == ['Qual sua pretensão salarial?']
    assert page.filled and page.filled[0][0] == '[data-jmb-q="q0"]' and 'R$' in page.filled[0][1]
