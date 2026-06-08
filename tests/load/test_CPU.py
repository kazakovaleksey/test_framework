"""
CPU smoke/sanity тесты.

Precheck перед каждым тестом:
  1. хост доступен (SSH) → assert_host_reachable → pytest.fail (красный)
  2. stress-ng установлен → check_tool_available → pytest.skip (жёлтый)

Исправления:
  - check_load_total получает workers и nproc → порог динамический
  - build_snapshots_html показывает Sample 1 как baseline (было пропущено)
"""

import json

import allure
import pytest

from utils.logger import logger
from utils.load.load_runner import (
    check_tool_available,
    get_cpu_info,
    take_cpu_snapshots,
    run_stress_cpu_background,
    run_stress_cpu_background_affinity,
    stop_stress_background,
    get_process_affinity,
    check_alive,
    get_dmesg_tail,
)
from utils.load.load_checks import (
    THRESHOLDS,
    check_cpu_counts_consistent,
    check_cpu_count_expected,
    check_idle_load,
    check_load_total,
    check_active_cores,
    check_affinity,
    check_alive as chk_alive,
    check_dmesg,
)
from utils.load.load_report import (
    attach_cpu_info,
    attach_snapshots,
    attach_affinity_info,
    attach_alive,
    attach_dmesg,
    attach_thresholds,
)
from utils.error_handling.host_errors import assert_host_reachable

CPU_LOAD_CASES = [(1, 10), (2, 10), (4, 10), (8,10)]


def _assert_no_errors(errors: list[str], context: str = "") -> None:
    if errors:
        prefix = f"[{context}] " if context else ""
        raise AssertionError(prefix + "\n".join(errors))


def _precheck_with_stress(jump, host: str, target_name: str) -> None:
    with allure.step("Precheck: доступность хоста"):
        assert_host_reachable(jump, host, timeout=10, target_name=target_name)

    with allure.step("Precheck: наличие stress-ng"):
        tool = check_tool_available(jump, host, "stress-ng")
        allure.attach(
            body=json.dumps(tool, indent=2, ensure_ascii=False),
            name="Tool check: stress-ng",
            attachment_type=allure.attachment_type.JSON,
        )
        if not tool["available"]:
            pytest.skip(tool["error"])


def _precheck_without_stress(jump, host: str, target_name: str) -> None:
    with allure.step("Precheck: доступность хоста"):
        assert_host_reachable(jump, host, timeout=10, target_name=target_name)


def _get_expected_cpu(request) -> int | None:
    target_name = request.getfixturevalue("load_target_name")
    config      = request.getfixturevalue("config")
    return config.get("ssh", {}).get(target_name, {}).get("expected_cpu")


# ---------------------------------------------------------------------------
# test_cpu_cores_present
# ---------------------------------------------------------------------------

@allure.feature("CPU load")
@allure.story("CPU: определение ядер")
@allure.title("CPU cores present: {load_target_name}")
def test_cpu_cores_present(jump, load_target_name, load_host, request):
    _precheck_without_stress(jump, load_host, load_target_name)

    with allure.step("Сбор информации о CPU"):
        info = get_cpu_info(jump, load_host)
        logger.info(f"[{load_target_name}] CPU info: {info}")

    attach_cpu_info(info)

    with allure.step("Проверка согласованности источников"):
        _assert_no_errors(check_cpu_counts_consistent(info), "cpu_consistent")

    expected_cpu = _get_expected_cpu(request)
    if expected_cpu is not None:
        with allure.step(f"Проверка: CPU == {expected_cpu} (из конфига)"):
            _assert_no_errors(check_cpu_count_expected(info, expected_cpu), "cpu_count")
    else:
        logger.info(f"[{load_target_name}] expected_cpu не задан, пропускаем проверку счётчика")

    attach_thresholds({"expected_cpu": expected_cpu, "source": "host.yaml"})
    logger.info(f"[{load_target_name}] CPU cores OK: nproc={info['nproc']}")


# ---------------------------------------------------------------------------
# test_cpu_load_low_in_idle
# ---------------------------------------------------------------------------

@allure.feature("CPU load")
@allure.story("CPU: idle нагрузка")
@allure.title("CPU idle load: {load_target_name}")
def test_cpu_load_low_in_idle(jump, load_target_name, load_host):
    _precheck_without_stress(jump, load_host, load_target_name)

    threshold = THRESHOLDS["idle_max_total_pct"]

    with allure.step("Снятие 3 снимков /proc/stat (интервал 2с)"):
        # Снимок 1 = baseline (usage=None, отображается как baseline в отчёте)
        # Снимки 2, 3 = реальные замеры delta
        snapshots = take_cpu_snapshots(jump, load_host, count=3, interval=2.0)

    attach_snapshots(snapshots, "CPU idle snapshots")
    attach_thresholds({"total_threshold_percent": threshold})

    with allure.step(f"Проверка: средний total CPU < {threshold}%"):
        _assert_no_errors(check_idle_load(snapshots, threshold), "idle_load")

    logger.info(f"[{load_target_name}] Idle load OK")


