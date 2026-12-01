# AoE2 DE Yardımcı

**Age of Empires II: Definitive Edition** için Türkçe yardımcı. İki parçası var:

- **Oyun içi panel** (`run.bat`): oyunu oynarken ekranın köşesinde ekonomin, çağ atlaman ve rakibine karşı ne üretmen gerektiği hakkında canlı öneriler verir.
- **Yardımcı ekranı** (`istemci.bat`): kayıtlı maçlarının geçmişi, oyuncu oyuncu analizler ve yapay zekâ koçu. Oyun içi paneli de buradan başlatabilirsin.

![Panel](docs/panel.png)

## Oyun içi panel

Panelde üç sekme var:

**Uyarılar**
- Şehir Merkezi boşta, ev kur, boşta köylü
- Köylü dağılımı: "Odunda çok köylü var (12). 3 tanesiyle tarla kur."
- Çağ atlamak için eksik bina, çağ atlamaya yetecek kaynak hazır
- Bina geliştirmeleri: "Değirmenini geliştir: Hamut", "Kereste Kampını geliştir", "Demircide okçularını geliştir"
- Savaş: bina yıkıcı birim üret, rakip asker biriktiriyor, saldırı zamanı
- Rakip çağ atlarken ya da kale kurarken bildirim

**Rakip**
- Her rakibin çağı (araştırma sürüyorsa kalan süre), tahmini köylü sayısı, son 3 dakikada ürettiği ordu, binaları
- Senin şu anki ordun (ekrandaki nüfus − köylü)

**Irkım**
- **Rakibe karşı:** rakibin ırkına, özgün birimine ve o anki ordusuna göre basman gereken birimler ve hangi binada üretildikleri
- Irk bonusların, özgün birim ve teknolojilerin, takım bonusun
- Irkına ve haritaya göre açılış planı, harita ipucu

Bütün isimler ve açıklamalar oyunun kendi Türkçe metinlerinden alınır.

## Yardımcı ekranı

![Yardımcı ekranı](docs/istemci.png)

- **Maçlarım:** bütün kayıtlı maçların; sonuç, ırklar, harita, süre, mod, dereceli etiketi. Galibiyet oranın, filtreler ve arama.
- **Maç sayfası:**
  - **Genel Bakış:** her oyuncunun çağ geçiş zamanları, 10/20/30. dakikadaki köylü sayısı, Şehir Merkezi'nin boş kaldığı süre, dakika başına komut, üretilen ordu; köylü grafiği, çağ zaman çizelgesi, takım oyunlarında üslere gelen baskının ısı haritası.
  - **Oyuncular:** ordu, binalar, ekonomi ve demirci geliştirmeleri, takım oyunlarında arkadaşına destek verip vermediği.
  - **Yapay Zekâ Koçu:** her oyuncu için güçlü yanlar, eksikler, geliştirmesi gerekenler, takım oyunu yorumu ve puanlar.
  - **Soru Sor:** maç hakkında serbest soru ("Arkadaşıma ne zaman destek vermeliydim?").
- **Yardımcıyı Başlat:** oyun içi paneli açar ya da kapatır.

### Yapay zekâ koçu ve API anahtarı

Koç, **Claude Haiku 5.5** modelini kullanır. Bunun için kendi **Anthropic API anahtarın** gerekir:

