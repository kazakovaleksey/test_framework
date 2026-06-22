# utils/error_handling/common.py
import pytest
from utils.logger import logger


def fail_test(title: str, details: str, *, dump_fn=None, summary: str = ""):
    """
    Единый способ завершить тест с ошибкой:
      - логирует ошибку,
      - выбрасывает pytest.fail.
    dump_fn — опциональная функция для дампинга состояния (например, интерфейсов).
    """
    if dump_fn is not None:
        try:
            dump_fn()
        except Exception:
            # если дамп не удался, не падаем, просто логируем
            logger.warning("Dump function failed", exc_info=True)

    header = f"{title}: {summary}" if summary else title
    msg = (
        f"{header}\n"
        f"========================== {title} ==========\n"
        f"{details}\n"
        "======================================================="
    )
    logger.error(msg)
    pytest.fail(msg)
