"""Draws the report as a picture: the hour's sky as a strip, with every use and catch in its place. Drawn here on the PC."""
from __future__ import annotations

import io
import time

from ..core.report import Report
from ..vision.roi import DATA
from .biomes import colour, pretty

W, H = 1080, 640
BACK, PANEL, FIELD, EDGE = (16, 19, 36), (27, 31, 54), (38, 43, 72), (58, 65, 104)
TEXT, DIM, FAINT = (238, 241, 252), (171, 179, 209), (118, 126, 160)
GOOD, BAD, GOLD = (110, 214, 160), (240, 116, 108), (240, 194, 96)
_fonts: dict = {}


def font(size: int, weight: int = 400):
    from PIL import ImageFont
    if (size, weight) not in _fonts:
        _fonts[size, weight] = ImageFont.truetype(str(DATA / "fonts" / f"AtkinsonNext-{weight}.ttf"), size)
    return _fonts[size, weight]


def rgb(n: int) -> tuple[int, int, int]:
    return n >> 16 & 255, n >> 8 & 255, n & 255


def mix(a, b, part: float) -> tuple:
    return tuple(round(x + (y - x) * part) for x, y in zip(a, b))


def span_text(seconds: float) -> str:
    m = round(seconds / 60)
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def name_of(biome: str) -> str:
    """The bundled font has no Japanese letters."""
    return "Ado's Concert" if "Ado's" in pretty(biome) else pretty(biome)


def draw(r: Report, title: str = "Hourly report", line: str = "", zone=time.localtime) -> bytes:
    """A PNG of the report."""
    from PIL import Image, ImageDraw
    main = max(r.biome_s, key=r.biome_s.get, default="")
    tint = rgb(colour(main)) if main and main != "NORMAL" else (96, 118, 210)
    img = Image.new("RGB", (W, H), BACK)
    d = ImageDraw.Draw(img)
    for y in range(190):                                    # the sky of the biome that was on longest
        d.line((0, y, W, y), fill=mix(mix(BACK, tint, 0.55), BACK, (y / 190) ** 0.8))
    clock = lambda t: time.strftime("%H:%M", zone(t))
    d.text((44, 34), title, font=font(42, 700), fill=TEXT)
    d.text((46, 90), f"{clock(r.start)} to {clock(r.end)}", font=font(23), fill=mix(DIM, TEXT, 0.4))
    if line:
        d.text((W - 44, 50), line, font=font(23), fill=mix(DIM, TEXT, 0.4), anchor="ra")

    # ---- the four numbers people look for
    used = sum(c["used"] for c in r.items.values())
    cells = [("Working", span_text(r.running_s), f"{r.uptime:.0%} of the time"),
             ("Fish", f"{r.fish:,}", f"{r.fish_an_hour:,.0f} an hour" if r.fish_an_hour else "none caught" if not r.fish else "just started"),
             ("Biomes", f"{int(sum(r.biomes.values()))}", "started" if r.biomes else "no change seen"),
             ("Items used", f"{int(used)}", "Controller, Randomizer")]
    cw = (W - 88 - 3 * 14) / 4
    for i, (what, big, small) in enumerate(cells):
        x = 44 + i * (cw + 14)
        d.rounded_rectangle((x, 138, x + cw, 262), 16, fill=PANEL, outline=EDGE)
        d.text((x + 20, 152), what, font=font(20), fill=DIM)
        d.text((x + 20, 176), big, font=font(38, 700), fill=TEXT)
        d.text((x + 20, 226), small, font=font(18), fill=FAINT)

    # ---- the strip: which biome when, and what was used in it
    left, right, top, bottom = 44, W - 44, 318, 378
    at = lambda t: left + (right - left) * (t - r.start) / max(1.0, r.end - r.start)
    d.text((left, 276), "The sky over this time", font=font(20, 600), fill=TEXT)
    d.rounded_rectangle((left, top, right, bottom), 10, fill=FIELD)
    strip = Image.new("RGB", (W, H), FIELD)
    sd = ImageDraw.Draw(strip)
    for a, b in r.runs:                                     # working, biome not known
        sd.rectangle((at(a), top, at(b), bottom), fill=mix(FIELD, DIM, 0.35))
    for a, b, biome in r.timeline:
        sd.rectangle((at(a), top, at(b), bottom), fill=rgb(colour(biome)))
        if at(b) - at(a) > 2:
            sd.line((at(b), top, at(b), bottom), fill=BACK, width=2)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((left, top, right, bottom), 10, fill=255)
    img.paste(strip, mask=mask)
    d = ImageDraw.Draw(img)
    for t, tool in r.item_times:
        x, c = at(t), GOLD if "Randomizer" in tool else TEXT
        d.polygon([(x - 7, top - 13), (x + 7, top - 13), (x, top - 2)], fill=c)
    if r.item_times:
        x = right
        for words, c in (("Strange Controller", TEXT), ("Biome Randomizer", GOLD)):
            if any(words == t for _, t in r.item_times):
                x -= d.textlength(words, font=font(17))
                d.text((x, 278), words, font=font(17), fill=DIM)
                d.polygon([(x - 20, 283), (x - 8, 283), (x - 14, 294)], fill=c)
                x -= 38
    for i in range(5):
        t = r.start + (r.end - r.start) * i / 4
        d.text((min(max(at(t), left), right), bottom + 8), clock(t), font=font(16), fill=FAINT, anchor=("la", "ma", "ma", "ma", "ra")[i])

    # ---- two columns: biomes on the left, the rest on the right
    y = 430
    rows = sorted(r.biome_s.items(), key=lambda q: -q[1])
    d.text((left, y), "Biomes", font=font(20, 600), fill=TEXT)
    for i, (biome, s) in enumerate(rows[:5]):
        yy = y + 32 + i * 30
        d.rounded_rectangle((left, yy + 5, left + 16, yy + 21), 3, fill=rgb(colour(biome)))
        d.text((left + 28, yy), name_of(biome), font=font(20), fill=TEXT)
        d.text((500, yy), span_text(s) if s >= 60 else "under a minute", font=font(20), fill=DIM, anchor="ra")
    if not rows:
        d.text((left, y + 32), "No biome was seen", font=font(20), fill=FAINT)
    facts = []
    for tool, c in sorted(r.items.items()):
        miss = int(sum(n for k, n in c.items() if k != "used"))
        facts.append((tool, f"{int(c['used'])} worked" + (f", {miss} didn't" if miss else ""), BAD if miss and not c["used"] else TEXT))
    if r.merchants:
        facts.append(("Merchants", ", ".join(f"{n} {int(c)}x" if c > 1 else n for n, c in r.merchants.items()), TEXT))
    if r.auras:
        facts.append(("Best aura", f"{r.auras[0][1][:18]}, 1 in {int(r.auras[0][0]):,}", GOLD))
    if r.counts["Sells"]:
        facts.append(("Sold to Flarg", f"{int(r.counts['Sells'])}x", TEXT))
    facts.append(("Reconnects", str(r.back) if r.back or r.lost else "none needed", BAD if r.lost > r.back else GOOD if not r.back else TEXT))
    facts.append(("Got stuck", f"{int(sum(r.causes.values()))}x" if r.causes else "not once", TEXT if r.causes else GOOD))
    d.text((560, y), "What got done", font=font(20, 600), fill=TEXT)
    for i, (what, value, c) in enumerate(facts[:5]):
        yy = y + 32 + i * 30
        d.text((560, yy), what, font=font(20), fill=DIM)
        d.text((right, yy), value, font=font(20), fill=c, anchor="ra")
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
