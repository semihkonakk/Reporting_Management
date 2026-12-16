"""Günlük Zincir Satışları: MediaMarkt, Teknosa ve Vatan günlük satış/stok dosyalarını birleştirir.

Rapor Yönetimi uygulaması bu betiği çalıştırmadan önce aşağıdaki RAPOR_GIRDILERI listesindeki
dosyaları arama klasöründe (varsayılan: Masaüstü) desene göre bulur ve onayınıza sunar.
"""
import datetime as dt

import pandas as pd

from rapor_yardimci import cikti_yolu, girdi_yolu, tarih

# ── Uygulamanın okuduğu tanımlar ─────────────────────────────────────────────
RAPOR_ADI = "Günlük Zincir Satışları"
RAPOR_DONEMI = "gunluk"
RAPOR_KATEGORISI = "Satış"
RAPOR_ACIKLAMASI = "MediaMarkt, Teknosa ve Vatan satış ve stoklarını tek dosyada birleştirir."
RAPOR_GIRDILERI = [
    {"ad": "mm_except", "etiket": "MediaMarkt · Samsung except (TWS, Tablet, Saat)", "desen": "Samsung_except_*.xlsx", "baslik_satiri": 2},
    {"ad": "mm_telefon", "etiket": "MediaMarkt · Samsung Daily (Telefon)", "desen": "Samsung_Daily_*.xlsx", "baslik_satiri": 2},
    {"ad": "teknosa", "etiket": "Teknosa satış ve stok", "desen": "Teknosa*.xls*"},
    {"ad": "vatan_satis", "etiket": "Vatan satış", "desen": "Vatan [0-9]*.xls*"},
    {"ad": "vatan_stok", "etiket": "Vatan stok", "desen": "Vatan Stok*.xls*"},
]

# ── Ayarlar ──────────────────────────────────────────────────────────────────
EXCLUDED_STORES = [
    "T6010000  Media Markt Online TR",
    "T6070000  Media B2B",
    "INTERNETTEN SATIŞ MAĞAZASI",
    "Internet",
    "Merkez SSD (Selenium)",
    "MERKEZ DEPOLAR",
    "Internet TV (Avcılar)",
    "Merkez Outlet (Selenium)",
    "T8000000  Media Central Warehouse",
    "İSTANBUL SON FIRSAT ŞİŞLİ CEVAHİR EXTRA",
    "Merkez",
    "Internet TV (Mahmutbey)",
]


def oku(ad, **kw):
    yol = girdi_yolu(ad)
    if not yol:
        raise SystemExit(f"'{ad}' girdisi seçilmedi.")
    if yol.lower().endswith(".xlsb"):
        kw.setdefault("engine", "pyxlsb")
    print(f"Okunuyor: {yol}")
    return pd.read_excel(yol, **kw)


def add_week(df, yearweek=False):
    dates = pd.to_datetime(df["Date"], format="%d.%m.%Y")
    iso = dates.dt.isocalendar()
    week = iso.week.astype(str).str.zfill(2)
    df["Week"] = (iso.year.astype(str) + week) if yearweek else ("W" + week)  # 202650 / W50
    return df


