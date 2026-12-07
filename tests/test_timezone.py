from zoneinfo import ZoneInfo


def test_sao_paulo_timezone_resolves():
    assert ZoneInfo("America/Sao_Paulo").key == "America/Sao_Paulo"
