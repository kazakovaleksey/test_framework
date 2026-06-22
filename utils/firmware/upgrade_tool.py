# utils/firmware/upgrade_tool.py

from __future__ import annotations

import re
import time
from pathlib import PurePosixPath
from shlex import quote as q

from utils.firmware.models import ToolCheckResult, UpgradeResult
from utils.firmware.ssh import sudo_wrap, ensure_safe_rm_path, run_on_jump
from utils.logger import logger
from utils.ssh_command import scp_to_target_command, ssh_command, ssh_options

UPGRADE_TOOL_REPO = "https://github.com/vicharak-in/Linux_Upgrade_Tool.git"
UPGRADE_TOOL_BIN  = "upgrade_tool"
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

# Строки serial-лога которые важны для прошивки
KEEP_RE = re.compile(
    r"(reboot|rockusb|loader|erasing|finish|success|fail|error|panic|"
    r"uboot|u-boot|linux|boot|kernel|update|download|upgrade)",
    re.IGNORECASE,
)

# Фатальные ошибки upgrade_tool (при любой операции)
_FATAL_PATTERNS = (
    "creating comm object failed",
    "segmentation fault",
    "kernel panic",
    "timeout",
)


def _tool_cmd(
    tool_path: str,
    subcmd: str,
    extra_arg: str = "",
    sudo_password: str | None = None,
) -> str:
    """
    Строит команду для запуска upgrade_tool с подкомандой.

    Форма без sudo:  cd /tool_dir && ./upgrade_tool SUBCMD [arg]
    Форма с sudo:    echo pass | sudo -S -p '' sh -c 'cd ... && ...'
    """
    tool_dir  = str(PurePosixPath(tool_path).parent)
    arg_part  = f" {q(extra_arg)}" if extra_arg else ""
    inner     = f"cd {tool_dir} && {tool_path} {subcmd}{arg_part}"
    return sudo_wrap(inner, sudo_password)


def _tool_cmd_args(
    tool_path: str,
    subcmd: str,
    args: tuple[str, ...],
    sudo_password: str | None = None,
) -> str:
    tool_dir = str(PurePosixPath(tool_path).parent)
    arg_part = "".join(f" {q(arg)}" for arg in args)
    inner = f"cd {tool_dir} && {tool_path} {subcmd}{arg_part}"
    return sudo_wrap(inner, sudo_password)


def ensure_upgrade_tool(
    jump,
    tool_dir:      str,
    sudo_password: str | None = None,
) -> ToolCheckResult:
    """
    Проверяет наличие upgrade_tool на jump-хосте.
    Если нет — клонирует из GitHub.
    """
    ensure_safe_rm_path(tool_dir)
    tool_path = f"{tool_dir}/{UPGRADE_TOOL_BIN}"

    code, out, _ = run_on_jump(
        jump, f"test -f {q(tool_path)} && echo exists", timeout=10
    )
    if "exists" in out:
        logger.info(f"  upgrade_tool уже есть: {tool_path}")
        return ToolCheckResult(
            available=True,
            tool_path=tool_path,
            cloned=False,
            error=None,
        )

    logger.info(f"  Клонируем upgrade_tool → {tool_dir}")
    run_on_jump(jump, sudo_wrap(f"rm -rf {q(tool_dir)}", sudo_password), timeout=20)

    code, out, err = run_on_jump(
        jump,
        sudo_wrap(f"git clone {q(UPGRADE_TOOL_REPO)} {q(tool_dir)}", sudo_password),
        timeout=180,
    )
    if code != 0:
        return ToolCheckResult(
            available=False,
            tool_path=tool_path,
            cloned=False,
            error=err or out,
        )

    run_on_jump(
        jump,
        sudo_wrap(f"chmod +x {q(tool_path)}", sudo_password),
        timeout=10,
    )

    code, out, _ = run_on_jump(
        jump, f"test -f {q(tool_path)} && echo exists", timeout=10
    )
    if "exists" not in out:
        return ToolCheckResult(
            available=False,
            tool_path=tool_path,
            cloned=True,
            error=f"Бинарь не найден после клонирования: {tool_path}",
        )

    logger.info(f"  upgrade_tool готов: {tool_path}")
    return ToolCheckResult(
        available=True,
        tool_path=tool_path,
        cloned=True,
        error=None,
    )


def run_upgrade_tool_ld(
    jump,
    tool_path:     str,
    sudo_password: str | None = None,
) -> UpgradeResult:
    """
    Запускает upgrade_tool LD.
    Успех: DevNo= присутствует в выводе И connected(N) где N > 0.
    """
    cmd = _tool_cmd(tool_path, "LD", sudo_password=sudo_password)
    code, out, err = run_on_jump(jump, cmd, timeout=30)

    raw      = ANSI_RE.sub("", out + err)
    detected = (
        "DevNo=" in raw
        or (
            "connected(" in raw.lower()
            and "connected(0)" not in raw.lower()
        )
    )

    logger.info(f"  LD exit={code} detected={detected}: {raw[:200]!r}")
    return UpgradeResult(
        exit_code=code,
        stdout=out,
        stderr=err,
        success=detected,
    )


