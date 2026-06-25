import time

from utils.firmware.models import (
    HostDownResult,
    HostUpResult,
    UnameResult,
)

from utils.firmware.ssh import (
    run_on_jump,
    run_on_target,
)
from utils.ssh_command import ssh_command
from utils.logger import logger


def reboot_to_loader(
    jump,
    host:       str,
    reboot_cmd: str = "reboot loader",
) -> None:
    """
    Отправляет команду перевода в loader mode на таргет.
    SSH-сессия оборвётся — это ожидаемо и обрабатывается внутри.
    nohup + sleep 1 гарантирует что команда уйдёт до закрытия канала.
    """
    cmd = f"nohup sh -c 'sleep 1; {reboot_cmd}' > /dev/null 2>&1 &"
    logger.info(f"  reboot loader → {host}")
    try:
        run_on_target(jump, host, cmd, timeout=5)
    except Exception as exc:
        logger.info(f"  SSH оборвался (ожидаемо): {exc!r}")

def wait_for_host_up(
    jump,
    host:          str,
    timeout_sec:   int   = 300,
    poll_interval: float = 5.0,
) -> HostUpResult:
    """Ждёт пока таргет поднимется после прошивки, опрашивая SSH."""
    logger.info(f"  Ожидание подъёма {host} (timeout={timeout_sec}s)")
    start    = time.monotonic()
    deadline = start + timeout_sec
    last_err = None

    while time.monotonic() < deadline:
        try:
            code, out, _ = run_on_jump(
                jump,
                ssh_command(
                    user="root",
                    host=host,
                    remote_command="echo up",
                    connect_timeout=5,
                ),
                timeout=10,
            )
            if code == 0 and "up" in out:
                elapsed = round(time.monotonic() - start, 1)
                logger.info(f"  {host} поднялся за {elapsed}с")
                return HostUpResult(True, elapsed)
        except Exception as exc:
            last_err = str(exc)
        time.sleep(poll_interval)

    elapsed = round(time.monotonic() - start, 1)
    return HostUpResult(
        False, elapsed,
        last_err or f"Таргет не поднялся за {timeout_sec}с",
    )


def wait_for_host_down(
    jump,
    host: str,
    timeout_sec: int = 60,
    poll_interval: float = 2.0,
) -> HostDownResult:
    """Wait until target stops answering SSH, proving reboot/update actually started."""
    logger.info("  Ожидание потери связи с %s (timeout=%sс)", host, timeout_sec)
    start = time.monotonic()
    deadline = start + timeout_sec
    last_state = "host is still reachable"

    while time.monotonic() < deadline:
        try:
            code, out, err = run_on_jump(
                jump,
                ssh_command(
                    user="root",
                    host=host,
                    remote_command="echo up",
                    connect_timeout=5,
                ),
                timeout=10,
            )
            if code != 0 or "up" not in out:
                elapsed = round(time.monotonic() - start, 1)
                detail = (err or out or f"exit={code}").strip()
                logger.info("  %s потерял связь за %.1fс: %s", host, elapsed, detail)
                return HostDownResult(True, elapsed, detail)
            last_state = "host is still reachable via SSH"
        except Exception as exc:
            elapsed = round(time.monotonic() - start, 1)
            logger.info("  %s потерял связь за %.1fс: %r", host, elapsed, exc)
            return HostDownResult(True, elapsed, str(exc))

        time.sleep(poll_interval)

    elapsed = round(time.monotonic() - start, 1)
    return HostDownResult(
        False,
        elapsed,
        f"Таргет не потерял SSH-связь за {timeout_sec}с ({last_state})",
    )


def get_uname(jump, host: str) -> UnameResult:
    code, out, err = run_on_target(jump, host, "uname -a", timeout=15)
    raw            = (out or err).strip()
    parts          = raw.split()
    kernel_version = parts[2] if len(parts) >= 3 else None
    error          = None if code == 0 else (err or out)
    logger.info(f"  uname: {raw}")
    return UnameResult(raw=raw, kernel_version=kernel_version, error=error)
