import logging

from pathlib import Path
from datetime import datetime


LOG_DIR = Path("logs")

timestamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S"
)

LOG_FILE = LOG_DIR / f"log_{timestamp}.log"


class LazyFileHandler(logging.FileHandler):
    def __init__(self, filename: Path):
        self._log_path = filename
        super().__init__(filename, delay=True)

    def emit(self, record):
        self._log_path.parent.mkdir(exist_ok=True)
        super().emit(record)


logger = logging.getLogger("autotest")

logger.setLevel(logging.INFO)

logger.propagate = False


if not logger.handlers:

    formatter = logging.Formatter(
        "%(asctime)s | "
        "%(levelname)s | "
        "%(message)s"
    )

    file_handler = LazyFileHandler(LOG_FILE)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
