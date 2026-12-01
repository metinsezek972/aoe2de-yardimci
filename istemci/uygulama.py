"""AoE2 Yardımcı ekranı (özel istemci).

Pencere: pywebview (Windows'taki Edge WebView2). Arayüz web/ klasöründeki
HTML/CSS/JS; Python tarafı bu dosyadaki Api sınıfıyla konuşur.

Çalıştırma:  .venv\\Scripts\\pythonw -m istemci.uygulama   (ya da istemci.bat)
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import traceback

import webview

from aoe2helper.advisor import load_kb
from aoe2helper.paths import DAT_DIR, GAME_DIR, KB_FILE, PROJECT_DIR, all_recordings
from aoe2helper.session import guess_my_names, load_config, save_config
from istemci import analiz as A
from istemci import yorum as Y

KOK = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(KOK, "web")


def _hazirla_amblemler():
    """Irk amblemlerini oyunun dosyalarından istemcinin klasörüne kopyala (bir kez)."""
    hedef = os.path.join(WEB, "amblem")
    isaret = os.path.join(hedef, ".kalkan")   # renkli kalkan seti kopyalandı mı
    if os.path.exists(isaret):
        return
    shutil.rmtree(hedef, ignore_errors=True)
    os.makedirs(hedef, exist_ok=True)
    # Oyunun ırk seçim ekranındaki renkli kalkanlar (104x104)
    kaynak = os.path.join(GAME_DIR, "widgetui", "textures", "menu", "civs")
    if os.path.isdir(kaynak):
        for fn in os.listdir(kaynak):
            if fn.lower().endswith(".png"):
                shutil.copy2(os.path.join(kaynak, fn), os.path.join(hedef, fn.lower()))
        open(isaret, "w").close()


def _amblem_haritasi(kb):
    """Türkçe ırk adı -> amblem dosya adı."""
    out = {}
    try:
        with open(os.path.join(DAT_DIR, "civilizations.json"), encoding="utf-8") as f:
            civs = json.load(f)["civilization_list"]
        for i, c in enumerate(civs):
            p = c.get("emblem_image_path")
            name = kb["civs"].get(str(i), {}).get("name")
            if p and name:
                out[name] = os.path.basename(p).lower()
    except Exception:
        pass
    return out


class Api:
    def __init__(self):
        if not os.path.exists(KB_FILE):
            from aoe2helper.kb_build import build
            build()
        self.kb, self.kn = load_kb()
        self.cfg = load_config()
        if not self.cfg.get("my_names"):
            names = guess_my_names()
            if names:
                self.cfg["my_names"] = names
                save_config(self.cfg)
        self.amblemler = _amblem_haritasi(self.kb)
        self._yollar = {}
        self._yardimci = None
        self._lock = threading.Lock()
        threading.Thread(target=self._onceden_analiz, daemon=True).start()

    # ------------------------------------------------------------ yardımcılar
    def _benim(self, isim):
        return isim in self.cfg.get("my_names", [])

    def _yol(self, mac_id):
        if mac_id not in self._yollar:
            self.maclar()
        return self._yollar[mac_id]

    def _onceden_analiz(self):
        """Arka planda bütün maçları analiz et (liste sonuç/süre göstersin diye)."""
        import time
        time.sleep(3)   # önce arayüz açılsın
        for path in reversed(all_recordings()):
            try:
                A.analiz(path, self.kb, self.kn)
            except Exception:
                pass
            time.sleep(0.3)   # arayüzün istekleri öncelikli olsun

    # ------------------------------------------------------------ JS'ye açık metotlar
    def baslangic(self):
        return {"benim_adim": (self.cfg.get("my_names") or [""])[0],
                "anahtar_var": Y.anahtar_var_mi(), "harcama": Y.toplam_harcama(),
                "model": Y.MODEL}

    def maclar(self):
        out = []
        for path in reversed(all_recordings()):
            try:
                o = A.mac_ozeti(path, self.kb)
            except Exception:
                continue
            self._yollar[o["id"]] = path
            cache = os.path.join(A.VERI_DIR, f"{o['id']}.json")
            if os.path.exists(cache):
                try:
                    with open(cache, encoding="utf-8") as f:
                        full = json.load(f)
                    o["sure_dk"] = full.get("sure_dk")
                    for p in full.get("oyuncular", []):
                        for q in o["oyuncular"]:
                            if q["numara"] == p["numara"]:
                                q["kazandi"] = p.get("kazandi")
                except Exception:
                    pass
            o["yorum_var"] = os.path.exists(Y.yorum_dosyasi(o["id"]))
            for q in o["oyuncular"]:
                q["ben"] = self._benim(q["isim"])
                q["amblem"] = self.amblemler.get(q["irk"])
            out.append(o)
        return out

    def mac(self, mac_id):
        try:
            data = A.analiz(self._yol(mac_id), self.kb, self.kn)
        except Exception as e:
            traceback.print_exc()
            return {"hata": f"Maç okunamadı: {e}"}
        for p in data["oyuncular"]:
            p["ben"] = self._benim(p["isim"])
            p["amblem"] = self.amblemler.get(p["irk"])
        data["yorum"] = Y.kayitli_yorum(mac_id)
        return data

    def yorumla(self, mac_id):
        if not Y.anahtar_var_mi():
            return {"hata": "Önce Ayarlar'dan Anthropic API anahtarını gir."}
        try:
            mac = A.analiz(self._yol(mac_id), self.kb, self.kn)
            ben = (self.cfg.get("my_names") or [None])[0]
            return Y.mac_yorumla(mac, ben)
        except Exception as e:
            traceback.print_exc()
            return {"hata": _hata_metni(e)}

    def soru(self, mac_id, metin):
        if not Y.anahtar_var_mi():
            return {"hata": "Önce Ayarlar'dan Anthropic API anahtarını gir."}
        try:
            mac = A.analiz(self._yol(mac_id), self.kb, self.kn)
            ben = (self.cfg.get("my_names") or [None])[0]
            return Y.soru_sor(mac, metin, ben)
        except Exception as e:
            traceback.print_exc()
            return {"hata": _hata_metni(e)}

    def anahtar_kaydet(self, key):
        key = (key or "").strip()
        if key and not key.startswith("sk-ant-"):
            return {"hata": "Bu bir Anthropic API anahtarına benzemiyor (sk-ant- ile başlamalı)."}
        Y.ayar_kaydet(api_key=key)
        return {"tamam": True, "anahtar_var": Y.anahtar_var_mi()}

    def adim_kaydet(self, isim):
        isim = (isim or "").strip()
        if isim:
            self.cfg["my_names"] = [isim]
            save_config(self.cfg)
        return {"tamam": True}

    def harcama(self):
        return Y.toplam_harcama()

    @staticmethod
    def _panel_penceresi():
        """Oyun içi panel açıksa penceresinin tanıtıcısı (kim başlatmış olursa olsun)."""
        import ctypes
        return ctypes.windll.user32.FindWindowW(None, "AoE2 Yardımcı")

    def yardimci_baslat(self):
        if self._panel_penceresi():
            return {"durum": "zaten açık"}
        pyw = os.path.join(PROJECT_DIR, ".venv", "Scripts", "pythonw.exe")
        exe = pyw if os.path.exists(pyw) else sys.executable
        self._yardimci = subprocess.Popen([exe, "-m", "aoe2helper.main"], cwd=PROJECT_DIR)
        return {"durum": "açıldı"}

    def yardimci_durumu(self):
        return {"acik": bool(self._panel_penceresi())}

    def yardimci_kapat(self):
        import ctypes
        hwnd = self._panel_penceresi()
        if hwnd:
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE
        if self._yardimci and self._yardimci.poll() is None:
            self._yardimci.terminate()
        return {"acik": False}


def _hata_metni(e):
    import anthropic
    if isinstance(e, anthropic.AuthenticationError):
        return "API anahtarı geçersiz. Ayarlar'dan kontrol et."
    if isinstance(e, anthropic.PermissionDeniedError):
        return "API anahtarının bu işleme izni yok."
    if isinstance(e, anthropic.RateLimitError):
        return "Çok sık istek gönderildi; biraz bekleyip tekrar dene."
    if isinstance(e, anthropic.APIConnectionError):
        return "İnternet bağlantısı kurulamadı."
    if isinstance(e, anthropic.BadRequestError) and "credit" in str(e).lower():
        return "Anthropic hesabında kredi yok. console.anthropic.com'dan kredi yükle."
    if isinstance(e, anthropic.APIStatusError):
        return f"Yapay zekâ servisi hata verdi ({e.status_code}). Biraz sonra tekrar dene."
    return f"Hata: {e}"


def main():
    _hazirla_amblemler()
    api = Api()
    url = os.path.join(WEB, "index.html")
    # Test/kısayol: --mac <id> [--sekme genel|oyuncular|koc|soru] ile doğrudan bir maçı aç
    if "--mac" in sys.argv:
        i = sys.argv.index("--mac")
        sekme = sys.argv[sys.argv.index("--sekme") + 1] if "--sekme" in sys.argv else "genel"
        url += f"#mac={sys.argv[i + 1]}&sekme={sekme}"
        if "--kaydir" in sys.argv:
            url += f"&kaydir={sys.argv[sys.argv.index('--kaydir') + 1]}"
    webview.create_window("AoE2 Yardımcı Ekranı", url=url, js_api=api,
                          width=1320, height=860, min_size=(1000, 650), background_color="#120f0b")
    webview.start(http_server=True, debug="--debug" in sys.argv)


if __name__ == "__main__":
    main()
