from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field

from utils.logger import logger
from utils.power.akip1160 import Akip1160, AkipConfig, RemoteAkip1160
from utils.ssh_command import q
from utils.usb_serial import resolve_local_usb_serial_reference, resolve_remote_usb_serial_reference


@dataclass(slots=True)
class DevicePingResult:
    name: str
    host: str
    success: bool
    stdout: str
    stderr: str
    exit_code: int


@dataclass(slots=True)
class PowerCycleResult:
    index: int
    success: bool
    errors: list[str] = field(default_factory=list)
    devices: list[DevicePingResult] = field(default_factory=list)
    elapsed_sec: float = 0.0


@dataclass(slots=True)
class PowerRebootResult:
    success: bool
    cycles: list[PowerCycleResult]
    akip_idn: str
    akip_port: str
    elapsed_sec: float


@dataclass(slots=True)
class PowerVoltageCheckResult:
    success: bool
    test_voltage: float
    nominal_voltage: float
    test_cycle: PowerCycleResult
    restore_cycle: PowerCycleResult
    akip_idn: str
    akip_port: str
    elapsed_sec: float


def ping_device(host: str, *, count: int, timeout_sec: int, jump=None) -> tuple[int, str, str]:
    cmd = ["ping", "-c", str(count), "-W", str(timeout_sec), host]
    logger.info("power reboot ping command: %s", " ".join(cmd))
    if jump is not None:
        return jump.run(
            f"ping -c {int(count)} -W {int(timeout_sec)} {q(host)}",
            timeout=count * timeout_sec + 10,
        )
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=(count * timeout_sec + 5))
    return completed.returncode, completed.stdout, completed.stderr


def check_devices(devices: list[dict], *, count: int, timeout_sec: int, jump=None) -> list[DevicePingResult]:
    results: list[DevicePingResult] = []
    for device in devices:
        name = str(device.get("name") or device.get("host"))
        host = str(device["host"])
        try:
            code, out, err = ping_device(host, count=count, timeout_sec=timeout_sec, jump=jump)
        except subprocess.TimeoutExpired as exc:
            code = 124
            out = exc.stdout or ""
            err = exc.stderr or "ping timeout"

        result = DevicePingResult(
            name=name,
            host=host,
            success=(code == 0),
            stdout=out,
            stderr=err,
            exit_code=code,
        )
        logger.info(
            "power reboot device %s (%s): %s exit=%s",
            result.name,
            result.host,
            "available" if result.success else "unavailable",
            result.exit_code,
        )
        results.append(result)
    return results


def run_power_cycle(
    *,
    psu: Akip1160,
    index: int,
    voltage: float,
    power_off_sec: float,
    boot_wait_sec: float,
    devices: list[dict],
    ping_count: int,
    ping_timeout_sec: int,
    jump=None,
) -> PowerCycleResult:
    started = time.monotonic()
    errors: list[str] = []
    device_results: list[DevicePingResult] = []
    power_on = False

    logger.info("power reboot cycle %s: output off, wait %.1fs", index, power_off_sec)
    try:
        psu.output(False)
        if power_off_sec > 0:
            time.sleep(power_off_sec)

        logger.info("power reboot cycle %s: set voltage %.2fV", index, voltage)
        psu.set_voltage(voltage)
        time.sleep(2)
        psu.output(True)
        power_on = True
        logger.info("power reboot cycle %s: output on, boot wait %.1fs", index, boot_wait_sec)
        time.sleep(boot_wait_sec)

        device_results = check_devices(
            devices,
            count=ping_count,
            timeout_sec=ping_timeout_sec,
            jump=jump,
        )
        for device in device_results:
            if not device.success:
                errors.append(f"{device.name} ({device.host}) is unavailable")
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        logger.exception("power reboot cycle %s failed", index)
    finally:
        if power_on:
            logger.info("power reboot cycle %s: leaving output on", index)
        else:
            try:
                logger.warning(
                    "power reboot cycle %s: output was not confirmed on, trying to restore %.2fV output",
                    index,
                    voltage,
                )
                psu.set_voltage(voltage)
                time.sleep(1)
                psu.output(True)
                logger.info("power reboot cycle %s: emergency output on sent", index)
            except Exception as exc:
                errors.append(f"emergency power on failed: {type(exc).__name__}: {exc}")
                logger.exception("power reboot cycle %s emergency power on failed", index)

    elapsed = time.monotonic() - started
    return PowerCycleResult(
        index=index,
        success=not errors,
        errors=errors,
        devices=device_results,
        elapsed_sec=elapsed,
    )


def _build_devices(targets_config: dict | None) -> list[dict]:
    return [
        {"name": name, "host": target["host"]}
        for name, target in (targets_config or {}).items()
        if isinstance(target, dict) and target.get("host")
    ]


