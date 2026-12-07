"""import_cookies.py: o mesmo importador serve qualquer site registrado em SITES (--site)."""
import json
import sys
from contextlib import nullcontext

from bot import import_cookies
from bot.import_cookies import _gupy_state_ok


def test_importa_so_os_cookies_do_site_escolhido(monkeypatch, tmp_path):
    destino = tmp_path / "outro_auth_state.json"
    validadas = []
    site = import_cookies.CookieSite("outro.com", str(destino), lambda p, path, check_url=None: validadas.append(path) or True)
    monkeypatch.setitem(import_cookies.SITES, "outro", site)
    monkeypatch.setattr(import_cookies, "sync_playwright", lambda: nullcontext("playwright"))

    export = tmp_path / "export.json"
    export.write_text(json.dumps([
        {"name": "sessao", "value": "x", "domain": ".outro.com", "session": True},
        {"name": "JSESSIONID", "value": "y", "domain": "www.99freelas.com.br", "session": True},
    ]), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["import_cookies.py", "--site", "outro", str(export)])

    import_cookies.main()

    estado = json.loads(destino.read_text(encoding="utf-8"))
    assert [c["name"] for c in estado["cookies"]] == ["sessao"]
    assert validadas == [str(destino)]  # validou com a sessão recém-gravada


def test_linkedin_is_the_default_site():
    assert "linkedin" in import_cookies.SITES
    assert import_cookies.SITES["linkedin"].auth_state_path.endswith("linkedin_auth_state.json")
    assert import_cookies._convert_cookie({"name": "a", "value": "b", "domain": ".google.com"}, "linkedin.com") is None


def test_import_gupy_cookies(monkeypatch, tmp_path):
    destination = tmp_path / "state.json"
    site = import_cookies.SITES["gupy"]
    monkeypatch.setitem(import_cookies.SITES, "gupy", import_cookies.CookieSite(site.domain_suffix, str(destination), lambda *args, **kwargs: True))
    monkeypatch.setattr(import_cookies, "sync_playwright", lambda: nullcontext(None))
    export = tmp_path / "export.json"
    export.write_text(json.dumps([{"name": "ok", "value": "x", "domain": ".gupy.io"}, {"name": "other", "value": "x", "domain": ".example.com"}]))
    monkeypatch.setattr(sys, "argv", ["import_cookies.py", "--site", "gupy", str(export)])
    import_cookies.main()
    assert [cookie["name"] for cookie in json.loads(destination.read_text())["cookies"]] == ["ok"]


def test_import_cookies_does_not_import_the_gupy_client():
    import subprocess
    code = "import sys; import bot.import_cookies; sys.exit(int('bot.sources.gupy.client' in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code], cwd=str(import_cookies.BASE_DIR)).returncode == 0


def test_gupy_path_is_shared_with_the_client():
    from bot.sources.gupy import client, paths
    assert hasattr(client, "GUPY_AUTH_PATH")  # still re-exported (the fixture isolates it)
    assert paths.GUPY_AUTH_PATH.endswith("gupy_auth_state.json")
    assert import_cookies.SITES["gupy"].auth_state_path == paths.GUPY_AUTH_PATH


def _state(*cookies):
    return {"cookies": list(cookies), "origins": []}


def _cookie(name="candidate_secure_token", domain=".gupy.io", expires=-1):
    return {"name": name, "value": "x", "domain": domain, "expires": expires}


def test_gupy_state_requires_unexpired_secure_token():
    check = import_cookies._gupy_state_ok
    assert check(_state(_cookie()))
    assert check(_state(_cookie(domain="empresa.gupy.io", expires=4102444800)))
    assert not check(_state())
    assert not check(_state(_cookie(name="candidate_logged_in")))
    assert not check(_state(_cookie(domain=".example.com")))
    assert not check(_state(_cookie(expires=1000)))


class _FakePage:
    def __init__(self, final_url, urls=()):
        self.urls, self.url, self.visited = list(urls), final_url, []

    def goto(self, url, **kwargs):
        self.visited.append(url)

    def wait_for_timeout(self, *args):
        if self.urls:
            self.url = self.urls.pop(0)


class _FakePlaywright:
    def __init__(self, page):
        self.chromium = self
        self.page = page

    def launch(self, **kwargs):
        return self

    def new_context(self, **kwargs):
        return self

    def new_page(self):
        return self.page

    def close(self):
        pass


