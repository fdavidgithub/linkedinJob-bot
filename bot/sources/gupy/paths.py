"""Light module with the Gupy session path (no heavy imports; used by scripts)."""
import os

GUPY_AUTH_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "data", "gupy_auth_state.json")
