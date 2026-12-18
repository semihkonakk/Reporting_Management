"""Renkler, yazı tipi ve Qt stil sayfası."""
from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase

from .paths import resource_dir

# Palet
BG = "#F4F6FA"          # kırık beyaz / açık gri zemin
SURFACE = "#FFFFFF"
BORDER = "#E4E8EF"
BORDER_STRONG = "#D5DBE5"
TEXT = "#1E293B"        # koyu lacivert
TEXT_MUTED = "#64748B"
TEXT_SOFT = "#94A3B8"
PRIMARY = "#2563C9"     # kurumsal mavi
PRIMARY_HOVER = "#1D4FA6"
PRIMARY_SOFT = "#E8F0FC"
GREEN = "#00733F"
GREEN_SOFT = "#E3F3EA"
AMBER = "#A15C07"
AMBER_SOFT = "#FDF1D8"
RED = "#B42318"
RED_SOFT = "#FDECEA"
SLATE_SOFT = "#EEF1F5"
NOTE_BG = "#FFF8E1"
NOTE_BORDER = "#F3DC8B"

STATUS_STYLE = {
    "tamamlandi": (GREEN, GREEN_SOFT),
    "incelemede": (AMBER, AMBER_SOFT),
    "onay_bekliyor": ("#B45309", "#FFEBC7"),
    "taslak": (TEXT_MUTED, SLATE_SOFT),
    "arsiv": (PRIMARY, PRIMARY_SOFT),
    "hata": (RED, RED_SOFT),
}

FONT_FAMILY = "Inter"


def load_fonts() -> str:
    global FONT_FAMILY
    fam = None
    for f in sorted((resource_dir() / "assets" / "fonts").glob("*.ttf")):
        fid = QFontDatabase.addApplicationFont(str(f))
        if fid >= 0 and not fam:
            fams = QFontDatabase.applicationFontFamilies(fid)
            fam = fams[0] if fams else None
    FONT_FAMILY = fam or "Segoe UI"
    return FONT_FAMILY


