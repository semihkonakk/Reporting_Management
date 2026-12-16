"""Örnek: günlük ham datayı sabit verilerle (mağaza bilgileri) birleştirip özet çıkarır.

Ayarlar › Python Betikleri bölümünden eklenir. Uygulama, Ham Data ekranında tanımlı sabit
verileri betiğe otomatik iletir; dosya yollarını koda yazmanız gerekmez.

Bu örnekte:
  * "magazalar" anahtarlı bir sabit veri tanımlı olduğu,
  * girdi dosyasında ve mağaza dosyasında ortak bir "Mağaza Kodu" sütunu bulunduğu varsayılır.
Kendi sütun adlarınıza göre ORTAK_SUTUN değerini değiştirin.
"""
import pandas as pd

from rapor_yardimci import cikti_yolu, girdi, sabit_veri, sabit_veriler, tarih

ORTAK_SUTUN = "Mağaza Kodu"

print("Tanımlı sabit veriler:", ", ".join(sabit_veriler()) or "-")
magazalar = sabit_veri("magazalar")
satis = girdi()
if satis is None:
    raise SystemExit("Bu betik bir girdi dosyası (günlük ham data) bekliyor.")

birlesik = satis.merge(magazalar, on=ORTAK_SUTUN, how="left")
eslesmeyen = birlesik[birlesik.isna().any(axis=1)][ORTAK_SUTUN].unique()
if len(eslesmeyen):
    print(f"Uyarı: mağaza listesinde olmayan {len(eslesmeyen)} kod var: {eslesmeyen.tolist()[:10]}")

sayisal = birlesik.select_dtypes("number").columns.drop(ORTAK_SUTUN, errors="ignore")
metin = [c for c in magazalar.columns if c != ORTAK_SUTUN]
ozet = birlesik.groupby(metin[0])[list(sayisal)].sum().reset_index() if metin and len(sayisal) else birlesik

with pd.ExcelWriter(cikti_yolu(), engine="openpyxl") as xw:
    ozet.to_excel(xw, sheet_name="Özet", index=False)
    birlesik.to_excel(xw, sheet_name="Detay", index=False)
print(f"{tarih():%d.%m.%Y} raporu yazıldı: {cikti_yolu()}")
