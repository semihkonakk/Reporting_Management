"""Ortak arayüz parçaları: kartlar, rozetler, tablo modeli, ilerleme halkası."""
from __future__ import annotations

import pandas as pd
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QSizePolicy, QTableWidget,
                               QToolButton, QVBoxLayout, QWidget)

from . import theme
from .db import STATUSES
from .icons import icon, pixmap


def shadow(w: QWidget, blur: int = 22, alpha: int = 16, dy: int = 3) -> None:
    eff = QGraphicsDropShadowEffect(w)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    eff.setColor(QColor(15, 23, 42, alpha))
    w.setGraphicsEffect(eff)


def label(text: str = "", obj: str | None = None, wrap: bool = False) -> QLabel:
    l = QLabel(text)
    if obj:
        l.setObjectName(obj)
    l.setWordWrap(wrap)
    return l


class Card(QFrame):
    def __init__(self, title: str | None = None, parent=None, margins=(18, 16, 18, 16), spacing=10, use_shadow=True):
        super().__init__(parent)
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(*margins)
        self.lay.setSpacing(spacing)
        self.header = None
        if title:
            self.header = QHBoxLayout()
            self.title_lbl = label(title, "h2")
            self.header.addWidget(self.title_lbl)
            self.header.addStretch()
            self.lay.addLayout(self.header)
        if use_shadow:
            shadow(self)


class IconTile(QLabel):
    """Yumuşak renkli kare zemin üzerinde simge."""

    def __init__(self, name: str, color: str, bg: str, size: int = 34):
        super().__init__()
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setPixmap(pixmap(name, color, int(size * 0.55)))
        self.setStyleSheet(f"background:{bg}; border-radius:8px;")


class StatCard(Card):
    def __init__(self, icon_name: str, title: str, color=theme.PRIMARY, bg=theme.PRIMARY_SOFT):
        super().__init__(margins=(16, 14, 16, 14), spacing=4)
        self.setMinimumHeight(118)
        self.lay.addWidget(IconTile(icon_name, color, bg))
        self.lay.addSpacing(6)
        self.title = label(title, "statTitle")
        self.value = label("0", "statValue")
        self.hint = label("", "muted")
        for w in (self.title, self.value, self.hint):
            self.lay.addWidget(w)

    def set(self, value: str, hint: str = "", hint_color: str | None = None):
        self.value.setText(value)
        self.hint.setText(hint)
        if hint_color:
            self.hint.setStyleSheet(f"color:{hint_color};")


class InlineStatCard(Card):
    """Simge ile başlığın aynı satırda olduğu kompakt kart (rapor sayfaları)."""

    def __init__(self, icon_name: str, title: str, color=theme.PRIMARY):
        super().__init__(margins=(16, 12, 16, 12), spacing=2)
        row = QHBoxLayout()
        row.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(pixmap(icon_name, color, 16))
        row.addWidget(ic)
        row.addWidget(label(title, "statTitle"))
        row.addStretch()
        self.lay.addLayout(row)
        self.value = label("0", "statValue")
        self.value.setStyleSheet("font-size:21px;")
        self.hint = label("", "muted")
        self.lay.addWidget(self.value)
        self.lay.addWidget(self.hint)

    def set(self, value: str, hint: str = "", hint_html: bool = False):
        self.value.setText(value)
        if hint_html:
            self.hint.setTextFormat(Qt.TextFormat.RichText)
        self.hint.setText(hint)


