"""Yapay zekâ yorumu: maç istatistiklerini Claude Haiku 5.5 ile Türkçe koçluk yorumuna çevirir.

- Her maç bir kez yorumlanır ve veri/yorumlar/ altına kaydedilir (tekrar açınca ücret yok).
- Maça soru sorma: soru_sor() o maçın istatistikleriyle birlikte soruyu gönderir.
- API anahtarı veri/ayarlar.json içinde ya da ANTHROPIC_API_KEY ortam değişkeninde durur.
"""
import json
import os
from typing import List

import anthropic
from pydantic import BaseModel, Field

MODEL = "claude-haiku-5-5"
# Haiku 5.5 fiyatı ($ / 1M token, 100K token altı istekler)
FIYAT_GIRDI, FIYAT_CIKTI = 0.10, 0.50

KOK = os.path.dirname(os.path.abspath(__file__))
YORUM_DIR = os.path.join(KOK, "veri", "yorumlar")
AYAR_DOSYASI = os.path.join(KOK, "veri", "ayarlar.json")


# ---------------------------------------------------------------- ayarlar
def ayarlar():
    if os.path.exists(AYAR_DOSYASI):
        with open(AYAR_DOSYASI, encoding="utf-8") as f:
            return json.load(f)
    return {}


def ayar_kaydet(**kv):
    a = ayarlar()
    a.update(kv)
    os.makedirs(os.path.dirname(AYAR_DOSYASI), exist_ok=True)
    with open(AYAR_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(a, f, ensure_ascii=False, indent=2)


def anahtar_var_mi():
    return bool(ayarlar().get("api_key") or os.environ.get("ANTHROPIC_API_KEY"))


def _istemci():
    key = ayarlar().get("api_key")
    return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()


# ---------------------------------------------------------------- çıktı şeması
class OyuncuYorumu(BaseModel):
    isim: str
    ozet: str = Field(description="2-3 cümlelik genel değerlendirme")
    guclu_yonler: List[str] = Field(description="İyi yaptığı 2-4 şey, sayılarla")
    eksikler: List[str] = Field(description="Hatalar ve kayıplar, sayılarla, 2-4 madde")
    gelistirmeli: List[str] = Field(description="Bir sonraki maç için somut, uygulanabilir 2-4 tavsiye")
    takim_oyunu: str = Field(description="Takım oyununda destek, savunma ve pozisyon yorumu; 1v1'de boş bırak")
    puan_ekonomi: int = Field(description="0-10")
    puan_askeri: int = Field(description="0-10")
    puan_zamanlama: int = Field(description="0-10, çağ atlama ve geliştirme zamanlaması")
    puan_takim: int = Field(description="0-10; 1v1'de 0")


class MacYorumu(BaseModel):
    mac_ozeti: str = Field(description="Maçın 3-4 cümlelik hikâyesi")
    sonuc_nedeni: str = Field(description="Kazanan neden kazandı, kaybeden neden kaybetti")
    oyuncular: List[OyuncuYorumu]
    takim_tavsiyeleri: List[str] = Field(description="Her takım için ortak tavsiyeler; 1v1'de boş liste")


SISTEM = """Sen Age of Empires II: Definitive Edition için deneyimli bir Türk koçsun. Sana bir maçın \
kayıt dosyasından çıkarılmış istatistikleri JSON olarak veriyorum. Her oyuncuyu ayrı ayrı, dürüst ve \
yapıcı şekilde değerlendir.

Dil kuralları:
- Tamamen Türkçe yaz; İngilizce kelime kullanma (TC, build order, boom, rush, micro, macro, APM yok).
- Oyunun Türkçe terimlerini kullan: Şehir Merkezi, Feodal Çağ, Kale Çağı, İmparatorluk Çağı, Karanlık Çağ, \
Dokuma Tezgahı, Değirmen, Kereste Kampı, Maden Kampı, Kışla, Okçuluk Binası, Ahır, Demirci, Tarla, \
Gözcü Süvari, Şövalye, Mızraklı Asker, Akıncı, Koçbaşı, Katapult, Yiyecek, Odun, Altın, Taş, özgün birim.
- "apm" alanı dakika başına komut sayısıdır; "dakika başına komut" diye an.
- Süreler "dakika:saniye" biçimindedir (11:34 = 11 dakika 34 saniye); sen de öyle yaz.
- Sayı kullan: "Feodal Çağ'a 12:49'da geçtin, iyi oyuncular 10:00 civarı geçer" gibi.

Ölçüler (orta seviye çok oyunculu maçlar için kaba referans):
- Feodal Çağ'a geçiş 9:30-11:00 iyi, 13:00 sonrası geç. Kale Çağı 16:00-19:00 iyi, 22:00 sonrası geç.
- Şehir Merkezi'nin boşta kalması: Kale Çağı'na kadar 60 sn altı çok iyi, 180 sn üstü büyük kayıp.
- Köylü: 10. dakikada ~22, 20. dakikada ~45, 30. dakikada 80+ hedef.
- Feodal Çağ'dan sonra 2 dakika içinde İki Uçlu Balta, Hamut ve El Arabası alınmalı.
- Kale Çağı'nda ek Şehir Merkezi kurulmalı; ordu Demircide geliştirilmeli; kazanmak için kuşatma birimi gerekir.

Verinin sınırları (bunları uydurma, abartma):
- Kayıt ölümleri yazmaz; ordu sayıları ÜRETİLEN birimlerdir, hayatta kalanlar değil.
- "usse_gelen_baski": rakiplerin o oyuncunun üssüne dakikada verdiği komut sayısı (saldırı göstergesi).
- "arkadasa_destek": arkadaşının üssüne baskı varken bu oyuncunun o bölgeye verdiği komut sayısı. \
0 ise yardıma gitmemiş demektir. Bu yaklaşık bir ölçüdür; "görünüşe göre" diye yumuşat.
- "rakibe_saldiri_komutu_dakika": oyuncunun rakip üslerine komut verdiği dakikalar.
- Yapay zekâ oyuncuları ("yapay_zeka": true) için kısa yorum yap.
- "kazandi" null ise sonuç bilinmiyor demektir; tahmin etme.

Takım oyunlarında her oyuncu için şunları değerlendir: arkadaşı saldırı altındayken destek verdi mi, \
kendi üssünü nasıl savundu (sur, kule, alarm çanı), saldırıya ne zaman başladı, kanat mı orta mı \
oyuncusuydu (üs konumlarına bak), takımın ortak hatası neydi."""


def _maliyet(usage):
    girdi = (usage.input_tokens or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0) \
        + (getattr(usage, "cache_read_input_tokens", 0) or 0)
    cikti = usage.output_tokens or 0
    return {"girdi_token": girdi, "cikti_token": cikti,
            "dolar": round(girdi * FIYAT_GIRDI / 1e6 + cikti * FIYAT_CIKTI / 1e6, 5)}


_SURE_ALANLARI = {"dk", "gecis_dk", "tiklama_dk", "cekildi_dk", "ilk_asker_dk", "sure_dk"}


def _sureleri_yaz(x):
    """Ondalık dakikaları (11.57) 'dakika:saniye' (11:34) yazısına çevir; model karıştırmasın."""
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            if k in _SURE_ALANLARI and isinstance(v, (int, float)):
                v = f"{int(v)}:{int(round((v % 1) * 60)):02d}"
            out[k] = _sureleri_yaz(v)
        return out
    if isinstance(x, list):
        return [_sureleri_yaz(v) for v in x]
    return x


def _veri_metni(mac, benim_adim=None):
    data = _sureleri_yaz(dict(mac))
    data.pop("dosya", None)
    data.pop("id", None)
    giris = f"Bu maçı kaydeden oyuncu: {benim_adim}.\n" if benim_adim else ""
    return giris + "Maç istatistikleri:\n" + json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def yorum_dosyasi(mac_id):
    return os.path.join(YORUM_DIR, f"{mac_id}.json")


def kayitli_yorum(mac_id):
    p = yorum_dosyasi(mac_id)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def mac_yorumla(mac, benim_adim=None):
    """Maçı Haiku ile yorumla, kaydet ve döndür."""
    client = _istemci()
    response = client.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=SISTEM,
        messages=[{"role": "user", "content": _veri_metni(mac, benim_adim)
                   + "\n\nHer oyuncuyu ayrı değerlendir ve istenen yapıda cevap ver."}],
        output_format=MacYorumu,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Model bu isteği yanıtlamadı.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Yorum yarıda kesildi (çok uzun). Tekrar dene.")
    sonuc = {"yorum": response.parsed_output.model_dump(), "maliyet": _maliyet(response.usage),
             "model": MODEL, "sorular": []}
    os.makedirs(YORUM_DIR, exist_ok=True)
    with open(yorum_dosyasi(mac["id"]), "w", encoding="utf-8") as f:
        json.dump(sonuc, f, ensure_ascii=False, indent=1)
    return sonuc


def soru_sor(mac, soru, benim_adim=None):
    """Maç hakkında serbest soru; önceki sorular da bağlam olarak gider."""
    kayit = kayitli_yorum(mac["id"]) or {"yorum": None, "maliyet": None, "model": MODEL, "sorular": []}
    messages = [{"role": "user", "content": _veri_metni(mac, benim_adim)}]
    if kayit.get("yorum"):
        messages.append({"role": "assistant", "content": "Maç değerlendirmem:\n"
                         + json.dumps(kayit["yorum"], ensure_ascii=False)})
        messages.append({"role": "user", "content": "Şimdi sorularımı cevapla."})
        messages.append({"role": "assistant", "content": "Tabii, sor."})
    for s in kayit["sorular"][-6:]:
        messages.append({"role": "user", "content": s["soru"]})
        messages.append({"role": "assistant", "content": s["cevap"]})
    messages.append({"role": "user", "content": soru})

    response = _istemci().messages.create(
        model=MODEL, max_tokens=4000,
        system=SISTEM + "\n\nKısa ve net cevap ver (en fazla 6-8 cümle); veride olmayanı uydurma.",
        messages=messages,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Model bu soruyu yanıtlamadı.")
    cevap = "".join(b.text for b in response.content if b.type == "text").strip()
    m = _maliyet(response.usage)
    kayit["sorular"].append({"soru": soru, "cevap": cevap, "maliyet": m})
    os.makedirs(YORUM_DIR, exist_ok=True)
    with open(yorum_dosyasi(mac["id"]), "w", encoding="utf-8") as f:
        json.dump(kayit, f, ensure_ascii=False, indent=1)
    return {"cevap": cevap, "maliyet": m}


def toplam_harcama():
    toplam = 0.0
    if os.path.isdir(YORUM_DIR):
        for fn in os.listdir(YORUM_DIR):
            try:
                with open(os.path.join(YORUM_DIR, fn), encoding="utf-8") as f:
                    k = json.load(f)
            except Exception:
                continue
            toplam += (k.get("maliyet") or {}).get("dolar", 0)
            toplam += sum((s.get("maliyet") or {}).get("dolar", 0) for s in k.get("sorular", []))
    return round(toplam, 4)
