from utils.config_loader import RESERVED_SSH_KEYS
from utils.targets import ssh_targets, get_all_targets, is_ping_only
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
    Возвращает (target_name, host, expected_LTE_modem) для таргетов,
    у которых в конфиге есть expected_LTE_modem.
    Один тест на таргет.
    """
    ssh = config.get("ssh", {})
    seen_hosts: set[str] = set()
    result = []

    for name, cfg in ssh.items():
        if name in RESERVED_SSH_KEYS or not isinstance(cfg, dict) or is_ping_only(cfg):
            continue
        if not cfg.get("host"):
            continue

        expected = cfg.get("expected_LTE_modem")
        if expected is None:
            continue

        host = cfg["host"]
        if host not in seen_hosts:
            seen_hosts.add(host)
            result.append((name, host, expected))

    return result


def collect_wifi_adapter_targets(config: dict) -> list[tuple[str, str, int, dict]]:
    ssh = config.get("ssh", {})
    seen_hosts: set[str] = set()
    result = []

    for name, cfg in ssh.items():
        if name in RESERVED_SSH_KEYS or not isinstance(cfg, dict) or is_ping_only(cfg):
            continue
        if not cfg.get("host"):
            continue

        expected = cfg.get("expected_wifi_adapter")
        if expected is None:
            continue

        host = cfg["host"]
        if host not in seen_hosts:
            seen_hosts.add(host)
            result.append((name, host, int(expected), cfg))

    return result
