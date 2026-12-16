"""Rapor Yönetimi uygulamasından çalıştırılan betikler için yardımcı fonksiyonlar.

Uygulama bu klasörü betiklerin PYTHONPATH'ine ekler, yani betiğinizde doğrudan
    from rapor_yardimci import sabit_veri, girdi, cikti_yolu, donem, tarih
yazabilirsiniz.

Örnek:
    urunler = sabit_veri("urunler")                 # Ayarlarda tanımlı varsayılan sayfa
    hedef = sabit_veri("dashboard", sayfa="Hedef")  # Aynı dosyanın başka bir sayfası
    df = girdi()                                    # Seçilen ham data (yoksa None)
    sonuc.to_excel(cikti_yolu(), index=False)
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import sys

import pandas as pd


def _arg(name: str) -> str | None:
    flag = f"--{name}"
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


def sabit_veriler() -> dict:
    """Tanımlı tüm sabit verileri {anahtar: {ad, yol, sayfa, baslik_satiri}} olarak döndürür."""
    p = os.environ.get("RAPOR_SABIT_JSON")
    if not p or not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def sabit_veri_yolu(anahtar: str) -> str:
    v = sabit_veriler().get(anahtar)
    if not v:
        raise KeyError(f"'{anahtar}' adında sabit veri tanımlı değil. Tanımlılar: {', '.join(sabit_veriler()) or '-'}")
    return v["yol"]


def sabit_veri(anahtar: str, sayfa: str | int | None = None, **kwargs) -> pd.DataFrame:
    """Sabit veriyi DataFrame olarak okur. sayfa=None ise tanımdaki sayfa kullanılır."""
    v = sabit_veriler().get(anahtar)
    if not v:
        raise KeyError(f"'{anahtar}' adında sabit veri tanımlı değil. Tanımlılar: {', '.join(sabit_veriler()) or '-'}")
    kwargs.setdefault("header", max(int(v.get("baslik_satiri") or 1) - 1, 0))
    if v["yol"].lower().endswith(".xlsb"):
        kwargs.setdefault("engine", "pyxlsb")
    return pd.read_excel(v["yol"], sheet_name=sayfa if sayfa is not None else (v.get("sayfa") or 0), **kwargs)


def girdi_yolu(ad: str | None = None) -> str | None:
    """ad verilirse betikte RAPOR_GIRDILERI ile tanımlanan adlandırılmış girdinin yolu."""
    if ad:
        return _arg(f"girdi-{ad}") or os.environ.get(f"RAPOR_GIRDI_{ad.upper()}") or None
    return _arg("girdi") or os.environ.get("RAPOR_GIRDI") or None


def girdi(ad: str | None = None, **kwargs) -> pd.DataFrame | None:
    p = girdi_yolu(ad)
    if not p:
        return None
    if p.lower().endswith(".csv"):
        return pd.read_csv(p, sep=None, engine="python", **kwargs)
    if p.lower().endswith(".xlsb"):
        kwargs.setdefault("engine", "pyxlsb")
    return pd.read_excel(p, **kwargs)


def cikti_yolu() -> str:
    return _arg("cikti") or os.environ.get("RAPOR_CIKTI") or "rapor.xlsx"


def donem() -> str:
    return _arg("donem") or os.environ.get("RAPOR_DONEM") or "gunluk"


def tarih() -> _dt.date:
    t = _arg("tarih") or os.environ.get("RAPOR_TARIH")
    return _dt.date.fromisoformat(t) if t else _dt.date.today()
