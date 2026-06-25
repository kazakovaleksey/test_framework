from dataclasses import dataclass


@dataclass(slots=True)
class ToolCheckResult:
    available: bool
    tool_path: str
    cloned:    bool
    error:     str | None = None


@dataclass(slots=True)
class ExtractResult:
    success:  bool
    img_path: str | None
    work_dir: str
    error:    str | None = None
    diagnostics: dict | None = None


@dataclass(slots=True)
class UpgradeResult:
    exit_code: int
    stdout:    str
    stderr:    str
    success:   bool
    diagnostics: str = ""


@dataclass(slots=True)
class HostUpResult:
    up:          bool
    elapsed_sec: float
    error:       str | None = None


@dataclass(slots=True)
class HostDownResult:
    down:        bool
    elapsed_sec: float
    error:       str | None = None


@dataclass(slots=True)
class UnameResult:
    raw:            str
    kernel_version: str | None
    error:          str | None = None


@dataclass(slots=True)
class ZipCheckResult:
    valid:    bool
    img_found: bool
    members:  list[str]
    error:    str | None = None


@dataclass(slots=True)
class UpdateUtilResult:
    exit_code: int
    stdout:    str
    stderr:    str
    success:   bool


@dataclass(slots=True)
class TestLayerStatus:
    installed: bool
    uuid: str | None
    error: str | None = None
    check_command: str = "cat /etc/os-build-uuid"
    check_exit_code: int | None = None
    check_stdout: str = ""
    check_stderr: str = ""
