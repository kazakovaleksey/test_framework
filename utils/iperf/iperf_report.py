import json
import re
from html import escape

import allure


_CSS = """
  body  { font-family: monospace; font-size: 13px; padding: 16px;
          color: #e0e0e0; background: #1e1e2e; }
  h2    { color: #cdd6f4; margin-bottom: 10px;
          font-size: 14px; font-weight: normal; }
  h3    { color: #cdd6f4; margin: 18px 0 8px;
          font-size: 13px; font-weight: normal; }
  table { border-collapse: collapse; }
  th    { background: #313244; color: #cdd6f4; padding: 6px 14px;
          text-align: left; font-weight: normal; border: 1px solid #45475a; }
  td    { padding: 5px 14px; border: 1px solid #313244; vertical-align: top; }
  tr:nth-child(even) { background: #181825; }
  .pair { color: #89b4fa; }
  .num  { text-align: right; font-variant-numeric: tabular-nums; }
  .dir  { text-align: left; }
  .diag { white-space: pre-wrap; color: #bac2de; max-width: 520px; }
  .status { text-align: center; font-weight: bold; letter-spacing: 0.05em; }
  .ok   { color: #a6e3a1; }
  .warn { color: #f9e2af; }
  .fail { color: #f38ba8; }
"""

_SESSION_PREFIX_RE = re.compile(r"^\[.*?\]\s+")
_DELAYLINE_RE = re.compile(
    r"tx\s+delayline:\s*(?P<tx>0x[0-9a-fA-F]+).*?"
    r"rx\s+delayline:\s*(?P<rx>0x[0-9a-fA-F]+)",
    re.IGNORECASE,
)


def _strip_session(label: str) -> str:
    return _SESSION_PREFIX_RE.sub("", label)


def _format_delayline(value: str) -> str:
    match = _DELAYLINE_RE.search(value)
    if not match:
        return value
    return f"tx {match.group('tx')}, rx {match.group('rx')}"


def _format_path(path: str) -> str:
    return (
        str(path)
        .replace("/sys/devices/platform/", "")
        .replace("/rgmii_delayline", "")
    )


def _iter_rgmii_delaylines(diagnostics):
    if not diagnostics:
        return
    for target_name, target_data in diagnostics.items():
        if not isinstance(target_data, dict):
            yield str(target_name), "-", str(target_data)
            continue

        for path, result in target_data.items():
            short_path = _format_path(str(path))
            if isinstance(result, dict):
                value = result.get("stdout") or result.get("stderr") or f"exit={result.get('exit_code')}"
                yield str(target_name), short_path, _format_delayline(str(value))
            else:
                yield str(target_name), short_path, _format_delayline(str(result))


def _collect_rgmii_delaylines(results: list[dict]) -> list[tuple[str, str, str]]:
    seen: set[tuple[str, str, str]] = set()
    rows: list[tuple[str, str, str]] = []

    for result in results:
        for item in _iter_rgmii_delaylines(result.get("rgmii_delayline")) or []:
            if item in seen:
                continue
            seen.add(item)
            rows.append(item)

    return rows


def _rgmii_table_html(results: list[dict]) -> str:
    rows = _collect_rgmii_delaylines(results)
    if not rows:
        return ""

    body = "".join(
        "<tr>"
        f"<td>{escape(target)}</td>"
        f"<td>{escape(interface)}</td>"
        f"<td>{escape(delayline)}</td>"
        "</tr>"
        for target, interface, delayline in rows
    )
    return (
        "<h3>RGMII delayline</h3>"
        "<table><thead><tr>"
        "<th>Target</th><th>Interface</th><th>Delayline</th>"
        "</tr></thead><tbody>"
        f"{body}"
        "</tbody></table>"
    )


def _retrans_html(r: dict) -> str:
    if "retransmits" not in r:
        return "&mdash;"
    return escape(str(r["retransmits"]))


