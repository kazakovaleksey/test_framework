import pytest
from paramiko.ssh_exception import SSHException

from utils.config_loader import RESERVED_SSH_KEYS
from utils.logger import logger


class TargetSSH:
    """SSH на таргет: paramiko-туннель через jump, при ошибке — ssh с jump."""

    def __init__(self, jump, target_name: str, target_cfg: dict):
        self._jump = jump
        self._name = target_name
        self._t = target_cfg
        self._client = None
        self._via_jump_shell = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def jump_endpoint(self) -> str:
        return self._jump.endpoint

    @property
    def route(self) -> str:
        mode = "shell" if self._via_jump_shell else "tunnel"
        return f"jump → {self.name} ({mode})"

    @property
    def target_endpoint(self) -> str:
        port = self._t.get("port", 22)
        return f"{self._t['user']}@{self._t['host']}:{port}"

    def _connect_direct(self):
        self._client = self._jump.open_target(
            host=self._t["host"],
            port=self._t.get("port", 22),
            user=self._t["user"],
            auth_cfg=self._t,
        )

    def _ensure_connected(self):
        if self._via_jump_shell or self._client is not None:
            return
        try:
            self._connect_direct()
            logger.info(
                f"Таргет {self.name}: прямой paramiko-туннель ({self.target_endpoint})"
            )
        except (SSHException, OSError) as exc:
            logger.warning(
                f"Таргет {self.name}: paramiko не подключился ({exc!r}), "
                f"используем ssh с jump"
            )
            self._via_jump_shell = True

    def run(self, command: str, timeout: int = 60) -> tuple[int, str, str]:
        logger.info(
            f"Маршрут: runner → jump ({self.jump_endpoint}) "
            f"→ target {self.name} ({self.target_endpoint})"
        )
        self._ensure_connected()
        if self._via_jump_shell:
            return self._jump.run_on_target_via_shell(
                command,
                host=self._t["host"],
                port=self._t.get("port", 22),
                user=self._t["user"],
                auth_cfg=self._t,
                timeout=timeout,
            )
        return self._client.run(command, timeout=timeout)

    def close(self):
        if self._client is not None:
            self._client.close()
            self._client = None


@pytest.fixture(scope="session")
def ssh_factory(jump, config):
    targets = {
        k: v for k, v in config["ssh"].items() if k not in RESERVED_SSH_KEYS
    }
    _cache: dict[str, TargetSSH] = {}

    def _get(name: str) -> TargetSSH:
        if name not in targets:
            pytest.fail(
                f"Таргет '{name}' не найден в config/host.yaml "
                f"(доступны: {list(targets)})"
            )
        if name not in _cache:
            _cache[name] = TargetSSH(jump, name, targets[name])
        return _cache[name]

    yield _get

    for proxy in _cache.values():
        proxy.close()


@pytest.fixture
def target_ssh(ssh_factory, interface) -> TargetSSH:
    proxy = ssh_factory(interface.target)
    logger.info(
        f"Кейс: таргет '{interface.target}' — "
        f"jump ({proxy.jump_endpoint}) → {proxy.target_endpoint}"
    )
    return proxy
