"""
Запуск iperf3 через jump-хост и парсинг результатов.
Не знает ничего про pytest, Allure или пороги.

Архитектура:
  - сервер запускается на таргете через jump (ssh)
  - клиент запускается на самом jump (jump.run)
"""

from __future__ import annotations

import json
import time

from utils.logger import logger
from utils.ssh_command import q, ssh_command

TEST_DURATION = 10

TEST_MATRIX = (
    ("TCP", False),
    ("TCP", True),
    ("UDP", False),
    ("UDP", True),
)


def _format_mbps(value: int | float) -> str:
    return f"{float(value):g}M"


def start_iperf_server(
    jump,
    server_ip: str,
    server_user: str,
    pid_file: str,
    log_file: str,
) -> None:
    """
    Запускает iperf3-сервер на удалённом хосте через jump.
    """

    logger.info(f"Запуск iperf3 сервера на {server_ip}")

    jump.run(
        ssh_command(
            user=server_user,
            host=server_ip,
            remote_command=(
                f"if [ -f {pid_file} ]; then "
                f"kill $(cat {pid_file}) 2>/dev/null || true; "
                f"rm -f {pid_file}; "
                f"fi"
            ),
            connect_timeout=5,
        )
    )

    time.sleep(1)

    code, _, stderr = jump.run(
        ssh_command(
            user=server_user,
            host=server_ip,
            remote_command=(
                f"iperf3 -s -D "
                f"--pidfile {pid_file} "
                f"--logfile {log_file}"
            ),
            connect_timeout=5,
        )
    )

    if code != 0:
        raise RuntimeError(
            f"Не удалось запустить iperf3 сервер на {server_ip}: {stderr}"
        )

    time.sleep(2)

    check_code, _, _ = jump.run(
        ssh_command(
            user=server_user,
            host=server_ip,
            remote_command=f"test -f {pid_file} && kill -0 $(cat {pid_file})",
            connect_timeout=5,
        )
    )

    if check_code != 0:
        raise RuntimeError(
            f"Сервер iperf3 на {server_ip} не запустился"
        )

    logger.info(f"Сервер iperf3 запущен на {server_ip}")


def get_iperf_version(jump, *, host: str | None = None, user: str = "root") -> tuple[int, str, str]:
    command = "iperf3 --version"
    if host:
        return jump.run(
            ssh_command(
                user=user,
                host=host,
                remote_command=command,
                connect_timeout=5,
            ),
            timeout=15,
        )
    return jump.run(command, timeout=15)


def stop_iperf_server(
    jump,
    server_ip: str,
    server_user: str,
    pid_file: str,
) -> None:
    """
    Останавливает iperf3-сервер.
    """

    jump.run(
        ssh_command(
            user=server_user,
            host=server_ip,
            remote_command=(
                f"if [ -f {pid_file} ]; then "
                f"kill $(cat {pid_file}) 2>/dev/null || true; "
                f"rm -f {pid_file}; "
                f"fi"
            ),
            connect_timeout=5,
        )
    )

    logger.info(f"Сервер iperf3 остановлен на {server_ip}")


