import dataclasses
import json

import allure
import pytest


def attach_power_result(result, name: str) -> None:
    allure.attach(
        json.dumps(dataclasses.asdict(result), indent=2, ensure_ascii=False),
        name=name,
        attachment_type=allure.attachment_type.JSON,
    )
    timeline = _format_power_timeline(result)
    if timeline:
        allure.attach(
            timeline,
            name=f"{name} timeline",
            attachment_type=allure.attachment_type.TEXT,
        )


def _format_power_timeline(result) -> str:
    lines = [
        f"started_at: {getattr(result, 'started_at', '')}",
        f"finished_at: {getattr(result, 'finished_at', '')}",
        f"elapsed_sec: {getattr(result, 'elapsed_sec', '')}",
        "",
    ]

    cycles = getattr(result, "cycles", None)
    if cycles is None:
        cycles = [
            getattr(result, "test_cycle", None),
            getattr(result, "restore_cycle", None),
        ]

    for cycle in [item for item in cycles if item is not None]:
        lines.extend(
            [
                f"cycle {cycle.index}",
                f"  started_at: {cycle.started_at}",
                f"  finished_at: {cycle.finished_at}",
                f"  elapsed_sec: {cycle.elapsed_sec:.3f}",
            ]
        )
        for event in cycle.events:
            details = f" | {event.details}" if event.details else ""
            lines.append(f"  {event.time} | +{event.elapsed_sec:.3f}s | {event.action}{details}")
        for device in cycle.devices:
            lines.append(
                "  ping "
                f"{device.name} {device.host} via {device.jump_ifname or 'default'} "
                f"attempts={device.attempts} exit={device.exit_code} "
                f"elapsed={device.elapsed_sec:.3f}s "
                f"start={device.started_at} finish={device.finished_at}"
            )
        lines.append("")

    return "\n".join(lines).strip()


def _short(value: str, limit: int = 300) -> str:
    value = " ".join((value or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def format_power_cycle_failure(cycle, *, label: str | None = None) -> tuple[str, list[str]]:
    summary_parts = list(cycle.errors)
    details = []

    for device in cycle.devices:
        if device.success:
            continue
        via = f" via {device.jump_ifname}" if device.jump_ifname else ""
        device_summary = (
            f"{device.name}({device.host}){via} "
            f"exit={device.exit_code} attempts={device.attempts}"
        )
        if device.stderr.strip():
            device_summary += f" stderr={_short(device.stderr, 120)}"
        elif device.stdout.strip():
            device_summary += f" stdout={_short(device.stdout, 120)}"
        summary_parts.append(device_summary)

        lines = []
        if label is not None:
            lines.append(f"stage: {label}")
        lines.extend(
            [
                f"device: {device.name}",
                f"host: {device.host}",
                f"jump interface: {device.jump_ifname or 'default route'}",
                f"jump interface ip: {device.jump_iface_ip or ''}",
                f"jump port: {device.jump_port or ''}",
                f"command: {device.command}",
                f"attempts: {device.attempts}",
                f"started at: {device.started_at}",
                f"finished at: {device.finished_at}",
                f"elapsed sec: {device.elapsed_sec:.3f}",
                f"exit code: {device.exit_code}",
                f"stdout:\n{device.stdout}",
                f"stderr:\n{device.stderr}",
            ]
        )
        details.append("\n".join(lines))

    if not summary_parts:
        summary_parts.append("cycle marked failed without errors; see power result attachment")

    title = label if label is not None else f"cycle {cycle.index}"
    return f"{title}: " + "; ".join(summary_parts), details


def fail_power_reboot_if_needed(result) -> None:
    failed_cycles = [cycle for cycle in result.cycles if not cycle.success]
    if not failed_cycles:
        return

    summaries = []
    details = []
    for cycle in failed_cycles:
        summary, cycle_details = format_power_cycle_failure(cycle)
        summaries.append(summary)
        details.extend(cycle_details)

    pytest.fail(
        "AKIP power reboot failed: "
        + " | ".join(summaries)
        + "\n\n"
        + "\n\n".join(details)
    )


def fail_power_voltage_if_needed(result, *, scenario_label: str) -> None:
    failed = []
    details = []
    if not result.test_cycle.success:
        summary, cycle_details = format_power_cycle_failure(
            result.test_cycle,
            label=scenario_label,
        )
        failed.append(summary)
        details.extend(cycle_details)
    if not result.restore_cycle.success:
        summary, cycle_details = format_power_cycle_failure(
            result.restore_cycle,
            label="restore 24V",
        )
        failed.append(summary)
        details.extend(cycle_details)

    if failed:
        pytest.fail(
            "AKIP voltage check failed: "
            + " | ".join(failed)
            + "\n\n"
            + "\n\n".join(details)
        )
