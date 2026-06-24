from dataclasses import dataclass
import dataclasses
import json
from pathlib import Path
import zipfile

import allure

from utils.firmware.extraction import (
    _run_step,
    ensure_remote_zip_by_sha,
    local_sha256,
)
from utils.firmware.ssh import q, run_on_target
from utils.firmware.target import reboot_to_loader, wait_for_host_up
from utils.firmware.upgrade_tool import (
    ensure_upgrade_tool,
    run_upgrade_tool_wl,
    wait_for_loader,
)
from utils.logger import logger
from utils.power import run_power_reboot_cycles

TEST_LAYER_ZIP = Path("update_files/appdata.zip")
TEST_LAYER_IMG = "appdata.img"
TEST_LAYER_UUID_PATH = "/etc/os-build-uuid"
REMOTE_TEST_LAYER_DIR = "test_layer"
TEST_LAYER_WL_ADDRESS = "0x00106060"


@dataclass(slots=True)
class TestLayerStatus:
    installed: bool
    uuid: str | None
    error: str | None = None
    check_command: str = f"cat {TEST_LAYER_UUID_PATH}"
    check_exit_code: int | None = None
    check_stdout: str = ""
    check_stderr: str = ""


def _check_output(status: TestLayerStatus) -> str:
    return (
        f'command: "{status.check_command}"\n'
        f"exit code: {status.check_exit_code}\n"
        f"stdout:\n{status.check_stdout}"
        f"\nstderr:\n{status.check_stderr}"
    )


def check_test_layer(jump, host: str) -> TestLayerStatus:
    command = f"cat {TEST_LAYER_UUID_PATH}"
    code, out, err = run_on_target(
        jump,
        host,
        command,
        timeout=15,
    )
    body = f"host: {host}\ncommand: {command}\nexit code: {code}\n\nstdout:\n{out}\n\nstderr:\n{err}"
    logger.info(
        f"test layer check on {host}: command={command!r}, "
        f"exit={code}, stdout={out.strip()!r}, stderr={err.strip()!r}"
    )
    logger.info("test layer check details:\n%s", body)
    allure.attach(
        body,
        name=f"test_layer_check_{host}",
        attachment_type=allure.attachment_type.TEXT,
    )
    uuid = out.strip()
    if code == 0 and uuid:
        logger.info(f"test layer present on {host}: {uuid}")
        return TestLayerStatus(
            installed=True,
            uuid=uuid,
            check_command=command,
            check_exit_code=code,
            check_stdout=out,
            check_stderr=err,
        )

    error = (err or out or f"{TEST_LAYER_UUID_PATH} not found").strip()
    logger.info(f"test layer missing on {host}: {error}")
    return TestLayerStatus(
        installed=False,
        uuid=None,
        error=error,
        check_command=command,
        check_exit_code=code,
        check_stdout=out,
        check_stderr=err,
    )


