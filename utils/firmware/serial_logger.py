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

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        time.sleep(1)   # даём picocom стартовать
        logger.info(f"  SerialLogger: {self._port} @ {self._baud}")

    def _run(self) -> None:
        inner = (
            f"picocom -b {self._baud} {q(self._port)} "
            f"--logfile {q(self._log_file)} > /dev/null 2>&1 & echo $!"
        )
        cmd = sudo_wrap(inner, self._sudo_pwd)
        try:
            _, out, _ = run_on_jump(self._jump, cmd, timeout=20)
            self._pid = out.strip() or None
            logger.info(f"  picocom PID={self._pid}")
        except Exception as exc:
            logger.warning(f"  SerialLogger._run: {exc!r}")

    def wait_for_pattern(
        self,
        pattern: re.Pattern,
        timeout_sec: int = 120,
        poll_interval: float = 2.0,
    ) -> bool:

        logger.info(f"  Ожидание паттерна {pattern.pattern!r} (timeout={timeout_sec}s)")
        deadline = time.monotonic() + timeout_sec

        while time.monotonic() < deadline:
            code, out, _ = run_on_jump(
                self._jump,
                f"cat {q(self._log_file)} 2>/dev/null",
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
            run_on_jump(
                self._jump,
                f"kill {q(self._pid)} 2>/dev/null || true",
                timeout=10,
            )
        if self._thread:
            self._thread.join(timeout=5)

        _, out, _ = run_on_jump(
            self._jump,
            f"cat {q(self._log_file)} 2>/dev/null; rm -f {q(self._log_file)}",
            timeout=20,
        )
        lines  = out.splitlines() if out else []
        pretty = self.format_serial_log(lines)

        logger.info(
            f"  SerialLogger: raw={len(lines)} lines, "
            f"filtered={len(pretty)} lines"
        )
        for line in pretty[-80:]:
            logger.info(f"  SERIAL: {line}")

        return lines