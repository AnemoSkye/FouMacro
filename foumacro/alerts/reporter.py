"""Sends the hourly report and the milestones. Everything in them comes from the stats store."""
from __future__ import annotations

import logging

from ..core.report import Report
from .biomes import RARE, colour, in_list, pretty
from .fun import line
from .webhook import LOW

log = logging.getLogger("foumacro.reports")
FISH = (50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000)
HOURS = (3, 6, 12, 24, 48, 72, 120, 168)
LEAST_S = 600.0                 # a report over less than ten minutes of work says nothing
GOLD, CALM = 0xE3B04B, 0x6076D2


def words(r: Report) -> list[tuple[str, str]]:
    """The report as Discord fields, for whoever can't see the picture."""
    from .report_card import span_text
    out = [("Working", f"{span_text(r.running_s)} ({r.uptime:.0%})")]
    if r.fish:
        out.append(("Fish", f"{r.fish:,}" + (f" ({r.fish_an_hour:,.0f} an hour)" if r.fish_an_hour else "")))
    if r.biome_s:
        top = sorted(r.biome_s.items(), key=lambda q: -q[1])
        out.append(("Biomes", "\n".join(f"{pretty(b)}, {span_text(s)}" for b, s in top[:6])))
    for tool, c in sorted(r.items.items()):
        miss = int(sum(n for k, n in c.items() if k != "used"))
        out.append((f"{tool}", f"{int(c['used'])} worked" + (f", {miss} didn't" if miss else "")))
    if r.merchants:
        out.append(("Merchants", ", ".join(f"{n} {int(c)}x" for n, c in r.merchants.items())))
    if r.auras:
        out.append(("Best aura", f"{r.auras[0][1]}, 1 in {int(r.auras[0][0]):,}"))
    if r.lost or r.back:
        out.append(("Reconnects", f"{r.back} of {r.lost} worked" if r.lost else str(r.back)))
    if r.causes:
        out.append(("Got stuck", ", ".join(f"{c} {int(n)}x" for c, n in r.causes.most_common(4))))
    return out


def summary(r: Report) -> str:
    """The report in one sentence, so the notification alone already says how it went."""
    from .report_card import span_text
    used = int(sum(c["used"] for c in r.items.values()))
    parts = [f"{r.fish:,} fish" if r.fish else "", f"{int(sum(r.biomes.values()))} biomes" if r.biomes else "",
             f"{used} biome item{'s' if used != 1 else ''} used" if used else "",
             f"{r.back} reconnect{'s' if r.back != 1 else ''}" if r.back else ""]
    return f"{span_text(r.running_s)} of work" + "".join(f", {p}" for p in parts if p) + "."


class Reporter:
    def __init__(self, cfg, bus, clock, stats, alerts):
        self.cfg, self.clock, self.stats, self.alerts = cfg, clock, stats, alerts
        self._since = 0.0               # wall time the next report starts from, 0 while nothing runs
        self._fish = self._hours = 0.0
        bus.on("run", self._run)
        bus.on("scan", lambda *_: self.tick())
        bus.on("count", self._count)

    def _run(self, _kind, d) -> None:
        now = self.clock.wall()
        if d["what"] == "started":
            self._since = now
            self._fish = self._hours = 0
        elif self._since:
            if now - self._since >= LEAST_S:
                self.send(self._since, now, "Last report of this run")
            self._since = 0.0

    def tick(self) -> None:
        """About once a second. Costs a comparison unless the hour is over."""
        if not self._since:
            return
        now, every = self.clock.wall(), 60.0 * max(15.0, float(self.cfg.get("alerts.report_every_min")))
        if now - self._since >= every:
            start, self._since = max(self._since, now - every), now
            self.send(start, now, "Hourly report" if every == 3600 else "Report")
            self._uptime()

    def send(self, start: float, end: float, title: str) -> bool:
        if not self.alerts.allowed("report"):
            return False
        r = self.stats.report(start, end)
        if r.empty:
            return False
        self.post(r, title)
        return True

    def post(self, r: Report, title: str) -> None:
        cheer = line("fish" if r.fish >= 100 else "good" if any(in_list(b, RARE) for b in r.biomes) else "slow",
                     int(r.end)) if self.cfg.get("alerts.fun") else ""
        picture = None
        if self.cfg.get("alerts.report_card"):
            try:
                from .report_card import draw
                picture = draw(r, title, cheer)
            except Exception:                   # the numbers still go out in words
                log.exception("The report's picture could not be drawn")
        main = max(r.biome_s, key=r.biome_s.get, default="")
        self.alerts.post(title, summary(r) + (f"\n{cheer}" if cheer and not picture else ""), colour(main) if main and main != "NORMAL" else CALM,
                         fields=() if picture else words(r),        # the picture already says all of it
                         picture=picture, name="report.png", priority=LOW, silent=True)

    # ---------------------------------------------------------------- milestones
    def _count(self, _kind, d) -> None:
        if d["name"] != "Fish caught" or not self._since:
            return
        before, self._fish = self._fish, self._fish + d["n"]
        hit = next((n for n in reversed(FISH) if before < n <= self._fish), None)
        if hit and self.alerts.allowed("milestone", f"fish{hit}"):
            self.alerts.post(f"{hit:,} fish in this run", line("fish", hit) if self.cfg.get("alerts.fun") else "", GOLD, silent=True)

    def _uptime(self) -> None:
        hours = self.stats.running_s("Last run") / 3600
        hit = next((n for n in reversed(HOURS) if self._hours < n <= hours), None)
        self._hours = max(self._hours, hours)
        if hit and self.alerts.allowed("milestone", f"hours{hit}"):
            self.alerts.post(f"{hit} hours in this run", line("uptime", hit) if self.cfg.get("alerts.fun") else "", GOLD, silent=True)


