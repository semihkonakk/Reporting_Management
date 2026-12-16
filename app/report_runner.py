"""Tek tuşla rapor: ham datadaki son kaynaklarla, soru sormadan raporu üretir."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from . import services


def run_report(parent, ctx, script_id: int) -> int | None:
    from .dialogs import ScriptRunDialog, SourceMapDialog
    db = ctx.db
    rdef = next((d for d in services.report_defs(db) if d["script_id"] == script_id), None)
    if rdef is None:
        return None
    today = dt.date.today()

    # 0) Girdi -> kaynak eşleşmesi yoksa bir kez sor (hatırlanır)
    if any(not i["source_id"] or not db.source(i["source_id"]) for i in rdef["inputs"]):
        if SourceMapDialog(db, rdef, parent).exec() != SourceMapDialog.DialogCode.Accepted:
            return None
        ctx.changed.emit()

    # 1) Ham data eksik ya da masaüstünde daha yenisi varsa kendiliğinden içe aktar
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        imported = services.auto_import(db, rdef)
    except Exception as e:  # noqa
        imported = []
        QApplication.restoreOverrideCursor()
        QMessageBox.warning(parent, "Ham data alınamadı", str(e))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    finally:
        QApplication.restoreOverrideCursor()
    if imported:
        ctx.changed.emit()

    latest = {i["ad"]: services.latest_for_source(db, i["source_id"]) for i in rdef["inputs"]}
    missing = [f"{i.get('etiket') or i['ad']}  (kaynak: {db.source(i['source_id'])['name']})"
               for i in rdef["inputs"] if latest[i["ad"]] is None]
    if missing:
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(rdef["name"])
        box.setText("Şu ham datalar bulunamadı:\n• " + "\n• ".join(missing))
        box.setInformativeText(f"Dosyaları {services.search_folder(db)} klasörüne koyun ya da Ham Data ekranından yükleyin.")
        go = box.addButton("Ham Data'ya git", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Kapat", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is go:
            ctx.navigate.emit("raw", None)
        return None

    # 2) Bugün yüklenmemiş (eski) kaynak varsa tek seferlik uyarı
    old = []
    for i in rdef["inputs"]:
        d = latest[i["ad"]]
        t = dt.datetime.fromtimestamp(d["file_mtime"]) if d["file_mtime"] else dt.datetime.fromisoformat(d["imported_at"])
        if t.date() < today:
            old.append(f"{i.get('etiket') or i['ad']}: {t:%d.%m.%Y}")
    if old and QMessageBox.question(
            parent, rdef["name"], "Bu ham datalar bugünün değil:\n• " + "\n• ".join(old) + "\n\nYine de devam edilsin mi?"
    ) != QMessageBox.StandardButton.Yes:
        return None

    # 3) Aynı gün için rapor varsa yenisiyle değiştir
    prev = services.find_today_report(db, rdef["name"], today)
    if prev and QMessageBox.question(
            parent, rdef["name"], "Bugün için bu rapor zaten oluşturulmuş. Yenisiyle değiştirilsin mi?"
    ) != QMessageBox.StandardButton.Yes:
        return None

    kw = dict(name=rdef["name"], period=rdef["period"], category=rdef["category"], status="tamamlandi",
              author=db.get("user_name"), report_date=today)
    named = {ad: d["file_path"] for ad, d in latest.items()}
    dlg = ScriptRunDialog(db, script_id, None, kw, parent, named_inputs=named)
    dlg.exec()
    if dlg.created_id:
        if prev:
            services.delete_report(db, prev["id"], True)
        ctx.changed.emit()
    return dlg.created_id
