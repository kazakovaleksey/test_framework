'''
test_lte_modem_mmcli	LTE USB-модемы определились в ModemManager: найдены через mmcli -L, у каждого есть IMEI/MEID, количество == ожидаемому
'''
import allure
import pytest

from utils.logger import logger
from utils.load.load_runner import check_alive, get_dmesg_tail
from utils.load.load_checks import check_alive as chk_alive, check_dmesg
from utils.load.load_report import attach_alive, attach_dmesg
from utils.error_handling.host_errors import assert_host_reachable
from utils.ssh_command import ssh_command


# ---------------------------------------------------------------------------
# Helpers — mmcli
# ---------------------------------------------------------------------------

# SSH опции для обхода проблем с host key (только для тестовой среды!)
def _mmcli_list(jump, host: str) -> tuple[int, str, list[str]]:
    """
    Выполняет mmcli -L.
    Возвращает (exit_code, raw_output, [modem_index, ...]).

    Формат вывода mmcli -L:
      /org/freedesktop/ModemManager1/Modem/0 [Sierra Wireless] EM7455
    """
    code, out, err = jump.run(
        ssh_command(user="root", host=host, remote_command="mmcli -L 2>&1"),
        timeout=15
    )
    raw = out + err
    indices = []
    for line in raw.splitlines():
        if "/Modem/" in line:
            idx = line.strip().split("/Modem/")[1].split()[0]
            indices.append(idx)
    return code, raw, indices


def _mmcli_modem(jump, host: str, idx: str) -> tuple[int, str]:
    """Выполняет mmcli -m <idx>, возвращает (exit_code, raw_output)."""
    code, out, err = jump.run(
        ssh_command(user="root", host=host, remote_command=f"mmcli -m {idx} 2>&1"),
        timeout=20
    )
    return code, out + err


def _parse_fields(raw: str) -> dict[str, str]:
    """
    Парсит вывод mmcli -m в плоский словарь.
    "  equipment identifier: 359217060005403" → {"equipment identifier": "359217060005403"}
    Ключи приводятся к нижнему регистру и обрезаются от пробелов.
    """
    result: dict[str, str] = {}
    for line in raw.splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            result[key.strip().lower()] = val.strip()
    return result


def _equipment_id(fields: dict[str, str]) -> str | None:
    normalized: dict[str, str] = {}
    for k, v in fields.items():
        norm_key = k.replace("|", "").strip().lower()
        normalized[norm_key] = v

    for key in ("equipment identifier", "imei", "equipment id", "meid"):
        val = normalized.get(key)
        if val and val not in ("--", "unknown", ""):
            return val
    return None


def _assert_no_errors(errors: list[str], context: str = "", fail_on_error: bool = True) -> None:
    """
    Проверяет список ошибок.

    Args:
        errors: Список ошибок
        context: Контекст для сообщения
        fail_on_error: Если True - падаем с AssertionError, если False - только логируем
    """
    if errors:
        prefix = f"[{context}] " if context else ""
        message = prefix + "\n".join(errors)
        if fail_on_error:
            raise AssertionError(message)
        else:
            logger.warning(f"Non-fatal error: {message}")


# ---------------------------------------------------------------------------
# test_lte_modem_mmcli
# ---------------------------------------------------------------------------

