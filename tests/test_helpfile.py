"""The help file: enough to find a problem, and nothing private."""
import logging
import os
import zipfile
from pathlib import Path

from foumacro.app import App
from foumacro.core import helpfile
from foumacro.core.health import Incident

from .fakes import LINK
from .test_config_and_privacy import HOOK

FACTS = {"Monitor": ("1920 x 1080", True)}


def picture(home, name, wall, size=1000):
    folder = home / "recording"
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(b"\xff\xd8" + os.urandom(size))
    os.utime(folder / name, (wall, wall))


def test_nothing_private_is_in_it(tmp_path):
    app = App(tmp_path / "home")
    saved = LINK.replace("0123", "9876")
    app.cfg.update({"alerts.webhook": HOOK, "server.link": LINK, "alerts.ping_ids": "111111111111111111", "fishing.vip": True, "fishing.enabled": True,
                    "server.saved": [{"name": "mine", "link": saved}]})
    app.cfg.save_profile("night")
    logging.getLogger("foumacro.x").warning("posting to %s from %s", HOOK, Path.home() / "secret-name")
    picture(app.home, "120000-00 Walking.jpg", 1000)
    n, size = helpfile.save(app, tmp_path / "help.zip", FACTS)
    with zipfile.ZipFile(tmp_path / "help.zip") as z:
        assert n == 1 and sorted(z.namelist()) == ["about.txt", "log.txt", "pictures/120000-00 Walking.jpg", "settings.json"]
        text = "".join(z.read(k).decode() for k in ("about.txt", "log.txt", "settings.json"))
    for secret in (HOOK, HOOK.rsplit("/", 1)[1], LINK, saved, "9876456789abcdef", "0123456789abcdef", "111111111111111111", str(Path.home() / "secret-name")):
        assert secret not in text, secret
    assert "VIP pass: yes" in text and "Fishing" in text and "~" in text and size < 100_000


def test_it_fits_in_a_discord_message_and_keeps_what_matters(tmp_path, monkeypatch):
    monkeypatch.setattr(helpfile, "MOST_BYTES", 60_000)
    app = App(tmp_path / "home")
    for i in range(100):
        picture(app.home, f"{i:06d}.jpg", 1000 + i, 1800)
    app.engine.health.incidents.append(Incident(1020, "memory", "Memory Match", "Walking", "standing still", "Nothing moved", "reset", 1))
    n, size = helpfile.save(app, tmp_path / "help.zip", FACTS)
    names = zipfile.ZipFile(tmp_path / "help.zip").namelist()
    assert size <= 60_000 and 19 < n < 40
    assert all(f"pictures/{i:06d}.jpg" in names for i in range(5, 24)) and "pictures/000099.jpg" in names and "pictures/000050.jpg" not in names


def test_without_pictures_or_a_log_it_still_works(tmp_path):
    app = App(tmp_path / "home")
    assert helpfile.save(app, tmp_path / "help.zip", {})[0] == 0
