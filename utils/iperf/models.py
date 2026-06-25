from dataclasses import dataclass

import pytest


@dataclass(slots=True)
class IperfServerHandle:
    host: str
    user: str
    pid_file: str
    log_file: str
    started: bool
    error: str | None = None

    def require_started(self) -> None:
        if not self.started:
            pytest.fail(self.error or f"iperf3 server was not started on {self.host}")
