"""Conservative external form filling; no AI or protection bypass."""
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from bot.profile import format_brl, parse_money
from bot.sources.linkedin.answers import normalize_label

FIELD_RULES = {
    "salary_expectation": ("pretensao salarial", "expectativa salarial", "remuneracao pretendida", "salario desejado", "salary expectation", "desired salary", "expected salary", "compensation expectation"),
    "email": ("email", "e mail"), "phone": ("telefone", "celular", "phone", "mobile"),
    "first_name": ("first name", "primeiro nome", "given name"), "last_name": ("last name", "sobrenome", "family name"),
    "full_name": ("full name", "nome completo", "your name"), "linkedin": ("linkedin",),
    "city": ("cidade", "city", "location"), "website": ("website", "site pessoal", "personal site"),
    "current_title": ("current title", "cargo atual"), "current_company": ("current company", "empresa atual"),
}


# Questions that merely mention a profile word ("How did you hear about us (LinkedIn)").
_QUESTION_LIKE = re.compile(r"\b(how did you hear|where did you hear|como soube|como conheceu|experience|experiencia|years|anos)\b")


def _has_phrase(text, phrase):
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


def classify_field(field):
    text = normalize_label(" ".join(str(field.get(k) or "") for k in ("label", "name", "autocomplete", "type")))
    question_like = bool(_QUESTION_LIKE.search(normalize_label(str(field.get("label") or ""))))
    for key, phrases in FIELD_RULES.items():
        if question_like and key != "salary_expectation":
            continue
        if any(_has_phrase(text, phrase) for phrase in phrases):
            return key
    return None


_PJ_WORDS = r"pj|pessoa juridica|contractor"
_CLT_WORDS = r"clt|carteira assinada|carteira|efetivo"


def contract_regime(job, label):
    """Return "clt"/"pj" for the label first, then the job; None when unknown or ambiguous."""
    label_text = normalize_label(label or "")
    if re.search(rf"\b({_PJ_WORDS}|contract)\b", label_text):
        return "pj"
    if re.search(rf"\b({_CLT_WORDS})\b", label_text):
        return "clt"
    structured = str(job.get("employment_type") or "").casefold()
    if structured in ("clt", "pj"):
        return structured
    text = normalize_label(" ".join(str(job.get(k) or "") for k in ("employment_type", "title", "description")))
    is_pj = bool(re.search(rf"\b({_PJ_WORDS})\b", text))
    # Generic "contract" is only trusted from the structured employment type.
    if re.search(r"\bcontract\b", normalize_label(str(job.get("employment_type") or ""))):
        is_pj = True
    is_clt = bool(re.search(rf"\b({_CLT_WORDS})\b", text))
    if is_pj == is_clt:
        return None
    return "pj" if is_pj else "clt"


def _salary_value(item, job, salaries):
    regime = contract_regime(job, item.get("label") or "")
    kind = item.get("type", "text").lower()
    if not regime:
        if kind in ("number", "select", "radio"):
            return None
        parts = [f"{key.upper()}: {format_brl(salaries[key])}" for key in ("clt", "pj") if salaries.get(key) is not None]
        return " / ".join(parts) or None
    value = salaries.get(regime)
    if value is None:
        return None
    if kind in ("select", "radio"):
        for option in item.get("options") or []:
            matches = re.findall(r"\d[\d.,]*", option)
            values = [parse_money(v.rstrip(".,")) for v in matches]
            values = [v for v in values if v is not None]
            if len(values) >= 2 and values[0] <= value <= values[1]:
                return option
        return None
    if kind == "number":
        return str(int(value))
    return format_brl(value)


