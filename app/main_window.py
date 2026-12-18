"""Ana pencere: kenar çubuğu, üst çubuk, sayfalar ve sağ panel."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import services, theme, updater, utils
from .db import STATUSES
from .dialogs import NewReportDialog, ask_export_path
from .icons import icon, pixmap
from .pages.analysis import AnalysisPage
from .pages.archive import ArchivePage
from .pages.base import Ctx, open_report
from .pages.overview import OverviewPage
from .pages.rawdata import RawDataPage, import_dialog
from .pages.reports import ReportsPage
from .pages.settings import SettingsPage
from .paths import data_dir
from .right_panel import RightPanel
from .widgets import SearchBox, Toast, label


class NavGroup:
    def __init__(self, parent_btn: QPushButton, subs: list[QPushButton]):
        self.btn, self.subs = parent_btn, subs
        self.open = False

    def set_open(self, on: bool):
        self.open = on
        for s in self.subs:
            s.setVisible(on)


class MainWindow(QMainWindow):
    def __init__(self, db):
        super().__init__()
        self.ctx = Ctx(db)
        self.db = db
        self.setWindowTitle("Rapor Yönetimi")
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)

        root = QWidget(); root.setObjectName("root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        h.addWidget(self._build_sidebar())
        main = QVBoxLayout(); main.setContentsMargins(0, 0, 0, 0); main.setSpacing(0)
        main.addWidget(self._build_topbar())
        body = QHBoxLayout(); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(0)
        self.stack = QStackedWidget()
        self.pages = {
            "overview": OverviewPage(self.ctx),
            "reports": ReportsPage(self.ctx),
            "raw": RawDataPage(self.ctx),
            "archive": ArchivePage(self.ctx),
            "analysis": AnalysisPage(self.ctx),
            "settings": SettingsPage(self.ctx),
        }
        for p in self.pages.values():
            self.stack.addWidget(p)
        body.addWidget(self.stack, 1)
        self.right = RightPanel(self.ctx)
        body.addWidget(self.right)
        main.addLayout(body, 1)
        h.addLayout(main, 1)

        self.setAcceptDrops(True)
        self.ctx.changed.connect(self.refresh_all)
        self.ctx.navigate.connect(self.go)
        self.toast = Toast(root)
        self.ctx.toast.connect(self.toast.show_message)
        self.search.textChanged.connect(self._search_debounce)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.new_report)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: self.search.setFocus())
        QShortcut(QKeySequence("Ctrl+E"), self, activated=self.export_current)
        self.current_key = "overview"
        self.go("overview")
        self.refresh_all()
        self._update_info = None
        if updater.repo_dir() and updater.git_exe():
            QTimer.singleShot(4000, lambda: updater.run_async(self, "check", self._bg_checked))

    # ------------------------------------------------------------------ kenar çubuğu
    def _nav_button(self, text: str, icon_name: str | None, sub=False) -> QPushButton:
        b = QPushButton(("  " if icon_name else "") + text)
        b.setObjectName("navSub" if sub else "navItem")
        b.setCheckable(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        if icon_name:
            b.setIcon(icon(icon_name, theme.TEXT, 18, checked_color=theme.PRIMARY))
            b.setIconSize(QSize(18, 18))
        self.nav_group.addButton(b)
        return b

    def _build_sidebar(self) -> QFrame:
        side = QFrame(); side.setObjectName("sidebar"); side.setFixedWidth(232)
        v = QVBoxLayout(side); v.setContentsMargins(14, 0, 14, 12); v.setSpacing(4)

        brand = QFrame(); brand.setFixedHeight(68)
        bl = QHBoxLayout(brand); bl.setContentsMargins(4, 0, 0, 0); bl.setSpacing(10)
        logo = QLabel(); logo.setFixedSize(32, 32); logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(pixmap("file", "white", 18))
        logo.setStyleSheet(f"background:{theme.PRIMARY}; border-radius:8px;")
        bl.addWidget(logo); bl.addWidget(label("RAPOR YÖNETİMİ", "brand")); bl.addStretch()
        v.addWidget(brand)
        line = QFrame(); line.setFixedHeight(1); line.setStyleSheet(f"background:{theme.BORDER};")
        v.addWidget(line)
        v.addSpacing(12)

        self.nav_group = QButtonGroup(self); self.nav_group.setExclusive(True)
        self.nav: dict[tuple, QPushButton] = {}
        self.groups: dict[str, NavGroup] = {}

        def add(key, text, ic, param=None, sub=False):
            b = self._nav_button(text, ic, sub)
            b.clicked.connect(lambda: self.go(key, param))
            self.nav[(key, param)] = b
            v.addWidget(b)
            return b

        add("overview", "Genel Bakış", "grid")
        rep = self._group_button("Raporlar", "file")
        v.addWidget(rep)
        subs = [add("reports", t, None, p, True) for p, t in
                (("gunluk", "Günlük Raporlar"), ("haftalik", "Haftalık Raporlar"), ("aylik", "Aylık Raporlar"))]
        self.groups["reports"] = NavGroup(rep, subs)
        add("raw", "Ham Data", "database")
        arc = self._group_button("Arşiv", "archive")
        v.addWidget(arc)
        asubs = [add("archive", t, None, p, True) for p, t in
                 ((None, "Tüm Arşiv"), ("gunluk", "Günlük Arşiv"), ("haftalik", "Haftalık Arşiv"), ("aylik", "Aylık Arşiv"))]
        self.groups["archive"] = NavGroup(arc, asubs)
        add("analysis", "Analiz ve Grafikler", "chart")
        add("settings", "Ayarlar", "settings")
        for key, g in self.groups.items():
            g.set_open(False)
            g.btn.clicked.connect(lambda _=False, k=key: self._toggle_group(k))
        v.addStretch()

        line2 = QFrame(); line2.setFixedHeight(1); line2.setStyleSheet(f"background:{theme.BORDER};")
        v.addWidget(line2)
        prof = QHBoxLayout(); prof.setContentsMargins(4, 10, 0, 0); prof.setSpacing(10)
        self.avatar = QLabel(); self.avatar.setFixedSize(36, 36); self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar.setStyleSheet(f"background:{theme.PRIMARY_SOFT}; color:{theme.PRIMARY}; border-radius:18px; font-weight:700;")
        col = QVBoxLayout(); col.setSpacing(0)
        self.user_lbl = label(""); self.user_lbl.setStyleSheet("font-weight:600; font-size:12.5px;")
        self.title_lbl = label("", "muted")
        col.addWidget(self.user_lbl); col.addWidget(self.title_lbl)
        fold = QToolButton(); fold.setObjectName("iconBtn"); fold.setIcon(icon("folder", theme.TEXT_MUTED, 17))
        fold.setToolTip("Veri klasörünü aç"); fold.clicked.connect(lambda: utils.open_path(data_dir()))
        prof.addWidget(self.avatar); prof.addLayout(col, 1); prof.addWidget(fold)
        v.addLayout(prof)
        return side

    def _group_button(self, text, ic) -> QPushButton:
        b = QPushButton("  " + text)
        b.setObjectName("navItem")
        b.setIcon(icon(ic, theme.TEXT, 18)); b.setIconSize(QSize(18, 18))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setLayout(QHBoxLayout()); b.layout().setContentsMargins(0, 0, 10, 0)
        chev = QLabel(); chev.setPixmap(pixmap("down", theme.TEXT_MUTED, 14))
        chev.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        b.layout().addStretch(); b.layout().addWidget(chev)
        b._chev = chev
        return b

    def _toggle_group(self, key):
        g = self.groups[key]
        if not g.open:
            g.set_open(True)
            g.btn._chev.setPixmap(pixmap("up", theme.TEXT_MUTED, 14))
            default = g.subs[0]
            if not any(s.isChecked() for s in g.subs):
                default.click()
        else:
            g.set_open(False)
            g.btn._chev.setPixmap(pixmap("down", theme.TEXT_MUTED, 14))

    # ------------------------------------------------------------------ üst çubuk
    def _build_topbar(self) -> QFrame:
        top = QFrame(); top.setObjectName("topbar"); top.setFixedHeight(68)
        h = QHBoxLayout(top); h.setContentsMargins(24, 0, 20, 0); h.setSpacing(10)
        self.search = SearchBox("Rapor veya veri ara…  (Ctrl+F)", 320)
        h.addWidget(self.search)
        h.addStretch()
        new = QPushButton("  Yeni Rapor Oluştur"); new.setObjectName("primary")
        new.setIcon(icon("plus", "white", 15))
        self.new_menu = QMenu(new)
        self.new_menu.aboutToShow.connect(self._fill_new_menu)
        new.setMenu(self.new_menu)
        new.setStyleSheet("QPushButton::menu-indicator{image:none; width:0;}")
        up = QPushButton("  Ham Data Yükle"); up.setIcon(icon("upload", theme.TEXT, 15))
        up.clicked.connect(self.import_data)
        ex = QPushButton("  Dışa Aktar (Excel/PDF)"); ex.setIcon(icon("download", theme.TEXT, 15))
        ex.clicked.connect(self.export_current)
        for b in (new, up, ex):
            b.setMinimumHeight(36)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            h.addWidget(b)
        self.upd = QToolButton(); self.upd.setObjectName("bell")
        self.upd.setIcon(icon("refresh", theme.TEXT, 18)); self.upd.setIconSize(QSize(18, 18))
        self.upd.setToolTip("Güncellemeleri denetle")
        self.upd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd.clicked.connect(self.check_updates)
        self.upd_dot = QLabel(self.upd); self.upd_dot.setFixedSize(8, 8); self.upd_dot.move(21, 5)
        self.upd_dot.setStyleSheet(f"background:{theme.PRIMARY}; border-radius:4px; border:1px solid white;")
        self.upd_dot.hide()
        h.addWidget(self.upd)
        self.bell = QToolButton(); self.bell.setObjectName("bell")
        self.bell.setIcon(icon("bell", theme.TEXT, 19)); self.bell.setIconSize(QSize(19, 19))
        self.bell.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.bell.setStyleSheet("QToolButton::menu-indicator{image:none;}")
        self.bell_menu = QMenu(self.bell)
        self.bell.setMenu(self.bell_menu)
        self.dot = QLabel(self.bell); self.dot.setFixedSize(8, 8)
        self.dot.setStyleSheet(f"background:{theme.GREEN}; border-radius:4px; border:1px solid white;")
        self.dot.move(22, 5)
        h.addWidget(self.bell)
        return top

    # ------------------------------------------------------------------ eylemler
    def go(self, key: str, param=None):
        self.current_key = key
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        for gk, g in self.groups.items():
            if gk == key and not g.open:
                g.set_open(True)
                g.btn._chev.setPixmap(pixmap("up", theme.TEXT_MUTED, 14))
        btn = self.nav.get((key, param))
        if btn:
            btn.setChecked(True)
        if key in ("reports", "archive"):
            page.set_period(param)
        else:
            page.refresh()

    def _search_debounce(self):
        if not hasattr(self, "_st"):
            self._st = QTimer(self); self._st.setSingleShot(True); self._st.setInterval(250)
            self._st.timeout.connect(lambda: [p.set_search(self.search.text().strip()) for p in self.pages.values()])
        self._st.start()

    def _fill_new_menu(self):
        from .report_runner import run_report
        m = self.new_menu
        m.clear()
        for d in services.report_defs(self.db):
            m.addAction(icon("play", theme.PRIMARY, 14), d["name"],
                        lambda x=d["script_id"]: run_report(self, self.ctx, x))
        m.addSeparator()
        m.addAction("Özel rapor…  (Ctrl+N)", self.new_report)

    def new_report(self):
        period = self.pages["reports"].period if self.current_key == "reports" else "gunluk"
        did = self.pages["raw"].current if self.current_key == "raw" else None
        dlg = NewReportDialog(self.db, self, period=period, dataset_id=did)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all()

    def import_data(self):
        did = import_dialog(self, self.ctx)
        if did:
            self.go("raw")
            self.pages["raw"].show_dataset(did)

    def export_current(self):
        page = self.stack.currentWidget()
        fr = page.export_frame()
        if not fr or fr[0] is None or fr[0].empty:
            QMessageBox.information(self, "Dışa aktar", "Bu ekranda dışa aktarılacak veri yok.")
            return
        df, title = fr
        dst = ask_export_path(self, title)
        if not dst:
            return
        try:
            utils.export_frame(df, dst, title, utils.tr_date_long(dt.date.today()))
        except Exception as e:  # noqa
            QMessageBox.critical(self, "Dışa aktarılamadı", str(e))
            return
        utils.open_path(Path(dst).parent)

    def refresh_all(self):
        name = self.db.get("user_name") or "Semih KONAK"
        self.user_lbl.setText(name)
        self.title_lbl.setText(self.db.get("user_title"))
        self.avatar.setText("".join(w[0] for w in name.split()[:2]).upper())
        pend = self.db.q("SELECT id, name, status FROM reports WHERE archived=0 AND status IN ('onay_bekliyor','incelemede') "
                         "ORDER BY updated_at DESC LIMIT 15")
        self.bell_menu.clear()
        if pend:
            hdr = self.bell_menu.addAction(f"{len(pend)} rapor onay/inceleme bekliyor"); hdr.setEnabled(False)
            self.bell_menu.addSeparator()
            for r in pend:
                self.bell_menu.addAction(f"{r['name']}  ·  {STATUSES[r['status']]}",
                                         lambda x=r["id"]: open_report(self, self.db, x))
        else:
            a = self.bell_menu.addAction("Bekleyen bildirim yok"); a.setEnabled(False)
        self.dot.setVisible(bool(pend))
        self.dot.setStyleSheet(f"background:{theme.AMBER if pend else theme.GREEN}; border-radius:4px; border:1px solid white;")
        self.right.refresh()
        cur = self.stack.currentWidget()
        cur.refresh()  # diğer sayfalar açıldıklarında yenilenir

    # ------------------------------------------------------------------ sürükle bırak
    @staticmethod
    def _drop_paths(e) -> list[str]:
        from .pages.rawdata import DATA_EXTS
        if not e.mimeData().hasUrls():
            return []
        return [u.toLocalFile() for u in e.mimeData().urls()
                if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in DATA_EXTS]

    def dragEnterEvent(self, e):
        if self._drop_paths(e):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if self._drop_paths(e):
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = self._drop_paths(e)
        if not paths:
            return
        e.acceptProposedAction()
        self.go("raw")
        QTimer.singleShot(0, lambda: self._import_paths(paths))

    def _import_paths(self, paths):
        did = import_dialog(self, self.ctx, paths)
        if did:
            self.pages["raw"].show_dataset(did)

    def _bg_checked(self, info: dict):
        if info.get("count"):
            self._update_info = info
            self.upd_dot.show()
            self.upd.setToolTip(f"{info['count']} yeni güncelleme var. Tıklayın.")

    def check_updates(self):
        updater.UpdateDialog(self, self._update_info).exec()
        self._update_info = None
        self.upd_dot.hide()
        self.upd.setToolTip("Güncellemeleri denetle")

    def closeEvent(self, e):
        self.db.set("note", self.right.note.toPlainText())
        updater.wait_all(5000)
        super().closeEvent(e)
