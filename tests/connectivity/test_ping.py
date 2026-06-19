import allure
import pytest

from utils.logger import logger
from utils.ssh_command import q


@allure.feature("Ping targets")
@allure.story("Доступность таргета с jump-хоста")
@pytest.mark.multi_ping
def test_ping_target(jump, config, jump_iface_name, target_name, host):
    ssh = config.get("ssh", {})
    jump_cfg = ssh["jump"]
    interfaces = jump_cfg.get("interfaces", [])

    jump_iface = next(i for i in interfaces if i["name"] == jump_iface_name)
    jump_bind_ip = jump_iface["ip"]

    logger.info(f"[{jump_iface_name} -> {target_name}] Ping {host} с jump ({jump.endpoint}), bind={jump_bind_ip}")

    with allure.step(f"Ping {host} с jump-хоста через {jump_iface_name}"):
        code, out, err = jump.run(f"ping -I {q(jump_bind_ip)} -c 3 {q(host)}")
        logger.info(f"exit code: {code}")
        logger.info(f"stdout: {out.strip()}")
        if err:
            logger.warning(f"stderr: {err.strip()}")
        allure.attach(
            f"exit code: {code}\n\nstdout:\n{out}\n\nstderr:\n{err}",
            name="ping_output",
            attachment_type=allure.attachment_type.TEXT,
        )

    assert code == 0, (
        f"[{jump_iface_name} -> {target_name}] ping failed for {host}\n"
        f"exit code: {code}\n"
        f"stdout:\n{out}\n"
        f"stderr:\n{err}"
    )
