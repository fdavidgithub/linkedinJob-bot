from datetime import datetime, timezone

import pytest

from bot.filter import is_match

NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
BASE = {"title": "Senior Python Developer", "description": "Python remote", "company": "Acme", "published_at": "2026-12-05", "workplace_type": "remote", "employment_type": "fulltime", "seniority": "senior", "salary_min": 10000, "currency": "BRL"}


@pytest.mark.parametrize("filters,expected", [
    ({}, True), ({"max_age_hours": 12}, False), ({"require_all": ["python", "java"]}, False),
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
