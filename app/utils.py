"""Tarih biçimleri, dosya yardımcıları ve Excel/PDF dışa aktarma."""
from __future__ import annotations

import datetime as dt
import html
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
         "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def tr_date_long(d: dt.date) -> str:
    return f"{d.day} {AYLAR[d.month - 1]} {d.year}, {GUNLER[d.weekday()]}"


def tr_date(d: dt.date) -> str:
    return f"{d.day} {AYLAR[d.month - 1]} {d.year}"


def fmt_dt(iso: str | None, with_time=False) -> str:
    if not iso:
        return "-"
    try:
        t = dt.datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return t.strftime("%d.%m.%Y %H:%M" if with_time else "%d.%m.%Y")


def fmt_size(b: int | None) -> str:
    b = b or 0
    if b < 1024:
        return f"{b} B"
    if b < 1024 ** 2:
        return f"{b / 1024:.1f} KB"
    if b < 1024 ** 3:
        return f"{b / 1024 ** 2:.1f} MB"
    return f"{b / 1024 ** 3:.2f} GB"


def file_kind(path: str | None) -> str:
    ext = Path(path or "").suffix.lower()
    return {".xlsx": "Excel", ".xlsm": "Excel", ".xlsb": "Excel", ".xls": "Excel", ".csv": "CSV",
            ".pdf": "PDF", ".docx": "Word", ".doc": "Word"}.get(ext, ext.strip(".").upper() or "-")


def slug(text: str) -> str:
    tbl = str.maketrans("çğıöşüÇĞİÖŞÜ ", "cgiosuCGIOSU_")
    s = re.sub(r"[^A-Za-z0-9_\-]", "", text.translate(tbl))
    return s[:60] or "rapor"


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    i = 2
    while True:
        c = p.with_name(f"{p.stem}_{i}{p.suffix}")
        if not c.exists():
            return c
        i += 1


def open_path(path: str | Path) -> None:
    path = str(path)
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def copy_into(src: str, folder: Path, new_stem: str | None = None) -> Path:
    s = Path(src)
    dst = unique_path(folder / f"{new_stem or s.stem}{s.suffix}")
    shutil.copy2(s, dst)
    return dst


# ---------------------------------------------------------------------- okuma
def excel_engine(path: str) -> str | None:
    return "pyxlsb" if Path(path).suffix.lower() == ".xlsb" else None


def _mem(path: str):
    """Dosyayı belleğe alıp hemen kapatır. Böylece uygulama açıkken Excel dosyayı
    kilitli görmez ve kaydedebilir."""
    import io
    with open(path, "rb") as f:
        return io.BytesIO(f.read())


# Okunan tabloları dosyanın imzasıyla (yol, değişiklik zamanı, boyut) bellekte tutar. Aynı dosya
# önizleme, analiz ve rapor için tekrar tekrar diskten okunmaz; dosya değişince imza da değişir.
import threading
from collections import OrderedDict

_CACHE: "OrderedDict[tuple, object]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 12


def _sig(path: str) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (os.path.normcase(os.path.abspath(path)), st.st_mtime_ns, st.st_size)


def _cache_get(key):
    with _CACHE_LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
    return None


def _cache_put(key, value) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = value
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)


def _copy(v):
    if isinstance(v, dict):
        return {k: f.copy() for k, f in v.items()}
    return v.copy()


def cache_alias(src: str, dst: str) -> None:
    """dst, src'nin birebir kopyasıysa (copy2) src için okunmuş tabloları dst için de kullan."""
    a, b = _sig(src), _sig(dst)
    if not a or not b or a[1:] != b[1:]:
        return
    with _CACHE_LOCK:
        items = [(k, v) for k, v in _CACHE.items() if k[1] == a]
    for k, v in items:
        _cache_put((k[0], b) + k[2:], v)


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def sheet_names(path: str) -> list[str]:
    if Path(path).suffix.lower() == ".csv":
        return []
    try:
        with pd.ExcelFile(_mem(path), engine=excel_engine(path)) as xf:
            return list(xf.sheet_names)
    except Exception:
        return []


