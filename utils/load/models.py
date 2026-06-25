from dataclasses import dataclass


@dataclass(frozen=True)
class CpuLoadCase:
    workers: int
    timeout_sec: int

    @property
    def id(self) -> str:
        return f"w{self.workers}_t{self.timeout_sec}"

    def as_param_tuple(self) -> tuple[int, int]:
        return self.workers, self.timeout_sec


@dataclass(frozen=True)
class MemtesterBasicCase:
    size_mb: int

    @property
    def id(self) -> str:
        return f"{self.size_mb}MB"


@dataclass(frozen=True)
class MemtesterPercentCase:
    percent: int
    passes: int

    @property
    def id(self) -> str:
        return f"{self.percent}pct_x{self.passes}"

    def as_param_tuple(self) -> tuple[int, int]:
        return self.percent, self.passes
