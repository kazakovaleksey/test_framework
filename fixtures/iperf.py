# fixtures/iperf.py

from dataclasses import dataclass

import allure
import pytest

from utils.targets import ssh_targets
from utils.iperf.iperf_runner import (
    get_iperf_version,
    start_iperf_server,
    stop_iperf_server,
)
from utils.logger import logger

IPERF_SUMMARY_KEY = pytest.StashKey[dict]()


@dataclass(slots=True)
class IperfServerHandle:
    host: str
    user: str
    pid_file: str
    log_file: str
    started: bool
    error: str | None = None

    def require_started(self) -> None:
        if not self.started:
            pytest.fail(self.error or f"iperf3 server was not started on {self.host}")


def _get_summary(session) -> dict:
    if IPERF_SUMMARY_KEY not in session.stash:
        session.stash[IPERF_SUMMARY_KEY] = {}
    return session.stash[IPERF_SUMMARY_KEY]


@pytest.fixture()
def iperf_summary(request) -> dict:
    return _get_summary(request.session)


def _build_paths(host: str) -> tuple[str, str]:
    safe = host.replace(".", "_")
    return f"/tmp/iperf3_{safe}.pid", f"/tmp/iperf3_{safe}.log"


def _get_cfg(config: dict, name: str) -> dict | None:
    cfg = ssh_targets(config).get(name)
    return cfg if cfg and cfg.get("host") else None


def _attach_iperf_version(label: str, code: int, out: str, err: str) -> str:
    body = f"exit code: {code}\n\nstdout:\n{out}\n\nstderr:\n{err}"
    logger.info(f"iperf3 version [{label}] exit={code}: {(out or err).strip()}")
    allure.attach(
        body,
        name=f"iperf3_version_{label}",
        attachment_type=allure.attachment_type.TEXT,
    )
    return body


@pytest.fixture()
def iperf_version_report(jump):
    with allure.step("Precheck: iperf3 versions"):
        code, out, err = get_iperf_version(jump)
        body = _attach_iperf_version("jump", code, out, err)
        if code != 0:
            pytest.fail(f"iperf3 version check failed for jump\n{body}")

        def _check_target(name: str, cfg: dict) -> tuple[int, str, str]:
            code, out, err = get_iperf_version(
                jump,
                host=cfg["host"],
                user=cfg.get("user", "root"),
            )
            body = _attach_iperf_version(name, code, out, err)
            if code != 0:
                logger.warning(
                    "iperf3 version check failed for %s, continuing test execution:\n%s",
                    name,
                    body,
                )
            return code, out, err

        return _check_target

# =========================================================
# Factory
# =========================================================

@pytest.fixture()
def iperf_server_factory(jump):
    started = []

    def _start(server_cfg: dict) -> IperfServerHandle:
        ip   = server_cfg["host"]
        user = server_cfg.get("user", "root")
        pid_file, log_file = _build_paths(ip)
        handle = IperfServerHandle(
            host=ip,
            user=user,
            pid_file=pid_file,
            log_file=log_file,
            started=False,
        )

        logger.info(f"Запуск iperf3 сервера на {user}@{ip}")
        try:
            start_iperf_server(jump, ip, user, pid_file, log_file)
        except RuntimeError as exc:
            handle.error = str(exc)
            logger.error("iperf3 server start failed on %s: %s", ip, exc)
            allure.attach(
                handle.error,
                name=f"iperf3_server_start_{ip}",
                attachment_type=allure.attachment_type.TEXT,
            )
            return handle

        handle.started = True
        started.append((ip, user, pid_file))
        return handle

    yield _start

    for ip, user, pid_file in started:
        logger.info(f"Остановка iperf3 сервера на {ip}")
        try:
            stop_iperf_server(jump, ip, user, pid_file)
        except Exception as exc:
            logger.warning(f"Ошибка остановки на {ip}: {exc}")


# =========================================================
# Jump -> Target
# =========================================================

@pytest.fixture()
def iperf_server_target(target_name, config):
    cfg = _get_cfg(config, target_name)
    if cfg is None:
        pytest.skip(f"Конфигурация или IP не найдены для '{target_name}'")
    return cfg


# =========================================================
# Target -> Target
# =========================================================

@pytest.fixture()
def iperf_hosts(server_name, client_name, config):
    server_cfg = _get_cfg(config, server_name)
    client_cfg = _get_cfg(config, client_name)
    if server_cfg is None:
        pytest.skip(f"Конфигурация или IP не найдены для '{server_name}'")
    if client_cfg is None:
        pytest.skip(f"Конфигурация или IP не найдены для '{client_name}'")
    return server_cfg, client_cfg


@pytest.fixture()
def iperf_server(iperf_hosts):
    server_cfg, _ = iperf_hosts
    return server_cfg
