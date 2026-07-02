from dataclasses import dataclass, field


@dataclass(slots=True)
class PowerEvent:
    time: str
    elapsed_sec: float
    action: str
    details: str = ""


@dataclass(frozen=True)
class AkipConfig:
    port: str = "/dev/ttyUSB0"
    baudrate: int = 115200
    timeout_sec: float = 1.0
    write_timeout_sec: float = 1.0
    terminator: str = "\n"
    startup_delay_sec: float = 0.2
    channel: int | None = None
    numeric_output: bool = False
    current_query: str = "MEAS:CURR?"


@dataclass(slots=True)
class DevicePingResult:
    name: str
    host: str
    success: bool
    stdout: str
    stderr: str
    exit_code: int
    command: str = ""
    jump_ifname: str | None = None
    jump_iface_ip: str | None = None
    jump_port: str | None = None
    attempts: int = 1
    started_at: str = ""
    finished_at: str = ""
    elapsed_sec: float = 0.0


@dataclass(slots=True)
class PowerCycleResult:
    index: int
    success: bool
    errors: list[str] = field(default_factory=list)
    devices: list[DevicePingResult] = field(default_factory=list)
    elapsed_sec: float = 0.0
    started_at: str = ""
    finished_at: str = ""
    events: list[PowerEvent] = field(default_factory=list)


@dataclass(slots=True)
class PowerRebootResult:
    success: bool
    cycles: list[PowerCycleResult]
    akip_idn: str
    akip_port: str
    elapsed_sec: float
    started_at: str = ""
    finished_at: str = ""


@dataclass(slots=True)
class PowerVoltageCheckResult:
    success: bool
    test_voltage: float
    nominal_voltage: float
    test_cycle: PowerCycleResult
    restore_cycle: PowerCycleResult
    akip_idn: str
    akip_port: str
    elapsed_sec: float
    started_at: str = ""
    finished_at: str = ""


@dataclass(frozen=True)
class VoltageScenario:
    voltage: float
    label: str
    config_overrides: dict | None = None

    def __str__(self) -> str:
        return self.label
