"""Conservative external form filling; no AI or protection bypass."""
import re
import unicodedata
from dataclasses import dataclass, field

from bot.sources.linkedin.answers import normalize_label

FIELD_RULES = {
    "email": ("email", "e mail"), "phone": ("telefone", "celular", "phone", "mobile"),
    "first_name": ("first name", "primeiro nome", "given name"), "last_name": ("last name", "sobrenome", "family name"),
    "full_name": ("full name", "nome completo", "your name"), "linkedin": ("linkedin",),
    "city": ("cidade", "city", "location"), "website": ("website", "site pessoal", "personal site"),
    "current_title": ("current title", "cargo atual"), "current_company": ("current company", "empresa atual"),
}


def classify_field(field):
    text = normalize_label(" ".join(str(field.get(k) or "") for k in ("label", "name", "autocomplete", "type")))
    for key, phrases in FIELD_RULES.items():
        if any(phrase in text for phrase in phrases):
            return key
    return None


def plan(fields, facts, answers):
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
            value = answers.get(normalize_label(label)) or facts.get(classify_field(item))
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


def detect_blockers(page):
    for selector in ('iframe[src*="recaptcha"]', 'iframe[src*="hcaptcha"]', 'iframe[src*="turnstile"]', 'iframe[src*="challenges.cloudflare.com"]', '.g-recaptcha', '.h-captcha', '.cf-turnstile', 'input[type="password"]:visible'):
        if page.locator(selector).count():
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


def submit(page):
    button = page.get_by_role("button", name=re.compile(r"^(submit|submit application|enviar|enviar candidatura|candidatar)$", re.I))
    if not button.count():
        button = page.locator('button[type="submit"], input[type="submit"]')
    if not button.count():
        return False
    button.first.click(timeout=5000)
    return True


@dataclass
class Outcome:
    status: str
    detail: str = ""
    questions: list[dict] = field(default_factory=list)


def run_application(browser, url, resume_path, facts, answers, dry_run=False):
    context = None
    try:
        context = browser.new_context()
        page = context.new_page()
        page.goto(url, timeout=45000, wait_until="domcontentloaded")
        facts = {**facts, "resume": resume_path}
        for step in range(5):
            blocker = detect_blockers(page)
            if blocker:
                return Outcome("blocked", blocker)
            fields = open_form(page)
            if not fields:
                return Outcome("blocked", "Application form not found")
            fills, questions, blockers = plan(fields, facts, answers)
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
            if not submit(page):
                return Outcome("blocked", "Submit button not found")
            page.wait_for_timeout(1000)
            body = page.locator("body").inner_text().casefold()
            if any(pattern in body for pattern in SUCCESS_PATTERNS):
                return Outcome("applied")
            if page.locator('[aria-invalid="true"], :invalid').count():
                return Outcome("failed", "Form validation failed")
            return Outcome("submitted_unconfirmed", "Submission confirmation not found")
        return Outcome("blocked", "More than five form steps")
    except Exception as exc:
        return Outcome("failed", str(exc))
    finally:
        if context is not None:
            context.close()