1. [console.anthropic.com](https://console.anthropic.com) adresinde hesap aç, **API Keys** bölümünden anahtar oluştur ve birkaç dolar kredi yükle.
2. Yardımcı ekranında **Ayarlar** sayfasına anahtarı yapıştır.

Maliyet çok düşüktür: 8 oyunculu bir maçın analizi yaklaşık **$0,005**, bir soru yaklaşık **$0,002**. Her maç bir kez analiz edilir ve kaydedilir; tekrar açınca ücret yoktur. Ekranın sol altında toplam harcaman görünür.

Anahtarın ve analizlerin **sadece kendi bilgisayarında** (`istemci/veri/`) saklanır; bu klasör depoya hiçbir zaman eklenmez. Yapay zekâ koçu kullanılmazsa ekranın geri kalanı anahtarsız da çalışır.

## Gereksinimler

- Windows 10 (2004 ve sonrası) ya da Windows 11
- Steam'den kurulu **Age of Empires II: Definitive Edition**
- **Python 3.12** ([python.org](https://www.python.org/downloads/)). Kurarken **"Add python.exe to PATH"** kutusunu işaretle.

## Kurulum

1. Bu sayfada **Code → Download ZIP** ile indirip bir klasöre çıkar (ya da `git clone`).
2. Klasördeki **`istemci.bat`** (yardımcı ekranı) ya da **`run.bat`** (sadece oyun içi panel) dosyasına çift tıkla.
   - İlk çalıştırmada gerekli paketleri kurar ve oyunun dosyalarından bilgi tabanını hazırlar (birkaç dakika sürebilir).
   - Sonraki açılışlar birkaç saniye sürer.

Oyun farklı bir Steam kütüphanesindeyse (ör. `D:\SteamLibrary`) otomatik bulunur. Bulunamazsa `AOE2DE_DIR` ortam değişkenine oyun klasörünü yaz.

## Kullanım

1. Oyunda **Seçenekler → Görüntü Modu**'nu **Tam masaüstü** ya da **Pencereli** yap. **Tam ekran** modunda hiçbir pencere oyunun üstünde görünemez.
2. `run.bat` ile paneli aç; maça girince kendiliğinden dolar.
3. Paneli başlığından sürükleyerek taşıyabilir, "—" ile küçültebilirsin.

Oyuncu adın son maç kayıtlarından otomatik bulunur. Yanlış bulursa `config.json` içindeki `my_names` alanına oyundaki adını yaz.

### Rakip komutlarını okuma

**Rakip** sekmesindeki kutu, rakiplerin üretimini ve çağ atlamalarını maç kaydından okur. Varsayılan olarak kapalıdır.

- **Dereceli (ranked) maçlarda kutu otomatik kilitlenir.** Gerçek oyunculara karşı sisin arkasındaki bilgiyi görmek haksızlıktır.
- Özel lobilerde, yapay zekâya karşı, senaryolarda ve bitmiş maçların tekrarında açabilirsin.

## Nasıl çalışıyor?

- **Maç kaydı:** Oyun maç sırasında `%USERPROFILE%\Games\Age of Empires 2 DE\<id>\savegame\*.aoe2record` dosyasını yazar. Yardımcı bu dosyayı saniyede 4 kez okur: ırklar, harita, senin (ve kutu açıksa rakibin) üretim, bina ve araştırma komutları.
- **Ekran:** Sadece **kendi** üst kaynak çubuğunu okur (stoklar, kaynaklardaki köylüler, nüfus). Rakamlar oyunun fontundan öğrenilmiş şablonlarla tanınır (`data/glyphs.npz`).
- Oyunun belleğine dokunmaz, oyuna hiçbir şey göndermez. Panel kendi ekran görüntülerinden hariç tutulur.

## Bilinen sınırlar

- Kayıt dosyası ölümleri yazmaz. Bu yüzden rakip için "son X dakikada ürettikleri" gösterilir; rakibin o anki asker sayısı bilinemez (oyunda da gizlidir).
- Ekran okuma arayüz ölçeği **%100** iken ölçüldü; farklı çözünürlüklerde orantılı ölçeklenir. Okunamazsa o anın görüntüsü `data/calib/hata_*.png` olarak kaydedilir; bunu paylaşırsan düzeltilebilir.
- Oyun büyük bir yamayla kayıt biçimini değiştirirse kayıt okuyucunun güncellenmesi gerekebilir.

## Komut satırı

```powershell
.venv\Scripts\python -m aoe2helper.main                    # panel, canlı maçı bekler
.venv\Scripts\python -m aoe2helper.main --replay           # son maçı hızlandırılmış tekrar izle
.venv\Scripts\python -m aoe2helper.main --text --replay    # pencere açmadan konsola yaz
.venv\Scripts\python -m aoe2helper.kb_build                # oyun güncellenince bilgi tabanını yenile
.venv\Scripts\python -m aoe2helper.screen --calibrate      # ekran okumayı kontrol et
```

## Katkı

Strateji bilgisi (counter tablosu, harita ipuçları, açılış planları) `data/knowledge.json` dosyasındadır. Metinleri istediğin gibi düzenleyebilirsin.

| Dosya | Görev |
|---|---|
| `aoe2helper/recparser.py` | Maç kaydını okur (başlık + komutlar, canlı ve artımlı) |
| `aoe2helper/kb_build.py` | Oyun dosyalarından bilgi tabanı üretir |
| `aoe2helper/advisor.py` | Kural motoru: bütün öneriler |
| `aoe2helper/screen.py`, `digits.py` | Ekrandaki kaynak çubuğunu okur |
| `aoe2helper/overlay.py` | Panel |
| `aoe2helper/session.py` | Maç takibi, ayarlar, rakip okuma kilidi |
| `istemci/analiz.py` | Bitmiş maçın oyuncu bazında analizi (çağlar, köylü, ordu, takım içi destek ve baskı) |
| `istemci/yorum.py` | Yapay zekâ koçu ve soru-cevap (Claude Haiku 5.5) |
| `istemci/uygulama.py`, `istemci/web/` | Yardımcı ekranı penceresi ve arayüzü |

## Lisans

[MIT](LICENSE). Maç kaydı okuma için [mgz](https://github.com/happyleavesaoc/aoc-mgz) kütüphanesi kullanılır.

Bu proje Microsoft, Xbox Game Studios ya da Forgotten Empires ile bağlantılı değildir. Age of Empires bu şirketlerin ticari markasıdır. Oyunun metinleri depoya dahil edilmez; her kullanıcının kendi oyun kurulumundan okunur.
