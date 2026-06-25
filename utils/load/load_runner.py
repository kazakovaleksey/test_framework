"""
Выполнение команд для CPU/RAM load-тестов на таргете через jump.
Не знает про pytest, Allure или пороги.
"""

import time
from utils.logger import logger
from utils.network import build_ping_command
from utils.ssh_command import ssh_command

_MEMTESTER_MB_PER_SEC  = 2
_MEMTESTER_OVERHEAD_SEC = 30
_SSH_CMD_TIMEOUT        = 10


def _ssh(host: str, command: str, *, connect_timeout: int | None = None) -> str:
    return ssh_command(
        user="root",
        host=host,
        remote_command=command,
        connect_timeout=connect_timeout,
    )


def memtester_timeout(size_mb: int, passes: int) -> int:
    return int(size_mb / _MEMTESTER_MB_PER_SEC * passes) + _MEMTESTER_OVERHEAD_SEC


# ---------------------------------------------------------------------------
# Предварительные проверки: хост и утилиты
# ---------------------------------------------------------------------------

def check_host_reachable(jump, host: str, *, interface: str | None = None) -> dict:
    """
    Проверяет доступность хоста через ping и SSH.
    Возвращает dict:
      reachable: bool
      ping_ok:   bool
      ssh_ok:    bool
      error:     str | None  — причина недоступности
    """
    # Ping
    ping_code, _, _ = jump.run(
        build_ping_command(host, count=1, wait_sec=3, interface=interface),
        timeout=10,
    )
    ping_ok = ping_code == 0

    if not ping_ok:
        return {
            "reachable": False,
            "ping_ok":   False,
            "ssh_ok":    False,
            "error":     f"Хост {host} не отвечает на ping",
        }

    # SSH
    ssh_code, out, _ = jump.run(_ssh(host, "echo ssh_ok", connect_timeout=5), timeout=10)
    ssh_ok = ssh_code == 0 and "ssh_ok" in out

    return {
        "reachable": ssh_ok,
        "ping_ok":   ping_ok,
        "ssh_ok":    ssh_ok,
        "error":     None if ssh_ok else f"SSH на {host} недоступен (exit={ssh_code})",
    }


def check_tool_available(jump, host: str, tool: str) -> dict:
    """
    Проверяет что утилита установлена на таргете.
    Возвращает dict:
      available: bool
      path:      str | None  — путь к бинарю
      error:     str | None
    """
    code, out, _ = jump.run(
        _ssh(host, f"command -v {tool} 2>/dev/null || which {tool} 2>/dev/null"),
        timeout=_SSH_CMD_TIMEOUT,
    )
    available = code == 0 and bool(out.strip())
    return {
        "available": available,
        "path":      out.strip() if available else None,
        "error":     None if available else (
            f"Утилита '{tool}' не найдена на {host}. "
        ),
    }


# ---------------------------------------------------------------------------
# Ожидание по событию
# ---------------------------------------------------------------------------

