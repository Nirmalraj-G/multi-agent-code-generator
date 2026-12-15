import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE = Path("logs") / "app.log"
LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"

_configured = False


def _add_file_handler() -> None:
    try:
        LOG_FILE.parent.mkdir(exist_ok=True)
        handler = RotatingFileHandler(
            LOG_FILE, maxBytes=5_000_000, backupCount=3, encoding="utf-8"
        )
    except OSError:
        return  # logging to the screen is enough
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.getLogger().addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a logger with one shared format for the whole project."""
    global _configured
    if not _configured:
        logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, stream=sys.stdout)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        _add_file_handler()
        _configured = True
    return logging.getLogger(name)