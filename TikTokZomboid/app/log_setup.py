"""Registro de actividad: logs/events.log (rotativo) y, opcionalmente, la consola."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config_store import DEFAULT_LOGS_DIR


def setup_logging(logs_dir: str | Path | None = None, console: bool = False, level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger("ztc")
    logger.setLevel(level)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    folder = Path(logs_dir) if logs_dir else DEFAULT_LOGS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = RotatingFileHandler(folder / "events.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    if console:
        ch = logging.StreamHandler()
        ch.setFormatter(fmt)
        logger.addHandler(ch)
    return logger
