from models.Interface import Interface
from utils.config_loader import load_config, RESERVED_SSH_KEYS

def ssh_targets(config: dict | None = None) -> dict:
    cfg = config if config is not None else load_config()
    return {k: v for k, v in cfg["ssh"].items() if k not in RESERVED_SSH_KEYS}

def get_all_targets(config: dict | None = None) -> dict:
    return {
        k: v for k, v in ssh_targets(config).items()
        if isinstance(v, dict) and "host" in v
    }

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

def load_interfaces(config: dict | None = None) -> list[Interface]:
    return [
        _parse_interface(name, iface)
        for name, target in ssh_targets(config).items()
        for iface in target.get("interfaces", [])
    ]

def load_interfaces_for_target(target_name: str, config: dict | None = None) -> list[Interface]:
    targets = ssh_targets(config)
    if target_name not in targets:
        return []
    return [_parse_interface(target_name, i) for i in targets[target_name].get("interfaces", [])]