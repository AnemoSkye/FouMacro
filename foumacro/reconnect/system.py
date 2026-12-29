"""The few things reconnecting does outside the game: opening a link and closing Roblox. No passwords, cookies or
tokens anywhere: the browser or the Roblox app you are already signed in to does the joining."""
from __future__ import annotations

import os
import sys

import psutil

from ..input.windows import CLOSABLE, LAUNCHER_EXES


class RobloxSystem:
    def __init__(self, windows):
        self.windows = windows

    def _pids(self, names) -> set[int]:
        finder = getattr(self.windows, "pids", None)
        return finder(names) if finder else set()

    def client_running(self) -> bool:
        return bool(self._pids(("robloxplayerbeta.exe",)))

    def starting(self) -> bool:
        return self.client_running() or bool(self._pids(tuple(LAUNCHER_EXES)))

    def close_client(self) -> None:
        """Only the game client and its crash window, only in this Windows session."""
        procs = []
        for pid in self._pids(tuple(CLOSABLE)):
            try:
                p = psutil.Process(pid)
                p.terminate()
                procs.append(p)
            except psutil.Error:
                continue
        _, alive = psutil.wait_procs(procs, timeout=4)
        for p in alive:
            try:
                p.kill()
            except psutil.Error:
                pass

    def open(self, url: str) -> None:
        """Hand the link to Windows: https opens in your default browser, roblox: in the Roblox app."""
        if not url.startswith(("https://www.roblox.com/", "roblox://")):
            raise ValueError("only Roblox links are opened")
        if sys.platform == "win32":
            os.startfile(url)
        else:
            raise OSError("Roblox links can only be opened on Windows")
