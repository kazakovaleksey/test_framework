import os
import time
from pathlib import Path

from utils.firmware.models import ExtractResult
from utils.firmware.ssh import q
from utils.firmware.upgrade_tool import run_on_jump
from utils.logger import logger


def resolve_firmware_zip(zip_path: str, target_name: str | None = None) -> Path:
    env_key = f"FIRMWARE_ZIP_{target_name.upper()}" if target_name else ""
    override = os.environ.get(env_key) if env_key else None
    override = override or os.environ.get("FIRMWARE_ZIP")
    return Path(override or zip_path)


def create_remote_workdir(jump, base_dir: str, target_name: str) -> str:
    work_dir = f"{base_dir}/fw_{target_name}_{int(time.time())}"
    code, out, err = run_on_jump(jump, f"mkdir -p {q(work_dir)}", timeout=10)
    if code != 0:
        raise RuntimeError(f"mkdir failed: {err or out}")
    return work_dir


def ensure_remote_file_by_size(jump, local_path: Path, remote_dir: str) -> str:
    if not local_path.exists():
        raise FileNotFoundError(f"Firmware file not found: {local_path.resolve()}")

    code, _, err = run_on_jump(jump, f"mkdir -p {q(remote_dir)}", timeout=10)
    if code != 0:
        raise RuntimeError(f"Cannot create remote cache dir {remote_dir}: {err}")

    remote_path = f"{remote_dir.rstrip('/')}/{local_path.name}"
    local_size = local_path.stat().st_size
    code, out, _ = run_on_jump(
        jump,
        f"stat -c %s {q(remote_path)} 2>/dev/null || true",
        timeout=10,
    )
    remote_size = int(out.strip()) if out.strip().isdigit() else None

    if remote_size == local_size:
        logger.info(f"Remote file cache hit: {remote_path} ({remote_size} bytes)")
        return remote_path

    logger.info(
        f"Remote file cache miss: {remote_path} "
        f"(local={local_size}, remote={remote_size})"
    )
    upload_firmware(jump, str(local_path), remote_path)
    return remote_path


def find_first(jump, root: str, pattern: str) -> str | None:
    code, out, _ = run_on_jump(
        jump,
        f"find {q(root)} -type f -name {q(pattern)} | head -1",
        timeout=20,
    )
    return out.strip() or None


def extract_firmware(
    jump,
    zip_path: str,
    img_name: str,
    base_tmp_dir: str,
    target_name: str,
) -> ExtractResult:
    try:
        local_zip = resolve_firmware_zip(zip_path, target_name)
        work_dir = create_remote_workdir(jump, base_tmp_dir, target_name)
        cache_dir = f"{base_tmp_dir.rstrip('/')}/cache"
        remote_zip = ensure_remote_file_by_size(jump, local_zip, cache_dir)

        logger.info(f"  unzip -> {work_dir}")
        code, out, err = run_on_jump(
            jump,
            f"unzip -o {q(remote_zip)} '*.tar.zst' -d {q(work_dir)}",
            timeout=180,
        )
        if code != 0:
            raise RuntimeError(f"unzip: {err or out}")

        tar_zst = find_first(jump, work_dir, "*.tar.zst")
        if not tar_zst:
            return ExtractResult(False, None, work_dir, ".tar.zst not found")

        if img_name.lower() not in tar_zst.lower():
            return ExtractResult(
                False,
                None,
                work_dir,
                f"'{img_name}' not found in archive name: {tar_zst}",
            )

        tar_path = tar_zst.replace(".tar.zst", ".tar")
        logger.info(f"  zstd: {tar_zst}")
        code, out, err = run_on_jump(
            jump,
            f"zstd -dc {q(tar_zst)} > {q(tar_path)}",
            timeout=300,
        )
        if code != 0:
            raise RuntimeError(f"zstd: {err or out}")

        logger.info(f"  tar -xf -> {work_dir}")
        code, out, err = run_on_jump(
            jump,
            f"tar -xf {q(tar_path)} -C {q(work_dir)}",
            timeout=300,
        )
        if code != 0:
            raise RuntimeError(f"tar: {err or out}")

        run_on_jump(
            jump,
            f"rm -f {q(tar_path)} {q(tar_zst)}",
            timeout=10,
        )

        img_path = find_first(jump, work_dir, "rootfs.update.img")
        if not img_path:
            img_path = find_first(jump, work_dir, "*.img")
        if not img_path:
            return ExtractResult(False, None, work_dir, "*.img not found")
        if "appdata" in img_path.lower():
            return ExtractResult(False, None, work_dir, "Only appdata.img found")

        logger.info(f"  img: {img_path}")
        return ExtractResult(True, img_path, work_dir)

    except Exception as exc:
        return ExtractResult(False, None, "", str(exc))


def upload_firmware(jump, local_path: str, remote_path: str) -> None:
    local_size = Path(local_path).stat().st_size
    start = time.monotonic()
    last = {"pct": -1, "t": 0.0}

    def _progress(transferred: int, total: int) -> None:
        if total <= 0:
            return
        pct = int(transferred * 100 / total)
        now = time.monotonic()
        if pct != last["pct"] and (
            pct % 10 == 0
            or transferred == total
            or now - last["t"] >= 10
        ):
            speed = transferred / max(now - start, 0.001) / 1e6
            eta = (total - transferred) / max(speed * 1e6, 1)
            logger.info(
                f"  Upload: {pct}% ({transferred / 1e6:.1f} MB) "
                f"{speed:.2f} MB/s ETA {eta:.0f}s"
            )
            last["pct"] = pct
            last["t"] = now

    with jump._client.open_sftp() as sftp:
        sftp.get_channel().settimeout(60)
        sftp.put(local_path, remote_path, callback=_progress)
        remote_size = sftp.stat(remote_path).st_size

    if remote_size != local_size:
        raise RuntimeError(f"Upload size mismatch: local={local_size}, remote={remote_size}")

    logger.info(f"Upload OK: {remote_path}, size={remote_size} bytes")
