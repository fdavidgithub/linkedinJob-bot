import argparse
import base64
import json
import os
import re
import sys
import time
from urllib.parse import urlsplit
from dataclasses import dataclass
from typing import Callable

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from playwright.sync_api import sync_playwright

from bot.logger_setup import get_logger
from bot.sources.gupy.paths import GUPY_AUTH_PATH

log = get_logger("import_cookies")

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
@dataclass(frozen=True)
class CookieSite:
    """Um site cuja sessão vem de cookies exportados (o login automatizado é barrado)."""
    domain_suffix: str                  # só cookies desse domínio entram
    auth_state_path: str                # storage_state do Playwright que a fonte lê
    validate: Callable                  # (playwright, auth_state_path, check_url=None) → True/False, ou None se não checou
    check_state: Callable | None = None  # (storage_state) → cookies plausíveis? (offline, sem navegador)


def _validate_linkedin(playwright, auth_state_path: str, check_url: str | None = None) -> bool:
    browser = playwright.chromium.launch(headless=True)
    try:
        page = browser.new_context(storage_state=auth_state_path).new_page()
        page.goto("https://www.linkedin.com/feed/", wait_until="networkidle")
        return not any(part in page.url for part in ("/login", "/authwall", "/checkpoint"))
    finally:
        browser.close()


def _gupy_state_ok(storage_state: dict) -> bool:
    """Offline check: the Gupy login cookie must exist, on a gupy.io domain, and not be expired."""
    now = time.time()
    for cookie in storage_state.get("cookies", []):
        if cookie.get("name") != "candidate_secure_token" or not str(cookie.get("domain", "")).endswith("gupy.io"):
            continue
        expires = cookie.get("expires", -1)
        if expires == -1 or expires > now:
            return True
    return False


def _gupy_apply_url(url: str) -> str | None:
    """Apply URL of a Gupy job: the URL itself, /candidates/jobs/<id>, or the public /job/<token> page."""
    parts = urlsplit(url)
    if "gupy.io" not in parts.netloc:
        return None
    base = f"{parts.scheme}://{parts.netloc}"
    match = re.match(r"^/candidates/jobs/(\d+)(/apply)?/?$", parts.path)
    if match:
        return url if match.group(2) else f"{base}/candidates/jobs/{match.group(1)}/apply"
    match = re.match(r"^/job/([^/]+)/?$", parts.path)
    if match:
        try:
            job_id = json.loads(base64.b64decode(match.group(1) + "=" * (-len(match.group(1)) % 4)))["jobId"]
            return f"{base}/candidates/jobs/{int(job_id)}/apply"
        except (ValueError, KeyError, TypeError):
            return None
    return None


def _validate_gupy(playwright, auth_state_path: str, check_url: str | None = None) -> bool | None:
    """Real validation only with --check-url: opening /apply is the only reliable signal.

    The portal loads the same logged in or out, so it proves nothing. Opening /apply
    creates a draft application. Returns None when no check was made.
    """
    if not check_url:
        return None
    apply_url = _gupy_apply_url(check_url)
    if apply_url is None:
        log.error("--check-url precisa ser uma URL de vaga da Gupy.")
        return False
    browser = playwright.chromium.launch(headless=True)
    try:
        page = browser.new_context(storage_state=auth_state_path).new_page()
        page.goto(apply_url, wait_until="domcontentloaded", timeout=45000)
        for _ in range(30):  # the SSO passes through /candidates/auth and takes a few seconds
            if "/candidates/applications/" in page.url:
                return True
            if "/candidates/signin" in page.url or "/login" in page.url:
                return False
            page.wait_for_timeout(500)
        return "/candidates/applications/" in page.url
    finally:
        browser.close()


SITES = {"linkedin": CookieSite("linkedin.com", os.path.join(BASE_DIR, "data", "linkedin_auth_state.json"), _validate_linkedin),
         "gupy": CookieSite("gupy.io", GUPY_AUTH_PATH, _validate_gupy, _gupy_state_ok)}

_SAME_SITE_MAP = {
    "lax": "Lax",
    "strict": "Strict",
    "no_restriction": "None",
    "none": "None",
    "unspecified": "Lax",
}


