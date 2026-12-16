"""QtCharts ile sade grafikler."""
from __future__ import annotations

from PySide6.QtCharts import (QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QLineSeries,
                              QPieSeries, QValueAxis)
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen

from . import theme

SERIES_COLORS = ["#2563C9", "#00733F", "#E0A526", "#7C8DB5", "#C2410C", "#0E7490", "#9333EA", "#64748B"]


def _base_chart() -> QChart:
    c = QChart()
    c.setBackgroundVisible(False)
    c.setPlotAreaBackgroundVisible(False)
    c.setMargins(QMargins(4, 4, 4, 4))
    c.setAnimationOptions(QChart.AnimationOption.SeriesAnimations)
    c.legend().setAlignment(Qt.AlignmentFlag.AlignTop)
    c.legend().setFont(theme.font(9))
    c.legend().setLabelColor(QColor(theme.TEXT_MUTED))
    return c


def _style_axis(ax, grid=True):
    ax.setLabelsFont(theme.font(8.5))
    ax.setLabelsColor(QColor(theme.TEXT_MUTED))
    ax.setLinePen(QPen(QColor(theme.BORDER)))
    ax.setGridLineVisible(grid)
    ax.setGridLinePen(QPen(QColor("#EEF1F5")))


def view(chart: QChart) -> QChartView:
    v = QChartView(chart)
    v.setRenderHint(QPainter.RenderHint.Antialiasing)
    v.setStyleSheet("background: transparent;")
    return v


def bar_line_chart(categories: list[str], bars: dict[str, list[float]], line: tuple[str, list[float]] | None = None,
                   horizontal_legend=True) -> QChart:
    c = _base_chart()
    bs = QBarSeries()
    bs.setBarWidth(0.55)
    for i, (name, vals) in enumerate(bars.items()):
        s = QBarSet(name)
        s.append([float(v) for v in vals])
        col = QColor(SERIES_COLORS[i % len(SERIES_COLORS)])
        if i == 0 and line:
            col = QColor("#BFD3F2")
        s.setColor(col)
        s.setBorderColor(col)
        bs.append(s)
    c.addSeries(bs)
    ax = QBarCategoryAxis()
    ax.append(categories)
    _style_axis(ax, grid=False)
    ay = QValueAxis()
    _style_axis(ay)
    ay.setLabelFormat("%d")
    mx = max([max(v) if v else 0 for v in bars.values()] + ([max(line[1])] if line and line[1] else [0]))
    ay.setRange(0, max(4, mx * 1.2))
    ay.setTickCount(5)
    c.addAxis(ax, Qt.AlignmentFlag.AlignBottom)
    c.addAxis(ay, Qt.AlignmentFlag.AlignLeft)
    bs.attachAxis(ax)
    bs.attachAxis(ay)
    if line:
        ls = QLineSeries()
        ls.setName(line[0])
        for i, v in enumerate(line[1]):
            ls.append(i, float(v))
        pen = QPen(QColor(theme.PRIMARY), 2.4)
        ls.setPen(pen)
        ls.setPointsVisible(True)
        c.addSeries(ls)
        ax2 = QValueAxis()
        ax2.setRange(-0.5, len(categories) - 0.5)
        ax2.setVisible(False)
        c.addAxis(ax2, Qt.AlignmentFlag.AlignBottom)
        ls.attachAxis(ax2)
        ls.attachAxis(ay)
    return c


def line_chart(categories: list[str], series: dict[str, list[float]]) -> QChart:
    c = _base_chart()
    ax = QBarCategoryAxis(); ax.append(categories); _style_axis(ax, grid=False)
    ay = QValueAxis(); _style_axis(ay)
    c.addAxis(ax, Qt.AlignmentFlag.AlignBottom)
    c.addAxis(ay, Qt.AlignmentFlag.AlignLeft)
    mx = 0.0
    mn = 0.0
    for i, (name, vals) in enumerate(series.items()):
        s = QLineSeries(); s.setName(name)
        for j, v in enumerate(vals):
            s.append(j, float(v))
            mx = max(mx, float(v)); mn = min(mn, float(v))
        s.setPen(QPen(QColor(SERIES_COLORS[i % len(SERIES_COLORS)]), 2.4))
        s.setPointsVisible(True)
        c.addSeries(s)
        s.attachAxis(ax); s.attachAxis(ay)
    ay.setRange(mn * 1.1 if mn < 0 else 0, mx * 1.15 if mx else 1)
    return c


def pie_chart(labels: list[str], values: list[float]) -> QChart:
    c = _base_chart()
    c.legend().setAlignment(Qt.AlignmentFlag.AlignRight)
    s = QPieSeries()
    s.setHoleSize(0.45)
    total = sum(values) or 1
    for i, (l, v) in enumerate(zip(labels, values)):
        sl = s.append(f"{l} ({v / total:.0%})", float(v))
        sl.setBrush(QBrush(QColor(SERIES_COLORS[i % len(SERIES_COLORS)])))
        sl.setBorderColor(QColor("white"))
    c.addSeries(s)
    return c
