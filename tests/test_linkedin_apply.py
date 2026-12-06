import pytest

from bot.sources.linkedin import apply_form, answers


def test_plan_fills_known_and_asks_required_unknown():
    fields = [{"idx": 1, "label": "Email", "type": "email", "required": True}, {"idx": 2, "label": "Why this role?", "type": "text", "required": True}, {"idx": 3, "label": "Resume", "type": "file", "required": True}]
    fills, questions, blockers = apply_form.plan(fields, {"email": "ada@example.com", "resume": "/tmp/cv.docx"}, {})
    assert len(fills) == 2 and len(questions) == 1 and not blockers
    assert questions[0]["label"] == "Why this role?"


def test_plan_blocks_unknown_required_file():
    _, _, blockers = apply_form.plan([{"idx": 1, "label": "Portfolio", "type": "file", "required": True}], {}, {})
    assert blockers


def test_saved_answers_can_be_reused():
    answers.save_answer("Your notice period?", "30 days")
    assert answers.get_answers()[answers.normalize_label("Your notice period?")] == "30 days"


def test_detects_password_and_captcha():
    class Locator:
        def __init__(self, count): self.value = count
        def count(self): return self.value
    class Page:
        def locator(self, selector): return Locator(1 if "password" in selector else 0)
    assert apply_form.detect_blockers(Page())


def test_easy_apply_sends_resume_and_marks_manual(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import source, store
    job = {"id": "li-1", "title": "Dev", "company": "Acme", "job_url": "https://linkedin.com/jobs/1", "easy_apply": True}
    path = tmp_path / "resume.docx"
    path.write_bytes(b"resume")
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "positions": []})
    monkeypatch.setattr(source.resume, "build_resume", lambda *args, **kwargs: {"path": str(path), "filename": "resume.docx", "tailored": False})
    instance = source.LinkedInSource()
    instance._config = {}
    store.register(job, "pending_approval")
    entry = {"project_id": job["id"], "project": job, "proposal": {}}
    assert instance.deliver(entry)[0] is True
    assert entry["proposal"]["channel"] == "manual"
    assert store.get(job["id"])["status"] == "manual_pending"
    assert telegram.of("sendDocument") and "candidatura manual" in telegram.last("sendMessage")["text"].lower()


def test_tick_retries_after_answer(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import source, store
    job = {"id": "li-7", "title": "Dev", "job_url": "https://example.com"}
    store.register(job, "applying")
    path = tmp_path / "cv.docx"
    path.write_bytes(b"resume")
    answers.set_item("li-7", {"status": "queued", "rounds": 0, "resume_path": str(path), "application_url": "https://example.com", "questions": [], "job": job})
    instance = source.LinkedInSource()
    instance._browser = object()
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "contact": {}, "positions": []})
    outcomes = iter([apply_form.Outcome("needs_answers", questions=[{"qid": "1", "label": "Notice", "options": [], "answer": None}]), apply_form.Outcome("applied")])
    monkeypatch.setattr(apply_form, "run_application", lambda *a, **k: next(outcomes))
    instance.tick({})
    question = answers.get_item("li-7")["questions"][0]
    assert answers.get_item("li-7")["status"] == "waiting_answers"
    assert instance.handle_reply({"chat": {"id": 4242}, "text": "30 days", "reply_to_message": {"message_id": question["message_id"]}}, {})
    assert answers.get_item("li-7")["status"] == "ready"
    instance.tick({})
    assert store.get("li-7")["status"] == "applied"


