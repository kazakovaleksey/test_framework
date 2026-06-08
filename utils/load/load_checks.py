"""
Проверка результатов CPU/RAM load-тестов на соответствие порогам.
Не знает про pytest, Allure или SSH.
"""

THRESHOLDS = {
    "idle_max_total_pct":     10.0,
    "load_min_total_pct":     70.0,   # используется только если nproc не передан
    "active_core_min_pct":    60.0,
    "affinity_allowed_pct":   70.0,
    "affinity_other_max_pct": 30.0,
}

_MEMTESTER_EXIT_REASONS: dict[int, str] = {
    -1:  "SSH/transport ошибка — jump не смог выполнить команду",
    1:   "memtester обнаружил ошибки памяти (тест памяти провален)",
    127: "memtester не найден на таргете (command not found)",
    255: "SSH-соединение с таргетом разорвалось во время теста",
}


# ---------------------------------------------------------------------------
# CPU
# ---------------------------------------------------------------------------

def check_cpu_counts_consistent(info: dict) -> list[str]:
    errors = []
    nproc   = info.get("nproc")
    cpuinfo = info.get("cpuinfo_count")
    if nproc is None:
        errors.append("nproc не получен")
    if cpuinfo is None:
        errors.append("cpuinfo_count не получен")
    if nproc is not None and cpuinfo is not None and nproc != cpuinfo:
        errors.append(f"nproc={nproc} != cpuinfo={cpuinfo}")
    if not info.get("online"):
        errors.append("online CPU не получен")
    if not info.get("present"):
        errors.append("present CPU не получен")
    return errors


def check_cpu_count_expected(info: dict, expected: int) -> list[str]:
    nproc = info.get("nproc")
    if nproc is None:
        return ["nproc не получен"]
    if nproc != expected:
        return [f"Ожидалось {expected} CPU, найдено {nproc}"]
    return []


def check_idle_load(snapshots: list[dict],
                    threshold: float | None = None) -> list[str]:
    limit  = threshold if threshold is not None else THRESHOLDS["idle_max_total_pct"]
    usages = [
        s["usage"]["cpu"]
        for s in snapshots
        if s.get("usage") and "cpu" in s["usage"]
    ]
    if not usages:
        return ["Нет данных об использовании CPU (total)"]

    errors = []
    avg = sum(usages) / len(usages)
    if avg >= limit:
        errors.append(f"Средняя нагрузка в idle: {avg:.1f}% >= {limit}%")

    core_highs: dict[str, int] = {}
    for s in snapshots:
        if not s.get("usage"):
            continue
        for core, pct in s["usage"].items():
            if core == "cpu" or pct < limit:
                continue
            core_highs[core] = core_highs.get(core, 0) + 1
    sustained = {c: n for c, n in core_highs.items() if n >= 2}
    if sustained:
        errors.append(f"Ядра с устойчивой нагрузкой в idle: {sustained}")
    return errors


def check_load_total(snapshots: list[dict],
                     workers: int | None = None,
                     nproc: int | None = None,
                     threshold: float | None = None) -> list[str]:
    """
    Проверяет нагрузку во время stress-ng.

    Если переданы workers и nproc — порог рассчитывается динамически:
      expected = (workers / nproc) * 100 * 0.8   (80% от теоретического максимума)

    Это учитывает что total CPU = 1 воркер / N ядер.
    Например: 1 воркер на 8 ядрах → ожидаем ≥ 10% (= 1/8 * 100 * 0.8).

    Если workers/nproc не переданы — используется фиксированный threshold.
    """
    usages = [
        s["usage"]["cpu"]
        for s in snapshots
        if s.get("usage") and "cpu" in s["usage"]
    ]
    if not usages:
        return ["Нет данных об использовании CPU во время нагрузки"]

    # Динамический порог
    if workers is not None and nproc is not None and nproc > 0:
        limit = round((workers / nproc) * 100 * 0.8, 1)
    else:
        limit = threshold if threshold is not None else THRESHOLDS["load_min_total_pct"]

    max_usage = max(usages)
    if max_usage < limit:
        detail = ""
        if workers is not None and nproc is not None:
            detail = (
                f" (workers={workers}, nproc={nproc}, "
                f"теоретический max={(workers/nproc*100):.1f}%, "
                f"порог=80% от него)"
            )
        return [f"Максимальная нагрузка: {max_usage:.1f}% < {limit:.1f}%{detail}"]
    return []


