"""
Запуск iperf3 через jump-хост и парсинг результатов.
Не знает ничего про pytest, Allure или пороги.

Архитектура:
  - сервер запускается на таргете через jump (ssh)
  - клиент запускается на самом jump (jump.run)
"""

import json
import time

from utils.logger import logger

TEST_DURATION = 10

TEST_MATRIX = [
    ("TCP", False, "TCP прямой поток (клиент -> сервер)"),
    ("TCP", True,  "TCP обратный поток (сервер -> клиент)"),
    ("UDP", False, "UDP прямой поток (клиент -> сервер)"),
    ("UDP", True,  "UDP обратный поток (сервер -> клиент)"),
]


def start_iperf_server(jump, server_ip: str, server_user: str,
                       pid_file: str, log_file: str) -> None:
    """
    Запускает iperf3-сервер на удалённом хосте через jump (ssh).
    Бросает RuntimeError если сервер не поднялся.
    """
    jump.run(f"ssh {server_user}@{server_ip} 'pkill -f iperf3; rm -f {pid_file}'")
    time.sleep(1)

    code, out, _ = jump.run(
        f"ssh {server_user}@{server_ip} "
        f"'iperf3 -s -D --pidfile {pid_file} --logfile {log_file}'"
    )

    if code != 0:
        code, out, _ = jump.run(
            f"ssh {server_user}@{server_ip} "
            f"'nohup iperf3 -s > {log_file} 2>&1 & echo $!'"
        )
        if code == 0 and out.strip().isdigit():
            jump.run(
                f"ssh {server_user}@{server_ip} 'echo {out.strip()} > {pid_file}'"
            )

    time.sleep(2)

    check_code, _, _ = jump.run(
        f"ssh {server_user}@{server_ip} 'pgrep -f iperf3'"
    )
    if check_code != 0:
        raise RuntimeError(f"Сервер iperf3 на {server_ip} не запустился")

    logger.info(f"  Сервер iperf3 запущен на {server_ip}")


def stop_iperf_server(jump, server_ip: str, server_user: str,
                      pid_file: str) -> None:
    """Останавливает iperf3-сервер и удаляет pidfile."""
    jump.run(
        f"ssh {server_user}@{server_ip} "
        f"'pkill -F {pid_file} 2>/dev/null || pkill -f iperf3'"
    )
    jump.run(f"ssh {server_user}@{server_ip} 'rm -f {pid_file}'")
    logger.info(f"  Сервер iperf3 остановлен на {server_ip}")


def run_single(jump, protocol: str, reverse: bool,
               server_ip: str,
               server_name: str, client_name: str,
               client_ip: str, client_user: str,
               duration: int = TEST_DURATION,
               client_on_remote: bool = False) -> dict:
    """Выполняет один iperf3-прогон."""

    if client_on_remote:
        cmd = f"ssh {client_user}@{client_ip} 'iperf3 -c {server_ip} -t {duration} -J -i 0"
    else:
        cmd = f"iperf3 -c {server_ip} -t {duration} -J -i 0"

    if protocol == "UDP":
        cmd += " -u -b 1G"
    if reverse:
        cmd += " -R"

    if client_on_remote:
        cmd += "'"

    code, stdout, stderr = jump.run(cmd, timeout=duration + 30)

    # sender/receiver = реальные имена хостов
    sender = server_name if reverse else client_name
    receiver = client_name if reverse else server_name

    result: dict = {
        "protocol": protocol,
        "reverse": reverse,
        "sender": sender,
        "receiver": receiver,
        "success": code == 0,
        "error": stderr if code != 0 else None,

    }

    if code != 0:
        logger.error(f"  iperf3 завершился с ошибкой: {stderr[:200]}")
        return result

    try:
        json_start = stdout.find('{')
        if json_start == -1:
            raise ValueError("JSON-вывод не найден")
        end = json.loads(stdout[json_start:]).get("end", {})
        _parse_metrics(result, protocol, reverse, end)
    except Exception as exc:
        result["success"] = False
        result["error"]   = f"Parse error: {exc}"
        logger.error(f"  Ошибка парсинга: {exc}")

    _log_result(result)
    return result


def run_all(jump, server_ip: str,
            server_name: str, client_name: str,
            client_ip: str, client_user: str,
            duration: int = TEST_DURATION,
            client_on_remote: bool = False) -> list[dict]:
    """Прогоняет всю матрицу TCP/UDP x прямой/обратный."""
    return [
        run_single(
            jump, protocol, reverse,
            server_ip=server_ip,
            server_name=server_name,
            client_name=client_name,
            client_ip=client_ip,
            client_user=client_user,
            duration=duration,
            client_on_remote=client_on_remote)
        for protocol, reverse, _ in TEST_MATRIX
    ]

# ---------------------------------------------------------------------------
# Внутренние helpers
# ---------------------------------------------------------------------------

def _parse_metrics(result: dict, protocol: str, reverse: bool, end: dict) -> None:
    if protocol == "TCP":
        stream = end.get("sum_received" if reverse else "sum_sent")
        if stream:
            result["bitrate_mbps"] = stream["bits_per_second"] / 1e6
        sender = end.get("sum_sent")
        if sender:
            result["retransmits"] = sender.get("retransmits", 0)
    else:  # UDP
        stream = None

        for key in ["sum_sent", "sum_received", "sum"]:
            stream = end.get(key)
            if stream and "bits_per_second" in stream:
                break

        if not stream:
            streams = end.get("streams", [])
            if streams and "udp" in streams[0]:
                stream = streams[0]["udp"]
                result["bitrate_mbps"] = stream.get("bits_per_second", 0) / 1e6
                result["jitter_ms"]    = stream.get("jitter_ms", 0)
                result["loss_percent"] = stream.get("lost_percent", 0)
                return

        if stream:
            result["bitrate_mbps"] = stream.get("bits_per_second", 0) / 1e6
            result["jitter_ms"]    = stream.get("jitter_ms", 0)
            lost  = stream.get("lost_packets", 0)
            total = stream.get("packets", 0)
            result["loss_percent"] = lost / total * 100 if total > 0 else 0


def _log_result(result: dict) -> None:
    direction = f"{result['sender']} -> {result['receiver']}"
    logger.info(f"  [{direction}]")
    if "bitrate_mbps" in result:
        logger.info(f"  Битрейт:       {result['bitrate_mbps']:.2f} Mbps")
    if "jitter_ms" in result:
        logger.info(f"  Джиттер:       {result['jitter_ms']:.3f} ms")
    if "loss_percent" in result:
        logger.info(f"  Потери:        {result['loss_percent']:.3f}%")
    if "retransmits" in result:
        logger.info(f"  Ретрансмиссии: {result['retransmits']}")