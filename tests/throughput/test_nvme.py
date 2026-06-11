'''
test_nvme_write_speed	Скорость записи на NVMe через dd для 5 комбинаций (block×count×pattern) (Получен результат пропускной способности)
'''
import allure
import pytest
import statistics

from utils.logger import logger
from utils.nvme.nvme_runner import check_nvme_available, run_dd_write_test
from utils.nvme.nvme_checks import annotate, assert_all_passed
from utils.nvme.nvme_report import attach_nvme_pair
from utils.error_handling.host_errors import assert_host_reachable

NVME_CASES = [
    ("1M", 10,    "10M/s", 3, "zero"),
    ("1M", 100,   "10M/s", 3, "zero"),
    ("4K", 10240, "500M/s", 3, "random"),
    ("1G", 1,   "10M/s", 3, "random"),
    ("100M", 100,  "10M/s", 3, "random"),
]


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
    jump, nvme_target_name, nvme_host,
    block, count, expected_speed, repeat, data_pattern,
    nvme_summary,
):
    total_size_mb = (int(block[:-1]) * {"K": 1/1024, "M": 1, "G": 1024}.get(block[-1].upper(), 1)) * count

    logger.info(
        f"[{nvme_target_name}] Запуск: bs={block}, count={count}, total≈{total_size_mb:.0f}MB, "
        f"expected={expected_speed}, repeat={repeat}, pattern={data_pattern}"
    )

    # Precheck: доступность хоста
    with allure.step("Precheck: доступность хоста"):
        assert_host_reachable(jump, nvme_host, timeout=10, target_ssh=jump, target_name=nvme_target_name)

    with allure.step("Шаг 0: проверка NVMe"):
        if not check_nvme_available(jump, nvme_target_name, nvme_host):
            pytest.fail(f"[{nvme_target_name}] NVMe на {nvme_target_name} недоступен")

    results = []
    speed_values = []

    for i in range(repeat):
        with allure.step(f"Повторение {i+1}/{repeat}: {block}×{count} ({data_pattern})"):
            result = run_dd_write_test(
                jump=jump,
                target_name=nvme_target_name,
                host=nvme_host,
                block_size_str=block,
                count=count,
                expected_speed=expected_speed,
                data_pattern=data_pattern,
            )
            results.append(result)

            if result.get("actual_speed_mbps") is not None:
                speed_values.append(result["actual_speed_mbps"])

    if speed_values:
        avg = statistics.mean(speed_values)
        min_spd = min(speed_values)
        max_spd = max(speed_values)
        stdev = statistics.stdev(speed_values) if len(speed_values) > 1 else 0.0

        logger.info(
            f"[{nvme_target_name}] Стат: bs={block}×{count}+{data_pattern} → "
            f"avg={avg:.2f} Mbps, min={min_spd:.2f}, max={max_spd:.2f}, stdev={stdev:.2f}"
        )

        for r in results:
            r["avg_speed_mbps"] = avg
            r["min_speed_mbps"] = min_spd
            r["max_speed_mbps"] = max_spd
            r["stdev"] = stdev
            r["repeat"] = repeat
            r["count"] = count
            r["block"] = block
            r["data_pattern"] = data_pattern
            r["total_size_mb"] = total_size_mb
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
        "avg_speed_mbps": avg,
        "results": results,
    })

    assert_all_passed(results)
    logger.info(f"[{nvme_target_name}] Завершено: bs={block}×{count}+{data_pattern} (≈{total_size_mb:.0f}MB)")