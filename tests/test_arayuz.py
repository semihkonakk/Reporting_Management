"""Pencere davranışları (ekransız Qt ile)."""
import datetime as dt
import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _spin(app, sec):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


def test_esc_betigi_durdurur_ve_rapor_kaydetmez(app, db, tmp_path, monkeypatch):
    from app import dialogs
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    slow = tmp_path / "yavas.py"
    slow.write_text("import sys, time\ntime.sleep(2)\nopen(sys.argv[2], 'w').write('x')\n")
    sid = db.add_script(name="Yavas", path=str(slow), period="gunluk")
    db.set("python_path", sys.executable)
    parent = QWidget()
    dlg = dialogs.ScriptRunDialog(db, sid, None, dict(name="Yavas", period="gunluk", category="Genel",
                                                      status="taslak", author="", report_date=dt.date.today()), parent)
    QTimer.singleShot(300, dlg.reject)
    assert dlg.exec() == 0
    _spin(app, 3)
    assert db.reports() == []


def test_guncelleme_penceresi_denetim_surerken_kapatilabilir(app, monkeypatch):
    from app import updater
    monkeypatch.setattr(updater._Worker, "check", lambda self: (time.sleep(1), {"count": 0})[1])
    d = updater.UpdateDialog(None)
    QTimer.singleShot(100, d.reject)
    d.exec()
    d.deleteLater()
    _spin(app, 0.3)
    updater.wait_all(3000)
    _spin(app, 0.3)
    assert not updater.busy()


def test_guncelleme_uygulanirken_pencere_kapanmaz(app, monkeypatch):
    from app import updater
    monkeypatch.setattr(updater._Worker, "apply", lambda self: (time.sleep(0.5), {"ok": True})[1])
    d = updater.UpdateDialog(None, {"count": 1, "log": "", "branch": "main", "deps": False})
    d._apply()
    d.reject()
    assert d.isVisible() or d._applying
    updater.wait_all(3000)
    _spin(app, 0.3)
    assert not d._applying
