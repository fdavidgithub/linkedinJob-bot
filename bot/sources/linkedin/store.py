"""LinkedIn storage compatibility facade."""
import sys
from types import ModuleType
from bot.sources.jobboard import store as _common

_ROOT = _common._ROOT
fingerprint = _common.fingerprint
_store = _common.JobStore("linkedin")

class _Facade(ModuleType):
    def __getattr__(self, name):
        return getattr(_store, name)

    def __setattr__(self, name, value):
        if hasattr(_store, name):
            setattr(_store, name, value)
        else:
            super().__setattr__(name, value)

sys.modules[__name__].__class__ = _Facade
