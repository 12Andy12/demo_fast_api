from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SETTINGS_FILE_NAME = "settings.yaml"
CONFIG_DIR = PROJECT_ROOT / "configurations"
CONFIG_DIR.mkdir(exist_ok=True)
LOGS_DIR = PROJECT_ROOT / "logs"
LOGS_DIR.mkdir(exist_ok=True)
