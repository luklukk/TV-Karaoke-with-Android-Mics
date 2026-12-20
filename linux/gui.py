#!/usr/bin/env python3
"""RoomMic desktop console. Owns one receiver subprocess, no sockets of its own."""

import argparse
import json
import math
from pathlib import Path
import sys
import time

from PyQt6.QtCore import Qt, QProcess, QTimer, QRectF
from PyQt6.QtGui import QColor, QPainter, QPen, QKeySequence, QShortcut, QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

ROOT = Path(__file__).resolve().parent.parent
ENGINE = Path(__file__).resolve().with_name("roommic-linux")
if not ENGINE.is_file():
    ENGINE = ROOT / ".tools/roommic-linux"
MINT, BLUE, IRIS, GOLD, RED = "#51e1ba", "#69bcff", "#ba9bff", "#f4bd68", "#ff737c"
INK, MUTED, FAINT = "#f2f5fb", "#a2aec3", "#7e8da6"
CENTER = Qt.AlignmentFlag.AlignCenter
V = Qt.Orientation.Vertical
STYLE = """
QWidget { color: #edf2fb; font-size: 14px; }
QMainWindow, QScrollArea, #page { background: #0c1018; border: none; }
QFrame#card { background: #171e2a; border: 1px solid #2a3343; border-radius: 15px; }
QFrame#master { background: #1c2736; border: 1px solid #41516b; border-radius: 15px; }
QFrame#rail { background: #131a25; border: 1px solid #283447; border-radius: 14px; }
QPushButton, QSpinBox { background: #242f40; border: 1px solid #354256; border-radius: 8px;
    font-weight: 600; padding: 8px 13px; min-height: 19px; }
QPushButton:hover { background: #324158; }
QPushButton:pressed { background: #44526b; }
QPushButton:focus, QSpinBox:focus { border: 2px solid #a9cfff; padding: 7px 12px; }
QPushButton:disabled, QSpinBox:disabled { color: #748397; background: #1b2432; }
QSpinBox { font-size: 16px; padding-right: 22px; }
QToolTip { background: #111722; color: #fff; border: 1px solid #41516b; }
QScrollBar { background: #101620; }
QScrollBar::handle { background: #435268; border-radius: 5px; }
"""


def layout(parent=None, vertical=False, gap=10, pad=0):
    box = (QVBoxLayout if vertical else QHBoxLayout)(parent)
    box.setSpacing(gap)
    box.setContentsMargins(pad, pad, pad, pad)
    return box


