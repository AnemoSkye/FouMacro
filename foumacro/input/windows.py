"""Finding, focusing and sizing the Roblox window."""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass

CLIENT_EXE = "robloxplayerbeta.exe"
LAUNCHER_EXES = {"robloxplayerlauncher.exe", "robloxplayerinstaller.exe", "bloxstrap.exe", "fishstrap.exe"}
CLOSABLE = {CLIENT_EXE, "robloxcrashhandler.exe"}


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    title: str
    rect: tuple[int, int, int, int]         # client area on screen: left, top, width, height
    borderless: bool = False                # no title bar: fullscreen or borderless
    minimized: bool = False
    scale: float = 1.0                      # display scale (1.0 is 100%)

    @property
    def size(self) -> tuple[int, int]:
        return self.rect[2], self.rect[3]

    def box(self, roi) -> tuple[int, int, int, int]:
        """A normalized region as screen pixels: left, top, right, bottom. Never empty."""
        x, y, w, h = self.rect
        left, top = round(x + roi.x * w), round(y + roi.y * h)
        return left, top, max(left + 1, round(x + (roi.x + roi.w) * w)), max(top + 1, round(y + (roi.y + roi.h) * h))


class NoWindows:
    """Stand-in where there is no Windows: the app opens, and finds no game."""

    def find(self, fresh: bool = False):
        return None

    def foreground(self) -> int:
        return 0

    def focus(self, hwnd: int) -> None:
        return None

    def idle_s(self) -> float:
        return 0.0

    def monitor_size(self, hwnd: int | None = None) -> tuple[int, int]:
        return 0, 0

    def monitor_scale(self) -> float:
        return 1.0


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    import psutil

    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _u32.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
    _u32.GetForegroundWindow.restype = wintypes.HWND
    for _f in ("GetClientRect", "GetWindowRect", "ClientToScreen", "GetWindowTextLengthW", "IsWindowVisible", "IsIconic",
               "SetForegroundWindow", "GetDpiForWindow"):
        getattr(_u32, _f).argtypes = [wintypes.HWND] + ([ctypes.c_void_p] if _f in (
            "GetClientRect", "GetWindowRect", "ClientToScreen") else [])
    _u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _u32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
    _u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _u32.MonitorFromWindow.restype = wintypes.HMONITOR
    _u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    _u32.IsHungAppWindow.argtypes = [wintypes.HWND]

    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]

    class _LASTINPUT(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]

    class _MONITOR(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                    ("flags", wintypes.DWORD)]

    def _session(pid: int) -> int:
        out = wintypes.DWORD()
        return out.value if _k32.ProcessIdToSessionId(pid, ctypes.byref(out)) else -1

    class Win32Windows:
        CACHE_S = 1.0
        SEARCH_S = 10.0                 # between two searches while the window we know is still there

        def __init__(self):
            self._cached = (0.0, None)
            self._searched_at = -1e9
            self._names: dict[int, str] = {}        # exe names of the processes that own windows
            self._mine = _session(_k32.GetCurrentProcessId())

        def pids(self, names=(CLIENT_EXE,)) -> set[int]:
            """Processes of ours: another Windows session's Roblox (a second user, RDP) is left alone."""
            out = set()
            try:
                for p in psutil.process_iter(["name"]):
                    if (p.info["name"] or "").lower() in names and _session(p.pid) == self._mine:
                        out.add(p.pid)
            except (psutil.Error, OSError):         # a process that ended while it was being read
                pass
            return out

        def find(self, fresh: bool = False) -> Window | None:
            at, w = self._cached
            if not fresh and time.monotonic() - at < self.CACHE_S:
                return w
            now = time.monotonic()
            known = None if fresh or now - self._searched_at > self.SEARCH_S else self._again(w)
            if known is None:
                known, self._searched_at = self._find(), now
            self._cached = (time.monotonic(), known)
            return known

        def _again(self, w: Window | None) -> Window | None:
            """The window we already know, read again. Costs next to nothing, unlike a search."""
            if w is None or not _u32.IsWindowVisible(w.hwnd):
                return None
            pid = wintypes.DWORD()
            _u32.GetWindowThreadProcessId(w.hwnd, ctypes.byref(pid))
            return self._read(w.hwnd, w.pid) if pid.value == w.pid else None

        def _name(self, pid: int) -> str:
            """The exe behind a window, lower case. Asks about that one process instead of listing all of them."""
            if pid not in self._names:
                name, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                h = _k32.OpenProcess(0x1000, False, pid)            # query limited information, nothing more
                if h:
                    if not _k32.QueryFullProcessImageNameW(h, 0, name, ctypes.byref(size)):
                        name.value = ""
                    _k32.CloseHandle(h)
                self._names[pid] = name.value.rpartition("\\")[2].lower()
            return self._names[pid]

        def _find(self) -> Window | None:
            found, seen = [], set()

            def look(hwnd, _):
                if not _u32.IsWindowVisible(hwnd) or not _u32.GetWindowTextLengthW(hwnd):
                    return True
                pid = wintypes.DWORD()
                _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                seen.add(pid.value)
                if self._name(pid.value) == CLIENT_EXE and _session(pid.value) == self._mine:
                    w = self._read(hwnd, pid.value)
                    if w is not None:
                        found.append(w)
                return True
            _u32.EnumWindows(_ENUM(look), 0)
            self._names = {p: n for p, n in self._names.items() if p in seen}   # Windows gives old numbers to new processes
            real = [w for w in found if w.minimized or (w.rect[2] > 200 and w.rect[3] > 150)]
            return max(real, key=lambda w: w.rect[2] * w.rect[3], default=None)

        @staticmethod
        def _read(hwnd, pid) -> Window | None:
            n = _u32.GetWindowTextLengthW(hwnd)
            if not n:
                return None
            title = ctypes.create_unicode_buffer(n + 1)
            _u32.GetWindowTextW(hwnd, title, n + 1)
            c, p = wintypes.RECT(), wintypes.POINT(0, 0)
            _u32.GetClientRect(hwnd, ctypes.byref(c))
            _u32.ClientToScreen(hwnd, ctypes.byref(p))
            return Window(hwnd, pid, title.value, (p.x, p.y, c.right, c.bottom),
                          borderless=not _u32.GetWindowLongW(hwnd, -16) & 0x00C00000,
                          minimized=bool(_u32.IsIconic(hwnd)), scale=(_u32.GetDpiForWindow(hwnd) or 96) / 96)

        def foreground(self) -> int:
            return _u32.GetForegroundWindow() or 0

        def focus(self, hwnd: int) -> None:
            if _u32.IsIconic(hwnd):
                _u32.ShowWindow(hwnd, 9)
            _u32.SetForegroundWindow(hwnd)
            if self.foreground() != hwnd:
                _u32.SwitchToThisWindow(hwnd, True)         # what Alt+Tab uses

        def push(self, hwnd: int) -> None:
            """When asking nicely doesn't help: away and back again, which Windows always lets come to the front."""
            _u32.ShowWindow(hwnd, 6)
            time.sleep(0.15)
            _u32.ShowWindow(hwnd, 9)
            self.focus(hwnd)

        def hung(self, hwnd: int) -> bool:
            return bool(_u32.IsHungAppWindow(hwnd))

        def idle_s(self) -> float:
            info = _LASTINPUT(ctypes.sizeof(_LASTINPUT), 0)
            if not _u32.GetLastInputInfo(ctypes.byref(info)):
                return 0.0
            return ((_k32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000

        def monitor_size(self, hwnd: int | None = None) -> tuple[int, int]:
            info = _MONITOR(size=ctypes.sizeof(_MONITOR))
            _u32.GetMonitorInfoW(_u32.MonitorFromWindow(hwnd, 2 if hwnd else 1), ctypes.byref(info))
            m = info.monitor
            return m.right - m.left, m.bottom - m.top

        def monitor_scale(self) -> float:
            return (_u32.GetDpiForSystem() or 96) / 96


def make_windows():
    return Win32Windows() if sys.platform == "win32" else NoWindows()
