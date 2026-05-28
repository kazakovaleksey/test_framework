import subprocess
from dataclasses import dataclass


@dataclass
class PingResult:

    success: bool
    stdout: str
    stderr: str
    returncode: int


def ping(host, count=4):

    command = [
        "ping",
        "-c",
        str(count),
        host
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )

    return PingResult(
        success=result.returncode == 0,
        stdout=result.stdout,
        stderr=result.stderr,
        returncode=result.returncode
    )