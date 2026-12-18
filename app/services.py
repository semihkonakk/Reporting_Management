"""Rapor, ham data ve betik işlemleri (arayüzden bağımsız)."""
from __future__ import annotations

import datetime as dt
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

from . import utils
from .db import Database
from .paths import data_dir


# ---------------------------------------------------------------------- ham data
def source_header(db: Database, source_id: int | None) -> int:
    """Kaynağın başlık satırı (1'den başlar)."""
    src_row = db.source(source_id)
    return (src_row["header_row"] if src_row else 1) or 1


def import_dataset(db: Database, src: str, sheet: str | None = None, name: str | None = None,
                   source_id: int | None = None, header_row: int | None = None, remember: bool = True,
                   copy_path: str | None = None) -> int:
    """Dosyayı ham_data klasörüne kopyalar ve verilen kaynağa bağlar. remember=True ise dosya adı
    kalıbı bu kaynakla eşleştirilir; bir sonraki benzer dosyada kaynak otomatik seçilir.
    copy_path verilirse (aynı dosyanın başka sayfası daha önce yüklendiyse) yeni kopya alınmaz."""
    header_row = header_row or source_header(db, source_id)
    df = utils.read_table(src, sheet, header=header_row - 1)
    if copy_path and Path(copy_path).exists():
        dst = Path(copy_path)
    else:
        dst = utils.copy_into(src, data_dir() / "ham_data",
                              f"{dt.date.today():%Y%m%d}_{utils.slug(Path(src).stem)}")
        utils.cache_alias(src, str(dst))
    did = db.add_dataset(
        name=name or (Path(src).stem + (f" · {sheet}" if sheet else "")),
        file_path=str(dst), original_path=src, sheet=sheet,
        rows=len(df), cols=len(df.columns), size_bytes=dst.stat().st_size,
        source_id=source_id, header_row=header_row, file_mtime=Path(src).stat().st_mtime)
    if remember and source_id:
        db.remember(name_key(src), source_id)
    if source_id:
        prune_source(db, source_id)
    return did


def keep_per_source(db: Database) -> int:
    try:
        return max(int(db.get("ham_data_sakla", "30") or 0), 0)
    except ValueError:
        return 30


def delete_dataset(db: Database, did: int) -> None:
    """Kaydı ve ham_data'daki kopyayı siler (aynı kopyayı kullanan başka sayfa kaydı yoksa)."""
    d = db.dataset(did)
    if not d:
        return
    db.delete_dataset(did)
    fp = d["file_path"]
    if fp and not db.one("SELECT 1 FROM datasets WHERE file_path=?", (fp,)):
        try:
            if Path(fp).resolve().parent == (data_dir() / "ham_data").resolve():
                Path(fp).unlink(missing_ok=True)
        except OSError:
            pass


def prune_source(db: Database, sid: int) -> int:
    """Kaynak başına en yeni N dosyayı tutar, daha eskilerinin uygulamadaki kopyalarını siler.
    Orijinal dosyalara dokunulmaz. N = Ayarlar'daki 'ham_data_sakla' (0 = sınırsız)."""
    keep = keep_per_source(db)
    if not keep:
        return 0
    rows = db.q("SELECT id, file_path FROM datasets WHERE source_id=? ORDER BY imported_at DESC, id DESC", (sid,))
    files: list[str] = []
    old_ids = []
    for r in rows:
        if r["file_path"] not in files:
            files.append(r["file_path"])
        if len(files) > keep:
            old_ids.append(r["id"])
    for did in old_ids:
        delete_dataset(db, did)
    return len(old_ids)


def set_dataset_source(db: Database, did: int, source_id: int | None) -> None:
    d = db.dataset(did)
    db.run("UPDATE datasets SET source_id=? WHERE id=?", (source_id, did))
    db.remember(name_key(d["original_path"] or d["file_path"]), source_id)


