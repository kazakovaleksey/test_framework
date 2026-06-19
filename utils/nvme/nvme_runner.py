"""
Проверка и запуск dd для тестирования NVMe.
Не знает про pytest, Allure или пороги.
"""

import re
from utils.logger import logger
from utils.ssh_command import ssh_command

NVME_DEVICE = "/dev/nvme0n1"
NVME_MOUNT = "/mnt/nvme_test"


def _ssh(host: str, command: str) -> str:
    return ssh_command(user="root", host=host, remote_command=command)


def _parse_dd_output(output: str):
    """
    Парсит вывод dd разных версий.
    Примеры:
      "1073741824 bytes (1.1 GB, 1024 MiB) copied, 2.34 s, 457 MB/s"
      "1073741824 bytes copied, 2.34 s, 457 MB/s"
    """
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
    """
    Надежно парсит строки размеров блоков типа '1500B', '4K', '1M', '512'.
    Возвращает: (размер_в_MB, размер_в_байтах, чистая_строка_размера_для_dd)
    """
    match = re.match(r"^(\d+)([a-zA-Z]*)$", block_str.strip())
    if not match:
        raise ValueError(f"Неверный формат размера блока: {block_str}")

    value = int(match.group(1))
    unit = match.group(2).upper()

    dd_unit = "" if unit == "B" else unit
    dd_block_size_str = f"{value}{dd_unit}"

    multipliers_bytes = {
        "G": 1024 * 1024 * 1024,
        "M": 1024 * 1024,
        "K": 1024,
        "B": 1,
        "": 1
    }
    bytes_count = value * multipliers_bytes.get(unit, 1)
    size_mb = bytes_count / (1024 * 1024)

    return size_mb, bytes_count, dd_block_size_str


def check_nvme_available(jump, target_name: str, host: str) -> bool:
    """
    Проверяет, что NVMe-устройство /dev/nvme0n1 доступно и смонтировано на таргете.
    """
    # 1. Проверяем, что устройство nvme0n1 есть
    code, out, err = jump.run(
        _ssh(host, "lsblk -d -o NAME")
    )
    if code != 0:
        logger.error(f"lsblk завалился на {target_name} ({host}): {err[:200]}")
        return False

    if "nvme0n1" not in out:
        logger.error(f"NVMe устройство nvme0n1 не найдено на {target_name} ({host}), lsblk: {out}")
        return False

    # 2. Проверяем точку монтирования для nvme0n1 через lsblk -f
    code, mount_out, _ = jump.run(
        _ssh(host, "lsblk -f -o NAME,MOUNTPOINT | grep nvme0n1")
    )
    if code != 0 or not mount_out.strip():
        logger.error(f"nvme0n1 не смонтирован или lsblk -f не дал mount на {target_name}")
        return False

    # Извлекаем mount point: строка вида "nvme0n1  /megadata" или "nvme0n1 /megadata"
    line = mount_out.strip().splitlines()[0]
    parts = line.split()
    if len(parts) < 2:
        logger.error(f"Не удалось извлечь mount point из lsblk -f: {line}")
        return False

    mount_point = parts[-1]  # последняя часть — это mount
    logger.info(f"NVMe mount на {target_name}: {mount_point}")

    # 3. Проверяем запись
    test_file = f"{mount_point}/nvme_check_test_{target_name}"
    code, _, err = jump.run(
        _ssh(host, f"dd if=/dev/zero of={test_file} bs=1M count=1 2>&1")
    )

    if code != 0:
        jump.run(_ssh(host, f"rm -f {test_file}"))
        logger.error(f"Не удалось записать тестовый файл на {target_name}: {err[:200]}")
        return False

    jump.run(_ssh(host, f"rm -f {test_file}"))
    logger.info(f"NVMe доступен на {target_name} ({host}), mount={mount_point}")
    return True


