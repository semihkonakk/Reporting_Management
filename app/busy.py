"""Uzun dosya okumalarını arka planda çalıştırır; pencere donmaz, gerekirse "okunuyor" penceresi görünür.

Arka plandaki iş yalnızca dosya okur (veritabanına dokunmaz). Okunan tablo utils önbelleğine girer;
ardından ana iş parçacığındaki normal kod aynı dosyayı önbellekten anında alır.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication, QProgressDialog

from . import utils

_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="okuma")


def run(parent, text: str, fn, *args, **kw):
    """fn(*args, **kw) işini arka planda çalıştırır, bitene kadar arayüzü canlı tutar ve sonucunu döndürür.
    İş hata verirse aynı hata burada yükselir. 400 ms'den uzun sürerse bekleme penceresi gösterilir."""
    fut = _POOL.submit(fn, *args, **kw)
    if fut.done():
        return fut.result()
    loop = QEventLoop()
    dlg = QProgressDialog(text, None, 0, 0, parent)
    dlg.setWindowTitle("Lütfen bekleyin")
    dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
    dlg.setMinimumDuration(0)
    dlg.setCancelButton(None)
    dlg.setAutoClose(False)
    dlg.hide()
    show = QTimer()
    show.setSingleShot(True)
    show.timeout.connect(lambda: (not fut.done()) and dlg.show())
    show.start(400)
    poll = QTimer()
    poll.timeout.connect(lambda: fut.done() and loop.quit())
    poll.start(30)
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        if not fut.done():
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    finally:
        QApplication.restoreOverrideCursor()
        poll.stop()
        show.stop()
        dlg.close()
        dlg.deleteLater()
    return fut.result()


def read(parent, path: str, sheet: str | None = None, header: int = 0, all_sheets: bool = False) -> None:
    """Dosyayı arka planda okuyup önbelleğe alır. Hata olursa sessizce geçer; asıl okuma hatayı gösterir."""
    if not path or not Path(path).exists():
        return
    name = Path(path).name
    try:
        if all_sheets:
            run(parent, f"{name} okunuyor…", utils.read_all_sheets, path, header=header)
        else:
            run(parent, f"{name} okunuyor…", utils.read_table, path, sheet, header=header)
    except Exception:  # noqa
        pass


def dataset(parent, db, did) -> None:
    d = db.dataset(did)
    if d:
        read(parent, d["file_path"], d["sheet"], max((d["header_row"] or 1) - 1, 0))


def refdata(parent, db, rid) -> None:
    r = db.refdata(rid)
    if r:
        read(parent, r["path"], header=max((r["header_row"] or 1) - 1, 0), all_sheets=True)
