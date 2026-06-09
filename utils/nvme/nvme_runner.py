"""
Проверка и запуск dd для тестирования NVMe.
Не знает про pytest, Allure или пороги.
"""

import re

from utils.logger import logger

NVME_DEVICE = "/dev/nvme0n1"
NVME_MOUNT = "/mnt/nvme_test"

def _parse_dd_output(output: str):
    """
    Парсит вывод dd разных версий.
    Примеры:
      "1073741824 bytes (1.1 GB, 1024 MiB) copied, 2.34 s, 457 MB/s"
      "1073741824 bytes copied, 2.34 s, 457 MB/s"
    """
    pattern = r"(\d+)\s+bytes.*copied\s*,\s*([\d.]+)\s*s\s*,\s*([\d.]+)\s*(MB/s|kB/s|GB/s)"
    match = re.search(pattern, output, re.IGNORECASE)
    if not match:
        return None

    bytes_count = int(match.group(1))
    duration = float(match.group(2))
    speed_value = float(match.group(3))
    unit = match.group(4).upper()

    if unit == "KB/S":
        speed_mbps = speed_value / 1024
    elif unit == "GB/S":
        speed_mbps = speed_value * 1000
    else:
        speed_mbps = speed_value

    return bytes_count, duration, speed_mbps

def check_nvme_available(jump, target_name: str, host: str) -> bool:
    """Проверяет, что NVMe-устройство доступно на таргете."""
    # 1. Проверяем, что устройство есть
    code, out, err = jump.run(f"ssh root@{host} 'lsblk -d -o NAME | grep nvme'")
    if code != 0 or "nvme" not in out:
        logger.error(f"NVMe устройство не найдено на {target_name} ({host})")
        return False

    # 2. Проверяем точку монтирования NVMe
    code, mount_out, _ = jump.run(f"ssh root@{host} 'df -h | grep nvme'")
    if code != 0:
        code, mount_out, _ = jump.run(f"ssh root@{host} 'mount | grep nvme'")

    if code != 0:
        logger.warning(f"NVMe не смонтирован явно на {target_name}, пробуем /tmp")
        parts = mount_out.split();
        mount_point = parts[5] if len(parts) > 5 else "/tmp"
    else:
        mount_point = mount_out.split()[5]

    logger.info(f"NVMe mount на {target_name}: {mount_point}")

    # 3. Проверяем запись
    test_file = f"{mount_point}/nvme_check_test_{target_name}"
    code, _, err = jump.run(
        f"ssh root@{host} 'dd if=/dev/zero of={test_file} bs=1M count=1 2>&1'"
    )

    # УДАЛЕНИЕ ПЕРЕД ПРОВЕРКОЙ ОШИБОК
    if code != 0:
        jump.run(f"ssh root@{host} 'rm -f {test_file}'")
        logger.error(f"Не удалось записать тестовый файл на {target_name}: {err[:200]}")
        return False

    jump.run(f"ssh root@{host} 'rm -f {test_file}'")
    logger.info(f"NVMe доступен на {target_name} ({host}), mount={mount_point}")
    return True


def run_dd_write_test(
        jump, target_name: str, host: str,
        block_size_str: str,
        count: int,
        expected_speed: str,
        data_pattern: str = "zero"
) -> dict:
    """Записывает файл: размер = block_size_str × count."""

    # 1. Находим mount
    code, mount_out, _ = jump.run(f"ssh root@{host} 'df -h | grep nvme'")
    if code != 0:
        code, mount_out, _ = jump.run(f"ssh root@{host} 'mount | grep nvme'")
    mount_point = mount_out.split()[5] if code == 0 else "/tmp"

    # Вычисляем размер файла в MB
    block_num = int(block_size_str[:-1])
    block_unit = block_size_str[-1].upper()
    multiplier = {"K": 1/1024, "M": 1, "G": 1024}.get(block_unit, 1)
    total_size_mb = block_num * multiplier * count

    test_file = f"{mount_point}/nvme_write_test_{target_name}_bs{block_size_str}_count{count}_{data_pattern}"

    src = "/dev/urandom" if data_pattern == "random" else "/dev/zero"
    logger.info(f"  Паттерн: {src} | Размер файла: ≈{total_size_mb:.0f} MB")  # ← добавлено

    # 2. Команда dd
    run_cmd = f"dd if={src} of={test_file} bs={block_size_str} count={count} oflag=direct 2>&1"
    full_cmd = f"ssh root@{host} '{run_cmd}'"
    logger.info(f"  dd cmd: {full_cmd[:200]}")

    code, stdout, stderr = jump.run(full_cmd, timeout=300)
    logger.info(f"  dd exit={code}")

    match = _parse_dd_output(stdout)

    result = {
        "block": block_size_str,
        "count": count,
        "total_size_mb": total_size_mb,  # ← добавлено
        "expected_speed": expected_speed,
        "data_pattern": data_pattern,
        "actual_speed_mbps": None,
        "success": code == 0 and match is not None,
        "target_name": target_name,
        "error": None,
    }

    if code != 0:
        result["error"] = stderr.strip() if stderr else f"exit code {code}"
        logger.error(f"dd ошибка: {result['error']}")
    elif not match:
        result["error"] = f"Не распарсить dd: stdout='{stdout[:200]}'"
        logger.error(result["error"])
    else:
        _, duration, mbps = match
        result["actual_speed_mbps"] = mbps
        logger.info(
            f"  Скорость [{data_pattern}]: {mbps:.2f} Mbps за {duration:.2f} сек | "
            f"Размер: {total_size_mb:.0f} MB"  # ← добавлено
        )

    # 3. Проверка порога
    expected_mbps = _parse_speed_to_mbps(expected_speed)
    if result["actual_speed_mbps"] and expected_mbps:
        result["threshold_passed"] = result["actual_speed_mbps"] >= expected_mbps
        if not result["threshold_passed"]:
            result["error"] = (
                f"Скорость {result['actual_speed_mbps']:.1f} Mbps < {expected_mbps} Mbps | "
                f"Ожидалось {expected_speed}"
            )
            logger.warning(result["error"])  # ← добавь warning для наглядности
    else:
        result["threshold_passed"] = True

    # 4. Чистим
    jump.run(f"ssh root@{host} 'rm -f {test_file}'")
    return result


def _parse_speed_to_mbps(speed: str) -> float | None:
    """
    Преобразует строку скорости в Mbps.
    Примеры: "400M/s" → 400.0, "600M/s" → 600.0, "1G/s" → 1000.0
    """
    if not speed:
        return None

    s = speed.strip().upper()

    # Пробуем несколько форматов
    if s.endswith("M/S"):
        return float(s[:-3])
    if s.endswith("MB/S"):
        return float(s[:-4])
    if s.endswith("GB/S"):
        return float(s[:-4]) * 1000
    if s.endswith("G/S"):
        return float(s[:-3]) * 1000

    # Если не распознали — пробуем вынуть число из строки
    import re
    match = re.search(r"(\d+(?:\.\d+)?)", s)
    if match:
        num = float(match.group(1))
        # Если в строке есть "G" — умножаем на 1000
        if "G" in s:
            num *= 1000
        return num

    logger.warning(f"Не распознан формат скорости: {speed}")
    return None