def read_all_sheets(path: str, header: int = 0) -> dict[str, pd.DataFrame]:
    """Excel dosyasındaki tüm sayfaları {sayfa adı: DataFrame} olarak okur."""
    if Path(path).suffix.lower() == ".csv":
        return {Path(path).stem: read_table(path, header=header)}
    sig = _sig(path)
    key = ("all", sig, header)
    hit = _cache_get(key) if sig else None
    if hit is not None:
        return _copy(hit)
    frames = pd.read_excel(_mem(path), sheet_name=None, header=header, engine=excel_engine(path))
    if sig:
        _cache_put(key, frames)
    return _copy(frames)


def read_table(path: str, sheet: str | None = None, nrows: int | None = None, header: int = 0) -> pd.DataFrame:
    if nrows is not None:
        return _read_table(path, sheet, nrows, header)
    sig = _sig(path)
    if not sig:
        return _read_table(path, sheet, nrows, header)
    key = ("t", sig, sheet or 0, header)
    hit = _cache_get(key)
    if hit is None:
        frames = _cache_get(("all", sig, header))  # tüm sayfalar daha önce okunduysa oradan al
        if frames is not None:
            names = list(frames)
            name = sheet if sheet is not None else (names[0] if names else None)
            hit = frames.get(name) if name is not None else None
    if hit is not None:
        return hit.copy()
    df = _read_table(path, sheet, nrows, header)
    _cache_put(key, df)
    return df.copy()


def _read_table(path: str, sheet: str | None = None, nrows: int | None = None, header: int = 0) -> pd.DataFrame:
    ext = Path(path).suffix.lower()
    if ext == ".csv":
        for enc in ("utf-8-sig", "cp1254", "latin-1"):
            try:
                return pd.read_csv(_mem(path), sep=None, engine="python", encoding=enc, nrows=nrows, header=header)
            except UnicodeDecodeError:
                continue
        raise ValueError("CSV dosyası okunamadı")
    if ext == ".pdf":
        raise ValueError("PDF dosyaları tablo olarak açılamaz")
    return pd.read_excel(_mem(path), sheet_name=sheet or 0, nrows=nrows, header=header, engine=excel_engine(path))


# ---------------------------------------------------------------------- Excel
def export_excel(frames: dict[str, pd.DataFrame], path: str, title: str | None = None) -> None:
    """Biçimlendirilmiş Excel çıktısı (başlık rengi, filtre, sabit başlık, sütun genişliği)."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    head_fill = PatternFill("solid", fgColor="2563C9")
    head_font = Font(bold=True, color="FFFFFF", name="Calibri", size=11)
    thin = Side(style="thin", color="E4E8EF")
    start_row = 3 if title else 1
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in frames.items():
            sname = re.sub(r"[\[\]\*\?/\\:]", "", str(name))[:31] or "Sayfa"
            df.to_excel(xw, sheet_name=sname, index=False, startrow=start_row - 1)
            ws = xw.sheets[sname]
            if title:
                ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=14, color="1E293B")
            for c in range(1, len(df.columns) + 1):
                cell = ws.cell(row=start_row, column=c)
                cell.fill = head_fill
                cell.font = head_font
                cell.alignment = Alignment(vertical="center")
                values = [str(df.columns[c - 1])] + [str(v) for v in df.iloc[:200, c - 1].tolist()]
                ws.column_dimensions[get_column_letter(c)].width = min(max(len(v) for v in values) + 3, 60)
            for row in ws.iter_rows(min_row=start_row + 1, max_row=start_row + len(df), max_col=len(df.columns)):
                for cell in row:
                    cell.border = Border(bottom=thin)
            if len(df.columns):
                ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(df.columns))}{start_row + len(df)}"
            ws.freeze_panes = ws.cell(row=start_row + 1, column=1)


# ---------------------------------------------------------------------- PDF
def fmt_cell(v) -> str:
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return ""
    if isinstance(v, (pd.Timestamp, dt.datetime)):
        return v.strftime("%d.%m.%Y") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.strftime("%d.%m.%Y %H:%M")
    if isinstance(v, float):
        return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if isinstance(v, int) and not isinstance(v, bool):
        return f"{v:,}".replace(",", ".")
    return str(v)


def df_to_html(df: pd.DataFrame, title: str, subtitle: str = "", max_rows: int = 3000) -> str:
    note = ""
    if len(df) > max_rows:
        note = f"<p style='color:#B45309'>Not: İlk {max_rows} satır gösteriliyor (toplam {len(df)}).</p>"
        df = df.head(max_rows)
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    rows = []
    for i, r in enumerate(df.itertuples(index=False)):
        bg = "#FFFFFF" if i % 2 == 0 else "#F6F8FB"
        cells = "".join(
            f"<td align='right'>{html.escape(fmt_cell(v))}</td>" if isinstance(v, (int, float)) and not isinstance(v, bool)
            else f"<td>{html.escape(fmt_cell(v))}</td>" for v in r)
        rows.append(f"<tr style='background:{bg}'>{cells}</tr>")
    return f"""