def run_dd_write_test(
        jump, target_name: str, host: str,
        block_size_str: str,
        count: int,
        expected_speed: str,
        data_pattern: str = "zero"
) -> dict:
    """
    Записывает файл: размер = block_size_str × count.
    Всегда возвращает dict даже при ошибке.
    """

    # 1. Находим mount для /dev/nvme0n1
    code, mount_out, _ = jump.run(
        _ssh(host, "lsblk -f -o NAME,MOUNTPOINT | grep nvme0n1")
    )
    if code != 0 or not mount_out.strip():
        logger.error(f"NVMe nvme0n1 не смонтирован на {target_name}")
        return {
            "block": block_size_str,
            "count": count,
            "total_size_mb": 0,
            "expected_speed": expected_speed,
            "data_pattern": data_pattern,
            "actual_speed_mbs": None,
            "success": False,
            "target_name": target_name,
            "error": "nvme0n1 не смонтирован",
            "threshold_passed": False,
        }

    line = mount_out.strip().splitlines()[0]
    parts = line.split()
    mount_point = parts[-1]

    # 2. Вычисляем размер файла в MB и получаем параметры очистки строки
    try:
        mb_per_block, bytes_per_block, dd_block_size = _parse_block_size_to_mb_and_bytes(block_size_str)
        total_size_mb = mb_per_block * count
    except ValueError as e:
        logger.error(str(e))
        return {
            "block": block_size_str,
            "count": count,
            "total_size_mb": 0,
            "expected_speed": expected_speed,
            "data_pattern": data_pattern,
            "actual_speed_mbs": None,
            "success": False,
            "target_name": target_name,
            "error": str(e),
            "threshold_passed": False,
        }

    test_file = f"{mount_point}/nvme_write_test_{target_name}_bs{block_size_str}_count{count}_{data_pattern}"
    src = "/dev/urandom" if data_pattern == "random" else "/dev/zero"

    logger.info(f"  Паттерн: {src} | Размер файла: ≈{total_size_mb:.4f} MB")

    # 3. Автоматический выбор флага синхронизации
    if bytes_per_block % 512 == 0:
        sync_flags = "oflag=direct"
    else:
        sync_flags = "conv=fdatasync"

    # 4. Команда dd
    run_cmd = f"dd if={src} of={test_file} bs={dd_block_size} count={count} {sync_flags} 2>&1"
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
        logger.error(f"dd ошибка: {result['error']}")
    elif not match:
        result["error"] = f"Не распарсить dd: stdout='{dd_output[:200]}'"
        logger.error(result["error"])
    else:
        _, duration, mbs = match
        result["actual_speed_mbs"] = mbs
        logger.info(
            f"  Скорость [{data_pattern}]: {mbs:.2f} MB/s за {duration:.2f} сек | "
            f"Размер: {total_size_mb:.4f} MB"
        )

    # 5. Проверка порога
    expected_mbs = _parse_speed_to_mbs(expected_speed)
    if expected_mbs is None:
        result["success"] = False
        result["error"] = f"Не удалось распарсить expected_speed={expected_speed}"
        result["threshold_passed"] = False
    elif result["actual_speed_mbs"] is not None:
        result["threshold_passed"] = result["actual_speed_mbs"] >= expected_mbs
        if not result["threshold_passed"]:
            result["error"] = (
                f"Скорость {result['actual_speed_mbs']:.1f} MB/s < {expected_mbs} MB/s | "
                f"Ожидалось {expected_speed}"
            )
            logger.warning(result["error"])
    else:
        result["threshold_passed"] = False

    # 6. Чистим
    jump.run(_ssh(host, f"rm -f {test_file}"))
    return result


def _parse_speed_to_mbs(speed: str) -> float | None:
    """
    Преобразует строку скорости в MB/s.
    Примеры: "400M/s" → 400.0, "457 MB/s" → 457.0, "1G/s" → 1000.0
    """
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

    logger.warning(f"Не распознан формат скорости: {speed}")
    return None
