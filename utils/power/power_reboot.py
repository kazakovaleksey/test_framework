from __future__ import annotations

from datetime import datetime
import subprocess
import time

from utils.logger import logger
from utils.network import build_ping_command
from utils.power.akip1160 import Akip1160, RemoteAkip1160
from utils.power.models import (
    AkipConfig,
    DevicePingResult,
    PowerEvent,
    PowerCycleResult,
    PowerRebootResult,
    PowerVoltageCheckResult,
)
from utils.usb_serial import resolve_local_usb_serial_reference, resolve_remote_usb_serial_reference


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def _record_event(events: list[PowerEvent], started: float, action: str, details: str = "") -> None:
    event = PowerEvent(
        time=_now_iso(),
        elapsed_sec=round(time.monotonic() - started, 3),
        action=action,
        details=details,
    )
    events.append(event)
    if details:
        logger.info("power timeline +%.3fs %s: %s", event.elapsed_sec, action, details)
    else:
        logger.info("power timeline +%.3fs %s", event.elapsed_sec, action)


def ping_device(
    host: str,
    *,
    count: int,
    timeout_sec: int,
    interface: str | None = None,
    jump=None,
) -> tuple[int, str, str, str]:
    command = build_ping_command(
        host,
        count=count,
        wait_sec=timeout_sec,
        interface=interface,
    )
    logger.info("power reboot ping command: %s", command)
    if jump is not None:
        code, out, err = jump.run(
            command,
            timeout=count * timeout_sec + 10,
        )
        return code, out, err, command

    cmd = ["ping"]
    if interface:
        cmd.extend(["-I", interface])
    cmd.extend(["-c", str(count), "-W", str(timeout_sec), host])
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=(count * timeout_sec + 5))
    return completed.returncode, completed.stdout, completed.stderr, command


