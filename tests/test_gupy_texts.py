from bot.sources.gupy import texts


def test_number_must_exist_in_profile():
    assert texts.validate_text("Tenho 5 anos", "Python 5 anos") == "Tenho 5 anos"
    assert texts.validate_text("Tenho 9 anos", "Python 5 anos") is None


def test_answer_rejects_empty_and_long_text():
    assert texts.validate_answer("  ", "profile") is None
    assert texts.validate_answer("x" * 1001, "profile") is None


def test_exact_option_skips_the_number_rule():
    options = ["De 11 a 50 funcionários", "Mais de 500"]
    assert texts.validate_answer("De 11 a 50 funcionários", "Python 5 anos", options) == "De 11 a 50 funcionários"
    assert texts.validate_answer("De 11 a 50 funcionários", "Python 5 anos") is None
    assert texts.validate_answer("Cerca de 11 funcionários", "Python 5 anos", options) is None


def test_exact_option_still_respects_length_limit():
    assert texts.validate_answer("x" * 1001, "profile", ["x" * 1001]) is None


import pytest


@pytest.mark.parametrize("label", [
    "Você é pessoa com deficiência (PcD)?", "Qual a sua cor/raça?", "Como você se identifica quanto ao gênero?",
    "Qual a sua orientação sexual?", "Qual a sua idade?", "Data de nascimento", "Estado civil", "Você tem filhos?",
    "Qual a sua religião?", "Possui antecedentes criminais?", "Informe seu CPF", "Número do RG",
    "Declaro que as informações são verdadeiras", "Declaração de veracidade", "Você dá o consentimento para uso dos dados?",
    "Etnia", "Você se considera uma pessoa negra, parda ou indígena?",
])
def test_sensitive_questions_are_detected(label):
    assert texts.is_sensitive(label)


@pytest.mark.parametrize("label", [
    "Qual a sua área de atuação?", "Em qual cidade você mora?", "Quantos anos de experiência com Python?",
    "Por que quer trabalhar aqui?", "Qual o seu nível de inglês?", "Você tem experiência com cores em design?",
])
def test_regular_questions_are_not_sensitive(label):
    assert not texts.is_sensitive(label)


@pytest.mark.parametrize("label", [
    "Quantos anos você tem?", "Você é maior de 18 anos?", "Qual é o seu gênero?", "Do you have a disability?",
    "What is your race?", "Você se considera preto ou branca?", "Você é afrodescendente?", "Você é mulher?",
    "Está gestante?", "Possui laudo médico?", "Informe o CID", "Qual a sua nacionalidade?", "Are you a veteran?",
    "What is your age?", "Date of birth", "Are you pregnant?", "Any criminal record?", "What is your ethnicity?",
    "Qual o seu gender?", "Você é maior de 21 anos de idade?",
])
def test_additional_sensitive_questions_are_detected(label):
    assert texts.is_sensitive(label)


@pytest.mark.parametrize("label", [
    "Quantos anos de experiência com Python?", "Qual sua área de atuação?", "Descreva uma atividade recente",
    "Experiência com stage/age de pipelines?", "Há quantos anos você trabalha com dados?", "Experience with image processing and storage?",
    "Deixe em branco se não se aplica", "Qual seu tempo de casa em anos?",
])
def test_technical_questions_are_not_sensitive_by_the_new_terms(label):
    assert not texts.is_sensitive(label)
