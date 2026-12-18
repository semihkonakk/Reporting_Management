"""Ham Data ekranı: Excel/CSV yükleme, önizleme, rapora dönüştürme."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd
from PySide6.QtCore import QFileSystemWatcher, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu,
                               QVBoxLayout, QDialog, QFileDialog, QInputDialog, QMessageBox,
                               QPushButton, QTableView, QTableWidgetItem)

from .. import busy, services, theme, utils
from ..dialogs import NewReportDialog, RefDataDialog, SourceDialog, UploadDialog, ask_export_path, source_combo
from ..icons import icon, pixmap
from ..widgets import (Badge, Card, DataFrameModel, EmptyState, SearchBox, actions_cell, fit_widget_columns,
                       icon_button, label, make_table, set_columns, setup_view)
from .base import Page

COLS = ["Veri Seti", "Kaynak", "Satır", "Sütun", "Boyut", "Yüklenme", "İşlemler"]
SRC_COLS = ["Rapor Girdisi", "Kaynak", "Son Dosya", "Durum"]
SOURCE_COLS = ["Kaynak", "Dosya Adı Kalıbı", "Son Yüklenen Dosya", "Dosya", "Durum", "İşlemler"]
REF_COLS = ["Sabit Veri", "Anahtar", "Sayfalar", "Satır", "Son Kayıt", "Durum", "İşlemler"]


DATA_EXTS = (".xlsx", ".xlsm", ".xlsb", ".xls", ".csv")


def import_dialog(parent, ctx, paths: list[str] | None = None) -> int | None:
    """Dosya seçtirir (ya da sürüklenen dosyaları alır), her biri için kaynak sorar ve içe aktarır."""
    if paths is None:
        paths, _ = QFileDialog.getOpenFileNames(parent, "Ham data yükle", str(services.search_folder(ctx.db)),
                                                "Veri dosyaları (*.xlsx *.xlsm *.xlsb *.xls *.csv);;Tümü (*)")
    paths = [p for p in paths if Path(p).suffix.lower() in DATA_EXTS]
    if not paths:
        return None
    dlg = UploadDialog(ctx.db, paths, parent)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    last = None
    multi = {p for p, s, _ in dlg.result if s}
    copies: dict[str, str] = {}  # aynı dosyanın birden çok sayfası tek kopyayı paylaşır
    for p, sheet, sid in dlg.result:
        try:
            busy.run(parent, f"{Path(p).name} okunuyor…", utils.read_table, p, sheet,
                     header=services.source_header(ctx.db, sid) - 1)
            last = services.import_dataset(ctx.db, p, sheet, Path(p).stem + (f" · {sheet}" if p in multi else ""),
                                           source_id=sid, copy_path=copies.get(p))
            copies[p] = ctx.db.dataset(last)["file_path"]
        except Exception as e:  # noqa
            QMessageBox.critical(parent, "Yüklenemedi", f"{Path(p).name}: {e}")
            continue
    if last:
        ctx.changed.emit()
        ctx.toast.emit("Data yüklendi!")
    return last


class DropZone(QFrame):
    def __init__(self, on_click):
        super().__init__()
        self.setObjectName("dropZone")
        self.setStyleSheet(f"QFrame#dropZone {{ border: 2px dashed {theme.BORDER_STRONG}; border-radius: 12px; "
                           f"background: {theme.SURFACE}; }} QFrame#dropZone:hover {{ border-color: {theme.PRIMARY}; "
                           f"background: {theme.PRIMARY_SOFT}; }}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(96)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.addStretch()
        ic = QLabel(); ic.setPixmap(pixmap("upload", theme.PRIMARY, 26))
        lay.addWidget(ic)
        col = QVBoxLayout(); col.setSpacing(2)
        t = label("Ham data dosyalarını buraya sürükleyin"); t.setStyleSheet("font-weight:600; font-size:14px;")
        col.addWidget(t)
        col.addWidget(label("ya da tıklayıp seçin · .xlsx, .xlsb, .xls, .csv · birden çok dosya olabilir", "muted"))
        lay.addLayout(col)
        lay.addStretch()
        self._on_click = on_click

    def mousePressEvent(self, e):
        self._on_click()


class RawDataPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.current: int | None = None
        self.current_ref: int | None = None
        self.df = pd.DataFrame()
        self.header("Ham Data", "Sabit verilerinizi bağlayın, günlük Excel kaynaklarınızı yükleyin ve rapora dönüştürün")

        self.body.addWidget(DropZone(self._import))

        # Ham data kaynakları (kullanıcının tanımladığı gruplar)
        self.sources_card = Card("Ham Data Kaynakları")
        add_src = QPushButton("Kaynak Ekle")
        add_src.setObjectName("primary")
        add_src.setIcon(icon("plus", "white", 15))
        add_src.clicked.connect(self._add_source)
        self.sources_card.header.addWidget(add_src)
        self.sources_card.lay.addWidget(label("Aynı türden gelen dosyaları bir kaynakta toplayın (örn. “Teknosa satış”, "
                                              "“Haftalık bayi listesi”). Yüklediğiniz dosyanın kaynağı hatırlanır; "
                                              "raporlar verilerini bu kaynaklardan alır.", "sub", wrap=True))
        self.sources_table = make_table(SOURCE_COLS)
        set_columns(self.sources_table, stretch=(0,), fixed={1: 140, 2: 170})
        self.sources_empty = EmptyState("database", "Henüz kaynak yok", "‘Kaynak Ekle’ ile ilk kaynağınızı oluşturun.")
        self.sources_card.lay.addWidget(self.sources_table)
        self.sources_card.lay.addWidget(self.sources_empty)
        self.body.addWidget(self.sources_card)

        # Rapor hazırlığı (raporların ihtiyaç duyduğu kaynaklar)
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

    def _change_source(self, did, btn):
        m = QMenu(btn)
        cur = self.db.dataset(did)["source_id"]
        for s in self.db.sources():
            a = m.addAction(("✓  " if s["id"] == cur else "     ") + s["name"])
            a.triggered.connect(lambda _=False, x=s["id"]: (services.set_dataset_source(self.db, did, x), self.ctx.changed.emit()))
        m.addSeparator()
        m.addAction("Kaynaktan çıkar", lambda: (services.set_dataset_source(self.db, did, None), self.ctx.changed.emit()))
        m.addAction("+ Yeni kaynak…", lambda: self._new_source_for(did))
        m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _new_source_for(self, did):
        d = self.db.dataset(did)
        dlg = SourceDialog(self.db, None, self, d["original_path"] or d["file_path"])
        if dlg.exec() == QDialog.DialogCode.Accepted:
            services.set_dataset_source(self.db, did, dlg.sid)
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
        services.delete_dataset(self.db, did)
        if self.current == did:
            self.current = None
        self.ctx.changed.emit()

    # ------------------------------------------------------------------ rapor kaynakları
    def _pull_desktop(self, rdef):
        try:
            got = services.auto_import(self.db, rdef, prefetch=lambda p, h: busy.read(self, p, header=h))
        except Exception as e:  # noqa
            got = None
            QMessageBox.warning(self, "Ham data alınamadı", str(e))
        if got:
            self.ctx.changed.emit()
            self.ctx.toast.emit("Data yüklendi!")
        elif got is not None:
            QMessageBox.information(self, rdef["name"], f"{services.search_folder(self.db)} klasöründe yeni dosya yok; "
                                    "en son dosyalar zaten yüklü.")

    def _run(self, rdef):
        from ..report_runner import run_report
        run_report(self, self.ctx, rdef["script_id"])

    def _add_source(self):
        if SourceDialog(self.db, None, self).exec() == QDialog.DialogCode.Accepted:
            self.ctx.changed.emit()

    def _edit_source(self, sid):
        if SourceDialog(self.db, sid, self).exec() == QDialog.DialogCode.Accepted:
            self.ctx.changed.emit()

    def _delete_source(self, sid):
        s = self.db.source(sid)
        if QMessageBox.question(self, "Kaynağı sil", f"“{s['name']}” kaynağı silinsin mi?\n"
                                "Yüklenen dosyalar silinmez, yalnızca kaynaksız kalır.") == QMessageBox.StandardButton.Yes:
            self.db.delete_source(sid)
            self.ctx.changed.emit()

    def _status_badge(self, ds):
        today = dt.date.today()
        if ds is None:
            return Badge("hata", "Dosya yok"), False
        when, from_name = services.data_date(ds)
        if not services.is_stale(ds, today):
            return Badge("tamamlandi", "Güncel" if from_name else "Bugün"), True
        return Badge("incelemede", f"{(today - when).days} gün önce"), False

    def _fill_source_table(self):
        t = self.sources_table
        t.setRowCount(0)
        rows = self.db.sources()
        for s in rows:
            ds = services.latest_for_source(self.db, s["id"])
            r = t.rowCount()
            t.insertRow(r)
            it = QTableWidgetItem(s["name"])
            it.setData(Qt.ItemDataRole.UserRole, s["id"])
            it.setToolTip(s["description"] or s["name"])
            t.setItem(r, 0, it)
            t.setItem(r, 1, QTableWidgetItem(s["pattern"] or "(öğreniliyor)"))
            if ds:
                f = QTableWidgetItem(Path(ds["original_path"] or ds["file_path"]).name)
                when = dt.datetime.fromtimestamp(ds["file_mtime"]) if ds["file_mtime"] else dt.datetime.fromisoformat(ds["imported_at"])
                f.setToolTip(f"{ds['original_path'] or ''}\nDosya tarihi: {when:%d.%m.%Y %H:%M}")
                t.setItem(r, 2, f)
            else:
                t.setItem(r, 2, QTableWidgetItem("-"))
            t.setItem(r, 3, QTableWidgetItem(str(services.source_file_count(self.db, s["id"]))))
            t.setCellWidget(r, 4, self._status_badge(ds)[0])
            sid = s["id"]
            b1 = icon_button("eye", "Son dosyayı önizle")
            b1.setEnabled(ds is not None)
            if ds:
                b1.clicked.connect(lambda _=False, x=ds["id"]: self.show_dataset(x))
            b2 = icon_button("pencil", "Düzenle"); b2.clicked.connect(lambda _=False, x=sid: self._edit_source(x))
            b3 = icon_button("trash", "Kaynağı sil", theme.RED); b3.clicked.connect(lambda _=False, x=sid: self._delete_source(x))
            t.setCellWidget(r, 5, actions_cell([b1, b2, b3]))
        fit_widget_columns(t)
        h = min(56 + 44 * max(len(rows), 1), 56 + 44 * 10)
        t.setMinimumHeight(h)
        t.setMaximumHeight(h)
        t.setVisible(bool(rows))
        self.sources_empty.setVisible(not rows)

    def _map_input(self, rdef, ad, combo):
        sid = combo.currentData()
        if sid and sid != "__new__":
            self.db.set_input_source(rdef["script_id"], ad, sid)
            QTimer.singleShot(0, self.ctx.changed.emit)

    def _fill_sources(self, defs):
        self._fill_source_table()
        while self.src_box.count():
            it = self.src_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for d in defs:
            card = Card(f"Rapor Hazırlığı · {d['name']}")
            pull = QPushButton("Masaüstünden al")
            pull.setIcon(icon("download", "#1E293B", 15))
            pull.setToolTip(f"{services.search_folder(self.db)} klasöründeki en yeni dosyaları ilgili kaynaklara yükler")
            pull.clicked.connect(lambda _=False, x=d: self._pull_desktop(x))
            run = QPushButton("Raporu oluştur")
            run.setObjectName("primary")
            run.setIcon(icon("play", "white", 14))
            run.clicked.connect(lambda _=False, x=d: self._run(x))
            card.header.addWidget(pull)
            card.header.addWidget(run)
            t = make_table(SRC_COLS)
            set_columns(t, stretch=(0,), fixed={1: 250, 2: 150})
            ready = 0
            for i in d["inputs"]:
                r = t.rowCount()
                t.insertRow(r)
                t.setItem(r, 0, QTableWidgetItem(i.get("etiket") or i["ad"]))
                combo = source_combo(self.db, i.get("source_id"), allow_none=False)
                combo.setMinimumHeight(30)
                combo.setMinimumContentsLength(12)
                combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                combo.setToolTip(combo.currentText())
                combo.currentIndexChanged.connect(lambda _i, x=d, a=i["ad"], c=combo: self._map_input(x, a, c))
                t.setCellWidget(r, 1, combo)
                ds = services.latest_for_source(self.db, i["source_id"]) if i.get("source_id") else None
                if ds:
                    f = QTableWidgetItem(Path(ds["original_path"] or ds["file_path"]).name)
                    f.setToolTip(ds["original_path"] or "")
                    t.setItem(r, 2, f)
                else:
                    t.setItem(r, 2, QTableWidgetItem("-"))
                badge, ok = self._status_badge(ds)
                ready += ok
                t.setCellWidget(r, 3, badge)
            fit_widget_columns(t)
            t.setColumnWidth(1, 250)
            t.setColumnWidth(3, t.columnWidth(3) + 16)
            t.setMinimumHeight(60 + 44 * len(d["inputs"]))
            t.setMaximumHeight(60 + 44 * len(d["inputs"]))
            card.lay.addWidget(t)
            card.lay.addWidget(label(f"{ready}/{len(d['inputs'])} girdi bugün güncel. ‘Raporu oluştur’ eksik dosyaları "
                                     f"{services.search_folder(self.db)} klasöründen kendisi alır.", "muted", wrap=True))
            self.src_box.addWidget(card)

    # ------------------------------------------------------------------ sabit veriler
    def _add_ref(self):
        dlg = RefDataDialog(self.db, None, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.current_ref = dlg.rid
            self.current = None
            self.ctx.changed.emit()
            self.ctx.toast.emit("Data yüklendi!")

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
        busy.refdata(self, self.db, rid)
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
        default = sheets[0] if sheets else None
        self.sheet_combo.setCurrentIndex(max(self.sheet_combo.findData(default), 0))
        self.sheet_combo.blockSignals(False)
        self.sheet_combo.setVisible(len(sheets) > 1)
        self._show_ref_sheet()

    def _show_ref_sheet(self):
        r = self.db.refdata(self.current_ref)
        sheet = self.sheet_combo.currentData()
        busy.refdata(self, self.db, self.current_ref)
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
                busy.refdata(self, self.db, r["id"])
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
            sheet_list = [s for s in (r["sheets"] or "").split("|") if s]
            sheet_txt = f"Tüm dosya · {len(sheet_list)} sayfa" if len(sheet_list) != 1 else sheet_list[0]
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
        h = min(56 + 44 * max(len(rows), 1), 56 + 44 * 8)
        t.setMinimumHeight(h)
        t.setMaximumHeight(h)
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
        busy.dataset(self, self.db, did)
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
        labels = {s["id"]: s["name"] for s in self.db.sources()}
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
            for c, v in enumerate([labels.get(r["source_id"], "(kaynaksız)"), f"{r['rows']:,}".replace(",", "."), str(r["cols"]),
                                   utils.fmt_size(r["size_bytes"]), utils.fmt_dt(r["imported_at"], True)], 1):
                self.table.setItem(i, c, QTableWidgetItem(v))
            did = r["id"]
            b1 = icon_button("eye", "Önizle"); b1.clicked.connect(lambda _=False, x=did: self.show_dataset(x))
            b2 = icon_button("database", "Kaynağı değiştir", theme.PRIMARY)
            b2.clicked.connect(lambda _=False, x=did, b=b2: self._change_source(x, b))
            b3 = icon_button("download", "Excel/PDF olarak dışa aktar"); b3.clicked.connect(lambda _=False, x=did: self._export(x))
            b4 = icon_button("folder", "Orijinal dosyanın klasörünü aç")
            b4.clicked.connect(lambda _=False, p=r["original_path"] or r["file_path"]: utils.open_path(Path(p).parent))
            b5 = icon_button("trash", "Sil", theme.RED); b5.clicked.connect(lambda _=False, x=did: self._delete(x))
            self.table.setCellWidget(i, len(COLS) - 1, actions_cell([b1, b2, b3, b4, b5]))
        fit_widget_columns(self.table)
        self.table.setFixedHeight(min(56 + 44 * max(len(rows), 1), 56 + 44 * 8))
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
