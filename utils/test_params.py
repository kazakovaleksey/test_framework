from utils.config_loader import RESERVED_SSH_KEYS
from utils.targets import ssh_targets, get_all_targets
from utils.logger import logger

def collect_ping_params(config: dict) -> list[tuple[str, str]]:
    return [
        (name, cfg["host"])
        for name, cfg in ssh_targets(config).items()
    ]

def collect_iperf_pairs(config: dict) -> list[tuple[str, str]]:
    """Возвращает пары (server_name, client_name) для parametrize."""
    targets = list(get_all_targets(config).keys())
    logger.info(f"Найдены таргеты для iperf: {targets}")
    pairs = [(a, b) for a in targets for b in targets if a != b]
    logger.info(f"Сформировано пар: {len(pairs)}")
    return pairs

def collect_usb_modem_targets(config: dict) -> list[tuple[str, str, int]]:
    """
    Возвращает (target_name, host, expected_modems) для таргетов,
    у которых в interfaces есть хотя бы один интерфейс с "usb_modem" в имени.

    expected_modems = количество интерфейсов с "usb_modem" в этом таргете.
    Один тест на таргет.
    """
    ssh = config.get("ssh", {})
    seen_hosts: set[str] = set()
    result = []

    for name, cfg in ssh.items():
        if name in RESERVED_SSH_KEYS or not isinstance(cfg, dict):
            continue
        if not cfg.get("host"):
            continue

        interfaces = cfg.get("interfaces", [])
        if not isinstance(interfaces, list):
            continue

        usb_modem_count = 0
        for iface in interfaces:
            if not isinstance(iface, dict):
                continue
            iface_name = iface.get("name", "")
            if "usb_modem" in iface_name.lower():
                usb_modem_count += 1

        if usb_modem_count > 0:
            host = cfg["host"]
            if host not in seen_hosts:
                seen_hosts.add(host)
                # (target_name, host, expected_modems)
                result.append((name, host, usb_modem_count))

    return result
