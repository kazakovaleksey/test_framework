from utils.nvme.models import NvmeMultiflowCase, NvmeWriteCase
from utils.test_cases import nvme_multiflow_cases, nvme_write_cases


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


def load_nvme_multiflow_cases() -> tuple[NvmeMultiflowCase, ...]:
    return tuple(
        NvmeMultiflowCase(
            rw=rw,
            bs=bs,
            numjobs=numjobs,
            iodepth=iodepth,
            runtime_sec=runtime_sec,
            ioengine=ioengine,
            prep_filename=prep_filename,
            prep_size_mb=prep_size_mb,
            expected_bw=expected_bw,
        )
        for rw, bs, numjobs, iodepth, runtime_sec, ioengine, prep_filename, prep_size_mb, expected_bw in nvme_multiflow_cases()
    )
