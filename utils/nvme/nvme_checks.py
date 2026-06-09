"""
Проверка порогов и аннотация результатов NVMe/dd.
Не знает про pytest и Allure.
"""

from utils.nvme.nvme_runner import _parse_speed_to_mbps


def annotate(results: list[dict]) -> None:
    """
    Аннотирует результаты:
      - использует actual_speed_mbps и expected_speed из result
      - перезаписывает threshold_passed правильно
      - добавляет threshold_errors, если провал
    """
    for r in results:
        actual_speed = r.get("actual_speed_mbps")
        expected_speed_str = r.get("expected_speed")

        if expected_speed_str is None:
            # Если нет expected_speed — пропускаем проверку
            r["threshold_passed"] = True
            r["threshold_errors"] = []
            continue

        expected_mbps = _parse_speed_to_mbps(expected_speed_str)

        if expected_mbps is None:
            # Не смогли распарсить ожидаемую скорость
            r["threshold_passed"] = True  # или False, зависит от твоей логики
            r["threshold_errors"] = [f"Не удалось распарсить expected_speed={expected_speed_str}"]
            continue

        if actual_speed is None:
            r["threshold_passed"] = False
            r["threshold_errors"] = [f"actual_speed_mbps missing для expected={expected_speed_str}"]
            continue

        if actual_speed < expected_mbps:
            r["threshold_passed"] = False
            r["threshold_errors"] = [
                f"Скорость {actual_speed:.1f} Mbps < {expected_mbps} Mbps (expected {expected_speed_str})"
            ]
        else:
            r["threshold_passed"] = True
            r["threshold_errors"] = []


def assert_all_passed(results: list[dict]) -> None:
    """
    Бросает AssertionError, если есть провалившиеся тесты.
    Используется в pytest.
    """
    errors = []
    for i, r in enumerate(results):
        if not r.get("success"):
            errors.append(f"Тест {i}: success=False, error={r.get('error')}")
        elif not r.get("threshold_passed", False):  # ← по умолчанию False
            errors.extend(r.get("threshold_errors", []))

    if errors:
        raise AssertionError("\n".join(errors))