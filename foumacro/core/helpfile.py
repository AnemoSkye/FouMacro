"""One zip with everything someone needs to find out what went wrong. It is only saved on this PC: sending it is up to the person.

Left out: the webhook, the server link, Discord IDs and the Windows user name. Pictures can show player names and chat."""
from __future__ import annotations

import json
import platform
import time
import zipfile
from pathlib import Path

from .. import __version__
from .logbuf import redact

MOST_BYTES = 9_000_000          # Discord takes 10 MB without Nitro
LINES = 3000
BEFORE_S, AFTER_S = 15.0, 3.0   # the pictures around something that went wrong go in first


def clean(text: str) -> str:
    """No secrets, and no Windows user name in a path."""
    home = Path.home()
    for own in {str(home), home.as_posix(), str(home).replace("\\", "\\\\")}:
        if len(own) > 3:
            text = text.replace(own, "~")
    return redact(text)


def choose(pictures: list[tuple[float, int, Path]], wrong: list[float], room: int) -> list[Path]:
    """`pictures` are (time, bytes, file). Those around the latest trouble first, then the newest, until the room is used up."""
    near = [p for t in sorted(wrong, reverse=True) for p in reversed(pictures) if t - BEFORE_S <= p[0] <= t + AFTER_S]
    out: dict[Path, None] = {}
    for _, size, path in near + sorted(pictures, reverse=True):
        if path in out:
            continue
        if size > room:
            break
        out[path] = None
        room -= size
    return sorted(out)


def log_text(app) -> str:
    """The log on disk goes back further than this session."""
    try:
        lines = (app.home / "logs" / "foumacro.log").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    return "\n".join(lines[-LINES:] or [e.line() for e in app.logs.all()])


def facts(app, screen: dict) -> str:
    """The questions everybody asks first, answered."""
    from .performance import small_pc
    cfg, e = app.cfg, app.engine
    out = [f"FouMacro {__version__}", f"Saved {time.strftime('%Y-%m-%d %H:%M')}", f"Windows: {platform.platform()}",
           *(f"{name}: {words}" for name, (words, _) in screen.items()),
           f"PC: {small_pc() or 'room to spare'}", f"Mode: {cfg.get('performance.mode')}", f"Using now: {app.usage.look().text}",
           f"VIP pass: {'yes' if cfg.get('fishing.vip') else 'no'}", f"Practice mode: {'on' if cfg.get('input.dry_run') else 'off'}",
           f"Recording: {'on' if cfg.get('record') else 'off'}", f"State: {e.state.value}. {e.phase} {e.step_name}".rstrip(),
           "", "Tasks turned on: " + (", ".join(r.title for r in e.routines if r.enabled(cfg)) or "none"),
           "", "What went wrong, latest first:"]
    rows = [f"{time.strftime('%H:%M:%S', time.localtime(i.wall))}  {i.title}: {i.words}. While: {i.step or 'starting'}. "
            f"Fix: {i.fixed}, {i.outcome or 'not sure yet'}" for i in reversed(e.health.incidents)]
    return "\n".join(out + (rows[:40] or ["nothing since FouMacro was opened"])) + "\n"


def save(app, path: Path, screen: dict) -> tuple[int, int]:
    """Write the zip. (pictures in it, bytes)."""
    pictures = []
    for p in (app.home / "recording").glob("*.jpg"):
        try:
            s = p.stat()
        except OSError:                         # just thrown away by the recorder
            continue
        pictures.append((s.st_mtime, s.st_size + 200, p))
    pictures.sort()
    n = 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("about.txt", clean(facts(app, screen)))
        z.writestr("log.txt", clean(log_text(app)))
        z.writestr("settings.json", clean(json.dumps(app.cfg.shareable(), indent=2, ensure_ascii=False)))
        used = sum(i.compress_size + 200 for i in z.infolist())
        for p in choose(pictures, [i.wall for i in app.engine.health.incidents], MOST_BYTES - used):
            try:
                z.writestr(f"pictures/{p.name}", p.read_bytes(), zipfile.ZIP_STORED)     # a JPEG doesn't get any smaller
                n += 1
            except OSError:
                continue
    return n, Path(path).stat().st_size
