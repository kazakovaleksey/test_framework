import os
from pathlib import Path

import yaml

from utils.config_loader import selected_cbu

DEFAULT_FIRMWARE_CONFIG_PATH = "config/firmware.yaml"
FIRMWARE_UPDATE_MODES = {"USB", "OTA"}


def firmware_config_path() -> Path:
    return Path(os.environ.get("FIRMWARE_CONFIG_PATH", DEFAULT_FIRMWARE_CONFIG_PATH))


def load_firmware_config() -> dict:
    path = firmware_config_path()
    if not path.exists():
        raise FileNotFoundError(f"Firmware конфиг не найден: {path.resolve()}")
    with path.open(encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    profiles = cfg.get("profiles")
    if not isinstance(profiles, dict):
        return cfg

    profile_name = str(cfg.get("active_cbu") or selected_cbu())
    profile = profiles.get(profile_name)
    if not isinstance(profile, dict):
        known = ", ".join(sorted(str(name) for name in profiles.keys()))
        raise ValueError(f"Firmware profile '{profile_name}' not found. Known profiles: {known}")

    result = {"jump": cfg.get("jump", {})}
    result.update(profile)
    return result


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


def _normalized_update_mode(mode: str) -> str:
    normalized = mode.upper()
    if normalized not in FIRMWARE_UPDATE_MODES:
        known = ", ".join(sorted(FIRMWARE_UPDATE_MODES))
        raise ValueError(f"Unknown firmware update mode '{mode}'. Known modes: {known}")
    return normalized


def get_mode_img_zip(target_cfg: dict, mode: str) -> str | None:
    normalized = _normalized_update_mode(mode)
    return target_cfg.get(f"img_zip_{normalized}") or target_cfg.get("img_zip")


def get_mode_expected_version(target_cfg: dict, mode: str) -> str | None:
    normalized = _normalized_update_mode(mode)
    return target_cfg.get(f"expected_version_{normalized}") or target_cfg.get("expected_version")