def _build_psu_config(
    config: dict,
    *,
    usb_serial_config: dict | None = None,
    jump=None,
) -> tuple[AkipConfig, str]:
    akip_cfg = config.get("akip", {})
    port_reference = str(akip_cfg.get("serial_device") or akip_cfg.get("port") or "akip")
    if jump is not None:
        port_resolution = resolve_remote_usb_serial_reference(jump, port_reference, usb_serial_config or {})
        logger.info("AKIP serial port on jump: %s", port_resolution.summary())
    else:
        port_resolution = resolve_local_usb_serial_reference(port_reference, usb_serial_config or {})
        logger.info("AKIP serial port local: %s", port_resolution.summary())

    psu_config = AkipConfig(
        port=port_resolution.path,
        baudrate=int(akip_cfg.get("baudrate", 115200)),
        timeout_sec=float(akip_cfg.get("timeout_sec", 1.0)),
        write_timeout_sec=float(akip_cfg.get("write_timeout_sec", 1.0)),
        terminator=str(akip_cfg.get("terminator", "\n")).encode("utf-8").decode("unicode_escape"),
        startup_delay_sec=float(akip_cfg.get("startup_delay_sec", 0.2)),
        channel=akip_cfg.get("channel"),
        numeric_output=bool(akip_cfg.get("numeric_output", False)),
    )
    return psu_config, port_resolution.path


def _psu_context(jump, psu_config: AkipConfig):
    psu_class = RemoteAkip1160 if jump is not None else Akip1160
    psu_args = (jump, psu_config) if jump is not None else (psu_config,)
    return psu_class(*psu_args)


def run_power_reboot_cycles(
    config: dict,
    *,
    targets_config: dict | None = None,
    usb_serial_config: dict | None = None,
    jump=None,
) -> PowerRebootResult:
    started = time.monotonic()

    psu_config, akip_port = _build_psu_config(
        config,
        usb_serial_config=usb_serial_config,
        jump=jump,
    )
    akip_cfg = config.get("akip", {})
    voltage = float(akip_cfg.get("voltage", 24))
    cycles_count = int(config.get("cycles", 1))
    power_off_sec = float(config.get("power_off_sec", 2))
    boot_wait_sec = float(config.get("boot_wait_sec", 8))
    between_cycles_sec = float(config.get("between_cycles_sec", 4))
    ping_cfg = config.get("ping", {})
    ping_count = int(ping_cfg.get("count", 4))
    ping_timeout_sec = int(ping_cfg.get("timeout_sec", 3))
    devices = _build_devices(targets_config)

    if not devices:
        raise ValueError("No power reboot targets found in ssh target config")

    cycles: list[PowerCycleResult] = []
    with _psu_context(jump, psu_config) as psu:
        akip_idn = psu.idn()
        logger.info("AKIP-1160 IDN: %s", akip_idn)

        for index in range(1, cycles_count + 1):
            cycle = run_power_cycle(
                psu=psu,
                index=index,
                voltage=voltage,
                power_off_sec=power_off_sec,
                boot_wait_sec=boot_wait_sec,
                devices=devices,
                ping_count=ping_count,
                ping_timeout_sec=ping_timeout_sec,
                jump=jump,
            )
            cycles.append(cycle)
            logger.info(
                "power reboot cycle %s/%s: success=%s elapsed=%.2fs errors=%s",
                index,
                cycles_count,
                cycle.success,
                cycle.elapsed_sec,
                cycle.errors,
            )
            if index < cycles_count:
                time.sleep(between_cycles_sec)

    return PowerRebootResult(
        success=all(cycle.success for cycle in cycles),
        cycles=cycles,
        akip_idn=akip_idn,
        akip_port=akip_port,
        elapsed_sec=time.monotonic() - started,
    )


def run_power_voltage_check(
    config: dict,
    *,
    test_voltage: float,
    targets_config: dict | None = None,
    usb_serial_config: dict | None = None,
    jump=None,
) -> PowerVoltageCheckResult:
    started = time.monotonic()

    psu_config, akip_port = _build_psu_config(
        config,
        usb_serial_config=usb_serial_config,
        jump=jump,
    )
    akip_cfg = config.get("akip", {})
    nominal_voltage = float(akip_cfg.get("voltage", 24))
    power_off_sec = float(config.get("power_off_sec", 2))
    boot_wait_sec = float(config.get("boot_wait_sec", 8))
    ping_cfg = config.get("ping", {})
    ping_count = int(ping_cfg.get("count", 4))
    ping_timeout_sec = int(ping_cfg.get("timeout_sec", 3))
    devices = _build_devices(targets_config)

    if not devices:
        raise ValueError("No power voltage targets found in ssh target config")

    with _psu_context(jump, psu_config) as psu:
        akip_idn = psu.idn()
        logger.info("AKIP-1160 IDN: %s", akip_idn)

        test_cycle = run_power_cycle(
            psu=psu,
            index=1,
            voltage=float(test_voltage),
            power_off_sec=power_off_sec,
            boot_wait_sec=boot_wait_sec,
            devices=devices,
            ping_count=ping_count,
            ping_timeout_sec=ping_timeout_sec,
            jump=jump,
        )

        restore_cycle = run_power_cycle(
            psu=psu,
            index=2,
            voltage=nominal_voltage,
            power_off_sec=power_off_sec,
            boot_wait_sec=boot_wait_sec,
            devices=devices,
            ping_count=ping_count,
            ping_timeout_sec=ping_timeout_sec,
            jump=jump,
        )

    return PowerVoltageCheckResult(
        success=test_cycle.success and restore_cycle.success,
        test_voltage=float(test_voltage),
        nominal_voltage=nominal_voltage,
        test_cycle=test_cycle,
        restore_cycle=restore_cycle,
        akip_idn=akip_idn,
        akip_port=akip_port,
        elapsed_sec=time.monotonic() - started,
    )
