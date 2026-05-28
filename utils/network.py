from dataclasses import dataclass

import allure
from paramiko.ssh_exception import SSHException

from utils.logger import logger


@dataclass
class CommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def output(self) -> str:
        parts = []
        if self.stdout.strip():
            parts.append(self.stdout.strip())
        if self.stderr.strip():
            parts.append(self.stderr.strip())
        return "\n".join(parts) or "(пустой вывод)"


def show_interface(ssh, ifname: str, timeout: int = 60) -> CommandResult:
    code, out, err = ssh.run(f"ip link show {ifname}", timeout=timeout)
    return CommandResult(returncode=code, stdout=out, stderr=err)


def list_all_interfaces(ssh, timeout: int = 60) -> CommandResult:
    code, out, err = ssh.run(
        "ip -br link show 2>/dev/null || ip link show",
        timeout=timeout,
    )
    return CommandResult(returncode=code, stdout=out, stderr=err)


def dump_all_interfaces(ssh, *, target_endpoint: str) -> CommandResult | None:
    """При ошибке — все интерфейсы таргета в лог и Allure."""
    try:
        result = list_all_interfaces(ssh)
    except (SSHException, OSError) as exc:
        block = (
            f"=== Не удалось получить список интерфейсов на {target_endpoint} ===\n"
            f"{exc!r}"
        )
        logger.error(block)
        allure.attach(block, name="all_interfaces", attachment_type=allure.attachment_type.TEXT)
        return None

    block = (
        f"=== Все интерфейсы на {target_endpoint} "
        f"(exit={result.returncode}) ===\n"
        f"{result.output}"
    )
    logger.error(block)
    allure.attach(
        block,
        name="all_interfaces",
        attachment_type=allure.attachment_type.TEXT,
    )
    return result


def ping(ssh, host: str, count: int = 3, timeout: int = 60) -> CommandResult:
    code, out, err = ssh.run(f"ping -c {count} {host}", timeout=timeout)
    return CommandResult(returncode=code, stdout=out, stderr=err)