<html><head><style>
body {{ font-family: Inter, 'Segoe UI', Arial; color:#1E293B; font-size:8pt; }}
h1 {{ font-size:15pt; margin:0; }}
.sub {{ color:#64748B; font-size:8.5pt; }}
table {{ border-collapse:collapse; }}
th {{ background:#2563C9; color:white; text-align:left; padding:4px 6px; font-weight:600; }}
td {{ padding:3px 6px; border-bottom:1px solid #E4E8EF; }}
</style></head><body>
<h1>{html.escape(title)}</h1>
<p class='sub'>{html.escape(subtitle)}</p>{note}
<table width='100%' cellspacing='0' cellpadding='4'><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>
</body></html>"""


def export_pdf(df: pd.DataFrame, path: str, title: str, subtitle: str = "") -> None:
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    w = QPdfWriter(path)
    w.setResolution(110)
    landscape = len(df.columns) > 5
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4),
                                QPageLayout.Orientation.Landscape if landscape else QPageLayout.Orientation.Portrait,
                                QMarginsF(12, 12, 12, 12), QPageLayout.Unit.Millimeter))
    w.setTitle(title)
    doc = QTextDocument()
    doc.setHtml(df_to_html(df, title, subtitle))
    rect = w.pageLayout().paintRectPixels(w.resolution())
    doc.setPageSize(QSizeF(rect.width(), rect.height()))
    doc.print_(w)


def export_frame(df: pd.DataFrame, path: str, title: str, subtitle: str = "") -> None:
    if path.lower().endswith(".pdf"):
        export_pdf(df, path, title, subtitle)
    else:
        export_excel({title[:31] or "Rapor": df}, path, title)


def file_to_pdf(src: str, dst: str, title: str) -> None:
    """Excel/CSV dosyasının tüm sayfalarını tek bir PDF'e dönüştürür."""
    ext = Path(src).suffix.lower()
    if ext == ".pdf":
        shutil.copy2(src, dst)
        return
    names = sheet_names(src) or [None]
    parts = []
    for s in names:
        df = read_table(src, s)
        parts.append((s, df))
    if len(parts) == 1:
        export_pdf(parts[0][1], dst, title, tr_date_long(dt.date.today()))
        return
    # Birden çok sayfa: her sayfayı kendi başlığıyla ayrı tablo olarak yaz
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument
    w = QPdfWriter(dst)
    w.setResolution(110)
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Landscape,
                                QMarginsF(12, 12, 12, 12), QPageLayout.Unit.Millimeter))
    body = "".join(df_to_html(df, f"{title} · {s}", "").split("<body>")[1].split("</body>")[0] + "<br/>"
                   for s, df in parts)
    style = df_to_html(pd.DataFrame(), "", "").split("<body>")[0]
    doc = QTextDocument()
    doc.setHtml(style + "<body>" + body + "</body></html>")
    rect = w.pageLayout().paintRectPixels(w.resolution())
    doc.setPageSize(QSizeF(rect.width(), rect.height()))
    doc.print_(w)
