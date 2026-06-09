"""
Формирование HTML-таблиц и вложений Allure для load-тестов.
Не знает про pytest, пороги или SSH.
"""

import json
import allure

_CSS = """
  body  { font-family: monospace; font-size: 13px; padding: 16px;
          color: #e0e0e0; background: #1e1e2e; }
  h2    { color: #cdd6f4; margin-bottom: 10px;
          font-size: 14px; font-weight: normal; }
  table { border-collapse: collapse; margin-bottom: 16px; }
  th    { background: #313244; color: #cdd6f4; padding: 6px 14px;
          text-align: left; font-weight: normal; border: 1px solid #45475a; }
  td    { padding: 5px 14px; border: 1px solid #313244; }
  tr:nth-child(even) { background: #181825; }
  .num  { text-align: right; font-variant-numeric: tabular-nums; }
  .ok   { color: #a6e3a1; }
  .warn { color: #f9e2af; }
  .fail { color: #f38ba8; }
  .hi   { color: #89b4fa; }
  .na   { color: #585b70; font-style: italic; }
"""


def _wrap(title: str, body_html: str) -> str:
    return (
        f"<!DOCTYPE html><html lang='ru'>"
        f"<head><meta charset='utf-8'><style>{_CSS}</style></head>"
        f"<body><h2>{title}</h2>{body_html}</body></html>"
    )


def _simple_table(headers: list[str], rows: list[list[str]]) -> str:
    ths = "".join(f"<th>{h}</th>" for h in headers)
    trs = "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table>"


def _usage_color(pct: float | None) -> str:
    if pct is None:
        return "<span class='na'>baseline</span>"
    cls = "ok" if pct < 30 else ("warn" if pct < 70 else "hi")
    return f"<span class='{cls}'>{pct:.1f}%</span>"


# ---------------------------------------------------------------------------
# CPU info
# ---------------------------------------------------------------------------

def attach_cpu_info(info: dict) -> None:
    rows = [
        ["nproc",   str(info.get("nproc", "—"))],
        ["cpuinfo", str(info.get("cpuinfo_count", "—"))],
        ["online",  info.get("online") or "—"],
        ["present", info.get("present") or "—"],
    ]
    allure.attach(
        body=_wrap("CPU: системная информация", _simple_table(["Source", "Value"], rows)),
        name="CPU info",
        attachment_type=allure.attachment_type.HTML,
    )
    allure.attach(
        body="\n".join(f"{k}: {v}" for k, v in info.get("raw", {}).items()),
        name="CPU raw outputs",
        attachment_type=allure.attachment_type.TEXT,
    )


# ---------------------------------------------------------------------------
# /proc/stat snapshots
# ---------------------------------------------------------------------------

def build_snapshots_html(snapshots: list[dict], title: str = "CPU utilization") -> str:
    """
    Строит HTML-таблицу снимков /proc/stat.

    Первый снимок (usage=None) — baseline, он отображается как строка
    с пометкой "baseline" вместо процентов.
    Это объясняет почему Sample 1 не имеет цифр: он нужен только
    как точка отсчёта для вычисления delta в Sample 2, 3, ...
    """
    # Собираем все имена ядер из снимков с usage
    cores: list[str] = []
    for s in snapshots:
        if s.get("usage"):
            for c in s["usage"]:
                if c not in cores:
                    cores.append(c)
    cores.sort(key=lambda x: (x != "cpu", x))

    if not cores:
        return _wrap(title, "<p>Нет данных об использовании CPU</p>")

    # Заголовок
    ths = "<th>Sample</th><th>Роль</th>" + "".join(f"<th>{c}</th>" for c in cores)
    table = f"<table><thead><tr>{ths}</tr></thead><tbody>"

    for i, s in enumerate(snapshots):
        sample_num = i + 1

        if s.get("usage") is None:
            # Первый снимок — baseline, usage не вычислен (нет предыдущего)
            role = "<span class='na'>baseline</span>"
            cells = "".join(
                f"<td class='num'><span class='na'>—</span></td>"
                for _ in cores
            )
        else:
            role = "measurement"
            cells = "".join(
                f"<td class='num'>{_usage_color(s['usage'].get(c))}</td>"
                for c in cores
            )

        table += f"<tr><td>{sample_num}</td><td>{role}</td>{cells}</tr>"

    table += "</tbody></table>"

    # Пояснение под таблицей
    note = (
        "<p style='color:#585b70;font-size:11px;margin-top:8px'>"
        "Sample 1 = baseline (точка отсчёта). "
        "Нагрузка вычисляется как delta между двумя последовательными снимками."
        "</p>"
    )
    return _wrap(title, table + note)


