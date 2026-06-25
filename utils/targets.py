from utils.config_loader import load_config, load_interfaces_config, RESERVED_SSH_KEYS
from utils.connectivity.models import Interface


def ssh_targets(config: dict | None = None) -> dict:
    cfg = config if config is not None else load_config()
    return {k: v for k, v in cfg["ssh"].items() if k not in RESERVED_SSH_KEYS}


def is_ping_only(cfg: dict) -> bool:
    return bool(cfg.get("ping_only", False))


def get_all_targets(config: dict | None = None) -> dict:
    return {
        k: v for k, v in ssh_targets(config).items()
        if isinstance(v, dict) and "host" in v and not is_ping_only(v)
    }


def _active_interfaces_profile(interfaces_config: dict | None = None) -> dict:
    cfg = interfaces_config if interfaces_config is not None else load_interfaces_config()
    active_profile = cfg.get("active_profile")
    profiles = cfg.get("profiles", {})
    if not active_profile:
        raise ValueError("active_profile is not set in interfaces config")
    if active_profile not in profiles:
        raise ValueError(f"Interfaces profile '{active_profile}' not found")
    return profiles[active_profile] or {}


def _parse_interface(target_name: str, item: dict) -> Interface:
    mask = item.get("mask")
    return Interface(
        name=item["name"],
        ifname=item["ifname"],
        target=target_name,
        mtu=item.get("mtu", 1500),
        ip=item.get("ip"),
        mask=int(mask) if mask is not None else None,
    )


def load_interfaces(config: dict | None = None, interfaces_config: dict | None = None) -> list[Interface]:
    targets = get_all_targets(config)
    profile = _active_interfaces_profile(interfaces_config)
    return [
        _parse_interface(name, iface)
        for name in targets
        for iface in profile.get(name, [])
    ]


def load_interfaces_for_target(
    target_name: str,
    config: dict | None = None,
    interfaces_config: dict | None = None,
) -> list[Interface]:
    targets = get_all_targets(config)
    if target_name not in targets:
        return []
    profile = _active_interfaces_profile(interfaces_config)
    return [_parse_interface(target_name, i) for i in profile.get(target_name, [])]