def plan(fields, facts, answers, job=None, salaries=None):
    job, salaries = job or {}, salaries or {}
    fills, questions, blockers = [], [], []
    for item in fields:
        label = item.get("label") or item.get("name") or "Field"
        kind = (item.get("type") or "text").lower()
        required = bool(item.get("required"))
        if kind == "password":
            blockers.append("Login or password required")
            continue
        if kind == "file":
            if any(x in normalize_label(label) for x in ("resume", "curriculo", "curriculum", " cv")) or normalize_label(label) == "cv":
                value = facts.get("resume")
            elif required:
                blockers.append("Unsupported required upload")
                continue
            else:
                continue
        else:
            classification = classify_field(item)
            if classification == "salary_expectation":
                value = _salary_value(item, job, salaries) or answers.get(normalize_label(label))
            else:
                value = answers.get(normalize_label(label)) or facts.get(classification)
        options = item.get("options") or []
        if value and options and str(value).casefold() not in [str(x).casefold() for x in options]:
            value = None
        if value:
            fills.append({"idx": item["idx"], "type": kind, "value": str(value), "options": options})
        elif required:
            questions.append({"qid": str(item["idx"]), "label": label, "options": options, "required": True, "message_id": None, "answer": None})
    return fills, questions, blockers


JS_EXTRACT = r"""() => {
 const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
 const fields = [...document.querySelectorAll('input,select,textarea')].filter(e => visible(e) && !['hidden','submit','button','reset'].includes(e.type));
 const radios = new Set();
 return fields.flatMap((e, i) => {
   e.dataset.jmbIdx = String(i);
   let label = e.labels && [...e.labels].map(x => x.innerText).join(' ');
   label ||= e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') || '').split(' ').map(id => document.getElementById(id)?.innerText || '').join(' ') || e.placeholder || e.closest('label')?.innerText || e.name || e.id || '';
   let options = [];
   if (e.tagName === 'SELECT') options = [...e.options].filter(o => o.value && !o.disabled).map(o => o.text.trim());
   if (e.type === 'radio') {
      if (radios.has(e.name)) return [];
      radios.add(e.name);
      options = fields.filter(x => x.type === 'radio' && x.name === e.name).map(x => (x.labels?.[0]?.innerText || x.value).trim());
   }
   return [{idx:i, tag:e.tagName.toLowerCase(), type:e.tagName === 'SELECT' ? 'select' : e.type, name:e.name, label:label.trim(), required:e.required || e.getAttribute('aria-required') === 'true', options, autocomplete:e.autocomplete}];
 });
}"""

SUCCESS_PATTERNS = ("thank you", "application received", "application submitted", "obrigado", "obrigada", "candidatura enviada", "candidatura recebida")


CAPTCHA_SELECTORS = ('iframe[src*="recaptcha"]', 'iframe[src*="hcaptcha"]', 'iframe[src*="turnstile"]', 'iframe[src*="challenges.cloudflare.com"]', '.g-recaptcha', '.h-captcha', '.cf-turnstile')
PASSWORD_SELECTOR = 'input[type="password"]:visible'


def has_captcha(page):
    return any(page.locator(selector).count() for selector in CAPTCHA_SELECTORS)


def has_password_field(page):
    return bool(page.locator(PASSWORD_SELECTOR).count())


def detect_blockers(page):
    if has_captcha(page) or has_password_field(page):
        return "CAPTCHA or login required"
    return None


def open_form(page):
    fields = page.evaluate(JS_EXTRACT)
    if fields:
        return fields
    button = page.get_by_role("button", name=re.compile(r"^(apply|apply now|candidatar-se|candidate-se|inscrever-se)$", re.I))
    if not button.count():
        button = page.get_by_role("link", name=re.compile(r"^(apply|apply now|candidatar-se|candidate-se|inscrever-se)$", re.I))
    if button.count():
        button.first.click(timeout=5000)
        page.wait_for_timeout(500)
        return page.evaluate(JS_EXTRACT)
    return []


def fill(page, fills):
    for item in fills:
        element = page.locator(f'[data-jmb-idx="{item["idx"]}"]')
        if item["type"] == "file":
            element.set_input_files(item["value"])
        elif item["type"] == "select":
            element.select_option(label=item["value"])
        elif item["type"] == "radio":
            element.locator("xpath=..").get_by_text(item["value"], exact=True).click()
        elif item["type"] in ("checkbox",):
            element.check() if item["value"].lower() in ("yes", "sim", "true") else element.uncheck()
        else:
            element.fill(item["value"])


