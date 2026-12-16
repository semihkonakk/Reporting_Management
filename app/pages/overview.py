"""Genel Bakış ekranı."""
from __future__ import annotations

import datetime as dt

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton

from .. import charts, services, theme, utils
from ..icons import icon
from ..widgets import Card, EmptyState, StatCard, make_table
from .base import Page, attach_context_menu, fill_report_table, reports_to_frame

COLS = ["Rapor Adı", "Kategori", "Dönem", "Tarih", "Boyut", "Durum", "İşlemler"]


class OverviewPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.header("Genel Bakış", "Rapor ve veri yönetim paneli")

        grid = QGridLayout()
        grid.setSpacing(16)
        self.c_total = StatCard("file", "Toplam Rapor")
        self.c_data = StatCard("database", "Ham Veri Setleri")
        self.c_arch = StatCard("archive", "Arşivlenen Raporlar")
        self.c_pend = StatCard("alert", "Bekleyen Onaylar", theme.AMBER, theme.AMBER_SOFT)
        for i, c in enumerate((self.c_total, self.c_data, self.c_arch, self.c_pend)):
            grid.addWidget(c, 0, i)
        self.body.addLayout(grid)

        self.quick = Card("Tek Tuşla Raporlar")
        self.quick_row = QHBoxLayout()
        self.quick_row.setSpacing(10)
        self.quick.lay.addLayout(self.quick_row)
        self.body.addWidget(self.quick)

        self.recent = Card("Son Eklenen ve İşlenen Raporlar")
        all_btn = QPushButton("Tümünü gör")
        all_btn.setObjectName("link")
        all_btn.clicked.connect(lambda: self.ctx.navigate.emit("reports", "gunluk"))
        self.recent.header.addWidget(all_btn)
        self.table = make_table(COLS)
        attach_context_menu(self.table, self, ctx)
        self.empty = EmptyState("file", "Henüz rapor yok",
                                "Üstteki ‘Yeni Rapor Oluştur’ ile ilk raporunuzu ekleyin.")
        self.recent.lay.addWidget(self.table)
        self.recent.lay.addWidget(self.empty)
        self.body.addWidget(self.recent)

        self.flow = Card("Haftalık Rapor Akışı")
        self.flow.setMinimumHeight(300)
        self.chart_view = charts.view(charts.bar_line_chart([], {"": []}))
        self.flow.lay.addWidget(self.chart_view)
        self.body.addWidget(self.flow)
        self.body.addStretch()

    def _fill_quick(self):
        from ..report_runner import run_report
        while self.quick_row.count():
            it = self.quick_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        defs = services.report_defs(self.db)
        for d in defs:
            b = QPushButton("  " + d["name"])
            b.setObjectName("primary")
            b.setIcon(icon("play", "white", 14))
            b.setMinimumHeight(38)
            b.setToolTip(d["description"])
            b.clicked.connect(lambda _=False, x=d["script_id"]: run_report(self, self.ctx, x))
            self.quick_row.addWidget(b)
        self.quick_row.addStretch()
        self.quick.setVisible(bool(defs))

    def refresh(self):
        self._fill_quick()
        db = self.db
        today = dt.date.today()
        week_start = today - dt.timedelta(days=today.weekday())
        total = db.one("SELECT COUNT(*) c FROM reports WHERE archived=0")["c"]
        this_week = db.one("SELECT COUNT(*) c FROM reports WHERE date(created_at)>=?", (week_start.isoformat(),))["c"]
        self.c_total.set(f"{total:,}".replace(",", "."), f"+{this_week} bu hafta")
        ds = db.one("SELECT COUNT(*) c, COALESCE(SUM(size_bytes),0) s, MAX(imported_at) m FROM datasets")
        self.c_data.set(f"{ds['c']}", f"{utils.fmt_size(ds['s'])} · son: {utils.fmt_dt(ds['m'], True) if ds['m'] else '-'}")
        ar = db.one("SELECT COUNT(*) c, COALESCE(SUM(size_bytes),0) s FROM reports WHERE archived=1")
        self.c_arch.set(f"{ar['c']:,}".replace(",", "."), f"Toplam {utils.fmt_size(ar['s'])}")
        pend = db.one("SELECT COUNT(*) c FROM reports WHERE archived=0 AND status IN ('onay_bekliyor','incelemede')")["c"]
        drafts = db.one("SELECT COUNT(*) c FROM reports WHERE archived=0 AND status='taslak'")["c"]
        self.c_pend.set(str(pend), f"Taslak: {drafts}")

        rows = db.reports(archived=0, search=self.search_text or None, limit=8)
        fill_report_table(self.table, rows, self.ctx, self, columns=COLS)
        self.table.setVisible(bool(rows))
        self.empty.setVisible(not rows)

        # Son 8 hafta
        cats, rep, dat = [], [], []
        for k in range(7, -1, -1):
            ws = week_start - dt.timedelta(weeks=k)
            we = ws + dt.timedelta(days=6)
            cats.append(f"{ws:%d.%m}")
            rep.append(db.one("SELECT COUNT(*) c FROM reports WHERE date(created_at) BETWEEN ? AND ?",
                              (ws.isoformat(), we.isoformat()))["c"])
            dat.append(db.one("SELECT COUNT(*) c FROM datasets WHERE date(imported_at) BETWEEN ? AND ?",
                              (ws.isoformat(), we.isoformat()))["c"])
        self.chart_view.setChart(charts.bar_line_chart(cats, {"Ham Data": dat}, ("Raporlar", rep)))

    def export_frame(self):
        return reports_to_frame(self.db.reports(archived=0, search=self.search_text or None)), "Tüm Raporlar"