def test_run_application_confirmation_and_dry_run(monkeypatch):
    class Locator:
        def __init__(self, text=""): self.text = text
        def count(self): return 0
        def inner_text(self): return self.text
    class Page:
        submitted = False
        def goto(self, *a, **k): pass
        def locator(self, selector): return Locator("thank you for applying" if selector == "body" and self.submitted else "")
        def get_by_role(self, *a, **k): return Locator()
        def wait_for_timeout(self, *a): pass
    class Context:
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    clicked = []
    monkeypatch.setattr(apply_form, "open_form", lambda page: [{"idx": 0, "type": "email", "label": "Email", "required": True}])
    monkeypatch.setattr(apply_form, "fill", lambda *args: None)
    def submit(page, form=None):
        page.submitted = True
        clicked.append(True)
        return True
    monkeypatch.setattr(apply_form, "submit", submit)
    assert apply_form.run_application(Browser(), "https://example.com", "/cv", {"email": "a@x"}, {}).status == "applied"
    clicked.clear()
    assert apply_form.run_application(Browser(), "https://example.com", "/cv", {"email": "a@x"}, {}, dry_run=True).status == "submitted_unconfirmed"
    assert not clicked


def test_external_redirect_to_linkedin_is_never_automated():
    class Page:
        url = "https://www.linkedin.com/jobs/view/123"
        def goto(self, *a, **k): pass
    class Context:
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    outcome = apply_form.run_application(Browser(), "https://external.example/apply", "/cv.docx", {}, {})
    assert outcome.status == "blocked"


def test_redirect_after_open_form_is_blocked_before_filling(monkeypatch):
    class Page:
        url = "https://external.example"
        def goto(self, *a, **k): pass
    page = Page()
    class Context:
        def new_page(self): return page
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    monkeypatch.setattr(apply_form, "detect_blockers", lambda p: None)
    def open_form(p):
        p.url = "https://www.linkedin.com/jobs/view/123"
        return [{"idx": 1, "label": "Email", "type": "email", "required": True}]
    monkeypatch.setattr(apply_form, "open_form", open_form)
    monkeypatch.setattr(apply_form, "fill", lambda *a: (_ for _ in ()).throw(AssertionError("unsafe fill")))
    outcome = apply_form.run_application(Browser(), "https://external.example", "/cv.docx", {"email": "a@b"}, {})
    assert outcome.status == "blocked"


def test_questions_from_options_are_saved_and_ready(monkeypatch):
    from bot.sources.linkedin.source import LinkedInSource
    from bot.sources.base import Callback
    answers.set_item("li-4", {"status": "waiting_answers", "questions": [{"qid": "3", "label": "Notice", "options": ["Now", "30 days"], "answer": None}]})
    source = LinkedInSource()
    monkeypatch.setattr(Callback, "answer", lambda *a: None)
    source._option(Callback(id="1", args=("li-4", "3", "1"), message={}, config={}))
    assert answers.get_item("li-4")["status"] == "ready"
    assert answers.get_answers()["notice"] == "30 days"


def test_manual_done_callback_marks_application(monkeypatch):
    from bot.sources.linkedin.source import LinkedInSource
    from bot.sources.linkedin import store
    from bot.sources.base import Callback
    store.register({"id": "li-8", "job_url": "https://x", "title": "Dev"}, "manual_pending")
    monkeypatch.setattr(Callback, "answer", lambda *a: None)
    LinkedInSource()._done(Callback(id="1", args=("li-8",), message={}, config={}))
    assert store.get("li-8")["status"] == "applied_manually"


def test_already_delivered_status_blocks_resending():
    from bot.sources.linkedin.source import LinkedInSource
    from bot.sources.linkedin import store
    store.register({"id": "li-8", "job_url": "https://x", "title": "Dev"}, "manual_pending")
    assert LinkedInSource().already_delivered({"project_id": "li-8"})


def test_no_confirmation_is_not_marked_applied(monkeypatch):
    class Locator:
        def count(self): return 0
        def inner_text(self): return "Review your submission"
    class Page:
        url = "https://external.example"
        def goto(self, *a, **k): pass
        def locator(self, selector): return Locator()
        def get_by_role(self, *a, **k): return Locator()
        def wait_for_timeout(self, *a): pass
    class Context:
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    monkeypatch.setattr(apply_form, "open_form", lambda page: [{"idx": 0, "type": "email", "label": "Email", "required": True}])
    monkeypatch.setattr(apply_form, "fill", lambda *args: None)
    monkeypatch.setattr(apply_form, "submit", lambda page, form=None: True)
    assert apply_form.run_application(Browser(), "https://external.example", "/cv", {"email": "a@x"}, {}).status == "submitted_unconfirmed"


