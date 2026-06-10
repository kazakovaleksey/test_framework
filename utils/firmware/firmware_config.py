import os
from pathlib import Path

import yaml

DEFAULT_FIRMWARE_CONFIG_PATH = "config/firmware.yaml"


def firmware_config_path() -> Path:
    return Path(os.environ.get("FIRMWARE_CONFIG_PATH", DEFAULT_FIRMWARE_CONFIG_PATH))


def load_firmware_config() -> dict:
    path = firmware_config_path()
    if not path.exists():
        raise FileNotFoundError(f"Firmware конфиг не найден: {path.resolve()}")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def get_jump_config(firmware_cfg: dict) -> dict:
    """
    Возвращает секцию jump с общими настройками для jump-хоста.
    """
    return firmware_cfg.get("jump", {})


def get_upgrade_tool_dir(firmware_cfg: dict) -> str:
    """Путь к upgrade_tool на jump-хосте."""
    return get_jump_config(firmware_cfg).get("upgrade_tool_dir", "/opt/upgrade_tool")


def get_firmware_tmp_dir(firmware_cfg: dict) -> str:
    """Путь для временных файлов прошивки на jump-хосте."""
    return get_jump_config(firmware_cfg).get("firmware_tmp_dir", "/tmp/firmware_update")


def get_firmware_targets(firmware_cfg: dict) -> list[tuple[str, dict]]:
    """
    Возвращает список (target_name, target_firmware_cfg)
    для всех секций в firmware.yaml (кроме секции "jump").
    """
    return [
        (name, cfg)
        for name, cfg in firmware_cfg.items()
        if isinstance(cfg, dict) and name != "jump"
    ]