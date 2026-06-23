from dataclasses import dataclass

from utils.connectivity.command import CommandResult
from utils.ssh_command import q


@dataclass(frozen=True)
class PingTarget:
    jump_iface_name: str
    jump_ifname: str
    target_name: str
    host: str


def resolve_ping_target(config: dict, jump_iface_name: str, target_name: str, host: str) -> PingTarget:
    interfaces = config.get("ssh", {}).get("jump", {}).get("interfaces", [])
    jump_iface = next(
        (
            item
            for item in interfaces
            if isinstance(item, dict) and item.get("name") == jump_iface_name
        ),
        None,
    )
    if jump_iface is None:
        known = [
            item.get("name")
            for item in interfaces
            if isinstance(item, dict) and item.get("name")
        ]
        raise ValueError(f"Jump interface '{jump_iface_name}' is not configured. Known interfaces: {known}")

    return PingTarget(
        jump_iface_name=jump_iface_name,
        jump_ifname=jump_iface["name"],
        target_name=target_name,
        host=host,
    )


def run_ping_from_jump(jump, target: PingTarget, count: int = 10, timeout: int = 60) -> CommandResult:
    command = f"ping -I {q(target.jump_ifname)} -c {int(count)} {q(target.host)}"
    code, out, err = jump.run(command, timeout=timeout)
    return CommandResult(
        host=jump.endpoint,
        command=command,
        exit_code=code,
        stdout=out,
        stderr=err,
    )


def validate_ping_success(target: PingTarget, result: CommandResult) -> list[str]:
    if result.exit_code == 0:
        return []
    return [
        f"[{target.jump_iface_name} -> {target.target_name}] ping failed for {target.host}",
        result.format(),
    ]
