"""JSON logs, one object per line. Log member ids, never names, phones or message text."""
import json
import logging
import sys

from .config import settings


class Json(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        out = {"time": self.formatTime(r), "level": r.levelname, "logger": r.name, "message": r.getMessage()}
        if r.exc_info:
            out["error"] = self.formatException(r.exc_info)
        return json.dumps(out, ensure_ascii=False)


def setup() -> None:
    h = logging.StreamHandler(sys.stdout)
    if settings.environment == "production":
        h.setFormatter(Json())
    logging.basicConfig(level=logging.INFO, handlers=[h], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def refuse_bad_config() -> None:
    if settings.environment == "production" and (problems := settings.problems()):
        raise SystemExit("Not starting. Fix these settings:\n- " + "\n- ".join(problems))
