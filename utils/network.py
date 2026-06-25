import allure
from paramiko.ssh_exception import SSHException

from utils.logger import logger
from utils.models import NetworkCommandResult as CommandResult
from utils.ssh_command import q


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
    """Attach all target interfaces to logs and Allure on failures."""
    try:
        result = list_all_interfaces(ssh)
    except (SSHException, OSError) as exc:
        block = (
            f"=== Cannot collect interfaces on {target_endpoint} ===\n"
            f"{exc!r}"
        )
        logger.error(block)
        allure.attach(block, name="all_interfaces", attachment_type=allure.attachment_type.TEXT)
        return None

    block = (
        f"=== All interfaces on {target_endpoint} "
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


def build_ping_command(
    host: str,
    *,
    count: int,
    wait_sec: int | None = None,
    interface: str | None = None,
) -> str:
    parts = ["ping"]
    if interface:
        parts.extend(["-I", q(interface)])
    parts.extend(["-c", str(int(count))])
    if wait_sec is not None:
        parts.extend(["-W", str(int(wait_sec))])
    parts.append(q(host))
    return " ".join(parts)


def ping(
    ssh,
    host: str,
    count: int = 3,
    timeout: int = 60,
    *,
    interface: str | None = None,
    wait_sec: int | None = None,
) -> CommandResult:
    code, out, err = ssh.run(
        build_ping_command(host, count=count, wait_sec=wait_sec, interface=interface),
        timeout=timeout,
    )
    return CommandResult(returncode=code, stdout=out, stderr=err)
