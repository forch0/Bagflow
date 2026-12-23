"""Structured logging with field denylist (spec 15 §2).

Denylisted fields are redacted anywhere they appear in the log record:
bag_tag_reference values, journey_reference values, tokens/passwords,
raw payload bodies.
"""

import logging
import sys

DENYLIST_KEYS = {
    "bag_tag_reference",
    "journey_reference",
    "password",
    "password_hash",
    "token",
    "authorization",
    "raw_payload",
    "payload",
}


def _redact(value, depth: int = 0):
    if depth > 6:
        return value
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if k.lower() in DENYLIST_KEYS else _redact(v, depth + 1))
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return type(value)(_redact(v, depth + 1) for v in value)
    return value


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.args = _redact(record.args) if record.args else record.args
        if isinstance(record.msg, dict):
            record.msg = _redact(record.msg)
        for key, val in list(vars(record).items()):
            if key.lower() in DENYLIST_KEYS:
                setattr(record, key, "[REDACTED]")
            elif key not in logging.LogRecord("", 0, "", 0, "", (), None).__dict__:
                setattr(record, key, _redact(val))
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        import json
        from datetime import UTC, datetime

        entry = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "service": getattr(record, "service", "app"),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if cid := getattr(record, "correlation_id", None):
            entry["correlation_id"] = cid
        for key in ("case_id", "journey_id", "source_id", "event_id", "task_id"):
            if val := getattr(record, key, None):
                entry[key] = str(val)
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(level: str = "INFO", service: str = "app") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    class ServiceInjector(logging.Filter):
        def filter(self, record):
            record.service = service
            return True

    handler.addFilter(ServiceInjector())
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
