import shlex


TEST_SSH_OPTIONS = {
    "StrictHostKeyChecking": "no",
    "UserKnownHostsFile": "/dev/null",
}


def q(value: object) -> str:
    return shlex.quote(str(value))


def ssh_options(*, connect_timeout: int | None = None, batch_mode: bool = False) -> str:
    options = dict(TEST_SSH_OPTIONS)
    if connect_timeout is not None:
        options["ConnectTimeout"] = str(connect_timeout)
    if batch_mode:
        options["BatchMode"] = "yes"
    return " ".join(f"-o {key}={q(value)}" for key, value in options.items())


def ssh_target(user: str, host: str, port: int | None = None) -> str:
    target = f"{user}@{host}"
    if port is None or port == 22:
        return q(target)
    return f"-p {int(port)} {q(target)}"


def ssh_command(
    *,
    user: str,
    host: str,
    remote_command: str,
    port: int | None = None,
    connect_timeout: int | None = None,
    batch_mode: bool = False,
) -> str:
    return (
        f"ssh {ssh_options(connect_timeout=connect_timeout, batch_mode=batch_mode)} "
        f"{ssh_target(user, host, port)} {q(remote_command)}"
    )


def scp_to_target_command(
    *,
    source_path: str,
    user: str,
    host: str,
    remote_path: str,
    connect_timeout: int | None = None,
    batch_mode: bool = True,
) -> str:
    return (
        f"scp {ssh_options(connect_timeout=connect_timeout, batch_mode=batch_mode)} "
        f"{q(source_path)} {q(f'{user}@{host}:{remote_path}')}"
    )
