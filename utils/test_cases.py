from utils.config_loader import load_test_settings_config
from utils.power.models import VoltageScenario


def load_test_cases() -> dict:
    return load_test_settings_config().get("test_cases", {})


def _case_group(name: str) -> dict:
    group = load_test_cases().get(name, {})
    return group if isinstance(group, dict) else {}


def power_voltage_scenarios() -> tuple[VoltageScenario, ...]:
    cases = load_test_cases()
    raw = _case_group("power").get("voltage", cases.get("power_voltage", []))
    if not raw:
        raw = [{"voltage": 12, "label": "12V"}, {"voltage": 28, "label": "28V"}]
    return tuple(
        VoltageScenario(
            voltage=float(item["voltage"]),
            label=str(item.get("label") or f"{item['voltage']}V"),
            config_overrides=item.get("config_overrides"),
        )
        for item in raw
    )


def nvme_write_cases() -> list[tuple[str, int, str, int, str]]:
    cases = load_test_cases()
    raw = _case_group("throughput").get("nvme_write", cases.get("nvme_write", []))
    if not raw:
        raw = [
            {
                "block": "1500B",
                "count": 60000,
                "expected_speed": "10 MB/s",
                "repeat": 100,
                "data_pattern": "random",
            }
        ]
    return [
        (
            str(item["block"]),
            int(item["count"]),
            str(item["expected_speed"]),
            int(item["repeat"]),
            str(item.get("data_pattern", "zero")),
        )
        for item in raw
    ]


def nvme_multiflow_cases() -> list[tuple[str, str, int, int, int, str, str, int, str]]:
    cases = load_test_cases()
    throughput = _case_group("throughput")
    raw_group = throughput.get("nvme_multiflow", cases.get("nvme_multiflow", {}))
    if not isinstance(raw_group, dict):
        raw_group = {}

    prep = raw_group.get("prep", {})
    prep_filename = str(prep.get("filename", "test_random_10G"))
    prep_size_mb = int(prep.get("size_mb", 10240))

    raw_cases = raw_group.get("cases", [])
    if not raw_cases:
        raw_cases = [
            {
                "rw": "randread",
                "bs": "4k",
                "numjobs": 4,
                "iodepth": 32,
                "runtime_sec": 60,
                "ioengine": "libaio",
                "expected_bw": "400 MB/s",
            },
            {
                "rw": "randwrite",
                "bs": "4k",
                "numjobs": 4,
                "iodepth": 32,
                "runtime_sec": 60,
                "ioengine": "libaio",
                "expected_bw": "200 MB/s",
            },
        ]

    return [
        (
            str(item["rw"]),
            str(item["bs"]),
            int(item["numjobs"]),
            int(item["iodepth"]),
            int(item["runtime_sec"]),
            str(item.get("ioengine", "libaio")),
            prep_filename,
            prep_size_mb,
            str(item["expected_bw"]),
        )
        for item in raw_cases
    ]


def cpu_load_cases() -> list[tuple[int, int]]:
    cases = load_test_cases()
    raw = _case_group("load").get("cpu", cases.get("cpu_load", []))
    if not raw:
        raw = [
            {"workers": 1, "timeout_sec": 10},
            {"workers": 2, "timeout_sec": 10},
            {"workers": 4, "timeout_sec": 10},
            {"workers": 8, "timeout_sec": 10},
        ]
    return [(int(item["workers"]), int(item["timeout_sec"])) for item in raw]


def memtester_basic_sizes_mb() -> list[int]:
    cases = load_test_cases()
    raw = _case_group("load").get("memtester", cases.get("memtester", {}))
    if not isinstance(raw, dict):
        return [64]
    if "basic_sizes_mb" in raw:
        return [int(size_mb) for size_mb in raw.get("basic_sizes_mb", [])]
    if "basic_mb" in raw:
        return [int(raw["basic_mb"])]
    return [64]


def memtester_percent_cases() -> list[tuple[int, int]]:
    cases = load_test_cases()
    raw = _case_group("load").get("memtester", cases.get("memtester", {}))
    cases = raw.get("percent_cases", []) if isinstance(raw, dict) else []
    if not cases:
        cases = [{"percent": 5, "passes": 1}]
    return [(int(item["percent"]), int(item["passes"])) for item in cases]
