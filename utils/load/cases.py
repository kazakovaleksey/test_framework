from utils.load.models import CpuLoadCase, MemtesterBasicCase, MemtesterPercentCase
from utils.test_cases import (
    cpu_load_cases,
    memtester_basic_sizes_mb,
    memtester_percent_cases,
)


def load_cpu_load_cases() -> tuple[CpuLoadCase, ...]:
    return tuple(
        CpuLoadCase(workers=workers, timeout_sec=timeout_sec)
        for workers, timeout_sec in cpu_load_cases()
    )


def load_memtester_basic_cases() -> tuple[MemtesterBasicCase, ...]:
    return tuple(MemtesterBasicCase(size_mb=size_mb) for size_mb in memtester_basic_sizes_mb())


def load_memtester_percent_cases() -> tuple[MemtesterPercentCase, ...]:
    return tuple(
        MemtesterPercentCase(percent=percent, passes=passes)
        for percent, passes in memtester_percent_cases()
    )
