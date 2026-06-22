from enum import Enum

from paramiko.ssh_exception import SSHException

from utils.error_handling.common import fail_test
from utils.ssh_command import ssh_command


class HostError(str, Enum):
    UNREACHABLE = "host is unreachable"
    REACHABLE = "host is reachable"
    SSH = "ssh / connection error"


def classify_host_state_tuple(code: int, text: str) -> HostError:
    """
    Классифицирует состояние хоста по коду возврата и тексту.
    Если returncode == 0 → host reachable.
    Иначе → unreachable или ssh.
    """
    text = text.lower()
    if code == 0:
        return HostError.REACHABLE

    if (
        "connection timed out" in text
        or "no route to host" in text
        or "host unreachable" in text
        or "ssh: connect" in text
    ):
        return HostError.UNREACHABLE

    return HostError.SSH


def classify_ssh_exception(exc: BaseException) -> HostError:
    return HostError.SSH


def fail_host_error(
    host: str,
    reason: HostError,
    details: str = "",
    *,
    target_ssh=None,
    target_name: str = "",
):
    """
    Единая функция для завершения теста с ошибкой по хосту.
    target_ssh можно передать, если нужно сделать дамп интерфейсов.
    """
    dump_fn = None
    if target_ssh is not None:
        from utils.network import dump_all_interfaces
        endpoint = (
            getattr(target_ssh, "target_endpoint", None)
            or getattr(target_ssh, "endpoint", None)
            or host
        )

        def dump_fn():
            dump_all_interfaces(
                target_ssh,
                target_endpoint=endpoint,
            )

    prefix = f"[{target_name}] " if target_name else ""
    summary = f"{prefix}{host} {reason.value}"
    fail_test(
        "HOST ERROR",
        f"{prefix}Host   : {host}\nReason : {reason}\nDetails: {details}",
        dump_fn=dump_fn,
        summary=summary,
    )


def assert_host_reachable(
    jump,
    host: str,
    timeout: int = 10,
    *,
    target_ssh=None,
    target_name: str = "",
):
    """
    Проверяет, что хост доступен.
    Если недоступен — падает с fail_host_error.
    jump.run возвращает (code, out, err).
    """
    try:
        code, out, err = jump.run(
            ssh_command(
                user="root",
                host=host,
                remote_command="echo alive",
                connect_timeout=5,
            ),
            timeout=timeout,
        )
    except SSHException as exc:
        fail_host_error(
            host,
            classify_ssh_exception(exc),
            repr(exc),
            target_ssh=target_ssh,
            target_name=target_name,
        )
        return

    reason = classify_host_state_tuple(code, out + err)
    if reason != HostError.REACHABLE:
        fail_host_error(
            host,
            reason,
            f"returncode={code}\noutput={out}\nerror={err}",
            target_ssh=target_ssh,
            target_name=target_name,
        )

def assert_host_unreachable(
    jump,
    host: str,
    timeout: int = 10,
    *,
    target_ssh=None,
    target_name: str = "",
):
    """
    Проверяет, что хост НЕ доступен.
    Если хост доступен — падает с fail_host_error.
    jump.run возвращает (code, out, err).
    """
    try:
        code, out, err = jump.run(
            ssh_command(
                user="root",
                host=host,
                remote_command="echo alive",
                connect_timeout=5,
            ),
            timeout=timeout,
        )
    except SSHException:
        # SSH не работает, host unreachable — это ок
        return

    reason = classify_host_state_tuple(code, out + err)
    if reason == HostError.REACHABLE:
        fail_host_error(
            host,
            reason,
            f"host is reachable but should be unreachable\noutput={out}\nerror={err}",
            target_ssh=target_ssh,
            target_name=target_name,
        )
