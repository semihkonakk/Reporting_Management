import datetime as dt
import os
import shutil

import pandas as pd
import pytest

from app import services, utils
from app.paths import data_dir


def _xlsx(path, n=3, **sheets):
    sheets = sheets or {"Sayfa1": pd.DataFrame({"Ad": [f"a{i}" for i in range(n)], "Adet": range(n)})}
    with pd.ExcelWriter(path) as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
    return str(path)


def test_name_key_turkce_karakterden_bagimsiz():
    assert services.name_key("İSTANBUL Satış 2026.xlsx") == services.name_key("Istanbul Satis.xlsx") == "istanbul satis"
    assert services.name_key("Vatan Stok 9 Aralık.xlsb") == "vatan stok"
    assert services.name_key("Samsung_Daily_20261217.xlsx") == "samsung daily"


@pytest.mark.parametrize("name,expected", [
    ("Samsung_Daily_20261217.xlsx", dt.date(2026, 12, 17)),
    ("Teknosa_17.12.2026.xls", dt.date(2026, 12, 17)),
    ("rapor 2026-12-17.csv", dt.date(2026, 12, 17)),
    ("Vatan 9 Aralık.xlsx", dt.date(2026, 12, 9)),
    ("Vatan Stok 31 Aralik 2025.xlsx", dt.date(2025, 12, 31)),
    ("Teknosa satış.xlsx", None),
])
def test_name_date(name, expected):
    assert services.name_date(name, dt.date(2026, 12, 18)) == expected


def test_name_date_yil_donumu():
    assert services.name_date("Vatan 30 Aralık.xlsx", dt.date(2027, 1, 2)) == dt.date(2026, 12, 30)


def test_is_stale():
    day = dt.date(2026, 12, 18)
    ts = dt.datetime(2026, 12, 18, 9).timestamp()
    row = lambda name: {"original_path": name, "file_path": name, "file_mtime": ts, "imported_at": None}
    assert not services.is_stale(row("Samsung_Daily_20261217.xlsx"), day)  # dünün verisi beklenir
    assert services.is_stale(row("Samsung_Daily_20261215.xlsx"), day)      # bugün indirilmiş ama eski veri
    assert not services.is_stale(row("Teknosa.xlsx"), day)                 # adında tarih yok: dosya günü
    old = {"original_path": "Teknosa.xlsx", "file_path": "x", "file_mtime": dt.datetime(2026, 12, 16).timestamp(),
           "imported_at": None}
    assert services.is_stale(old, day)


def test_onbellek_kopya_dondurur_ve_degisiklikte_yenilenir(tmp_path):
    utils.clear_cache()
    p = _xlsx(tmp_path / "a.xlsx")
    df = utils.read_table(p)
    df.loc[0, "Ad"] = "bozuldu"
    assert utils.read_table(p).loc[0, "Ad"] == "a0"
    _xlsx(tmp_path / "a.xlsx", n=5)
    os.utime(p, (os.stat(p).st_atime, os.stat(p).st_mtime + 5))
    assert len(utils.read_table(p)) == 5


def test_tum_sayfalar_onbellegi_tek_sayfa_okumasinda_kullanilir(tmp_path, monkeypatch):
    utils.clear_cache()
    p = _xlsx(tmp_path / "d.xlsx", A=pd.DataFrame({"x": [1]}), B=pd.DataFrame({"y": [1, 2]}))
    utils.read_all_sheets(p)
    monkeypatch.setattr(utils, "_read_table", lambda *a, **k: pytest.fail("diskten tekrar okundu"))
    assert list(utils.read_table(p, "B").columns) == ["y"]
    assert list(utils.read_table(p).columns) == ["x"]


def test_yuklenen_kopya_onizlemede_tekrar_okunmaz(db, monkeypatch):
    desk = data_dir().parent.parent / "Desktop"
    p = _xlsx(desk / "Satis 17 Aralik.xlsx")
    did = services.import_dataset(db, p)
    monkeypatch.setattr(utils, "_read_table", lambda *a, **k: pytest.fail("diskten tekrar okundu"))
    assert len(services.load_dataset(db, did)) == 3


def test_kaynak_basina_eski_kopyalar_silinir(db):
    sid = db.add_source(name="Teknosa")
    db.set("ham_data_sakla", "2")
    desk = data_dir().parent.parent / "Desktop"
    ids = [services.import_dataset(db, _xlsx(desk / f"Teknosa_{i}.12.2026.xlsx"), source_id=sid) for i in (15, 16, 17)]
    left = [r["id"] for r in db.datasets()]
    assert sorted(left) == ids[1:]
    assert len(list((data_dir() / "ham_data").iterdir())) == 2
    other = services.import_dataset(db, _xlsx(desk / "kaynaksiz.xlsx"))  # kaynaksız dosyalara dokunulmaz
    assert db.dataset(other)


def test_cok_sayfali_dosya_tek_kopya(db):
    desk = data_dir().parent.parent / "Desktop"
    p = _xlsx(desk / "dash.xlsx", A=pd.DataFrame({"x": [1]}), B=pd.DataFrame({"y": [1]}))
    a = services.import_dataset(db, p, "A")
    b = services.import_dataset(db, p, "B", copy_path=db.dataset(a)["file_path"])
    assert db.dataset(a)["file_path"] == db.dataset(b)["file_path"]
    assert len(list((data_dir() / "ham_data").iterdir())) == 1
    services.delete_dataset(db, a)  # diğer sayfa hâlâ kullanıyor
    assert len(list((data_dir() / "ham_data").iterdir())) == 1
    services.delete_dataset(db, b)
    assert not list((data_dir() / "ham_data").iterdir())


def test_acik_dosya_arsivlenirken_anlasilir_hata(db, monkeypatch):
    desk = data_dir().parent.parent / "Desktop"
    did = services.import_dataset(db, _xlsx(desk / "x.xlsx"))
    rid = services.report_from_dataset(db, did, "R", "gunluk", "Genel", "taslak", "", dt.date.today())
    path = db.report(rid)["file_path"]

    def locked(*_a, **_k):
        raise PermissionError(32, "The process cannot access the file")
    monkeypatch.setattr(shutil, "move", locked)
    with pytest.raises(services.FileInUseError):
        services.archive_report(db, rid)
    assert db.report(rid)["archived"] == 0 and db.report(rid)["file_path"] == path


def test_gecmis_gun_icin_dogru_dosya(db):
    sid = db.add_source(name="MM")
    desk = data_dir().parent.parent / "Desktop"
    for d in (15, 16, 17):
        services.import_dataset(db, _xlsx(desk / f"Samsung_Daily_202612{d}.xlsx"), source_id=sid)
    pick = services.dataset_for_day(db, sid, dt.date(2026, 12, 17))  # 17'sinin raporu 16'sının verisiyle
    assert pick["original_path"].endswith("20261216.xlsx")
    assert services.dataset_for_day(db, sid, dt.date(2026, 12, 15)) is None


def test_gunluk_yedek(db):
    p = services.daily_backup(db)
    assert p.exists() and p.stat().st_size > 0
    assert services.daily_backup(db) == p


def test_ad_anahtari_gecisi(db):
    sid = db.add_source(name="X")
    db.add_dataset(name="a", file_path="f", original_path="İzmir Satış 1.xlsx", source_id=sid)
    services.migrate_name_keys(db)
    assert services.guess_source(db, "Izmir Satis 2.xlsx") == sid
