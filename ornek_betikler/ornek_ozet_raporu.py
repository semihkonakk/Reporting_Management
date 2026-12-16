"""Örnek rapor betiği: Rapor Yönetimi uygulamasına nasıl bağlanacağını gösterir.

Uygulama betiği şöyle çalıştırır:
    python ornek_ozet_raporu.py --cikti <xlsx yolu> [--girdi <veri dosyası>] --donem gunluk --tarih 2026-12-16

Kendi betiğinizi uyarlamak için yapmanız gereken tek şey: sonucu --cikti ile verilen
yola kaydetmek. Girdi dosyası seçildiyse --girdi argümanında gelir.
"""
import argparse
import datetime as dt
import os

import pandas as pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--girdi", default=os.environ.get("RAPOR_GIRDI") or None)
    ap.add_argument("--cikti", default=os.environ.get("RAPOR_CIKTI", "rapor.xlsx"))
    ap.add_argument("--donem", default=os.environ.get("RAPOR_DONEM", "gunluk"))
    ap.add_argument("--tarih", default=os.environ.get("RAPOR_TARIH", dt.date.today().isoformat()))
    a = ap.parse_args()

    print(f"Dönem: {a.donem}  Tarih: {a.tarih}")
    if a.girdi:
        print(f"Girdi okunuyor: {a.girdi}")
        if a.girdi.lower().endswith(".csv"):
            df = pd.read_csv(a.girdi, sep=None, engine="python")
        else:
            df = pd.read_excel(a.girdi)
    else:
        print("Girdi yok, örnek veri üretiliyor.")
        df = pd.DataFrame({"Bölge": ["Kuzey", "Güney", "Doğu", "Batı"] * 3,
                           "Adet": [12, 8, 15, 6, 10, 9, 14, 7, 11, 13, 5, 16],
                           "Tutar": [1200, 850, 1600, 640, 990, 910, 1500, 700, 1180, 1320, 520, 1710]})

    text_cols = [c for c in df.columns if pd.api.types.is_string_dtype(df[c]) or df[c].dtype == object]
    num_cols = list(df.select_dtypes("number").columns)
    if text_cols and num_cols:
        summary = df.groupby(text_cols[0])[num_cols].sum().reset_index()
    else:
        summary = df.describe().reset_index()

    with pd.ExcelWriter(a.cikti, engine="openpyxl") as xw:
        summary.to_excel(xw, sheet_name="Özet", index=False)
        df.to_excel(xw, sheet_name="Veri", index=False)
    print(f"Rapor yazıldı: {a.cikti}  ({len(df)} satır)")


if __name__ == "__main__":
    main()
