import os
from pathlib import Path

import yaml


DEFAULT_CONFIG_PATH = "config/host.yaml"
DEFAULT_INTERFACES_CONFIG_PATH = "config/interfaces.yaml"
RESERVED_SSH_KEYS = {"jump", "jumps", "verify_host_key"}


def config_path() -> Path:
    return Path(os.environ.get("CONFIG_PATH", DEFAULT_CONFIG_PATH))


def interfaces_config_path() -> Path:
    return Path(os.environ.get("INTERFACES_CONFIG_PATH", DEFAULT_INTERFACES_CONFIG_PATH))


def load_config() -> dict:
    path = config_path()
    if not path.exists():
        raise FileNotFoundError(f"Config not found: {path.resolve()}")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_interfaces_config() -> dict:
    path = interfaces_config_path()
    if not path.exists():
        raise FileNotFoundError(f"Interfaces config not found: {path.resolve()}")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
