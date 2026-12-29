"""Global hotkeys on their own thread, so the kill switch works whatever the rest of the app is doing."""
from __future__ import annotations

import logging
import sys
import threading

from .keys import VK, parse_combo

log = logging.getLogger("foumacro.hotkeys")
POLL_S = 0.04
MODS = ("ctrl", "alt", "shift", "win")


class Hotkeys:
    """Watches key states instead of registering hotkeys: it can't clash with another program, and it still sees F4
    while Roblox has the keyboard."""

    def __init__(self, bindings: dict[str, str], actions: dict, pressed=None):
        self.actions = actions
        self._pressed = pressed or _async_state
        self._was: dict[str, bool] = {}
        self._quit = threading.Event()
        self._thread = None
        self.muted = False              # while a key is being picked in the settings
        self.bind(bindings)

    def bind(self, bindings: dict[str, str]) -> None:
        combos = {}
        for name, combo in bindings.items():
            try:
                keys = parse_combo(combo)
            except ValueError as e:
                log.warning("Hotkey for %s ignored: %s", name, e)
                continue
            if keys and all(k in VK for k in keys):
                combos[name] = keys
        self._combos = combos

    def poll(self) -> None:
        for name, keys in list(self._combos.items()):
            on = all(self._pressed(VK[k]) for k in keys)
            if on and name == "kill" and "alt" not in keys and self._pressed(VK["alt"]):
                on = False                  # Alt+F4 closes a window, it does not end the run
            elif on and name != "kill":       # the kill switch counts even while the macro itself holds Shift or Ctrl
                on = not any(self._pressed(VK[m]) for m in MODS if m not in keys and m != "shift")
            if on and not self._was.get(name) and (not self.muted or name == "kill"):
                try:
                    self.actions[name]()
                except Exception:
                    log.exception("Hotkey %s failed", name)
            self._was[name] = on

    def start(self) -> None:
        if sys.platform != "win32":
            return
        self._thread = threading.Thread(target=self._loop, name="hotkeys", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        for keys in self._combos.values():      # a press from before we started is not meant for us
            for k in keys:
                self._pressed(VK[k])
        while not self._quit.wait(POLL_S):
            self.poll()

    def stop(self) -> None:
        self._quit.set()


def _async_state(vk: int) -> bool:
    """Down now, or tapped since the last look: a quick tap can start and end between two looks. Not for the modifiers,
    since those only matter while they are held."""
    import ctypes
    held_only = vk in (0x10, 0x11, 0x12, 0x5B, 0x5C) or 0xA0 <= vk <= 0xA5
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & (0x8000 if held_only else 0x8001))