def label(text, size=14, color=INK, weight=500, center=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setStyleSheet(f"color:{color}; font-size:{size}px; font-weight:{weight};")
    if center:
        w.setAlignment(CENTER)
    return w


def button(text, action):
    w = QPushButton(text)
    w.clicked.connect(action)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    return w


def card(name="card"):
    frame = QFrame()
    frame.setObjectName(name)
    return frame


def logo():
    pix = QPixmap(80, 80)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(MINT))
    p.drawRoundedRect(0, 0, 80, 80, 22, 22)
    p.setPen(QPen(QColor("#08221e"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for i, h in enumerate((7, 16, 25, 13, 6)):
        p.drawLine(18 + 11 * i, 40 - h, 18 + 11 * i, 40 + h)
    p.end()
    return pix


class Meter(QWidget):
    """Pre-fader input or post-limiter output, with a short peak hold."""

    def __init__(self, color):
        super().__init__()
        self.color = color
        self.setMinimumSize(60, 130)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.value = self.held = 0
        self.hold_until = self.clip_until = 0

    def sample(self, peak):
        now = time.monotonic()
        db = 20 * math.log10(max(1, peak) / 32768)
        value = max(0, min(1, (db + 60) / 60))
        self.value = max(value, self.value - 0.065)
        if value >= self.held or now > self.hold_until:
            self.held = value
            self.hold_until = now + 0.65
        if peak >= 32767:
            self.clip_until = now + 1
        if peak < 0:
            self.value = self.held = self.clip_until = 0
        self.update()
        return "CLIP" if now < self.clip_until else ("—" if db < -60 else f"{db:.0f} dBFS")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        h = self.height() - 18
        width = min(self.width() - 34, 38)
        x = self.width() - width
        font = QFont(self.font())
        font.setPixelSize(11)
        p.setFont(font)
        for tick in (0, 6, 12, 24, 36, 48, 60):
            p.setPen(QColor(FAINT))
            p.drawText(0, int(13 + h * tick / 60), str(-tick))
        p.setPen(Qt.PenStyle.NoPen)
        count = min(42, max(20, int(h / 6)))
        for i in range(count):
            level = (i + 1) / count
            color = RED if level > 0.95 else GOLD if level > 0.8 else self.color
            if level > self.value and not (
                self.held > 0 and i == min(count - 1, int(self.held * count))
            ):
                color = "#303b4e"
            p.setBrush(QColor(color))
            p.drawRoundedRect(
                QRectF(x, 9 + h * (1 - level), width, max(2, h / count - 1.6)), 1.3, 1.3
            )


class Fader(QSlider):
    """Fixed-width control with the same geometry on Ubuntu and test hosts."""

    def __init__(self, accent):
        super().__init__(V)
        self.accent = accent
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedWidth(54)
        self.setMinimumHeight(130)

    def set_position(self, y):
        value = (self.height() - 14 - y) / max(1, self.height() - 28)
        self.setValue(round(value * self.maximum()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self.set_position(event.position().y())

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self.set_position(event.position().y())

    def mouseReleaseEvent(self, event):
        self.setSliderDown(False)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = self.width() / 2
        span = self.height() - 28
        y = 14 + span * (1 - self.value() / self.maximum())
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(21):
            length = 9 if i % 5 == 0 else 5
            p.setBrush(QColor("#52627b" if i % 5 == 0 else "#374456"))
            p.drawRect(QRectF(x - 10 - length, 14 + span * i / 20, length, 1))
            p.drawRect(QRectF(x + 10, 14 + span * i / 20, length, 1))
        p.setBrush(QColor("#090e16"))
        p.drawRoundedRect(QRectF(x - 4, 10, 8, span + 8), 4, 4)
        p.setBrush(QColor(self.accent if self.isEnabled() else FAINT))
        p.drawRoundedRect(QRectF(x - 2, y, 4, span + 16 - y), 2, 2)
        if self.hasFocus():
            p.setPen(QPen(QColor(self.accent), 2))
        p.setBrush(QColor("#dce5f2" if self.isEnabled() else FAINT))
        p.drawRoundedRect(QRectF(x - 21, y - 12, 42, 24), 5, 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#283446"))
        p.drawRoundedRect(QRectF(x - 17, y - 1.5, 34, 3), 1, 1)


class Strip(QFrame):
    def __init__(self, index, accent, send):
        super().__init__()
        self.index, self.send = index, send
        self.master = index == 0
        self.setObjectName("master" if self.master else "card")
        self.setMinimumWidth(168)
        box = layout(self, True, 7, 15)
        title = layout()
        name = "MASTER" if self.master else f"MIC  {index:02d}"
        title.addWidget(label(name, 16, accent, 700))
        self.dot = label("●", 15, FAINT)
        title.addStretch()
        title.addWidget(self.dot)
        box.addLayout(title)
        self.source = label("Stereo output" if self.master else "Waiting for phone", 13, MUTED)
        box.addWidget(self.source)
        box.addSpacing(3)
        stage = layout(gap=14)
        self.meter = Meter(accent)
        self.meter.setToolTip(
            "After master volume and limiting"
            if self.master
            else "Phone input before channel gain and mute"
        )
        stage.addStretch()
        stage.addWidget(self.meter, 3)
        self.fader = Fader(accent)
        self.fader.setRange(0, 100 if self.master else 150)
        self.fader.setPageStep(5)
        self.fader.setAccessibleName(name + " volume")
        stage.addWidget(self.fader)
        stage.addStretch()
        box.addLayout(stage, 1)
        values = layout()
        self.level = label("—", 13, MUTED)
        self.volume = label("", 17, INK, 700)
        values.addWidget(self.level)
        values.addStretch()
        values.addWidget(self.volume)
        box.addLayout(values)
        self.health = label("", 12, MUTED)
        box.addWidget(self.health)
        self.mute = button("", self.toggle)
        self.mute.setAccessibleName(name + " mute or unmute")
        self.mute.setMinimumHeight(26)
        box.addWidget(self.mute)
        self.muted = None
        self.fader.valueChanged.connect(self.adjust)
        self.last_drop = 0
        self.alert_until = 0
        self.pending_until = 0
        self.sync(25 if self.master else 75, self.master, True)

    def adjust(self, value):
        self.volume.setText(f"{value}%")
        self.pending_until = time.monotonic() + 0.22
        self.send(f"v {value}" if self.master else f"c {self.index} {value}")

    def toggle(self):
        cmd = "u" if self.muted else "m"
        self.send(cmd if self.master else f"c {self.index} {cmd}")

    def sync(self, gain, muted, reset=False):
        if reset or (not self.fader.isSliderDown() and time.monotonic() >= self.pending_until):
            self.fader.blockSignals(True)
            self.fader.setValue(gain)
            self.fader.blockSignals(False)
            self.volume.setText(f"{gain}%")
        if self.muted != muted:
            self.muted = muted
            self.mute.setText(("Unmute" if muted else "Mute") + (" master" if self.master else ""))
            color = (MINT if muted else RED) if self.master else (RED if muted else None)
            self.mute.setStyleSheet(
                ""
                if not color
                else f"QPushButton:enabled {{color:#091520;background:{color};border-color:{color};}}"
                "QPushButton:focus {border:2px solid white;}"
            )
        if reset:
            self.last_drop = self.alert_until = 0
            self.source.setText("Stereo output" if self.master else "Waiting for phone")
            self.health.setText("Output muted" if self.master else "No signal")
            self.read(-1, False)

    def read(self, peak, active):
        self.level.setText(self.meter.sample(peak))
        clipped = self.level.text() == "CLIP"
        if clipped != self.level.property("clipped"):
            self.level.setProperty("clipped", clipped)
            self.level.setStyleSheet(f"color:{RED if clipped else MUTED};font-size:13px;")
        color = FAINT if not active else RED if self.muted else MINT
        self.dot.setStyleSheet(f"color:{color};font-size:15px;")

    def channel(self, data):
        self.sync(data["gain"], bool(data["muted"]))
        active = data["active"]
        self.read(data["peak"] if active else -1, active)
        self.source.setText(data["ip"] if active else "Waiting for phone")
        self.health.setText(
            f'{data["depth"]/48:.1f} ms  ·  {data["loss"]:.2f}% gaps' if active else "No signal"
        )
        count = data["empty"] + data["skipped"] + data["full"]
        if count > self.last_drop and active:
            self.alert_until = time.monotonic() + 2
        self.last_drop = count
        if active and time.monotonic() < self.alert_until:
            self.health.setText("Queue interruption")
            self.health.setStyleSheet(f"color:{GOLD};font-size:12px;")
        else:
            self.health.setStyleSheet(f"color:{MUTED};font-size:12px;")
        self.health.setToolTip("Current queue depth and sequence gaps. See details for counters.")


class Mixer(QMainWindow):
    def __init__(self, args, engine=ENGINE, autostart=True):
        super().__init__()
        self.args = args
        self.engine = engine
        self.setWindowTitle("RoomMic  ·  Receiver")
        self.setWindowIcon(QIcon(logo()))
        self.resize(1180, 760)
        self.setMinimumSize(740, 510)
        self.proc = None
        self.room = ""
        self.hidden = False
        self.stopping = False
        self.last_rx = 0
        self.last_callback = 0
        self.callbacks = 0
        self.target_hold = 0
        area = QScrollArea()
        area.setWidgetResizable(True)
        self.setCentralWidget(area)
        page = QWidget()
        page.setObjectName("page")
        area.setWidget(page)
        body = layout(page, True, 13, 21)
        top = layout(gap=13)
        icon = QLabel()
        icon.setPixmap(
            logo().scaled(
                38,
                38,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        top.addWidget(icon)
        top.addWidget(label("RoomMic", 26, INK, 700))
        top.addWidget(label("RECEIVER", 12, MUTED, 600))
        top.addStretch()
        self.status = label("")
        top.addWidget(self.status)
        self.full = button("Full screen", self.fullscreen)
        top.addWidget(self.full)
        self.run = button("Start receiver", self.start_stop)
        top.addWidget(self.run)
        body.addLayout(top)
        self.error = label("", 14, RED)
        self.error.setWordWrap(True)
        self.error.hide()
        body.addWidget(self.error)
        pairing = card("rail")
        row = layout(pairing, gap=18, pad=15)
        codebox = layout(vertical=True, gap=3)
        codebox.addWidget(label("ROOM CODE", 11, MUTED, 700))
        self.code = label("—", 28, MINT, 700)
        self.code.setMinimumWidth(155)
        codebox.addWidget(self.code)
        row.addLayout(codebox)
        self.reveal = button("Hide", self.toggle_code)
        row.addWidget(self.reveal)
        row.addSpacing(14)
        self.info = []
        for title in ("RECEIVER IP", "PHONES", "AUDIO ENGINE"):
            group = layout(vertical=True, gap=8)
            group.addWidget(label(title, 11, MUTED, 700))
            value = label("—", 17, INK, 600)
            self.info.append(value)
            group.addWidget(value)
            row.addLayout(group, 1)
        target_box = layout(vertical=True, gap=4)
        target_box.addWidget(label("QUEUE TARGET", 11, MUTED, 700))
        self.target = QSpinBox()
        self.target.setRange(2, 80)
        self.target.setValue(args.target)
        self.target.setSuffix(" ms")
        self.target.setKeyboardTracking(False)
        self.target.setAccessibleName("Queue target in milliseconds")
        self.target.valueChanged.connect(self.change_target)
        target_box.addWidget(self.target)
        row.addLayout(target_box)
        body.addWidget(pairing)
        strips = layout(gap=12)
        self.strips = [Strip(i + 1, c, self.send) for i, c in enumerate((MINT, BLUE, IRIS, GOLD))]
        self.master = Strip(0, INK, self.send)
        for strip in self.strips:
            strips.addWidget(strip, 1)
        strips.addSpacing(3)
        strips.addWidget(self.master, 1)
        body.addLayout(strips, 1)
        foot = layout(gap=14)
        self.details = button("Show details", self.toggle_details)
        foot.addWidget(self.details)
        self.summary = label("Waiting for PipeWire", 13, MUTED)
        foot.addWidget(self.summary)
        foot.addStretch()
        self.panic = button("Mute all   ·   Esc", self.emergency)
        self.panic.setStyleSheet(
            "QPushButton:enabled {color:#ff939a; border-color:#8f444e; background:#3c202b;}"
        )
        foot.addWidget(self.panic)
        body.addLayout(foot)
        self.detail_box = card("rail")
        detail = layout(self.detail_box, True, 6, 14)
        self.audio = label("", 13, INK)
        detail.addWidget(self.audio)
        self.rows = [label("", 13, MUTED) for _ in range(4)]
        for item in self.rows:
            detail.addWidget(item)
        detail.addWidget(
            label(
                "PipeWire delay is an estimate. Empty and skipped counts include startup and disconnects.",
                12,
                FAINT,
            )
        )
        body.addWidget(self.detail_box)
        self.detail_box.hide()
        self.keys = []
        for key, fn in (("Esc", self.emergency), ("F11", self.fullscreen)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(fn)
            self.keys.append(shortcut)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.watch)
        self.timer.start(300)
        self.reset()
        if autostart:
            QTimer.singleShot(0, self.start_stop)

    def badge(self, text, color):
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{color}; font-weight:700; font-size:13px; padding:6px;")

    def controls(self, on):
        for w in [*self.strips, self.master, self.target, self.reveal, self.panic]:
            w.setEnabled(on)

    def reset(self):
        self.controls(False)
        self.room = ""
        self.code.setText("—")
        self.badge("STOPPED", MUTED)
        self.run.setText("Start receiver")
        self.run.setEnabled(True)
        for w in self.info:
            w.setText("—")
        self.summary.setText("Output off")
        self.audio.setText("Receiver stopped")
        for i, s in enumerate(self.strips):
            s.sync(75, False, True)
            self.rows[i].clear()
        self.master.sync(self.args.master, True, True)

    def fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.full.setText("Full screen")
        else:
            self.showFullScreen()
            self.full.setText("Windowed")

    def toggle_details(self):
        show = self.detail_box.isHidden()
        self.detail_box.setVisible(show)
        self.details.setText("Hide details" if show else "Show details")
        if show:
            QTimer.singleShot(0, lambda: self.centralWidget().ensureWidgetVisible(self.detail_box))

    def toggle_code(self):
        self.hidden = not self.hidden
        self.show_code()

    def show_code(self):
        self.code.setText("•••-•••" if self.hidden else self.room)
        self.reveal.setText("Show" if self.hidden else "Hide")

    def change_target(self, value):
        self.target_hold = time.monotonic() + 0.4
        self.send(f"t {value}")

    def send(self, command):
        if self.proc and self.proc.state() == QProcess.ProcessState.Running and not self.stopping:
            self.proc.write((command + "\n").encode())

    def emergency(self):
        self.send("m")

    def fail(self, message):
        self.error.setText(message)
        self.error.show()

    def start_stop(self):
        if self.proc:
            self.emergency()
            self.send("q")
            self.stopping = True
            self.last_rx = time.monotonic()
            self.run.setEnabled(False)
            self.controls(False)
            self.badge("STOPPING", GOLD)
            return
        self.error.hide()
        self.stopping = False
        self.buffer = bytearray()
        self.errors = ""
        self.last_rx = time.monotonic()
        self.last_callback = 0
        self.callbacks = 0
        p = QProcess(self)
        self.proc = p
        p.readyReadStandardOutput.connect(self.consume)
        p.readyReadStandardError.connect(self.stderr)
        p.finished.connect(self.ended)
        p.errorOccurred.connect(self.process_error)
        self.badge("STARTING", GOLD)
        self.run.setText("Stop receiver")
        options = [
            "--panel",
            "--target",
            str(self.target.value()),
            "--quantum",
            str(self.args.quantum),
            "--master",
            str(self.args.master),
        ]
        if self.args.sink:
            options += ["--sink", self.args.sink]
        if self.args.bind:
            options += ["--bind", self.args.bind]
        if self.args.no_mdns:
            options += ["--no-mdns"]
        p.start(str(self.engine), options)

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.errors = "Cannot start the receiver. Run linux/build.sh in the RoomMic folder, then click Start receiver."
            self.ended(1)

    def stderr(self):
        if self.proc:
            self.errors = (
                self.errors + bytes(self.proc.readAllStandardError()).decode(errors="replace")
            )[-800:]

    def ended(self, code):
        if not self.proc:
            return
        self.stderr()
        self.proc.deleteLater()
        self.proc = None
        self.reset()
        if not self.stopping:
            if "Address already in use" in self.errors:
                self.fail(
                    "Address already in use. Stop the other RoomMic receiver and click Start receiver."
                )
            else:
                self.fail(
                    self.errors.strip()
                    or f"Receiver exited ({code}). Check PipeWire and the selected output."
                )
        self.stopping = False

    def consume(self):
        if not self.proc:
            return
        self.buffer.extend(bytes(self.proc.readAllStandardOutput()))
        while b"\n" in self.buffer:
            line, _, self.buffer = self.buffer.partition(b"\n")
            try:
                data = json.loads(line)
                if "code" in data:
                    self.room = data["code"]
                    self.info[0].setText(data["ip"])
                    self.show_code()
                elif not self.stopping:
                    self.update_panel(data)
            except (KeyError, TypeError, ValueError):
                self.fail("Unexpected receiver response. Rebuild the receiver and restart.")
                self.start_stop()
                break

    def watch(self):
        if not self.proc:
            return
        now = time.monotonic()
        if self.stopping:
            if now - self.last_rx > 2:
                self.proc.kill()
        elif now - self.last_rx > 4:
            self.fail("Receiver stopped responding. Check PipeWire and restart.")
            self.start_stop()
        elif self.room:
            self.send("heartbeat")

    def update_panel(self, d):
        self.last_rx = time.monotonic()
        if d["callbacks"] != self.callbacks:
            self.last_callback = self.last_rx
            self.callbacks = d["callbacks"]
        ready = d["state"] == "streaming" and self.last_rx - self.last_callback < 1
        if d["state"] == "error":
            self.fail(
                self.errors.strip() or "PipeWire output failed. Check the audio device and restart."
            )
            self.start_stop()
            return
        if not self.panic.isEnabled():
            self.controls(True)
        self.master.mute.setEnabled(ready or bool(d["live"]))
        if not ready and d["live"]:
            self.emergency()
        self.badge(
            "OUTPUT LIVE" if ready and d["live"] else "MASTER MUTED" if ready else "OUTPUT IDLE",
            MINT if ready and d["live"] else GOLD,
        )
        active = sum(c["active"] for c in d["channels"])
        self.info[1].setText(f"{active} of 4")
        self.info[2].setText("PipeWire  ·  48 kHz" if ready else "PipeWire  ·  " + d["state"])
        self.master.sync(d["master"], not d["live"])
        self.master.read(d["output"], ready)
        self.master.health.setText("Output muted" if not d["live"] else "Post-limiter")
        if not self.target.hasFocus() and time.monotonic() > self.target_hold:
            self.target.blockSignals(True)
            self.target.setValue(d["target"])
            self.target.blockSignals(False)
        delay = f'{d["delay_us"]/1000:.1f} ms' if ready and d["delay_us"] >= 0 else "—"
        self.summary.setText(
            f'Burst  {d["burst"]} frames      PipeWire est.  {delay}      Rejected  {d["bad"]}'
        )
        self.audio.setText(
            f'Requested {self.args.quantum} frames    ·    Callback gap {d["gap_us"]/1000:.2f} ms    ·    Output request: {self.args.sink or "system default"}'
        )
        for i, c in enumerate(d["channels"]):
            self.strips[i].channel(c)
            self.rows[i].setText(
                f"Mic {i+1}    "
                + (
                    f'{c["frames"]/48:g} ms PCM    ·    Jitter {c["jitter"]:.2f} ms    ·    Late {c["late"]}    ·    Empty {c["empty"]}    ·    Full {c["full"]}    ·    Skipped {c["skipped"]} frames    ·    Trim {c["trim"]} ppm'
                    if c["active"]
                    else "Waiting for phone"
                )
            )

    def closeEvent(self, event):
        if self.proc:
            p = self.proc
            self.emergency()
            self.send("q")
            self.stopping = True
            if not p.waitForFinished(1200):
                p.kill()
                p.waitForFinished(500)
        event.accept()


def options():
    parser = argparse.ArgumentParser(description="RoomMic desktop mixer")
    parser.add_argument("--quantum", type=int, choices=[64, 96, 128, 256, 512], default=128)
    parser.add_argument("--target", type=int, default=12)
    parser.add_argument("--master", type=int, default=25)
    parser.add_argument("--bind")
    parser.add_argument("--sink")
    parser.add_argument("--no-mdns", action="store_true")
    parser.add_argument("--fullscreen", action="store_true")
    result = parser.parse_args()
    if not 2 <= result.target <= 80 or not 1 <= result.master <= 100:
        parser.error("Choose target 2–80 ms and master 1–100 percent.")
    return result


if __name__ == "__main__":
    args = options()
    app = QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Mixer(args)
    window.show()
    if args.fullscreen:
        window.fullscreen()
    sys.exit(app.exec())