def font(size: float = 10, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPointSizeF(size)
    f.setWeight(weight)
    return f


def stylesheet() -> str:
    return f"""
* {{ font-family: '{FONT_FAMILY}'; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget#content, QWidget#page {{ background: {BG}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

/* Kenar çubuğu ve üst çubuk */
QFrame#sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
QFrame#topbar {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
QFrame#rightpanel {{ background: {BG}; border-left: 1px solid {BORDER}; }}
QLabel#brand {{ font-size: 15px; font-weight: 700; letter-spacing: 0.3px; }}
QPushButton#navItem {{
    text-align: left; padding: 9px 12px; border: none; border-radius: 8px;
    font-size: 13px; color: {TEXT}; background: transparent;
}}
QPushButton#navItem:hover {{ background: {SLATE_SOFT}; }}
QPushButton#navItem:checked {{ background: {PRIMARY_SOFT}; color: {PRIMARY}; font-weight: 600; }}
QPushButton#navSub {{
    text-align: left; padding: 7px 12px 7px 38px; border: none; border-radius: 8px;
    font-size: 12.5px; color: {TEXT_MUTED}; background: transparent;
}}
QPushButton#navSub:hover {{ background: {SLATE_SOFT}; color: {TEXT}; }}
QPushButton#navSub:checked {{ background: {PRIMARY_SOFT}; color: {PRIMARY}; font-weight: 600; }}

/* Kartlar */
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#noteCard {{ background: {NOTE_BG}; border: 1px solid {NOTE_BORDER}; border-left: 4px solid #E9B949; border-radius: 10px; }}
QLabel#h1 {{ font-size: 24px; font-weight: 700; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; }}
QLabel#sub {{ font-size: 12.5px; color: {TEXT_MUTED}; }}
QLabel#muted {{ font-size: 11.5px; color: {TEXT_MUTED}; }}
QLabel#statTitle {{ font-size: 12.5px; color: {TEXT_MUTED}; }}
QLabel#statValue {{ font-size: 24px; font-weight: 700; }}
QLabel#crumb {{ font-size: 12px; color: {TEXT_MUTED}; }}
QLabel#clock {{ font-size: 30px; font-weight: 700; }}
QLabel#dateLbl {{ font-size: 11.5px; color: {TEXT_MUTED}; font-weight: 500; letter-spacing: 0.3px; }}

/* Butonlar */
QPushButton {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 8px;
    padding: 7px 14px; font-size: 12.5px; font-weight: 600;
}}
QPushButton:hover {{ background: {SLATE_SOFT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {TEXT_SOFT}; }}
QPushButton#primary {{ background: {PRIMARY}; border: 1px solid {PRIMARY}; color: white; }}
QPushButton#primary:hover {{ background: {PRIMARY_HOVER}; border-color: {PRIMARY_HOVER}; }}
QPushButton#danger {{ color: {RED}; }}
QPushButton#danger:hover {{ background: {RED_SOFT}; }}
QPushButton#link {{ border: none; background: transparent; color: {PRIMARY}; padding: 4px 2px; text-align: left; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QToolButton#iconBtn {{ border: none; border-radius: 6px; padding: 3px; background: transparent; }}
QToolButton#iconBtn:hover {{ background: {SLATE_SOFT}; }}
QToolButton#bell {{ border: none; border-radius: 8px; padding: 6px; background: transparent; }}
QToolButton#bell:hover {{ background: {SLATE_SOFT}; }}

/* Girdi alanları */
QLineEdit, QComboBox, QDateEdit, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 8px;
    padding: 6px 10px; font-size: 12.5px; selection-background-color: {PRIMARY_SOFT}; selection-color: {TEXT};
}}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {PRIMARY}; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url(DOWN_ICON); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {SURFACE}; border: 1px solid {BORDER}; selection-background-color: {PRIMARY_SOFT}; selection-color: {TEXT}; outline: 0; padding: 4px; }}
QLineEdit#search {{ padding-left: 32px; background: {SURFACE}; }}

/* Tablolar */
QTableWidget, QTableView {{
    background: {SURFACE}; border: none; gridline-color: transparent; font-size: 12.5px;
    selection-background-color: {PRIMARY_SOFT}; selection-color: {TEXT}; alternate-background-color: #FAFBFD;
}}
QTableWidget::item, QTableView::item {{ padding: 0 8px; border-bottom: 1px solid #EEF1F5; }}
QHeaderView::section {{
    background: #F6F8FB; color: {TEXT_MUTED}; font-size: 12px; font-weight: 600;
    border: none; border-bottom: 1px solid {BORDER}; padding: 8px;
}}
QTableCornerButton::section {{ background: #F6F8FB; border: none; }}
QHeaderView {{ background: {SURFACE}; }}
QHeaderView::section:vertical {{ background: {SURFACE}; color: {TEXT_MUTED}; border: none;
    border-bottom: 1px solid #EEF1F5; padding: 0 6px; font-weight: 500; }}

QCheckBox {{ font-size: 12.5px; spacing: 9px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1.5px solid {BORDER_STRONG}; background: white; }}
QCheckBox::indicator:checked {{ background: {PRIMARY}; border-color: {PRIMARY}; image: url(CHECK_ICON); }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #CBD3DF; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #CBD3DF; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; margin-right: 4px; color: {TEXT_MUTED}; font-weight: 600; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {PRIMARY}; border-bottom: 2px solid {PRIMARY}; }}

QMenu {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; font-size: 12.5px; }}
QMenu::item:selected {{ background: {PRIMARY_SOFT}; color: {TEXT}; }}
QToolTip {{ background: {TEXT}; color: white; border: none; padding: 5px 8px; border-radius: 6px; }}
QDialog {{ background: {BG}; }}
QProgressBar {{ background: {SLATE_SOFT}; border: none; border-radius: 3px; height: 6px; }}
QProgressBar::chunk {{ background: {PRIMARY}; border-radius: 3px; }}
"""