def test_existing_thank_you_does_not_prove_submission(monkeypatch):
    class Locator:
        def count(self): return 0
        def inner_text(self): return "Thank you for your interest"
    class Page:
        url = "https://external.example"
        def goto(self, *a, **k): pass
        def locator(self, selector): return Locator()
        def get_by_role(self, *a, **k): return Locator()
        def wait_for_timeout(self, *a): pass
    class Context:
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    monkeypatch.setattr(apply_form, "open_form", lambda page: [{"idx": 0, "type": "email", "label": "Email", "required": True}])
    monkeypatch.setattr(apply_form, "fill", lambda *args: None)
    monkeypatch.setattr(apply_form, "submit", lambda page, form=None: True)
    assert apply_form.run_application(Browser(), "https://external.example", "/cv", {"email": "a@x"}, {}).status == "submitted_unconfirmed"


def test_manual_message_mentions_untailored_resume(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import source, store
    job = {"id": "li-15", "title": "Dev", "job_url": "https://linkedin.com/jobs/15", "easy_apply": True}
    path = tmp_path / "resume.docx"
    path.write_bytes(b"resume")
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "positions": []})
    monkeypatch.setattr(source.resume, "build_resume", lambda *a, **k: {"path": str(path), "filename": "resume.docx", "tailored": False})
    store.register(job, "pending_approval")
    assert source.LinkedInSource().deliver({"project_id": "li-15", "project": job, "proposal": {}})[0]
    assert "sem personalização" in telegram.last("sendMessage")["text"]


def test_field_rules_select_saved_answer_and_optional_unknown():
    fields = [{"idx": 1, "label": "First name", "type": "text", "required": True}, {"idx": 2, "label": "Availability", "type": "select", "required": True, "options": ["Now", "Later"]}, {"idx": 3, "label": "Other", "type": "text", "required": False}]
    fills, questions, blockers = apply_form.plan(fields, {"first_name": "Ada"}, {"availability": "Later"})
    assert [item["value"] for item in fills] == ["Ada", "Later"]
    assert not questions and not blockers
    fills, questions, blockers = apply_form.plan(fields, {"first_name": "Ada"}, {"availability": "Invalid"})
    assert questions[0]["options"] == ["Now", "Later"]


def test_captcha_blocks_before_form_is_filled(monkeypatch):
    class Locator:
        def count(self): return 1
    class Page:
        url = "https://external.example"
        def goto(self, *a, **k): pass
        def locator(self, selector): return Locator()
    class Context:
        closed = False
        def new_page(self): return Page()
        def close(self): self.closed = True
    context = Context()
    class Browser:
        def new_context(self): return context
    assert apply_form.run_application(Browser(), "https://external.example", "/cv", {}, {}).status == "blocked"
    assert context.closed


def test_needs_answers_when_required_field_unknown(monkeypatch):
    class Locator:
        def count(self): return 0
    class Page:
        url = "https://external.example"
        def goto(self, *a, **k): pass
        def locator(self, selector): return Locator()
    class Context:
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    monkeypatch.setattr(apply_form, "open_form", lambda p: [{"idx": 0, "label": "Availability", "required": True, "type": "text"}])
    outcome = apply_form.run_application(Browser(), "https://external.example", "/cv", {}, {})
    assert outcome.status == "needs_answers" and outcome.questions[0]["label"] == "Availability"


