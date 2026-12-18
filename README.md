# Rapor Yönetimi

Python ile hazırlanan Excel tabanlı raporları tek pencereden oluşturmak, saklamak, arşivlemek ve
Excel/PDF olarak dışa aktarmak için kişisel Windows masaüstü uygulaması (PySide6).

## Hızlı başlangıç

1. Bilgisayarınızda Python 3.10 veya üstü kurulu olsun (python.org, kurulumda "Add to PATH" işaretli).
2. Bu klasörde **`calistir.bat`** dosyasına çift tıklayın. İlk açılışta gerekli paketler `.venv` klasörüne kurulur,
   sonraki açılışlar doğrudan başlar.
3. Tek dosyalık bir uygulama (.exe) isterseniz **`exe_olustur.bat`** çalıştırın.
   Çıktı: `dist\RaporYonetimi\RaporYonetimi.exe` (bu klasörü istediğiniz yere taşıyıp kısayol oluşturabilirsiniz).

Veriler varsayılan olarak `Belgeler\RaporYonetimi` altında tutulur (Ayarlar'dan değiştirilebilir):

```
RaporYonetimi\
  rapor.db          kayıtlar (SQLite)
  raporlar\gunluk|haftalik|aylik\   üretilen rapor dosyaları
  ham_data\         yüklenen Excel/CSV kopyaları
  arsiv\<dönem>\<yıl>\   arşivlenen raporlar
  disa_aktarim\     varsayılan dışa aktarma klasörü
  betikler\         örnek betik kopyası
  yedek\            rapor.db'nin günlük yedekleri (son 14 gün)
```

Ham data kopyaları kaynak başına en yeni 30 dosyayla sınırlıdır (Ayarlar › Kaynak başına sakla; 0 = sınırsız).
Daha eskilerin yalnızca uygulamadaki kopyaları silinir, orijinal dosyalara dokunulmaz.

## Ekranlar

- **Genel Bakış:** toplam rapor, ham veri setleri, arşiv ve bekleyen onay kartları; son raporlar; 8 haftalık akış grafiği.
- **Raporlar (Günlük / Haftalık / Aylık):** tarih gezintisi, durum ve kategori filtresi, “Hızlı Çalıştır” betik düğmeleri,
  rapor listesi (aç, Excel/PDF dışa aktar, arşivle, düzenle, sil; sağ tık menüsünden durum değiştirme).
- **Ham Data:** Excel (.xlsx/.xlsm/.xlsb/.xls) ve CSV yükleme (çok sayfalı dosyada sayfa seçimi), arama ve sıralamalı önizleme,
  tek tıkla rapor üretme, Excel/PDF dışa aktarma.
- **Arşiv:** dönem ve yıla göre filtre, geri alma.
- **Analiz ve Grafikler:** rapor istatistikleri veya herhangi bir veri seti üzerinde sütun/çizgi/pasta grafik,
  toplam/ortalama/adet; grafiği PNG, sonucu Excel/PDF olarak kaydetme.
- **Ayarlar:** profil, kategoriler, veri klasörü, Python yolu, betik listesi, check-list görevleri.
- **Sağ panel:** canlı tarih/saat, her gün sıfırlanan check-list (sağ tıkla düzenle/sil), otomatik kaydedilen not.

**Güncelleme:** üst çubuktaki yenile simgesi GitHub'daki yeni sürümleri denetler, tek tıkla indirir (gerekirse paketleri de kurar)
ve uygulamayı yeniden başlatır. Açılışta da arka planda denetlenir; yeni sürüm varsa simgede mavi nokta görünür.

Kısayollar: `Ctrl+N` yeni rapor, `Ctrl+F` arama, `Ctrl+E` görünen listeyi dışa aktar.

## Ham data kaynakları

Ham Data › **Kaynak Ekle** ile aynı türden gelen dosyaların grubunu tanımlayın (örn. “Teknosa satış”).
Dosyaları ekrana **sürükleyip bırakarak** ya da Ham Data Yükle ile yükleyin; her dosya için kaynak seçilir.
Seçim hatırlanır: benzer adlı dosyalar (tarih ve sayılar dışında aynı ad) sonraki seferlerde otomatik olarak aynı kaynağa önerilir.
Raporlar girdilerini kaynaklardan alır; bir raporun hangi kaynağı kullanacağı ilk çalıştırmada sorulur ve
Ham Data › Rapor Hazırlığı kartından değiştirilebilir.

Ham datanın hangi güne ait olduğu dosya adındaki tarihten (`_20261217`, `17.12.2026`, `17 Aralık`) okunur;
adında tarih yoksa dosyanın kaydedildiği gün kullanılır. Adı tarihli dosyalar bir önceki günün verisi sayılır.

**Geçmiş gün için rapor:** Günlük Raporlar ekranında tarihi geri alıp Hızlı Çalıştır'a basın. Masaüstünden dosya
alınmaz; o gün için yüklenmiş ham datalar kullanılır.

## Sabit veriler (dashboard, mağaza, ürün bilgileri)

Ham Data › **Sabit Veri Ekle** ile sürekli kullandığınız Excel dosyalarını bağlayın. Dosyanın kopyası alınmaz;
uygulama asıl dosyayı okur ve Excel'de kaydettiğiniz değişiklikleri otomatik algılar. Dosya okunurken belleğe
alınıp hemen kapatılır; uygulama açıkken de Excel'de düzenleyip kaydedebilirsiniz. Her sabit verinin bir
**anahtarı** (örn. `magazalar`) vardır ve dosyanın **tüm sayfaları** birlikte bağlanır; önizlemede sayfa seçilebilir.
Sabit veriler Analiz ve Grafikler ekranında da kaynak olarak görünür.

Betiklerinizde dosya yolu yazmadan kullanmak için:

```python
from rapor_yardimci import sabit_veri, sabit_veri_tumu, girdi, cikti_yolu

magazalar = sabit_veri("magazalar")             # ilk sayfa
hedef = sabit_veri("dashboard", sayfa="Hedef")  # belirli bir sayfa
tumu = sabit_veri_tumu("dashboard")             # {sayfa adı: DataFrame}
```

Uygulama ayrıca her sabit verinin yolunu `RAPOR_SABIT_<ANAHTAR>` ortam değişkeniyle ve tüm listeyi
`RAPOR_SABIT_JSON` dosyasıyla iletir. Örnek: `ornek_betikler/ornek_sabit_veri_birlestirme.py`.

## Kendi betiklerinizi bağlama

Ayarlar › Python Betikleri › **Betik Ekle** ile `.py` dosyanızı seçin. Uygulama betiği şöyle çalıştırır:

```
python betiginiz.py --cikti <xlsx yolu> --donem gunluk|haftalik|aylik --tarih YYYY-AA-GG [--girdi <veri dosyası>]
```

Aynı değerler `RAPOR_CIKTI`, `RAPOR_GIRDI`, `RAPOR_DONEM`, `RAPOR_TARIH` ortam değişkenlerinde de vardır.
Betiğinizde yapmanız gereken tek değişiklik, sonucu `--cikti` (veya `RAPOR_CIKTI`) yoluna kaydetmektir.
Çıktı, rapor olarak kaydedilir ve listede görünür. Örnek: `ornek_betikler/ornek_ozet_raporu.py`.

Kaynak koddan çalışırken betikler uygulamanın Python'u ile çalışır. `.exe` sürümünde, betiklerinizin
paketlerinin (pandas vb.) kurulu olduğu `python.exe` yolunu Ayarlar'da belirtin ve **Test et** ile doğrulayın.

### Çok girdili betikler ve hazır raporlar

Betik dosyasının başına `RAPOR_GIRDILERI` listesi eklenirse uygulama çalıştırmadan önce her girdiyi
arama klasöründe (varsayılan Masaüstü) dosya adı desenine göre bulur, en yenisini seçer ve onayınıza sunar.
Betikte `girdi_yolu("ad")` ile okunur. `raporlar/` klasöründeki betikler (`RAPOR_ADI` tanımlı olanlar)
uygulama açılırken betik listesine kendiliğinden eklenir. Örnek: `raporlar/gunluk_zincir_satislari.py`.

## Testler

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests
```

## Proje yapısı

```
main.py                 giriş noktası
app/db.py               SQLite veri katmanı
app/services.py         rapor/ham data/arşiv/betik işlemleri
app/utils.py            tarih biçimleri, Excel ve PDF dışa aktarma, okuma önbelleği
app/busy.py             büyük dosyaları arka planda okuma
app/theme.py            renkler ve stil sayfası
app/icons.py            çizgi simgeler
app/widgets.py          kart, rozet, tablo bileşenleri
app/charts.py           QtCharts grafikleri
app/dialogs.py          yeni rapor, betik çalıştırma, düzenleme pencereleri
app/right_panel.py      saat, check-list, not
app/main_window.py      ana pencere
app/pages/*.py          ekranlar
assets/                 Inter yazı tipi (OFL), uygulama simgesi
betik_kutuphanesi/      betiklerin kullandığı rapor_yardimci modülü
raporlar/               uygulamayla gelen hazır rapor betikleri
```
