import allure
import pytest

from utils.logger import logger
from utils.nvme.cases import load_nvme_multiflow_cases
from utils.nvme.nvme_checks import assert_all_passed, annotate
from utils.nvme.nvme_multiflow_runner import check_nvme_multiflow_available
from utils.nvme.nvme_report import attach_nvme_multiflow_pair
from utils.nvme.scenarios import run_nvme_multiflow_case
from utils.test_steps import precheck_target_reachable


NVME_MULTIFLOW_CASES = load_nvme_multiflow_cases()


@allure.feature("NVMe throughput")
@allure.story("NVMe multiflow: multi-job fio benchmark")
@allure.title(
    "NVMe multiflow: {nvme_target_name} | {rw} | bs={bs} | jobs={numjobs} | depth={iodepth} | {runtime_sec}s"
)
@pytest.mark.parametrize(
    "rw, bs, numjobs, iodepth, runtime_sec, ioengine, prep_filename, prep_size_mb, expected_bw",
    [case.as_param_tuple() for case in NVME_MULTIFLOW_CASES],
    ids=[case.id for case in NVME_MULTIFLOW_CASES],
)
def test_nvme_multiflow_fio(
    jump,
    nvme_target_name,
    nvme_host,
    nvme_mount,
    rw,
    bs,
    numjobs,
    iodepth,
    runtime_sec,
    ioengine,
    prep_filename,
    prep_size_mb,
    expected_bw,
    nvme_multiflow_summary,
):
    logger.info(
        "[%s] NVMe multiflow: rw=%s bs=%s jobs=%s depth=%s runtime=%ss engine=%s mount=%s",
        nvme_target_name,
        rw,
        bs,
        numjobs,
        iodepth,
        runtime_sec,
        ioengine,
        nvme_mount,
    )

    precheck_target_reachable(jump, nvme_host, nvme_target_name, target_ssh=jump)

    with allure.step("Precheck: NVMe multiflow (fio + ioengine) is available"):
        if not check_nvme_multiflow_available(
            jump, nvme_target_name, nvme_host, nvme_mount, ioengine=ioengine
        ):
            pytest.fail(
                f"[{nvme_target_name}] NVMe multiflow unavailable on {nvme_target_name}"
            )

    with allure.step(
        f"Multiflow fio: {rw} bs={bs} jobs={numjobs} depth={iodepth} runtime={runtime_sec}s"
    ):
        results, summary_entry = run_nvme_multiflow_case(
            jump=jump,
            target_name=nvme_target_name,
            host=nvme_host,
            mount_point=nvme_mount,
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

    annotate(results)
    attach_nvme_multiflow_pair(results, nvme_target_name)
    nvme_multiflow_summary.setdefault(nvme_target_name, []).append(summary_entry)

    assert_all_passed(results)
    logger.info(
        "[%s] NVMe multiflow finished: %s bs=%s jobs=%s",
        nvme_target_name,
        rw,
        bs,
        numjobs,
    )
