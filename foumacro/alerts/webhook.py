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
from dataclasses import dataclass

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


@dataclass
class Mail:
    """One message on its way. With a `slot` it can be changed later instead of sending another one."""
    priority: int
    number: int
    payload: dict
    picture: bytes | None = None
    url: str | None = None
    slot: str = ""
    edit: bool = False          # change the message in this slot
    anew: bool = False          # and if there is none any more, send it as a new one


class WebhookSender:
    """Posts in the background: important ones first, at the pace Discord allows, and again if it didn't get through.
    A full queue throws away the oldest of the least important, so a dead webhook can't eat memory."""

    def __init__(self, cfg, opener=None, size: int = 50, rest=None):
        self.cfg, self.size = cfg, size
        self._open = opener or _open
        self._rows: list[Mail] = []
        self._ids: dict[str, tuple[str, str]] = {}      # {slot: (webhook, message id)}, only for as long as FouMacro is open
        self._n = 0
        self._cond = threading.Condition()
        self._quit = threading.Event()
        self._rest = rest or self._quit.wait
        self._clear_at = 0.0                # Discord's own limit: nothing before this moment
        self._thread: threading.Thread | None = None
        self._code = 0                      # what Discord answered last, when it wasn't a yes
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

    def put(self, payload: dict, picture: bytes | None = None, priority: int = NORMAL, url: str | None = None, slot: str = "",
            edit: bool = False, anew: bool = False) -> None:
        """`url`: another webhook than the usual one. `slot` and `edit`: see Mail."""
        with self._cond:
            same = next((q for q in self._rows if edit and q.slot == slot), None)
            if same:                                    # not even sent yet: say the latest, but still ping who it was meant for
                keep = {k: same.payload[k] for k in ("content", "allowed_mentions", "flags") if k in same.payload}
                same.payload = {**payload, **keep}
                return
            self._n += 1
            self._rows.append(Mail(priority, self._n, payload, picture, url, slot, edit, anew))
            if len(self._rows) > self.size:
                worst = max(q.priority for q in self._rows)
                self._rows.remove(next(q for q in self._rows if q.priority == worst))
                self.dropped += 1
            self._cond.notify()

    def _loop(self) -> None:
        while True:
            with self._cond:
                while not self._rows and not self._quit.is_set():
                    self._cond.wait()                   # asleep until there is something to send
                if not self._rows:
                    return
                mail = min(self._rows, key=lambda q: (q.priority, q.number))
                self._rows.remove(mail)
            with span("Discord messages"):
                ok, why = self._deliver(mail)
            if not ok:
                log.warning("Discord message not sent: %s", why)

    def _deliver(self, m: Mail) -> tuple[bool, str]:
        if m.edit:
            hook, message = self._ids.get(m.slot, ("", ""))
            if message and hook == (m.url or self.cfg.get("alerts.webhook")).strip():
                ok, why = self.post({k: v for k, v in m.payload.items() if k != "flags"}, url=m.url, tries=TRIES, message=message)
                if ok or self._code != 404:
                    return ok, why
                del self._ids[m.slot]                   # somebody deleted the message
            if not m.anew:
                return True, ""
        return self.post(m.payload, m.picture, m.url, tries=TRIES, slot=m.slot)

    def post(self, payload: dict, picture: bytes | None = None, url: str | None = None, tries: int = 3, slot: str = "",
             message: str = "") -> tuple[bool, str]:
        """Send one message now, or change the one called `message`. (worked, what Discord said in plain words)."""
        url = (url if url is not None else self.cfg.get("alerts.webhook")).strip()
        problem = check_url(url)
        if problem:
            return False, problem
        data, kind = body(payload, picture)
        where = f"{url}/messages/{message}" if message else f"{url}?wait=true" if slot else url
        why, self._code = "", 0
        for n in range(tries):
            hold = self._clear_at - time.monotonic()
            if hold > 0 and self._rest(min(hold, LONGEST_WAIT_S)):
                break
            req = urllib.request.Request(where, data=data, method="PATCH" if message else "POST", headers={
                "Content-Type": kind, "User-Agent": f"FouMacro/{__version__}"})
            wait = min(60.0, 1.5 * 2 ** n)              # 1.5, 3, 6, 12, 24 s
            try:
                with self._open(req, 10) as answer:
                    self._obey(getattr(answer, "headers", None))
                    if slot:
                        self._remember(slot, url, answer.read())
                    self.sent += not message
                    self.last_error = ""
                    return True, "Sent"
            except urllib.error.HTTPError as e:
                self._code = e.code
                if e.code == 429:
                    try:
                        said = json.loads(e.read() or b"{}").get("retry_after")
                    except (ValueError, AttributeError):
                        said = None
                    why = "Discord asked to slow down"
                    self._clear_at = time.monotonic() + min(LONGEST_WAIT_S, max(0.0, _number(
                        said, _number((e.headers or {}).get("Retry-After"), 2.0))))
                    continue
                if message and e.code == 404:
                    return False, "That message is gone"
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

    def _remember(self, slot: str, url: str, answer: bytes) -> None:
        self._ids.pop(slot, None)
        try:
            number = str(json.loads(answer or b"{}").get("id", ""))
        except (ValueError, AttributeError):
            number = ""
        if number.isdigit():
            self._ids[slot] = (url, number)

    def _obey(self, headers) -> None:
        """Discord says how many more posts it takes, and when it takes new ones. Waiting for that beats being refused."""
        if headers and headers.get("X-RateLimit-Remaining") == "0":
            self._clear_at = time.monotonic() + min(LONGEST_WAIT_S, _number(headers.get("X-RateLimit-Reset-After"), 1.0))