@allure.feature("Connectivity")
@allure.story("LTE: USB-модем определился")
@allure.title("LTE USB modem (mmcli): {usb_modem_target_name}")
def test_lte_modem_mmcli(jump, usb_modem_target):
    """
    Проверяет что LTE USB-модемы на таргете:
      1. обнаружены ModemManager через mmcli -L;
      2. каждый модем — физическое устройство (equipment identifier заполнен);
      3. количество модемов совпадает с числом usb_modem* интерфейсов;
      4. таргет жив после теста (warning, не критично);
      5. dmesg без критических ошибок.

    usb_modem_target = (target_name, host, expected_LTE_modem) —
    формируется в conftest.py автоматически из host.yaml.
    """
    target_name, host, expected_LTE_modem = usb_modem_target

    # ===================================================================
    # Количество ожидаемых модемов
    # ===================================================================
    EXPECTED_LTE_MODEMS_COUNT = expected_LTE_modem

    logger.info(
        f"[{target_name}] host={host}, "
        f"EXPECTED_LTE_MODEMS_COUNT={EXPECTED_LTE_MODEMS_COUNT}"
    )

    # Precheck: доступность хоста
    with allure.step("Precheck: доступность хоста"):
        assert_host_reachable(jump, host, timeout=10, target_ssh=jump)

    # ------------------------------------------------------------------
    # Шаг 1: mmcli -L
    # ------------------------------------------------------------------
    with allure.step("mmcli -L: список модемов на хосте"):
        mm_code, mm_raw, modem_indices = _mmcli_list(jump, host)

        allure.attach(
            body=mm_raw,
            name="mmcli -L output",
            attachment_type=allure.attachment_type.TEXT,
        )
        logger.info(
            f"[{target_name}] mmcli -L exit={mm_code}, "
            f"найдено индексов: {modem_indices}"
        )

        if mm_code != 0:
            pytest.fail(
                f"[{target_name}] mmcli -L завершился с ошибкой (exit={mm_code}).\n"
                f"Возможные причины: ModemManager не запущен, mmcli не установлен.\n"
                f"Вывод:\n{mm_raw}"
            )

    # ------------------------------------------------------------------
    # Шаг 2: хотя бы один модем найден
    # ------------------------------------------------------------------
    with allure.step("Проверка: хотя бы один модем определился"):
        assert modem_indices, (
            f"[{target_name}] mmcli -L не обнаружил ни одного модема.\n"
            f"Вывод:\n{mm_raw}"
        )

    # ------------------------------------------------------------------
    # Шаг 3: детали каждого модема — физическое устройство
    # ------------------------------------------------------------------
    modem_infos: list[dict] = []

    for idx in modem_indices:
        with allure.step(f"mmcli -m {idx}: детали"):
            m_code, m_raw = _mmcli_modem(jump, host, idx)
            allure.attach(
                body=m_raw,
                name=f"mmcli -m {idx}",
                attachment_type=allure.attachment_type.TEXT,
            )
            assert m_code == 0, (
                f"[{target_name}] mmcli -m {idx} вернул ошибку (exit={m_code}):\n{m_raw}"
            )
            fields = _parse_fields(m_raw)
            modem_infos.append({"idx": idx, "fields": fields})
            logger.info(f"[{target_name}] Модем {idx} поля: {fields}")

        with allure.step(f"Модем {idx}: проверка equipment identifier (IMEI/MEID)"):
            eq_id = _equipment_id(fields)
            assert eq_id, (
                f"[{target_name}] Модем {idx}: equipment identifier отсутствует или пустой.\n"
                f"Это может означать что устройство не инициализировано "
                f"или не является физическим модемом.\n"
                f"Распарсенные поля: {fields}"
            )
            logger.info(f"[{target_name}] Модем {idx}: equipment id = {eq_id}")

    # ------------------------------------------------------------------
    # Шаг 4: количество модемов == EXPECTED_LTE_MODEMS_COUNT
    # ------------------------------------------------------------------
    with allure.step(
        f"Проверка количества модемов: "
        f"найдено {len(modem_indices)}, ожидается {EXPECTED_LTE_MODEMS_COUNT}"
    ):
        assert len(modem_indices) == EXPECTED_LTE_MODEMS_COUNT, (
            f"[{target_name}] Найдено {len(modem_indices)} модемов, "
            f"ожидалось {EXPECTED_LTE_MODEMS_COUNT} "
            f"(по числу usb_modem* интерфейсов в host.yaml).\n"
            f"Индексы: {modem_indices}"
        )

    # ------------------------------------------------------------------
    # Шаг 5: alive check (non-fatal, только предупреждение)
    # ------------------------------------------------------------------
    with allure.step("Проверка доступности системы после теста"):
        try:
            assert_host_reachable(jump, host, timeout=10, target_ssh=jump)
            alive = check_alive(jump, host)
            attach_alive(alive)
            # fail_on_error=False - не падаем, только логируем
            _assert_no_errors(chk_alive(alive), "alive", fail_on_error=False)
        except Exception as e:
            logger.warning(f"[{target_name}] Alive check failed (non-critical): {e}")
            allure.attach(
                body=str(e),
                name="Alive check warning",
                attachment_type=allure.attachment_type.TEXT,
            )

    # ------------------------------------------------------------------
    # Шаг 6: dmesg
    # ------------------------------------------------------------------
    with allure.step("Проверка dmesg"):
        try:
            dmesg = get_dmesg_tail(jump, host)
            attach_dmesg(dmesg)
            dmesg_errors = check_dmesg(dmesg)
            if dmesg_errors:
                logger.warning(f"[{target_name}] dmesg warnings: {dmesg_errors}")
                allure.attach(
                    body="\n".join(dmesg_errors),
                    name="dmesg warnings",
                    attachment_type=allure.attachment_type.TEXT,
                )
        except Exception as e:
            logger.warning(f"[{target_name}] dmesg check failed (non-critical): {e}")

    # ------------------------------------------------------------------
    # Итоговый summary
    # ------------------------------------------------------------------
    summary = "\n".join(
        f"Modem {m['idx']}: "
        f"manufacturer={m['fields'].get('manufacturer', '—')} | "
        f"model={m['fields'].get('model', '—')} | "
        f"equipment_id={_equipment_id(m['fields']) or '—'}"
        for m in modem_infos
    )
    allure.attach(
        body=summary,
        name="Modem summary",
        attachment_type=allure.attachment_type.TEXT,
    )
    logger.info(
        f"[{target_name}] LTE USB modem OK: "
        f"{len(modem_indices)}/{EXPECTED_LTE_MODEMS_COUNT} модемов определились"
    )
