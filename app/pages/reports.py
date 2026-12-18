"""Günlük / Haftalık / Aylık rapor ekranı."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QMessageBox, QPushButton, QWidget

from .. import services, theme, utils
from ..db import PERIODS, STATUSES
from ..dialogs import NewReportDialog
from ..icons import icon
from ..widgets import Card, EmptyState, InlineStatCard, SearchBox, icon_button, label, make_table
from .base import Page, attach_context_menu, fill_report_table, reports_to_frame

COLS = ["Rapor Adı", "Kategori", "Tarih", "Saat", "Dosya", "Durum", "İşlemler"]


def period_range(period: str, anchor: dt.date) -> tuple[dt.date, dt.date]:
    if period == "haftalik":
        s = anchor - dt.timedelta(days=anchor.weekday())
        return s, s + dt.timedelta(days=6)
    if period == "aylik":
        s = anchor.replace(day=1)
        e = (s.replace(year=s.year + 1, month=1) if s.month == 12 else s.replace(month=s.month + 1)) - dt.timedelta(days=1)
        return s, e
    return anchor, anchor


def period_label(period: str, anchor: dt.date) -> str:
    s, e = period_range(period, anchor)
    if period == "haftalik":
        return f"{s:%d.%m} – {e:%d.%m.%Y}"
    if period == "aylik":
        return f"{utils.AYLAR[s.month - 1]} {s.year}"
    return utils.tr_date(s)


class ReportsPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.period = "gunluk"
        self.anchor = dt.date.today()
        self.header("Günlük Raporlar", "", crumb="Raporlar")

        # Filtre çubuğu
        bar = QHBoxLayout()
        bar.setSpacing(10)
        datebox = QFrame()
        datebox.setObjectName("card")
        dl = QHBoxLayout(datebox)
        dl.setContentsMargins(10, 2, 6, 2)
        dl.setSpacing(4)
        cal = label()
        cal.setPixmap(icon("calendar", theme.TEXT_MUTED, 16).pixmap(16, 16))
        self.date_lbl = label("")
        self.date_lbl.setStyleSheet("font-weight:600; font-size:12.5px; padding: 0 6px;")
        prev_b = icon_button("left", "Önceki")
        next_b = icon_button("right", "Sonraki")
        today_b = QPushButton("Bugün")
        today_b.setStyleSheet("border:none; padding:6px 8px;")
        prev_b.clicked.connect(lambda: self._shift(-1))
        next_b.clicked.connect(lambda: self._shift(1))
        today_b.clicked.connect(self._today)
        for w in (cal, self.date_lbl, prev_b, today_b, next_b):
            dl.addWidget(w)
        bar.addWidget(datebox)

        self.status = QComboBox()
        self.status.addItem("Durum: Tümü", None)
        for k, v in STATUSES.items():
            self.status.addItem(f"Durum: {v}", k)
        self.category = QComboBox()
        self.status.currentIndexChanged.connect(self.refresh)
        self.category.currentIndexChanged.connect(self.refresh)
        self.local_search = SearchBox("Bu listede ara…")
        self.local_search.textChanged.connect(self.refresh)
        for w in (self.status, self.category):
            w.setMinimumHeight(36)
            bar.addWidget(w)
        bar.addWidget(self.local_search, 1)
        self.body.addLayout(bar)

        grid = QGridLayout()
        grid.setSpacing(16)
        self.c_total = InlineStatCard("file", "Toplam Rapor")
        self.c_pend = InlineStatCard("alert", "Onay Bekleyenler", theme.AMBER)
        self.c_last = InlineStatCard("refresh", "Son Güncelleme")
        for i, c in enumerate((self.c_total, self.c_pend, self.c_last)):
            grid.addWidget(c, 0, i)
        self.body.addLayout(grid)

        # Hızlı betik çalıştırma
        self.quick = Card("Hızlı Çalıştır")
        self.quick_row = QHBoxLayout()
        self.quick_row.setSpacing(8)
        self.quick.lay.addLayout(self.quick_row)
        self.body.addWidget(self.quick)

        self.list_card = Card("Rapor Listesi")
        self.table = make_table(COLS)
        attach_context_menu(self.table, self, ctx)
        self.empty = EmptyState("file", "Bu dönemde rapor yok",
                                "Yeni bir rapor oluşturun ya da tarihi değiştirin.")
        self.footer = label("", "muted")
        self.list_card.lay.addWidget(self.table)
        self.list_card.lay.addWidget(self.empty)
        self.list_card.lay.addWidget(self.footer)
        self.body.addWidget(self.list_card)
        self.body.addStretch()

    # ------------------------------------------------------------------
    def set_period(self, period: str):
        self.period = period or "gunluk"
        self.anchor = dt.date.today()
        self.refresh()

    def _shift(self, n: int):
        if self.period == "haftalik":
            self.anchor += dt.timedelta(weeks=n)
        elif self.period == "aylik":
            m = self.anchor.month - 1 + n
            self.anchor = dt.date(self.anchor.year + m // 12, m % 12 + 1, 1)
        else:
            self.anchor += dt.timedelta(days=n)
        self.refresh()

    def _today(self):
        self.anchor = dt.date.today()
        self.refresh()

    def _run_script(self, sid: int):
        if any(d["script_id"] == sid for d in services.report_defs(self.db)):
            from ..report_runner import run_report
            day = None
            today = dt.date.today()
            if self.period == "gunluk" and self.anchor != today:
                if self.anchor > today:
                    QMessageBox.information(self, "İleri tarih", "İleri bir tarih için rapor oluşturulamaz.")
                    return
                if QMessageBox.question(
                        self, "Geçmiş gün", f"Rapor {utils.tr_date(self.anchor)} tarihi için, o güne ait yüklenmiş "
                        "ham datalarla oluşturulsun mu?") != QMessageBox.StandardButton.Yes:
                    return
                day = self.anchor
            run_report(self, self.ctx, sid, day)
            return
        dlg = NewReportDialog(self.db, self, period=self.period, script_id=sid)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.ctx.changed.emit()

    def _fill_categories(self):
        cur = self.category.currentData()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("Kategori: Tümü", None)
        cats = set(self.db.categories()) | {r["category"] for r in self.db.q("SELECT DISTINCT category FROM reports") if r["category"]}
        for c in sorted(cats):
            self.category.addItem(f"Kategori: {c}", c)
        i = self.category.findData(cur)
        self.category.setCurrentIndex(max(i, 0))
        self.category.blockSignals(False)

    def _fill_quick(self):
        while self.quick_row.count():
            it = self.quick_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        scripts = [s for s in self.db.scripts() if s["period"] == self.period]
        for s in scripts:
            b = QPushButton("  " + s["name"])
            b.setIcon(icon("play", theme.PRIMARY, 14))
            b.setIconSize(QSize(14, 14))
            b.setToolTip(s["description"] or s["path"])
            b.clicked.connect(lambda _=False, x=s["id"]: self._run_script(x))
            self.quick_row.addWidget(b)
        if not scripts:
            l = label("Bu döneme ait kayıtlı betik yok. Ayarlar › Python Betikleri bölümünden ekleyebilirsiniz.", "muted")
            self.quick_row.addWidget(l)
        self.quick_row.addStretch()

    def _rows(self):
        s, e = period_range(self.period, self.anchor)
        search = " ".join(x for x in (self.search_text, self.local_search.text()) if x).strip() or None
        return self.db.reports(period=self.period, archived=0, date_from=s.isoformat(), date_to=e.isoformat(),
                               status=self.status.currentData(), category=self.category.currentData(), search=search)

    def refresh(self):
        name = PERIODS[self.period]
        self.title_lbl.setText(f"{name} Raporlar")
        self.crumb_lbl.setText(f"Raporlar  ›  <b style='color:{theme.TEXT}'>{name} Raporlar</b>")
        self.date_lbl.setText(period_label(self.period, self.anchor))
        s, e = period_range(self.period, self.anchor)
        self.sub_lbl.setText(f"{period_label(self.period, self.anchor)} dönemine ait {name.lower()} raporlar")
        self._fill_categories()
        self._fill_quick()

        rows = self._rows()
        fill_report_table(self.table, rows, self.ctx, self, columns=COLS)
        self.table.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.footer.setText(f"Toplam {len(rows)} kayıt gösteriliyor")

        all_rows = self.db.reports(period=self.period, archived=0, date_from=s.isoformat(), date_to=e.isoformat())
        done = sum(1 for r in all_rows if r["status"] == "tamamlandi")
        wait = len(all_rows) - done
        self.c_total.set(f"{len(all_rows)} Rapor",
                         f"<span style='color:{theme.GREEN}'>{done} tamamlandı</span>, "
                         f"<span style='color:{theme.AMBER}'>{wait} beklemede</span>", hint_html=True)
        pend = sum(1 for r in all_rows if r["status"] == "onay_bekliyor")
        rev = sum(1 for r in all_rows if r["status"] == "incelemede")
        self.c_pend.set(f"{pend} Rapor", f"İncelemede: {rev}")
        last = self.db.one("SELECT MAX(updated_at) m FROM reports WHERE period=?", (self.period,))["m"]
        if last:
            t = dt.datetime.fromisoformat(last)
            self.c_last.set(t.strftime("%H:%M"), utils.tr_date(t.date()))
        else:
            self.c_last.set("-", "Henüz kayıt yok")

    def export_frame(self):
        return reports_to_frame(self._rows()), f"{PERIODS[self.period]} Raporlar {period_label(self.period, self.anchor)}"
