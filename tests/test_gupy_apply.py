from pathlib import Path
from bs4 import BeautifulSoup
from bot.sources.gupy import apply


class Locator:
    def __init__(self, page, selector, role=None):
        self.page, self.selector, self.role = page, selector, role

    @property
    def first(self):
        return self

    def count(self):
        if self.role:
            tag = 'h1' if self.role == 'heading' else 'button'
            return len([b for b in self.page.soup.select(tag) if b.get_text(strip=True) == self.selector])
        return len(self.page.soup.select(self.selector.replace(':visible', '')))

    def is_visible(self):
        return bool(self.count())

    def fill(self, value):
        self.page.filled.append((self.selector, value))

    def check(self):
        self.page.filled.append((self.selector, 'checked'))

    def get_by_label(self, label, **kwargs):
        return Locator(self.page, self.selector + ':' + label)

    def click(self, **kwargs):
        self.page.clicks.append(self.selector)
        if self.selector == 'Finalizar candidatura' and self.page.fail_submit:
            raise RuntimeError('click failed')
        self.page.index += 1


class Page:
    def __init__(self, stages):
        self.stages, self.index, self.clicks, self.filled = stages, 0, [], []
        self.fail_submit = False
        self.url = 'https://company.gupy.io/candidates/applications/1/steps/1/curriculum'

    @property
    def soup(self):
        html = Path('tests/fixtures/gupy_apply_' + self.stages[self.index] + '.html').read_text()
        return BeautifulSoup(html, 'html.parser')

    def goto(self, *args, **kwargs):
        pass

    def locator(self, selector):
        return Locator(self, selector)

    def get_by_role(self, role, name, **kwargs):
        return Locator(self, name, role)

    def evaluate(self, script):
        return self.questions if hasattr(self, 'questions') else []

    def wait_for_timeout(self, *args):
        pass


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