class Badge(QWidget):
    def __init__(self, status: str, text: str | None = None):
        super().__init__()
        fg, bg = theme.STATUS_STYLE.get(status, (theme.TEXT_MUTED, theme.SLATE_SOFT))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 6, 0)
        l = QLabel(text or STATUSES.get(status, status))
        l.setFixedHeight(22)
        l.setMinimumWidth(QFontMetrics(theme.font(9, QFont.Weight.DemiBold)).horizontalAdvance(l.text()) + 30)
        l.setStyleSheet(f"color:{fg}; background:{bg}; border:1px solid {fg}33; border-radius:11px;"
                        f"padding:0 9px; font-size:11.5px; font-weight:600;")
        lay.addWidget(l, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addStretch()


class SearchBox(QLineEdit):
    def __init__(self, placeholder: str, width: int | None = None):
        super().__init__()
        self.setObjectName("search")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.addAction(icon("search", theme.TEXT_SOFT, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.setStyleSheet("padding-left: 6px;")
        if width:
            self.setFixedWidth(width)
        self.setMinimumHeight(36)


def icon_button(name: str, tip: str, color=theme.TEXT_MUTED, size: int = 16) -> QToolButton:
    b = QToolButton()
    b.setObjectName("iconBtn")
    b.setIcon(icon(name, color, size))
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def actions_cell(buttons: list[QToolButton]) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(4, 0, 4, 0)
    lay.setSpacing(2)
    for b in buttons:
        lay.addWidget(b)
    lay.addStretch()
    return w


def make_table(headers: list[str], stretch_col: int | None = None) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(44)
    t.setShowGrid(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    t.setWordWrap(False)
    t.setTextElideMode(Qt.TextElideMode.ElideRight)
    h = t.horizontalHeader()
    h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    h.setHighlightSections(False)
    h.setMaximumSectionSize(420)
    h.setStretchLastSection(True)
    for i in range(len(headers)):
        h.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch if i == stretch_col
                               else QHeaderView.ResizeMode.ResizeToContents)
    t.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    return t


def fit_widget_columns(t: QTableWidget) -> None:
    """Hücre bileşeni (rozet, butonlar) içeren sütunları içeriğe göre sabitler."""
    for c in range(t.columnCount()):
        ws = [t.cellWidget(r, c) for r in range(t.rowCount())]
        ws = [w for w in ws if w is not None]
        if ws:
            width = max(w.sizeHint().width() for w in ws) + 8
            hdr = t.horizontalHeader()
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            t.setColumnWidth(c, max(width, hdr.sectionSizeHint(c)))


def setup_view(v) -> None:
    v.horizontalHeader().setStretchLastSection(True)
    v.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    v.setWordWrap(False)
    v.setShowGrid(False)


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic = IconTile(icon_name, theme.PRIMARY, theme.PRIMARY_SOFT, 46)
        lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignHCenter)
        t = label(title, "h2")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s = label(text, "sub", wrap=True)
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        lay.addWidget(s)


class ProgressRing(QWidget):
    def __init__(self, size: int = 30):
        super().__init__()
        self.value = 0.0
        self.setFixedSize(size, size)

    def set_value(self, v: float):
        self.value = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(3, 3, self.width() - 6, self.height() - 6)
        pen = QPen(QColor(theme.SLATE_SOFT), 4)
        p.setPen(pen)
        p.drawEllipse(r)
        pen.setColor(QColor(theme.PRIMARY))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 90 * 16, int(-self.value * 360 * 16))


class DataFrameModel(QAbstractTableModel):
    def __init__(self, df: pd.DataFrame | None = None):
        super().__init__()
        self.df = df if df is not None else pd.DataFrame()

    def set_df(self, df: pd.DataFrame):
        self.beginResetModel()
        self.df = df
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.df)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.df.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        v = self.df.iat[index.row(), index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            if pd.isna(v):
                return ""
            if isinstance(v, float):
                return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            if isinstance(v, pd.Timestamp):
                return v.strftime("%d.%m.%Y") if v.hour == v.minute == 0 else v.strftime("%d.%m.%Y %H:%M")
            return str(v)
        if role == Qt.ItemDataRole.UserRole:
            if pd.isna(v):
                return None
            if isinstance(v, pd.Timestamp):
                return v.to_pydatetime()
            if hasattr(v, "item"):
                return v.item()
            return v
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self.df.columns[section])
        return str(section + 1)
