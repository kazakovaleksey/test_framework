import hashlib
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


def local_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_first(jump, root: str, pattern: str) -> str | None:
    code, out, _ = run_on_jump(
        jump,
        f"find {q(root)} -type f -name {q(pattern)} | head -1",
        timeout=20,
    )
    return out.strip() or None


def _run_step(jump, diagnostics: dict, name: str, command: str, timeout: int) -> tuple[int, str, str]:
    started = time.monotonic()
    code, out, err = run_on_jump(jump, command, timeout=timeout)
    diagnostics.setdefault("steps", []).append(
        {
            "name": name,
            "command": command,
            "exit_code": code,
            "elapsed_sec": round(time.monotonic() - started, 3),
            "stdout": out,
            "stderr": err,
        }
    )
    return code, out, err


def ensure_remote_zip_by_sha(
    jump,
    local_path: Path,
    remote_dir: str,
    sha256: str,
    diagnostics: dict,
) -> str:
    if not local_path.exists():
        raise FileNotFoundError(f"Firmware file not found: {local_path.resolve()}")

    code, _, err = _run_step(
        jump,
        diagnostics,
        "mkdir cache dir",
        f"mkdir -p {q(remote_dir)}",
        timeout=10,
    )
    if code != 0:
        raise RuntimeError(f"Cannot create remote cache dir {remote_dir}: {err}")

    remote_path = f"{remote_dir.rstrip('/')}/{local_path.name}"
    remote_sha_path = f"{remote_path}.sha256"
    local_size = local_path.stat().st_size

    code, out, _ = _run_step(
        jump,
        diagnostics,
        "remote zip stat",
        (
            f"if [ -f {q(remote_path)} ]; then "
            f"stat -c %s {q(remote_path)}; "
            f"else echo missing; fi"
        ),
        timeout=10,
    )
    remote_size = int(out.strip()) if out.strip().isdigit() else None

    code, out, _ = _run_step(
        jump,
        diagnostics,
        "remote zip sha marker",
        f"cat {q(remote_sha_path)} 2>/dev/null || true",
        timeout=10,
    )
    remote_sha = out.strip() or None

    diagnostics["remote_zip"] = {
        "path": remote_path,
        "sha_marker": remote_sha_path,
        "size": remote_size,
        "sha256": remote_sha,
    }

    if remote_size == local_size and remote_sha == sha256:
        diagnostics["zip_cache"] = "hit"
        logger.info("Remote ZIP cache hit: %s size=%s sha=%s", remote_path, remote_size, sha256)
        return remote_path

    diagnostics["zip_cache"] = "miss"
    logger.info(
        "Remote ZIP cache miss: %s local_size=%s remote_size=%s local_sha=%s remote_sha=%s",
        remote_path,
        local_size,
        remote_size,
        sha256,
        remote_sha,
    )
    upload_firmware(jump, str(local_path), remote_path)
    _run_step(
        jump,
        diagnostics,
        "write remote zip sha marker",
        f"printf '%s\\n' {q(sha256)} > {q(remote_sha_path)}",
        timeout=10,
    )
    diagnostics["remote_zip"]["size"] = local_size
    diagnostics["remote_zip"]["sha256"] = sha256
    return remote_path


def _find_extracted_img(jump, work_dir: str) -> str | None:
    img_path = find_first(jump, work_dir, "rootfs.update.img")
    if not img_path:
        img_path = find_first(jump, work_dir, "*.img")
    if img_path and "appdata" in img_path.lower():
        return None
    return img_path


