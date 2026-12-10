"""Keep local development failure locations without SQL, parameters or business contents."""
from __future__ import annotations

import json
import logging
import os
import traceback
from uuid import UUID

from app.core.config import BASE_DIR, get_settings
from app.framework.db.models import utc_now

logger = logging.getLogger(__name__)


def record_failure(identifier, kind, stage, error_code, error):
    """A developer can inspect this file when the user cannot retrieve console scrollback."""
    if get_settings().app_env != "development":
        return
    frames = traceback.extract_tb(error.__traceback__)
    original = getattr(error, "orig", None) or error.__cause__
    record = {
        "task_id": identifier, "kind": kind, "stage": stage, "error_code": error_code,
        "process_id": os.getpid(),
        "recorded_at": utc_now().isoformat(), "exception_type": type(error).__name__,
        "cause_type": type(original).__name__ if original else None,
        "sqlstate": getattr(original, "sqlstate", None) or getattr(original, "pgcode", None),
        "lease_loss_reason": (getattr(error, "reason", None)
                              if getattr(error, "reason", None) in {"owner_lost", "lease_deadline"} else None),
        "heartbeat": getattr(error, "_canteen_heartbeat_trace", None),
        "frames": getattr(error, "_canteen_worker_frames", None) or [
            {"file": frame.filename, "line": frame.lineno, "function": frame.name} for frame in frames[-16:]
        ],
    }
    try:
        # Validate the task UUID before using it in a filename. Never serialize str(error),
        # error.args, the menu, headcounts, SQL or connection information.
        directory = BASE_DIR / ".generated"
        directory.mkdir(exist_ok=True)
        path = directory / f"canteen-planning-failure-{UUID(identifier)}.json"
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, ValueError) as diagnostic_error:
        # Failure to collect diagnostics must not replace the original task outcome.
        logger.warning("canteen planning diagnostic unavailable: task=%s exception=%s",
                       identifier, type(diagnostic_error).__name__)
