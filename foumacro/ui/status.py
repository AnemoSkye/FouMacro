"""What is going on, in words anyone can follow. Shared by the sky header, Home and the tests."""
from __future__ import annotations

import time
from dataclasses import dataclass

from ..alerts.biomes import pretty
from ..core.state import State
from .widgets import ago


@dataclass(frozen=True)
class Check:
    key: str
    ok: bool | None         # None: not needed, but good to have
    title: str
    help: str
    button: str = ""
    page: str = ""          # where the button goes, as page/tab


def headline(app) -> tuple[str, str]:
    """(what it is doing, one more detail)."""
    e = app.engine
    s = e.state
    if s is State.IDLE:
        if e.machine.why and e.machine.why != "Stopped by you":
            return "Stopped", e.machine.why
        return ("Ready when you are", "Press Start, then leave the mouse and keyboard alone") if app.windows.find() else (
            "Open Sol's RNG to begin", "Join your server in Roblox, then come back here and press Start")
    if s is State.KILLED:
        return "Terminated", "The run has ended and all keys are up. Press Start to begin again"
    if s is State.PAUSED:
        return "Stopped", "Press Continue to carry on, or Start to begin again" if e.machine.why == "Stopped by you" else e.machine.why
    if s is State.RECOVERING:
        return "Getting unstuck", e.phase
    if s is State.RECONNECTING:
        return "Taking you back to your server", e.step_name or e.phase
    if s in (State.STARTING, State.STOPPING):
        return {"starting": "Starting", "stopping": "Stopping"}[s.value], ""
    if e.queue.active is None and "Waiting for the next" in (e.phase or ""):
        return "All caught up", "The next job starts by itself when it's time"
    return e.phase or "Working", e.step_name


def state_pill(app) -> tuple[str, str]:
    """The state in one or two words, and its colour."""
    e = app.engine
    return {State.IDLE: ("Not running", "off"), State.STARTING: ("Starting", "on"), State.RUNNING: ("Running", "good"),
            State.PAUSED: ("Stopped", "warn"), State.RECOVERING: ("Getting unstuck", "warn"), State.RECONNECTING: ("Joining", "warn"),
            State.STOPPING: ("Stopping", "warn"), State.KILLED: ("Terminated", "off")}[e.state]


def biome_line(app) -> str:
    w = app.engine.world
    return f"{pretty(w.biome)}, on for {ago(app.clock.now() - w.biome_at)}" if w.biome else "No biome yet"


_missing: dict = {"at": 0.0, "app": None, "rows": {}}


def missing(app) -> dict[str, str]:
    """{routine key: what it still needs} for every job that is on. Looked up at most once a second."""
    if _missing["app"] is app and time.monotonic() - _missing["at"] < 1.0:
        return _missing["rows"]
    rows = {}
    for r in app.engine.routines:
        if r.enabled(app.cfg):
            why = r.missing(app.engine)
            if why:
                rows[r.key] = why
    _missing.update(at=time.monotonic(), app=app, rows=rows)
    return rows


def forget_missing() -> None:
    _missing["at"] = 0.0


def job_status(app, job) -> tuple[str, str]:
    """How one job is doing: (in words, label role)."""
    e, now = app.engine, app.clock.now()
    if not app.cfg.get(job.switch):
        return "Turned off", "dim"
    if job.routine and missing(app).get(job.routine):
        return "Waiting for the one thing it still needs", "warn"
    if not e.machine.active:
        return "Ready. It begins when you press Start", "dim"
    if job.routine:
        if e.queue.active is not None and e.queue.active.key == job.routine:
            return e.step_name or "Busy with it now", "good"
        due = next((t.due for t in e.queue.waiting() if t.key == job.routine), None)
        if due is not None:
            return ("Up next" if due <= now else f"Next time in {ago(due - now)}"), "dim"
    return "On, and waiting for its turn", "dim"


def checks(app) -> list[Check]:
    """The list on Home: what has to be right before Start, in the order to do it."""
    from .jobs import BY_ROUTINE, JOBS
    from .pages.screen import display_facts
    cfg, out = app.cfg, []
    w = app.windows.find()
    out.append(Check("roblox", w is not None, "Sol's RNG is open" if w else "Open Sol's RNG",
                     "" if w else "Preferably in your own private server"))
    facts = display_facts(app)
    wrong = [n for n, (_, ok) in facts.items() if ok is False]
    unknown = w is None or facts["Monitor"][1] is None
    out.append(Check("screen", not wrong and not unknown,
                     "Your screen is set up right" if not wrong and not unknown else "Make Roblox full screen",
                     facts[wrong[0]][0] if wrong else "Press F11 in Roblox. This gets checked as soon as it's open" if unknown else "",
                     "Take a look" if wrong else "", "diagnostics/screen"))
    on = [j for j in JOBS if j.switch and not j.part and cfg.get(j.switch)]
    enough = any(j.job for j in on)            # watching for merchants alone does nothing in the game
    out.append(Check("jobs", enough, f"{len(on)} job{'s' if len(on) != 1 else ''} turned on" if enough else "Choose what it should do",
                     "" if enough else "Pick one of the three above, or turn on a job yourself", "" if enough else "See the jobs", "farm"))
    for key, why in missing(app).items():
        job = BY_ROUTINE.get(key)
        if job:
            out.append(Check(f"need_{key}", False, f"{job.title} needs one more thing", why[0].upper() + why[1:], "Show me", job.route))
    problem = app.reconnector.problem()
    if cfg.get("server.link") and not problem:
        out.append(Check("server", True, "It can bring you back to your server", ""))
    else:
        out.append(Check("server", None, "Add your private server link", "So it can bring you back after a disconnect",
                         "Add link", "profiles/server"))
    if app.alerts.ready:
        out.append(Check("discord", True, "Discord messages are on", ""))
    else:
        out.append(Check("discord", None, "Get messages on Discord", "When a rare biome starts, a merchant shows up or something goes wrong", "Set up", "reports/discord"))
    return out