def wait_for_loader(
    jump,
    tool_path:     str,
    timeout_sec:   int   = 120,
    poll_interval: float = 3.0,
    sudo_password: str | None = None,
) -> None:
    """
    Опрашивает upgrade_tool LD каждые poll_interval секунд.
    Бросает TimeoutError если устройство не обнаружено за timeout_sec.
    """
    logger.info(f"  Ожидание loader mode (timeout={timeout_sec}s)")
    t0       = time.monotonic()
    deadline = t0 + timeout_sec
    attempt  = 0

    while time.monotonic() < deadline:
        attempt += 1
        elapsed = round(time.monotonic() - t0, 1)
        result  = run_upgrade_tool_ld(jump, tool_path, sudo_password=sudo_password)
        logger.info(
            f"  LD attempt={attempt} +{elapsed}s "
            f"detected={result.success} exit={result.exit_code}"
        )
        if result.success:
            logger.info(f"  Loader mode за {elapsed}с")
            return
        time.sleep(poll_interval)

    raise TimeoutError(
        f"Loader mode не обнаружен за {timeout_sec}с (попыток: {attempt})"
    )


def run_upgrade_tool_ef(
    jump,
    tool_path:     str,
    img_path:      str,
    sudo_password: str | None = None,
) -> UpgradeResult:
    """
    Запускает upgrade_tool EF <img>.
    Успех: нет фатальных ошибок.
    Фатальные ошибки (comm failed, segfault, panic, timeout) → failure.
    """
    cmd = _tool_cmd(tool_path, "EF", img_path, sudo_password=sudo_password)
    logger.info(f"  upgrade_tool EF: {img_path}")
    code, out, err = run_on_jump(jump, cmd, timeout=1800)

    raw           = ANSI_RE.sub("", out + err)
    fatal         = _is_fatal(raw)
    success       = not fatal

    logger.info(f"  EF exit={code} success={success}")
    logger.info(f"  EF вывод: {raw[:600]}")
    return UpgradeResult(
        exit_code=code,
        stdout=out,
        stderr=err,
        success=success,
    )


def run_upgrade_tool_uf(
    jump,
    tool_path: str,
    img_path: str,
    sudo_password: str | None = None,
) -> UpgradeResult:
    cmd = _tool_cmd(tool_path, "UF", img_path, sudo_password=sudo_password)
    logger.info(f"  upgrade_tool UF: {img_path}")
    image_info = inspect_remote_image(jump, img_path)
    logger.info("  UF image preflight:\n%s", image_info)
    code, out, err = run_on_jump(jump, cmd, timeout=3600)

    raw = ANSI_RE.sub("", out + err)

    # Успех: прошивка прошла (даже если exit != 0)
    # Признаки успеха:
    # - "Download Firmware Success"
    # - Или прошивка прошла до большого процента (например, > 50%)
    firmware_success = "Download Firmware Success" in raw
    download_progress = bool(re.search(r"Download Image\.\.\. \(([5-9][0-9]|100)%\)", raw))

    success = firmware_success or download_progress

    logger.info(f"  UF exit={code} success={success}")
    diagnostics = ""
    if not success:
        ld_after = run_upgrade_tool_ld(jump, tool_path, sudo_password=sudo_password)
        ld_raw = ANSI_RE.sub("", ld_after.stdout + ld_after.stderr)
        diagnostics = _build_uf_failure_diagnostics(
            img_path=img_path,
            image_info=image_info,
            uf_exit_code=code,
            uf_output=raw,
            ld_after=ld_raw,
        )
        logger.error("  UF failure diagnostics:\n%s", diagnostics)
    logger.info(f"  UF вывод: {raw[:600]}")
    return UpgradeResult(
        exit_code=code,
        stdout=out,
        stderr=err,
        success=success,
        diagnostics=diagnostics,
    )


def run_upgrade_tool_wl(
    jump,
    tool_path: str,
    address: str,
    img_path: str,
    sudo_password: str | None = None,
) -> UpgradeResult:
    cmd = _tool_cmd_args(tool_path, "wl", (address, img_path), sudo_password=sudo_password)
    logger.info(f"  upgrade_tool wl: address={address} image={img_path}")
    image_info = inspect_remote_image(jump, img_path)
    logger.info("  WL image preflight:\n%s", image_info)
    code, out, err = run_on_jump(jump, cmd, timeout=3600)

    raw = ANSI_RE.sub("", out + err)
    low = raw.lower()
    failed = _is_fatal(raw) or "invalid" in low or "failed" in low or "error" in low
    success = code == 0 and not failed

    logger.info(f"  WL exit={code} success={success}")
    diagnostics = ""
    if not success:
        ld_after = run_upgrade_tool_ld(jump, tool_path, sudo_password=sudo_password)
        ld_raw = ANSI_RE.sub("", ld_after.stdout + ld_after.stderr)
        diagnostics = _build_write_failure_diagnostics(
            operation=f"wl {address}",
            img_path=img_path,
            image_info=image_info,
            exit_code=code,
            output=raw,
            ld_after=ld_raw,
        )
        logger.error("  WL failure diagnostics:\n%s", diagnostics)
    logger.info(f"  WL output: {raw[:600]}")
    return UpgradeResult(
        exit_code=code,
        stdout=out,
        stderr=err,
        success=success,
        diagnostics=diagnostics,
    )


