"""Where presses end up: Windows, or nowhere (dry run)."""
from __future__ import annotations

import logging
import sys

from .keys import SCAN, SWEEP, VK, canon

log = logging.getLogger("foumacro.input")


class DryRunBackend:
    """Sends nothing. Writes what it would have done to the log, so a routine can be watched safely."""

    def __init__(self, record: bool = False):
        self.sent: list[tuple] = []
        self._at = (0, 0)
        self._record = record

    def _note(self, *what) -> None:
        if self._record:
            self.sent.append(what)
        log.debug("dry run: %s", " ".join(map(str, what)))

    def key(self, name: str, down: bool) -> None:
        self._note("key", canon(name), "down" if down else "up")

    def button(self, name: str, down: bool) -> None:
        self._note("mouse", name, "down" if down else "up")

    def move(self, x: int, y: int) -> None:
        self._at = (x, y)
        self._note("move", x, y)

    def nudge(self, dx: int, dy: int) -> None:
        self._note("nudge", dx, dy)

    def scroll(self, notches: int) -> None:
        self._note("scroll", notches)

    def char(self, ch: str) -> None:
        self._note("char", ch)

    def cursor(self) -> tuple[int, int]:
        return self._at

    def held(self) -> list[str]:
        return []

    def sweep(self) -> None:
        self._note("sweep")


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class _KI(ctypes.Structure):
        _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("extra", _PTR)]

    class _MI(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                    ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", _PTR)]

    class _INPUT(ctypes.Structure):
        class _U(ctypes.Union):
            _fields_ = [("ki", _KI), ("mi", _MI)]
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    _u32.GetForegroundWindow.restype = wintypes.HWND
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    _u32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
    _u32.GetKeyboardLayout.restype = wintypes.HKL
    _u32.VkKeyScanExW.argtypes = [wintypes.WCHAR, wintypes.HKL]
    _u32.VkKeyScanExW.restype = ctypes.c_short
    _u32.MapVirtualKeyExW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.HKL]
    _u32.MapVirtualKeyExW.restype = wintypes.UINT
    _KEYUP, _UNICODE, _SCANCODE, _EXTENDED = 0x0002, 0x0004, 0x0008, 0x0001
    _BUTTON = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}

    class Win32Backend:
        """SendInput with scan codes, which Roblox reads whatever the keyboard layout. The process must be per-monitor
        DPI aware (app.py sees to that), so pixels here are real pixels."""

        def _send(self, inp) -> None:
            if not _u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp)):
                err = ctypes.get_last_error()
                raise OSError(err, "Windows refused the input" + (
                    ". Roblox may be running as administrator" if err == 5 else ""))

        def _scan(self, code: int, up: bool) -> None:
            flags = _SCANCODE | (_KEYUP if up else 0) | (_EXTENDED if code >> 8 == 0xE0 else 0)
            self._send(_INPUT(type=1, ki=_KI(0, code & 0xFF, flags, 0, 0)))

        def key(self, name: str, down: bool) -> None:
            self._scan(SCAN[canon(name)], not down)

        def button(self, name: str, down: bool) -> None:
            if _u32.GetSystemMetrics(23):                   # left-handed mouse
                name = {"left": "right", "right": "left"}.get(name, name)
            self._send(_INPUT(type=0, mi=_MI(0, 0, 0, _BUTTON[name][0 if down else 1], 0, 0)))

        def move(self, x: int, y: int) -> None:
            vx, vy, vw, vh = (_u32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
            ax, ay = round((x - vx) * 65535 / max(1, vw - 1)), round((y - vy) * 65535 / max(1, vh - 1))
            self._send(_INPUT(type=0, mi=_MI(ax, ay, 0, 0x0001 | 0x8000 | 0x4000, 0, 0)))

        def nudge(self, dx: int, dy: int) -> None:
            self._send(_INPUT(type=0, mi=_MI(dx, dy, 0, 0x0001, 0, 0)))

        def scroll(self, notches: int) -> None:
            self._send(_INPUT(type=0, mi=_MI(0, 0, (120 * notches) & 0xFFFFFFFF, 0x0800, 0, 0)))

        def char(self, ch: str) -> None:
            thread = _u32.GetWindowThreadProcessId(_u32.GetForegroundWindow(), None)
            layout = _u32.GetKeyboardLayout(thread)
            found = _u32.VkKeyScanExW(ch, layout)
            vk, mods = found & 0xFF, (found >> 8) & 0xFF
            if found == -1 or mods & ~1:                    # no plain key makes it
                for flags in (_UNICODE, _UNICODE | _KEYUP):
                    self._send(_INPUT(type=1, ki=_KI(0, ord(ch), flags, 0, 0)))
                return
            scan = _u32.MapVirtualKeyExW(vk, 0, layout)
            try:
                if mods & 1:
                    self._scan(SCAN["shift"], False)
                self._scan(scan, False)
            finally:
                self._scan(scan, True)
                if mods & 1:
                    self._scan(SCAN["shift"], True)

        def cursor(self) -> tuple[int, int]:
            p = wintypes.POINT()
            _u32.GetCursorPos(ctypes.byref(p))
            return p.x, p.y

        def held(self) -> list[str]:
            """Keys and buttons Windows says are down right now, of those FouMacro can press."""
            down = [n for n in SWEEP if n in VK and _u32.GetAsyncKeyState(VK[n]) & 0x8000]
            return down + [n for n, vk in (("left mouse", 1), ("right mouse", 2)) if _u32.GetAsyncKeyState(vk) & 0x8000]

        def sweep(self) -> None:
            for name in SWEEP:
                try:
                    self._scan(SCAN[name], True)
                except OSError:
                    pass
            for name, (_, up) in _BUTTON.items():
                if _u32.GetAsyncKeyState({"left": 1, "right": 2, "middle": 4}[name]) & 0x8000:
                    try:
                        self._send(_INPUT(type=0, mi=_MI(0, 0, 0, up, 0, 0)))
                    except OSError:
                        pass


def make_backend(dry_run: bool):
    if dry_run or sys.platform != "win32":
        return DryRunBackend()
    return Win32Backend()
