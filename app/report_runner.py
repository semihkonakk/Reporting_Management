"""Tek tuşla rapor: ham datadaki son kaynaklarla, soru sormadan raporu üretir."""
from __future__ import annotations

import datetime as dt

from PySide6.QtWidgets import QMessageBox

from . import busy, services


def run_report(parent, ctx, script_id: int, day: dt.date | None = None) -> int | None:
    """day verilmezse bugün için çalışır. Geçmiş bir gün verilirse Masaüstünden dosya alınmaz; o güne ait
    (ya da öncesindeki en yeni) yüklenmiş ham datalar kullanılır."""
    from .dialogs import ScriptRunDialog, SourceMapDialog
    db = ctx.db
    rdef = next((d for d in services.report_defs(db) if d["script_id"] == script_id), None)
    if rdef is None:
        return None
    today = dt.date.today()
    day = day or today
    past = day < today

    # 0) Girdi -> kaynak eşleşmesi yoksa bir kez sor (hatırlanır)
    if any(not i["source_id"] or not db.source(i["source_id"]) for i in rdef["inputs"]):
        if SourceMapDialog(db, rdef, parent).exec() != SourceMapDialog.DialogCode.Accepted:
            return None
        ctx.changed.emit()

    # 1) Ham data eksik ya da masaüstünde daha yenisi varsa kendiliğinden içe aktar (yalnızca bugün için)
    imported = []
    if not past:
        try:
            imported = services.auto_import(db, rdef, prefetch=lambda p, h: busy.read(parent, p, header=h))
        except Exception as e:  # noqa
            QMessageBox.warning(parent, "Ham data alınamadı", str(e))
    if imported:
        ctx.changed.emit()

    if past:
        latest = {i["ad"]: services.dataset_for_day(db, i["source_id"], day) for i in rdef["inputs"]}
    else:
        latest = {i["ad"]: services.latest_for_source(db, i["source_id"]) for i in rdef["inputs"]}
    missing = [f"{i.get('etiket') or i['ad']}  (kaynak: {db.source(i['source_id'])['name']})"
               for i in rdef["inputs"] if latest[i["ad"]] is None]
    if missing:
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(rdef["name"])
        box.setText("Şu ham datalar bulunamadı:\n• " + "\n• ".join(missing))
        box.setInformativeText(
            f"{day:%d.%m.%Y} tarihine ait ham data yüklenmemiş. Ham Data ekranından o günün dosyalarını yükleyin."
            if past else f"Dosyaları {services.search_folder(db)} klasörüne koyun ya da Ham Data ekranından yükleyin.")
        go = box.addButton("Ham Data'ya git", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Kapat", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is go:
            ctx.navigate.emit("raw", None)
        return None

    # 2) Rapor gününe göre eski kalan kaynak varsa tek seferlik uyarı. Dosya adında tarih varsa (ör. _20261217)
    #    o tarihe, yoksa dosyanın kaydedilme gününe bakılır.
    old = []
    for i in rdef["inputs"]:
        d = latest[i["ad"]]
        if services.is_stale(d, day):
            when, from_name = services.data_date(d)
            old.append(f"{i.get('etiket') or i['ad']}: {when:%d.%m.%Y}" + ("" if from_name else " (dosya tarihi)"))
    gun = "bugünün" if not past else f"{day:%d.%m.%Y} tarihinin"
    if old and QMessageBox.question(
            parent, rdef["name"], f"Bu ham datalar {gun} değil:\n• " + "\n• ".join(old) + "\n\nYine de devam edilsin mi?"
    ) != QMessageBox.StandardButton.Yes:
        return None

    # 3) Aynı gün için rapor varsa yenisiyle değiştir
    prev = services.find_today_report(db, rdef["name"], day)
    if prev and QMessageBox.question(
            parent, rdef["name"], ("Bugün" if not past else f"{day:%d.%m.%Y}") +
            " için bu rapor zaten oluşturulmuş. Yenisiyle değiştirilsin mi?"
    ) != QMessageBox.StandardButton.Yes:
        return None

    kw = dict(name=rdef["name"], period=rdef["period"], category=rdef["category"], status="tamamlandi",
              author=db.get("user_name"), report_date=day)
    named = {ad: d["file_path"] for ad, d in latest.items()}
    dlg = ScriptRunDialog(db, script_id, None, kw, parent, named_inputs=named)
    dlg.exec()
    if dlg.created_id:
        if prev and not services.delete_report(db, prev["id"], True):
            QMessageBox.information(parent, rdef["name"], "Eski rapor kaydı kaldırıldı ama dosyası Excel'de açık "
                                    f"olduğu için silinemedi:\n{prev['file_path']}")
        ctx.changed.emit()
    return dlg.created_id
