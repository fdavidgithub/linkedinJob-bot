"""Run source simulations without application delivery."""
import argparse
import json
import os
import random
import sys
import threading
import time
from contextlib import ExitStack

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright
from bot import main as bot_main, notifier
from bot.logger_setup import get_logger
from bot.sources import registry

log = get_logger(__name__)
SEEN_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "dry_run_seen.json")
_LOCK = threading.Lock()


def load_seen():
    with _LOCK:
        try:
            with open(SEEN_PATH, encoding="utf-8") as stream:
                return set(json.load(stream))
        except FileNotFoundError:
            return set()


def save_seen(seen):
    with _LOCK:
        os.makedirs(os.path.dirname(SEEN_PATH), exist_ok=True)
        temporary = SEEN_PATH + ".tmp"
        with open(temporary, "w", encoding="utf-8") as stream:
            json.dump(sorted(seen), stream, ensure_ascii=False, indent=2)
        os.replace(temporary, SEEN_PATH)


def main():
    parser = argparse.ArgumentParser(description="Simulate job monitoring")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args()
    load_dotenv()
    config = bot_main.load_config()
    sources = registry.enabled_sources(config)
    seen = load_seen()
    notifier.notify_bot_status("started", simulated=True)
    stack = ExitStack()
    browser = None
    try:
        browser_sources = [source for source in sources if source.supports_dry_run and source.needs_browser]
        if browser_sources:
            try:
                playwright = stack.enter_context(sync_playwright())
                browser = playwright.chromium.launch(headless=args.headless)
                for source in browser_sources:
                    try:
                        source.start(browser)
                    except Exception:
                        log.exception('Could not start simulation source %s', source.name)
            except Exception as exc:
                log.warning('Could not open browser for simulation: %s', exc)
        while True:
            for source in sources:
                if not source.supports_dry_run:
                    log.info("Source %s has no simulation mode, skipped", source.name)
                    continue
                try:
                    source.simulate_cycle(config, seen, not args.no_resume)
                except Exception:
                    log.exception("Simulation failed for %s", source.name)
            save_seen(seen)
            if args.once:
                break
            time.sleep(random.uniform(int(os.environ.get("CHECK_INTERVAL_MIN_SECONDS", 180)), int(os.environ.get("CHECK_INTERVAL_MAX_SECONDS", 420))))
    except KeyboardInterrupt:
        pass
    finally:
        if browser is not None:
            browser.close()
        stack.close()
        notifier.notify_bot_status("stopped", simulated=True)


if __name__ == "__main__":
    main()