def attach_snapshots(snapshots: list[dict], name: str = "CPU snapshots") -> None:
    if not snapshots:
        return
    allure.attach(
        body=build_snapshots_html(snapshots, name),
        name=name,
        attachment_type=allure.attachment_type.HTML,
    )
    allure.attach(
        body="\n\n".join(
            f"=== Снимок {i+1} ===\n{s['raw']}"
            for i, s in enumerate(snapshots)
        ),
        name=f"{name} (raw /proc/stat)",
        attachment_type=allure.attachment_type.TEXT,
    )


# ---------------------------------------------------------------------------
# Affinity
# ---------------------------------------------------------------------------

def attach_affinity_info(allowed_cpu: int, taskset_out: str,
                         peak: dict[str, float]) -> None:
    allure.attach(
        body=json.dumps({"allowed_cpus": [allowed_cpu]}, indent=2),
        name="Affinity info",
        attachment_type=allure.attachment_type.JSON,
    )
    allure.attach(
        body=taskset_out or "(нет данных)",
        name="taskset -pc output",
        attachment_type=allure.attachment_type.TEXT,
    )
    rows = [[c, f"{p:.1f}%"] for c, p in sorted(peak.items())]
    allure.attach(
        body=_wrap("Пиковая нагрузка по ядрам", _simple_table(["CPU", "Peak usage"], rows)),
        name="Affinity peak load",
        attachment_type=allure.attachment_type.HTML,
    )


# ---------------------------------------------------------------------------
# Alive / dmesg
# ---------------------------------------------------------------------------

def attach_alive(alive_info: dict) -> None:
    allure.attach(
        body=alive_info.get("raw", "(нет вывода)"),
        name="Alive check (echo/uptime/uname)",
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_dmesg(dmesg_info: dict) -> None:
    allure.attach(
        body=dmesg_info.get("raw", "(нет вывода)"),
        name="dmesg tail",
        attachment_type=allure.attachment_type.TEXT,
    )
    if dmesg_info.get("errors"):
        allure.attach(
            body="\n".join(dmesg_info["errors"]),
            name="dmesg ERRORS",
            attachment_type=allure.attachment_type.TEXT,
        )


# ---------------------------------------------------------------------------
# memtester
# ---------------------------------------------------------------------------

def attach_memtester(mem_result: dict) -> None:
    allure.attach(
        body=mem_result.get("stdout", "") + mem_result.get("stderr", ""),
        name="memtester output",
        attachment_type=allure.attachment_type.TEXT,
    )
    allure.attach(
        body=json.dumps({
            "memory_tested_mb": mem_result.get("size_mb"),
            "passes":           mem_result.get("passes"),
            "exit_code":        mem_result.get("exit_code"),
            "timeout_sec":      mem_result.get("timeout_sec"),
            "fail_count":       len(mem_result.get("errors", [])),
            "fail_lines":       mem_result.get("errors", [])[:10],
        }, indent=2),
        name="memtester metrics",
        attachment_type=allure.attachment_type.JSON,
    )


# ---------------------------------------------------------------------------
# Параметры / пороги
# ---------------------------------------------------------------------------

def attach_thresholds(params: dict, name: str = "Thresholds / Parameters") -> None:
    allure.attach(
        body=json.dumps(params, indent=2, ensure_ascii=False),
        name=name,
        attachment_type=allure.attachment_type.JSON,
    )