def run_single(
    jump,
    protocol: str,
    reverse: bool,
    server_ip: str,
    server_name: str,
    client_name: str,
    client_ip: str,
    client_user: str,
    duration: int = TEST_DURATION,
    client_on_remote: bool = False,
    client_bind_iface: str | None = None,
    udp_bitrate_mbps: int | float = 1000,
) -> dict:
    """
    Запускает один iperf3 тест.
    """

    bind_part = f" --bind-dev {q(client_bind_iface)}" if client_bind_iface else ""

    base_cmd = (
        f"iperf3 -c {q(server_ip)}"
        f"{bind_part}"
        f" -t {duration}"
        f" -J"
        f" -i 0"
    )

    if protocol == "UDP":
        base_cmd += f" -u -b {_format_mbps(udp_bitrate_mbps)}"

    if reverse:
        base_cmd += " -R"

    cmd = ssh_command(
        user=client_user,
        host=client_ip,
        remote_command=base_cmd,
        connect_timeout=5,
    ) if client_on_remote else base_cmd

    sender = server_name if reverse else client_name
    receiver = client_name if reverse else server_name

    result = {
        "protocol": protocol,
        "reverse": reverse,
        "sender": sender,
        "receiver": receiver,
        "success": False,
        "error": None,
    }

    logger.info(
        f"run_single: protocol={protocol}, "
        f"reverse={reverse}, "
        f"server={server_name}({server_ip}), "
        f"client={client_name}({client_ip}), "
        f"remote_client={client_on_remote}, "
        f"bind_iface={client_bind_iface}, "
        f"udp_bitrate_mbps={udp_bitrate_mbps}"
    )

    logger.info(f"iperf3 cmd: {cmd}")

    try:
        code, stdout, stderr = jump.run(
            cmd,
            timeout=duration + 30,
        )

        logger.info(f"iperf3 exit={code}")

        if stdout:
            logger.debug(stdout[:2000])

        if stderr:
            logger.debug(stderr[:2000])

        if code != 0:
            logger.error(
                f"iperf3 FAILED\n"
                f"cmd={cmd}\n"
                f"exit={code}\n"
                f"stdout:\n{stdout}\n"
                f"stderr:\n{stderr}"
            )

            result["error"] = (
                    stderr.strip()
                    or stdout.strip()
                    or f"iperf3 exited with code {code}"
            )

            return result

        try:
            data = json.loads(stdout)

        except json.JSONDecodeError:
            json_start = stdout.find("{")

            if json_start == -1:
                raise ValueError("JSON вывод iperf3 не найден")

            data = json.loads(stdout[json_start:])

        result["raw_json"] = data

        end = data.get("end", {})

        _parse_metrics(
            result=result,
            protocol=protocol,
            reverse=reverse,
            end=end,
        )

        result["success"] = True

        _log_result(result)

        return result

    except Exception as exc:
        logger.exception(
            f"Ошибка iperf3 "
            f"{client_name}->{server_name}"
        )

        result["error"] = f"{type(exc).__name__}: {exc}"

        return result


def run_all(
    jump,
    server_ip: str,
    server_name: str,
    client_name: str,
    client_ip: str,
    client_user: str,
    duration: int = TEST_DURATION,
    client_on_remote: bool = False,
    client_bind_iface: str | None = None,
    udp_bitrate_mbps: int | float = 1000,
) -> list[dict]:
    """
    Запускает все комбинации тестов.
    """

    results = []

    for protocol, reverse in TEST_MATRIX:
        results.append(
            run_single(
                jump=jump,
                protocol=protocol,
                reverse=reverse,
                server_ip=server_ip,
                server_name=server_name,
                client_name=client_name,
                client_ip=client_ip,
                client_user=client_user,
                duration=duration,
                client_on_remote=client_on_remote,
                client_bind_iface=client_bind_iface,
                udp_bitrate_mbps=udp_bitrate_mbps,
            )
        )

    return results


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------


def _parse_metrics(
    result: dict,
    protocol: str,
    reverse: bool,
    end: dict,
) -> None:
    """
    Извлекает метрики из JSON iperf3.
    """

    if protocol == "TCP":
        stream = end.get(
            "sum_received" if reverse else "sum_sent"
        )

        if stream:
            result["bitrate_mbps"] = (
                stream["bits_per_second"] / 1e6
            )

        sender = end.get("sum_sent")

        if sender:
            result["retransmits"] = (
                sender.get("retransmits", 0)
            )

        return

    stream = end.get(
        "sum_received" if reverse else "sum_sent"
    )

    if not stream:
        stream = end.get("sum")

    if not stream:
        streams = end.get("streams", [])

        if streams and "udp" in streams[0]:
            stream = streams[0]["udp"]

    if not stream:
        return

    result["bitrate_mbps"] = (
        stream.get("bits_per_second", 0) / 1e6
    )

    result["jitter_ms"] = (
        stream.get("jitter_ms", 0)
    )

    if "lost_percent" in stream:
        result["loss_percent"] = (
            stream["lost_percent"]
        )
        return

    lost = stream.get("lost_packets", 0)
    total = stream.get("packets", 0)

    result["loss_percent"] = (
        lost / total * 100
        if total > 0
        else 0
    )


def _log_result(result: dict) -> None:
    """
    Логирует результат теста.
    """

    direction = (
        f"{result['sender']} -> {result['receiver']}"
    )

    logger.info(f"[{direction}]")

    if "bitrate_mbps" in result:
        logger.info(
            f"Битрейт: {result['bitrate_mbps']:.2f} Mbps"
        )

    if "jitter_ms" in result:
        logger.info(
            f"Джиттер: {result['jitter_ms']:.3f} ms"
        )

    if "loss_percent" in result:
        logger.info(
            f"Потери: {result['loss_percent']:.3f}%"
        )

    if "retransmits" in result:
        logger.info(
            f"Ретрансмиссии: {result['retransmits']}"
        )
