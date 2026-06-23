from dataclasses import dataclass

import allure

from utils.ssh_command import ssh_command


@dataclass(frozen=True)
class CommandResult:
    host: str
    command: str
    exit_code: int
    stdout: str
    stderr: str

    @property
    def raw(self) -> str:
        return (self.stdout or "") + (self.stderr or "")

    def format(self) -> str:
        return (
            f"host: {self.host}\n"
            f"command: {self.command}\n"
            f"exit code: {self.exit_code}\n\n"
            f"stdout:\n{self.stdout or ''}\n\n"
            f"stderr:\n{self.stderr or ''}"
        )


def run_target_command(jump, host: str, command: str, timeout: int = 20) -> CommandResult:
    code, out, err = jump.run(
        ssh_command(user="root", host=host, remote_command=command, connect_timeout=5),
        timeout=timeout,
    )
    return CommandResult(
        host=host,
        command=command,
        exit_code=code,
        stdout=out,
        stderr=err,
    )


def attach_command_result(result: CommandResult, name: str) -> None:
    allure.attach(
        result.format(),
        name=name,
        attachment_type=allure.attachment_type.TEXT,
    )
