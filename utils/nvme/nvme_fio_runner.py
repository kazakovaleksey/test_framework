"""
NVMe availability checks and fio write tests.
This module does not know anything about pytest or Allure.
"""

import json
import re

from utils.logger import logger
from utils.nvme.nvme_runner import (
    _actual_nvme_mounts,
    _filesystem_free_space,
    _mount_status_cmd,
    _parse_speed_to_mbs,
    _ssh,
)
from utils.ssh_command import q


def _rw_mode(data_pattern: str) -> str:
    return "randwrite" if data_pattern == "random" else "write"


def _fio_size_str(total_size_mb: float) -> str:
    if total_size_mb >= 1:
        return f"{max(1, int(total_size_mb))}M"
    return f"{max(1, int(total_size_mb * 1024))}K"


def _parse_fio_json(output: str) -> tuple[float, float] | None:
    """
    Parse fio JSON output.
    Returns (duration_sec, speed_mbs) where speed is MB/s (same units as dd tests).
    """
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return None

    jobs = data.get("jobs")
    if not jobs:
        return None

    job = jobs[0]
    io_stats = job.get("write") or job.get("read")
    if not io_stats:
        return None

    bw_kib = io_stats.get("bw")
    if bw_kib is None:
        return None

    runtime_ms = io_stats.get("runtime") or job.get("job_runtime") or 0
    duration_sec = runtime_ms / 1000.0 if runtime_ms else 0.0
    speed_mbs = bw_kib / 1024.0
    return duration_sec, speed_mbs


def check_nvme_fio_available(jump, target_name: str, host: str, mount_point: str) -> bool:
    code, mount_out, mount_err = jump.run(_ssh(host, _mount_status_cmd(mount_point)), timeout=30)
    if code != 0:
        actual_mounts = _actual_nvme_mounts(jump, host)
        logger.error(
            f"NVMe mount {mount_point} is not available on {target_name}: "
            f"stdout={mount_out[:200]} stderr={mount_err[:200]} "
            f"actual_nvme_mounts={actual_mounts[:200]}"
        )
        return False
    logger.info(f"NVMe fio mount on {target_name}: {mount_point} ({mount_out.strip()})")

    code, out, _ = jump.run(
        _ssh(host, "command -v fio 2>/dev/null || which fio 2>/dev/null"),
        timeout=30,
    )
    if code != 0 or not out.strip():
        logger.error(f"fio not found on {target_name} ({host})")
        return False
    logger.info(f"fio on {target_name}: {out.strip()}")

    test_file = f"{mount_point.rstrip('/')}/nvme_fio_check_{target_name}"
    code, out, err = jump.run(
        _ssh(
            host,
            f"fio --name=check --directory={q(mount_point)} "
            f"--filename={q(test_file)} --rw=write --bs=4k --size=4k "
            f"--numjobs=1 --iodepth=1 --direct=1 --group_reporting "
            f"--output-format=json >/dev/null 2>&1",
        ),
        timeout=60,
    )
    jump.run(_ssh(host, f"rm -f {q(test_file)}"), timeout=30)

    if code != 0:
        free_space = _filesystem_free_space(jump, host, mount_point)
        logger.error(
            f"Cannot write fio check file on {target_name}: "
            f"{(err or out or '').strip()[:300]} free_space={free_space[:300]}"
        )
        return False

    logger.info(f"NVMe fio is available on {target_name} ({host}), mount={mount_point}")
    return True


def run_fio_write_test(
    jump,
    target_name: str,
    host: str,
    mount_point: str,
    block_size_str: str,
    count: int,
    expected_speed: str,
    data_pattern: str = "zero",
) -> dict:
    """Run fio write/randwrite where total size = block_size_str × count."""
    from utils.nvme.scenarios import parse_block_size_to_mb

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
    logger.info(f"NVMe mount for fio on {target_name}: {mount_point} ({mount_out.strip()})")

    try:
        total_size_mb = parse_block_size_to_mb(block_size_str) * count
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

    size_str = _fio_size_str(total_size_mb)
    rw = _rw_mode(data_pattern)
    safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", target_name)
    test_file = f"fio_write_{safe_name}_bs{block_size_str}_count{count}_{data_pattern}"
    buffer_opts = "--refill_buffers" if data_pattern == "random" else "--buffer_pattern=0"

    run_cmd = (
        f"fio --name=nvme_fio --directory={q(mount_point)} --filename={q(test_file)} "
        f"--rw={rw} --bs={block_size_str} --size={size_str} "
        f"--numjobs=1 --iodepth=1 --direct=1 --group_reporting "
        f"--output-format=json {buffer_opts}"
    )
    full_cmd = _ssh(host, run_cmd)
    logger.info(
        f"  fio: rw={rw}, size~{total_size_mb:.0f} MB, pattern={data_pattern} | mount={mount_point}"
    )
    logger.info(f"  fio cmd: {full_cmd[:240]}")

    code, stdout, stderr = jump.run(full_cmd, timeout=600)
    logger.info(f"  fio exit={code}")

    parsed = _parse_fio_json(stdout)
    result = {
        "block": block_size_str,
        "count": count,
        "total_size_mb": total_size_mb,
        "expected_speed": expected_speed,
        "data_pattern": data_pattern,
        "rw": rw,
        "mount": mount_point,
        "actual_speed_mbs": None,
        "success": code == 0 and parsed is not None,
        "target_name": target_name,
        "error": None,
        "threshold_passed": True,
    }

    if code != 0:
        result["error"] = stderr.strip() if stderr else f"exit code {code}"
        logger.error(f"fio error: {result['error']}")
    elif not parsed:
        result["error"] = f"Cannot parse fio JSON: stdout='{stdout[:200]}'"
        logger.error(result["error"])
    else:
        duration, mbs = parsed
        result["actual_speed_mbs"] = mbs
        logger.info(
            f"  Speed [{data_pattern}/{rw}]: {mbs:.2f} MB/s for {duration:.2f}s | "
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

    jump.run(_ssh(host, f"rm -f {q(mount_point.rstrip('/') + '/' + test_file)}"), timeout=30)
    return result
