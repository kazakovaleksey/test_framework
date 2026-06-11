"""
Firmware update runner.
Топология:
  runner → jump SSH        → target SSH  (reboot loader, uname)
  runner → jump SSH        → upgrade_tool LD/UF  (на jump)
  runner → jump SSH #2     → picocom /dev/ttyUSBx (параллельно)
"""

from __future__ import annotations

import re
import shlex
import time
import threading
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Tuple

from utils.logger import logger


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class ToolCheckResult:
    available: bool
    tool_path: str
    cloned:    bool
    error:     str | None = None


@dataclass(slots=True)
class ExtractResult:
    success:  bool
    img_path: str | None
    work_dir: str
    error:    str | None = None


@dataclass(slots=True)
class UpgradeResult:
    exit_code: int
    stdout:    str
    stderr:    str
    success:   bool


@dataclass(slots=True)
class HostUpResult:
    up:          bool
    elapsed_sec: float
    error:       str | None = None


@dataclass(slots=True)
class UnameResult:
    raw:            str
    kernel_version: str | None
    error:          str | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
ERASING_FINISH_RE = re.compile(r"upgrade_tool\s+EF\s+.*->\s*erasing finish", re.I)
def q(value: str) -> str:
    """shlex.quote — безопасное экранирование аргумента для shell."""
    return shlex.quote(str(value))


def sudo_wrap(cmd: str, password: str | None) -> str:
    """
    Оборачивает КОМАНДУ в sudo правильно.

    Правило: echo pass | sudo -S sh -c 'CMD'
    Это единственная форма которая работает корректно когда перед CMD
    есть другие операторы (cd, export и т.д.).

    Без пароля — команда выполняется как есть (уже под root или sudoers без пароля).
    """
    if not password:
        return cmd
    return f"echo {q(password)} | sudo -S sh -c {q(cmd)}"


def ensure_safe_rm_path(path: str) -> None:
    forbidden = {"", "/", "/root", "/home", "/tmp", "/var", "/usr", "/etc"}
    normalized = str(PurePosixPath(path))
    if normalized in forbidden or normalized.count("/") < 2:
        raise ValueError(f"Unsafe rm target: {normalized!r}")


def run_on_jump(jump, cmd: str, timeout: int = 30) -> Tuple[int, str, str]:
    return jump.run(cmd, timeout=timeout)


