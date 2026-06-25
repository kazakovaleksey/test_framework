from dataclasses import dataclass


@dataclass(frozen=True)
class NvmeWriteCase:
    block: str
    count: int
    expected_speed: str
    repeat: int
    data_pattern: str = "zero"

    @property
    def id(self) -> str:
        return f"{self.block}-{self.count}-{self.expected_speed}-{self.repeat}-{self.data_pattern}"

    def as_param_tuple(self) -> tuple[str, int, str, int, str]:
        return (
            self.block,
            self.count,
            self.expected_speed,
            self.repeat,
            self.data_pattern,
        )
