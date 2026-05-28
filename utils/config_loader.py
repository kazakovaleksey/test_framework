import os
from pathlib import Path

import yaml
import pytest

from models.Interface import Interface
from utils.logger import logger

RESERVED_SSH_KEYS = {"jump", "verify_host_key"}
DEFAULT_CONFIG_PATH = "config/host.yaml"


def config_path() -> Path:
    return Path(os.environ.get("CONFIG_PATH", DEFAULT_CONFIG_PATH))


def load_config() -> dict:
    path = config_path()
    if not path.exists():
        raise FileNotFoundError(f"Конфиг не найден: {path.resolve()}")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def ssh_targets(config: dict | None = None) -> dict:
    cfg = config if config is not None else load_config()
    return {k: v for k, v in cfg["ssh"].items() if k not in RESERVED_SSH_KEYS}


def _parse_interface(target_name: str, item: dict) -> Interface:
    mask = item.get("mask")
    if mask is not None:
        mask = int(mask)
    return Interface(
        name=item["name"],
        ifname=item["ifname"],
        target=target_name,
        mtu=item.get("mtu", 1500),
        ip=item.get("ip"),
        mask=mask,
    )


def load_interfaces(config: dict | None = None) -> list[Interface]:
    result: list[Interface] = []
    for target_name, target in ssh_targets(config).items():
        for item in target.get("interfaces", []):
            result.append(_parse_interface(target_name, item))
    return result


def load_interfaces_for_target(target_name: str, config: dict | None = None) -> list[Interface]:
    targets = ssh_targets(config)
    if target_name not in targets:
        return []
    return [
        _parse_interface(target_name, item)
        for item in targets[target_name].get("interfaces", [])
    ]


def collect_ping_params(config=None):
    return [
        (target_name, target["host"])
        for target_name, target in ssh_targets(config).items()
    ]


def collect_iperf_pairs(config: dict) -> list:
    """
    Собирает все возможные пары для iperf тестирования.
    Таргеты находятся внутри секции ssh.
    """
    pairs = []

    # Получаем таргеты из секции ssh (исключая jump)
    ssh_section = config.get("ssh", {})
    targets = {}
    for key, value in ssh_section.items():
        if key != "jump" and isinstance(value, dict) and "host" in value:
            targets[key] = value

    logger.info(f"Найдены таргеты для iperf: {list(targets.keys())}")

    target_list = list(targets.items())
    for i, (name1, cfg1) in enumerate(target_list):
        for j, (name2, cfg2) in enumerate(target_list):
            if i != j:  # Не тестируем хост сам с собой
                pairs.append((name1, cfg1, name2, cfg2))

    logger.info(f"Сформировано пар для тестирования: {len(pairs)}")
    return pairs


def collect_iperf_params(config: dict) -> list[tuple[str, str, str, dict]]:
    """
    Собирает параметры для iperf тестов из конфига.
    Таргеты находятся внутри секции ssh.
    Возвращает список: (target_name, server_ip, client_ip, interfaces_info)
    """
    params = []

    # Получаем таргеты из секции ssh (исключая jump)
    ssh_section = config.get("ssh", {})
    targets = {}
    for key, value in ssh_section.items():
        if key != "jump" and isinstance(value, dict):
            targets[key] = value

    for target_name, target_cfg in targets.items():
        if "interfaces" not in target_cfg:
            continue

        # Для каждого интерфейса создаем тест
        for iface in target_cfg["interfaces"]:
            # Получаем IP интерфейса если есть
            iface_ip = iface.get("ip")
            if not iface_ip:
                # Если IP не указан, используем host
                iface_ip = target_cfg["host"]

            params.append((
                target_name,
                iface_ip,  # server_ip
                target_cfg["host"],  # client_ip
                {
                    "name": target_name,
                    "host": target_cfg["host"],
                    "port": target_cfg.get("port", 22),
                    "user": target_cfg.get("user", "root"),
                    "interfaces": target_cfg["interfaces"]
                }
            ))

    return params


def get_all_targets(config: dict) -> dict:
    """
    Возвращает все таргеты (lte1, lte2, nvme1 и т.д.)
    Они находятся внутри секции ssh
    """
    ssh_section = config.get("ssh", {})

    # Исключаем jump хост, оставляем только таргеты
    targets = {}
    for key, value in ssh_section.items():
        if key != "jump" and isinstance(value, dict) and "host" in value:
            targets[key] = value

    return targets