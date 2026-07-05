"""
Multi-job fio benchmark (libaio, numjobs, iodepth) for NVMe throughput validation.
Does not know about pytest or Allure.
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


# def _io_stat_key(rw: str) -> str:
#     return "read" if rw.startswith("read") else "write"
def _io_stat_key(rw: str) -> str:
    if "write" in rw:
        return "write"
    return "read"

def _parse_fio_aggregate(output: str, rw: str) -> tuple[float, float, float] | None:
    """
    Parse fio JSON with group_reporting: sum BW/IOPS across all jobs.
    Returns (duration_sec, speed_mbs, iops).
    """
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return None

    jobs = data.get("jobs")
    if not jobs:
        return None

    stat_key = _io_stat_key(rw)
    total_bw_kib = 0.0
    total_iops = 0.0
    max_runtime_ms = 0

    for job in jobs:
        io_stats = job.get(stat_key)
        if not io_stats:
            continue
        total_bw_kib += float(io_stats.get("bw") or 0)
        total_iops += float(io_stats.get("iops") or 0)
        runtime_ms = io_stats.get("runtime") or job.get("job_runtime") or 0
        max_runtime_ms = max(max_runtime_ms, int(runtime_ms))

    if total_bw_kib <= 0:
        return None

    duration_sec = max_runtime_ms / 1000.0 if max_runtime_ms else 0.0
    speed_mbs = total_bw_kib / 1024.0
    return duration_sec, speed_mbs, total_iops


def _remote_file_size_bytes(jump, host: str, path: str) -> int | None:
    code, out, _ = jump.run(_ssh(host, f"stat -c %s {q(path)} 2>/dev/null"), timeout=30)
    if code != 0 or not out.strip().isdigit():
        return None
    return int(out.strip())


def _libaio_available(jump, host: str) -> bool:
    code, out, _ = jump.run(
        _ssh(host, "fio --enghelp 2>/dev/null | grep -w libaio"),
        timeout=30,
    )
    return code == 0 and "libaio" in out


def check_nvme_multiflow_available(
    jump,
    target_name: str,
    host: str,
    mount_point: str,
    *,
    ioengine: str = "libaio",
) -> bool:
    code, mount_out, mount_err = jump.run(_ssh(host, _mount_status_cmd(mount_point)), timeout=30)
    if code != 0:
        actual_mounts = _actual_nvme_mounts(jump, host)
        logger.error(
            f"NVMe mount {mount_point} is not available on {target_name}: "
            f"stdout={mount_out[:200]} stderr={mount_err[:200]} "
            f"actual_nvme_mounts={actual_mounts[:200]}"
        )
        return False

    code, out, _ = jump.run(
        _ssh(host, "command -v fio 2>/dev/null || which fio 2>/dev/null"),
        timeout=30,
    )
    if code != 0 or not out.strip():
        logger.error(f"fio not found on {target_name} ({host})")
        return False

    if ioengine == "libaio" and not _libaio_available(jump, host):
        logger.error(f"ioengine=libaio is not available in fio on {target_name} ({host})")
        return False

    logger.info(
        f"NVMe multiflow precheck OK on {target_name}: mount={mount_point}, fio={out.strip()}"
    )
    return True


def ensure_multiflow_prep_file(
    jump,
    target_name: str,
    host: str,
    mount_point: str,
    filename: str,
    size_mb: int,
) -> bool:
    """
    Create incompressible random test file (dd urandom) if missing or wrong size.
    Same approach as H11 x9 SSD validation doc when --fill_pattern is unsupported.
    """
    mount = mount_point.rstrip("/")
    filepath = f"{mount}/{filename}"
    expected_bytes = size_mb * 1024 * 1024

    existing = _remote_file_size_bytes(jump, host, filepath)
    if existing == expected_bytes:
        logger.info(f"[{target_name}] prep file already exists: {filepath} ({size_mb} MB)")
        return True

    if existing is not None:
        logger.warning(
            f"[{target_name}] prep file size mismatch ({existing} != {expected_bytes}), recreating"
        )
        jump.run(_ssh(host, f"rm -f {q(filepath)}"), timeout=60)

    free_space = _filesystem_free_space(jump, host, mount_point)
    logger.info(
        f"[{target_name}] creating prep file {filepath} ({size_mb} MB), free_space={free_space[:200]}"
    )

    code, out, err = jump.run(
        _ssh(host, f"dd if=/dev/urandom of={q(filepath)} bs=1M count={size_mb} 2>&1"),
        timeout=max(600, size_mb * 2),
    )
    if code != 0:
        logger.error(
            f"[{target_name}] failed to create prep file: {(out or err or '').strip()[:400]}"
        )
        return False

    actual = _remote_file_size_bytes(jump, host, filepath)
    if actual != expected_bytes:
        logger.error(
            f"[{target_name}] prep file size after dd: {actual}, expected {expected_bytes}"
        )
        return False

    logger.info(f"[{target_name}] prep file ready: {filepath}")
    return True


def run_multiflow_fio_test(
    jump,
    target_name: str,
    host: str,
    mount_point: str,
    *,
    rw: str,
    bs: str,
    numjobs: int,
    iodepth: int,
    runtime_sec: int,
    ioengine: str,
    prep_filename: str,
    expected_bw: str,
) -> dict:
    mount = mount_point.rstrip("/")
    filepath = f"{mount}/{prep_filename}"
    safe_rw = re.sub(r"[^a-zA-Z0-9_]", "_", rw)

    run_cmd = (
        f"fio --name=nvme_multiflow_{safe_rw} "
        f"--ioengine={ioengine} "
        f"--rw={rw} --bs={bs} "
        f"--numjobs={numjobs} --iodepth={iodepth} "
        f"--runtime={runtime_sec} --time_based "
        f"--direct=1 --group_reporting "
        f"--output-format=json "
        f"--filename={q(filepath)}"
    )
    full_cmd = _ssh(host, run_cmd)
    logger.info(
        f"[{target_name}] multiflow fio: rw={rw}, bs={bs}, jobs={numjobs}, "
        f"depth={iodepth}, runtime={runtime_sec}s, engine={ioengine}"
    )
    logger.info(f"  fio cmd: {full_cmd[:280]}")

    timeout = runtime_sec + 120
    code, stdout, stderr = jump.run(full_cmd, timeout=timeout)
    logger.info(f"  fio exit={code}")

    parsed = _parse_fio_aggregate(stdout, rw)
    result = {
        "rw": rw,
        "bs": bs,
        "numjobs": numjobs,
        "iodepth": iodepth,
        "runtime_sec": runtime_sec,
        "ioengine": ioengine,
        "prep_file": prep_filename,
        "expected_speed": expected_bw,
        "actual_speed_mbs": None,
        "actual_iops": None,
        "success": code == 0 and parsed is not None,
        "target_name": target_name,
        "mount": mount_point,
        "error": None,
        "threshold_passed": True,
    }

    if code != 0:
        result["error"] = stderr.strip() if stderr else f"exit code {code}"
        logger.error(f"multiflow fio error: {result['error']}")
    elif not parsed:
        result["error"] = f"Cannot parse fio aggregate JSON: stdout='{stdout[:200]}'"
        logger.error(result["error"])
    else:
        duration, mbs, iops = parsed
        result["actual_speed_mbs"] = mbs
        result["actual_iops"] = iops
        result["duration_sec"] = duration
        logger.info(
            f"  Aggregate [{rw}]: {mbs:.2f} MB/s, {iops:.0f} IOPS, {duration:.1f}s"
        )

    expected_mbs = _parse_speed_to_mbs(expected_bw)
    if expected_mbs is None:
        result["success"] = False
        result["error"] = f"Cannot parse expected_bw={expected_bw}"
        result["threshold_passed"] = False
    elif result["actual_speed_mbs"] is not None:
        result["threshold_passed"] = result["actual_speed_mbs"] >= expected_mbs
        if not result["threshold_passed"]:
            result["error"] = (
                f"BW {result['actual_speed_mbs']:.1f} MB/s < {expected_mbs} MB/s | "
                f"expected {expected_bw}"
            )
            logger.warning(result["error"])
    else:
        result["threshold_passed"] = False

    return result
