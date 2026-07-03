"""
Формирование HTML-таблиц и прикрепление вложений к Allure для NVMe/dd.
Не знает про pytest, пороги или SSH.
"""

import json
import allure

_CSS = """
  body  { font-family: monospace; font-size: 13px; padding: 16px;
          color: #e0e0e0; background: #1e1e2e; }
  h2    { color: #cdd6f4; margin-bottom: 10px;
          font-size: 14px; font-weight: normal; }
  table { border-collapse: collapse; width: 100%; }
  th    { background: #313244; color: #cdd6f4; padding: 6px 14px;
          text-align: left; font-weight: normal; border: 1px solid #45475a; }
  td    { padding: 5px 14px; border: 1px solid #313244; }
  tr:nth-child(even) { background: #181825; }
  .dim  { color: #a6adc8; }
  .num  { text-align: right; font-variant-numeric: tabular-nums; }
  .status { text-align: center; font-weight: bold; letter-spacing: 0.05em; }
  .ok   { color: #a6e3a1; }
  .warn { color: #f9e2af; }
  .fail { color: #f38ba8; }
"""


def _status(r: dict) -> tuple[str, str]:
    if not r.get("success", False):
        return "fail", "FAIL"
    if not r.get("threshold_passed", False):
        return "warn", "THRESHOLD"
    return "ok", "OK"


def _row(r: dict, target_name: str) -> str:
    actual_speed = r.get("actual_speed_mbs")
    speed_str = f"{actual_speed:.2f}" if actual_speed is not None else "&mdash;"
    cls, txt = _status(r)
    total = r.get("total_size_mb", "?")
    total_str = f"{total:.0f}" if isinstance(total, float) else str(total)

    return (
        f"<tr>"
        f"<td>{target_name}</td>"
        f"<td>{r.get('block', '?')}</td>"
        f"<td>{r.get('count', '?')}</td>"
        f"<td class='num'>{total_str}</td>"
        f"<td>{r.get('expected_speed', '?')}</td>"
        f"<td>{r.get('repeat', '?')}</td>"
        f"<td>{r.get('data_pattern', '?')}</td>"
        f"<td class='num'>{speed_str}</td>"
        f"<td class='status {cls}'>{txt}</td>"
        f"</tr>"
    )


def _summary_row(target_name: str, entry: dict) -> str:
    """
    Одна строка сводной таблицы.
    entry — элемент nvme_summary[target_name]: dict с block, count,
    total_size_mb, expected_speed, repeat, data_pattern, avg_speed_mbs, results.
    """
    avg = entry.get("avg_speed_mbs")
    avg_str = f"{avg:.2f}" if avg is not None else "&mdash;"
    total = entry.get("total_size_mb", "?")
    total_str = f"{total:.0f}" if isinstance(total, float) else str(total)

    results = entry.get("results", [])
    if any(not r.get("success", False) for r in results):
        cls, txt = "fail", "FAIL"
    elif any(not r.get("threshold_passed", False) for r in results):
        cls, txt = "warn", "WARNING"
    elif results:
        cls, txt = "ok", "OK"
    else:
        cls, txt = "dim", "—"

    return (
        f"<tr>"
        f"<td>{target_name}</td>"
        f"<td>{entry.get('block', '?')}</td>"
        f"<td>{entry.get('count', '?')}</td>"
        f"<td class='num'>{total_str}</td>"
        f"<td>{entry.get('expected_speed', '?')}</td>"
        f"<td>{entry.get('repeat', '?')}</td>"
        f"<td>{entry.get('data_pattern', '?')}</td>"
        f"<td class='num'>{avg_str}</td>"
        f"<td class='status {cls}'>{txt}</td>"
        f"</tr>"
    )


def _wrap_html(title: str, rows: str, headers: list[str]) -> str:
    header_cells = "".join(f"<th>{h}</th>" for h in headers)
    return (
        f"<!DOCTYPE html><html lang='ru'>"
        f"<head><meta charset='utf-8'><style>{_CSS}</style></head>"
        f"<body><h2>{title}</h2>"
        f"<table><thead><tr>{header_cells}</tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        f"</body></html>"
    )


_HEADERS = [
    "target", "block", "count", "total(MB)",
    "expected", "repeat", "pattern",
    "avg MB/s", "status",
]


def build_nvme_html(results: list[dict], target_name: str) -> str:
    """HTML для одного теста (attach внутри теста)."""
    rows = "".join(_row(r, target_name) for r in results)
    return _wrap_html(f"NVMe dd: {target_name}", rows, _HEADERS)


def build_nvme_summary_html(
    nvme_summary: dict[str, list[dict]],
    device_id: str = "",
) -> str:
    """
    Сводная HTML-таблица по всем таргетам и всем кейсам.
    nvme_summary = { target_name: [ {block, count, ..., avg_speed_mbs, results}, ... ] }
    Каждый элемент списка — один параметрический кейс (одна строка NVME_CASES).
    """
    rows = ""
    for target_name, entries in nvme_summary.items():
        for entry in entries:
            rows += _summary_row(target_name, entry)

    title = "NVMe сводка"
    if device_id:
        title += f" [{device_id}]"

    return _wrap_html(title, rows, _HEADERS)


