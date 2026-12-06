"""Registry of available job sources."""
from bot.sources.base import JobSource
from bot.sources.email_manual.source import EmailManualSource
from bot.sources.linkedin.source import LinkedInSource
from bot.sources.indeed.source import IndeedSource
from bot.sources.glassdoor.source import GlassdoorSource
from bot.sources.gupy.source import GupySource

ALL_SOURCES: list[JobSource] = [LinkedInSource(), IndeedSource(), GlassdoorSource(), GupySource(), EmailManualSource()]
_BY_NAME = {source.name: source for source in ALL_SOURCES}


def enabled_sources(config: dict) -> list[JobSource]:
    return [source for source in ALL_SOURCES if source.is_enabled(config)]


def source_of(project: dict) -> JobSource | None:
    return _BY_NAME.get(project.get("source"))


def source_for_id(project_id: str) -> JobSource | None:
    return next((source for source in ALL_SOURCES if source.owns_id(project_id)), None)
