import paramiko
import time
from paramiko.ssh_exception import SSHException

from utils.logger import logger
from utils.ssh_command import q, ssh_command, ssh_options
from utils.ssh_auth import connect_kwargs_from_cfg

class SSHClient:
    def __init__(
            self,
            *,
            host: str,
            port: int = 22,
            user: str,
            auth_cfg: dict | None = None,
            timeout: int = 30,
            client: paramiko.SSHClient | None = None,
            label: str | None = None,
    ):
        self._host = host
        self._port = port
        self._user = user
        self._label = label or "host"
        if client is not None:
            self._client = client
        else:
            self._client = paramiko.SSHClient()
            self._client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            connect_kw: dict = {
                "hostname": host,
                "port": port,
                "username": user,
                "timeout": timeout,
                **connect_kwargs_from_cfg(auth_cfg or {}),
            }
            self._client.connect(**connect_kw)

    @property
    def endpoint(self) -> str:
        return f"{self._user}@{self._host}:{self._port}"

    def run(self, command: str, timeout: int = 60) -> tuple[int, str, str]:
        started = time.monotonic()
        logger.info(f"[{self._label} {self.endpoint}] $ {command}")
        logger.debug(f"[{self._label} {self.endpoint}] timeout={timeout}s")
        _, stdout, stderr = self._client.exec_command(command, timeout=timeout)
        exit_code = stdout.channel.recv_exit_status()
        out = stdout.read().decode('utf-8', errors='replace')
        err = stderr.read().decode('utf-8', errors='replace')
        elapsed = time.monotonic() - started

        logger.info(
            f"[{self._label} {self.endpoint}] exit={exit_code} "
            f"elapsed={elapsed:.2f}s stdout_len={len(out)} stderr_len={len(err)}"
        )
        if out:
            logger.debug(f"[{self._label} {self.endpoint}] stdout:\n{out.rstrip()}")
        if err:
            logger.debug(f"[{self._label} {self.endpoint}] stderr:\n{err.rstrip()}")
        return exit_code, out, err

    def put_file(self, local_path: str, remote_path: str) -> tuple[bool, str]:
        """
        Копирует локальный файл на удалённый хост через SFTP.

        Args:
            local_path: Путь к файлу НА RUNNER (локально)
            remote_path: Путь НА УДАЛЁННОМ ХОСТЕ

        Returns:
            (success, error_message)
        """
        try:
            sftp = self._client.open_sftp()
            sftp.put(local_path, remote_path)
            sftp.close()
            logger.info(f"[{self._label} {self.endpoint}] put_file: {local_path} → {remote_path}")
            return True, ""
        except Exception as e:
            error = str(e)
            logger.error(f"[{self._label} {self.endpoint}] put_file error: {error}")
            return False, error

    def get_file(self, remote_path: str, local_path: str) -> tuple[bool, str]:
        """
        Копирует файл из удалённого хоста на runner через SFTP.

        Args:
            remote_path: Путь НА УДАЛЁННОМ ХОСТЕ
            local_path: Путь к файлу НА RUNNER (локально)

        Returns:
            (success, error_message)
        """
        try:
            sftp = self._client.open_sftp()
            sftp.get(remote_path, local_path)
            sftp.close()
            logger.info(f"[{self._label} {self.endpoint}] get_file: {remote_path} → {local_path}")
            return True, ""
        except Exception as e:
            error = str(e)
            logger.error(f"[{self._label} {self.endpoint}] get_file error: {error}")
            return False, error

    def open_target(
            self,
            *,
            host: str,
            port: int = 22,
            user: str,
            auth_cfg: dict,
            timeout: int = 30,
    ) -> "SSHClient":
        """TCP-туннель jump → target и paramiko-сессия на таргет."""
        transport = self._client.get_transport()
        if transport is None or not transport.is_active():
            raise SSHException(f"Jump transport недоступен ({self.endpoint})")

        logger.info(
            f"Туннель: jump ({self.endpoint}) → target ({user}@{host}:{port})"
        )
        channel = transport.open_channel(
            "direct-tcpip",
            (host, port),
            (self._host, self._port),
            timeout=timeout,
        )
        target = paramiko.SSHClient()
        target.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        connect_kw: dict = {
            "hostname": host,
            "username": user,
            "sock": channel,
            "timeout": timeout,
            **connect_kwargs_from_cfg(auth_cfg),
        }
        target.connect(**connect_kw)
        return SSHClient(
            host=host,
            port=port,
            user=user,
            auth_cfg=auth_cfg,
            client=target,
            label="target",
        )

    def run_on_target_via_shell(
            self,
            command: str,
            *,
            host: str,
            port: int,
            user: str,
            auth_cfg: dict,
            timeout: int = 60,
    ) -> tuple[int, str, str]:
        """
        Выполнить команду на таргете через ssh с jump-хоста.
        Без sshpass: ключи jump→target или интерактив не используется.
        """
        target_ep = f"{user}@{host}:{port}"
        logger.info(f"[jump shell → {target_ep}] $ {command}")

        pass_val = auth_cfg.get("pass") if "pass" in auth_cfg else None
        base_ssh_cmd = ssh_command(
            user=user,
            host=host,
            port=port,
            remote_command=command,
            connect_timeout=timeout,
        )
        if pass_val:
            ssh_cmd = (
                f"sshpass -p {q(pass_val)} ssh "
                f"{ssh_options(connect_timeout=timeout)} "
                f"-p {int(port)} "
                f"{q(f'{user}@{host}')} {q(command)}"
            )
        else:
            ssh_cmd = base_ssh_cmd

        return self.run(ssh_cmd, timeout=timeout + 10)

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