def check_active_cores(snapshots: list[dict],
                       expected_workers: int,
                       threshold: float | None = None) -> list[str]:
    limit = threshold if threshold is not None else THRESHOLDS["active_core_min_pct"]
    peak: dict[str, float] = {}
    for s in snapshots:
        if not s.get("usage"):
            continue
        for core, pct in s["usage"].items():
            if core != "cpu":
                peak[core] = max(peak.get(core, 0.0), pct)

    active = [c for c, p in peak.items() if p >= limit]
    if len(active) < expected_workers:
        return [
            f"Нагружено {len(active)} ядер (порог {limit}%), "
            f"ожидалось >= {expected_workers}. Пиковая нагрузка: {peak}"
        ]
    return []


def check_affinity(snapshots: list[dict], allowed_cpu: int) -> list[str]:
    allowed_limit = THRESHOLDS["affinity_allowed_pct"]
    other_limit   = THRESHOLDS["affinity_other_max_pct"]
    errors = []

    peak: dict[str, float] = {}
    for s in snapshots:
        if not s.get("usage"):
            continue
        for core, pct in s["usage"].items():
            if core != "cpu":
                peak[core] = max(peak.get(core, 0.0), pct)

    allowed_name = f"cpu{allowed_cpu}"
    allowed_val  = peak.get(allowed_name)
    if allowed_val is None:
        errors.append(f"Нет данных для {allowed_name}")
    elif allowed_val < allowed_limit:
        errors.append(
            f"{allowed_name} нагружен на {allowed_val:.1f}% < {allowed_limit}%"
        )

    overloaded = [
        f"{c}={p:.1f}%"
        for c, p in peak.items()
        if c != allowed_name and p >= other_limit
    ]
    if overloaded:
        errors.append(f"Ядра вне affinity перегружены: {overloaded}")
    return errors


def check_alive(alive_info: dict) -> list[str]:
    errors = []
    if not alive_info.get("alive"):
        errors.append("Таргет не отвечает после нагрузки")
    if not alive_info.get("echo"):
        errors.append("echo alive не вернул ожидаемый ответ")
    return errors


def check_dmesg(dmesg_info: dict) -> list[str]:
    return list(dmesg_info.get("errors", []))


def check_memtester(mem_result: dict) -> list[str]:
    errors = []
    code   = mem_result["exit_code"]
    stdout = mem_result.get("stdout", "")

    if code != 0:
        reason = _MEMTESTER_EXIT_REASONS.get(
            code,
            f"Неизвестный exit code {code} — проверьте вывод memtester вручную"
        )
        errors.append(f"memtester завершился с ошибкой (exit={code}): {reason}")

    fail_lines = mem_result.get("errors", [])
    if fail_lines:
        errors.append(
            f"memtester обнаружил {len(fail_lines)} FAIL:\n"
            + "\n".join(f"  {l}" for l in fail_lines[:10])
        )

    if code == 0 and not stdout.strip():
        errors.append(
            "memtester вернул exit=0 но stdout пустой. "
            "Вероятно, процесс был убит (OOM killer) или завис."
        )
    return errors


def calc_size_mb(meminfo: dict, percent: int) -> tuple[int | None, str | None]:
    avail_kb = meminfo.get("MemAvailable_kb")
    if not avail_kb:
        return None, "MemAvailable не получен из /proc/meminfo"
    size = max(1, int(avail_kb / 1024 * percent / 100))
    return size, None