def _is_fatal(raw: str) -> bool:
    """Проверяет наличие фатальных ошибок в выводе upgrade_tool."""
    low = raw.lower()
    return any(p in low for p in _FATAL_PATTERNS)


def inspect_remote_image(jump, img_path: str) -> str:
    cmd = (
        f"if [ -f {q(img_path)} ]; then "
        f"echo path={q(img_path)}; "
        f"stat -c 'size=%s bytes mode=%A owner=%U:%G mtime=%y' {q(img_path)}; "
        f"(file -b {q(img_path)} 2>/dev/null || true); "
        f"(sha256sum {q(img_path)} 2>/dev/null || true); "
        f"(xxd -l 64 -g 1 {q(img_path)} 2>/dev/null || od -An -tx1 -N64 {q(img_path)} 2>/dev/null || true); "
        f"else echo missing={q(img_path)}; fi"
    )
    code, out, err = run_on_jump(jump, cmd, timeout=30)
    return f"command: {cmd}\nexit code: {code}\nstdout:\n{out}\nstderr:\n{err}"


def _build_uf_failure_diagnostics(
    *,
    img_path: str,
    image_info: str,
    uf_exit_code: int,
    uf_output: str,
    ld_after: str,
) -> str:
    notes = []
    low = uf_output.lower()
    if "invalid tag of firmware" in low:
        notes.append(
            "upgrade_tool rejected the image header: invalid tag of firmware. "
            "Most likely the file is not a UF-compatible full firmware image, "
            "or the extracted/uploaded image is corrupted/wrong."
        )
    if "loader" in ld_after.lower():
        notes.append("Device is still detected in Loader mode after failed UF.")
    if not notes:
        notes.append("upgrade_tool UF failed; inspect UF output and image preflight below.")

    return (
        f"image: {img_path}\n"
        f"UF exit code: {uf_exit_code}\n"
        f"diagnosis:\n- " + "\n- ".join(notes) + "\n\n"
        f"image preflight:\n{image_info}\n\n"
        f"UF output:\n{uf_output}\n\n"
        f"LD after failed UF:\n{ld_after}"
    )


def _build_write_failure_diagnostics(
    *,
    operation: str,
    img_path: str,
    image_info: str,
    exit_code: int,
    output: str,
    ld_after: str,
) -> str:
    notes = [f"upgrade_tool {operation} failed; inspect output and image preflight below."]
    if "loader" in ld_after.lower():
        notes.append("Device is still detected in Loader mode after failed write.")

    return (
        f"operation: {operation}\n"
        f"image: {img_path}\n"
        f"exit code: {exit_code}\n"
        f"diagnosis:\n- " + "\n- ".join(notes) + "\n\n"
        f"image preflight:\n{image_info}\n\n"
        f"output:\n{output}\n\n"
        f"LD after failed write:\n{ld_after}"
    )


def run_update_util(jump, host: str, sudo_password: str | None = None) -> UpgradeResult:
    start_cmd = "nohup sh -lc 'update_util update' >/tmp/update_util.log 2>&1 &"

    if sudo_password:
        ssh_cmd = (
            f"echo {q(sudo_password)} | sudo -S ssh "
            f"{ssh_options(connect_timeout=5)} "
            f"root@{q(host)} {q(start_cmd)}"
        )
    else:
        ssh_cmd = ssh_command(
            user="root",
            host=host,
            remote_command=start_cmd,
            connect_timeout=5,
        )

    logger.info("  update_util: start")
    code, out, err = run_on_jump(jump, ssh_cmd, timeout=30)
    logger.info("  update_util: start command sent")

    return UpgradeResult(
        exit_code=code,
        stdout=out,
        stderr=err,
        success=(code == 0),
    )

def scp_to_target(jump, source_path: str, host: str, remote_path: str) -> dict:
    cmd = scp_to_target_command(
        source_path=source_path,
        user="root",
        host=host,
        remote_path=remote_path,
        connect_timeout=20,
    )
    code, out, err = run_on_jump(jump, cmd, timeout=60)
    return {
        "success": code == 0,
        "exit_code": code,
        "output": (out + err).strip(),
    }

