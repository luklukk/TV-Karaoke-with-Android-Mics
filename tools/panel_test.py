"""Run with Qt offscreen and the compiled panel_fixture binary."""

from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "linux"))
from gui import QApplication, Mixer, STYLE, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtCore import QPoint

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
args = SimpleNamespace(master=25, target=12, quantum=128, bind=None, sink=None, no_mdns=True)
engine = ROOT / ".tools/panel-fixture"
window = Mixer(args, engine)
window.show()


def expect(predicate):
    for i in range(100):
        QTest.qWait(30)
        if predicate():
            return
    raise AssertionError(window.error.text() or window.status.text())


expect(lambda: window.info[1].text() == "3 of 4")
assert window.master.muted and window.master.level.text() == "—"
window.reveal.click()
assert "K7P" not in window.code.text()
window.reveal.click()
assert "K7P" in window.code.text()
window.strips[1].mute.click()
expect(lambda: window.strips[1].muted)
window.master.mute.click()
expect(lambda: window.status.text() == "OUTPUT LIVE" and window.master.level.text() != "—")
fader = window.strips[0].fader
QTest.mouseClick(fader, Qt.MouseButton.LeftButton, pos=QPoint(26, 14))
expect(lambda: fader.value() == 150)
QTest.keyClick(fader, Qt.Key.Key_Down)
assert fader.value() == 149
window.strips[0].fader.setValue(92)
window.target.setValue(16)
QTest.qWait(600)
assert window.strips[0].fader.value() == 92 and window.target.value() == 16
QTest.qWait(1750)
window.grab().save(str(ROOT / ".tools/gui.png"))
window.details.click()
window.resize(1280, 720)
QTest.qWait(160)
window.grab().save(str(ROOT / ".tools/details.png"))
QTest.keyClick(window, Qt.Key.Key_Escape)
expect(lambda: window.master.muted)
window.run.click()
expect(lambda: window.proc is None)
assert not window.master.isEnabled() and window.code.text() == "—"
window.run.click()
expect(lambda: window.info[1].text() == "3 of 4")
assert window.master.muted
window.run.click()
expect(lambda: window.proc is None)
args.bind = "192.168.1.1"
window.run.click()
expect(lambda: window.proc is None and window.error.isVisible())
assert "Address already in use" in window.error.text()
args.bind = None
window.run.click()
expect(lambda: window.info[1].text() == "3 of 4")
proc = window.proc
window.close()
assert not proc.processId()
bad = Mixer(args, ROOT / ".tools/non-existent")
bad.show()
expect(lambda: bad.error.isVisible() and bad.proc is None)
assert "Cannot start" in bad.error.text()
bad.close()
print("Qt mixer integration passed")
