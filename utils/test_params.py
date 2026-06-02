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