def check_devices(
    devices: list[dict],
    *,
    count: int,
    timeout_sec: int,
    retry_count: int,
    retry_interval_sec: float,
    jump=None,
) -> list[DevicePingResult]:
    results: list[DevicePingResult] = []
    for device in devices:
        name = str(device.get("name") or device.get("host"))
        host = str(device["host"])
        jump_ifname = device.get("jump_ifname")
        command = ""
        code = 1
        out = ""
        err = ""
        attempts_done = 0
        device_started = time.monotonic()
        started_at = _now_iso()

        for attempt in range(1, max(1, retry_count) + 1):
            attempts_done = attempt
            try:
                code, out, err, command = ping_device(
                    host,
                    count=count,
                    timeout_sec=timeout_sec,
                    interface=jump_ifname,
                    jump=jump,
                )
            except subprocess.TimeoutExpired as exc:
                code = 124
                out = exc.stdout or ""
                err = exc.stderr or "ping timeout"

            logger.info(
                "power reboot device %s (%s) via %s: attempt=%s/%s exit=%s",
                name,
                host,
                jump_ifname or "default route",
                attempt,
                max(1, retry_count),
                code,
            )
            if code == 0:
                break
            if attempt < max(1, retry_count) and retry_interval_sec > 0:
                logger.info(
                    "power reboot device %s (%s) via %s: wait %.1fs before retry",
                    name,
                    host,
                    jump_ifname or "default route",
                    retry_interval_sec,
                )
                time.sleep(retry_interval_sec)

        result = DevicePingResult(
            name=name,
            host=host,
            success=(code == 0),
            stdout=out,
            stderr=err,
            exit_code=code,
            command=command,
            jump_ifname=jump_ifname,
            jump_iface_ip=device.get("jump_iface_ip"),
            jump_port=device.get("jump_port"),
            attempts=attempts_done,
            started_at=started_at,
            finished_at=_now_iso(),
            elapsed_sec=round(time.monotonic() - device_started, 3),
        )
        logger.info(
            "power reboot device %s (%s) via %s: %s exit=%s attempts=%s",
            result.name,
            result.host,
            result.jump_ifname or "default route",
            "available" if result.success else "unavailable",
            result.exit_code,
            result.attempts,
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
    ping_retry_count: int,
    ping_retry_interval_sec: float,
    jump=None,
) -> PowerCycleResult:
    started = time.monotonic()
    started_at = _now_iso()
    errors: list[str] = []
    device_results: list[DevicePingResult] = []
    events: list[PowerEvent] = []
    power_on = False

    logger.info("power reboot cycle %s: output off, wait %.1fs", index, power_off_sec)
    try:
        _record_event(events, started, "output_off", f"cycle={index}")
        psu.output(False)
        if power_off_sec > 0:
            _record_event(events, started, "power_off_wait_start", f"{power_off_sec:.1f}s")
            time.sleep(power_off_sec)
            _record_event(events, started, "power_off_wait_done", f"{power_off_sec:.1f}s")

        logger.info("power reboot cycle %s: set voltage %.2fV", index, voltage)
        _record_event(events, started, "set_voltage", f"{voltage:.2f}V")
        psu.set_voltage(voltage)
        _record_event(events, started, "voltage_set_done", f"{voltage:.2f}V")
        _record_event(events, started, "pre_output_on_wait_start", "2.0s")
        time.sleep(2)
        _record_event(events, started, "pre_output_on_wait_done", "2.0s")
        _record_event(events, started, "output_on", f"cycle={index}")
        psu.output(True)
        power_on = True
        logger.info("power reboot cycle %s: output on, boot wait %.1fs", index, boot_wait_sec)
        _record_event(events, started, "boot_wait_start", f"{boot_wait_sec:.1f}s")
        time.sleep(boot_wait_sec)
        _record_event(events, started, "boot_wait_done", f"{boot_wait_sec:.1f}s")

        _record_event(
            events,
            started,
            "ping_checks_start",
            f"devices={len(devices)} count={ping_count} timeout={ping_timeout_sec}s retries={ping_retry_count}",
        )
        device_results = check_devices(
            devices,
            count=ping_count,
            timeout_sec=ping_timeout_sec,
            retry_count=ping_retry_count,
            retry_interval_sec=ping_retry_interval_sec,
            jump=jump,
        )
        _record_event(events, started, "ping_checks_done", f"devices={len(device_results)}")
        for device in device_results:
            if not device.success:
                errors.append(f"{device.name} ({device.host}) is unavailable")
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        _record_event(events, started, "cycle_exception", f"{type(exc).__name__}: {exc}")
        logger.exception("power reboot cycle %s failed", index)
    finally:
        if power_on:
            logger.info("power reboot cycle %s: leaving output on", index)
            _record_event(events, started, "cycle_finish_power_on", f"cycle={index}")
        else:
            try:
                logger.warning(
                    "power reboot cycle %s: output was not confirmed on, trying to restore %.2fV output",
                    index,
                    voltage,
                )
                _record_event(events, started, "emergency_restore_start", f"{voltage:.2f}V")
                psu.set_voltage(voltage)
                time.sleep(1)
                psu.output(True)
                _record_event(events, started, "emergency_restore_done", f"{voltage:.2f}V")
                logger.info("power reboot cycle %s: emergency output on sent", index)
            except Exception as exc:
                errors.append(f"emergency power on failed: {type(exc).__name__}: {exc}")
                _record_event(events, started, "emergency_restore_failed", f"{type(exc).__name__}: {exc}")
                logger.exception("power reboot cycle %s emergency power on failed", index)

    elapsed = time.monotonic() - started
    return PowerCycleResult(
        index=index,
        success=not errors,
        errors=errors,
        devices=device_results,
        elapsed_sec=elapsed,
        started_at=started_at,
        finished_at=_now_iso(),
        events=events,
    )


def _build_devices(targets_config: dict | None, jump_interfaces: list[dict] | None = None) -> list[dict]:
    interfaces = [
        item
        for item in (jump_interfaces or [])
        if isinstance(item, dict) and item.get("name")
    ]
    devices = []
    for name, target in (targets_config or {}).items():
        if not isinstance(target, dict) or not target.get("host"):
            continue
        if not interfaces:
            devices.append({"name": name, "host": target["host"]})
            continue
        for iface in interfaces:
            port = iface.get("port")
            device_name = f"{name}:{port or iface['name']}"
            devices.append(
                {
                    "name": device_name,
                    "host": target["host"],
                    "jump_ifname": iface["name"],
                    "jump_iface_ip": iface.get("ip"),
                    "jump_port": port,
                }
            )
    return devices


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
        current_query=str(akip_cfg.get("current_query", "MEAS:CURR?")),
    )
    return psu_config, port_resolution.path