def ensure_test_layer_image_on_jump(jump, firmware_tmp_dir: str) -> str:
    diagnostics: dict = {
        "component": "test_layer",
        "local_zip": str(TEST_LAYER_ZIP),
        "img_name": TEST_LAYER_IMG,
        "steps": [],
    }
    if not TEST_LAYER_ZIP.exists():
        raise FileNotFoundError(f"Test layer archive not found: {TEST_LAYER_ZIP.resolve()}")

    with zipfile.ZipFile(TEST_LAYER_ZIP) as zf:
        try:
            local_img_size = zf.getinfo(TEST_LAYER_IMG).file_size
        except KeyError as exc:
            raise FileNotFoundError(f"{TEST_LAYER_IMG} not found in {TEST_LAYER_ZIP}") from exc

    local_zip_size = TEST_LAYER_ZIP.stat().st_size
    local_zip_sha = local_sha256(TEST_LAYER_ZIP)
    hash_short = local_zip_sha[:12]
    cache_dir = f"{firmware_tmp_dir.rstrip('/')}/cache"
    remote_dir = f"{firmware_tmp_dir.rstrip('/')}/extracted/{REMOTE_TEST_LAYER_DIR}/{hash_short}"
    remote_img = f"{remote_dir}/{TEST_LAYER_IMG}"

    diagnostics["local_zip_info"] = {
        "path": str(TEST_LAYER_ZIP),
        "size": local_zip_size,
        "sha256": local_zip_sha,
    }
    diagnostics["local_img"] = {
        "name": TEST_LAYER_IMG,
        "size": local_img_size,
    }
    diagnostics["work_dir"] = remote_dir

    remote_zip = ensure_remote_zip_by_sha(
        jump,
        TEST_LAYER_ZIP,
        cache_dir,
        local_zip_sha,
        diagnostics,
    )

    code, _, err = _run_step(
        jump,
        diagnostics,
        "mkdir extracted test layer dir",
        f"mkdir -p {q(remote_dir)}",
        timeout=10,
    )
    if code != 0:
        _attach_test_layer_image_info(diagnostics)
        raise RuntimeError(f"Cannot create remote test layer dir {remote_dir}: {err}")

    code, out, _ = _run_step(
        jump,
        diagnostics,
        "remote test layer image stat",
        f"stat -c %s {q(remote_img)} 2>/dev/null || true",
        timeout=10,
    )
    remote_img_size = int(out.strip()) if out.strip().isdigit() else None
    diagnostics["remote_img"] = {
        "path": remote_img,
        "size": remote_img_size,
    }

    if remote_img_size == local_img_size:
        diagnostics["extract_cache"] = "hit"
        logger.info("test layer image cache hit: %s (%s bytes)", remote_img, remote_img_size)
        _attach_test_layer_image_info(diagnostics)
        return remote_img

    diagnostics["extract_cache"] = "miss"
    logger.info(
        "test layer image cache miss: %s local_img=%s remote_img=%s",
        remote_img,
        local_img_size,
        remote_img_size,
    )
    _run_step(
        jump,
        diagnostics,
        "clean extracted test layer dir",
        f"find {q(remote_dir)} -mindepth 1 -maxdepth 1 -exec rm -rf -- {{}} +",
        timeout=60,
    )
    code, out, err = _run_step(
        jump,
        diagnostics,
        "unzip test layer image",
        f"unzip -o {q(remote_zip)} {q(TEST_LAYER_IMG)} -d {q(remote_dir)}",
        timeout=180,
    )
    if code != 0:
        _attach_test_layer_image_info(diagnostics)
        raise RuntimeError(f"Cannot extract {TEST_LAYER_IMG}: {err or out}")

    code, out, err = _run_step(
        jump,
        diagnostics,
        "remote extracted test layer image stat",
        f"stat -c %s {q(remote_img)} 2>/dev/null || true",
        timeout=10,
    )
    extracted_size = int(out.strip()) if out.strip().isdigit() else None
    if extracted_size != local_img_size:
        _attach_test_layer_image_info(diagnostics)
        raise RuntimeError(
            f"Extracted image size mismatch on jump: {remote_img}; "
            f"expected={local_img_size}, actual={extracted_size}; {err}"
        )

    diagnostics["remote_img"]["size"] = extracted_size
    _attach_test_layer_image_info(diagnostics)
    return remote_img


def _attach_test_layer_image_info(diagnostics: dict) -> None:
    allure.attach(
        json.dumps(diagnostics, indent=2, ensure_ascii=False),
        name="test_layer_image_info",
        attachment_type=allure.attachment_type.JSON,
    )


