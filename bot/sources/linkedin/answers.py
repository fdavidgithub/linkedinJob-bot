"""LinkedIn answers and application queue compatibility facade."""
import sys
from types import ModuleType
from bot.sources.jobboard import answers as _common

_queue = _common.ApplyQueue("linkedin")

class _Facade(ModuleType):
    def __getattr__(self, name):
        if name == "ANSWERS_PATH":
            return _common.ANSWERS_PATH
        return getattr(_queue, name)

    def __setattr__(self, name, value):
        if name == "ANSWERS_PATH":
            _common.ANSWERS_PATH = value
        elif hasattr(_queue, name):
            setattr(_queue, name, value)
        else:
            super().__setattr__(name, value)

sys.modules[__name__].__class__ = _Facade
