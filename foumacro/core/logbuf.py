"""Structured log: a ring buffer for the UI, a local file that rolls over, and secrets taken out of both."""
from __future__ import annotations

import collections
import logging
import logging.handlers
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

_SECRETS = (
    (re.compile(r"(https?://[^\s/]*discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/)[\w-]+", re.I), r"\1[hidden]"),
    (re.compile(r"\b[MNO][\w-]{22,27}\.[\w-]{5,7}\.[\w-]{27,}"), "[hidden token]"),           # a Discord bot's
    (re.compile(r"((?:authorization|x-foumacro-key|secret|token|key)['\"]?\s*[:=]\s*['\"]?(?:bot |bearer )?)[\w.+/-]{8,}", re.I),
     r"\1[hidden]"),
    (re.compile(r"((?:privateServerLinkCode|linkCode|code)=)[\w-]+", re.I), r"\1[hidden]"),
)


def redact(text: str) -> str:
    """Webhook tokens and private server codes never reach the log, so a shared log gives nothing away."""
    for pattern, to in _SECRETS:
        text = pattern.sub(to, text)
    return text


@dataclass(frozen=True)
class Entry:
    ts: float
    level: str
    area: str
    text: str

    def line(self) -> str:
        return f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.ts))}  {self.level:<7} {self.area:<10} {self.text}"


class LogBuffer(logging.Handler):
    """Attach to the 'foumacro' logger. `seq` goes up by one per entry, so the UI can ask only for what is new."""

    def __init__(self, size: int = 2000):
        super().__init__()
        self._ring: collections.deque[Entry] = collections.deque(maxlen=size)
        self._ring_lock = threading.Lock()
        self.seq = 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = redact(record.getMessage())
            if record.exc_info and record.exc_info[1] is not None:
                text += f" ({type(record.exc_info[1]).__name__}: {redact(str(record.exc_info[1]))})"
            entry = Entry(record.created, record.levelname.lower(), record.name.rpartition(".")[2], text)
            with self._ring_lock:
                self._ring.append(entry)
                self.seq += 1
        except Exception:
            self.handleError(record)

    def since(self, seq: int) -> tuple[int, list[Entry]]:
        with self._ring_lock:
            new = min(self.seq - seq, len(self._ring))
            return self.seq, list(self._ring)[-new:] if new > 0 else []

    def all(self) -> list[Entry]:
        with self._ring_lock:
            return list(self._ring)

    def clear(self) -> None:
        with self._ring_lock:
            self._ring.clear()

    def export(self, path: Path) -> int:
        entries = self.all()
        Path(path).write_text("\n".join(e.line() for e in entries) + "\n", encoding="utf-8")
        return len(entries)


class _RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))


def setup(home: Path | None, size: int = 2000) -> LogBuffer:
    """Route the app's logging to a new buffer, and to home/logs/foumacro.log when `home` is given."""
    root = logging.getLogger("foumacro")
    for h in list(root.handlers):
        root.removeHandler(h)
        h.close()
    root.setLevel(logging.DEBUG)
    root.propagate = False
    buf = LogBuffer(size)
    buf.setLevel(logging.INFO)
    root.addHandler(buf)
    if home is not None:
        folder = Path(home) / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        f = logging.handlers.RotatingFileHandler(folder / "foumacro.log", maxBytes=2_000_000, backupCount=2,
                                                 encoding="utf-8")
        f.setFormatter(_RedactingFormatter("%(asctime)s %(levelname)-7s %(name)s %(message)s"))
        root.addHandler(f)
    return buf
