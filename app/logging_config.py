"""Centralized logging configuration."""

import json
import logging
from contextvars import ContextVar


def configure_logging(request_id_ctx: ContextVar[str]) -> None:
    """Configure structured logging for the application."""
    class JsonFormatter(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:  # noqa: D401
            payload = {
                "timestamp": self.formatTime(record, self.datefmt),
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage(),
                "request_id": getattr(record, "request_id", "-"),
                "method": getattr(record, "method", "-"),
                "path": getattr(record, "path", "-"),
                "status_code": getattr(record, "status_code", "-"),
            }
            return json.dumps(payload, ensure_ascii=True)

    formatter = JsonFormatter()

    class RequestIdFilter(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:  # noqa: D401
            record.request_id = request_id_ctx.get("-")
            record.method = getattr(record, "method", "-")
            record.path = getattr(record, "path", "-")
            record.status_code = getattr(record, "status_code", "-")
            return True

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            handler.setFormatter(formatter)

    for handler in root.handlers:
        if not any(isinstance(f, RequestIdFilter) for f in handler.filters):
            handler.addFilter(RequestIdFilter())
