"""
config package
==============
Central configuration for Dhatu Bodh EDAX & rule engine settings.
"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Rule engine defaults
RULE_ENGINE_DIR = BASE_DIR / "rule_engine"
RULES_DIR = RULE_ENGINE_DIR / "rules"
RULES_FILE = RULES_DIR / "rules.json"
RULE_CONFIDENCE_THRESHOLD = 0.40
RULE_MIN_SUPPORT = 3
RULE_ENGINE_VERSION = "1.0.0"

# Target column for dataset evaluation
TARGET_COLUMN = "ComponentName"
ID_COLUMNS = ["Sr No.", "Spectrum", "Fe", "C", "O"]