def test_delivery_channels(monkeypatch, tmp_path, telegram):
    from bot.sources.linkedin import source, store
    path = tmp_path / "cv.docx"
    path.write_bytes(b"resume")
    monkeypatch.setattr(source.profile, "load_profile", lambda config: {"name": "Ada", "positions": []})
    monkeypatch.setattr(source.resume, "build_resume", lambda *a, **k: {"path": str(path), "filename": path.name, "tailored": True})
    sent = []
    monkeypatch.setattr(source.email_sender, "send", lambda *a: (sent.append(a) or True, "sent"))
    instance = source.LinkedInSource()
    for job_id, url, settings, expected in [("li-manual", None, {}, "manual"), ("li-mail", None, {"apply_by_email": True}, "email"), ("li-auto", "https://company.example/form", {"auto_apply": True}, "queued")]:
        job = {"id": job_id, "title": "Dev", "job_url": "https://linkedin.com/jobs/1", "emails": ["a@example.com"]}
        store.register(job, "pending_approval")
        monkeypatch.setattr(source.client, "fetch_application_url", lambda *a, url=url: (url, None))
        instance._config = {"linkedin": {"application": settings}}
        entry = {"project_id": job_id, "project": job, "proposal": {}}
        assert instance.deliver(entry)[0]
        assert entry["proposal"]["channel"] == expected
        assert instance.delivered_outcome(entry) == {"manual": "manual", "email": "sent", "queued": "queued"}[expected]
    assert sent and answers.get_item("li-auto")["status"] == "queued"


def test_three_answer_rounds_then_manual(monkeypatch, tmp_path):
    from bot.sources.linkedin import source, store
    job = {"id": "li-round", "title": "Dev", "job_url": "https://linkedin.com/jobs/1"}
    path = tmp_path / "resume.docx"
    path.write_bytes(b"resume")
    store.register(job, "applying")
    answers.set_item(job["id"], {"status": "ready", "rounds": 3, "resume_path": str(path), "application_url": "https://company.example", "questions": [], "job": job})
    monkeypatch.setattr(source.profile, "load_profile", lambda *a: {"name": "Ada", "contact": {}, "positions": []})
    monkeypatch.setattr(apply_form, "run_application", lambda *a, **k: apply_form.Outcome("needs_answers", questions=[{"qid": "1", "label": "Extra", "options": [], "answer": None}]))
    instance = source.LinkedInSource()
    instance._browser = object()
    instance.tick({})
    assert store.get(job["id"])["status"] == "manual_pending"
    assert answers.get_item(job["id"])["status"] == "manual"


def test_field_classification_for_profile_facts():
    cases = {"First name": "first_name", "Last name": "last_name", "Full name": "full_name", "Email": "email", "Telefone": "phone", "LinkedIn": "linkedin", "Cidade": "city", "Website": "website", "Cargo atual": "current_title", "Empresa atual": "current_company"}
    for label, expected in cases.items():
        assert apply_form.classify_field({"label": label}) == expected


def test_password_blocks_application_before_filling(monkeypatch):
    class Locator:
        def __init__(self, selector): self.selector = selector
        def count(self): return int('password' in self.selector)
    class Page:
        url = "https://external.example"
        def goto(self, *a, **k): pass
        def locator(self, selector): return Locator(selector)
    class Context:
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    monkeypatch.setattr(apply_form, "fill", lambda *args: (_ for _ in ()).throw(AssertionError("filled")))
    assert apply_form.run_application(Browser(), "https://external.example", "/cv", {}, {}).status == "blocked"


def _browser_with_submit(monkeypatch, body_after, submit_raises=False):
    class Locator:
        def __init__(self, text=""): self.text = text
        def count(self): return 0
        def inner_text(self): return self.text
    class Page:
        url = "https://external.example"
        def goto(self, *a, **k): pass
        def locator(self, selector): return Locator(body_after if selector == "body" else "")
        def get_by_role(self, *a, **k): return Locator()
        def wait_for_timeout(self, *a):
            if submit_raises:
                raise RuntimeError("boom")  # error after the click returned
    class Context:
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    monkeypatch.setattr(apply_form, "open_form", lambda page: [{"idx": 0, "type": "email", "label": "Email", "required": True}])
    monkeypatch.setattr(apply_form, "fill", lambda *args: None)
    def submit(page, form=None):
        return True
    monkeypatch.setattr(apply_form, "submit", submit)
    return Browser()