SUBMIT_NAME = re.compile(r"^(submit|submit application|enviar|enviar candidatura|candidatar)$", re.I)


def form_of(page, fills):
    """The <form> that holds the first filled field, or None when it cannot be determined."""
    for item in fills:
        try:
            form = page.locator(f'[data-jmb-idx="{item["idx"]}"]').first.locator("xpath=ancestor::form[1]")
            if form.count():
                return form
        except Exception:
            return None
    return None


def submit(page, form=None):
    """Click the submit button of the filled form; never an arbitrary page-wide submit."""
    if form is not None:
        button = form.get_by_role("button", name=SUBMIT_NAME)
        if not button.count():
            button = form.locator('button[type="submit"], input[type="submit"]')
    else:
        button = page.get_by_role("button", name=SUBMIT_NAME)
    if not button.count():
        return False
    button.first.click(timeout=5000)
    return True


@dataclass
class Outcome:
    status: str
    detail: str = ""
    questions: list[dict] = field(default_factory=list)
    filled: list[dict] = field(default_factory=list)


def run_application(browser, url, resume_path, facts, answers, dry_run=False, job=None, salaries=None, on_submit=None):
    """Run the external form. `on_submit` is called right before the final submit click.

    Statuses: applied, submitted_unconfirmed (clicked, no proof -- never retried or sent
    to the manual path), failed (validation error, retryable), needs_answers, blocked
    (nothing was submitted; falls back to the manual path).
    """
    context = None
    clicked = False
    try:
        context = browser.new_context()
        page = context.new_page()
        page.goto(url, timeout=45000, wait_until="domcontentloaded")
        facts = {**facts, "resume": resume_path}
        for step in range(5):
            host = (urlsplit(getattr(page, "url", url)).hostname or "").lower()
            if host == "linkedin.com" or host.endswith(".linkedin.com"):
                return Outcome("blocked", "LinkedIn applications must be completed manually")
            blocker = detect_blockers(page)
            if blocker:
                return Outcome("blocked", blocker)
            fields = open_form(page)
            host = (urlsplit(getattr(page, "url", url)).hostname or "").lower()
            if host == "linkedin.com" or host.endswith(".linkedin.com"):
                return Outcome("blocked", "LinkedIn applications must be completed manually")
            blocker = detect_blockers(page)
            if blocker:
                return Outcome("blocked", blocker)
            if not fields:
                return Outcome("blocked", "Application form not found")
            fills, questions, blockers = plan(fields, facts, answers, job=job, salaries=salaries)
            if blockers:
                return Outcome("blocked", "; ".join(blockers))
            if questions:
                return Outcome("needs_answers", questions=questions)
            fill(page, fills)
            if dry_run:
                return Outcome("submitted_unconfirmed", "Simulation only; form was not submitted")
            next_button = page.get_by_role("button", name=re.compile(r"^(next|próximo|proximo|continuar)$", re.I))
            if next_button.count():
                next_button.first.click(timeout=5000)
                page.wait_for_timeout(500)
                continue
            before_submit = page.locator("body").inner_text().casefold()
            if on_submit:
                on_submit()
            form = form_of(page, fills)
            if not (submit(page, form) if form is not None else submit(page)):
                return Outcome("blocked", "Submit button not found")
            clicked = True  # only after the click call returned: a click that raised did not submit
            page.wait_for_timeout(1000)
            body = page.locator("body").inner_text().casefold()
            if any(pattern in body and pattern not in before_submit for pattern in SUCCESS_PATTERNS):
                return Outcome("applied")
            if page.locator('[aria-invalid="true"], :invalid').count():
                return Outcome("failed", "Form validation failed")
            return Outcome("submitted_unconfirmed", "Submission confirmation not found")
        return Outcome("blocked", "More than five form steps")
    except Exception as exc:
        if clicked:
            return Outcome("submitted_unconfirmed", f"Error after submit click: {exc}")
        return Outcome("blocked", str(exc))
    finally:
        if context is not None:
            context.close()
