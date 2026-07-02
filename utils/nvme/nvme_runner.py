"""
NVMe availability checks and dd write tests.
This module does not know anything about pytest or Allure.
"""

import re

from utils.logger import logger
from utils.ssh_command import q, ssh_command

NVME_DEVICE = "/dev/nvme0n1"


def _ssh(host: str, command: str) -> str:
    return ssh_command(user="root", host=host, remote_command=command, connect_timeout=5)


def _parse_dd_output(output: str):
    pattern = r"(\d+)\s+bytes.*copied\s*,\s*([\d.]+)\s*s\s*,\s*([\d.]+)\s*(kB/s|MB/s|GB/s)"
    match = re.search(pattern, output, re.IGNORECASE)
    if not match:
        return None

    bytes_count = int(match.group(1))
    duration = float(match.group(2))
    speed_value = float(match.group(3))
    unit = match.group(4).upper()

    if unit == "KB/S":
        speed_mbs = speed_value / 1024
    elif unit == "GB/S":
        speed_mbs = speed_value * 1000
    else:
        speed_mbs = speed_value

    return bytes_count, duration, speed_mbs


def _parse_block_size_to_mb_and_bytes(block_str: str) -> tuple[float, int, str]:
    match = re.match(r"^(\d+)([a-zA-Z]*)$", block_str.strip())
    if not match:
        raise ValueError(f"Invalid block size format: {block_str}")

    value = int(match.group(1))
    unit = match.group(2).upper()

    dd_unit = "" if unit == "B" else unit
    dd_block_size_str = f"{value}{dd_unit}"

    multipliers_bytes = {
        "G": 1024 * 1024 * 1024,
        "M": 1024 * 1024,
        "K": 1024,
        "B": 1,
        "": 1,
    }
    bytes_count = value * multipliers_bytes.get(unit, 1)
    size_mb = bytes_count / (1024 * 1024)

    return size_mb, bytes_count, dd_block_size_str


def _mount_status_cmd(mount_point: str) -> str:
    return f"mountpoint -q {q(mount_point)} && findmnt -n -o SOURCE,TARGET {q(mount_point)}"


def _filesystem_free_space_cmd(mount_point: str) -> str:
    return f"df -h {q(mount_point)} 2>/dev/null || true"


def _nvme_mounts_cmd() -> str:
    return "lsblk -nr -o NAME,MOUNTPOINTS /dev/nvme0n1 2>/dev/null || true"


def _actual_nvme_mounts(jump, host: str) -> str:
    code, out, err = jump.run(_ssh(host, _nvme_mounts_cmd()), timeout=30)
    if code != 0:
        return err.strip()
    return out.strip()


def _filesystem_free_space(jump, host: str, mount_point: str) -> str:
    code, out, err = jump.run(_ssh(host, _filesystem_free_space_cmd(mount_point)), timeout=30)
    if code != 0:
        return err.strip()
    return out.strip()


def check_nvme_available(jump, target_name: str, host: str, mount_point: str) -> bool:
    code, out, err = jump.run(_ssh(host, "lsblk -d -o NAME"), timeout=30)
    if code != 0:
        logger.error(f"lsblk failed on {target_name} ({host}): {err[:200]}")
        return False

    if "nvme0n1" not in out:
        logger.error(f"NVMe device {NVME_DEVICE} not found on {target_name} ({host}), lsblk: {out}")
        return False

    code, mount_out, mount_err = jump.run(_ssh(host, _mount_status_cmd(mount_point)), timeout=30)
    if code != 0:
        actual_mounts = _actual_nvme_mounts(jump, host)
        logger.error(
            f"NVMe mount {mount_point} is not available on {target_name}: "
            f"stdout={mount_out[:200]} stderr={mount_err[:200]} "
            f"actual_nvme_mounts={actual_mounts[:200]}"
        )
        return False
    logger.info(f"NVMe mount on {target_name}: {mount_point} ({mount_out.strip()})")

    test_file = f"{mount_point.rstrip('/')}/nvme_check_test_{target_name}"
    code, out, err = jump.run(
        _ssh(host, f"dd if=/dev/zero of={q(test_file)} bs=1M count=1 2>&1"),
        timeout=60,
    )

    if code != 0:
        jump.run(_ssh(host, f"rm -f {q(test_file)}"), timeout=30)
        dd_output = (out or err or "").strip()
        free_space = _filesystem_free_space(jump, host, mount_point)
        logger.error(
            f"Cannot write NVMe check file on {target_name}: "
            f"{dd_output[:300]} free_space={free_space[:300]}"
        )
        return False

    jump.run(_ssh(host, f"rm -f {q(test_file)}"), timeout=30)
    logger.info(f"NVMe is available on {target_name} ({host}), mount={mount_point}")
    return True


