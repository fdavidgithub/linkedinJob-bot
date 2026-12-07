"""LinkedIn job source."""
from bot.logger_setup import get_logger
from bot import ai_writer, email_sender, filter as job_filter, profile, resume, telegram_api
from bot.sources.linkedin import answers, apply_form, client, store, views
from bot.sources.jobboard.source import JobBoardSource


log = get_logger(__name__)


class LinkedInSource(JobBoardSource):
    pass
