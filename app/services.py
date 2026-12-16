"""Rapor, ham data ve betik işlemleri (arayüzden bağımsız)."""
from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path

import pandas as pd

from . import utils
from .db import Database
from .paths import data_dir


# ---------------------------------------------------------------------- ham data
def import_dataset(db: Database, src: str, sheet: str | None = None, name: str | None = None,
                   source_key: str | None = None, header_row: int | None = None) -> int:
    """Dosyayı ham_data klasörüne kopyalar. Bir raporun girdisine uyuyorsa (dosya adı deseni)
    otomatik olarak o kaynağa bağlanır."""
    if source_key is None:
        hit = classify_file(db, src)
        if hit:
            source_key = hit["key"]
            header_row = header_row or hit.get("baslik_satiri") or 1
    header_row = header_row or 1
    df = utils.read_table(src, sheet, header=header_row - 1)
    dst = utils.copy_into(src, data_dir() / "ham_data",
                          f"{dt.date.today():%Y%m%d}_{utils.slug(Path(src).stem)}")
    return db.add_dataset(
        name=name or (Path(src).stem + (f" · {sheet}" if sheet else "")),
        file_path=str(dst), original_path=src, sheet=sheet,
        rows=len(df), cols=len(df.columns), size_bytes=dst.stat().st_size,
        source_key=source_key, header_row=header_row, file_mtime=Path(src).stat().st_mtime)


def load_dataset(db: Database, did: int) -> pd.DataFrame:
    d = db.dataset(did)
    return utils.read_table(d["file_path"], d["sheet"], header=max((d["header_row"] or 1) - 1, 0))


# ---------------------------------------------------------------------- rapor tanımları ve kaynakları
def report_defs(db: Database) -> list[dict]:
    """RAPOR_GIRDILERI tanımlı betikler: tek tuşla çalışabilen raporlar."""
    from .script_meta import read_meta
    out = []
    for s in db.scripts():
        if not Path(s["path"]).exists():
            continue
        m = read_meta(s["path"])
        ins = [i for i in (m.get("RAPOR_GIRDILERI") or []) if isinstance(i, dict) and i.get("ad")]
        if not ins:
            continue
        for i in ins:
            i["key"] = f"{s['id']}:{i['ad']}"
        out.append({"script_id": s["id"], "name": m.get("RAPOR_ADI") or s["name"],
                    "period": m.get("RAPOR_DONEMI") or s["period"] or "gunluk",
                    "category": m.get("RAPOR_KATEGORISI") or s["category"] or "Genel",
                    "description": m.get("RAPOR_ACIKLAMASI", ""), "inputs": ins})
    return out


def classify_file(db: Database, path: str) -> dict | None:
    """Dosya adını raporların girdi desenleriyle eşleştirir."""
    import fnmatch
    name = Path(path).name.lower()
    for d in report_defs(db):
        for i in d["inputs"]:
            if i.get("desen") and fnmatch.fnmatch(name, i["desen"].lower()):
                return {**i, "report": d["name"]}
    return None


def latest_input(db: Database, key: str):
    return db.one("SELECT * FROM datasets WHERE source_key=? ORDER BY imported_at DESC, id DESC LIMIT 1", (key,))


def search_folder(db: Database) -> Path:
    return Path(db.get("girdi_klasoru") or (Path.home() / "Desktop"))


def auto_import(db: Database, rdef: dict) -> list[str]:
    """Arama klasöründe (Masaüstü) her girdi için en yeni dosyayı bulur; daha önce yüklenmemişse içe aktarır."""
    from .script_meta import find_latest
    done = []
    for i in rdef["inputs"]:
        f = find_latest(search_folder(db), i.get("desen", ""))
        if not f:
            continue
        cur = latest_input(db, i["key"])
        if cur and cur["original_path"] == str(f) and abs((cur["file_mtime"] or 0) - f.stat().st_mtime) < 1:
            continue
        import_dataset(db, str(f), None, f.stem, source_key=i["key"], header_row=i.get("baslik_satiri") or 1)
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
    sheets = utils.sheet_names(str(p))
    sheet = r["sheet"] if r["sheet"] in sheets else None
    df = utils.read_table(str(p), sheet or (sheets[0] if sheets else None), header=max((r["header_row"] or 1) - 1, 0))
    db.update_refdata(rid, mtime=p.stat().st_mtime, rows=len(df), cols=len(df.columns),
                      sheets="|".join(sheets), checked_at=dt.datetime.now().isoformat(sep=" ", timespec="seconds"))


def add_refdata(db: Database, path: str, name: str, key: str, sheet: str | None,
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


def load_refdata(db: Database, rid: int, sheet: str | None = None) -> pd.DataFrame:
    r = db.refdata(rid)
    sheets = [s for s in (r["sheets"] or "").split("|") if s]
    use = sheet or r["sheet"] or (sheets[0] if sheets else None)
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


def archive_report(db: Database, rid: int) -> None:
    r = db.report(rid)
    new_path = r["file_path"]
    if r["file_path"] and Path(r["file_path"]).exists():
        year = (r["report_date"] or dt.date.today().isoformat())[:4]
        folder = data_dir() / "arsiv" / r["period"] / year
        folder.mkdir(parents=True, exist_ok=True)
        dst = utils.unique_path(folder / Path(r["file_path"]).name)
        shutil.move(r["file_path"], dst)
        new_path = str(dst)
    db.update_report(rid, archived=1, archived_at=dt.datetime.now().isoformat(sep=" ", timespec="seconds"),
                     file_path=new_path)


def restore_report(db: Database, rid: int) -> None:
    r = db.report(rid)
    new_path = r["file_path"]
    if r["file_path"] and Path(r["file_path"]).exists():
        dst = utils.unique_path(report_folder(r["period"]) / Path(r["file_path"]).name)
        shutil.move(r["file_path"], dst)
        new_path = str(dst)
    db.update_report(rid, archived=0, archived_at=None, file_path=new_path)


def delete_report(db: Database, rid: int, delete_file: bool) -> None:
    r = db.report(rid)
    if delete_file and r["file_path"]:
        try:
            Path(r["file_path"]).unlink(missing_ok=True)
        except OSError:
            pass
    db.delete_report(rid)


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
