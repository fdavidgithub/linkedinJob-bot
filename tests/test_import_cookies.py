"""import_cookies.py: o mesmo importador serve qualquer site registrado em SITES (--site)."""
import json
import sys
from contextlib import nullcontext

from bot import import_cookies


def test_importa_so_os_cookies_do_site_escolhido(monkeypatch, tmp_path):
    destino = tmp_path / "outro_auth_state.json"
    validadas = []
    site = import_cookies.CookieSite("outro.com", str(destino), lambda p, path: validadas.append(path) or True)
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
    monkeypatch.setitem(import_cookies.SITES, "gupy", import_cookies.CookieSite(site.domain_suffix, str(destination), lambda *args: True))
    monkeypatch.setattr(import_cookies, "sync_playwright", lambda: nullcontext(None))
    export = tmp_path / "export.json"
    export.write_text(json.dumps([{"name": "ok", "value": "x", "domain": ".gupy.io"}, {"name": "other", "value": "x", "domain": ".example.com"}]))
    monkeypatch.setattr(sys, "argv", ["import_cookies.py", "--site", "gupy", str(export)])
    import_cookies.main()
    assert [cookie["name"] for cookie in json.loads(destination.read_text())["cookies"]] == ["ok"]
