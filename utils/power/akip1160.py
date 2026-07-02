from __future__ import annotations

import json
import re
import time

from utils.logger import logger
from utils.power.models import AkipConfig
from utils.ssh_command import q


class SerialDependencyError(RuntimeError):
    pass


class AkipError(RuntimeError):
    pass


class Akip1160:
    def __init__(self, config: AkipConfig):
        self.config = config
        self._serial = None

    def __enter__(self) -> "Akip1160":
        try:
            import serial
        except ImportError as exc:
            raise SerialDependencyError("pyserial is required for AKIP-1160 power tests") from exc

        self._serial = serial.Serial(
            port=self.config.port,
            baudrate=self.config.baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=self.config.timeout_sec,
            write_timeout=self.config.write_timeout_sec,
        )
        if self.config.startup_delay_sec > 0:
            time.sleep(self.config.startup_delay_sec)
        self._serial.reset_input_buffer()
        self._serial.reset_output_buffer()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None

    def write(self, command: str) -> None:
        if self._serial is None:
            raise AkipError("serial port is not open")
        logger.info("AKIP local write: %s", command)
        payload = f"{command}{self.config.terminator}".encode("ascii")
        self._serial.write(payload)
        self._serial.flush()

    def query(self, command: str) -> str:
        if self._serial is None:
            raise AkipError("serial port is not open")
        logger.info("AKIP local query: %s", command)
        self.write(command)
        response = self._serial.readline().decode("ascii", errors="replace").strip()
        logger.info("AKIP local response: %s", response)
        return response

    def idn(self) -> str:
        return self.query("*IDN?")

    def set_voltage(self, volts: float) -> None:
        self._write_with_channel(f"VOLT {volts:g}")

    def measure_current(self) -> float:
        if self.config.channel is not None:
            self.write(f"INST:NSEL {self.config.channel}")
        return _parse_float_response(self.query(self.config.current_query), "AKIP current")

    def output(self, enabled: bool) -> None:
        if self.config.numeric_output:
            value = "1" if enabled else "0"
        else:
            value = "ON" if enabled else "OFF"
        self._write_with_channel(f"OUTP {value}")

    def _write_with_channel(self, command: str) -> None:
        if self.config.channel is not None:
            self.write(f"INST:NSEL {self.config.channel}")
        self.write(command)


class RemoteAkip1160:
    def __init__(self, jump, config: AkipConfig):
        self.jump = jump
        self.config = config

    def __enter__(self) -> "RemoteAkip1160":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def write(self, command: str) -> None:
        self._run_serial("write", command)

    def query(self, command: str) -> str:
        return self._run_serial("query", command).strip()

    def idn(self) -> str:
        return self.query("*IDN?")

    def set_voltage(self, volts: float) -> None:
        self._write_with_channel(f"VOLT {volts:g}")

    def measure_current(self) -> float:
        if self.config.channel is not None:
            self.write(f"INST:NSEL {self.config.channel}")
        return _parse_float_response(self.query(self.config.current_query), "AKIP current")

    def output(self, enabled: bool) -> None:
        if self.config.numeric_output:
            value = "1" if enabled else "0"
        else:
            value = "ON" if enabled else "OFF"
        self._write_with_channel(f"OUTP {value}")

    def _write_with_channel(self, command: str) -> None:
        if self.config.channel is not None:
            self.write(f"INST:NSEL {self.config.channel}")
        self.write(command)

    def _run_serial(self, action: str, command: str) -> str:
        logger.info("AKIP remote %s: %s", action, command)
        script = r"""
import json
import sys
import time

cfg = json.loads(sys.argv[1])
action = sys.argv[2]
command = sys.argv[3]

try:
    import serial
except ImportError:
    print("pyserial is required on jump host for AKIP-1160 power tests", file=sys.stderr)
    sys.exit(127)

ser = serial.Serial(
    port=cfg["port"],
    baudrate=int(cfg["baudrate"]),
    bytesize=serial.EIGHTBITS,
    parity=serial.PARITY_NONE,
    stopbits=serial.STOPBITS_ONE,
    timeout=float(cfg["timeout_sec"]),
    write_timeout=float(cfg["write_timeout_sec"]),
)
try:
    startup_delay = float(cfg["startup_delay_sec"])
    if startup_delay > 0:
        time.sleep(startup_delay)
    ser.reset_input_buffer()
    ser.reset_output_buffer()
    payload = f"{command}{cfg['terminator']}".encode("ascii")
    ser.write(payload)
    ser.flush()
    if action == "query":
        print(ser.readline().decode("ascii", errors="replace").strip())
finally:
    ser.close()
""".strip()
        payload = json.dumps(
            {
                "port": self.config.port,
                "baudrate": self.config.baudrate,
                "timeout_sec": self.config.timeout_sec,
                "write_timeout_sec": self.config.write_timeout_sec,
                "terminator": self.config.terminator,
                "startup_delay_sec": self.config.startup_delay_sec,
            },
            ensure_ascii=True,
        )
        cmd = f"python3 -c {q(script)} {q(payload)} {q(action)} {q(command)}"
        code, out, err = self.jump.run(cmd, timeout=20)
        if code == 127:
            raise SerialDependencyError(err.strip() or "pyserial is required on jump host")
        if code != 0:
            raise AkipError(
                f"remote AKIP serial command failed: action={action} command={command!r} "
                f"exit={code} stdout={out.strip()} stderr={err.strip()}"
            )
        if out.strip():
            logger.info("AKIP remote response: %s", out.strip())
        return out


def _parse_float_response(response: str, label: str) -> float:
    match = re.search(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", response)
    if not match:
        raise AkipError(f"{label} response is not numeric: {response!r}")
    return float(match.group(0))
