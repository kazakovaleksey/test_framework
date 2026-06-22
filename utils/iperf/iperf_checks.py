"""
Проверка результатов iperf3 на соответствие порогам.
Мутирует result-словари: добавляет поле threshold_passed и threshold_errors.
Бросает AssertionError если хотя бы один порог нарушен.
"""

THRESHOLDS = {
    "tcp_min_bitrate_mbps": 80,
    "udp_min_bitrate_mbps": 80,
    "udp_max_jitter_ms": 10,
    "udp_max_loss_percent": 95,
}


def thresholds_for_bandwidth(bandwidth_mbps: int | float, ratio: float = 0.85) -> dict:
    min_bitrate = bandwidth_mbps * ratio
    return {
        **THRESHOLDS,
        "tcp_min_bitrate_mbps": min_bitrate,
        "udp_min_bitrate_mbps": min_bitrate,
    }


def annotate(results: list[dict],
             thresholds: dict | None = None) -> list[dict]:
    """
    Проходит по результатам и добавляет в каждый:
      threshold_passed: bool
      threshold_errors: list[str]

    Возвращает тот же список (мутирует на месте).
    Не бросает исключений — только аннотирует.
    """
    t = thresholds or THRESHOLDS
    for r in results:
        errors: list[str] = []

        if not r["success"]:
            r["threshold_passed"] = False
            r["threshold_errors"] = ["Тест не выполнен (iperf3 вернул ошибку)"]
            continue

        if r["protocol"] == "TCP":
            if "bitrate_mbps" in r:
                limit = t["tcp_min_bitrate_mbps"]
                if r["bitrate_mbps"] < limit:
                    errors.append(
                        f"TCP битрейт {r['bitrate_mbps']:.2f} Mbps"
                        f" < минимум {limit} Mbps"
                    )

        if r["protocol"] == "UDP":
            if "bitrate_mbps" in r:
                limit = t["udp_min_bitrate_mbps"]
                if r["bitrate_mbps"] < limit:
                    errors.append(
                        f"UDP битрейт {r['bitrate_mbps']:.2f} Mbps"
                        f" < минимум {limit} Mbps"
                    )
            if "jitter_ms" in r:
                limit = t["udp_max_jitter_ms"]
                if r["jitter_ms"] > limit:
                    errors.append(
                        f"Джиттер {r['jitter_ms']:.3f} ms"
                        f" > максимум {limit} ms"
                    )
            if "loss_percent" in r:
                limit = t["udp_max_loss_percent"]
                if r["loss_percent"] > limit:
                    errors.append(
                        f"Потери {r['loss_percent']:.3f}%"
                        f" > максимум {limit}%"
                    )

        r["threshold_passed"] = len(errors) == 0
        r["threshold_errors"] = errors

    return results


def assert_all_passed(results: list[dict]) -> None:
    """
    Бросает AssertionError если хотя бы один результат
    не прошёл пороговую проверку.
    Вызывать после annotate().
    """
    violations: list[str] = []
    for r in results:
        if not r.get("threshold_passed", True):
            direction = "обратный" if r["reverse"] else "прямой"
            prefix    = f"{r['protocol']} {direction}"
            for err in r.get("threshold_errors", []):
                violations.append(f"  [{prefix}] {err}")

    if violations:
        raise AssertionError(
            "Нарушены пороговые требования:\n" + "\n".join(violations)
        )
