from utils.config_loader import RESERVED_SSH_KEYS
from utils.connectivity.models import ConnectivityTarget
from utils.logger import logger
from utils.targets import get_all_targets, is_ping_only, ssh_targets


def collect_ping_params(config: dict) -> list[tuple[str, str]]:
    return [
        (name, cfg["host"])
        for name, cfg in ssh_targets(config).items()
    ]


def collect_iperf_pairs(config: dict) -> list[tuple[str, str]]:
    targets = list(get_all_targets(config).keys())
    logger.info(f"Found iperf targets: {targets}")
    pairs = [(a, b) for a in targets for b in targets if a != b]
    logger.info(f"Generated iperf pairs: {len(pairs)}")
    return pairs


def _checks(cfg: dict, section: str) -> dict:
    checks = cfg.get("checks", {})
    if not isinstance(checks, dict):
        return {}
    section_cfg = checks.get(section, {})
    return section_cfg if isinstance(section_cfg, dict) else {}


def _all_checks(cfg: dict) -> dict:
    checks = cfg.get("checks", {})
    result = dict(checks) if isinstance(checks, dict) else {}

    def section(name: str) -> dict:
        value = result.get(name)
        if not isinstance(value, dict):
            value = {}
            result[name] = value
        return value

    legacy_lte_modems = cfg.get("expected_LTE_modem")
    if legacy_lte_modems is not None:
        section("lte").setdefault("modems", legacy_lte_modems)

    legacy_wifi_adapters = cfg.get("expected_wifi_adapter")
    if legacy_wifi_adapters is not None:
        section("wifi").setdefault("adapters", legacy_wifi_adapters)

    legacy_wifi_txpower = cfg.get("expected_wifi_txpower_dbm")
    if legacy_wifi_txpower is not None:
        section("wifi").setdefault("txpower_dbm", legacy_wifi_txpower)

    legacy_hsm_available = cfg.get("expected_HSM_available")
    if legacy_hsm_available is not None:
        section("hsm").setdefault("available", legacy_hsm_available)

    return result


def _expected(cfg: dict, section: str, key: str, legacy_key: str):
    return _checks(cfg, section).get(key, cfg.get(legacy_key))


def _iter_target_configs(config: dict):
    for name, cfg in config.get("ssh", {}).items():
        if name in RESERVED_SSH_KEYS or not isinstance(cfg, dict) or is_ping_only(cfg):
            continue
        if not cfg.get("host"):
            continue
        yield name, cfg


def _collect_targets_with_expected(
    config: dict,
    *,
    section: str,
    key: str,
    legacy_key: str,
) -> list[ConnectivityTarget]:
    seen_hosts: set[str] = set()
    result: list[ConnectivityTarget] = []

    for name, cfg in _iter_target_configs(config):
        expected = _expected(cfg, section, key, legacy_key)
        if expected is None:
            continue

        host = cfg["host"]
        if host in seen_hosts:
            continue
        seen_hosts.add(host)

        result.append(
            ConnectivityTarget(
                name=name,
                host=host,
                config=cfg,
                checks=_all_checks(cfg),
            )
        )

    return result


def collect_usb_modem_targets(config: dict) -> list[ConnectivityTarget]:
    return _collect_targets_with_expected(
        config,
        section="lte",
        key="modems",
        legacy_key="expected_LTE_modem",
    )


def collect_wifi_adapter_targets(config: dict) -> list[ConnectivityTarget]:
    return _collect_targets_with_expected(
        config,
        section="wifi",
        key="adapters",
        legacy_key="expected_wifi_adapter",
    )


def collect_hsm_targets(config: dict) -> list[ConnectivityTarget]:
    targets = _collect_targets_with_expected(
        config,
        section="hsm",
        key="available",
        legacy_key="expected_HSM_available",
    )
    return [target for target in targets if target.check("hsm").get("available")]
