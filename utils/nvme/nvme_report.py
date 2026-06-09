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
  table { border-collapse: collapse; }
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


def _row(r: dict, target_name: str) -> str:
    block = r.get("block", "?")
    count = r.get("count", "?")
    total_size = r.get("total_size_mb", "?")
    data_pattern = r.get("data_pattern", "?")
    expected_speed = r.get("expected_speed", "?")
    repeat = r.get("repeat", "?")

    actual_speed = r.get("actual_speed_mbps")
    actual_speed_str = f"{actual_speed:.2f}" if actual_speed else "&mdash;"

    if not r.get("success", False):
        status_cls, status_txt = "fail", "FAIL"
    elif not r.get("threshold_passed", False):  # ← проверь threshold_passed (по умолчанию False)
        status_cls, status_txt = "warn", "THRESHOLD"
    else:
        status_cls, status_txt = "ok", "OK"

    return (
        f"<tr>"
        f"<td>{target_name}</td>"
        f"<td>{block}</td>"
        f"<td>{count}</td>"
        f"<td>{total_size}</td>"
        f"<td>{expected_speed}</td>"
        f"<td>{repeat}</td>"
        f"<td>{data_pattern}</td>"
        f"<td class='num'>{actual_speed_str}</td>"
        f"<td class='status {status_cls}'>{status_txt}</td>"
        f"</tr>"
    )


def build_nvme_html(results: list[dict], target_name: str) -> str:
    headers = [
        "nvme_target", "block", "count", "total(MB)",
        "expected_speed", "repeat", "pattern",
        "actual speed (Mbps)", "Статус"
    ]
    rows = "".join(_row(r, target_name) for r in results)
    return _wrap_html(f"NVMe dd: {target_name}", rows, headers)


def _wrap_html(title: str, rows: str, headers: list) -> str:
    """Генерирует HTML с динамическими заголовками."""
    header_rows = "".join(f"<th>{h}</th>" for h in headers)
    return (
        f"<!DOCTYPE html><html lang='ru'>"
        f"<head><meta charset='utf-8'><style>{_CSS}</style></head>"
        f"<body><h2>{title}</h2>"
        f"<table>"
        f"<thead>"
        f"<tr>{header_rows}</tr>"
        f"</thead>"
        f"<tbody>{rows}</tbody>"
        f"</table></body></html>"
    )





def attach_nvme_pair(results: list[dict], target_name: str) -> None:
    """Прикрепляет HTML-таблицу и JSON к Allure."""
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