"""Arşiv ekranı."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QPushButton

from .. import theme, utils
from ..db import PERIODS
from ..paths import data_dir
from ..widgets import Card, EmptyState, InlineStatCard, SearchBox, make_table
from .base import Page, attach_context_menu, fill_report_table, reports_to_frame

COLS = ["Rapor Adı", "Kategori", "Dönem", "Tarih", "Arşiv Tarihi", "Boyut", "Durum", "İşlemler"]


class ArchivePage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.header("Arşiv", "Arşivlenen raporlarınız dönem ve yıla göre saklanır", crumb="Arşiv")

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.period = QComboBox()
        self.period.addItem("Dönem: Tümü", None)
        for k, v in PERIODS.items():
            self.period.addItem(f"Dönem: {v}", k)
        self.year = QComboBox()
        self.local_search = SearchBox("Arşivde ara…")
        folder = QPushButton("Arşiv klasörünü aç")
        folder.clicked.connect(lambda: utils.open_path(data_dir() / "arsiv"))
        for w in (self.period, self.year):
            w.setMinimumHeight(36)
            bar.addWidget(w)
        bar.addWidget(self.local_search, 1)
        bar.addWidget(folder)
        self.body.addLayout(bar)
        self.period.currentIndexChanged.connect(self.refresh)
        self.year.currentIndexChanged.connect(self.refresh)
        self.local_search.textChanged.connect(self.refresh)

        grid = QGridLayout()
        grid.setSpacing(16)
        self.cards = {}
        for i, (k, v) in enumerate(PERIODS.items()):
            self.cards[k] = InlineStatCard("archive", f"{v} Arşiv")
            grid.addWidget(self.cards[k], 0, i)
        self.body.addLayout(grid)

        self.list_card = Card("Arşivlenen Raporlar")
        self.table = make_table(COLS)
        attach_context_menu(self.table, self, ctx, archived=True)
        self.empty = EmptyState("archive", "Arşiv boş", "Rapor listelerinde arşiv simgesine basarak raporları buraya taşıyabilirsiniz.")
        self.list_card.lay.addWidget(self.table)
        self.list_card.lay.addWidget(self.empty)
        self.body.addWidget(self.list_card)
        self.body.addStretch()

    def set_period(self, period):
        i = self.period.findData(period)
        self.period.setCurrentIndex(max(i, 0))
        self.refresh()

    def _fill_years(self):
        cur = self.year.currentData()
        self.year.blockSignals(True)
        self.year.clear()
        self.year.addItem("Yıl: Tümü", None)
        for r in self.db.q("SELECT DISTINCT substr(report_date,1,4) y FROM reports WHERE archived=1 ORDER BY y DESC"):
            if r["y"]:
                self.year.addItem(f"Yıl: {r['y']}", r["y"])
        self.year.setCurrentIndex(max(self.year.findData(cur), 0))
        self.year.blockSignals(False)

    def _rows(self):
        y = self.year.currentData()
        search = " ".join(x for x in (self.search_text, self.local_search.text()) if x).strip() or None
        return self.db.reports(period=self.period.currentData(), archived=1,
                               date_from=f"{y}-01-01" if y else None, date_to=f"{y}-12-31" if y else None,
                               search=search)

    def refresh(self):
        self._fill_years()
        p = self.period.currentData()
        self.title_lbl.setText(f"{PERIODS[p]} Arşiv" if p else "Arşiv")
        self.crumb_lbl.setText(f"Arşiv  ›  <b style='color:{theme.TEXT}'>{PERIODS[p] if p else 'Tümü'}</b>")
        rows = self._rows()
        fill_report_table(self.table, rows, self.ctx, self, archived=True, columns=COLS)
        self.table.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        for k, card in self.cards.items():
            r = self.db.one("SELECT COUNT(*) c, COALESCE(SUM(size_bytes),0) s FROM reports WHERE archived=1 AND period=?", (k,))
            card.set(f"{r['c']} Rapor", utils.fmt_size(r["s"]))

    def export_frame(self):
        return reports_to_frame(self._rows()), "Arşiv Listesi"
