from __future__ import annotations

import re
import time
import threading
from utils.firmware.ssh import q

from utils.firmware.ssh import sudo_wrap, run_on_jump
from utils.logger import logger



ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


KEEP_RE = re.compile(
    r"(reboot|rockusb|loader|erasing|finish|success|fail|error|panic|"
    r"uboot|u-boot|linux|boot|kernel|update|download|upgrade)",
    re.IGNORECASE,
)



class SerialLogger:
    """
    Запускает picocom на jump2 в фоне (& echo $! → PID).
    stop() убивает по PID и читает лог-файл.

    Почему PID, а не pkill:
      pkill -f picocom убьёт любой picocom на хосте, в т.ч. чужой.
      PID из & echo $! гарантирует kill именно нашего процесса.
    """

    def __init__(
        self,
        jump_serial,
        port:          str,
        baud:          int = 1500000,
        sudo_password: str | None = None,
    ):
        self._jump     = jump_serial
        self._port     = port
        self._baud     = baud
        self._sudo_pwd = sudo_password
        self._pid:     str | None = None
        self._thread:  threading.Thread | None = None
        self._log_file = f"/tmp/picocom_{port.replace('/', '_')}.log"
        self._debug_file = f"/tmp/picocom_{port.replace('/', '_')}.debug.log"

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        time.sleep(1)   # даём picocom стартовать
        logger.info(f"  SerialLogger: {self._port} @ {self._baud}")
        if self._pid:
            ps_cmd = f"ps -p {q(self._pid)} -o pid=,stat=,cmd= 2>/dev/null || true"
            code, out, err = run_on_jump(
                self._jump,
                sudo_wrap(ps_cmd, self._sudo_pwd),
                timeout=10,
            )
            logger.info(
                "  SerialLogger process check: exit=%s pid=%s output=%r stderr=%r",
                code,
                self._pid,
                out.strip(),
                err.strip(),
            )
            if not out.strip():
                logger.warning("  SerialLogger picocom process is not running after start")
                debug = self._read_debug_log()
                if debug:
                    logger.warning("  SerialLogger picocom debug:\n%s", debug.strip())
        else:
            logger.warning("  SerialLogger did not receive picocom PID")
            debug = self._read_debug_log()
            if debug:
                logger.warning("  SerialLogger picocom debug:\n%s", debug.strip())

    def _run(self) -> None:
        inner = (
            f"rm -f {q(self._log_file)} {q(self._debug_file)}; "
            f"setsid sh -c "
            f"{q(f'tail -f /dev/null | picocom -b {self._baud} {q(self._port)} --logfile {q(self._log_file)}')} "
            f"> {q(self._debug_file)} 2>&1 & echo $!"
        )
        cmd = sudo_wrap(inner, self._sudo_pwd)
        try:
            code, out, err = run_on_jump(self._jump, cmd, timeout=20)
            self._pid = out.strip() or None
            logger.info(f"  picocom start exit={code} PID={self._pid} stderr={err.strip()!r}")
        except Exception as exc:
            logger.warning(f"  SerialLogger._run: {exc!r}")

    def _read_debug_log(self) -> str:
        cmd = f"cat {q(self._debug_file)} 2>/dev/null || true"
        try:
            _, out, err = run_on_jump(
                self._jump,
                sudo_wrap(cmd, self._sudo_pwd),
                timeout=10,
            )
        except Exception as exc:
            return f"failed to read picocom debug log: {exc!r}"
        return (out or err or "").strip()

    def wait_for_pattern(
        self,
        pattern: re.Pattern,
        timeout_sec: int = 120,
        poll_interval: float = 2.0,
    ) -> bool:

        logger.info(f"  Ожидание паттерна {pattern.pattern!r} (timeout={timeout_sec}s)")
        deadline = time.monotonic() + timeout_sec

        while time.monotonic() < deadline:
            cmd = f"cat {q(self._log_file)} 2>/dev/null"
            code, out, _ = run_on_jump(
                self._jump,
                sudo_wrap(cmd, self._sudo_pwd),
                timeout=10,
            )
            if code == 0 and pattern.search(ANSI_RE.sub("", out)):
                logger.info(f"  Паттерн найден: {pattern.pattern!r}")
                return True
            time.sleep(poll_interval)

        logger.warning(f"  Паттерн не найден за {timeout_sec}с")
        return False

    @staticmethod
    def format_serial_log(lines: list[str]) -> list[str]:
        """
        Фильтрует и очищает строки serial-лога:
        - удаляет ANSI escape-коды
        - оставляет только строки с ключевыми словами (KEEP_RE)
        - убирает дубликаты соседних строк
        - нормализует пробелы
        """
        out  = []
        last = None

        for raw in lines:
            line = ANSI_RE.sub("", raw).replace("\r", "").strip()
            if not line or not KEEP_RE.search(line):
                continue
            line = re.sub(r"\s+", " ", line)
            if line == last:
                continue
            out.append(line)
            last = line

        return out

    def stop(self) -> list[str]:
        """Останавливает picocom, возвращает сырые строки лога."""
        if self._pid:
            pid = int(self._pid)
            kill_cmd = f"kill -TERM -- -{pid} 2>/dev/null || kill {pid} 2>/dev/null || true"
            run_on_jump(self._jump, sudo_wrap(kill_cmd, self._sudo_pwd), timeout=10)
        if self._thread:
            self._thread.join(timeout=5)

        collect_cmd = (
            f"echo '__SERIAL_LOG_STAT__'; "
            f"ls -l {q(self._log_file)} 2>&1 || true; "
            f"echo '__SERIAL_LOG_BODY__'; "
            f"cat {q(self._log_file)} 2>/dev/null || true; "
            f"echo '__SERIAL_LOG_END__'; "
            f"echo '__PICOCOM_DEBUG_STAT__'; "
            f"ls -l {q(self._debug_file)} 2>&1 || true; "
            f"echo '__PICOCOM_DEBUG_BODY__'; "
            f"cat {q(self._debug_file)} 2>/dev/null || true; "
            f"echo '__PICOCOM_DEBUG_END__'; "
            f"rm -f {q(self._log_file)} {q(self._debug_file)} 2>/dev/null || true"
        )
        code, out, err = run_on_jump(
            self._jump,
            sudo_wrap(collect_cmd, self._sudo_pwd),
            timeout=20,
        )
        logger.info(
            "  SerialLogger collect: exit=%s stdout_len=%s stderr_len=%s",
            code,
            len(out or ""),
            len(err or ""),
        )
        if err:
            logger.warning("  SerialLogger collect stderr: %s", err.strip())

        collect_output = out or ""
        raw_body = collect_output
        if "__SERIAL_LOG_BODY__" in raw_body:
            raw_body = raw_body.split("__SERIAL_LOG_BODY__", 1)[1]
        if "__SERIAL_LOG_END__" in raw_body:
            raw_body = raw_body.split("__SERIAL_LOG_END__", 1)[0]
        raw_body = raw_body.strip("\n")

        lines  = raw_body.splitlines() if raw_body else []
        if not lines:
            debug_body = collect_output
            if "__PICOCOM_DEBUG_BODY__" in debug_body:
                debug_body = debug_body.split("__PICOCOM_DEBUG_BODY__", 1)[1]
            if "__PICOCOM_DEBUG_END__" in debug_body:
                debug_body = debug_body.split("__PICOCOM_DEBUG_END__", 1)[0]
            debug_body = debug_body.strip()
            lines = [
                "[serial log empty]",
                "collect stdout:",
                collect_output.strip() or "(empty)",
                "collect stderr:",
                err.strip() or "(empty)",
                "picocom debug:",
                debug_body or "(empty)",
            ]
        pretty = self.format_serial_log(lines)

        logger.info(
            f"  SerialLogger: raw={len(lines)} lines, "
            f"filtered={len(pretty)} lines"
        )
        for line in pretty[-80:]:
            logger.info(f"  SERIAL: {line}")

        return lines
