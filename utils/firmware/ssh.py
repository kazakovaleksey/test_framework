from pathlib import Path, PurePosixPath
import shlex
from typing import Tuple

from utils.logger import logger


def q(value: str) -> str:
    """shlex.quote — безопасное экранирование аргумента для shell."""
    return shlex.quote(str(value))

def run_on_target(
    jump, host: str, cmd: str, timeout: int = 30
) -> Tuple[int, str, str]:
    """Выполняет команду на таргете через SSH с jump."""
    ssh_opts = (
        "-o ConnectTimeout=5 "
        "-o StrictHostKeyChecking=no "
        "-o UserKnownHostsFile=/dev/null"
    )
    return jump.run(
        f"ssh {ssh_opts} root@{q(host)} {q(cmd)}",
        timeout=timeout,
    )
def sudo_wrap(cmd: str, password: str | None) -> str:
    """
    Оборачивает команду в sudo с передачей пароля через stdin.

    Форма: echo 'pass' | sudo -S -p '' sh -c 'CMD'
    -p '' убирает интерактивный prompt, -S читает пароль из pipe.
    Без пароля — команда выполняется напрямую.
    """
    if not password:
        return cmd
    return f"echo {q(password)} | sudo -S -p '' sh -c {q(cmd)}"

def ensure_safe_rm_path(path: str) -> None:
    """Защита от случайного rm -rf /."""
    forbidden = {"", "/", "/root", "/home", "/tmp", "/var", "/usr", "/etc"}
    normalized = str(PurePosixPath(path))
    if normalized in forbidden or normalized.count("/") < 2:
        raise ValueError(f"Небезопасный путь для rm: {normalized!r}")

def run_on_jump(jump, cmd: str, timeout: int = 30) -> Tuple[int, str, str]:
    return jump.run(cmd, timeout=timeout)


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



