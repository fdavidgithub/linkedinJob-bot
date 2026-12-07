"""Validate generated application text against the candidate profile."""
from bot.resume import _NUMBERS


def validate_text(text, profile_text):
    if not isinstance(text, str) or not text.strip():
        return None
    if set(_NUMBERS.findall(text)) - set(_NUMBERS.findall(profile_text)):
        return None
    return text


def validate_answer(answer, profile_text):
    if not isinstance(answer, str) or len(answer) > 1000:
        return None
    return validate_text(answer, profile_text)
