from utils.nvme.models import NvmeWriteCase
from utils.test_cases import nvme_write_cases


def load_nvme_write_cases() -> tuple[NvmeWriteCase, ...]:
    return tuple(
        NvmeWriteCase(
            block=block,
            count=count,
            expected_speed=expected_speed,
            repeat=repeat,
            data_pattern=data_pattern,
        )
        for block, count, expected_speed, repeat, data_pattern in nvme_write_cases()
    )