def _convert_cookie(raw: dict, domain_suffix: str) -> dict | None:
    domain = raw.get("domain", "")
    if domain_suffix not in domain:
        return None  # ignora cookies de outros sites (ex: google.com) que possam ter vindo junto

    is_session = raw.get("session", False)
    expiration = raw.get("expirationDate")
    expires = -1 if is_session or expiration is None else int(expiration)

    same_site_raw = str(raw.get("sameSite", "lax")).lower()
    same_site = _SAME_SITE_MAP.get(same_site_raw, "Lax")

    return {
        "name": raw["name"],
        "value": raw["value"],
        "domain": domain,
        "path": raw.get("path", "/"),
        "expires": expires,
        "httpOnly": bool(raw.get("httpOnly", False)),
        "secure": bool(raw.get("secure", False)),
        "sameSite": same_site,
    }


def _is_raw_export(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return isinstance(json.load(f), list)
    except (OSError, ValueError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa cookies exportados do navegador (Cookie-Editor, JSON).")
    parser.add_argument("--site", choices=sorted(SITES), default="linkedin")
    parser.add_argument("--check-url", help="(gupy) URL de uma vaga para validar a sessão de verdade; ATENÇÃO: abrir a candidatura cria um rascunho na vaga, use uma vaga em que você já se candidatou")
    parser.add_argument("export", nargs="?", help="arquivo exportado (sem ele, lê o export colado no arquivo de sessão)")
    args = parser.parse_args()
    site = SITES[args.site]

    if args.export:
        source_path = args.export
    elif _is_raw_export(site.auth_state_path):
        # Export do Cookie-Editor colado direto no arquivo de sessão (o jeito que o
        # usuário faz na prática): converte ele mesmo.
        source_path = site.auth_state_path
    else:
        log.error(
            "Uso: python bot/import_cookies.py [--site %s] caminho/para/cookies_exportados.json "
            "(ou cole o export em %s e rode sem argumento)",
            args.site, site.auth_state_path,
        )
        sys.exit(1)
    if not os.path.exists(source_path):
        log.error("Arquivo não encontrado: %s", source_path)
        sys.exit(1)

    with open(source_path, "r", encoding="utf-8") as f:
        raw_cookies = json.load(f)

    if not isinstance(raw_cookies, list):
        log.error("Formato inesperado — esperava uma lista de cookies (export JSON do Cookie-Editor).")
        sys.exit(1)

    cookies = [c for c in (_convert_cookie(rc, site.domain_suffix) for rc in raw_cookies) if c is not None]
    if not cookies:
        log.error(
            "Nenhum cookie de %s encontrado no arquivo. Confirme que você exportou "
            "estando na aba do %s (e não de outro site).",
            site.domain_suffix, site.domain_suffix,
        )
        sys.exit(1)

    log.info("%d cookie(s) de %s encontrados, convertendo...", len(cookies), site.domain_suffix)

    storage_state = {"cookies": cookies, "origins": []}
    os.makedirs(os.path.dirname(site.auth_state_path), exist_ok=True)
    with open(site.auth_state_path, "w", encoding="utf-8") as f:
        json.dump(storage_state, f, ensure_ascii=False, indent=2)
    log.info("Sessão salva em %s", site.auth_state_path)

    if site.check_state is not None and not site.check_state(storage_state):
        log.warning(
            "A sessão importada não tem o cookie candidate_secure_token válido em %s (ausente ou expirado). "
            "Exporte os cookies de novo, logado no site.", site.domain_suffix,
        )
    if args.check_url and args.site != "gupy":
        log.warning("--check-url só vale para --site gupy; ignorado.")

    log.info("Validando a sessão importada...")
    with sync_playwright() as p:
        result = site.validate(p, site.auth_state_path, args.check_url)
    if result is None:
        log.info(
            "Cookies conferidos (token presente e não expirado), mas o login NÃO foi confirmado no site. "
            "Para confirmar, rode com --check-url <vaga da Gupy>; isso cria um rascunho na vaga, "
            "então use uma vaga em que você já se candidatou."
        )
    elif result:
        log.info("Sessão válida — login confirmado via cookies importados.")
    else:
        log.warning(
            "Não consegui confirmar o login com os cookies importados "
            "(sessão expirada ou exportada de outra conta?). Exporte os cookies de novo, logado no site."
        )


if __name__ == "__main__":
    main()
