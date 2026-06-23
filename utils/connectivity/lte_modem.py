from dataclasses import dataclass

from utils.connectivity.command import CommandResult, run_target_command


@dataclass(frozen=True)
class LteModemInfo:
    index: str
    fields: dict[str, str]
    raw: CommandResult

    @property
    def equipment_id(self) -> str | None:
        return equipment_id(self.fields)


def list_modems(jump, host: str) -> tuple[CommandResult, list[str]]:
    result = run_target_command(jump, host, "mmcli -L 2>&1", timeout=15)
    return result, parse_mmcli_list(result.raw)


def get_modem_info(jump, host: str, index: str) -> LteModemInfo:
    result = run_target_command(jump, host, f"mmcli -m {index} 2>&1", timeout=20)
    return LteModemInfo(
        index=index,
        fields=parse_mmcli_modem(result.raw),
        raw=result,
    )


def parse_mmcli_list(raw: str) -> list[str]:
    indices: list[str] = []
    for line in raw.splitlines():
        if "/Modem/" in line:
            idx = line.strip().split("/Modem/", 1)[1].split()[0]
            indices.append(idx)
    return indices


def parse_mmcli_modem(raw: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in raw.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip().lower()] = value.strip()
    return fields


def equipment_id(fields: dict[str, str]) -> str | None:
    normalized = {
        key.replace("|", "").strip().lower(): value
        for key, value in fields.items()
    }

    for key in ("equipment identifier", "imei", "equipment id", "meid"):
        value = normalized.get(key)
        if value and value not in ("--", "unknown", ""):
            return value
    return None


def validate_lte_modems(
    *,
    target_name: str,
    expected_count: int,
    indices: list[str],
    modem_infos: list[LteModemInfo],
) -> list[str]:
    errors: list[str] = []

    if not indices:
        errors.append(f"[{target_name}] mmcli -L did not find any modems")

    if len(indices) != expected_count:
        errors.append(
            f"[{target_name}] modem count mismatch: "
            f"expected={expected_count}, actual={len(indices)}, indices={indices}"
        )

    for modem in modem_infos:
        if not modem.equipment_id:
            errors.append(
                f"[{target_name}] modem {modem.index}: equipment identifier is missing; "
                f"fields={modem.fields}"
            )

    return errors


def build_lte_summary(modem_infos: list[LteModemInfo]) -> str:
    if not modem_infos:
        return "(no modem details collected)"
    return "\n".join(
        f"Modem {modem.index}: "
        f"manufacturer={modem.fields.get('manufacturer', '-')}; "
        f"model={modem.fields.get('model', '-')}; "
        f"equipment_id={modem.equipment_id or '-'}"
        for modem in modem_infos
    )
