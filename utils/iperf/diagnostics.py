import json

import allure

from utils.logger import logger
from utils.ssh_command import ssh_command


RGMII_DELAYLINE_PATHS = (
    "/sys/devices/platform/fe1c0000.ethernet/rgmii_delayline",
    "/sys/devices/platform/fe1b0000.ethernet/rgmii_delayline",
)


def collect_rgmii_delaylines(jump, targets: dict[str, dict]) -> dict[str, dict]:
    diagnostics: dict[str, dict] = {}

    for target_name, cfg in targets.items():
        host = cfg.get("host")
        if not host:
            continue
        user = cfg.get("user", "root")
        target_data: dict[str, dict] = {}

        for path in RGMII_DELAYLINE_PATHS:
            command = f"cat {path}"
            ssh_cmd = ssh_command(
                user=user,
                host=host,
                remote_command=command,
                connect_timeout=5,
            )
            try:
                code, out, err = jump.run(ssh_cmd, timeout=10)
            except Exception as exc:
                code, out, err = -1, "", f"{type(exc).__name__}: {exc}"
            target_data[path] = {
                "command": command,
                "exit_code": code,
                "stdout": out.strip(),
                "stderr": err.strip(),
            }
            logger.info(
                "[%s] rgmii delayline %s exit=%s output=%r error=%r",
                target_name,
                path,
                code,
                out.strip(),
                err.strip(),
            )

        diagnostics[target_name] = target_data

    return diagnostics


def attach_rgmii_delaylines(diagnostics: dict[str, dict], name: str = "rgmii delayline diagnostics") -> None:
    allure.attach(
        json.dumps(diagnostics, indent=2, ensure_ascii=False),
        name=name,
        attachment_type=allure.attachment_type.JSON,
    )


def add_rgmii_delaylines_to_results(results: list[dict], diagnostics: dict[str, dict]) -> list[dict]:
    for result in results:
        result["rgmii_delayline"] = diagnostics
    return results
