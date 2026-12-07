"""Compatibility facade for the shared JobSpy adapter."""
import sys
from types import ModuleType
from bot.logger_setup import get_logger
from bot.sources.jobboard import jobspy_client as _common

log = get_logger(__name__)

class _Facade(ModuleType):
    def __getattr__(self, name):
        return getattr(_common, name)

    def __setattr__(self, name, value):
        if hasattr(_common, name) and name != "log":
            setattr(_common, name, value)
        else:
            super().__setattr__(name, value)

sys.modules[__name__].__class__ = _Facade
