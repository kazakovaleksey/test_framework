from dataclasses import dataclass


@dataclass
class NetworkCommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def output(self) -> str:
        parts = []
        if self.stdout.strip():
            parts.append(self.stdout.strip())
        if self.stderr.strip():
            parts.append(self.stderr.strip())
        return "\n".join(parts) or "(empty output)"


@dataclass(frozen=True, slots=True)
class UsbSerialResolution:
    alias: str
    path: str
    devname: str
    devlinks: tuple[str, ...]
    properties: dict[str, str]

    def as_dict(self) -> dict:
        return {
            "alias": self.alias,
            "path": self.path,
            "devname": self.devname,
            "devlinks": list(self.devlinks),
            "properties": self.properties,
        }

    def summary(self) -> str:
        serial = self.properties.get("ID_SERIAL_SHORT") or self.properties.get("ID_SERIAL", "")
        driver = self.properties.get("ID_USB_DRIVER", "")
        return f"{self.alias}: {self.path} devname={self.devname} driver={driver} serial={serial}"
