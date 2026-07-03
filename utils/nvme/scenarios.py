import re
import statistics

from utils.nvme.nvme_fio_runner import run_fio_write_test
from utils.nvme.nvme_runner import run_dd_write_test


def parse_block_size_to_mb(block_str: str) -> float:
    match = re.match(r"^(\d+)([a-zA-Z]*)$", block_str.strip())
    if not match:
        raise ValueError(f"Invalid block size format: {block_str}")

    value = int(match.group(1))
    unit = match.group(2).upper()
    multipliers = {
        "G": 1024.0,
        "M": 1.0,
        "K": 1.0 / 1024.0,
        "B": 1.0 / (1024.0 * 1024.0),
        "": 1.0 / (1024.0 * 1024.0),
    }
    return value * multipliers.get(unit, multipliers[""])


def build_speed_stats(speed_values: list[float]) -> dict:
    if not speed_values:
        return {
            "avg_speed_mbs": None,
            "min_speed_mbs": None,
            "max_speed_mbs": None,
            "stdev": None,
        }
    return {
        "avg_speed_mbs": statistics.mean(speed_values),
        "min_speed_mbs": min(speed_values),
        "max_speed_mbs": max(speed_values),
        "stdev": statistics.stdev(speed_values) if len(speed_values) > 1 else 0.0,
    }


def run_nvme_write_case(
    *,
    jump,
    target_name: str,
    host: str,
    mount_point: str,
    block: str,
    count: int,
    expected_speed: str,
    repeat: int,
    data_pattern: str,
) -> tuple[list[dict], dict]:
    total_size_mb = parse_block_size_to_mb(block) * count
    results = []
    speed_values = []

    for _ in range(repeat):
        result = run_dd_write_test(
            jump=jump,
            target_name=target_name,
            host=host,
            mount_point=mount_point,
            block_size_str=block,
            count=count,
            expected_speed=expected_speed,
            data_pattern=data_pattern,
        )
        results.append(result)
        if result.get("actual_speed_mbs") is not None:
            speed_values.append(result["actual_speed_mbs"])

    stats = build_speed_stats(speed_values)
    for result in results:
        result.update(
            {
                "avg_speed_mbs": stats["avg_speed_mbs"],
                "min_speed_mbs": stats["min_speed_mbs"],
                "max_speed_mbs": stats["max_speed_mbs"],
                "stdev": stats["stdev"],
                "repeat": repeat,
                "count": count,
                "block": block,
                "data_pattern": data_pattern,
                "total_size_mb": total_size_mb,
            }
        )

    return results, {
        "block": block,
        "count": count,
        "total_size_mb": total_size_mb,
        "expected_speed": expected_speed,
        "repeat": repeat,
        "data_pattern": data_pattern,
        "avg_speed_mbs": stats["avg_speed_mbs"],
        "results": results,
    }


def run_nvme_fio_write_case(
    *,
    jump,
    target_name: str,
    host: str,
    mount_point: str,
    block: str,
    count: int,
    expected_speed: str,
    repeat: int,
    data_pattern: str,
) -> tuple[list[dict], dict]:
    total_size_mb = parse_block_size_to_mb(block) * count
    results = []
    speed_values = []

    for _ in range(repeat):
        result = run_fio_write_test(
            jump=jump,
            target_name=target_name,
            host=host,
            mount_point=mount_point,
            block_size_str=block,
            count=count,
            expected_speed=expected_speed,
            data_pattern=data_pattern,
        )
        results.append(result)
        if result.get("actual_speed_mbs") is not None:
            speed_values.append(result["actual_speed_mbs"])

    stats = build_speed_stats(speed_values)
    for result in results:
        result.update(
            {
                "avg_speed_mbs": stats["avg_speed_mbs"],
                "min_speed_mbs": stats["min_speed_mbs"],
                "max_speed_mbs": stats["max_speed_mbs"],
                "stdev": stats["stdev"],
                "repeat": repeat,
                "count": count,
                "block": block,
                "data_pattern": data_pattern,
                "total_size_mb": total_size_mb,
            }
        )

    return results, {
        "block": block,
        "count": count,
        "total_size_mb": total_size_mb,
        "expected_speed": expected_speed,
        "repeat": repeat,
        "data_pattern": data_pattern,
        "avg_speed_mbs": stats["avg_speed_mbs"],
        "results": results,
    }


def run_nvme_multiflow_case(
    *,
    jump,
    target_name: str,
    host: str,
    mount_point: str,
    rw: str,
    bs: str,
    numjobs: int,
    iodepth: int,
    runtime_sec: int,
    ioengine: str,
    prep_filename: str,
    prep_size_mb: int,
    expected_bw: str,
) -> tuple[list[dict], dict]:
    from utils.nvme.nvme_multiflow_runner import (
        ensure_multiflow_prep_file,
        run_multiflow_fio_test,
    )

    if not ensure_multiflow_prep_file(
        jump, target_name, host, mount_point, prep_filename, prep_size_mb
    ):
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
            "success": False,
            "target_name": target_name,
            "error": f"Failed to prepare multiflow test file {prep_filename}",
            "threshold_passed": False,
        }
        return [result], {
            "rw": rw,
            "bs": bs,
            "numjobs": numjobs,
            "iodepth": iodepth,
            "runtime_sec": runtime_sec,
            "expected_speed": expected_bw,
            "actual_iops": None,
            "avg_speed_mbs": None,
            "results": [result],
        }

    result = run_multiflow_fio_test(
        jump=jump,
        target_name=target_name,
        host=host,
        mount_point=mount_point,
        rw=rw,
        bs=bs,
        numjobs=numjobs,
        iodepth=iodepth,
        runtime_sec=runtime_sec,
        ioengine=ioengine,
        prep_filename=prep_filename,
        expected_bw=expected_bw,
    )
    results = [result]
    summary_entry = {
        "rw": rw,
        "bs": bs,
        "numjobs": numjobs,
        "iodepth": iodepth,
        "runtime_sec": runtime_sec,
        "expected_speed": expected_bw,
        "actual_iops": result.get("actual_iops"),
        "avg_speed_mbs": result.get("actual_speed_mbs"),
        "results": results,
    }
    return results, summary_entry