def test_error_after_submit_click_is_unconfirmed_not_manual(monkeypatch):
    browser = _browser_with_submit(monkeypatch, "", submit_raises=True)
    called = []
    outcome = apply_form.run_application(browser, "https://external.example", "/cv", {"email": "a@x"}, {}, on_submit=lambda: called.append(1))
    assert called and outcome.status == "submitted_unconfirmed"


def test_error_before_submit_click_is_blocked(monkeypatch):
    browser = _browser_with_submit(monkeypatch, "")
    monkeypatch.setattr(apply_form, "fill", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert apply_form.run_application(browser, "https://external.example", "/cv", {"email": "a@x"}, {}).status == "blocked"


def _queued(tmp_path, job_id="li-q", status="queued"):
    from bot.sources.linkedin import store
    job = {"id": job_id, "title": "Dev", "company": "Acme", "job_url": "https://linkedin.com/jobs/1"}
    path = tmp_path / "cv.docx"
    path.write_bytes(b"resume")
    store.register(job, "applying")
    answers.set_item(job_id, {"status": status, "rounds": 0, "resume_path": str(path), "application_url": "https://company.example/f", "questions": [], "job": job})
    return job


def _instance(monkeypatch):
    from bot.sources.linkedin import source
    monkeypatch.setattr(source.profile, "load_profile", lambda *a: {"name": "Ada", "contact": {}, "positions": []})
    instance = source.LinkedInSource()
    instance._browser = object()
    return instance


def test_manual_fallback_failure_is_retryable_and_not_marked_submitted(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import store, views
    _queued(tmp_path)
    instance = _instance(monkeypatch)
    monkeypatch.setattr(apply_form, "run_application", lambda *a, **k: apply_form.Outcome("blocked", "CAPTCHA"))
    monkeypatch.setattr(views, "send_manual_application", lambda *a, **k: False)
    instance.tick({})
    assert answers.get_item("li-q")["status"] == "manual_failed"
    assert store.get("li-q")["status"] == "failed"
    assert "retry:li-q" in str(telegram.last("sendMessage"))
    instance.tick({})  # must not flip to submitted_unconfirmed
    assert store.get("li-q")["status"] == "failed"
    monkeypatch.setattr(views, "send_manual_application", lambda *a, **k: True)
    from bot.sources.base import Callback
    monkeypatch.setattr(Callback, "answer", lambda *a: None)
    assert instance.retry_preparation(Callback(id="1", args=("li-q",), message={}, config={})) is not None
    assert store.get("li-q")["status"] == "manual_pending"


def test_validation_failure_is_retryable_automatic(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import store
    from bot.sources.base import Callback
    _queued(tmp_path)
    instance = _instance(monkeypatch)
    monkeypatch.setattr(apply_form, "run_application", lambda *a, **k: apply_form.Outcome("failed", "Form validation failed"))
    instance.tick({})
    assert answers.get_item("li-q")["status"] == "failed" and store.get("li-q")["status"] == "failed"
    assert "retry:li-q" in str(telegram.last("sendMessage")) and not telegram.of("sendDocument")
    monkeypatch.setattr(Callback, "answer", lambda *a: None)
    assert instance.retry_preparation(Callback(id="1", args=("li-q",), message={}, config={}))
    assert answers.get_item("li-q")["status"] == "queued"


def test_only_submitting_items_become_unconfirmed(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import store
    _queued(tmp_path, "li-a", "processing")
    instance = _instance(monkeypatch)
    monkeypatch.setattr(apply_form, "run_application", lambda *a, **k: apply_form.Outcome("applied"))
    instance.tick({})
    assert store.get("li-a")["status"] == "applied"
    _queued(tmp_path, "li-b", "submitting")
    instance.tick({})
    assert store.get("li-b")["status"] == "submitted_unconfirmed"


def test_submit_flag_is_persisted_before_click(monkeypatch, telegram, tmp_path):
    _queued(tmp_path)
    instance = _instance(monkeypatch)
    seen = []
    def run(*a, **k):
        k["on_submit"]()
        seen.append(answers.get_item("li-q")["status"])
        return apply_form.Outcome("applied")
    monkeypatch.setattr(apply_form, "run_application", run)
    instance.tick({})
    assert seen == ["submitting"]


def test_question_with_many_options_is_free_text_and_matches_case_insensitive(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import views
    _queued(tmp_path)
    instance = _instance(monkeypatch)
    options = [f"Country {i}" for i in range(150)]
    monkeypatch.setattr(apply_form, "run_application", lambda *a, **k: apply_form.Outcome("needs_answers", questions=[{"qid": "1", "label": "Country", "options": options, "answer": None}]))
    instance.tick({})
    sent = telegram.of("sendMessage")[0]
    assert sent["reply_markup"].get("force_reply") and "Acme" in sent["text"] and "Dev" in sent["text"]
    assert "Country 29" in sent["text"] and "Country 31" not in sent["text"]
    question = answers.get_item("li-q")["questions"][0]
    assert instance.handle_reply({"chat": {"id": 4242}, "text": "country 77", "reply_to_message": {"message_id": question["message_id"]}}, {})
    assert answers.get_item("li-q")["questions"][0]["answer"] == "Country 77"


def test_question_with_few_options_has_manual_button(telegram):
    from bot.sources.linkedin import views
    views.ask_question("li-1", {"qid": "1", "label": "Notice", "options": ["a", "b"]}, {"title": "Dev", "company": "Acme"})
    rows = telegram.last("sendMessage")["reply_markup"]["inline_keyboard"]
    assert rows[-1][0]["callback_data"] == "limanual:li-1"


def test_question_not_delivered_is_reasked_then_manual(monkeypatch, telegram, tmp_path):
    from bot.sources.linkedin import store, views
    _queued(tmp_path)
    instance = _instance(monkeypatch)
    monkeypatch.setattr(apply_form, "run_application", lambda *a, **k: apply_form.Outcome("needs_answers", questions=[{"qid": "1", "label": "X", "options": [], "answer": None}]))
    telegram.down = True
    instance.tick({})
    assert answers.get_item("li-q")["status"] == "waiting_answers"
    telegram.down = False
    instance.tick({})
    assert answers.get_item("li-q")["questions"][0]["message_id"]
    # permanent failure: capped, then manual path
    _queued(tmp_path, "li-z")
    monkeypatch.setattr(views, "ask_question", lambda *a, **k: None)
    monkeypatch.setattr(views, "send_manual_application", lambda *a, **k: True)
    for _ in range(8):
        instance.tick({})
    assert answers.get_item("li-z")["status"] == "manual"


@pytest.mark.parametrize("label,expected", [
    ("Ethnicity", None), ("Mobile app experience", None), ("How did you hear about us (LinkedIn, Indeed)", None),
    ("Years of experience with Python", None), ("Como soube da vaga? LinkedIn", None), ("City", "city"),
    ("Mobile phone", "phone"), ("LinkedIn profile", "linkedin"), ("Email address", "email"), ("Pretensão salarial", "salary_expectation"),
])
def test_field_classification_uses_word_boundaries(label, expected):
    assert apply_form.classify_field({"label": label}) == expected


def test_submit_stays_inside_the_filled_form():
    class Empty:
        def count(self): return 0
    class Button:
        clicked = False
        def count(self): return 1
        @property
        def first(self): return self
        def click(self, timeout=None): Button.clicked = True
    class Form:
        def get_by_role(self, *a, **k): return Empty()
        def locator(self, selector): return Button()
    class Page:
        def get_by_role(self, *a, **k): return Empty()
        def locator(self, selector): raise AssertionError("page-wide fallback used")
    assert apply_form.submit(Page(), Form())
    assert Button.clicked
    assert not apply_form.submit(Page())  # no form and no named button: do not click arbitrary submit


def test_salary_answers_are_used_in_memory_and_never_persisted(monkeypatch, telegram, tmp_path):
    import glob
    _queued(tmp_path)
    instance = _instance(monkeypatch)
    calls = []
    def run(browser, url, resume, facts, saved, **kwargs):
        calls.append(dict(saved))
        fields = [{"idx": 1, "label": "Pretensão salarial", "type": "text", "required": True}]
        fills, questions, _ = apply_form.plan(fields, facts, saved, job=kwargs.get("job"), salaries={})
        return apply_form.Outcome("needs_answers", questions=questions) if questions else apply_form.Outcome("applied")
    monkeypatch.setattr(apply_form, "run_application", run)
    instance.tick({})
    assert answers.get_item("li-q")["status"] == "waiting_answers"
    assert instance._answer_question("li-q", "1", "R$ 98.765")
    assert answers.get_item("li-q")["status"] == "ready"
    instance.tick({})
    assert calls[-1] == {"pretensao salarial": "R$ 98.765"} and answers.get_item("li-q")["status"] == "applied"
    assert "li-q" not in instance._salary_answers
    for path in glob.glob(str(tmp_path / "**" / "*.json"), recursive=True):
        assert "98.765" not in open(path).read()


def test_salary_answer_with_other_answers_not_persisted():
    from bot.sources.linkedin.source import LinkedInSource
    answers.set_item("li-s", {"status": "waiting_answers", "questions": [{"qid": "1", "label": "Pretensão salarial", "options": [], "answer": None}, {"qid": "2", "label": "Notice period", "options": [], "answer": None}]})
    source = LinkedInSource()
    assert source._answer_question("li-s", "1", "R$ 99.000")
    assert answers.get_item("li-s")["status"] == "waiting_answers"
    assert source._answer_question("li-s", "2", "30 days")
    assert answers.get_answers() == {"notice period": "30 days"}
    assert answers.get_item("li-s")["status"] == "ready"
    assert "99.000" not in str(answers.get_item("li-s"))


def test_click_that_raises_is_not_treated_as_submitted(monkeypatch):
    class Locator:
        def count(self): return 0
        def inner_text(self): return "Review"
    class Page:
        url = "https://external.example"
        def goto(self, *a, **k): pass
        def locator(self, selector): return Locator()
        def get_by_role(self, *a, **k): return Locator()
        def wait_for_timeout(self, *a): pass
    class Context:
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self): return Context()
    def timeout(page, form=None):
        raise TimeoutError("click timeout")
    monkeypatch.setattr(apply_form, "open_form", lambda page: [{"idx": 0, "type": "email", "label": "Email", "required": True}])
    monkeypatch.setattr(apply_form, "fill", lambda *args: None)
    monkeypatch.setattr(apply_form, "submit", timeout)
    outcome = apply_form.run_application(Browser(), "https://external.example", "/cv", {"email": "a@x"}, {})
    assert outcome.status == "blocked" and "click timeout" in outcome.detail


def test_old_manual_button_is_ignored_after_application_finished(monkeypatch, telegram, tmp_path):
    from bot.sources.base import Callback
    from bot.sources.linkedin import views
    sent = []
    monkeypatch.setattr(views, "send_manual_application", lambda *a, **k: sent.append(a) or True)
    instance = _instance(monkeypatch)
    for status in ("applied", "submitted_unconfirmed", "queued", "manual"):
        _queued(tmp_path, "li-m", status)
        notes = []
        monkeypatch.setattr(Callback, "answer", lambda self, text="", *a, **k: notes.append(text))
        instance._choose_manual(Callback(id="1", args=("li-m",), message={}, config={}))
        assert not sent and answers.get_item("li-m")["status"] == status and notes == ["Essa candidatura já foi encaminhada."]
    for status in ("waiting_answers", "manual_failed"):
        _queued(tmp_path, "li-m", status)
        instance._choose_manual(Callback(id="1", args=("li-m",), message={}, config={}))
        assert answers.get_item("li-m")["status"] == "manual"
        sent.clear()


def test_free_text_question_offers_manual_button(telegram):
    from bot.sources.linkedin import views
    views.ask_question("li-1", {"qid": "1", "label": "Why us?", "options": []}, {"title": "Dev", "company": "Acme"})
    messages = telegram.of("sendMessage")
    assert messages[0]["reply_markup"].get("force_reply")
    assert messages[1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "limanual:li-1"
