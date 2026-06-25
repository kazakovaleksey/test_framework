import os
from pathlib import Path

import yaml


DEFAULT_CONFIG_PATH = "config/host.yaml"
DEFAULT_INTERFACES_CONFIG_PATH = "config/interfaces.yaml"
DEFAULT_USB_SERIAL_CONFIG_PATH = "config/usb_serial.yaml"
DEFAULT_TEST_SETTINGS_CONFIG_PATH = "config/test_settings.yaml"
RESERVED_SSH_KEYS = {"jump", "jumps", "verify_host_key"}


def config_path() -> Path:
    return Path(os.environ.get("CONFIG_PATH", DEFAULT_CONFIG_PATH))


def interfaces_config_path() -> Path:
    return Path(os.environ.get("INTERFACES_CONFIG_PATH", DEFAULT_INTERFACES_CONFIG_PATH))


def usb_serial_config_path() -> Path:
    return Path(os.environ.get("USB_SERIAL_CONFIG_PATH", DEFAULT_USB_SERIAL_CONFIG_PATH))


def test_settings_config_path() -> Path:
    return Path(
        os.environ.get(
            "TEST_SETTINGS_CONFIG_PATH",
            os.environ.get("POWER_REBOOT_CONFIG_PATH", DEFAULT_TEST_SETTINGS_CONFIG_PATH),
        )
    )


def load_yaml_file(path: Path, *, description: str) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"{description} not found: {path.resolve()}")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def selected_cbu(config: dict | None = None) -> str:
    cfg = config if config is not None else load_yaml_file(config_path(), description="Config")
    return str(cfg.get("active_cbu") or "cbu1_1")


def load_config() -> dict:
    cfg = load_yaml_file(config_path(), description="Config")
    active_cbu = selected_cbu(cfg)
    cfg["ssh"] = load_active_ssh_config(cfg, active_cbu)
    cfg["usb_serial"] = load_usb_serial_config()
    cfg["test_settings"] = load_test_settings_config()
    cfg["power_reboot"] = cfg["test_settings"]
    return cfg


def load_interfaces_config() -> dict:
    return load_yaml_file(interfaces_config_path(), description="Interfaces config")


def load_usb_serial_config(active_cbu: str | None = None) -> dict:
    cfg = load_yaml_file(usb_serial_config_path(), description="USB serial config")
    return load_profiled_config_if_present(
        cfg,
        active_cbu or selected_cbu(),
        description="USB serial",
    )


def load_test_settings_config(active_cbu: str | None = None) -> dict:
    cfg = load_yaml_file(test_settings_config_path(), description="Test settings config")
    return load_profiled_config_if_present(
        cfg,
        active_cbu or selected_cbu(),
        description="Test settings",
    )


def load_power_reboot_config(active_cbu: str | None = None) -> dict:
    return load_test_settings_config(active_cbu)


def load_active_ssh_config(cfg: dict, active_cbu: str) -> dict:
    ssh = cfg.get("ssh", {})
    profiles = ssh.get("profiles")
    if not isinstance(profiles, dict):
        return ssh

    profile = profiles.get(active_cbu)
    if not isinstance(profile, dict):
        known = ", ".join(sorted(str(name) for name in profiles.keys()))
        raise ValueError(f"SSH profile '{active_cbu}' not found. Known profiles: {known}")

    common = ssh.get("common", {})
    if not isinstance(common, dict):
        common = {}

    active_ssh = dict(common)
    active_ssh.update(profile)
    return active_ssh


def load_profiled_config_if_present(cfg: dict, profile_name: str, *, description: str) -> dict:
    profiles = cfg.get("profiles")
    if profiles is None:
        return cfg
    if not isinstance(profiles, dict):
        return cfg
    profile = profiles.get(profile_name)
    if not isinstance(profile, dict):
        known = ", ".join(sorted(str(name) for name in profiles.keys()))
        raise ValueError(f"{description} profile '{profile_name}' not found. Known profiles: {known}")
    return profile