def run_on_target(jump, host: str, cmd: str, timeout: int = 30) -> Tuple[int, str, str]:
    """Выполняет команду на таргете через SSH с jump."""
    return jump.run(
        f"ssh -o ConnectTimeout=5 -o StrictHostKeyChecking=no "
        f"-o UserKnownHostsFile=/dev/null root@{q(host)} {q(cmd)}",
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# upgrade_tool: клонирование
# ---------------------------------------------------------------------------

UPGRADE_TOOL_REPO = "https://github.com/vicharak-in/Linux_Upgrade_Tool.git"
UPGRADE_TOOL_BIN  = "upgrade_tool"


def ensure_upgrade_tool(
    jump,
    tool_dir:     str,
    sudo_password: str | None = None,
) -> ToolCheckResult:
    ensure_safe_rm_path(tool_dir)
    tool_path = f"{tool_dir}/{UPGRADE_TOOL_BIN}"

    # Проверяем наличие бинаря
    code, out, _ = run_on_jump(
        jump, f"test -f {q(tool_path)} && echo exists", timeout=10
    )
    if "exists" in out:
        logger.info(f"  upgrade_tool уже есть: {tool_path}")
        return ToolCheckResult(True, tool_path, False)

    # Удаляем старую директорию
    rm_cmd = f"rm -rf {q(tool_dir)}"
    run_on_jump(jump, sudo_wrap(rm_cmd, sudo_password), timeout=20)

    # Клонируем
    logger.info(f"  git clone upgrade_tool → {tool_dir}")
    clone_cmd = f"git clone {q(UPGRADE_TOOL_REPO)} {q(tool_dir)}"
    code, out, err = run_on_jump(
        jump, sudo_wrap(clone_cmd, sudo_password), timeout=180
    )
    if code != 0:
        return ToolCheckResult(False, tool_path, False, error=err or out)

    # chmod
    chmod_cmd = f"chmod +x {q(tool_path)}"
    run_on_jump(jump, sudo_wrap(chmod_cmd, sudo_password), timeout=10)

    # Проверяем что бинарь появился
    code, out, _ = run_on_jump(
        jump, f"test -f {q(tool_path)} && echo exists", timeout=10
    )
    if "exists" not in out:
        return ToolCheckResult(
            False, tool_path, True,
            error=f"Бинарь не найден после клонирования: {tool_path}"
        )

    logger.info(f"  upgrade_tool готов: {tool_path}")
    return ToolCheckResult(True, tool_path, True)


# ---------------------------------------------------------------------------
# Загрузка прошивки и распаковка
# ---------------------------------------------------------------------------

def create_remote_workdir(jump, base_dir: str, target_name: str) -> str:
    ts       = int(time.time())
    work_dir = f"{base_dir}/fw_{target_name}_{ts}"
    code, out, err = run_on_jump(jump, f"mkdir -p {q(work_dir)}", timeout=10)
    if code != 0:
        raise RuntimeError(f"mkdir failed: {err or out}")
    return work_dir


def upload_firmware(jump, local_path: str, remote_path: str) -> None:
    start_time   = time.monotonic()
    last_reported = {"pct": -1, "time": 0.0}

    def progress(transferred: int, total: int) -> None:
        if total <= 0:
            return
        pct = int(transferred * 100 / total)
        now = time.monotonic()
        if pct != last_reported["pct"] and (
            pct % 10 == 0
            or transferred == total
            or now - last_reported["time"] >= 10
        ):
            speed = transferred / max(now - start_time, 0.001) / 1e6
            eta   = (total - transferred) / max(speed * 1e6, 1.0)
            logger.info(
                f"  Загрузка: {pct}% ({transferred/1e6:.1f} MB), "
                f"{speed:.2f} MB/s, ETA {eta:.0f}s"
            )
            last_reported["pct"]  = pct
            last_reported["time"] = now

    with jump._client.open_sftp() as sftp:
        sftp.put(local_path, remote_path, callback=progress)


def find_first(jump, root: str, pattern: str) -> str | None:
    code, out, _ = run_on_jump(
        jump,
        f"find {q(root)} -type f -name {q(pattern)} | head -1",
        timeout=20,
    )
    return out.strip() or None


def extract_firmware(
    jump,
    zip_path:     str,
    img_name:     str,
    base_tmp_dir: str,
    target_name:  str,
) -> ExtractResult:
    try:
        work_dir   = create_remote_workdir(jump, base_tmp_dir, target_name)
        zip_name   = Path(zip_path).name
        remote_zip = f"{work_dir}/{zip_name}"

        logger.info(f"  Загрузка {zip_path} → {remote_zip}")
        upload_firmware(jump, zip_path, remote_zip)

        # Распаковываем .tar.zst из .zip
        logger.info(f"  unzip *.tar.zst → {work_dir}")
        code, out, err = run_on_jump(
            jump,
            f"unzip -o {q(remote_zip)} '*.tar.zst' -d {q(work_dir)}",
            timeout=180,
        )
        if code != 0:
            raise RuntimeError(f"unzip: {err or out}")

        tar_zst = find_first(jump, work_dir, "*.tar.zst")
        if not tar_zst:
            return ExtractResult(False, None, work_dir, ".tar.zst не найден в архиве")

        if img_name.lower() not in tar_zst.lower():
            return ExtractResult(
                False, None, work_dir,
                f"'{img_name}' не найден в имени .tar.zst: {tar_zst}"
            )

        tar_path = tar_zst.replace(".tar.zst", ".tar")

        logger.info(f"  zstd: {tar_zst} → {tar_path}")
        code, out, err = run_on_jump(
            jump, f"zstd -dc {q(tar_zst)} > {q(tar_path)}", timeout=300
        )
        if code != 0:
            raise RuntimeError(f"zstd: {err or out}")

        logger.info(f"  tar -xf: {tar_path} → {work_dir}")
        code, out, err = run_on_jump(
            jump, f"tar -xf {q(tar_path)} -C {q(work_dir)}", timeout=300
        )
        if code != 0:
            raise RuntimeError(f"tar: {err or out}")

        # Чистим промежуточные файлы
        run_on_jump(
            jump,
            f"rm -f {q(tar_path)} {q(tar_zst)} {q(remote_zip)}",
            timeout=10,
        )

        # Ищем .img (не appdata)
        img_path = find_first(jump, work_dir, "*.img")
        if not img_path:
            return ExtractResult(False, None, work_dir, "*.img не найден")
        if "appdata" in img_path.lower():
            # Пробуем найти rootfs.update.img явно
            img_path = find_first(jump, work_dir, "rootfs.update.img")
            if not img_path:
                return ExtractResult(
                    False, None, work_dir,
                    "Найден только appdata.img, rootfs.update.img отсутствует"
                )

        logger.info(f"  img готов: {img_path}")
        return ExtractResult(True, img_path, work_dir)

    except Exception as exc:
        return ExtractResult(False, None, "", str(exc))


# ---------------------------------------------------------------------------
# upgrade_tool LD — обнаружение устройства
# ---------------------------------------------------------------------------

def run_upgrade_tool_ld(
    jump,
    tool_path:    str,
    sudo_password: str | None = None,
) -> UpgradeResult:
    tool_dir = str(PurePosixPath(tool_path).parent)

    # Без sudo — просто cd && ./tool LD
    # С sudo — sudo -S sh -c 'cd DIR && TOOL LD'
    if sudo_password:
        inner = f"cd {tool_dir} && {tool_path} LD"
        cmd = f"echo {q(sudo_password)} | sudo -S -p '' sh -c {q(inner)}"
    else:
        cmd = f"cd {tool_dir} && {tool_path} LD"

    code, out, err = run_on_jump(jump, cmd, timeout=30)

    # upgrade_tool пишет ANSI escape-коды — очищаем перед парсингом
    ansi_escape = re.compile(r'\x1b\[[0-9;]*m')
    raw = ansi_escape.sub('', out + err)

    detected = "DevNo=" in raw or (
        "connected(" in raw.lower() and "connected(0)" not in raw.lower()
    )

    logger.info(f"  LD exit={code}, detected={detected}")
    logger.info(f"  LD raw: {raw[:300]!r}")
    return UpgradeResult(code, out, err, detected)


def wait_for_loader(
    jump,
    tool_path:    str,
    timeout_sec:  int = 120,
    poll_interval: float = 3.0,
    sudo_password: str | None = None,
) -> None:
    """
    Активно опрашивает upgrade_tool LD пока устройство не войдёт в loader mode.
    Бросает TimeoutError если за timeout_sec устройство не обнаружено.
    """
    logger.info(f"  Ожидание loader mode (timeout={timeout_sec}s)")

    deadline = time.monotonic() + timeout_sec
    attempt = 0
    t0 = time.monotonic()

    while time.monotonic() < deadline:
        attempt += 1
        elapsed = round(time.monotonic() - t0, 1)
        result = run_upgrade_tool_ld(jump, tool_path, sudo_password=sudo_password)
        logger.info(
            f"  LD attempt {attempt} (+{elapsed}s): "
            f"detected={result.success}, exit={result.exit_code}"
        )
        if result.success:
            logger.info(f"  Устройство в loader mode через {elapsed}с")
            return
        time.sleep(poll_interval)

    raise TimeoutError(
        f"Устройство не вошло в loader mode за {timeout_sec}с "
        f"(попыток: {attempt})"
    )


# ---------------------------------------------------------------------------
# upgrade_tool UF — прошивка
# ---------------------------------------------------------------------------

SUCCESS_RE = re.compile(r"\bsuccess\b", re.I)


def run_upgrade_tool_uf(
    jump,
    tool_path:    str,
    img_path:     str,
    sudo_password: str | None = None,
) -> UpgradeResult:
    """
    Запускает upgrade_tool UF.
    Команда: echo 'pass' | sudo -S sh -c 'cd /tool_dir && ./upgrade_tool UF /path/img'

    Важно: UF должен запускаться СРАЗУ после того как LD подтвердил
    что устройство в loader mode. Не делать лишних LD между ними.
    """
    tool_dir  = str(PurePosixPath(tool_path).parent)
    inner_cmd = f"cd {q(tool_dir)} && {q(tool_path)} UF {q(img_path)}"
    full_cmd  = sudo_wrap(inner_cmd, sudo_password)

    logger.info(f"  upgrade_tool UF: {img_path}")
    code, out, err = run_on_jump(jump, full_cmd, timeout=1800)
    raw     = out + err
    success = code == 0 and bool(SUCCESS_RE.search(raw))

    logger.info(f"  UF exit={code}, success={success}")
    logger.info(f"  UF вывод: {raw[:400]}")

    return UpgradeResult(code, out, err, success)


# ---------------------------------------------------------------------------
# reboot loader
# ---------------------------------------------------------------------------

def reboot_to_loader(
    jump,
    host:       str,
    reboot_cmd: str = "reboot loader",
) -> dict:
    """
    Отправляет команду reboot loader на таргет.
    SSH-сессия с таргетом оборвётся — это ожидаемо.
    Используем nohup + sleep 1 чтобы команда успела отправиться
    до закрытия канала.
    """
    cmd = f"nohup sh -c 'sleep 1; {reboot_cmd}' > /dev/null 2>&1 &"
    logger.info(f"  reboot loader → {host}")
    try:
        run_on_target(jump, host, cmd, timeout=5)
    except Exception as exc:
        logger.info(f"  SSH оборвался после reboot (ожидаемо): {exc!r}")
    return {"sent": True, "error": None}


# ---------------------------------------------------------------------------
# Ожидание подъёма таргета
# ---------------------------------------------------------------------------

def wait_for_host_up(
    jump,
    host:          str,
    timeout_sec:   int   = 300,
    poll_interval: float = 5.0,
) -> HostUpResult:
    logger.info(f"  Ожидание подъёма {host} (timeout={timeout_sec}s)")
    start    = time.monotonic()
    deadline = start + timeout_sec
    last_err = None

    while time.monotonic() < deadline:
        try:
            code, out, _ = run_on_jump(
                jump,
                f"ssh -o ConnectTimeout=5 -o StrictHostKeyChecking=no "
                f"-o UserKnownHostsFile=/dev/null root@{q(host)} 'echo up'",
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
    return HostUpResult(False, elapsed, last_err or f"Таргет не поднялся за {timeout_sec}с")


# ---------------------------------------------------------------------------
# uname
# ---------------------------------------------------------------------------

def get_uname(jump, host: str) -> UnameResult:
    code, out, err = run_on_target(jump, host, "uname -a", timeout=15)
    raw   = (out or err).strip()
    parts = raw.split()
    kernel_version = parts[2] if len(parts) >= 3 else None
    error = None if code == 0 else (err or out)
    logger.info(f"  uname: {raw}")
    return UnameResult(raw=raw, kernel_version=kernel_version, error=error)


# ---------------------------------------------------------------------------
# SerialLogger — picocom в отдельной SSH-сессии
# ---------------------------------------------------------------------------

class SerialLogger:
    """
    Запускает picocom на jump-хосте через jump2 (второе SSH-соединение).
    picocom стартует в фоне (&) и пишет лог в файл.
    stop() убивает процесс по PID и читает лог.

    Используем & echo $! чтобы получить PID и убить точно этот процесс,
    а не pkill по имени (который может убить чужой picocom).
    """

    def __init__(
        self,
        jump_serial,
        port:         str,
        baud:         int = 1500000,
        sudo_password: str | None = None,
    ):
        self._jump     = jump_serial
        self._port     = port
        self._baud     = baud
        self._sudo_pwd = sudo_password
        self._pid:     str | None = None
        self._thread:  threading.Thread | None = None
        self._log_file = f"/tmp/picocom_{port.replace('/', '_')}.log"

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        # Даём время picocom стартовать перед reboot
        time.sleep(1)
        logger.info(f"  SerialLogger запущен: {self._port} @ {self._baud}")

    def _run(self) -> None:
        """
        Запускает picocom в фоне, сохраняет PID.
        Используем sudo_wrap для корректной передачи пароля.
        """
        inner = (
            f"picocom -b {self._baud} {q(self._port)} "
            f"--logfile {q(self._log_file)} > /dev/null 2>&1 & echo $!"
        )
        cmd = sudo_wrap(inner, self._sudo_pwd)
        try:
            code, out, err = run_on_jump(self._jump, cmd, timeout=20)
            self._pid = out.strip() or None
            logger.info(f"  picocom PID={self._pid}")
        except Exception as exc:
            logger.warning(f"  SerialLogger._run ошибка: {exc!r}")

    def stop(self) -> list[str]:
        """Убивает picocom по PID, читает лог."""
        if self._pid:
            run_on_jump(
                self._jump,
                f"kill {q(self._pid)} 2>/dev/null || true",
                timeout=10,
            )
        if self._thread:
            self._thread.join(timeout=5)

        code, out, _ = run_on_jump(
            self._jump,
            f"cat {q(self._log_file)} 2>/dev/null; rm -f {q(self._log_file)}",
            timeout=20,
        )
        lines = out.splitlines() if out else []
        logger.info(f"  SerialLogger: прочитано {len(lines)} строк")
        return lines


# ---------------------------------------------------------------------------
# OTA: копирование firmware на таргет
# ---------------------------------------------------------------------------

def scp_to_target(
        jump,
        local_path: str,
        host: str,
        remote_path: str,
        sudo_password: str | None = None,
) -> dict:
    """Копирует файл через scp на таргет."""
    if sudo_password:
        cmd = (
            f"echo {q(sudo_password)} | sudo -S scp "
            f"-o StrictHostKeyChecking=no {q(local_path)} "
            f"root@{q(host)}:{q(remote_path)}"
        )
    else:
        cmd = (
            f"scp -o StrictHostKeyChecking=no "
            f"{q(local_path)} root@{q(host)}:{q(remote_path)}"
        )

    code, out, err = run_on_jump(jump, cmd, timeout=60)
    return {
        "success": code == 0,
        "exit_code": code,
        "output": out + err,
    }


# ---------------------------------------------------------------------------
# OTA: update_util update
# ---------------------------------------------------------------------------

def run_update_util(
        jump,
        host: str,
        img_name: str,
        sudo_password: str | None = None,
) -> dict:
    """Выполняет 'update_util update' на таргете."""
    cmd = "update_util update"

    if sudo_password:
        ssh_cmd = (
            f"echo {q(sudo_password)} | sudo -S ssh "
            f"-o ConnectTimeout=5 -o StrictHostKeyChecking=no "
            f"-o UserKnownHostsFile=/dev/null "
            f"root@{q(host)} {q(cmd)}"
        )
    else:
        ssh_cmd = (
            f"ssh -o ConnectTimeout=5 -o StrictHostKeyChecking=no "
            f"-o UserKnownHostsFile=/dev/null "
            f"root@{q(host)} {q(cmd)}"
        )

    code, out, err = run_on_jump(jump, ssh_cmd, timeout=120)
    raw = (out + err).lower()
    bad = any(x in raw for x in ["error", "fail", "failed", "timeout", "panic"])
    success = code == 0 and not bad
    return {
        "success": success,
        "exit_code": code,
        "stdout": out,
        "stderr": err,
    }

def run_upgrade_tool_ef(
    jump,
    tool_path: str,
    img_path: str,
    sudo_password: str | None = None,
) -> UpgradeResult:
    tool_dir = str(PurePosixPath(tool_path).parent)
    inner_cmd = f"cd {q(tool_dir)} && {q(tool_path)} EF {q(img_path)}"
    full_cmd = sudo_wrap(inner_cmd, sudo_password)

    logger.info(f"  upgrade_tool EF: {img_path}")
    code, out, err = run_on_jump(jump, full_cmd, timeout=1800)
    raw = out + err
    raw_l = raw.lower()

    bad = any(x in raw_l for x in [
        "creating comm object failed",
        "segmentation fault",
        "panic",
        "timeout",
    ])
    allowed_fail = "test device fail" in raw_l
    has_erasing_finish = bool(ERASING_FINISH_RE.search(raw))
    success = not bad and (allowed_fail or has_erasing_finish)

    logger.info(f"  EF exit={code}, success={success}")
    logger.info(f"  EF вывод: {raw[:1000]}")

    return UpgradeResult(code, out, err, success)