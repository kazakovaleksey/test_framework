import allure

from utils.error_handling.host_errors import assert_host_reachable


def assert_no_errors(errors: list[str], context: str = "") -> None:
    if errors:
        prefix = f"[{context}] " if context else ""
        raise AssertionError(prefix + "\n".join(errors))


def precheck_target_reachable(
    jump,
    host: str,
    target_name: str = "",
    *,
    timeout: int = 10,
    target_ssh=None,
    step_name: str = "Precheck: target host reachable",
) -> None:
    with allure.step(step_name):
        assert_host_reachable(
            jump,
            host,
            timeout=timeout,
            target_ssh=target_ssh,
            target_name=target_name,
        )