APPLY = "https://empresa.gupy.io/candidates/jobs/123/apply"
LOGGED = "https://empresa.gupy.io/candidates/applications/9/steps/1/curriculum"


def test_gupy_validation_without_check_url_does_not_open_a_browser():
    assert import_cookies._validate_gupy(None, "state.json") is None


def test_gupy_check_url_accepts_logged_in_after_slow_sso():
    page = _FakePage("https://empresa.gupy.io/candidates/auth", urls=["https://empresa.gupy.io/candidates/auth"] * 3 + [LOGGED])
    assert import_cookies._validate_gupy(_FakePlaywright(page), "state.json", APPLY) is True
    assert page.visited == [APPLY]


def test_gupy_check_url_rejects_signin():
    page = _FakePage("https://empresa.gupy.io/candidates/signin")
    assert import_cookies._validate_gupy(_FakePlaywright(page), "state.json", APPLY) is False


def test_gupy_check_url_rejects_stuck_sso():
    page = _FakePage("https://empresa.gupy.io/candidates/auth")
    assert import_cookies._validate_gupy(_FakePlaywright(page), "state.json", APPLY) is False


def test_gupy_apply_url_derivation():
    derive = import_cookies._gupy_apply_url
    assert derive(APPLY) == APPLY
    assert derive(APPLY + "?jobBoardSource=gupy_portal").startswith(APPLY)
    assert derive("https://empresa.gupy.io/candidates/jobs/123") == APPLY
    token = "eyJqb2JJZCI6MTI4OTA2ODQsInNvdXJjZSI6Imd1cHlfcG9ydGFsIn0="
    assert derive(f"https://agriness.gupy.io/job/{token}") == "https://agriness.gupy.io/candidates/jobs/12890684/apply"
    assert derive("https://example.com/x") is None


def test_check_url_is_passed_to_the_validator(monkeypatch, tmp_path):
    received = []
    destination = tmp_path / "state.json"
    monkeypatch.setitem(import_cookies.SITES, "gupy", import_cookies.CookieSite("gupy.io", str(destination), lambda p, path, check_url=None: received.append(check_url) or True))
    monkeypatch.setattr(import_cookies, "sync_playwright", lambda: nullcontext(None))
    export = tmp_path / "export.json"
    export.write_text(json.dumps([{"name": "candidate_secure_token", "value": "x", "domain": ".gupy.io", "session": True}]))
    monkeypatch.setattr(sys, "argv", ["import_cookies.py", "--site", "gupy", "--check-url", APPLY, str(export)])
    import_cookies.main()
    assert received == [APPLY]


def test_cookie_only_check_does_not_claim_login(monkeypatch, tmp_path, caplog):
    import logging
    destination = tmp_path / "state.json"
    monkeypatch.setitem(import_cookies.SITES, "gupy", import_cookies.CookieSite("gupy.io", str(destination), lambda p, path, check_url=None: None, _gupy_state_ok))
    monkeypatch.setattr(import_cookies, "sync_playwright", lambda: nullcontext(None))
    export = tmp_path / "export.json"
    export.write_text(json.dumps([{"name": "candidate_secure_token", "value": "x", "domain": ".gupy.io", "session": True}]))
    monkeypatch.setattr(sys, "argv", ["import_cookies.py", "--site", "gupy", str(export)])
    with caplog.at_level(logging.INFO):
        import_cookies.main()
    assert "login confirmado" not in caplog.text
    assert "--check-url" in caplog.text


def test_missing_secure_token_warns(monkeypatch, tmp_path, caplog):
    destination = tmp_path / "state.json"
    monkeypatch.setitem(import_cookies.SITES, "gupy", import_cookies.CookieSite("gupy.io", str(destination), lambda p, path, check_url=None: None, _gupy_state_ok))
    monkeypatch.setattr(import_cookies, "sync_playwright", lambda: nullcontext(None))
    export = tmp_path / "export.json"
    export.write_text(json.dumps([{"name": "other", "value": "x", "domain": ".gupy.io", "session": True}]))
    monkeypatch.setattr(sys, "argv", ["import_cookies.py", "--site", "gupy", str(export)])
    import_cookies.main()
    assert "candidate_secure_token" in caplog.text