# ---------------------------------------------------------------------------
# test_cpu_full_load
# ---------------------------------------------------------------------------

@allure.feature("CPU load")
@allure.story("CPU: полная нагрузка")
@allure.title("CPU full load: {load_target_name} | workers={workers} timeout={timeout_sec}s")
@pytest.mark.parametrize("workers,timeout_sec", CPU_LOAD_CASES,
                         ids=[f"w{w}_t{t}" for w, t in CPU_LOAD_CASES])
def test_cpu_full_load(jump, load_target_name, load_host, workers, timeout_sec):

    _precheck_with_stress(jump, load_host, load_target_name)

    # Получаем nproc для динамического порога
    with allure.step("Получение nproc для расчёта порога"):
        cpu_info = get_cpu_info(jump, load_host)
        nproc    = cpu_info.get("nproc")
        logger.info(f"[{load_target_name}] nproc={nproc}, workers={workers}")

        if nproc:
            expected_min_pct = round((workers / nproc) * 100 * 0.8, 1)
            logger.info(
                f"[{load_target_name}] Динамический порог: "
                f"{workers}/{nproc} * 100 * 0.8 = {expected_min_pct}%"
            )

    pid_file  = None
    snapshots = []

    try:
        with allure.step(f"Запуск stress-ng в фоне: {workers} workers, {timeout_sec}s"):
            pid_file = run_stress_cpu_background(
                jump, load_host, workers, timeout_sec, tag=f"w{workers}"
            )
            # _wait_for_process внутри run_stress_cpu_background
            # подтверждает факт запуска — sleep здесь не нужен

        with allure.step("Снятие снимков /proc/stat во время нагрузки"):

            snap_count = max(3, timeout_sec // 3)
            snapshots  = take_cpu_snapshots(
                jump, load_host, count=snap_count, interval=2.0
            )

    finally:
        with allure.step("Cleanup: остановка stress-ng"):
            if pid_file:
                stop_stress_background(jump, load_host, pid_file)

    attach_snapshots(snapshots, "CPU full load snapshots")
    attach_thresholds({
        "workers":             workers,
        "nproc":               nproc,
        "timeout_sec":         timeout_sec,
        "threshold_mode":      "dynamic: (workers/nproc)*100*0.8" if nproc else "fixed",
        "load_min_total_pct":  expected_min_pct if nproc else THRESHOLDS["load_min_total_pct"],
    })

    with allure.step("Проверка: total CPU достиг ожидаемого уровня"):
        # Передаём workers и nproc → порог рассчитывается динамически
        errors = check_load_total(snapshots, workers=workers, nproc=nproc)
        _assert_no_errors(errors, "full_load")

    with allure.step("Проверка доступности системы после нагрузки"):
        assert_host_reachable(jump, load_host, timeout=10, target_name=load_target_name)
        alive = check_alive(jump, load_host)
        attach_alive(alive)
        _assert_no_errors(chk_alive(alive), "alive")

    with allure.step("Проверка dmesg"):
        dmesg = get_dmesg_tail(jump, load_host)
        attach_dmesg(dmesg)
        if check_dmesg(dmesg):
            logger.warning(f"[{load_target_name}] dmesg: {dmesg['errors']}")

    logger.info(f"[{load_target_name}] CPU full load OK: workers={workers}")


# ---------------------------------------------------------------------------
# test_cpu_load_by_cores
# ---------------------------------------------------------------------------

@allure.feature("CPU load")
@allure.story("CPU: нагрузка по ядрам")
@allure.title("CPU load by cores: {load_target_name} | workers={workers}")
@pytest.mark.parametrize("workers,timeout_sec", CPU_LOAD_CASES,
                         ids=[f"w{w}_t{t}" for w, t in CPU_LOAD_CASES])

def test_cpu_load_by_cores(jump, load_target_name, load_host, workers, timeout_sec):
    """
    Проверяет что stress-ng нагрузил ровно workers ядер.
    Использует пиковую нагрузку по каждому ядру (per-core),
    а не total — это правильно для данного теста.
    """
    _precheck_with_stress(jump, load_host, load_target_name)

    pid_file  = None
    snapshots = []
    baseline  = []
    recovery  = []

    try:
        with allure.step("Baseline снимок до нагрузки"):
            baseline_raw = take_cpu_snapshots(jump, load_host, count=1, interval=0)
            baseline = baseline_raw if baseline_raw is not None else []

        with allure.step(f"Запуск stress-ng: {workers} workers"):
            pid_file = run_stress_cpu_background(
                jump, load_host, workers, timeout_sec, tag=f"cores_w{workers}"
            )

        with allure.step("Снимки во время нагрузки"):
            snapshots_raw = take_cpu_snapshots(jump, load_host, count=3, interval=2.0)
            snapshots = snapshots_raw if snapshots_raw is not None else []

    finally:
        with allure.step("Cleanup"):
            if pid_file:
                stop_stress_background(jump, load_host, pid_file)

    with allure.step("Recovery: снимки после завершения"):
        recovery_raw = take_cpu_snapshots(jump, load_host, count=2, interval=2.0)
        recovery = recovery_raw if recovery_raw is not None else []

    attach_snapshots(baseline + snapshots + recovery,
                     "CPU by cores: baseline → load → recovery")
    attach_thresholds({
        "workers":             workers,
        "timeout_sec":         timeout_sec,
        "active_core_min_pct": THRESHOLDS["active_core_min_pct"],
    })

    with allure.step(f"Проверка: активных ядер >= {workers}"):
        _assert_no_errors(check_active_cores(snapshots, workers), "active_cores")

    with allure.step("Проверка recovery"):
        recovery_errors = check_idle_load(recovery, threshold=40.0)
        if recovery_errors:
            logger.warning(f"[{load_target_name}] Recovery не полный: {recovery_errors}")

    with allure.step("Проверка доступности системы после нагрузки"):
        assert_host_reachable(jump, load_host, timeout=10, target_name=load_target_name)
        alive = check_alive(jump, load_host)
        attach_alive(alive)
        _assert_no_errors(chk_alive(alive), "alive")

    logger.info(f"[{load_target_name}] CPU load by cores OK: workers={workers}")


# ---------------------------------------------------------------------------
# test_cpu_affinity
# ---------------------------------------------------------------------------

@allure.feature("CPU load")
@allure.story("CPU: affinity")
@allure.title("CPU affinity: {load_target_name} | cpu=1")
def test_cpu_affinity(jump, load_target_name, load_host):
    _precheck_with_stress(jump, load_host, load_target_name)

    with allure.step("Precheck: наличие taskset"):
        tool = check_tool_available(jump, load_host, "taskset")
        allure.attach(
            body=json.dumps(tool, indent=2, ensure_ascii=False),
            name="Tool check: taskset",
            attachment_type=allure.attachment_type.JSON,
        )
        if not tool["available"]:
            pytest.skip(tool["error"])

    allowed_cpu = 1
    timeout_sec = 10
    pid_file    = None
    snapshots   = []
    taskset_out = ""

    try:
        with allure.step(f"Запуск stress-ng с taskset -c {allowed_cpu} в фоне"):
            pid_file = run_stress_cpu_background_affinity(
                jump, load_host, allowed_cpu, timeout_sec, tag="affinity"
            )

        with allure.step("Снимки /proc/stat во время нагрузки"):
            snapshots = take_cpu_snapshots(jump, load_host, count=3, interval=2.0)

        with allure.step("Проверка affinity процесса (taskset -pc <pid>)"):
            # pid_file → точный PID, не pgrep по имени
            taskset_out = get_process_affinity(jump, load_host, pid_file)
            logger.info(f"[{load_target_name}] taskset: {taskset_out}")
            allure.attach(
                taskset_out or "(нет данных)",
                name="taskset -pc <pid>",
                attachment_type=allure.attachment_type.TEXT,
            )

    finally:
        with allure.step("Cleanup"):
            if pid_file:
                stop_stress_background(jump, load_host, pid_file)

    peak: dict[str, float] = {}
    for s in snapshots:
        if s.get("usage"):
            for core, pct in s["usage"].items():
                if core != "cpu":
                    peak[core] = max(peak.get(core, 0.0), pct)

    attach_snapshots(snapshots, "Affinity snapshots")
    attach_affinity_info(allowed_cpu, taskset_out, peak)
    attach_thresholds({
        "allowed_cpu":         allowed_cpu,
        "allowed_cpu_min_pct": THRESHOLDS["affinity_allowed_pct"],
        "other_cpu_max_pct":   THRESHOLDS["affinity_other_max_pct"],
    })

    with allure.step(f"Проверка: cpu{allowed_cpu} нагружен, остальные нет"):
        _assert_no_errors(check_affinity(snapshots, allowed_cpu), "affinity")

    with allure.step("Проверка доступности системы после нагрузки"):
        assert_host_reachable(jump, load_host, timeout=10, target_name=load_target_name)
        alive = check_alive(jump, load_host)
        attach_alive(alive)
        _assert_no_errors(chk_alive(alive), "alive")

    with allure.step("Проверка dmesg"):
        dmesg = get_dmesg_tail(jump, load_host)
        attach_dmesg(dmesg)

    logger.info(f"[{load_target_name}] CPU affinity OK: cpu{allowed_cpu}")