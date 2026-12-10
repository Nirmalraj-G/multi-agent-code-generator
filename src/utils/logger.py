import logging
import sys

_configured = False


def get_logger(name: str) -> logging.Logger:
    """Return a logger with one shared format for the whole project."""
    global _configured
    if not _configured:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            stream=sys.stdout,
        )
        logging.getLogger("httpx").setLevel(logging.WARNING)
        _configured = True
    return logging.getLogger(name)