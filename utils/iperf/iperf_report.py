"""
Формирование HTML-таблиц и прикрепление вложений к Allure.
Не знает про pytest, пороги или SSH.
"""

import json
import re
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
  .pair { color: #89b4fa; }
  .num  { text-align: right; font-variant-numeric: tabular-nums; }
  .dir  { text-align: left; }
  .status { text-align: center; font-weight: bold; letter-spacing: 0.05em; }
  .ok   { color: #a6e3a1; }
  .warn { color: #f9e2af; }
  .fail { color: #f38ba8; }
"""

# Убирает session-префикс вида "[cbu1.1_19] " из ключа пары
_SESSION_PREFIX_RE = re.compile(r"^\[.*?\]\s+")


def _strip_session(label: str) -> str:
    return _SESSION_PREFIX_RE.sub("", label)


def _row(r: dict, pair_label: str | None = None) -> str:
    """
    Одна строка таблицы.
    Направление берётся из r["sender"] и r["receiver"] —
    они записываются в run_single и всегда корректны.
    """
    sender   = r.get("sender", "?")
    receiver = r.get("receiver", "?")
    direction = f"{sender} &rarr; {receiver}"

    bitrate = f"{r['bitrate_mbps']:.2f}" if "bitrate_mbps" in r else "&mdash;"
    jitter  = f"{r['jitter_ms']:.3f}"    if "jitter_ms"    in r else "&mdash;"
    loss    = f"{r['loss_percent']:.3f}" if "loss_percent"  in r else "&mdash;"
    retrans = str(r["retransmits"])       if "retransmits"   in r else "&mdash;"

    if not r.get("success", False):
        status_cls, status_txt = "fail", "FAIL"
    elif not r.get("threshold_passed", True):
        status_cls, status_txt = "warn", "THRESHOLD"
    else:
        status_cls, status_txt = "ok", "OK"

    pair_cell = (
        f"<td class='pair'>{_strip_session(pair_label)}</td>"
        if pair_label is not None else ""
    )

    errors_html = ""
    if r.get("threshold_errors"):
        items = "".join(f"<li>{e}</li>" for e in r["threshold_errors"])
        errors_html = f"<ul style='margin:2px 0 0 16px;color:#f38ba8'>{items}</ul>"

    return (
        f"<tr>"
        f"{pair_cell}"
        f"<td>{r['protocol']}</td>"
        f"<td class='dir'>{direction}</td>"
        f"<td class='num'>{bitrate}</td>"
        f"<td class='num'>{jitter}</td>"
        f"<td class='num'>{loss}</td>"
        f"<td class='num'>{retrans}</td>"
        f"<td class='status {status_cls}'>{status_txt}{errors_html}</td>"
        f"</tr>"
    )


def _wrap_html(title: str, head_cols: str, rows: str) -> str:
    return (
        f"<!DOCTYPE html><html lang='ru'>"
        f"<head><meta charset='utf-8'><style>{_CSS}</style></head>"
        f"<body><h2>{title}</h2>"
        f"<table><thead><tr>{head_cols}</tr></thead>"
        f"<tbody>{rows}</tbody></table></body></html>"
    )


def _pair_head(with_pair_col: bool = False) -> str:
    pair_col = "<th>Пара</th>" if with_pair_col else ""
    return (
        f"{pair_col}"
        "<th>Протокол</th><th>Направление</th>"
        "<th>Битрейт, Mbps</th><th>Джиттер, ms</th>"
        "<th>Потери, %</th><th>Retr</th><th>Статус</th>"
    )


# ---------------------------------------------------------------------------
# Публичные функции
# ---------------------------------------------------------------------------

def build_pair_html(results: list[dict], server_name: str, client_name: str) -> str:
    """HTML-таблица результатов одной пары хостов."""
    rows = "".join(_row(r) for r in results)
    return _wrap_html(
        f"сервер: {server_name} | клиент: {client_name}",
        _pair_head(),
        rows,
    )


def build_summary_html(store: dict[str, list[dict]]) -> str:
    """
    HTML-таблица по всем парам.
    store: { "server -> client" или "[session] server -> client": [result, ...] }
    """
    rows = "".join(
        _row(r, pair_label=label)
        for label, results in store.items()
        for r in results
    )
    return _wrap_html("Сводные результаты iperf3", _pair_head(with_pair_col=True), rows)


def attach_pair(results: list[dict], server_name: str, client_name: str) -> None:
    """Прикрепляет HTML-таблицу и JSON пары к текущему тесту в Allure."""
    allure.attach(
        body=build_pair_html(results, server_name, client_name),
        name=f"Результаты {server_name} -> {client_name}",
        attachment_type=allure.attachment_type.HTML,
    )
    allure.attach(
        body=json.dumps(results, indent=2, default=str),
        name="Детальные результаты (JSON)",
        attachment_type=allure.attachment_type.JSON,
    )


def attach_summary(store: dict[str, list[dict]]) -> None:
    """Прикрепляет сводную HTML-таблицу к Allure (вызывать из sessionfinish)."""
    if not store:
        return
    allure.attach(
        body=build_summary_html(store),
        name="Сводные результаты iperf3",
        attachment_type=allure.attachment_type.HTML,
    )