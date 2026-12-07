"""Validate generated application text against the candidate profile."""
import re

from bot.resume import _NUMBERS
from bot.sources.jobboard.answers import normalize_label

# Questions the AI must never answer (review rule): disability, race, gender, age, family,
# religion, criminal record, documents and declarations/consent. They go to Telegram.
# Terms are normalized (no accents, casefolded) and match whole words.
SENSITIVE_TERMS = (
    "deficiencia", "deficiente", "pcd", "raca", "cor", "etnia", "etnico", "negro", "negra", "pardo", "parda", "indigena",
    "amarelo", "genero", "identidade de genero", "transgenero", "orientacao sexual", "sexo", "lgbt", "lgbtqia",
    "idade", "data de nascimento", "nascimento", "nasceu", "estado civil", "casado", "casada", "solteiro", "solteira",
    "filho", "filhos", "dependentes", "religiao", "religioso", "antecedentes criminais", "criminal",
    "cpf", "rg", "cnh", "documento", "documentos", "passaporte", "declaro", "declaracao", "veracidade",
    "verdadeiras", "verdadeiro", "consentimento", "consinto", "consentir", "autorizo", "autorizacao", "concordo", "lgpd",
    "termo de uso", "termos de uso", "ciente",
    "quantos anos voce tem", "preto", "preta", "branca", "afrodescendente", "mulher", "homem", "gestante", "gravida",
    "laudo", "cid", "doenca", "nacionalidade",
    # English. "age" alone is left out (it matches technical text such as "stage/age"), so only the personal phrases are listed.
    "disability", "disabled", "race", "ethnicity", "gender", "veteran", "your age", "how old are you", "date of birth",
    "pregnant", "criminal record",
)
# Regex terms, also matched as whole words ("maior de 18 anos"); "anos" alone is never sensitive.
SENSITIVE_PATTERNS = (r"maior de \d+ anos",)
_SENSITIVE = re.compile(
    r"\b(?:" + "|".join([re.escape(term) for term in SENSITIVE_TERMS] + list(SENSITIVE_PATTERNS)) + r")\b"
)


def is_sensitive(label):
    return bool(_SENSITIVE.search(normalize_label(label or "")))


def validate_text(text, profile_text):
    if not isinstance(text, str) or not text.strip():
        return None
    if set(_NUMBERS.findall(text)) - set(_NUMBERS.findall(profile_text)):
        return None
    return text


def validate_answer(answer, profile_text, options=None):
    if not isinstance(answer, str) or len(answer) > 1000:
        return None
    if options and answer in options:
        return answer  # the option comes from Gupy itself, not from the model
    return validate_text(answer, profile_text)
