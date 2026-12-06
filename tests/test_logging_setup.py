import subprocess
import sys
import textwrap

from tests.conftest import ROOT

SCRIPT = textwrap.dedent("""
    import logging, os, sys
    sys.path.insert(0, sys.argv[1])
    from bot import logger_setup
    logger_setup.LOG_DIR = sys.argv[2]
    import bot.sources.linkedin.client as client
    import bot.sources.linkedin.source as source
    import bot.dry_run as dry_run
    import bot.ai_writer as ai_writer
    import bot.profile as profile
    import bot.resume as resume
    import bot.filter as job_filter
    for module in (client, source, dry_run, ai_writer, profile, resume, job_filter):
        module_log = getattr(module, "log", None)
        if module_log is not None:
            module_log.info("INFO from %s", module.__name__)
    client.log.warning("token bot123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ leaked")
    logging.getLogger("jobspy.linkedin").info("jobspy info noise")
    logging.getLogger("jobspy.linkedin").warning("jobspy warning visible")
    for handler in logging.getLogger().handlers + logger_setup._handlers:
        handler.flush()
""")


def test_linkedin_module_logs_reach_shared_handlers_once(tmp_path):
    proc = subprocess.run([sys.executable, "-c", SCRIPT, ROOT, str(tmp_path)], capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert proc.returncode == 0, proc.stderr
    content = (tmp_path / "bot.log").read_text(encoding="utf-8")
    for name in ("bot.sources.linkedin.client", "bot.sources.linkedin.source", "bot.dry_run"):
        assert content.count(f"INFO from {name}") == 1, content
        assert proc.stderr.count(f"INFO from {name}") == 1, proc.stderr
    assert "ABCDEFGHIJKLMNOPQRSTUVWXYZ" not in content and "bot123456:***" in content
    assert "jobspy info noise" not in content + proc.stderr
    assert "jobspy warning visible" in proc.stderr
