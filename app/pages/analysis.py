"""Analiz ve Grafikler ekranı."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSpinBox, QTableView)

from .. import busy, charts, services, utils
from ..db import STATUSES
from ..icons import icon
from ..paths import data_dir
from ..widgets import Card, DataFrameModel, label, setup_view
from .base import Page

AGG = {"Toplam": "sum", "Ortalama": "mean", "Adet": "count", "En Büyük": "max", "En Küçük": "min"}
CHART_TYPES = ["Sütun", "Çizgi", "Pasta"]


class AnalysisPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.df = pd.DataFrame()
        self.result = pd.DataFrame()
        self.header("Analiz ve Grafikler", "Rapor istatistiklerini ve ham verilerinizi görselleştirin")

        ctrl = Card(margins=(16, 12, 16, 12))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(4)
        self.source = QComboBox()
        self.xcol = QComboBox()
        self.ycol = QComboBox()
        self.agg = QComboBox(); self.agg.addItems(list(AGG))
        self.kind = QComboBox(); self.kind.addItems(CHART_TYPES)
        self.topn = QSpinBox(); self.topn.setRange(3, 100); self.topn.setValue(12)
        self.topn.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        for c, (t, w) in enumerate([("Kaynak", self.source), ("Kategori sütunu", self.xcol), ("Değer sütunu", self.ycol),
                                    ("Hesaplama", self.agg), ("Grafik", self.kind), ("İlk N", self.topn)]):
            g.addWidget(label(t, "muted"), 0, c)
            w.setMinimumHeight(34)
            g.addWidget(w, 1, c)
        g.setColumnStretch(0, 2)
        g.setColumnStretch(1, 2)
        g.setColumnStretch(2, 2)
        ctrl.lay.addLayout(g)
        self.body.addWidget(ctrl)
        self.source.currentIndexChanged.connect(self._source_changed)
        for w in (self.xcol, self.ycol, self.agg, self.kind):
            w.currentIndexChanged.connect(self.draw)
        self.topn.valueChanged.connect(self.draw)

        self.chart_card = Card("Grafik")
        png = QPushButton("PNG kaydet"); png.setIcon(icon("image", "#1E293B", 15)); png.clicked.connect(self._save_png)
        xls = QPushButton("Sonucu dışa aktar"); xls.setIcon(icon("download", "#1E293B", 15)); xls.clicked.connect(self._export)
        self.chart_card.header.addWidget(png)
        self.chart_card.header.addWidget(xls)
        self.chart_view = charts.view(charts.pie_chart([], []))
        self.chart_view.setMinimumHeight(360)
        self.chart_card.lay.addWidget(self.chart_view)
        self.body.addWidget(self.chart_card)

        self.stats_card = Card("Sayısal Özet")
        self.stats_view = QTableView()
        self.stats_view.verticalHeader().setVisible(False)
        self.stats_view.setMinimumHeight(220)
        self.stats_model = DataFrameModel()
        self.stats_view.setModel(self.stats_model)
        setup_view(self.stats_view)
        self.stats_card.lay.addWidget(self.stats_view)
        self.body.addWidget(self.stats_card)
        self.body.addStretch()

    # ------------------------------------------------------------------
    def _report_frame(self) -> pd.DataFrame:
        rows = self.db.q("SELECT * FROM reports")
        df = pd.DataFrame([dict(r) for r in rows])
        if df.empty:
            return pd.DataFrame(columns=["Kategori", "Durum", "Dönem", "Ay", "Adet", "Boyut (MB)"])
        return pd.DataFrame({
            "Kategori": df["category"].fillna("Genel"),
            "Durum": df["status"].map(STATUSES).fillna(df["status"]),
            "Dönem": df["period"].map({"gunluk": "Günlük", "haftalik": "Haftalık", "aylik": "Aylık"}),
            "Ay": df["report_date"].fillna("").str[:7],
            "Arşiv": df["archived"].map({0: "Aktif", 1: "Arşiv"}),
            "Adet": 1,
            "Boyut (MB)": (df["size_bytes"].fillna(0) / 1024 ** 2).round(2),
        })

    def _source_changed(self):
        src = self.source.currentData()
        try:
            if src == "reports":
                self.df = self._report_frame()
            elif isinstance(src, str) and src.startswith("ref:"):
                _, rid, *sheet = src.split(":", 2)
                busy.refdata(self, self.db, int(rid))
                self.df = services.load_refdata(self.db, int(rid), sheet[0] if sheet else None)
            else:
                busy.dataset(self, self.db, src)
                self.df = services.load_dataset(self.db, src)
        except Exception as e:  # noqa
            QMessageBox.critical(self, "Okunamadı", str(e))
            self.df = pd.DataFrame()
        cats = [c for c in self.df.columns]
        nums = [c for c in self.df.select_dtypes("number").columns]
        for cb, items in ((self.xcol, cats), (self.ycol, ["(Satır sayısı)"] + nums)):
            cb.blockSignals(True)
            cb.clear()
            cb.addItems([str(i) for i in items])
            cb.blockSignals(False)
        if src == "reports":
            self.xcol.setCurrentText("Kategori")
            self.ycol.setCurrentText("Adet")
        else:
            obj = [c for c in self.df.columns if pd.api.types.is_string_dtype(self.df[c]) or self.df[c].dtype == object]
            if obj:
                self.xcol.setCurrentText(str(obj[0]))
            if nums:
                self.ycol.setCurrentText(str(nums[0]))
        num = self.df.select_dtypes("number")
        if num.empty:
            self.stats_model.set_df(pd.DataFrame({"Bilgi": ["Sayısal sütun yok"]}))
        else:
            self.stats_model.set_df(services.summary_frame(self.df))
        self.stats_view.resizeColumnsToContents()
        self.draw()

    def draw(self):
        if self.df.empty or not self.xcol.currentText():
            self.chart_view.setChart(charts.pie_chart([], []))
            self.result = pd.DataFrame()
            return
        x = self._col(self.xcol.currentText())
        y = self.ycol.currentText()
        func = AGG[self.agg.currentText()]
        data = self.df.copy()
        if y == "(Satır sayısı)":
            res = data.groupby(x, dropna=False).size()
            yname = "Satır sayısı"
        else:
            yc = self._col(y)
            res = data.groupby(x, dropna=False)[yc].agg(func)
            yname = f"{y} ({self.agg.currentText()})"
        kind = self.kind.currentText()
        is_time = pd.api.types.is_datetime64_any_dtype(data[x]) or x == "Ay"
        if kind == "Çizgi" or is_time:
            res = res.sort_index()
            res = res.tail(self.topn.value())
        else:
            res = res.sort_values(ascending=False).head(self.topn.value())
        labels = [self._fmt(v) for v in res.index]
        vals = [float(v) if pd.notna(v) else 0.0 for v in res.values]
        self.result = pd.DataFrame({str(x): labels, yname: vals})
        if kind == "Pasta":
            chart = charts.pie_chart(labels, vals)
        elif kind == "Çizgi":
            chart = charts.line_chart(labels, {yname: vals})
        else:
            chart = charts.bar_line_chart(labels, {yname: vals})
        self.chart_view.setChart(chart)
        self.chart_card.title_lbl.setText(f"{yname} · {x} bazında")

    def _col(self, name):
        for c in self.df.columns:
            if str(c) == name:
                return c
        return name

    @staticmethod
    def _fmt(v) -> str:
        if isinstance(v, pd.Timestamp):
            return v.strftime("%d.%m.%Y")
        if pd.isna(v):
            return "(boş)"
        s = str(v)
        return s if len(s) <= 22 else s[:21] + "…"

    def _save_png(self):
        p, _ = QFileDialog.getSaveFileName(self, "Grafiği kaydet",
                                           str(data_dir() / "disa_aktarim" / f"grafik_{dt.datetime.now():%Y%m%d_%H%M}.png"),
                                           "PNG (*.png)")
        if p:
            self.chart_view.grab().save(p if p.lower().endswith(".png") else p + ".png")

    def _export(self):
        fr = self.export_frame()
        if not fr:
            return
        from ..dialogs import ask_export_path
        dst = ask_export_path(self, fr[1])
        if dst:
            utils.export_frame(fr[0], dst, fr[1])
            utils.open_path(Path(dst).parent)

    def refresh(self):
        cur = self.source.currentData()
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem("Rapor istatistikleri", "reports")
        for r in self.db.refdatas():
            sheets = [x for x in (r["sheets"] or "").split("|") if x]
            if len(sheets) > 1:
                for sh in sheets:
                    self.source.addItem(f"Sabit veri: {r['name']} · {sh}", f"ref:{r['id']}:{sh}")
            else:
                self.source.addItem(f"Sabit veri: {r['name']}", f"ref:{r['id']}")
        for d in self.db.datasets():
            self.source.addItem(f"Ham data: {d['name']}", d["id"])
        self.source.setCurrentIndex(max(self.source.findData(cur), 0))
        self.source.blockSignals(False)
        self._source_changed()

    def show_dataset(self, did):
        i = self.source.findData(did)
        if i >= 0:
            self.source.setCurrentIndex(i)

    def export_frame(self):
        if self.result.empty:
            return None
        return self.result, self.chart_card.title_lbl.text()
