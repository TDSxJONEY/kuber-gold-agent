import json
import logging
from datetime import datetime, timezone


logger = logging.getLogger("kuber")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)


def audit(event: str, **fields: object) -> None:
    record = {"timestamp": datetime.now(timezone.utc).isoformat(), "level": "INFO", "event": event}
    record.update({key: value for key, value in fields.items() if value is not None})
    logger.info(json.dumps(record, default=str))
