import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Callable

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from playwright.sync_api import sync_playwright

from bot.logger_setup import get_logger
from bot.sources.gupy.client import GUPY_AUTH_PATH

log = get_logger("import_cookies")

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
@dataclass(frozen=True)
class CookieSite:
    """Um site cuja sessão vem de cookies exportados (o login automatizado é barrado)."""
    domain_suffix: str                  # só cookies desse domínio entram
    auth_state_path: str                # storage_state do Playwright que a fonte lê
    validate: Callable                  # (playwright, auth_state_path) → logado?


def _validate_linkedin(playwright, auth_state_path: str) -> bool:
    browser = playwright.chromium.launch(headless=True)
    try:
        page = browser.new_context(storage_state=auth_state_path).new_page()
        page.goto("https://www.linkedin.com/feed/", wait_until="networkidle")
        return not any(part in page.url for part in ("/login", "/authwall", "/checkpoint"))
    finally:
        browser.close()


def _validate_gupy(playwright, auth_state_path: str) -> bool:
    # The portal is used because the importer does not require a job URL.
    browser = playwright.chromium.launch(headless=True)
    try:
        page = browser.new_context(storage_state=auth_state_path).new_page()
        page.goto("https://portal.gupy.io/", wait_until="networkidle")
        return not any(part in page.url for part in ("/login", "/candidates/auth"))
    finally:
        browser.close()


SITES = {"linkedin": CookieSite("linkedin.com", os.path.join(BASE_DIR, "data", "linkedin_auth_state.json"), _validate_linkedin),
         "gupy": CookieSite("gupy.io", GUPY_AUTH_PATH, _validate_gupy)}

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

    log.info("Validando a sessão importada...")
    with sync_playwright() as p:
        if site.validate(p, site.auth_state_path):
            log.info("Sessão válida — login confirmado via cookies importados.")
        else:
            log.warning(
                "Não consegui confirmar o login com o marcador de login atual "
                "(pode ser que esse seletor ainda não esteja validado contra o site real, "
                "não necessariamente que os cookies estejam errados)."
            )


if __name__ == "__main__":
    main()
