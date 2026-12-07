from datetime import datetime, timezone

import pytest

from bot.filter import is_match

NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
BASE = {"title": "Senior Python Developer", "description": "Python remote", "company": "Acme", "published_at": "2026-12-05", "workplace_type": "remote", "employment_type": "fulltime", "seniority": "senior", "salary_min": 10000, "currency": "BRL"}


@pytest.mark.parametrize("filters,expected", [
    ({}, True), ({"max_age_hours": 12}, True), ({"require_all": ["python", "java"]}, False),
    ({"require_any": ["java", "python"]}, True), ({"require_any": ["java"]}, False),
    ({"exclude_keywords": ["python"]}, False), ({"exclude_companies": ["acme"]}, False),
    ({"remote_only": True}, True), ({"workplace_types": ["hybrid"]}, False),
    ({"employment_types": ["contract"]}, False), ({"seniority": ["junior"]}, False),
    ({"min_salary": 12000, "min_salary_currency": "BRL"}, False),
    ({"min_salary": 12000, "min_salary_currency": "USD"}, True),
])
def test_filter_rules(filters, expected):
    assert is_match(BASE, filters, NOW)[0] is expected


def test_unknown_workplace_respects_setting():
    job = {**BASE, "workplace_type": None}
    assert is_match(job, {"remote_only": True}, NOW)[0]
    assert not is_match(job, {"remote_only": True, "accept_unknown_workplace": False}, NOW)[0]


def test_combined_filters_require_all_rules():
    filters = {"require_all": ["python"], "require_any": ["developer", "java"], "remote_only": True, "employment_types": ["full"], "seniority": ["senior"]}
    assert is_match(BASE, filters, NOW)[0]
    assert not is_match({**BASE, "workplace_type": "hybrid"}, filters, NOW)[0]


def test_salary_filter_ignores_unknown_salary_and_unknown_workplace():
    filters = {"min_salary": 20000, "min_salary_currency": "BRL"}
    assert is_match({**BASE, "salary_min": None, "salary_max": None}, filters, NOW)[0]
    assert is_match({**BASE, "workplace_type": None}, {"workplace_types": ["onsite"]}, NOW)[0]


def test_max_age_uses_day_granularity():
    old = {**BASE, "published_at": "2026-12-03"}
    assert not is_match(old, {"max_age_hours": 24}, NOW)[0]
    assert is_match({**BASE, "published_at": "2026-12-04"}, {"max_age_hours": 24}, NOW)[0]
    assert is_match({**BASE, "published_at": "2026-12-06"}, {"max_age_hours": 24}, NOW)[0]
    assert is_match({**BASE, "published_at": "2026-12-05"}, {"max_age_hours": 1}, NOW)[0]


@pytest.mark.parametrize("interval,amount,expected", [
    ("yearly", 120000, True), ("yearly", 60000, False), ("hourly", 100, True), ("hourly", 50, False),
    ("daily", 600, True), ("daily", 300, False), ("weekly", 3000, True), ("weekly", 2000, False),
    ("monthly", 12000, True), (None, 12000, True), ("unknown", 8000, False),
])
def test_min_salary_is_normalized_to_monthly(interval, amount, expected):
    job = {**BASE, "salary_min": amount, "salary_max": None, "salary_interval": interval}
    assert is_match(job, {"min_salary": 10000, "min_salary_currency": "BRL"}, NOW)[0] is expected


@pytest.mark.parametrize("location,countries,expected", [
    ("São Paulo, SP, Brazil", ["Brasil"], True),
    ("Campinas, SP, Brasil", ["brazil"], True),
    ("New York, NY, USA", ["Brasil"], False),
    ("Austin, Texas, United States", ["Brasil"], False),
    ("Austin, Texas, Estados Unidos", ["USA"], True),
    ("Remote, EUA", ["united states"], True),
    ("Brasil", ["Brasil", "Portugal"], True),
    ("Campinas", ["Brasil"], True),
    (None, ["Brasil"], True),
    ("New York, NY, USA", [], True),
    ("New York, NY, USA", None, True),
])
def test_countries_filter(location, countries, expected):
    assert is_match({**BASE, "location": location}, {"countries": countries}, NOW)[0] is expected


def test_countries_filter_does_not_exempt_remote_jobs():
    job = {**BASE, "workplace_type": "remote", "location": "United States"}
    assert is_match(job, {"countries": ["Brasil"]}, NOW) == (False, "país incompatível")


def test_countries_string_is_a_single_item_list():
    assert is_match({**BASE, "location": "Lisboa, Portugal"}, {"countries": "Brasil"}, NOW) == (False, "país incompatível")
    assert is_match({**BASE, "location": "Campinas, Brazil"}, {"countries": "Brasil"}, NOW)[0]


@pytest.mark.parametrize("location,countries,expected", [
    ("London, UK", ["United Kingdom"], True), ("London, United Kingdom", ["UK"], True),
    ("London, UK", ["Reino Unido"], True), ("London, UK", ["Brasil"], False),
    ("Madrid, Espanha", ["Spain"], True), ("Madrid, Spain", ["Espanha"], True),
    ("Cidade do México, México", ["Mexico"], True), ("Berlin, Germany", ["Alemanha"], True),
    ("Paris, França", ["Brazil"], False), ("Amsterdam, Países Baixos", ["Holanda"], True),
    ("Tokyo, Japão", ["Japan"], True), ("Toronto, Canadá", ["Canada"], True),
    ("Bogotá, Colômbia", ["colombia"], True), ("Dublin, Irlanda", ["Brazil"], False),
])
def test_countries_aliases(location, countries, expected):
    assert is_match({**BASE, "location": location}, {"countries": countries}, NOW)[0] is expected


def test_global_exclude_companies_merges_with_source_list():
    from bot.filter import effective_filters
    config = {"global_filters": {"exclude_companies": ["Robert Half"]}}
    merged = effective_filters({"exclude_companies": ["Hays"], "remote_only": True}, config)
    assert merged == {"exclude_companies": ["Hays", "Robert Half"], "remote_only": True}
    assert is_match({**BASE, "company": "Robert Half Brasil"}, merged, NOW) == (False, "empresa excluída")


def test_global_exclude_companies_accepts_string_and_missing_values():
    from bot.filter import effective_filters
    assert effective_filters({}, {"global_filters": {"exclude_companies": "Hays"}}) == {"exclude_companies": ["Hays"]}
    assert effective_filters({"exclude_companies": "Acme"}, {}) == {"exclude_companies": ["Acme"]}
    assert effective_filters({}, {"global_filters": None}) == {"exclude_companies": []}