def _psu_context(jump, psu_config: AkipConfig):
    psu_class = RemoteAkip1160 if jump is not None else Akip1160
    psu_args = (jump, psu_config) if jump is not None else (psu_config,)
    return psu_class(*psu_args)


def _power_config(config: dict) -> dict:
    power = config.get("power")
    return power if isinstance(power, dict) else config


def run_power_reboot_cycles(
    config: dict,
    *,
    cycles: int | None = None,
    targets_config: dict | None = None,
    jump_interfaces: list[dict] | None = None,
    usb_serial_config: dict | None = None,
    jump=None,
) -> PowerRebootResult:
    started = time.monotonic()
    started_at = _now_iso()
    power_config = _power_config(config)

    psu_config, akip_port = _build_psu_config(
        power_config,
        usb_serial_config=usb_serial_config,
        jump=jump,
    )
    akip_cfg = power_config.get("akip", {})
    voltage = float(akip_cfg.get("voltage", 24))
    cycles_count = int(cycles if cycles is not None else power_config.get("cycles", 1))
    power_off_sec = float(power_config.get("power_off_sec", 2))
    boot_wait_sec = float(power_config.get("boot_wait_sec", 8))
    between_cycles_sec = float(power_config.get("between_cycles_sec", 4))
    ping_cfg = power_config.get("ping", {})
    ping_count = int(ping_cfg.get("count", 4))
    ping_timeout_sec = int(ping_cfg.get("timeout_sec", 3))
    ping_retry_count = int(ping_cfg.get("retry_count", 3))
    ping_retry_interval_sec = float(ping_cfg.get("retry_interval_sec", 5))
    devices = _build_devices(targets_config, jump_interfaces)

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
                ping_retry_count=ping_retry_count,
                ping_retry_interval_sec=ping_retry_interval_sec,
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
        started_at=started_at,
        finished_at=_now_iso(),
    )


def measure_akip_current(
    config: dict,
    *,
    usb_serial_config: dict | None = None,
    jump=None,
) -> float:
    power_config = _power_config(config)
    psu_config, akip_port = _build_psu_config(
        power_config,
        usb_serial_config=usb_serial_config,
        jump=jump,
    )
    with _psu_context(jump, psu_config) as psu:
        current_a = psu.measure_current()
    logger.info("AKIP current on %s: %.6f A", akip_port, current_a)
    return current_a


def run_power_voltage_check(
    config: dict,
    *,
    test_voltage: float,
    targets_config: dict | None = None,
    jump_interfaces: list[dict] | None = None,
    usb_serial_config: dict | None = None,
    jump=None,
) -> PowerVoltageCheckResult:
    started = time.monotonic()
    started_at = _now_iso()
    power_config = _power_config(config)

    psu_config, akip_port = _build_psu_config(
        power_config,
        usb_serial_config=usb_serial_config,
        jump=jump,
    )
    akip_cfg = power_config.get("akip", {})
    nominal_voltage = float(akip_cfg.get("voltage", 24))
    power_off_sec = float(power_config.get("power_off_sec", 2))
    boot_wait_sec = float(power_config.get("boot_wait_sec", 8))
    ping_cfg = power_config.get("ping", {})
    ping_count = int(ping_cfg.get("count", 4))
    ping_timeout_sec = int(ping_cfg.get("timeout_sec", 3))
    ping_retry_count = int(ping_cfg.get("retry_count", 3))
    ping_retry_interval_sec = float(ping_cfg.get("retry_interval_sec", 5))
    devices = _build_devices(targets_config, jump_interfaces)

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
            ping_retry_count=ping_retry_count,
            ping_retry_interval_sec=ping_retry_interval_sec,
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
            ping_retry_count=ping_retry_count,
            ping_retry_interval_sec=ping_retry_interval_sec,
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
        started_at=started_at,
        finished_at=_now_iso(),
    )
