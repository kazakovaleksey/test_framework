from __future__ import annotations

import glob
import subprocess
from typing import Callable

from utils.logger import logger
from utils.models import UsbSerialResolution
from utils.ssh_command import q


RunCommand = Callable[[str, int], tuple[int, str, str]]


_LOCAL_CACHE: dict[str, UsbSerialResolution] = {}
_REMOTE_CACHE: dict[tuple[int, str], UsbSerialResolution] = {}


def parse_udevadm_properties(output: str) -> dict[str, str]:
    properties: dict[str, str] = {}
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        properties[key] = value
    return properties


def _devlinks(properties: dict[str, str]) -> tuple[str, ...]:
    return tuple((properties.get("DEVLINKS") or "").split())


def _preferred_path(properties: dict[str, str], prefer: str) -> str:
    links = _devlinks(properties)
    if prefer == "by-id":
        for link in links:
            if link.startswith("/dev/serial/by-id/"):
                return link
    if prefer == "by-path":
        for link in links:
            if link.startswith("/dev/serial/by-path/"):
                return link
    return properties.get("DEVNAME") or ""


def _matches(properties: dict[str, str], match: dict[str, object]) -> bool:
    for key, expected in match.items():
        actual = properties.get(str(key))
        if actual != str(expected):
            return False
    return True


def _format_candidates(candidates: list[UsbSerialResolution]) -> str:
    if not candidates:
        return "<none>"
    return "\n".join(f"- {candidate.summary()}" for candidate in candidates)


def _configured_path(device_config: dict) -> str:
    return str(device_config.get("path") or device_config.get("port") or "").strip()


def _direct_resolution(alias: str, path: str) -> UsbSerialResolution:
    return UsbSerialResolution(
        alias=alias,
        path=path,
        devname=path,
        devlinks=(),
        properties={"DEVNAME": path},
    )


def _resolve(
    *,
    alias: str,
    device_config: dict,
    list_devices: Callable[[], list[str]],
    udevadm_info: Callable[[str], tuple[int, str, str]],
) -> UsbSerialResolution:
    match = device_config.get("match") or {}
    if not isinstance(match, dict):
        raise ValueError(f"usb_serial.{alias}.match must be a mapping")

    configured_path = _configured_path(device_config)
    if configured_path and not match:
        resolution = _direct_resolution(alias, configured_path)
        logger.info("USB serial hardcoded: %s", resolution.summary())
        return resolution
    if not configured_path and not match:
        raise ValueError(f"usb_serial.{alias} must define path or non-empty match")

    prefer = str(device_config.get("prefer", "by-id"))
    devices = [configured_path] if configured_path else list_devices()
    candidates: list[UsbSerialResolution] = []
    scanned: list[UsbSerialResolution] = []

    for device in devices:
        code, out, err = udevadm_info(device)
        if code != 0:
            logger.warning("udevadm failed for %s: exit=%s stderr=%s", device, code, err.strip())
            continue

        properties = parse_udevadm_properties(out)
        if not properties.get("DEVNAME"):
            properties["DEVNAME"] = device

        resolution = UsbSerialResolution(
            alias=alias,
            path=_preferred_path(properties, prefer) or device,
            devname=properties.get("DEVNAME", device),
            devlinks=_devlinks(properties),
            properties=properties,
        )
        scanned.append(resolution)
        if _matches(properties, match):
            candidates.append(resolution)

    if len(candidates) != 1:
        expected = ", ".join(f"{key}={value}" for key, value in match.items())
        scope = f"Configured path: {configured_path}\n" if configured_path else ""
        raise RuntimeError(
            f"USB serial alias '{alias}' resolved to {len(candidates)} devices, expected 1.\n"
            f"{scope}"
            f"Match: {expected}\n"
            f"Matched devices:\n{_format_candidates(candidates)}\n"
            f"All scanned ttyUSB devices:\n{_format_candidates(scanned)}"
        )

    resolution = candidates[0]
    if configured_path:
        resolution = UsbSerialResolution(
            alias=resolution.alias,
            path=configured_path,
            devname=resolution.devname,
            devlinks=resolution.devlinks,
            properties=resolution.properties,
        )
    logger.info("USB serial resolved: %s", resolution.summary())
    return resolution


def _device_config(serial_config: dict, alias: str) -> dict:
    device_config = serial_config.get(alias)
    if not isinstance(device_config, dict):
        known = ", ".join(sorted(str(key) for key in serial_config.keys()))
        raise KeyError(f"USB serial alias '{alias}' is not configured. Known aliases: {known}")
    return device_config


def resolve_local_usb_serial(alias: str, serial_config: dict) -> UsbSerialResolution:
    if alias in _LOCAL_CACHE:
        return _LOCAL_CACHE[alias]

    device_config = _device_config(serial_config, alias)

    def list_devices() -> list[str]:
        return sorted(glob.glob("/dev/ttyUSB*"))

    def udevadm_info(device: str) -> tuple[int, str, str]:
        completed = subprocess.run(
            ["udevadm", "info", f"--name={device}", "--query=property"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return completed.returncode, completed.stdout, completed.stderr

    resolution = _resolve(
        alias=alias,
        device_config=device_config,
        list_devices=list_devices,
        udevadm_info=udevadm_info,
    )
    _LOCAL_CACHE[alias] = resolution
    return resolution


def resolve_remote_usb_serial(jump, alias: str, serial_config: dict) -> UsbSerialResolution:
    cache_key = (id(jump), alias)
    if cache_key in _REMOTE_CACHE:
        return _REMOTE_CACHE[cache_key]

    device_config = _device_config(serial_config, alias)

    def list_devices() -> list[str]:
        code, out, err = jump.run("find /dev -maxdepth 1 -name 'ttyUSB*' -print 2>/dev/null | sort", timeout=10)
        if code != 0:
            raise RuntimeError(f"Failed to list remote ttyUSB devices: exit={code} stderr={err.strip()}")
        return [line.strip() for line in out.splitlines() if line.strip()]

    def udevadm_info(device: str) -> tuple[int, str, str]:
        return jump.run(f"udevadm info --name={q(device)} --query=property", timeout=10)

    resolution = _resolve(
        alias=alias,
        device_config=device_config,
        list_devices=list_devices,
        udevadm_info=udevadm_info,
    )
    _REMOTE_CACHE[cache_key] = resolution
    return resolution


def resolve_local_usb_serial_reference(reference: str, serial_config: dict) -> UsbSerialResolution:
    if reference.startswith("/dev/"):
        return UsbSerialResolution(
            alias=reference,
            path=reference,
            devname=reference,
            devlinks=(),
            properties={"DEVNAME": reference},
        )
    return resolve_local_usb_serial(reference, serial_config)


def resolve_remote_usb_serial_reference(jump, reference: str, serial_config: dict) -> UsbSerialResolution:
    if reference.startswith("/dev/"):
        return UsbSerialResolution(
            alias=reference,
            path=reference,
            devname=reference,
            devlinks=(),
            properties={"DEVNAME": reference},
        )
    return resolve_remote_usb_serial(jump, reference, serial_config)