def attach_nvme_pair(results: list[dict], target_name: str) -> None:
    """Прикрепляет HTML-таблицу и JSON к Allure (вызывается из теста)."""
    allure.attach(
        body=build_nvme_html(results, target_name),
        name=f"NVMe dd: {target_name}",
        attachment_type=allure.attachment_type.HTML,
    )
    allure.attach(
        body=json.dumps(results, indent=2, default=str),
        name="Детальные результаты NVMe dd (JSON)",
        attachment_type=allure.attachment_type.JSON,
    )


def build_nvme_fio_html(results: list[dict], target_name: str) -> str:
    """HTML для одного fio-теста (attach внутри теста)."""
    rows = "".join(_row(r, target_name) for r in results)
    return _wrap_html(f"NVMe fio: {target_name}", rows, _HEADERS)


def build_nvme_fio_summary_html(
    nvme_fio_summary: dict[str, list[dict]],
    device_id: str = "",
) -> str:
    rows = ""
    for target_name, entries in nvme_fio_summary.items():
        for entry in entries:
            rows += _summary_row(target_name, entry)

    title = "NVMe fio сводка"
    if device_id:
        title += f" [{device_id}]"

    return _wrap_html(title, rows, _HEADERS)


def attach_nvme_fio_pair(results: list[dict], target_name: str) -> None:
    """Прикрепляет HTML-таблицу и JSON fio к Allure."""
    allure.attach(
        body=build_nvme_fio_html(results, target_name),
        name=f"NVMe fio: {target_name}",
        attachment_type=allure.attachment_type.HTML,
    )
    allure.attach(
        body=json.dumps(results, indent=2, default=str),
        name="Детальные результаты NVMe fio (JSON)",
        attachment_type=allure.attachment_type.JSON,
    )


_MULTIFLOW_HEADERS = [
    "target", "rw", "bs", "jobs", "depth", "runtime(s)",
    "expected", "MB/s", "IOPS", "status",
]


def _multiflow_row(r: dict, target_name: str) -> str:
    speed = r.get("actual_speed_mbs")
    speed_str = f"{speed:.2f}" if speed is not None else "&mdash;"
    iops = r.get("actual_iops")
    iops_str = f"{iops:.0f}" if iops is not None else "&mdash;"
    cls, txt = _status(r)

    return (
        f"<tr>"
        f"<td>{target_name}</td>"
        f"<td>{r.get('rw', '?')}</td>"
        f"<td>{r.get('bs', '?')}</td>"
        f"<td class='num'>{r.get('numjobs', '?')}</td>"
        f"<td class='num'>{r.get('iodepth', '?')}</td>"
        f"<td class='num'>{r.get('runtime_sec', '?')}</td>"
        f"<td>{r.get('expected_speed', '?')}</td>"
        f"<td class='num'>{speed_str}</td>"
        f"<td class='num'>{iops_str}</td>"
        f"<td class='status {cls}'>{txt}</td>"
        f"</tr>"
    )


def _multiflow_summary_row(target_name: str, entry: dict) -> str:
    avg = entry.get("avg_speed_mbs")
    avg_str = f"{avg:.2f}" if avg is not None else "&mdash;"
    iops = entry.get("actual_iops")
    iops_str = f"{iops:.0f}" if iops is not None else "&mdash;"

    results = entry.get("results", [])
    if any(not r.get("success", False) for r in results):
        cls, txt = "fail", "FAIL"
    elif any(not r.get("threshold_passed", False) for r in results):
        cls, txt = "warn", "THRESHOLD"
    elif results:
        cls, txt = "ok", "OK"
    else:
        cls, txt = "dim", "—"

    return (
        f"<tr>"
        f"<td>{target_name}</td>"
        f"<td>{entry.get('rw', '?')}</td>"
        f"<td>{entry.get('bs', '?')}</td>"
        f"<td class='num'>{entry.get('numjobs', '?')}</td>"
        f"<td class='num'>{entry.get('iodepth', '?')}</td>"
        f"<td class='num'>{entry.get('runtime_sec', '?')}</td>"
        f"<td>{entry.get('expected_speed', '?')}</td>"
        f"<td class='num'>{avg_str}</td>"
        f"<td class='num'>{iops_str}</td>"
        f"<td class='status {cls}'>{txt}</td>"
        f"</tr>"
    )


def build_nvme_multiflow_html(results: list[dict], target_name: str) -> str:
    rows = "".join(_multiflow_row(r, target_name) for r in results)
    return _wrap_html(f"NVMe multiflow: {target_name}", rows, _MULTIFLOW_HEADERS)


def build_nvme_multiflow_summary_html(
    nvme_multiflow_summary: dict[str, list[dict]],
    device_id: str = "",
) -> str:
    rows = ""
    for target_name, entries in nvme_multiflow_summary.items():
        for entry in entries:
            rows += _multiflow_summary_row(target_name, entry)

    title = "NVMe multiflow сводка"
    if device_id:
        title += f" [{device_id}]"

    return _wrap_html(title, rows, _MULTIFLOW_HEADERS)


def attach_nvme_multiflow_pair(results: list[dict], target_name: str) -> None:
    allure.attach(
        body=build_nvme_multiflow_html(results, target_name),
        name=f"NVMe multiflow: {target_name}",
        attachment_type=allure.attachment_type.HTML,
    )
    allure.attach(
        body=json.dumps(results, indent=2, default=str),
        name="Детальные результаты NVMe multiflow (JSON)",
        attachment_type=allure.attachment_type.JSON,
    )