"""Where the translator's data files live (all inside this app's data/ folder)."""
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
PROFILES_DIR = DATA_DIR / "profiles"
PATTERNS_DIR = DATA_DIR / "patterns"
SHARED_PATTERNS = PATTERNS_DIR / "shared.yaml"
GENERIC_PROFILE = PROFILES_DIR / "generic.yaml"
DEFAULT_KB = DATA_DIR / "standards" / "definitions.yaml"
REVIEW_PAGE_TEMPLATES = APP_DIR / "templates" / "translator"
