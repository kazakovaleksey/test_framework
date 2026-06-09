import os
from pathlib import Path
import yaml

DEFAULT_CONFIG_PATH = "config/host.yaml"
RESERVED_SSH_KEYS = {"jump", "verify_host_key"}

def config_path() -> Path:
    return Path(os.environ.get("CONFIG_PATH", DEFAULT_CONFIG_PATH))

def load_config() -> dict:
    path = config_path()
    if not path.exists():
        raise FileNotFoundError(f"Конфиг не найден: {path.resolve()}")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)