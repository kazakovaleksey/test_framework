import allure
import pytest

from utils.logger import logger
from utils.nvme.cases import load_nvme_write_cases
from utils.nvme.nvme_checks import assert_all_passed, annotate
from utils.nvme.nvme_fio_runner import check_nvme_fio_available
from utils.nvme.nvme_report import attach_nvme_fio_pair
from utils.nvme.scenarios import run_nvme_fio_write_case
from utils.test_steps import precheck_target_reachable


NVME_FIO_CASES = load_nvme_write_cases()


@allure.feature("NVMe throughput")
@allure.story("NVMe fio: write speed")
@allure.title(
    "NVMe fio write: {nvme_target_name} | bs={block} | count={count} | {repeat}x | {data_pattern}"
)
@pytest.mark.parametrize(
    "block, count, expected_speed, repeat, data_pattern",
    [case.as_param_tuple() for case in NVME_FIO_CASES],
    ids=[case.id for case in NVME_FIO_CASES],
)
def test_nvme_fio_write_speed(
    jump,
    nvme_target_name,
    nvme_host,
    nvme_mount,
    block,
    count,
    expected_speed,
    repeat,
    data_pattern,
    nvme_fio_summary,
):
    logger.info(
        "[%s] NVMe fio write: bs=%s count=%s expected=%s repeat=%s pattern=%s mount=%s",
        nvme_target_name,
        block,
        count,
        expected_speed,
        repeat,
        data_pattern,
        nvme_mount,
    )

    precheck_target_reachable(jump, nvme_host, nvme_target_name, target_ssh=jump)

    with allure.step("Precheck: NVMe fio is available"):
        if not check_nvme_fio_available(jump, nvme_target_name, nvme_host, nvme_mount):
            pytest.fail(f"[{nvme_target_name}] NVMe fio is unavailable on {nvme_target_name}")

    try:
        with allure.step(f"NVMe fio write repeats: {repeat}x {block}x{count} ({data_pattern})"):
            results, summary_entry = run_nvme_fio_write_case(
                jump=jump,
                target_name=nvme_target_name,
                host=nvme_host,
                mount_point=nvme_mount,
                block=block,
                count=count,
                expected_speed=expected_speed,
                repeat=repeat,
                data_pattern=data_pattern,
            )
    except ValueError as exc:
        pytest.fail(f"Invalid NVMe fio case config: {exc}")

    annotate(results)
    attach_nvme_fio_pair(results, nvme_target_name)
    nvme_fio_summary.setdefault(nvme_target_name, []).append(summary_entry)

    assert_all_passed(results)
    logger.info(
        "[%s] NVMe fio write finished: %s x %s %s",
        nvme_target_name,
        block,
        count,
        data_pattern,
    )
