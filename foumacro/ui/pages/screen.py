"""Where things are on screen, what they look like, and which keys do what."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ...vision.capture import crop
from ...vision.templates import SAMPLES
from .. import theme
from ..picker import RegionPicker, to_image
from ..widgets import Bound, Combo, Mark, Page, Row, Section, button, label, restyle


class Screen(Page):
    def __init__(self, app, go=lambda where: None):
        super().__init__("Screen", "FouMacro needs to know where the buttons are. Steps 1 and 2 are all most people need.")
        self.app = app
        self.frame: np.ndarray | None = None
        self.key = "title.start"
        self._guide = ""

        screen = Section("1. Is your screen right?")
        self.checks, self.marks = {}, {}
        for n in ("Monitor", "Windows scale", "Roblox window"):
            line = QHBoxLayout()
            line.setSpacing(12)
            self.marks[n] = Mark()
            line.addWidget(self.marks[n], 0, Qt.AlignmentFlag.AlignVCenter)
            self.checks[n] = Row(n)
            line.addWidget(self.checks[n], 1)
            screen.add(line)
        self.add(screen)

        need = Section("2. Take two pictures of the game", "With these it can find its way back into the game after a disconnect. You only do this once.")
        self.guides = {}
        for name, title, hint in (("start", "The Start button", "Go to the title screen first, where the big Start or Play button is"),
                                  ("hud", "The side buttons", "Go into the game first, and close any menus")):
            line = QHBoxLayout()
            line.setSpacing(12)
            mark, b = Mark(), button("Take it", lambda n=name: self._guided(n))
            line.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(Row(title, hint, b), 1)
            need.add(line)
            self.guides[name] = (mark, b)
        self.guide_said = label("", "dim", wrap=True)
        need.add(self.guide_said, 4)
        self.add(need)

        roi = Section("3. Fix a click that misses", "Only if you need it. Open that menu in the game, take a picture, choose the button in the "
                      "list, and draw a box around it.")
        bar = QHBoxLayout()
        self.shoot = button("Take a picture in 4 s", self._countdown)
        bar.addWidget(self.shoot)
        bar.addWidget(button("Open a screenshot", self._open))
        self.status = label("", "dim", wrap=True)
        bar.addWidget(self.status, 1)
        roi.add(bar, 10)

        body = QHBoxLayout()
        body.setSpacing(18)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        look = self.tree.palette()              # the style sheet does not reach the space before a row
        look.setColor(look.ColorRole.Highlight, QColor(theme.GROUND))
        self.tree.setPalette(look)
        self.tree.setFixedWidth(230)
        self.tree.setMinimumHeight(430)
        self.tree.setIndentation(12)
        self.items = {}
        for group, points in app.points.groups().items():
            top = QTreeWidgetItem([group])
            top.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(top)
            for p in points:
                it = QTreeWidgetItem([p.label])
                it.setData(0, Qt.ItemDataRole.UserRole, p.key)
                top.addChild(it)
                self.items[p.key] = it
        self.tree.currentItemChanged.connect(lambda now, _: self._pick(now))
        body.addWidget(self.tree)

        side = QVBoxLayout()
        side.setSpacing(10)
        self.picker = RegionPicker()
        self.picker.changed.connect(self._moved)
        side.addWidget(self.picker, 1)
        info = QHBoxLayout()
        self.where = label("", "dim")
        info.addWidget(self.where, 1)
        self.reset = button("Back to default", self._reset, "quiet")
        info.addWidget(self.reset)
        info.addWidget(button("Reset all", self._reset_all, "quiet"))
        side.addLayout(info)
        body.addLayout(side, 1)
        roi.add(body, 12)
        self.add(roi)

        look = Section("More pictures", "Optional. A picture helps to find a button that moves around a little.")
        line = QHBoxLayout()
        self.sample = Combo([(s.name, f"{s.label}") for s in SAMPLES])
        self.sample.setMinimumWidth(270)
        self.sample.currentIndexChanged.connect(lambda _: self._pick_sample())
        line.addWidget(self.sample)
        line.addWidget(button("Save from the picture above", self._save_sample))
        line.addWidget(button("Import PNG", self._import_sample))
        line.addWidget(button("Check match", self._check))
        line.addStretch(1)
        look.add(line, 10)
        shots = QHBoxLayout()
        shots.setSpacing(24)
        self.now_pic, self.own_pic = self._shot(shots, "In the box now"), self._shot(shots, "Saved")
        shots.addStretch(1)
        look.add(shots, 12)
        self.sample_said = label("", "dim", wrap=True)
        look.add(self.sample_said, 8)
        b = Bound(app.cfg)
        look.row("How closely it has to match", "Lower finds more buttons, but also makes more mistakes", self._threshold(), tip="0.80 is right for almost everyone.")
        look.row("Read words on the screen", "For item names, shops and menus" if app.ocr._installed else
                 "The text reader is missing. Installing FouMacro again brings it back", b.switch("vision.ocr"))
        self.add(look)

        self.end()
        self.tree.setCurrentItem(self.items[self.key])
        self.tree.expandItem(self.items[self.key].parent())
        self._pick_sample()

    # ---------------------------------------------------------------- small parts
    def _shot(self, into, title: str):
        box = QVBoxLayout()
        box.addWidget(label(title, "dim", 9))
        pic = label()
        pic.setFixedSize(230, 90)
        pic.setStyleSheet(f"background: {theme.FIELD}; border-radius: 6px;")
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(pic)
        into.addLayout(box)
        return pic

    def _threshold(self) -> QWidget:
        from ..widgets import DSpin
        w = DSpin()
        w.setRange(0.5, 0.99)
        w.setSingleStep(0.01)
        w.setValue(float(self.app.cfg.get("vision.threshold")))
        w.setFixedWidth(70)
        w.valueChanged.connect(lambda v: self.app.cfg.set("vision.threshold", round(v, 2)))
        return w

    # ---------------------------------------------------------------- pictures
    def _countdown(self, left: int = 4) -> None:
        """Our window steps aside, so you can open the menu, then the game is photographed."""
        if self.app.windows.find(fresh=True) is None:
            self.say("Roblox isn't open. Open it, or use a screenshot you already have", "warn")
            return
        self.shoot.setEnabled(False)
        self.window().showMinimized()
        self.app.windows.focus(self.app.windows.find().hwnd)
        QTimer.singleShot(left * 1000, self._take)

    def _take(self) -> None:
        w = self.app.windows.find(fresh=True)
        front = w is not None and self.app.windows.foreground() == w.hwnd
        frame = self.app.detector.frame() if front else None
        self.window().showNormal()
        self.window().activateWindow()
        self.shoot.setEnabled(True)
        guide, self._guide = self._guide, ""
        if frame is None:
            self.say("Something was in front of Roblox, so no picture was taken", "warn")
            self._guide_say("Something was in front of Roblox, so no picture was taken. Try again and leave Roblox in view", "warn")
            return
        self.use(frame)
        if guide:
            self.keep_guided(guide)

    def _guided(self, name: str) -> None:
        self._guide = name
        if self.app.windows.find(fresh=True) is None:
            self._guide = ""
            self._guide_say("Roblox isn't open yet. Start Sol's RNG and try again", "warn")
            return
        self._countdown()

    def keep_guided(self, name: str) -> None:
        """Save one of the two needed pictures, if the right thing is on screen."""
        if name == "start" and self.app.detector.find_start(self.frame) is None:
            self.tree.setCurrentItem(self.items["title.start"])
            self._guide_say("The Start button wasn't in its usual place. Draw a box around it in step 3, then save it under More pictures", "warn")
            return
        self.sample.pick(name)
        self._save_sample()
        self._guide_say("Saved. " + ("Now go into the game and take the second one" if not self.app.matcher.has("hud") else "That's both of them"
                                     if self.app.matcher.has("start") else "Now take the Start button, on the title screen"), "good")
        self.refresh()

    def _guide_say(self, text: str, role: str) -> None:
        self.guide_said.setText(text)
        restyle(self.guide_said, role)

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open a screenshot of Roblox", "", "Pictures (*.png *.jpg *.jpeg *.bmp)")
        if path:
            img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                self.say("That picture could not be opened", "warn")
            else:
                self.use(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))

    def use(self, frame: np.ndarray) -> None:
        self.frame = frame
        self.picker.show_frame(frame)
        h, w = frame.shape[:2]
        odd = abs(w / h - 16 / 9) > 0.02
        self.say(f"Picture of {w} x {h}" + (". Not a 16:9 shape, so expect to move some boxes" if odd else ""), "warn" if odd else "dim")
        self._show()

    def say(self, text: str, role: str = "dim") -> None:
        self.status.setText(text)
        restyle(self.status, role)

    # ---------------------------------------------------------------- regions
    def _pick(self, item) -> None:
        key = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if key:
            self.key = key
            self._show()

    def _show(self) -> None:
        points = self.app.points
        roi = points.get(self.key)
        mine = points.is_custom(self.key)
        group = points.known[self.key].group
        self.picker.show_roi(roi, [points.get(k) for k, p in points.known.items() if p.group == group and k != self.key])
        left, top, right, bottom = roi.pixels(self.picker.size_px)
        self.where.setText(f"{'Yours' if mine else 'Default'}: {left}, {top}, {right - left} x {bottom - top} px")
        self.reset.setEnabled(mine)
        for k, it in self.items.items():
            it.setText(0, points.known[k].label + (" (yours)" if points.is_custom(k) else ""))
        self._draw_now()

    def _moved(self, roi) -> None:
        self.app.points.set(self.key, roi)
        self._show()

    def _reset(self) -> None:
        self.app.points.reset(self.key)
        self._show()

    def _reset_all(self) -> None:
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self, "Reset all", "Put every region back to its default?") == QMessageBox.StandardButton.Yes:
            self.app.points.reset()
            self._show()

    # ---------------------------------------------------------------- samples
    def _pick_sample(self) -> None:
        s = next(s for s in SAMPLES if s.name == self.sample.currentData())
        if s.point:
            self.tree.setCurrentItem(self.items[s.point])
        path = self.app.matcher.path(s.file)
        self._put(self.own_pic, QPixmap(str(path)) if path else None, "Not saved yet")
        mine = path is not None and path.parent == self.app.matcher.folders[0]
        self.sample_said.setText(f"Used for: {s.used_for}. " + ("Yours is in use." if mine else "The shipped one is in use." if path else ""))
        restyle(self.sample_said, "dim")

    def _draw_now(self) -> None:
        pic = None if self.frame is None else QPixmap.fromImage(to_image(crop(self.frame, self.app.points.get(self.key))))
        self._put(self.now_pic, pic, "No picture yet")

    @staticmethod
    def _put(where, pic: QPixmap | None, empty: str) -> None:
        if pic is None or pic.isNull():
            where.setPixmap(QPixmap())
            where.setText(empty)
        else:
            where.setPixmap(pic.scaled(where.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def _save_sample(self) -> None:
        s = next(s for s in SAMPLES if s.name == self.sample.currentData())
        if self.frame is None:
            self.sample_said.setText("Take a picture first")
            restyle(self.sample_said, "warn")
            return
        self.app.matcher.save(s.name, crop(self.frame, self.app.points.get(self.key)), self.frame.shape[0])
        self._pick_sample()

    def _import_sample(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import a sample", "", "PNG (*.png)")
        if path:
            img = cv2.imdecode(np.fromfile(Path(path), np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                self.app.matcher.save(self.sample.currentData(), cv2.cvtColor(img, cv2.COLOR_BGR2RGB), 1080)
                self._pick_sample()

    def _check(self) -> None:
        name = self.sample.currentData()
        if self.frame is None or not self.app.matcher.has(name):
            text, role = ("Take a picture first" if self.frame is None else "Save this sample first"), "warn"
        else:
            m = self.app.matcher.match(name, self.frame, scales=(0.95, 1.0, 1.05))
            need = float(self.app.cfg.get("vision.threshold"))
            ok = m.score >= need
            text = f"{'Found' if ok else 'Not found'}: {m.score:.0%} alike, {need:.0%} needed"
            role = "good" if ok else "warn"
        self.sample_said.setText(text)
        restyle(self.sample_said, role)

    # ---------------------------------------------------------------- display
    def refresh(self) -> None:
        for name, (text, ok) in display_facts(self.app).items():
            self.checks[name].say(text, "dim" if ok is not False else "warn")
            self.marks[name].show_state("done" if ok else "look" if ok is False else "todo")
        for name, (mark, b) in self.guides.items():
            have = self.app.matcher.has(name)
            mark.show_state("done" if have else "todo")
            b.setText("Take it again" if have else "Take it")


def display_facts(app) -> dict[str, tuple[str, bool | None]]:
    """{what: (in words, right or not, None if unknown)}. Shared with the setup wizard."""
    w = app.windows.find()
    mw, mh = app.windows.monitor_size(w.hwnd if w else None)
    k = app.windows.monitor_scale()
    out = {"Monitor": (f"{mw} x {mh}" + ("" if (mw, mh) == (1920, 1080) else
                                         ". That works too, as long as the shape is 16:9, like 2560 x 1440"), (mw, mh) == (1920, 1080))
           if mw else ("Can't be checked on this system", None),
           "Windows scale": (f"{k:.0%}" + ("" if abs(k - 1) < 0.01 else
                                           ". Change it to 100%: Windows Settings, System, Display, Scale"), abs(k - 1) < 0.01)}
    if w is None:
        out["Roblox window"] = ("Not open", None)
    elif w.minimized:
        out["Roblox window"] = ("Minimised", False)
    else:
        cw, ch = w.size
        full = w.borderless and (cw, ch) == (mw, mh)
        out["Roblox window"] = (f"{cw} x {ch}, {'fullscreen' if full else 'in a window. Press F11 in Roblox to fill the screen'}", full)
    return out
