"""
RAM smoke/sanity тесты:
  - test_ram_memtester_basic      — memtester с фиксированным объёмом
  - test_ram_memtester_by_percent — memtester с % от MemAvailable
"""

import json
import re

import allure
import pytest

from utils.logger import logger
from utils.load.load_runner import (
    check_tool_available,
    get_meminfo,
    run_memtester,
    check_alive,
    get_dmesg_tail,
)
from utils.load.load_checks import (
    check_alive as chk_alive,
    check_dmesg,
    check_memtester,
    calc_size_mb,
)
from utils.load.load_report import (
    attach_alive,
    attach_dmesg,
    attach_thresholds,
)
from utils.error_handling.host_errors import assert_host_reachable

MEMTESTER_BASIC_MB = 64

MEMTESTER_PERCENT_CASES = [
    (5, 1),
    # (25, 1), для сокращения времени временно закомментированы датасеты
    # (50, 1),
    # (80, 1),
]


def _assert_no_errors(errors: list[str], context: str = "") -> None:
    if errors:
        prefix = f"[{context}] " if context else ""
        raise AssertionError(prefix + "\n".join(errors))


def _precheck(jump, host: str, target_name: str) -> None:
    """
    Выполняется перед каждым тестом.
    - Хост недоступен → pytest.fail (красный, инфраструктурная проблема)
    - memtester нет   → pytest.skip (жёлтый, утилита не установлена)
    """
    with allure.step("Precheck: доступность хоста"):
        assert_host_reachable(jump, host, timeout=10, target_name=target_name)

    with allure.step("Precheck: наличие memtester"):
        tool = check_tool_available(jump, host, "memtester")
        allure.attach(
            body=json.dumps(tool, indent=2, ensure_ascii=False),
            name="Tool check: memtester",
            attachment_type=allure.attachment_type.JSON,
        )
        if not tool["available"]:
            pytest.skip(tool["error"])


def _attach_memtester_readable(mem_result: dict) -> None:
    """
    Прикрепляет вывод memtester в читаемом виде.

    memtester пишет прогресс через \b (backspace) —
    в Allure это выглядит как каша.
    Удаляем \b и следующий символ (часть прогресс-бара).
    """
    raw = mem_result.get("stdout", "") + mem_result.get("stderr", "")

    # Очищаем \b и следующий символ (прогресс-бар)
    cleaned = re.sub(r'[\\b\x08].', '', raw)
    # Дополнительно убираем множественные \b подряд
    cleaned = re.sub(r'[\\b\x08]+', '', cleaned)
    # Заменяем \r\n → \n и \r → \n
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    # Заменяем множественные пробелы на один
    cleaned = re.sub(r'\s+', ' ', cleaned)
    cleaned = cleaned.strip()

    readable = cleaned if cleaned else "(нет вывода)"

    allure.attach(
        body=readable,
        name="memtester output (readable)",
        attachment_type=allure.attachment_type.TEXT,
    )
    allure.attach(
        body=json.dumps({
            "exit_code": mem_result.get("exit_code"),
            "size_mb": mem_result.get("size_mb"),
            "passes": mem_result.get("passes"),
            "timeout_sec": mem_result.get("timeout_sec"),
            "fail_count": len(mem_result.get("errors", [])),
            "fail_lines": mem_result.get("errors", [])[:10],
        }, indent=2),
        name="memtester metrics",
        attachment_type=allure.attachment_type.JSON,
    )


# ---------------------------------------------------------------------------
# test_ram_memtester_basic
# ---------------------------------------------------------------------------

@allure.feature("RAM load")
@allure.story("RAM: memtester basic")
@allure.title("RAM memtester basic: {load_target_name} | {size_mb}MB x1")
@pytest.mark.parametrize("size_mb", [MEMTESTER_BASIC_MB],
                         ids=[f"{MEMTESTER_BASIC_MB}MB"])
def test_ram_memtester_basic(jump, load_target_name, load_host, size_mb):
    _precheck(jump, load_host, load_target_name)

    with allure.step(f"Запуск memtester {size_mb}M x1"):
        mem_result = run_memtester(jump, load_host, size_mb=size_mb, passes=1)

    _attach_memtester_readable(mem_result)
    attach_thresholds({
        "memory_tested_mb": size_mb,
        "passes": 1,
        "timeout_sec": mem_result.get("timeout_sec"),
        "mem_source": "fixed",
    })

    with allure.step("Проверка результатов memtester"):
        _assert_no_errors(check_memtester(mem_result), "memtester")

    with allure.step("Проверка доступности системы после теста"):
        assert_host_reachable(jump, load_host, timeout=10, target_name=load_target_name)
        alive = check_alive(jump, load_host)
        attach_alive(alive)
        _assert_no_errors(chk_alive(alive), "alive")

    with allure.step("Проверка dmesg"):
        dmesg = get_dmesg_tail(jump, load_host)
        attach_dmesg(dmesg)
        if check_dmesg(dmesg):
            logger.warning(f"[{load_target_name}] dmesg: {dmesg['errors']}")

    logger.info(f"[{load_target_name}] RAM memtester basic OK: {size_mb}MB")


# ---------------------------------------------------------------------------
# test_ram_memtester_by_percent
# ---------------------------------------------------------------------------

@allure.feature("RAM load")
@allure.story("RAM: memtester by percent")
@allure.title("RAM memtester: {load_target_name} | {percent}% MemAvailable x{passes}")
@pytest.mark.parametrize("percent,passes", MEMTESTER_PERCENT_CASES,
                         ids=[f"{p}pct_x{n}" for p, n in MEMTESTER_PERCENT_CASES])
def test_ram_memtester_by_percent(jump, load_target_name, load_host, percent, passes):
    _precheck(jump, load_host, load_target_name)

    with allure.step("Чтение /proc/meminfo"):
        meminfo = get_meminfo(jump, load_host)
        allure.attach(
            body=meminfo.get("raw", "(нет данных)"),
            name="meminfo raw",
            attachment_type=allure.attachment_type.TEXT,
        )
        logger.info(
            f"[{load_target_name}] "
            f"MemAvailable={meminfo.get('MemAvailable_kb')} kB, "
            f"MemTotal={meminfo.get('MemTotal_kb')} kB"
        )

    size_mb, reason = calc_size_mb(meminfo, percent)
    if size_mb is None:
        pytest.skip(reason)

    logger.info(f"[{load_target_name}] {percent}% → {size_mb}MB x{passes}")

    with allure.step(f"Запуск memtester {size_mb}M x{passes}"):
        mem_result = run_memtester(jump, load_host, size_mb=size_mb, passes=passes)

    _attach_memtester_readable(mem_result)
    attach_thresholds({
        "percent": percent,
        "memory_tested_mb": size_mb,
        "passes": passes,
        "timeout_sec": mem_result.get("timeout_sec"),
        "mem_source": "MemAvailable",
    })

    with allure.step("Проверка результатов memtester"):
        _assert_no_errors(check_memtester(mem_result), "memtester")

    with allure.step("Проверка доступности системы после теста"):
        assert_host_reachable(jump, load_host, timeout=10, target_name=load_target_name)
        alive = check_alive(jump, load_host)
        attach_alive(alive)
        _assert_no_errors(chk_alive(alive), "alive")

    with allure.step("Проверка dmesg"):
        dmesg = get_dmesg_tail(jump, load_host)
        attach_dmesg(dmesg)
        if check_dmesg(dmesg):
            logger.warning(f"[{load_target_name}] dmesg: {dmesg['errors']}")

    logger.info(f"[{load_target_name}] RAM {percent}% ({size_mb}MB) OK")