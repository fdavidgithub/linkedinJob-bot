from bot.sources.gupy import texts


def test_number_must_exist_in_profile():
    assert texts.validate_text("Tenho 5 anos", "Python 5 anos") == "Tenho 5 anos"
    assert texts.validate_text("Tenho 9 anos", "Python 5 anos") is None


def test_answer_rejects_empty_and_long_text():
    assert texts.validate_answer("  ", "profile") is None
    assert texts.validate_answer("x" * 1001, "profile") is None