def main():
    # Satış tarihi: rapor tarihinden bir önceki gün (eski koddaki "dün")
    yesterday = (tarih() - dt.timedelta(days=1)).strftime("%d.%m.%Y")
    print(f"Satış tarihi: {yesterday}")

    # ── MM_EXCEPT ──
    mm_ex = oku("mm_except", header=1)
    mm_ex = mm_ex[mm_ex["Main product group"].isin(["432 TRUE-WIRELESS", "76 TABLET", "404 SMARTWATCHES"])].copy()
    mm_ex = mm_ex[~mm_ex["Product"].str.contains("demo", case=False, na=False)]
    mm_ex["Chain"] = "MEDIAMARKT"
    mm_ex_satis = mm_ex[mm_ex["Sales quantity"].notna() & (mm_ex["Sales quantity"] > 0)]
    mm_ex_stok = mm_ex[mm_ex["Stock quantity"].notna() & (mm_ex["Stock quantity"] > 0)]

    # ── MM_TELEFON ──
    mm_tel = oku("mm_telefon", header=1)
    mm_tel = mm_tel[mm_tel["Product group"] == "3902 SMARTPHONES FREE (SAMSUNG)"].copy()
    mm_tel["Chain"] = "MEDIAMARKT"
    mm_tel_satis = mm_tel[mm_tel["Sales quantity"].notna() & (mm_tel["Sales quantity"] > 0)]
    mm_tel_stok = mm_tel[mm_tel["Stock quantity"].notna() & (mm_tel["Stock quantity"] > 0)]

    # ── TEKNOSA ──
    tek = oku("teknosa")
    tek = tek[~tek["Ürün Açıklaması"].str.contains("demo", case=False, na=False)]
    tek = tek[
        ~((tek["Category"] == "TELEKOM") & (tek["Type"] == "KORDON/KAYIŞ")) &
        ~((tek["Category"] == "IT") & (tek["Type"] != "TABLET"))
    ].copy()
    tek["Chain"] = "TEKNOSA"
    tek_satis = tek[tek["Net Miktar"].notna() & (tek["Net Miktar"] > 0)]
    tek_stok = tek[tek["Kapalı Kutu Stok"].notna() & (tek["Kapalı Kutu Stok"] > 0)]

    # ── VATAN SATIŞ ──
    vat_s = oku("vatan_satis")
    vat_s = vat_s[vat_s["Kategori"].isin(["AKSKUL", "CELSAT", "PC_TAB", "CELCEP"])].copy()
    vat_s["Adet"] = vat_s["Adet"].abs()
    vat_s = vat_s[~vat_s["Ürün"].str.contains("demo", case=False, na=False)]
    vat_s = vat_s[~vat_s["Ürün"].str.contains("EO-IC100", case=False, na=False)].copy()
    vat_s["Chain"] = "VATAN"
    vat_satis = vat_s[vat_s["Adet"].notna() & (vat_s["Adet"] > 0)]

    # ── VATAN STOK ──
    vat_st = oku("vatan_stok")
    vat_st = vat_st[~vat_st["TANIM"].str.contains("demo", case=False, na=False)].copy()
    vat_st["Chain"] = "VATAN"
    vat_stok = vat_st[vat_st["STOK"].notna() & (vat_st["STOK"] > 0)]

    # ── SATIŞ BİRLEŞTİR ──
    sales = pd.concat([
        mm_ex_satis[["Product", "Stores", "Sales quantity", "Chain"]].rename(columns={"Stores": "Store", "Sales quantity": "Sales"}),
        mm_tel_satis[["Product", "Stores", "Sales quantity", "Chain"]].rename(columns={"Stores": "Store", "Sales quantity": "Sales"}),
        tek_satis[["Ürün Açıklaması", "Mağaza", "Net Miktar", "Chain"]].rename(columns={"Ürün Açıklaması": "Product", "Mağaza": "Store", "Net Miktar": "Sales"}),
        vat_satis[["Ürün", "Mağaza", "Adet", "Chain"]].rename(columns={"Ürün": "Product", "Mağaza": "Store", "Adet": "Sales"}),
    ], ignore_index=True)
    sales["Date"] = yesterday
    sales = sales.groupby(["Product", "Store", "Chain", "Date"], as_index=False).agg({"Sales": "sum"})
    sales = sales[["Product", "Store", "Sales", "Date", "Chain"]]

    # ── STOK BİRLEŞTİR ──
    stock = pd.concat([
        mm_ex_stok[["Product", "Stores", "Stock quantity", "Chain"]].rename(columns={"Stores": "Store", "Stock quantity": "Stock"}),
        mm_tel_stok[["Product", "Stores", "Stock quantity", "Chain"]].rename(columns={"Stores": "Store", "Stock quantity": "Stock"}),
        tek_stok[["Ürün Açıklaması", "Mağaza", "Kapalı Kutu Stok", "Chain"]].rename(columns={"Ürün Açıklaması": "Product", "Mağaza": "Store", "Kapalı Kutu Stok": "Stock"}),
        vat_stok[["TANIM", "MAĞAZA", "STOK", "Chain"]].rename(columns={"TANIM": "Product", "MAĞAZA": "Store", "STOK": "Stock"}),
    ], ignore_index=True)
    stock["Date"] = yesterday
    stock = stock.groupby(["Product", "Store", "Chain", "Date"], as_index=False).agg({"Stock": "sum"})
    stock = stock[["Product", "Store", "Stock", "Date", "Chain"]]

    # ── HARİÇ TUTULACAK MAĞAZALAR ──
    excluded = [s.strip() for s in EXCLUDED_STORES]
    sales = sales[~sales["Store"].astype(str).str.strip().isin(excluded)].reset_index(drop=True)
    stock = stock[~stock["Store"].astype(str).str.strip().isin(excluded)].reset_index(drop=True)

    sales = add_week(sales)
    stock = add_week(stock, yearweek=True)

    # ── EXCEL'E YAZ ──
    with pd.ExcelWriter(cikti_yolu(), engine="openpyxl") as writer:
        sales.to_excel(writer, sheet_name="Satış", index=False)
        stock.to_excel(writer, sheet_name="Stok", index=False)

    for ch, g in sales.groupby("Chain"):
        print(f"  {ch:<11} satış: {int(g['Sales'].sum()):>7,}".replace(",", "."))
    print(f"Toplam satış satırı: {len(sales)}, stok satırı: {len(stock)}")
    print(f"İşlem tamamlandı. Çıktı: {cikti_yolu()}")


if __name__ == "__main__":
    main()
