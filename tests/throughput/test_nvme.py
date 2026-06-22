import re
import statistics
import allure
import pytest

from utils.error_handling.host_errors import assert_host_reachable
from utils.logger import logger
from utils.nvme.nvme_checks import assert_all_passed, annotate
from utils.nvme.nvme_report import attach_nvme_pair
from utils.nvme.nvme_runner import check_nvme_available, run_dd_write_test

NVME_CASES = [
    # ("1M", 10,    "10M/s", 3, "zero"),
    # ("1M", 100,   "10M/s", 3, "zero"),
    # ("4K", 10240, "500M/s", 3, "random"),
    # ("1G", 1,   "10M/s", 3, "random"),
    # ("100M", 100,  "10M/s", 3, "random"),
    ("1500B", 60000, "10 MB/s", 100, "random"),
]


def parse_block_size_to_mb(block_str: str) -> float:
    """Надежно переводит строки вида '1500B', '4K', '1M', '512' в Мегабайты."""
    match = re.match(r"^(\d+)([a-zA-Z]*)$", block_str.strip())
    if not match:
        raise ValueError(f"Неверный формат размера блока: {block_str}")

    value = int(match.group(1))
    unit = match.group(2).upper()

    # Коэффициенты перевода в Мегабайты
    multipliers = {
        "G": 1024.0,
        "M": 1.0,
        "K": 1.0 / 1024.0,
        "B": 1.0 / (1024.0 * 1024.0),
        "": 1.0 / (1024.0 * 1024.0),  # Если суффикса нет, считаем как байты
    }

    return value * multipliers.get(unit, multipliers[""])


@allure.feature("NVMe throughput")
@allure.story("NVMe: write speed")
@allure.title(
    "NVMe запись: {nvme_target_name} | bs={block} | count={count} | {repeat}x | {pattern}"
)
@pytest.mark.parametrize(
    "block, count, expected_speed, repeat, data_pattern",
    NVME_CASES,
)
def test_nvme_write_speed(
        jump, nvme_target_name, nvme_host, nvme_mount,
        block, count, expected_speed, repeat, data_pattern,
        nvme_summary,
):
    # Безопасный расчет размера файла в МБ
    try:
        mb_per_block = parse_block_size_to_mb(block)
        total_size_mb = mb_per_block * count
    except ValueError as e:
        pytest.fail(f"Ошибка конфигурации теста: {e}")

    logger.info(
        f"[{nvme_target_name}] Запуск: bs={block}, count={count}, total≈{total_size_mb:.4f}MB, "
        f"expected={expected_speed}, repeat={repeat}, pattern={data_pattern}"
    )

    with allure.step("Precheck: доступность хоста"):
        assert_host_reachable(jump, nvme_host, timeout=10, target_ssh=jump, target_name=nvme_target_name)

    with allure.step("Шаг 0: проверка NVMe"):
        if not check_nvme_available(jump, nvme_target_name, nvme_host, nvme_mount):
            pytest.fail(f"[{nvme_target_name}] NVMe на {nvme_target_name} недоступен")

    results = []
    speed_values = []

    for i in range(repeat):
        with allure.step(f"Повторение {i + 1}/{repeat}: {block}×{count} ({data_pattern})"):
            result = run_dd_write_test(
                jump=jump,
                target_name=nvme_target_name,
                host=nvme_host,
                mount_point=nvme_mount,
                block_size_str=block,
                count=count,
                expected_speed=expected_speed,
                data_pattern=data_pattern,
            )
            results.append(result)

            if result.get("actual_speed_mbs") is not None:
                speed_values.append(result["actual_speed_mbs"])

    if speed_values:
        avg = statistics.mean(speed_values)
        min_spd = min(speed_values)
        max_spd = max(speed_values)
        stdev = statistics.stdev(speed_values) if len(speed_values) > 1 else 0.0

        logger.info(
            f"[{nvme_target_name}] Стат: bs={block}×{count}+{data_pattern} → "
            f"avg={avg:.2f} MB/s, min={min_spd:.2f}, max={max_spd:.2f}, stdev={stdev:.2f}"
        )

        for r in results:
            r.update({
                "avg_speed_mbs": avg,
                "min_speed_mbs": min_spd,
                "max_speed_mbs": max_spd,
                "stdev": stdev,
                "repeat": repeat,
                "count": count,
                "block": block,
                "data_pattern": data_pattern,
                "total_size_mb": total_size_mb
            })
    else:
        logger.warning(f"[{nvme_target_name}] Нет данных о скорости")
        avg = min_spd = max_spd = stdev = None

    annotate(results)
    attach_nvme_pair(results, nvme_target_name)

    nvme_summary.setdefault(nvme_target_name, []).append({
        "block": block,
        "count": count,
        "total_size_mb": total_size_mb,
        "expected_speed": expected_speed,
        "repeat": repeat,
        "data_pattern": data_pattern,
        "avg_speed_mbs": avg,
        "results": results,
    })

    assert_all_passed(results)
    logger.info(f"[{nvme_target_name}] Завершено: bs={block}×{count}+{data_pattern} (≈{total_size_mb:.2f}MB)")
