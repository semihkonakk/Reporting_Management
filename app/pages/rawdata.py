"""Ham Data ekranı: Excel/CSV yükleme, önizleme, rapora dönüştürme."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QInputDialog, QMessageBox,
                               QPushButton, QTableView, QTableWidgetItem)

from .. import services, theme, utils
from ..dialogs import NewReportDialog, ask_export_path
from ..icons import icon
from ..widgets import (Card, DataFrameModel, EmptyState, SearchBox, actions_cell, fit_widget_columns,
                       icon_button, label, make_table, setup_view)
from .base import Page

COLS = ["Veri Seti", "Satır", "Sütun", "Boyut", "Yüklenme", "İşlemler"]


def import_dialog(parent, ctx) -> int | None:
    paths, _ = QFileDialog.getOpenFileNames(parent, "Ham data yükle", "",
                                            "Veri dosyaları (*.xlsx *.xlsm *.xls *.csv);;Tümü (*)")
    last = None
    for p in paths:
        sheets = utils.sheet_names(p)
        chosen = [None]
        if len(sheets) > 1:
            items = ["Tüm sayfalar (ayrı veri setleri)"] + sheets
            s, ok = QInputDialog.getItem(parent, "Sayfa seçin", f"{Path(p).name} içinden hangi sayfa?", items, 0, False)
            if not ok:
                continue
            chosen = sheets if s == items[0] else [s]
        elif sheets:
            chosen = [sheets[0]]
        for s in chosen:
            try:
                last = services.import_dataset(ctx.db, p, s, Path(p).stem + (f" · {s}" if len(sheets) > 1 else ""))
            except Exception as e:  # noqa
                QMessageBox.critical(parent, "Yüklenemedi", f"{Path(p).name}: {e}")
    if last:
        ctx.changed.emit()
    return last


class RawDataPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.current: int | None = None
        self.df = pd.DataFrame()
        self.header("Ham Data", "Excel ve CSV kaynaklarınızı yükleyin, inceleyin ve rapora dönüştürün")

        self.list_card = Card("Veri Setleri")
        up = QPushButton("Ham Data Yükle")
        up.setObjectName("primary")
        up.setIcon(icon("upload", "white", 15))
        up.clicked.connect(lambda: self._import())
        self.list_card.header.addWidget(up)
        self.table = make_table(COLS)
        self.table.cellClicked.connect(lambda r, _c: self.show_dataset(self.table.item(r, 0).data(Qt.ItemDataRole.UserRole)))
        self.empty = EmptyState("database", "Henüz veri seti yok",
                                "Excel (.xlsx, .xls) veya CSV dosyalarınızı yükleyin. Dosyanın bir kopyası uygulama klasöründe saklanır.")
        self.list_card.lay.addWidget(self.table)
        self.list_card.lay.addWidget(self.empty)
        self.body.addWidget(self.list_card)

        self.prev_card = Card("Önizleme")
        self.filter = SearchBox("Satırlarda ara…", 260)
        self.prev_card.header.addWidget(self.filter)
        self.info = label("", "muted")
        self.view = QTableView()
        self.view.setAlternatingRowColors(True)
        self.view.verticalHeader().setDefaultSectionSize(32)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setMinimumHeight(380)
        self.model = DataFrameModel()
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)
        self.view.setModel(self.proxy)
        setup_view(self.view)
        self.view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.view.setSortingEnabled(True)
        self.filter.textChanged.connect(self.proxy.setFilterFixedString)
        self.prev_card.lay.addWidget(self.info)
        self.prev_card.lay.addWidget(self.view)
        self.body.addWidget(self.prev_card)
        self.body.addStretch()

    def _import(self):
        did = import_dialog(self, self.ctx)
        if did:
            self.show_dataset(did)

    def _report(self, did):
        if NewReportDialog(self.db, self, dataset_id=did).exec() == QDialog.DialogCode.Accepted:
            self.ctx.changed.emit()

    def _export(self, did):
        d = self.db.dataset(did)
        dst = ask_export_path(self, d["name"])
        if not dst:
            return
        try:
            utils.export_frame(services.load_dataset(self.db, did), dst, d["name"], f"Kaynak: {Path(d['original_path'] or '').name}")
            utils.open_path(Path(dst).parent)
        except Exception as e:  # noqa
            QMessageBox.critical(self, "Dışa aktarılamadı", str(e))

    def _delete(self, did):
        d = self.db.dataset(did)
        if QMessageBox.question(self, "Veri setini sil", f"“{d['name']}” ve uygulamadaki kopyası silinsin mi?\n"
                                "(Orijinal dosyanıza dokunulmaz.)") != QMessageBox.StandardButton.Yes:
            return
        try:
            Path(d["file_path"]).unlink(missing_ok=True)
        except OSError:
            pass
        self.db.delete_dataset(did)
        if self.current == did:
            self.current = None
        self.ctx.changed.emit()

    def show_dataset(self, did):
        if did is None:
            return
        self.current = did
        d = self.db.dataset(did)
        try:
            self.df = services.load_dataset(self.db, did)
        except Exception as e:  # noqa
            self.df = pd.DataFrame()
            self.info.setText(f"Dosya okunamadı: {e}")
        else:
            self.info.setText(f"{d['name']} · {len(self.df):,} satır · {len(self.df.columns)} sütun".replace(",", "."))
        self.model.set_df(self.df)
        self.view.resizeColumnsToContents()
        self.prev_card.title_lbl.setText(f"Önizleme: {d['name']}")

    def refresh(self):
        rows = self.db.datasets(self.search_text or None)
        self.table.setRowCount(0)
        for r in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            it = QTableWidgetItem(r["name"])
            it.setData(Qt.ItemDataRole.UserRole, r["id"])
            self.table.setItem(i, 0, it)
            for c, v in enumerate([f"{r['rows']:,}".replace(",", "."), str(r["cols"]),
                                   utils.fmt_size(r["size_bytes"]), utils.fmt_dt(r["imported_at"], True)], 1):
                self.table.setItem(i, c, QTableWidgetItem(v))
            did = r["id"]
            b1 = icon_button("eye", "Önizle"); b1.clicked.connect(lambda _=False, x=did: self.show_dataset(x))
            b2 = icon_button("sheet", "Bu veriden rapor oluştur", theme.PRIMARY); b2.clicked.connect(lambda _=False, x=did: self._report(x))
            b3 = icon_button("download", "Excel/PDF olarak dışa aktar"); b3.clicked.connect(lambda _=False, x=did: self._export(x))
            b4 = icon_button("folder", "Orijinal dosyanın klasörünü aç")
            b4.clicked.connect(lambda _=False, p=r["original_path"] or r["file_path"]: utils.open_path(Path(p).parent))
            b5 = icon_button("trash", "Sil", theme.RED); b5.clicked.connect(lambda _=False, x=did: self._delete(x))
            self.table.setCellWidget(i, len(COLS) - 1, actions_cell([b1, b2, b3, b4, b5]))
        fit_widget_columns(self.table)
        self.table.setMinimumHeight(min(60 + 44 * max(len(rows), 2), 60 + 44 * 8))
        self.table.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.prev_card.setVisible(bool(rows))
        ids = [r["id"] for r in rows]
        if self.current not in ids:
            self.current = None
            if ids:
                self.show_dataset(ids[0])
        elif self.df.empty:
            self.show_dataset(self.current)

    def export_frame(self):
        if self.current is None:
            return None
        d = self.db.dataset(self.current)
        # Görünen (filtrelenmiş) satırlar
        idx = [self.proxy.mapToSource(self.proxy.index(r, 0)).row() for r in range(self.proxy.rowCount())]
        return self.df.iloc[idx] if len(idx) != len(self.df) else self.df, d["name"]
