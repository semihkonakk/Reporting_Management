"""Ham Data ekranı: Excel/CSV yükleme, önizleme, rapora dönüştürme."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd
from PySide6.QtCore import QFileSystemWatcher, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QVBoxLayout, QDialog, QFileDialog, QInputDialog, QMessageBox,
                               QPushButton, QTableView, QTableWidgetItem)

from .. import services, theme, utils
from ..dialogs import NewReportDialog, RefDataDialog, ask_export_path
from ..icons import icon
from ..widgets import (Badge, Card, DataFrameModel, EmptyState, SearchBox, actions_cell, fit_widget_columns,
                       icon_button, label, make_table, setup_view)
from .base import Page

COLS = ["Veri Seti", "Kaynak", "Satır", "Sütun", "Boyut", "Yüklenme", "İşlemler"]
SRC_COLS = ["Ham Data", "Son Yüklenen Dosya", "Dosya Tarihi", "Durum"]
REF_COLS = ["Sabit Veri", "Anahtar", "Sayfa", "Satır", "Son Kayıt", "Durum", "İşlemler"]


def import_dialog(parent, ctx) -> int | None:
    paths, _ = QFileDialog.getOpenFileNames(parent, "Ham data yükle", "",
                                            "Veri dosyaları (*.xlsx *.xlsm *.xlsb *.xls *.csv);;Tümü (*)")
    last = None
    for p in paths:
        sheets = utils.sheet_names(p)
        chosen = [None]
        if services.classify_file(ctx.db, p):
            sheets = []  # rapor kaynağı: betik ilk sayfayı okur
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
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    last = services.import_dataset(ctx.db, p, s, Path(p).stem + (f" · {s}" if len(sheets) > 1 else ""))
                finally:
                    QApplication.restoreOverrideCursor()
            except Exception as e:  # noqa
                QMessageBox.critical(parent, "Yüklenemedi", f"{Path(p).name}: {e}")
    if last:
        ctx.changed.emit()
    return last


class RawDataPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.current: int | None = None
        self.current_ref: int | None = None
        self.df = pd.DataFrame()
        self.header("Ham Data", "Sabit verilerinizi bağlayın, günlük Excel kaynaklarınızı yükleyin ve rapora dönüştürün")

        # Rapor kaynakları (raporların ihtiyaç duyduğu günlük ham datalar)
        self.src_box = QVBoxLayout()
        self.src_box.setSpacing(18)
        self.body.addLayout(self.src_box)

        # Sabit veriler (bağlı dosyalar)
        self.ref_card = Card("Sabit Veriler")
        refresh_all = QPushButton("Tümünü yenile")
        refresh_all.setIcon(icon("refresh", "#1E293B", 15))
        refresh_all.clicked.connect(self._refresh_all_refs)
        add_ref = QPushButton("Sabit Veri Ekle")
        add_ref.setObjectName("primary")
        add_ref.setIcon(icon("plus", "white", 15))
        add_ref.clicked.connect(self._add_ref)
        self.ref_card.header.addWidget(refresh_all)
        self.ref_card.header.addWidget(add_ref)
        self.ref_card.lay.addWidget(label("Dashboard, mağaza ve ürün bilgileri gibi sürekli kullandığınız dosyalar. "
                                          "Kopyalanmaz, asıl dosyaya bağlanır; Excel'de kaydettiğiniz değişiklikler "
                                          "otomatik algılanır.", "sub", wrap=True))
        self.ref_table = make_table(REF_COLS)
        self.ref_table.cellClicked.connect(
            lambda r, _c: self.show_ref(self.ref_table.item(r, 0).data(Qt.ItemDataRole.UserRole)))
        self.ref_empty = EmptyState("folder", "Henüz sabit veri yok",
                                    "‘Sabit Veri Ekle’ ile masaüstünüzdeki dashboard, mağaza ve ürün dosyalarını bağlayın.")
        self.ref_card.lay.addWidget(self.ref_table)
        self.ref_card.lay.addWidget(self.ref_empty)
        self.body.addWidget(self.ref_card)

        self.watcher = QFileSystemWatcher(self)
        self._watch_timer = QTimer(self)
        self._watch_timer.setSingleShot(True)
        self._watch_timer.setInterval(1500)  # Excel kaydı bitene kadar bekle
        self._watch_timer.timeout.connect(self._on_files_changed)
        self.watcher.fileChanged.connect(lambda _p: self._watch_timer.start())

        self.list_card = Card("Yüklenen Ham Data Setleri")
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
        self.sheet_combo = QComboBox()
        self.sheet_combo.setMinimumHeight(36)
        self.sheet_combo.setMinimumWidth(180)
        self.sheet_combo.activated.connect(lambda _i: self._show_ref_sheet())
        self.prev_card.header.addWidget(self.sheet_combo)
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

    # ------------------------------------------------------------------ rapor kaynakları
    def _pull_desktop(self, rdef):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            got = services.auto_import(self.db, rdef)
        except Exception as e:  # noqa
            got = None
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Ham data alınamadı", str(e))
        else:
            QApplication.restoreOverrideCursor()
        if got:
            self.ctx.changed.emit()
        elif got is not None:
            QMessageBox.information(self, rdef["name"], f"{services.search_folder(self.db)} klasöründe yeni dosya yok; "
                                    "en son dosyalar zaten yüklü.")

    def _run(self, rdef):
        from ..report_runner import run_report
        run_report(self, self.ctx, rdef["script_id"])

    def _fill_sources(self, defs):
        while self.src_box.count():
            it = self.src_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        today = dt.date.today()
        for d in defs:
            card = Card(f"Rapor Kaynakları · {d['name']}")
            pull = QPushButton("Masaüstünden al")
            pull.setIcon(icon("download", "#1E293B", 15))
            pull.setToolTip(f"{services.search_folder(self.db)} klasöründeki en yeni dosyaları içe aktarır")
            pull.clicked.connect(lambda _=False, x=d: self._pull_desktop(x))
            run = QPushButton("Raporu oluştur")
            run.setObjectName("primary")
            run.setIcon(icon("play", "white", 14))
            run.clicked.connect(lambda _=False, x=d: self._run(x))
            card.header.addWidget(pull)
            card.header.addWidget(run)
            t = make_table(SRC_COLS, stretch_col=1)
            t.horizontalHeader().setStretchLastSection(False)
            t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            ready = 0
            for i in d["inputs"]:
                ds = services.latest_input(self.db, i["key"])
                r = t.rowCount()
                t.insertRow(r)
                t.setItem(r, 0, QTableWidgetItem(i.get("etiket") or i["ad"]))
                if ds is None:
                    t.setItem(r, 1, QTableWidgetItem(f"Bekleniyor: {i.get('desen', '')}"))
                    t.setItem(r, 2, QTableWidgetItem("-"))
                    t.setCellWidget(r, 3, Badge("hata", "Yok"))
                    continue
                when = dt.datetime.fromtimestamp(ds["file_mtime"]) if ds["file_mtime"] else dt.datetime.fromisoformat(ds["imported_at"])
                it = QTableWidgetItem(Path(ds["original_path"] or ds["file_path"]).name)
                it.setToolTip(ds["original_path"] or "")
                t.setItem(r, 1, it)
                t.setItem(r, 2, QTableWidgetItem(when.strftime("%d.%m.%Y %H:%M")))
                if when.date() >= today:
                    t.setCellWidget(r, 3, Badge("tamamlandi", "Bugün"))
                    ready += 1
                else:
                    t.setCellWidget(r, 3, Badge("incelemede", f"{(today - when.date()).days} gün önce"))
            fit_widget_columns(t)
            t.setMinimumHeight(60 + 44 * len(d["inputs"]))
            t.setMaximumHeight(60 + 44 * len(d["inputs"]))
            card.lay.addWidget(t)
            card.lay.addWidget(label(f"{ready}/{len(d['inputs'])} ham data bugün güncel. ‘Raporu oluştur’ eksikleri "
                                     f"{services.search_folder(self.db)} klasöründen kendisi alır.", "muted", wrap=True))
            self.src_box.addWidget(card)

    # ------------------------------------------------------------------ sabit veriler
    def _add_ref(self):
        dlg = RefDataDialog(self.db, None, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.current_ref = dlg.rid
            self.current = None
            self.ctx.changed.emit()

    def _edit_ref(self, rid):
        if RefDataDialog(self.db, rid, self).exec() == QDialog.DialogCode.Accepted:
            self.ctx.changed.emit()

    def _delete_ref(self, rid):
        r = self.db.refdata(rid)
        if QMessageBox.question(self, "Sabit veriyi kaldır",
                                f"“{r['name']}” bağlantısı kaldırılsın mı?\n(Bilgisayarınızdaki dosyaya dokunulmaz.)") \
                == QMessageBox.StandardButton.Yes:
            self.db.delete_refdata(rid)
            if self.current_ref == rid:
                self.current_ref = None
            self.ctx.changed.emit()

    def _refresh_ref(self, rid, quiet=False):
        try:
            services.refresh_refdata(self.db, rid)
        except Exception as e:  # noqa
            if not quiet:
                QMessageBox.warning(self, "Yenilenemedi", str(e))
            return
        if self.current_ref == rid:
            self.show_ref(rid)

    def _refresh_all_refs(self):
        for r in self.db.refdatas():
            self._refresh_ref(r["id"], quiet=True)
        self.ctx.changed.emit()

    def _on_files_changed(self):
        # Excel dosyayı kaydederken yeniden yazdığı için izlemeyi tazele
        changed = False
        for r in self.db.refdatas():
            if services.refdata_state(r) == "degisti":
                self._refresh_ref(r["id"], quiet=True)
                changed = True
        self._rewatch()
        if changed:
            self.ctx.changed.emit()

    def _rewatch(self):
        if self.watcher.files():
            self.watcher.removePaths(self.watcher.files())
        paths = [r["path"] for r in self.db.refdatas() if Path(r["path"]).exists()]
        if paths:
            self.watcher.addPaths(paths)

    def show_ref(self, rid):
        if rid is None:
            return
        r = self.db.refdata(rid)
        if r is None:
            return
        self.current_ref, self.current = rid, None
        sheets = [s for s in (r["sheets"] or "").split("|") if s]
        self.sheet_combo.blockSignals(True)
        self.sheet_combo.clear()
        for s in sheets:
            self.sheet_combo.addItem(f"Sayfa: {s}", s)
        default = r["sheet"] or (sheets[0] if sheets else None)
        self.sheet_combo.setCurrentIndex(max(self.sheet_combo.findData(default), 0))
        self.sheet_combo.blockSignals(False)
        self.sheet_combo.setVisible(len(sheets) > 1)
        self._show_ref_sheet()

    def _show_ref_sheet(self):
        r = self.db.refdata(self.current_ref)
        sheet = self.sheet_combo.currentData()
        try:
            self.df = services.load_refdata(self.db, self.current_ref, sheet)
            self.info.setText(f"Sabit veri · {r['path']} · {len(self.df):,} satır · {len(self.df.columns)} sütun".replace(",", "."))
        except Exception as e:  # noqa
            self.df = pd.DataFrame()
            self.info.setText(f"Dosya okunamadı: {e}")
        self.model.set_df(self.df)
        self.view.resizeColumnsToContents()
        self.prev_card.title_lbl.setText(f"Önizleme: {r['name']}")
        self.prev_card.setVisible(True)

    def _fill_refs(self):
        rows = self.db.refdatas(self.search_text or None)
        t = self.ref_table
        t.setRowCount(0)
        for r in rows:
            state = services.refdata_state(r)
            if state == "degisti":
                try:
                    services.refresh_refdata(self.db, r["id"])
                    r = self.db.refdata(r["id"])
                    state = "guncel"
                except Exception:  # noqa
                    pass
            i = t.rowCount()
            t.insertRow(i)
            it = QTableWidgetItem(r["name"])
            it.setData(Qt.ItemDataRole.UserRole, r["id"])
            it.setToolTip(str(Path(r["path"])) + (f"\n{r['description']}" if r["description"] else ""))
            t.setItem(i, 0, it)
            p = Path(r["path"])
            mt = utils.fmt_dt(dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(), True) \
                if p.exists() else "-"
            nsheets = len([s for s in (r["sheets"] or "").split("|") if s])
            sheet_txt = r["sheet"] or "(ilk sayfa)"
            if nsheets > 1:
                sheet_txt += f"  (+{nsheets - 1})"
            for c, v in enumerate([r["key"], sheet_txt, f"{r['rows']:,}".replace(",", "."), mt], 1):
                t.setItem(i, c, QTableWidgetItem(v))
            badge = {"guncel": ("tamamlandi", "Bağlı"), "yok": ("hata", "Dosya yok")}.get(state, ("incelemede", "Değişti"))
            t.setCellWidget(i, 5, Badge(*badge))
            rid = r["id"]
            b1 = icon_button("eye", "Önizle"); b1.clicked.connect(lambda _=False, x=rid: self.show_ref(x))
            b2 = icon_button("refresh", "Yeniden oku"); b2.clicked.connect(lambda _=False, x=rid: (self._refresh_ref(x), self.ctx.changed.emit()))
            b3 = icon_button("sheet", "Excel'de aç", theme.PRIMARY); b3.clicked.connect(lambda _=False, x=str(p): utils.open_path(x))
            b4 = icon_button("pencil", "Düzenle"); b4.clicked.connect(lambda _=False, x=rid: self._edit_ref(x))
            b5 = icon_button("trash", "Bağlantıyı kaldır", theme.RED); b5.clicked.connect(lambda _=False, x=rid: self._delete_ref(x))
            t.setCellWidget(i, 6, actions_cell([b1, b2, b3, b4, b5]))
        fit_widget_columns(t)
        t.setMinimumHeight(min(60 + 44 * max(len(rows), 2), 60 + 44 * 8))
        t.setVisible(bool(rows))
        self.ref_empty.setVisible(not rows)
        self._rewatch()
        return rows

    # ------------------------------------------------------------------ ham data setleri
    def show_dataset(self, did):
        if did is None:
            return
        self.current, self.current_ref = did, None
        self.sheet_combo.setVisible(False)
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
        defs = services.report_defs(self.db)
        labels = {i["key"]: i.get("etiket") or i["ad"] for d in defs for i in d["inputs"]}
        self._fill_sources(defs)
        refs = self._fill_refs()
        rows = self.db.datasets(self.search_text or None)
        self.table.setRowCount(0)
        for r in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            it = QTableWidgetItem(r["name"])
            it.setData(Qt.ItemDataRole.UserRole, r["id"])
            self.table.setItem(i, 0, it)
            for c, v in enumerate([labels.get(r["source_key"] or "", "-"), f"{r['rows']:,}".replace(",", "."), str(r["cols"]),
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
        self.prev_card.setVisible(bool(rows) or bool(refs))
        ids = [r["id"] for r in rows]
        ref_ids = [r["id"] for r in refs]
        if self.current_ref in ref_ids:
            if self.df.empty:
                self.show_ref(self.current_ref)
        elif self.current in ids:
            if self.df.empty:
                self.show_dataset(self.current)
        elif ref_ids:
            self.show_ref(ref_ids[0])
        elif ids:
            self.show_dataset(ids[0])
        else:
            self.current = self.current_ref = None

    def export_frame(self):
        if self.current is None and self.current_ref is None:
            return None
        d = self.db.dataset(self.current) if self.current is not None else self.db.refdata(self.current_ref)
        # Görünen (filtrelenmiş) satırlar
        idx = [self.proxy.mapToSource(self.proxy.index(r, 0)).row() for r in range(self.proxy.rowCount())]
        return self.df.iloc[idx] if len(idx) != len(self.df) else self.df, d["name"]