def run_dd_write_test(
    jump,
    target_name: str,
    host: str,
    mount_point: str,
    block_size_str: str,
    count: int,
    expected_speed: str,
    data_pattern: str = "zero",
) -> dict:
    code, mount_out, mount_err = jump.run(_ssh(host, _mount_status_cmd(mount_point)), timeout=30)
    if code != 0:
        actual_mounts = _actual_nvme_mounts(jump, host)
        logger.error(
            f"NVMe mount {mount_point} is not available on {target_name}: "
            f"stdout={mount_out[:200]} stderr={mount_err[:200]} "
            f"actual_nvme_mounts={actual_mounts[:200]}"
        )
        return {
            "block": block_size_str,
            "count": count,
            "total_size_mb": 0,
            "expected_speed": expected_speed,
            "data_pattern": data_pattern,
            "actual_speed_mbs": None,
            "success": False,
            "target_name": target_name,
            "error": f"NVMe mount {mount_point} is not available; actual_nvme_mounts={actual_mounts}",
            "threshold_passed": False,
        }
    logger.info(f"NVMe mount for dd on {target_name}: {mount_point} ({mount_out.strip()})")

    try:
        mb_per_block, bytes_per_block, dd_block_size = _parse_block_size_to_mb_and_bytes(block_size_str)
        total_size_mb = mb_per_block * count
    except ValueError as exc:
        logger.error(str(exc))
        return {
            "block": block_size_str,
            "count": count,
            "total_size_mb": 0,
            "expected_speed": expected_speed,
            "data_pattern": data_pattern,
            "actual_speed_mbs": None,
            "success": False,
            "target_name": target_name,
            "error": str(exc),
            "threshold_passed": False,
        }

    test_file = f"{mount_point.rstrip('/')}/nvme_write_test_{target_name}_bs{block_size_str}_count{count}_{data_pattern}"
    src = "/dev/urandom" if data_pattern == "random" else "/dev/zero"

    logger.info(f"  Pattern: {src} | file_size~{total_size_mb:.4f} MB | mount={mount_point}")

    sync_flags = "oflag=direct" if bytes_per_block % 512 == 0 else "conv=fdatasync"
    run_cmd = f"dd if={src} of={q(test_file)} bs={dd_block_size} count={count} {sync_flags} 2>&1"
    full_cmd = _ssh(host, run_cmd)
    logger.info(f"  dd cmd: {full_cmd[:200]}")

    code, stdout, stderr = jump.run(full_cmd, timeout=300)
    logger.info(f"  dd exit={code}")

    dd_output = stdout if stdout else (stderr if stderr else "")
    match = _parse_dd_output(dd_output)

    result = {
        "block": block_size_str,
        "count": count,
        "total_size_mb": total_size_mb,
        "expected_speed": expected_speed,
        "data_pattern": data_pattern,
        "actual_speed_mbs": None,
        "success": code == 0 and match is not None,
        "target_name": target_name,
        "error": None,
        "threshold_passed": True,
    }

    if code != 0:
        result["error"] = dd_output.strip() if dd_output.strip() else f"exit code {code}"
        logger.error(f"dd error: {result['error']}")
    elif not match:
        result["error"] = f"Cannot parse dd output: stdout='{dd_output[:200]}'"
        logger.error(result["error"])
    else:
        _, duration, mbs = match
        result["actual_speed_mbs"] = mbs
        logger.info(
            f"  Speed [{data_pattern}]: {mbs:.2f} MB/s for {duration:.2f}s | "
            f"size={total_size_mb:.4f} MB"
        )

    expected_mbs = _parse_speed_to_mbs(expected_speed)
    if expected_mbs is None:
        result["success"] = False
        result["error"] = f"Cannot parse expected_speed={expected_speed}"
        result["threshold_passed"] = False
    elif result["actual_speed_mbs"] is not None:
        result["threshold_passed"] = result["actual_speed_mbs"] >= expected_mbs
        if not result["threshold_passed"]:
            result["error"] = (
                f"Speed {result['actual_speed_mbs']:.1f} MB/s < {expected_mbs} MB/s | "
                f"expected {expected_speed}"
            )
            logger.warning(result["error"])
    else:
        result["threshold_passed"] = False

    jump.run(_ssh(host, f"rm -f {q(test_file)}"), timeout=30)
    return result


def _parse_speed_to_mbs(speed: str) -> float | None:
    if not speed:
        return None

    s = speed.strip().upper().replace(" ", "")

    if s.endswith("MB/S"):
        return float(s[:-4])
    if s.endswith("M/S"):
        return float(s[:-3])
    if s.endswith("GB/S"):
        return float(s[:-4]) * 1000
    if s.endswith("G/S"):
        return float(s[:-3]) * 1000

    match = re.search(r"(\d+(?:\.\d+)?)", s)
    if match:
        num = float(match.group(1))
        if "G" in s:
            num *= 1000
        return num

    logger.warning(f"Unknown speed format: {speed}")
    return None