def _row(r: dict, pair_label: str | None = None) -> str:
    sender = r.get("sender", "?")
    receiver = r.get("receiver", "?")
    direction = f"{escape(str(sender))} &rarr; {escape(str(receiver))}"

    bitrate = f"{r['bitrate_mbps']:.2f}" if "bitrate_mbps" in r else "&mdash;"
    jitter = f"{r['jitter_ms']:.3f}" if "jitter_ms" in r else "&mdash;"
    loss = f"{r['loss_percent']:.3f}" if "loss_percent" in r else "&mdash;"
    retrans = _retrans_html(r)

    if not r.get("success", False):
        status_cls, status_txt = "fail", "FAIL"
    elif not r.get("threshold_passed", True):
        status_cls, status_txt = "warn", "WARNING"
    else:
        status_cls, status_txt = "ok", "OK"

    pair_cell = (
        f"<td class='pair'>{escape(_strip_session(pair_label))}</td>"
        if pair_label is not None else ""
    )

    errors_html = ""
    if r.get("threshold_errors"):
        items = "".join(f"<li>{escape(str(e))}</li>" for e in r["threshold_errors"])
        errors_html = f"<ul style='margin:2px 0 0 16px;color:#f38ba8'>{items}</ul>"

    return (
        "<tr>"
        f"{pair_cell}"
        f"<td>{escape(str(r['protocol']))}</td>"
        f"<td class='dir'>{direction}</td>"
        f"<td class='num'>{bitrate}</td>"
        f"<td class='num'>{jitter}</td>"
        f"<td class='num'>{loss}</td>"
        f"<td class='num'>{retrans}</td>"
        f"<td class='status {status_cls}'>{status_txt}{errors_html}</td>"
        "</tr>"
    )


def _wrap_html(title: str, head_cols: str, rows: str, extra_html: str = "") -> str:
    return (
        "<!DOCTYPE html><html lang='ru'>"
        f"<head><meta charset='utf-8'><style>{_CSS}</style></head>"
        f"<body><h2>{escape(title)}</h2>"
        f"<table><thead><tr>{head_cols}</tr></thead>"
        f"<tbody>{rows}</tbody></table>{extra_html}</body></html>"
    )


def _pair_head(with_pair_col: bool = False) -> str:
    pair_col = "<th>Pair</th>" if with_pair_col else ""
    return (
        f"{pair_col}"
        "<th>Protocol</th><th>Direction</th>"
        "<th>Bitrate, Mbps</th><th>Jitter, ms</th>"
        "<th>Loss, %</th><th>Retr</th><th>Status</th>"
    )


def build_pair_html(results: list[dict], server_name: str, client_name: str) -> str:
    rows = "".join(_row(r) for r in results)
    return _wrap_html(
        f"server: {server_name} | client: {client_name}",
        _pair_head(),
        rows,
        _rgmii_table_html(results),
    )


def build_summary_html(store: dict[str, list[dict]]) -> str:
    flat_results = [
        r
        for results in store.values()
        for r in results
    ]
    rows = "".join(
        _row(r, pair_label=label)
        for label, results in store.items()
        for r in results
    )
    return _wrap_html(
        "iperf3 summary",
        _pair_head(with_pair_col=True),
        rows,
        _rgmii_table_html(flat_results),
    )


def attach_pair(results: list[dict], server_name: str, client_name: str) -> None:
    allure.attach(
        body=build_pair_html(results, server_name, client_name),
        name=f"iperf results {server_name} -> {client_name}",
        attachment_type=allure.attachment_type.HTML,
    )
    allure.attach(
        body=json.dumps(results, indent=2, default=str),
        name="iperf detailed results JSON",
        attachment_type=allure.attachment_type.JSON,
    )


def attach_summary(store: dict[str, list[dict]]) -> None:
    if not store:
        return
    allure.attach(
        body=build_summary_html(store),
        name="iperf3 summary",
        attachment_type=allure.attachment_type.HTML,
    )