def _wait_for_process(jump, host: str, process: str,
                      present: bool = True,
                      poll_interval: float = 0.5,
                      timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        code, _, _ = jump.run(
            _ssh(host, f"pgrep -f {process} > /dev/null 2>&1"),
            timeout=_SSH_CMD_TIMEOUT,
        )
        if (code == 0) == present:
            return True
        time.sleep(poll_interval)
    return False


# ---------------------------------------------------------------------------
# Системная информация
# ---------------------------------------------------------------------------

def get_cpu_info(jump, host: str) -> dict:
    raw = {}

    code, out, _ = jump.run(_ssh(host, "nproc --all"), timeout=_SSH_CMD_TIMEOUT)
    raw["nproc"] = out.strip()
    nproc = int(out.strip()) if code == 0 and out.strip().isdigit() else None

    code, out, _ = jump.run(
        _ssh(host, "grep -c ^processor /proc/cpuinfo"), timeout=_SSH_CMD_TIMEOUT
    )
    raw["cpuinfo"] = out.strip()
    cpuinfo_count = int(out.strip()) if code == 0 and out.strip().isdigit() else None

    code, out, _ = jump.run(
        _ssh(host, "cat /sys/devices/system/cpu/online"), timeout=_SSH_CMD_TIMEOUT
    )
    raw["online"] = out.strip()
    online = out.strip() if code == 0 else None

    code, out, _ = jump.run(
        _ssh(host, "cat /sys/devices/system/cpu/present"), timeout=_SSH_CMD_TIMEOUT
    )
    raw["present"] = out.strip()
    present = out.strip() if code == 0 else None

    return {
        "nproc": nproc, "cpuinfo_count": cpuinfo_count,
        "online": online, "present": present, "raw": raw,
    }


def get_meminfo(jump, host: str) -> dict:
    code, out, _ = jump.run(
        _ssh(host, "cat /proc/meminfo"), timeout=_SSH_CMD_TIMEOUT
    )
    if code != 0:
        return {"raw": "", "MemTotal_kb": None, "MemAvailable_kb": None, "MemFree_kb": None}
    result: dict = {"raw": out}
    for line in out.splitlines():
        for key in ("MemTotal", "MemAvailable", "MemFree"):
            if line.startswith(f"{key}:"):
                parts = line.split()
                result[f"{key}_kb"] = int(parts[1]) if len(parts) >= 2 else None
    return result


# ---------------------------------------------------------------------------
# /proc/stat
# ---------------------------------------------------------------------------

def read_proc_stat(jump, host: str) -> str:
    code, out, _ = jump.run(
        _ssh(host, "cat /proc/stat"), timeout=_SSH_CMD_TIMEOUT
    )
    return out if code == 0 else ""


def parse_cpu_lines(raw: str) -> dict[str, list[int]]:
    result = {}
    for line in raw.splitlines():
        parts = line.split()
        if not parts:
            continue
        name = parts[0]
        if name == "cpu" or (name.startswith("cpu") and name[3:].isdigit()):
            try:
                result[name] = [int(x) for x in parts[1:]]
            except ValueError:
                pass
    return result


def calc_usage(prev: dict[str, list[int]],
               curr: dict[str, list[int]]) -> dict[str, float]:
    result = {}
    for name in curr:
        if name not in prev:
            continue
        p, c = prev[name], curr[name]
        delta = [c[i] - p[i] for i in range(min(len(c), len(p)))]
        total = sum(delta) or 1
        idle  = delta[3] if len(delta) > 3 else 0
        result[name] = round((1 - idle / total) * 100, 1)
    return result


def take_cpu_snapshots(jump, host: str,
                       count: int = 3,
                       interval: float = 2.0) -> list[dict]:
    snapshots = []
    prev_parsed: dict | None = None
    for i in range(count):
        if i > 0:
            time.sleep(interval)
        raw    = read_proc_stat(jump, host)
        parsed = parse_cpu_lines(raw)
        snap   = {"raw": raw, "parsed": parsed, "usage": None}
        if prev_parsed is not None:
            snap["usage"] = calc_usage(prev_parsed, parsed)
        snapshots.append(snap)
        prev_parsed = parsed
        if snap["usage"] is None:
            logger.info(f"  Снимок {i + 1}/{count}: baseline (точка отсчёта)")
        else:
            usage_str = ", ".join(f"{k}={v:.1f}%" for k, v in snap["usage"].items())
            logger.info(f"  Снимок {i + 1}/{count}: {usage_str}")
            return snapshots


# ---------------------------------------------------------------------------
# stress-ng
# ---------------------------------------------------------------------------

def run_stress_cpu_background(jump, host: str,
                              workers: int,
                              timeout_sec: int,
                              tag: str = "default") -> str:
    safe_host = host.replace(".", "_")
    pid_file  = f"/tmp/stress_ng_{safe_host}_{tag}.pid"
    log_file  = f"/tmp/stress_ng_{safe_host}_{tag}.log"

    cmd = _ssh(
        host,
        f"nohup stress-ng --cpu {workers} --timeout {timeout_sec}s "
        f"--metrics-brief > {log_file} 2>&1 & echo $! > {pid_file}",
    )
    jump.run(cmd, timeout=_SSH_CMD_TIMEOUT)
    logger.info(f"  stress-ng запущен: workers={workers}, tag={tag}")

    started = _wait_for_process(jump, host, "stress-ng", present=True, timeout=15.0)
    if not started:
        logger.warning(f"  stress-ng не обнаружен после запуска (tag={tag})")
    return pid_file


def stop_stress_background(jump, host: str, pid_file: str) -> None:
    jump.run(
        _ssh(
            host,
            f"kill $(cat {pid_file} 2>/dev/null) 2>/dev/null; "
            f"pkill -f stress-ng 2>/dev/null; rm -f {pid_file}",
        ),
        timeout=_SSH_CMD_TIMEOUT,
    )
    gone = _wait_for_process(jump, host, "stress-ng", present=False, timeout=10.0)
    if not gone:
        logger.warning("  stress-ng жив после stop — SIGKILL")
        jump.run(_ssh(host, "pkill -9 -f stress-ng 2>/dev/null"),
                 timeout=_SSH_CMD_TIMEOUT)
    logger.info("  stress-ng остановлен")


def get_process_affinity(jump, host: str, pid_file: str) -> str:
    code, out, _ = jump.run(
        _ssh(
            host,
            f"pid=$(cat {pid_file} 2>/dev/null); "
            f"[ -n \"$pid\" ] && taskset -pc $pid || echo \"pid not found\"",
        ),
        timeout=_SSH_CMD_TIMEOUT,
    )
    return out.strip() if code == 0 else ""


def run_stress_cpu_background_affinity(jump, host: str,
                                       cpu_id: int,
                                       timeout_sec: int,
                                       tag: str = "affinity") -> str:
    safe_host = host.replace(".", "_")
    pid_file  = f"/tmp/stress_ng_{safe_host}_{tag}.pid"
    log_file  = f"/tmp/stress_ng_{safe_host}_{tag}.log"

    cmd = _ssh(
        host,
        f"nohup taskset -c {cpu_id} stress-ng --cpu 1 "
        f"--timeout {timeout_sec}s --metrics-brief > {log_file} 2>&1 "
        f"& echo $! > {pid_file}",
    )
    jump.run(cmd, timeout=_SSH_CMD_TIMEOUT)
    logger.info(f"  stress-ng affinity: cpu_id={cpu_id}, tag={tag}")
    started = _wait_for_process(jump, host, "stress-ng", present=True, timeout=15.0)
    if not started:
        logger.warning(f"  stress-ng affinity не обнаружен (tag={tag})")
    return pid_file


# ---------------------------------------------------------------------------
# memtester
# ---------------------------------------------------------------------------

def run_memtester(jump, host: str, size_mb: int, passes: int) -> dict:
    """
    Запускает memtester.
    exit_code значения:
      0    — успех
      -1   — SSH/transport ошибка (jump.run упал)
      1    — memtester нашёл ошибки памяти
      127  — утилита не найдена (command not found)
      255  — SSH-соединение с таргетом разорвалось
    """
    t_sec = memtester_timeout(size_mb, passes)
    cmd   = _ssh(host, f"memtester {size_mb}M {passes} 2>&1")
    logger.info(f"  memtester {size_mb}M x{passes}, timeout={t_sec}s")

    try:
        code, out, err = jump.run(cmd, timeout=t_sec)
    except Exception as exc:
        logger.error(f"  memtester SSH error: {exc}")
        return {
            "exit_code": -1, "stdout": "", "stderr": str(exc),
            "size_mb": size_mb, "passes": passes,
            "errors": [f"SSH/transport error: {exc}"],
            "timeout_sec": t_sec,
        }

    logger.info(f"  memtester exit={code}, stdout_len={len(out)}")

    fail_lines = [
        line.strip() for line in out.splitlines() if "FAIL" in line.upper()
    ]

    return {
        "exit_code":   code,
        "stdout":      out,
        "stderr":      err,
        "size_mb":     size_mb,
        "passes":      passes,
        "errors":      fail_lines,
        "timeout_sec": t_sec,
    }


# ---------------------------------------------------------------------------
# Alive check
# ---------------------------------------------------------------------------

def check_alive(jump, host: str) -> dict:
    code, out, _ = jump.run(
        _ssh(host, "echo alive && uptime && uname -a"), timeout=15
    )
    result = {
        "alive": code == 0, "raw": out,
        "echo": "alive" in out, "uptime": "", "uname": "",
    }
    for line in out.splitlines():
        if "load average" in line:
            result["uptime"] = line.strip()
        if "Linux" in line and "#" in line:
            result["uname"] = line.strip()
    logger.info(f"  alive={result['alive']}, uptime={result['uptime']}")
    return result


# ---------------------------------------------------------------------------
# dmesg
# ---------------------------------------------------------------------------

DMESG_ERROR_PATTERNS = (
    "oom", "out of memory", "call trace",
    "soft lockup", "hard lockup", "thermal",
    "mce", "kernel panic", "rcu_sched",
)


def get_dmesg_tail(jump, host: str, lines: int = 100) -> dict:
    code, out, _ = jump.run(
        _ssh(host, f"dmesg -T | tail -{lines} 2>/dev/null || dmesg | tail -{lines}"),
        timeout=15,
    )
    raw    = out if code == 0 else ""
    errors = [
        line.strip() for line in raw.splitlines()
        if any(p in line.lower() for p in DMESG_ERROR_PATTERNS)
    ]
    if errors:
        logger.warning(f"  dmesg: {len(errors)} тревожных строк")
    return {"raw": raw, "errors": errors}
