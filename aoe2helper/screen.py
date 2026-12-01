"""Faz 3: Oyun ekranındaki KENDİ kaynak çubuğunu okur (ekran yakalama + şablon eşleştirme).

Sadece senin ekranında zaten görünen bilgiyi okur: odun/yemek/altın/taş
miktarı, her kaynaktaki köylü sayısı, toplam köylü, nüfus, boşta köylü.
Oyunun belleğine dokunmaz.

Oyunun üst çubuğunda (AoE2 DE, 1920 genişlik):
  - stok miktarları BEYAZ,
  - her kaynaktaki köylü sayısı ikonun sağ altında SARI,
  - toplam köylü sayısı nüfus ikonunda CAMGÖBEĞİ,
  - nüfus "x/y" ve boşta köylü BEYAZ.
Her alan renk filtresiyle ayrıldığı için ikonlar ve arka plan karışmaz.

Alanlar 1920 piksel genişliğe göre ölçüldü; başka çözünürlükte orantılı
ölçeklenir. Kalibrasyon ve font öğrenme:
    python -m aoe2helper.screen --calibrate
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
from dataclasses import dataclass, field

import mss
import numpy as np
from PIL import Image

from .paths import DATA_DIR

GAME_TITLES = ("Age of Empires II: Definitive Edition",)
RESOURCES = ("wood", "food", "gold", "stone")

# [x0, x1, y0, y1, renk] — 1920x1009 pencere istemci alanına göre piksel.
# Köylü sayıları ikonun sağ alt köşesine sağa yaslı yazılır; iki-üç haneli
# sayılar sola doğru uzadığı için bu alanlar ikonun altına kadar geniş tutulur
# (y >= 28: ikonun kendi renkli pikselleri bu satırların üstünde kalır).
DEFAULT_HUD = {
    # Ölçüm 1920x1009 pencerede yapıldı. Oyun arayüzü pencere YÜKSEKLİĞİNE göre
    # ölçeklenir (Tam masaüstü 1080'de çubuk %7 daha büyüktür).
    "ref_height": 1009,
    "fields": {
        "wood_workers":  [14, 47, 28, 45, "yellow"],
        "wood":          [47, 99, 17, 35, "white"],
        "food_workers":  [108, 142, 28, 45, "yellow"],
        "food":          [142, 193, 17, 35, "white"],
        "gold_workers":  [202, 236, 28, 45, "yellow"],
        "gold":          [236, 287, 17, 35, "white"],
        "stone_workers": [295, 329, 28, 45, "yellow"],
        "stone":         [329, 380, 17, 35, "white"],
        "villagers":     [388, 421, 28, 45, "cyan"],
        "pop":           [421, 500, 17, 35, "white"],
        "idle":          [500, 533, 17, 36, "white"],
    },
}

try:  # Doğru piksel koordinatları için (Windows ölçekleme %125/%150 vb.)
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


@dataclass
class HudState:
    stock: dict = field(default_factory=dict)      # wood/food/gold/stone -> miktar
    workers: dict = field(default_factory=dict)    # wood/food/gold/stone -> köylü
    vills: int = None                              # toplam köylü (camgöbeği sayı)
    pop: int = None
    pop_cap: int = None
    idle: int = None
    raw: dict = field(default_factory=dict)        # alan -> okunan metin (hata ayıklama)

    @property
    def villagers(self):
        if self.vills is not None:
            return self.vills
        return sum(self.workers.values()) + (self.idle or 0) if self.workers else None

    def ok(self):
        return len(self.stock) >= 3 and self.pop is not None


# ----------------------------------------------------------------- pencere
def find_game_window():
    """Oyun penceresinin ekran üzerindeki istemci alanı: (x, y, w, h) ya da None."""
    user32 = ctypes.windll.user32
    for title in GAME_TITLES:
        hwnd = user32.FindWindowW(None, title)
        if hwnd:
            break
    else:
        return None
    if user32.IsIconic(hwnd):
        return None
    rect = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, rect.right - rect.left, rect.bottom - rect.top


def is_game_foreground():
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value in GAME_TITLES


def grab(region):
    x, y, w, h = region
    with mss.mss() as sct:
        shot = sct.grab({"left": x, "top": y, "width": w, "height": h})
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


# ------------------------------------------------------------------ renkler
def color_mask(rgb, color):
    R, G, B = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    if color == "white":
        m = (R > 175) & (G > 175) & (B > 175)
    elif color == "yellow":
        m = (R > 190) & (G > 160) & (B < 110)
    elif color == "cyan":
        m = (R < 140) & (G > 160) & (B > 160)
    else:
        raise ValueError(color)
    return m.astype(np.uint8)


_reader = None


def digit_reader():
    global _reader
    if _reader is None:
        from .digits import DigitReader
        _reader = DigitReader()
    return _reader


def _scaled(hud, win_h):
    k = win_h / hud.get("ref_height", 1009)
    return {name: (round(f[0] * k), round(f[1] * k), round(f[2] * k), round(f[3] * k), f[4])
            for name, f in hud["fields"].items()}, k


def field_masks(hud, bar_img):
    """Çubuk görüntüsünden her alanın renk maskesi."""
    # Pencere yüksekliği: grab_bar bunu görüntüye yazar; tam pencere görüntüsünde kendi yüksekliği.
    win_h = bar_img.info.get("win_h") or (bar_img.height if bar_img.height > 200 else hud.get("ref_height", 1009))
    fields, _ = _scaled(hud, win_h)
    rgb = np.asarray(bar_img.convert("RGB")).astype(np.int16)
    out = {}
    for name, (x0, x1, y0, y1, color) in fields.items():
        out[name] = color_mask(rgb[y0:y1, x0:x1], color)
    return out


def read_field(mask):
    toks = [(t, h, x, c) for t, h, x, c in digit_reader().read_mask(mask)
            if c >= 0.45 and any(ch.isdigit() for ch in t)]
    return "".join(t for t, *_ in toks)


def _int(text):
    return int(text) if text and text.isdigit() else None


def parse_fields(texts):
    st = HudState(raw=texts)
    for r in RESOURCES:
        v = _int(texts.get(r))
        if v is not None:
            st.stock[r] = v
        w = _int(texts.get(f"{r}_workers"))
        if w is not None and w <= 200:
            st.workers[r] = w
    st.vills = _int(texts.get("villagers"))
    pop = texts.get("pop", "")
    if "/" in pop:
        a, _, b = pop.partition("/")
        if a.isdigit() and b.isdigit() and int(a) <= int(b) * 2 + 10:
            st.pop, st.pop_cap = int(a), int(b)
    st.idle = _int(texts.get("idle"))
    # Tutarlılık: kaynaklardaki köylüler + boşta, toplam köylüden FAZLA olamaz.
    # (Az olabilir: inşaat yapan ya da yürüyen köylüler hiçbir kaynakta sayılmaz.)
    # İmkânsız bir okuma çıkarsa o anın dağılımını kullanma (yanlış öneri vermesin).
    if st.vills is not None and st.workers:
        if sum(st.workers.values()) + (st.idle or 0) > st.vills + 1:
            st.workers = {}
    return st


def grab_bar(hud=None, win=None):
    hud = hud or DEFAULT_HUD
    win = win or find_game_window()
    if not win:
        return None
    x, y, w, h = win
    fields, _ = _scaled(hud, h)
    bw = min(w, max(f[1] for f in fields.values()) + 4)
    bh = min(h, max(f[3] for f in fields.values()) + 4)
    img = grab((x, y, bw, bh))
    img.info["win_h"] = h   # field_masks aynı ölçeği kullansın
    return img


def read_hud(hud=None, image=None):
    """Oyun penceresinden (ya da verilen tam pencere görüntüsünden) HudState."""
    hud = hud or DEFAULT_HUD
    if image is None:
        image = grab_bar(hud)
        if image is None:
            return None
    masks = field_masks(hud, image)
    return parse_fields({name: read_field(m) for name, m in masks.items()})


# ------------------------------------------------------------------ kalibrasyon
def learn_from_labels(image, labels, hud=None):
    """Değerleri bilinen bir ekran görüntüsünden oyunun fontunu öğren.

    labels: {"wood": "100", "food_workers": "3", "pop": "4/200", ...}
    """
    hud = hud or DEFAULT_HUD
    masks = field_masks(hud, image)
    reader = digit_reader()
    ok = []
    for name, text in labels.items():
        if name in masks and reader.learn_mask(masks[name], str(text)):
            ok.append(name)
    reader.save()
    return ok


def calibrate():
    """Oyun penceresinin görüntüsünü ve alan okumalarını kaydeder."""
    out = os.path.join(DATA_DIR, "calib")
    os.makedirs(out, exist_ok=True)
    win = find_game_window()
    if not win:
        print("Oyun penceresi bulunamadı. Oyunu açıp bir maça gir (AI'a karşı da olur).")
        return
    full = grab(win)
    full.save(os.path.join(out, "game.png"))
    full.crop((0, 0, min(full.width, 600), 50)).resize((1800, 150), Image.NEAREST).save(
        os.path.join(out, "bar_zoom.png"))
    st = read_hud(image=full)
    print(f"Kaydedildi: {out}  (pencere {win[2]}x{win[3]})")
    print("Okunan:", st.raw)
    print("Öğrenilmiş karakterler:", digit_reader().learned_chars or "(yok, font tahmini kullanılıyor)")


if __name__ == "__main__":
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if "--calibrate" in sys.argv:
        calibrate()
    else:
        print(read_hud())
