"""Sayfa tabanı ve ortak rapor tablosu."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QMenu, QMessageBox, QScrollArea, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import services, theme, utils
from ..db import PERIODS, STATUSES, Database
from ..dialogs import EditReportDialog, ask_export_path
from ..widgets import Badge, actions_cell, fit_widget_columns, icon_button, label


class Ctx(QObject):
    """Sayfalar arası paylaşılan durum."""
    changed = Signal()          # veri değişti, her şeyi yenile
    navigate = Signal(str, object)  # sayfa anahtarı, parametre
    toast = Signal(str)         # kısa bildirim kutucuğu

    def __init__(self, db: Database):
        super().__init__()
        self.db = db


class Page(QWidget):
    title = ""

    def __init__(self, ctx: Ctx):
        super().__init__()
        self.ctx = ctx
        self.db = ctx.db
        self.setObjectName("page")
        self.search_text = ""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("content")
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(26, 22, 26, 26)
        self.body.setSpacing(18)
        self.scroll.setWidget(inner)
        outer.addWidget(self.scroll)

    def header(self, title: str, subtitle: str = "", crumb: str | None = None):
        box = QVBoxLayout()
        box.setSpacing(2)
        if crumb:
            self.crumb_lbl = label(crumb, "crumb")
            self.crumb_lbl.setTextFormat(Qt.TextFormat.RichText)
            box.addWidget(self.crumb_lbl)
            box.addSpacing(6)
        self.title_lbl = label(title, "h1")
        self.sub_lbl = label(subtitle, "sub")
        box.addWidget(self.title_lbl)
        box.addWidget(self.sub_lbl)
        self.body.addLayout(box)

    # alt sınıflar uygular
    def refresh(self): ...

    def set_search(self, text: str):
        self.search_text = text
        self.refresh()

    def export_frame(self) -> tuple[pd.DataFrame, str] | None:
        return None


# ---------------------------------------------------------------------- rapor tablosu
REPORT_HEADERS = ["Rapor Adı", "Kategori", "Dönem", "Hazırlayan", "Tarih", "Dosya", "Durum", "İşlemler"]


def reports_to_frame(rows) -> pd.DataFrame:
    return pd.DataFrame([{
        "Rapor Adı": r["name"], "Kategori": r["category"], "Dönem": PERIODS.get(r["period"], r["period"]),
        "Hazırlayan": r["author"], "Rapor Tarihi": utils.fmt_dt(r["report_date"]),
        "Oluşturma": utils.fmt_dt(r["created_at"], True), "Dosya Türü": r["file_type"],
        "Boyut": utils.fmt_size(r["size_bytes"]), "Durum": STATUSES.get(r["status"], r["status"]),
    } for r in rows], columns=["Rapor Adı", "Kategori", "Dönem", "Hazırlayan", "Rapor Tarihi",
                               "Oluşturma", "Dosya Türü", "Boyut", "Durum"])


def _item(text: str, muted=False) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    if muted:
        it.setForeground(Qt.GlobalColor.darkGray)
    return it


def open_report(page: QWidget, db: Database, rid: int):
    r = db.report(rid)
    if not r["file_path"] or not Path(r["file_path"]).exists():
        QMessageBox.warning(page, "Dosya yok", "Rapor dosyası bulunamadı:\n" + (r["file_path"] or "-"))
        return
    utils.open_path(r["file_path"])


def export_report(page: QWidget, db: Database, rid: int):
    r = db.report(rid)
    allow_excel = utils.file_kind(r["file_path"]) in ("Excel", "CSV")
    dst = ask_export_path(page, r["name"], allow_excel)
    if not dst:
        return
    try:
        services.export_report_file(db, rid, dst)
    except Exception as e:  # noqa
        QMessageBox.critical(page, "Dışa aktarılamadı", str(e))
        return
    utils.open_path(Path(dst).parent)


def fill_report_table(table: QTableWidget, rows, ctx: Ctx, page: QWidget, archived=False, columns=None):
    """columns: gösterilecek sütun adları (REPORT_HEADERS alt kümesi)."""
    columns = columns or REPORT_HEADERS
    table.setRowCount(0)
    db = ctx.db
    for r in rows:
        i = table.rowCount()
        table.insertRow(i)
        values = {
            "Rapor Adı": r["name"], "Kategori": r["category"] or "-",
            "Dönem": PERIODS.get(r["period"], r["period"]), "Hazırlayan": r["author"] or "-",
            "Tarih": utils.fmt_dt(r["report_date"]),
            "Saat": utils.fmt_dt(r["created_at"], True)[-5:],
            "Arşiv Tarihi": utils.fmt_dt(r["archived_at"]),
            "Dosya": f"{r['file_type'] or '-'} ({utils.fmt_size(r['size_bytes'])})",
            "Boyut": utils.fmt_size(r["size_bytes"]),
        }
        for c, h in enumerate(columns):
            if h == "Durum":
                table.setCellWidget(i, c, Badge("arsiv", "Arşivlendi") if archived else Badge(r["status"]))
            elif h == "İşlemler":
                rid = r["id"]
                btns = [icon_button("eye", "Aç"), icon_button("download", "Excel/PDF olarak dışa aktar")]
                btns[0].clicked.connect(lambda _=False, x=rid: open_report(page, db, x))
                btns[1].clicked.connect(lambda _=False, x=rid: export_report(page, db, x))
                if archived:
                    b = icon_button("restore", "Arşivden geri al")
                    b.clicked.connect(lambda _=False, x=rid: archive_action(page, ctx, x, restore=True))
                    btns.append(b)
                else:
                    b = icon_button("archive", "Arşivle")
                    b.clicked.connect(lambda _=False, x=rid: archive_action(page, ctx, x))
                    e = icon_button("pencil", "Düzenle")
                    e.clicked.connect(lambda _=False, x=rid: edit_report(page, ctx, x))
                    btns += [b, e]
                d = icon_button("trash", "Sil", theme.RED)
                d.clicked.connect(lambda _=False, x=rid: delete_report(page, ctx, x))
                btns.append(d)
                table.setCellWidget(i, c, actions_cell(btns))
            else:
                it = _item(values.get(h, ""))
                it.setData(Qt.ItemDataRole.UserRole, r["id"])
                table.setItem(i, c, it)
    fit_widget_columns(table)
    table.setFixedHeight(min(56 + 44 * max(len(rows), 1), 56 + 44 * 12))


def archive_action(page, ctx: Ctx, rid: int, restore: bool = False):
    try:
        (services.restore_report if restore else services.archive_report)(ctx.db, rid)
    except services.FileInUseError as e:
        QMessageBox.warning(page, "Dosya açık", str(e))
        return
    ctx.changed.emit()
    ctx.toast.emit("Arşivden geri alındı" if restore else "Arşivlendi")


def edit_report(page, ctx: Ctx, rid: int):
    if EditReportDialog(ctx.db, rid, page).exec() == QDialog.DialogCode.Accepted:
        ctx.changed.emit()


def delete_report(page, ctx: Ctx, rid: int):
    r = ctx.db.report(rid)
    box = QMessageBox(page)
    box.setWindowTitle("Raporu sil")
    box.setText(f"“{r['name']}” kaydı silinsin mi?")
    box.setInformativeText("Dosyayı da diskten silmek isterseniz 'Dosyayla birlikte sil' seçin.")
    only = box.addButton("Yalnızca kaydı sil", QMessageBox.ButtonRole.AcceptRole)
    with_file = box.addButton("Dosyayla birlikte sil", QMessageBox.ButtonRole.DestructiveRole)
    box.addButton("Vazgeç", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    if box.clickedButton() in (only, with_file):
        ok = services.delete_report(ctx.db, rid, box.clickedButton() is with_file)
        ctx.changed.emit()
        if not ok:
            QMessageBox.warning(page, "Dosya silinemedi",
                                "Kayıt silindi ama dosya Excel'de ya da başka bir programda açık olduğu için diskten "
                                f"silinemedi:\n{r['file_path']}")


def attach_context_menu(table: QTableWidget, page, ctx: Ctx, archived=False):
    table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def menu(pos):
        it = table.itemAt(pos)
        if not it:
            return
        rid = table.item(it.row(), 0).data(Qt.ItemDataRole.UserRole)
        m = QMenu(table)
        m.addAction("Aç", lambda: open_report(page, ctx.db, rid))
        m.addAction("Dosya konumunu aç", lambda: utils.open_path(Path(ctx.db.report(rid)["file_path"]).parent))
        m.addAction("Dışa aktar (Excel/PDF)…", lambda: export_report(page, ctx.db, rid))
        if not archived:
            m.addAction("Düzenle…", lambda: edit_report(page, ctx, rid))
            st = m.addMenu("Durumu değiştir")
            for k, v in STATUSES.items():
                st.addAction(v, lambda k=k: (ctx.db.update_report(rid, status=k), ctx.changed.emit()))
            m.addAction("Arşivle", lambda: archive_action(page, ctx, rid))
        else:
            m.addAction("Arşivden geri al", lambda: archive_action(page, ctx, rid, restore=True))
        m.addSeparator()
        m.addAction("Sil…", lambda: delete_report(page, ctx, rid))
        m.exec(table.viewport().mapToGlobal(pos))

    table.customContextMenuRequested.connect(menu)
    table.cellDoubleClicked.connect(
        lambda r, _c: open_report(page, ctx.db, table.item(r, 0).data(Qt.ItemDataRole.UserRole)))
