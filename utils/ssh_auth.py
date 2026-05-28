"""Параметры аутентификации paramiko из секции host.yaml."""

from __future__ import annotations

import os
from typing import Any


def connect_kwargs_from_cfg(cfg: dict) -> dict[str, Any]:
    """
    pass: в yaml (в т.ч. пустой) → password-auth, даже с паролем "".
    key_file → вход по ключу.
    иначе → ключи агента / ~/.ssh.
    """
    if cfg.get("key_file"):
        return {
            "key_filename": os.path.expanduser(str(cfg["key_file"])),
            "look_for_keys": False,
            "allow_agent": False,
        }
    if "pass" in cfg:
        pw = cfg["pass"]
        return {
            "password": "" if pw is None else str(pw),
            "look_for_keys": False,
            "allow_agent": False,
        }
    return {"look_for_keys": True, "allow_agent": True}