# ---------------------------------------------------------------------- kaynak hafızası
_AYLAR = ["ocak", "şubat", "subat", "mart", "nisan", "mayıs", "mayis", "haziran", "temmuz", "ağustos", "agustos",
          "eylül", "eylul", "ekim", "kasım", "kasim", "aralık", "aralik",
          "january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]


_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def _fold(text: str) -> str:
    """Türkçe karakterleri sadeleştirip küçük harfe çevirir: 'İSTANBUL Satış' -> 'istanbul satis'.
    (Python'da 'İ'.lower() noktalı iki karakter üretir; bu yüzden önce I/İ elle çevrilir.)"""
    return text.replace("İ", "i").replace("I", "i").lower().translate(_FOLD)


def name_key(path: str) -> str:
    """Dosya adından tarih/sayı kısımlarını atar: 'Vatan Stok 9 Aralık.xlsb' -> 'vatan stok'."""
    stem = _fold(Path(path).stem)
    words = re.split(r"[\s_\-.()]+", stem)
    keep = [w for w in words if w and not re.search(r"\d", w) and w not in _AYLAR]
    return " ".join(keep)


def migrate_name_keys(db: Database) -> None:
    """Kaynak hafızasını yeni ad anahtarına (Türkçe karakterden bağımsız) taşır; eski anahtarlar zararsız kalır."""
    if db.get("name_key_v2") == "1":
        return
    for r in db.q("SELECT original_path, file_path, source_id FROM datasets WHERE source_id IS NOT NULL ORDER BY id"):
        key = name_key(r["original_path"] or r["file_path"] or "")
        if key and not db.memory_source(key):
            db.remember(key, r["source_id"])
    db.set("name_key_v2", "1")


def guess_source(db: Database, path: str) -> int | None:
    """Önce hafızaya (daha önce aynı kalıptaki dosya hangi kaynağa yüklendiyse), sonra desenlere bakar."""
    import fnmatch
    sid = db.memory_source(name_key(path))
    if sid and db.source(sid):
        return sid
    fname = Path(path).name.lower()
    for s in db.sources():
        if s["pattern"] and any(fnmatch.fnmatch(fname, p.strip().lower()) for p in s["pattern"].split(";") if p.strip()):
            return s["id"]
    return None


_AY_NO = {"ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6, "temmuz": 7, "agustos": 8,
          "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12}


def name_date(path: str, ref: dt.date | None = None) -> dt.date | None:
    """Dosya adındaki tarihi bulur: 20261217, 2026-12-17, 17.12.2026, 17_12_26, '17 Aralık (2026)'.
    Yıl yazmıyorsa ref (dosya tarihi) yılı kullanılır."""
    stem = _fold(Path(path).stem)
    ref = ref or dt.date.today()

    def mk(y, m, d):
        try:
            y = int(y)
            if y < 100:
                y += 2000
            return dt.date(y, int(m), int(d))
        except ValueError:
            return None

    for rx, order in ((r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)", "ymd"),
                      (r"(?<!\d)(20\d{2})[._\-](\d{1,2})[._\-](\d{1,2})(?!\d)", "ymd"),
                      (r"(?<!\d)(\d{1,2})[._\-](\d{1,2})[._\-](20\d{2}|\d{2})(?!\d)", "dmy")):
        m = re.search(rx, stem)
        if m:
            a, b, c = m.groups()
            d = mk(a, b, c) if order == "ymd" else mk(c, b, a)
            if d:
                return d
    m = re.search(r"(?<!\d)(\d{1,2})[\s_\-.]*(" + "|".join(_AY_NO) + r")(?:[\s_\-.]*(20\d{2}))?", stem)
    if m:
        d = mk(m.group(3) or ref.year, _AY_NO[m.group(2)], m.group(1))
        if d and not m.group(3) and d > ref + dt.timedelta(days=31):
            d = mk(ref.year - 1, _AY_NO[m.group(2)], m.group(1))  # Ocak'ta yüklenen 'Aralık' dosyası
        return d
    return None


def data_date(ds) -> tuple[dt.date, bool]:
    """Ham datanın ait olduğu gün: dosya adında tarih varsa o (True), yoksa dosyanın kaydedilme günü (False)."""
    saved = (dt.datetime.fromtimestamp(ds["file_mtime"]) if ds["file_mtime"]
             else dt.datetime.fromisoformat(ds["imported_at"])).date()
    nd = name_date(ds["original_path"] or ds["file_path"] or "", saved)
    return (nd, True) if nd else (saved, False)


def is_stale(ds, day: dt.date) -> bool:
    """day günü için hazırlanan raporda bu dosya eski mi? Adında tarih olan dosyalar genelde bir önceki günün
    verisini taşır (ör. 18'inde inen 'Samsung_Daily_20261217'), bu yüzden en fazla 1 gün geriden gelebilir."""
    d, from_name = data_date(ds)
    return d < day - dt.timedelta(days=1) if from_name else d < day


def dataset_for_day(db: Database, sid: int, day: dt.date):
    """Geçmiş bir gün için o gün hazır olan en yeni dosya. Adında tarih olan dosyalar bir önceki günün verisini
    taşıdığından (18'inin raporu '..._20261217' dosyasıyla yapılır) en fazla day-1 tarihli olanlar seçilir;
    adında tarih olmayanlarda dosyanın kaydedildiği gün day'i geçmemelidir."""
    best, best_key = None, None
    for r in db.q("SELECT * FROM datasets WHERE source_id=?", (sid,)):
        d, from_name = data_date(r)
        if d > (day - dt.timedelta(days=1) if from_name else day):
            continue
        key = (d, r["imported_at"] or "", r["id"])
        if best_key is None or key > best_key:
            best, best_key = r, key
    return best


def latest_for_source(db: Database, sid: int):
    return db.one("SELECT * FROM datasets WHERE source_id=? ORDER BY imported_at DESC, id DESC LIMIT 1", (sid,))


def source_file_count(db: Database, sid: int) -> int:
    return db.one("SELECT COUNT(*) c FROM datasets WHERE source_id=?", (sid,))["c"]


def load_dataset(db: Database, did: int) -> pd.DataFrame:
    d = db.dataset(did)
    return utils.read_table(d["file_path"], d["sheet"], header=max((d["header_row"] or 1) - 1, 0))


# ---------------------------------------------------------------------- rapor tanımları ve kaynakları
def report_defs(db: Database) -> list[dict]:
    """RAPOR_GIRDILERI tanımlı betikler: tek tuşla çalışabilen raporlar. Her girdinin bağlı kaynağı
    (source_id) hafızadan gelir; ilk çalıştırmada sorulur."""
    from .script_meta import read_meta
    out = []
    for s in db.scripts():
        if not Path(s["path"]).exists():
            continue
        m = read_meta(s["path"])
        ins = [dict(i) for i in (m.get("RAPOR_GIRDILERI") or []) if isinstance(i, dict) and i.get("ad")]
        if not ins:
            continue
        for i in ins:
            i["source_id"] = db.input_source(s["id"], i["ad"])
        out.append({"script_id": s["id"], "name": m.get("RAPOR_ADI") or s["name"],
                    "period": m.get("RAPOR_DONEMI") or s["period"] or "gunluk",
                    "category": m.get("RAPOR_KATEGORISI") or s["category"] or "Genel",
                    "description": m.get("RAPOR_ACIKLAMASI", ""), "inputs": ins})
    return out


def ensure_default_sources(db: Database) -> None:
    """Hazır raporların girdileri için, hiç eşleştirilmemişse aynı adla bir kaynak açar ve bağlar.
    Önceki sürümde yüklenmiş dosyaları da bu kaynaklara taşır."""
    for d in report_defs(db):
        for i in d["inputs"]:
            if i["source_id"] and db.source(i["source_id"]):
                continue
            label = i.get("etiket") or i["ad"]
            row = db.one("SELECT id FROM sources WHERE name=?", (label,))
            sid = row["id"] if row else db.add_source(name=label, pattern=i.get("desen", ""),
                                                      header_row=i.get("baslik_satiri") or 1)
            db.set_input_source(d["script_id"], i["ad"], sid)
            old_key = f"{d['script_id']}:{i['ad']}"
            db.run("UPDATE datasets SET source_id=? WHERE source_key=? AND source_id IS NULL", (sid, old_key))


def search_folder(db: Database) -> Path:
    return Path(db.get("girdi_klasoru") or (Path.home() / "Desktop"))


def newest_file_for_source(db: Database, sid: int) -> Path | None:
    folder = search_folder(db)
    if not folder.is_dir():
        return None
    exts = {".xlsx", ".xlsm", ".xlsb", ".xls", ".csv"}
    hits = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts
            and not p.name.startswith("~$") and guess_source(db, str(p)) == sid]
    return max(hits, key=lambda p: p.stat().st_mtime) if hits else None


def auto_import(db: Database, rdef: dict, prefetch=None) -> list[str]:
    """Her girdinin kaynağı için arama klasöründeki (Masaüstü) en yeni dosyayı, daha önce yüklenmemişse içe aktarır.
    prefetch(yol, başlık) verilirse dosya önce onunla (arka planda) okunur."""
    done = []
    for i in rdef["inputs"]:
        sid = i.get("source_id")
        if not sid:
            continue
        f = newest_file_for_source(db, sid)
        if not f:
            continue
        cur = latest_for_source(db, sid)
        if cur and cur["original_path"] == str(f) and abs((cur["file_mtime"] or 0) - f.stat().st_mtime) < 1:
            continue
        if cur and (cur["file_mtime"] or 0) > f.stat().st_mtime:
            continue  # elle yüklenen daha yeni
        if prefetch:
            prefetch(str(f), source_header(db, sid) - 1)
        import_dataset(db, str(f), None, f.stem, source_id=sid)
        done.append(f.name)
    return done


def find_today_report(db: Database, name: str, day: dt.date):
    return db.one("SELECT * FROM reports WHERE name=? AND report_date=? AND archived=0", (name, day.isoformat()))


# ---------------------------------------------------------------------- sabit veriler
def refdata_key(name: str) -> str:
    return utils.slug(name).lower().strip("_-") or "veri"


def refdata_state(r) -> str:
    """'yok' (dosya bulunamadı), 'degisti' (son kontrolden sonra değişti) ya da 'guncel'."""
    p = Path(r["path"])
    if not p.exists():
        return "yok"
    return "degisti" if abs(p.stat().st_mtime - (r["mtime"] or 0)) > 1 else "guncel"


def refresh_refdata(db: Database, rid: int) -> None:
    """Dosyayı yeniden okuyup satır/sütun ve sayfa bilgisini günceller."""
    r = db.refdata(rid)
    p = Path(r["path"])
    if not p.exists():
        raise FileNotFoundError(f"Dosya bulunamadı: {p}")
    mtime = p.stat().st_mtime
    frames = utils.read_all_sheets(str(p), header=max((r["header_row"] or 1) - 1, 0))  # tüm dosya
    sheets = list(frames)
    db.update_refdata(rid, mtime=mtime, rows=sum(len(f) for f in frames.values()),
                      cols=max((len(f.columns) for f in frames.values()), default=0),
                      sheet=None, sheets="|".join(sheets),
                      checked_at=dt.datetime.now().isoformat(sep=" ", timespec="seconds"))


def add_refdata(db: Database, path: str, name: str, key: str, sheet: str | None = None,
                header_row: int = 1, description: str = "") -> int:
    old = db.refdata_by_key(key)
    if old and not old["checked_at"]:
        db.delete_refdata(old["id"])  # daha önce hiç okunamamış yarım kayıt
        old = None
    if old:
        raise ValueError(f"“{key}” anahtarı zaten kullanılıyor.")
    rid = db.add_refdata(key=key, name=name, path=path, sheet=sheet, header_row=header_row,
                         description=description)
    try:
        refresh_refdata(db, rid)
    except Exception as e:
        db.delete_refdata(rid)  # okunamayan dosya kayıtta takılı kalmasın
        if Path(path).suffix.lower() == ".xlsb" and "pyxlsb" in str(e):
            raise ValueError(".xlsb dosyaları için 'pyxlsb' paketi gerekli. PowerShell'de:\n"
                             ".venv\\Scripts\\python -m pip install -r requirements.txt") from e
        raise ValueError(f"Dosya okunamadı: {e}") from e
    return rid


def refdata_whole_file_migration(db: Database) -> None:
    """Eski sürümde tek sayfaya bağlanan sabit verileri tüm dosyayı kapsayacak şekilde yeniden okur."""
    for r in db.refdatas():
        if r["sheet"]:
            try:
                refresh_refdata(db, r["id"])
            except Exception:  # noqa
                db.update_refdata(r["id"], sheet=None)


def load_refdata(db: Database, rid: int, sheet: str | None = None) -> pd.DataFrame:
    r = db.refdata(rid)
    sheets = [s for s in (r["sheets"] or "").split("|") if s]
    use = sheet or (sheets[0] if sheets else None)
    return utils.read_table(r["path"], use, header=max((r["header_row"] or 1) - 1, 0))


def refdata_manifest(db: Database) -> dict:
    return {r["key"]: {"ad": r["name"], "yol": r["path"], "sayfa": r["sheet"],
                       "baslik_satiri": r["header_row"] or 1} for r in db.refdatas()}


def write_refdata_manifest(db: Database) -> Path:
    import json
    p = data_dir() / "sabit_veriler.json"
    p.write_text(json.dumps(refdata_manifest(db), ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ---------------------------------------------------------------------- raporlar
def report_folder(period: str) -> Path:
    p = data_dir() / "raporlar" / period
    p.mkdir(parents=True, exist_ok=True)
    return p


def summary_frame(df: pd.DataFrame) -> pd.DataFrame:
    num = df.select_dtypes("number")
    if num.empty:
        return pd.DataFrame({"Bilgi": ["Satır sayısı", "Sütun sayısı"], "Değer": [len(df), len(df.columns)]})
    s = pd.DataFrame({
        "Sütun": num.columns,
        "Toplam": num.sum().values,
        "Ortalama": num.mean().round(2).values,
        "En Küçük": num.min().values,
        "En Büyük": num.max().values,
        "Dolu Hücre": num.count().values,
    })
    return s


def report_from_dataset(db: Database, did: int, name: str, period: str, category: str,
                        status: str, author: str, report_date: dt.date) -> int:
    df = load_dataset(db, did)
    out = utils.unique_path(report_folder(period) / f"{report_date:%Y%m%d}_{utils.slug(name)}.xlsx")
    utils.export_excel({"Özet": summary_frame(df), "Veri": df}, str(out), name)
    return db.add_report(name=name, category=category, period=period, author=author,
                         report_date=report_date.isoformat(), file_path=str(out), file_type="Excel",
                         size_bytes=out.stat().st_size, status=status, dataset_id=did)


def report_from_file(db: Database, src: str, name: str, period: str, category: str,
                     status: str, author: str, report_date: dt.date, script_id: int | None = None,
                     dataset_id: int | None = None, move: bool = False) -> int:
    folder = report_folder(period)
    stem = f"{report_date:%Y%m%d}_{utils.slug(name)}"
    if move:
        dst = utils.unique_path(folder / f"{stem}{Path(src).suffix}")
        shutil.move(src, dst)
    else:
        dst = utils.copy_into(src, folder, stem)
    return db.add_report(name=name, category=category, period=period, author=author,
                         report_date=report_date.isoformat(), file_path=str(dst),
                         file_type=utils.file_kind(str(dst)), size_bytes=dst.stat().st_size,
                         status=status, script_id=script_id, dataset_id=dataset_id)


class FileInUseError(Exception):
    """Dosya başka bir programda (genelde Excel) açık olduğu için taşınamadı/silinemedi."""


def _move(src: str, dst: Path) -> None:
    try:
        shutil.move(src, dst)
    except OSError as e:
        if dst.exists() and Path(src).exists():
            try:
                dst.unlink()  # sürücüler arası taşımada yarım kalan kopyayı temizle
            except OSError:
                pass
        raise FileInUseError(f"“{Path(src).name}” taşınamadı. Dosya Excel'de ya da başka bir programda açık olabilir; "
                             f"kapatıp tekrar deneyin.\n\n({e})") from e


def archive_report(db: Database, rid: int) -> None:
    r = db.report(rid)
    new_path = r["file_path"]
    if r["file_path"] and Path(r["file_path"]).exists():
        year = (r["report_date"] or dt.date.today().isoformat())[:4]
        folder = data_dir() / "arsiv" / r["period"] / year
        folder.mkdir(parents=True, exist_ok=True)
        dst = utils.unique_path(folder / Path(r["file_path"]).name)
        _move(r["file_path"], dst)
        new_path = str(dst)
    db.update_report(rid, archived=1, archived_at=dt.datetime.now().isoformat(sep=" ", timespec="seconds"),
                     file_path=new_path)


def restore_report(db: Database, rid: int) -> None:
    r = db.report(rid)
    new_path = r["file_path"]
    if r["file_path"] and Path(r["file_path"]).exists():
        dst = utils.unique_path(report_folder(r["period"]) / Path(r["file_path"]).name)
        _move(r["file_path"], dst)
        new_path = str(dst)
    db.update_report(rid, archived=0, archived_at=None, file_path=new_path)


def delete_report(db: Database, rid: int, delete_file: bool) -> bool:
    """Kaydı siler. Dosya da silinmek istenip silinemediyse (Excel'de açık) False döner; kayıt yine silinir."""
    r = db.report(rid)
    ok = True
    if delete_file and r["file_path"]:
        try:
            Path(r["file_path"]).unlink(missing_ok=True)
        except OSError:
            ok = False
    db.delete_report(rid)
    return ok


def export_report_file(db: Database, rid: int, dst: str) -> None:
    r = db.report(rid)
    src = r["file_path"]
    if not src or not Path(src).exists():
        raise FileNotFoundError("Rapor dosyası bulunamadı.")
    if dst.lower().endswith(".pdf"):
        utils.file_to_pdf(src, dst, r["name"])
    elif Path(src).suffix.lower() in (".xlsx", ".xlsm", ".xlsb", ".xls", ".csv"):
        if Path(src).suffix.lower() == Path(dst).suffix.lower():
            shutil.copy2(src, dst)
        else:
            names = utils.sheet_names(src) or [None]
            utils.export_excel({(s or "Rapor"): utils.read_table(src, s) for s in names}, dst, r["name"])
    else:
        raise ValueError("Bu dosya türü Excel'e dönüştürülemez.")


# ---------------------------------------------------------------------- betikler
def seed_bundled_scripts(db: Database) -> None:
    """Uygulamayla gelen hazır rapor betiklerini (raporlar/*.py) betik listesine ekler / günceller."""
    from .paths import resource_dir
    from .script_meta import read_meta
    folder = resource_dir() / "raporlar"
    if not folder.is_dir():
        return
    for f in sorted(folder.glob("*.py")):
        meta = read_meta(f)
        if not meta.get("RAPOR_ADI"):
            continue
        kw = dict(name=meta["RAPOR_ADI"], path=str(f), description=meta.get("RAPOR_ACIKLAMASI", ""),
                  period=meta.get("RAPOR_DONEMI", "gunluk"), category=meta.get("RAPOR_KATEGORISI", "Genel"),
                  needs_input=0)
        existing = [s for s in db.scripts() if Path(s["path"]).name == f.name and Path(s["path"]).parent.name == "raporlar"]
        if existing:
            if existing[0]["path"] != str(f):
                db.update_script(existing[0]["id"], path=str(f))
        else:
            db.add_script(**kw)


def python_executable(db: Database) -> str:
    custom = db.get("python_path").strip()
    if custom:
        return custom
    if not getattr(sys, "frozen", False):
        return sys.executable
    return shutil.which("python") or shutil.which("py") or "python"


def script_command(db: Database, script_path: str, input_path: str | None, output_path: str,
                   period: str, report_date: dt.date, named_inputs: dict | None = None) -> tuple[str, list[str]]:
    args = [script_path, "--cikti", output_path, "--donem", period, "--tarih", report_date.isoformat()]
    if input_path:
        args += ["--girdi", input_path]
    for k, v in (named_inputs or {}).items():
        args += [f"--girdi-{k}", v]
    return python_executable(db), args


# ---------------------------------------------------------------------- bakım
def daily_backup(db: Database, keep: int = 14) -> Path | None:
    """Günde bir kez rapor.db'nin yedeğini 'yedek' klasörüne alır, en yeni `keep` yedeği tutar."""
    import sqlite3
    folder = data_dir() / "yedek"
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / f"rapor_{dt.date.today():%Y%m%d}.db"
    if not dst.exists():
        tmp = dst.with_suffix(".tmp")
        con = sqlite3.connect(str(tmp))
        try:
            db.conn.backup(con)
        finally:
            con.close()
        tmp.replace(dst)
    for old in sorted(folder.glob("rapor_*.db"))[:-keep]:
        try:
            old.unlink()
        except OSError:
            pass
    return dst


def cleanup_temp(days: int = 2) -> None:
    """Betik çalıştırmalarından kalan eski geçici klasörleri (%TEMP%\\rapor_*) siler."""
    import tempfile
    import time
    limit = time.time() - days * 86400
    for d in Path(tempfile.gettempdir()).glob("rapor_*"):
        try:
            if d.is_dir() and d.stat().st_mtime < limit:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