def install_test_layer_on_target(
    *,
    jump,
    host: str,
    target_name: str,
    tool_path: str,
    appdata_img_path: str,
    sudo_password: str | None,
    power_config: dict | None = None,
    usb_serial_config: dict | None = None,
    initial_status: TestLayerStatus | None = None,
    loader_wait_sec: int = 120,
    reboot_wait_sec: int = 300,
    reboot_cmd: str = "reboot loader",
) -> TestLayerStatus:
    logger.info(f"[{target_name}] test layer installation check started")

    up_before = wait_for_host_up(jump, host, timeout_sec=30, poll_interval=3.0)
    if not up_before.up:
        logger.warning(f"[{target_name}] target is not reachable before test layer update: {up_before.error}")
        return TestLayerStatus(
            installed=False,
            uuid=None,
            error=f"target is not reachable before test layer update: {up_before.error}",
        )

    status_was_checked_by_caller = initial_status is not None
    status = initial_status or check_test_layer(jump, host)
    if status.installed:
        if not status_was_checked_by_caller:
            logger.info(
                "[%s] test layer installation not required; %s output:\n%s",
                target_name,
                status.check_command,
                _check_output(status),
            )
        return status

    if not status_was_checked_by_caller:
        logger.info(
            "[%s] test layer installation required; %s output:\n%s",
            target_name,
            status.check_command,
            _check_output(status),
        )

    reboot_to_loader(jump, host, reboot_cmd=reboot_cmd)
    wait_for_loader(
        jump,
        tool_path,
        timeout_sec=loader_wait_sec,
        poll_interval=3.0,
        sudo_password=sudo_password,
    )

    wl_result = run_upgrade_tool_wl(
        jump,
        tool_path,
        TEST_LAYER_WL_ADDRESS,
        appdata_img_path,
        sudo_password=sudo_password,
    )
    if not wl_result.success:
        if wl_result.diagnostics:
            allure.attach(
                wl_result.diagnostics,
                name=f"test_layer_wl_failure_{target_name}",
                attachment_type=allure.attachment_type.TEXT,
            )
        raise RuntimeError(
            f"[{target_name}] test layer WL failed: "
            f"address={TEST_LAYER_WL_ADDRESS} exit={wl_result.exit_code}\n"
            f"diagnostics:\n{wl_result.diagnostics[:3000]}\n"
            f"stdout:\n{wl_result.stdout[:1000]}\n"
            f"stderr:\n{wl_result.stderr[:1000]}"
        )

    if power_config:
        logger.info("[%s] test layer written; running AKIP power reboot", target_name)
        power_result = run_power_reboot_cycles(
            power_config,
            targets_config={target_name: {"host": host}},
            usb_serial_config=usb_serial_config or {},
            jump=jump,
        )
        allure.attach(
            json.dumps(dataclasses.asdict(power_result), indent=2, ensure_ascii=False),
            name=f"test_layer_power_reboot_{target_name}",
            attachment_type=allure.attachment_type.JSON,
        )
        if not power_result.success:
            raise RuntimeError(f"[{target_name}] AKIP power reboot failed after test layer update")
    else:
        logger.warning("[%s] power_reboot config is missing; falling back to SSH wait", target_name)
        up_after = wait_for_host_up(jump, host, timeout_sec=reboot_wait_sec, poll_interval=5.0)
        if not up_after.up:
            raise RuntimeError(f"[{target_name}] target did not come back after test layer update: {up_after.error}")

    final_status = check_test_layer(jump, host)
    if not final_status.installed:
        raise RuntimeError(f"[{target_name}] test layer is still missing after update: {final_status.error}")

    logger.info(
        "[%s] test layer installed; %s output:\n%s",
        target_name,
        final_status.check_command,
        _check_output(final_status),
    )
    return final_status


def ensure_test_layer_for_targets(
    *,
    jump,
    targets: dict,
    upgrade_tool_dir: str,
    firmware_tmp_dir: str,
    sudo_password: str | None,
    power_config: dict | None = None,
    usb_serial_config: dict | None = None,
) -> dict[str, TestLayerStatus]:
    tool_info = ensure_upgrade_tool(jump, upgrade_tool_dir, sudo_password=sudo_password)
    if not tool_info.available:
        raise RuntimeError(f"upgrade_tool is unavailable: {tool_info.error}")

    appdata_img_path = ensure_test_layer_image_on_jump(jump, firmware_tmp_dir)
    result: dict[str, TestLayerStatus] = {}

    for target_name, cfg in targets.items():
        host = cfg.get("host")
        if not host:
            continue

        try:
            status = check_test_layer(jump, host)
            if status.installed:
                logger.info(
                    "[%s] test layer installation not required; %s output:\n%s",
                    target_name,
                    status.check_command,
                    _check_output(status),
                )
            else:
                logger.info(
                    "[%s] test layer installation required; %s output:\n%s",
                    target_name,
                    status.check_command,
                    _check_output(status),
                )
                status = install_test_layer_on_target(
                    jump=jump,
                    host=host,
                    target_name=target_name,
                    tool_path=tool_info.tool_path,
                    appdata_img_path=appdata_img_path,
                    sudo_password=sudo_password,
                    power_config=power_config,
                    usb_serial_config=usb_serial_config,
                    initial_status=status,
                    loader_wait_sec=cfg.get("test_layer_loader_wait_sec", 120),
                    reboot_wait_sec=cfg.get("test_layer_reboot_wait_sec", 300),
                    reboot_cmd=cfg.get("reboot_cmd", "reboot loader"),
                )
        except Exception as exc:
            logger.warning(f"[{target_name}] test layer setup skipped: {exc!r}")
            status = TestLayerStatus(
                installed=False,
                uuid=None,
                error=f"{type(exc).__name__}: {exc}",
            )
        result[target_name] = status

    return result
