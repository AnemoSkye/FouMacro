"""Posts to the Discord webhook you entered, and nowhere else."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
import uuid

from .. import __version__
from ..core.profiler import span

log = logging.getLogger("foumacro.webhook")
_URL = re.compile(r"https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d{5,}/[\w-]{20,}")


def check_url(url: str) -> str:
    """'' if it is a Discord webhook address, else what is wrong with it."""
    url = (url or "").strip()
    if not url:
        return "Paste a webhook address first"
    if not _URL.fullmatch(url):
        return "That is not a Discord webhook. In Discord: channel settings, Integrations, Webhooks, Copy Webhook URL"
    return ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                     # never follow the address somewhere else


def _open(request, timeout):
    return urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout)


def body(payload: dict, picture: bytes | None) -> tuple[bytes, str]:
    data = json.dumps(payload).encode()
    if not picture:
        return data, "application/json"
    mark = uuid.uuid4().hex
    out = (f'--{mark}\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n'
           ).encode() + data
    out += (f'\r\n--{mark}\r\nContent-Disposition: form-data; name="files[0]"; filename="game.png"\r\n'
            f'Content-Type: image/png\r\n\r\n').encode() + picture + f"\r\n--{mark}--\r\n".encode()
    return out, f"multipart/form-data; boundary={mark}"


def _number(text, otherwise: float) -> float:
    try:
        return float(text)
    except (TypeError, ValueError):
        return otherwise


LOW, NORMAL, HIGH = 2, 1, 0             # what goes first, and what is thrown away last
TRIES = 6
LONGEST_WAIT_S = 120.0


class WebhookSender:
    """Posts in the background: important ones first, at the pace Discord allows, and again if it didn't get through.
    A full queue throws away the oldest of the least important, so a dead webhook can't eat memory."""

    def __init__(self, cfg, opener=None, size: int = 50, rest=None):
        self.cfg, self.size = cfg, size
        self._open = opener or _open
        self._rows: list = []               # [(priority, number, payload, picture, address)]
        self._n = 0
        self._cond = threading.Condition()
        self._quit = threading.Event()
        self._rest = rest or self._quit.wait
        self._clear_at = 0.0                # Discord's own limit: nothing before this moment
        self._thread: threading.Thread | None = None
        self.sent = self.failed = self.dropped = 0
        self.last_error = ""

    @property
    def waiting(self) -> int:
        return len(self._rows)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="webhook", daemon=True)
        self._thread.start()

    def stop(self, wait_s: float = 3.0) -> None:
        self._quit.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread:
            self._thread.join(wait_s)

    def put(self, payload: dict, picture: bytes | None = None, priority: int = NORMAL, url: str | None = None) -> None:
        """`url`: another webhook than the usual one."""
        with self._cond:
            self._n += 1
            self._rows.append((priority, self._n, payload, picture, url))
            if len(self._rows) > self.size:
                worst = max(q[0] for q in self._rows)
                self._rows.remove(next(q for q in self._rows if q[0] == worst))
                self.dropped += 1
            self._cond.notify()

    def _loop(self) -> None:
        while True:
            with self._cond:
                while not self._rows and not self._quit.is_set():
                    self._cond.wait()                   # asleep until there is something to send
                if not self._rows:
                    return
                row = min(self._rows, key=lambda q: q[:2])
                self._rows.remove(row)
            with span("Discord messages"):
                ok, why = self.post(row[2], row[3], row[4], tries=TRIES)
            if not ok:
                log.warning("Discord message not sent: %s", why)

    def post(self, payload: dict, picture: bytes | None = None, url: str | None = None, tries: int = 3) -> tuple[bool, str]:
        """Send one message now. (worked, what Discord said in plain words)."""
        url = (url if url is not None else self.cfg.get("alerts.webhook")).strip()
        problem = check_url(url)
        if problem:
            return False, problem
        data, kind = body(payload, picture)
        why = ""
        for n in range(tries):
            hold = self._clear_at - time.monotonic()
            if hold > 0 and self._rest(min(hold, LONGEST_WAIT_S)):
                break
            req = urllib.request.Request(url, data=data, method="POST", headers={
                "Content-Type": kind, "User-Agent": f"FouMacro/{__version__}"})
            wait = min(60.0, 1.5 * 2 ** n)              # 1.5, 3, 6, 12, 24 s
            try:
                with self._open(req, 10) as answer:
                    self._obey(getattr(answer, "headers", None))
                    self.sent += 1
                    self.last_error = ""
                    return True, "Sent"
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    try:
                        said = json.loads(e.read() or b"{}").get("retry_after")
                    except (ValueError, AttributeError):
                        said = None
                    why = "Discord asked to slow down"
                    self._clear_at = time.monotonic() + min(LONGEST_WAIT_S, max(0.0, _number(
                        said, _number((e.headers or {}).get("Retry-After"), 2.0))))
                    continue
                why = {401: "Discord refused the webhook's token", 404: "This webhook was deleted in Discord",
                       403: "Discord refused this webhook"}.get(e.code, f"Discord answered with error {e.code}")
                if e.code < 500:
                    break
            except Exception as e:                  # no connection, time-out
                why = f"Could not reach Discord ({type(getattr(e, 'reason', e)).__name__})"
            if n + 1 == tries or self._rest(wait):
                break
        self.failed += 1
        self.last_error = why
        return False, why

    def _obey(self, headers) -> None:
        """Discord says how many more posts it takes, and when it takes new ones. Waiting for that beats being refused."""
        if headers and headers.get("X-RateLimit-Remaining") == "0":
            self._clear_at = time.monotonic() + min(LONGEST_WAIT_S, _number(headers.get("X-RateLimit-Reset-After"), 1.0))
