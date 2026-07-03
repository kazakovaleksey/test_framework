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


@dataclass(frozen=True)
class NvmeMultiflowCase:
    rw: str
    bs: str
    numjobs: int
    iodepth: int
    runtime_sec: int
    ioengine: str
    prep_filename: str
    prep_size_mb: int
    expected_bw: str

    @property
    def id(self) -> str:
        return f"{self.rw}-{self.bs}-{self.numjobs}j-d{self.iodepth}-{self.runtime_sec}s"

    def as_param_tuple(self) -> tuple[str, str, int, int, int, str, str, int, str]:
        return (
            self.rw,
            self.bs,
            self.numjobs,
            self.iodepth,
            self.runtime_sec,
            self.ioengine,
            self.prep_filename,
            self.prep_size_mb,
            self.expected_bw,
        )