def extract_firmware(
    jump,
    zip_path: str,
    img_name: str,
    base_tmp_dir: str,
    target_name: str,
) -> ExtractResult:
    diagnostics: dict = {
        "target": target_name,
        "requested_zip": zip_path,
        "img_name": img_name,
        "steps": [],
    }
    try:
        local_zip = resolve_firmware_zip(zip_path, target_name)
        if not local_zip.exists():
            raise FileNotFoundError(f"Firmware file not found: {local_zip.resolve()}")

        local_size = local_zip.stat().st_size
        local_hash = local_sha256(local_zip)
        hash_short = local_hash[:12]
        cache_dir = f"{base_tmp_dir.rstrip('/')}/cache"
        work_dir = f"{base_tmp_dir.rstrip('/')}/extracted/{target_name}/{hash_short}"

        diagnostics["local_zip"] = {
            "path": str(local_zip),
            "size": local_size,
            "sha256": local_hash,
        }
        diagnostics["work_dir"] = work_dir

        remote_zip = ensure_remote_zip_by_sha(
            jump,
            local_zip,
            cache_dir,
            local_hash,
            diagnostics,
        )

        _run_step(
            jump,
            diagnostics,
            "mkdir extracted dir",
            f"mkdir -p {q(work_dir)}",
            timeout=10,
        )

        existing_img = _find_extracted_img(jump, work_dir)
        if existing_img:
            diagnostics["extract_cache"] = "hit"
            diagnostics["img_path"] = existing_img
            logger.info("Extracted firmware cache hit: %s", existing_img)
            return ExtractResult(True, existing_img, work_dir, diagnostics=diagnostics)

        diagnostics["extract_cache"] = "miss"
        _run_step(
            jump,
            diagnostics,
            "clean extracted dir",
            f"find {q(work_dir)} -mindepth 1 -maxdepth 1 -exec rm -rf -- {{}} +",
            timeout=60,
        )

        logger.info("  unzip -> %s", work_dir)
        code, out, err = _run_step(
            jump,
            diagnostics,
            "unzip tar.zst",
            f"unzip -o {q(remote_zip)} '*.tar.zst' -d {q(work_dir)}",
            timeout=180,
        )
        if code != 0:
            raise RuntimeError(f"unzip: {err or out}")

        tar_zst = find_first(jump, work_dir, "*.tar.zst")
        diagnostics["tar_zst"] = tar_zst
        if not tar_zst:
            return ExtractResult(False, None, work_dir, ".tar.zst not found", diagnostics)

        if img_name.lower() not in tar_zst.lower():
            return ExtractResult(
                False,
                None,
                work_dir,
                f"'{img_name}' not found in archive name: {tar_zst}",
                diagnostics,
            )

        tar_path = tar_zst.replace(".tar.zst", ".tar")
        diagnostics["tar_path"] = tar_path
        logger.info("  zstd: %s", tar_zst)
        code, out, err = _run_step(
            jump,
            diagnostics,
            "zstd decompress",
            f"zstd -dc {q(tar_zst)} > {q(tar_path)}",
            timeout=300,
        )
        if code != 0:
            raise RuntimeError(f"zstd: {err or out}")

        logger.info("  tar -xf -> %s", work_dir)
        code, out, err = _run_step(
            jump,
            diagnostics,
            "tar extract",
            f"tar -xf {q(tar_path)} -C {q(work_dir)}",
            timeout=300,
        )
        if code != 0:
            raise RuntimeError(f"tar: {err or out}")

        _run_step(
            jump,
            diagnostics,
            "cleanup intermediate archives",
            f"rm -f {q(tar_path)} {q(tar_zst)}",
            timeout=10,
        )

        img_path = _find_extracted_img(jump, work_dir)
        diagnostics["img_path"] = img_path
        if not img_path:
            return ExtractResult(False, None, work_dir, "*.img not found", diagnostics)

        logger.info("  img: %s", img_path)
        return ExtractResult(True, img_path, work_dir, diagnostics=diagnostics)

    except Exception as exc:
        diagnostics["error"] = str(exc)
        return ExtractResult(False, None, diagnostics.get("work_dir", ""), str(exc), diagnostics)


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

    logger.info("Upload OK: %s, size=%s bytes", remote_path, remote_size)
