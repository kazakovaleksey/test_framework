from pathlib import PurePosixPath
from typing import Tuple

from utils.ssh_command import q, ssh_command


def run_on_target(
    jump, host: str, cmd: str, timeout: int = 30
) -> Tuple[int, str, str]:
    return jump.run(
        ssh_command(
            user="root",
            host=host,
            remote_command=cmd,
            connect_timeout=5,
        ),
        timeout=timeout,
    )


def sudo_wrap(cmd: str, password: str | None) -> str:
    if not password:
        return cmd
    return f"echo {q(password)} | sudo -S -p '' sh -c {q(cmd)}"


def ensure_safe_rm_path(path: str) -> None:
    forbidden = {"", "/", "/root", "/home", "/tmp", "/var", "/usr", "/etc"}
    normalized = str(PurePosixPath(path))
    if normalized in forbidden or normalized.count("/") < 2:
        raise ValueError(f"Unsafe rm path: {normalized!r}")


def run_on_jump(jump, cmd: str, timeout: int = 30) -> Tuple[int, str, str]:
    return jump.run(cmd, timeout=timeout)
