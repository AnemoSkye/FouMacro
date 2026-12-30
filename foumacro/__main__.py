"""python -m foumacro"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def show_open_one() -> None:
    """A second start only brings the first window forward."""
    import ctypes
    u = ctypes.windll.user32
    hwnd = u.FindWindowW(None, "FouMacro")
    if hwnd:
        u.ShowWindow(hwnd, 9)
        u.SetForegroundWindow(hwnd)


def complain() -> None:
    """There is no console, so a failed start has to say so itself."""
    import traceback
    from tempfile import gettempdir
    text = traceback.format_exc()
    path = Path(gettempdir()) / "foumacro_startup_error.txt"
    path.write_text(text, encoding="utf-8")
    if sys.platform == "win32":
        import ctypes
        last = text.strip().splitlines()[-1]
        ctypes.windll.user32.MessageBoxW(None, f"{last}\n\nUnzipping FouMacro again fixes most of these. Details: {path}",
                                         "FouMacro could not start", 0x10)
    else:
        print(text, file=sys.stderr)


def check(out: Path) -> int:
    """Try every part that can go missing from a download or fail on a PC, one by one. Presses nothing."""
    import os
    import tempfile
    import time
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from . import __version__
    lines, bad, kit = [f"FouMacro {__version__}, Python {sys.version.split()[0]}"], [], {}

    def attempt(name, step) -> None:
        t = time.perf_counter()
        try:
            said = step()
        except Exception as e:
            bad.append(name)
            said = f"NOT OK, {type(e).__name__}: {e}"
        lines.append(f"{name}: {said} ({(time.perf_counter() - t) * 1000:.0f} ms)")

    def program():
        from .app import App
        kit["app"] = App(Path(tempfile.mkdtemp()))
        return f"ok, {len(kit['app'].engine.routines)} tasks"

    def reader():
        import cv2
        import numpy as np
        img = np.full((60, 420, 3), 30, np.uint8)
        cv2.putText(img, "Auto roll : OFF", (12, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2, cv2.LINE_AA)
        read = kit["app"].ocr.text(img)
        if "off" not in read.lower():
            raise ValueError(f"read {read!r}")
        return f"ok, read {read!r}"

    def pictures():
        if kit["app"].matcher.load("eden") is None:
            raise FileNotFoundError("eden.png")
        return "ok"

    def screen():
        return f"ok, {kit['app'].frames.grab((0, 0, 64, 64)).shape}"

    def roblox():
        w = kit["app"].windows.find(fresh=True)
        return "ok, not open" if w is None else f"ok, open at {w.size[0]} x {w.size[1]}"

    def keys():
        if sys.platform == "win32":
            kit["app"].hotkeys.poll()
        return "ok"

    def log_file():
        kit["app"].detector.tail.poll()
        return f"ok, {kit['app'].detector.tail.connection or 'no game yet'}"

    def report():
        from .alerts.report_card import draw
        r = kit["app"].stats.report(time.time() - 3600)
        return f"ok, {len(draw(r)) // 1000} kB"

    def item_times():
        with kit["app"].cooldowns.attempt("Check", 1200) as a:
            a.pressing()
            a.used("check")
        if not (kit["app"].home / "cooldowns.json").is_file():
            raise FileNotFoundError("cooldowns.json")
        return "ok"

    def window():
        from .ui.main_window import MainWindow, make_qt
        from .ui.wizard import Wizard
        make_qt()
        w, n = MainWindow(kit["app"]), 0
        for name, page in w.pages.items():
            for tab in getattr(page, "tabs", [""]):
                w.go(f"{name}/{tab}" if tab else name)
                n += 1
        if not w.search.hits("vip"):
            raise LookupError("the search finds nothing")
        Wizard(kit["app"], w)
        font = w.font().families()[0]
        w.close()
        return f"ok, {n} pages, {font}"

    for name, step in (("program", program), ("text reader", reader), ("pictures", pictures), ("screen", screen), ("Roblox window", roblox),
                       ("keys", keys), ("Roblox log", log_file), ("item times", item_times), ("report picture", report), ("window", window)):
        attempt(name, step)
    lines.append("Everything works" if not bad else "Not working: " + ", ".join(bad))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(bad)


def main() -> int:
    from .app import App, dpi_aware, only_copy
    ap = argparse.ArgumentParser(prog="foumacro", description="Automation for Sol's RNG, on your PC only.")
    ap.add_argument("--home", type=Path, help="folder for settings, samples and logs")
    ap.add_argument("--dry-run", action="store_true", help="send no input; write what would be sent to the log")
    ap.add_argument("--check", type=Path, metavar="FILE", help="write to FILE whether every part works, and close")
    args = ap.parse_args()
    if args.check:
        return check(args.check)
    dpi_aware()
    if not only_copy():
        show_open_one()
        return 0
    app = App(args.home)
    if args.dry_run:
        app.cfg.set("input.dry_run", True)
    from .ui.main_window import run
    return run(app)


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        complain()
        code = 1
    sys.exit(code)
