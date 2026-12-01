"""Oyun fontundaki rakamları şablon eşleştirme ile okur.

Neden: Windows OCR tek başına duran rakamları ("7" köylü) okuyamıyor.
Oyun sabit bir font kullandığı için her rakamın görüntüsünü şablon olarak
tutup karşılaştırmak hem daha güvenilir hem çok hızlı.

Şablonlar:
  1) Başlangıçta birkaç Windows fontundan üretilir (yaklaşık).
  2) learn_mask() ile oyunun kendi ekranından öğrenilir. Bir karakter oyunun
     fontundan öğrenildiğinde o karakterin font şablonları bırakılır.
     Öğrenilen şablonlar data/glyphs.npz dosyasına kaydedilir.
"""
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .paths import DATA_DIR

GLYPH_W, GLYPH_H = 12, 16
CHARS = "0123456789/"
GLYPH_FILE = os.path.join(DATA_DIR, "glyphs.npz")
SEED_FONTS = ("arialbd.ttf", "seguisb.ttf", "trebucbd.ttf", "tahomabd.ttf", "verdanab.ttf")
MAX_PER_CHAR = 12


def binarize(img, thresh=None):
    """Açık renkli yazı -> 1, koyu zemin -> 0 (renk filtresi yoksa kullanılır)."""
    g = np.asarray(ImageOps.grayscale(img), dtype=np.float32)
    if thresh is None:
        hi = np.percentile(g, 99)
        lo = np.median(g)
        thresh = max(lo + (hi - lo) * 0.5, 90)
    return (g >= thresh).astype(np.uint8)


def segment(mask, min_h=4):
    """Sütun izdüşümüyle karakterleri ayırır. [(x0, x1, y0, y1), ...]"""
    cols = mask.sum(axis=0) > 0
    boxes, x = [], 0
    W = mask.shape[1]
    while x < W:
        if not cols[x]:
            x += 1
            continue
        x0 = x
        while x < W and cols[x]:
            x += 1
        sub = mask[:, x0:x]
        rows = np.where(sub.sum(axis=1) > 0)[0]
        if len(rows) and rows[-1] - rows[0] + 1 >= min_h:
            boxes.append((x0, x, int(rows[0]), int(rows[-1]) + 1))
    return boxes


def normalize(mask, box):
    x0, x1, y0, y1 = box
    g = Image.fromarray((mask[y0:y1, x0:x1] * 255).astype(np.uint8))
    h = GLYPH_H
    w = max(1, min(GLYPH_W, round(g.width * h / max(1, g.height))))
    g = g.resize((w, h), Image.BILINEAR)
    canvas = Image.new("L", (GLYPH_W, GLYPH_H), 0)
    canvas.paste(g, ((GLYPH_W - w) // 2, 0))
    return (np.asarray(canvas) > 100).astype(np.float32)


class DigitReader:
    def __init__(self):
        self.seed = {c: [] for c in CHARS}
        self.game = {c: [] for c in CHARS}   # oyunun fontundan öğrenilenler
        self._seed()
        if os.path.exists(GLYPH_FILE):
            data = np.load(GLYPH_FILE)
            for key in data.files:
                c = key.split("_")[0]
                c = "/" if c == "slash" else c
                if c in self.game:
                    self.game[c].append(data[key])

    @property
    def learned_chars(self):
        return "".join(c for c in CHARS if self.game[c])

    def _seed(self):
        for fname in SEED_FONTS:
            try:
                f = ImageFont.truetype(fname, 32)
            except OSError:
                continue
            for c in CHARS:
                img = Image.new("L", (40, 48), 0)
                ImageDraw.Draw(img).text((6, 4), c, font=f, fill=255)
                m = (np.asarray(img) > 100).astype(np.uint8)
                bx = segment(m)
                if len(bx) == 1:
                    self.seed[c].append(normalize(m, bx[0]))

    def templates(self):
        for c in CHARS:
            for t in (self.game[c] or self.seed[c]):
                yield c, t

    def classify(self, glyph):
        best, best_score = None, -1.0
        for c, t in self.templates():
            inter = (glyph * t).sum()
            union = glyph.sum() + t.sum() - inter
            score = inter / union if union else 0
            if score > best_score:
                best, best_score = c, score
        return best, best_score

    def read_mask(self, mask, gap_ratio=0.45):
        """İkili maskedeki sayı gruplarını döndürür: [(metin, yükseklik, x0, güven)]."""
        boxes = segment(mask)
        tokens, cur = [], []
        for b in boxes:
            if cur:
                prev = cur[-1]
                h = max(prev[3] - prev[2], b[3] - b[2])
                same_size = abs((prev[3] - prev[2]) - (b[3] - b[2])) <= h * 0.35
                if b[0] - prev[1] > h * gap_ratio or not same_size:
                    tokens.append(cur)
                    cur = []
            cur.append(b)
        if cur:
            tokens.append(cur)
        out = []
        for tok in tokens:
            text, conf = "", 1.0
            for b in tok:
                c, s = self.classify(normalize(mask, b))
                text += c
                conf = min(conf, s)
            height = max(b[3] - b[2] for b in tok)
            out.append((text, height, tok[0][0], conf))
        return out

    def read_tokens(self, img, gap_ratio=0.45):
        return self.read_mask(binarize(img), gap_ratio)

    def learn_mask(self, mask, label):
        """Etiketi bilinen bir maskeden oyunun fontunu öğren (karakter sayısı tutarsa)."""
        boxes = segment(mask)
        if len(boxes) != len(label):
            return False
        for b, c in zip(boxes, label):
            if c in self.game and len(self.game[c]) < MAX_PER_CHAR:
                g = normalize(mask, b)
                if not any((g == t).all() for t in self.game[c]):
                    self.game[c].append(g)
        return True

    def learn(self, img, label):
        return self.learn_mask(binarize(img), label)

    def save(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        arrays = {}
        for c, temps in self.game.items():
            for i, t in enumerate(temps):
                arrays[f"{'slash' if c == '/' else c}_{i}"] = t
        np.savez_compressed(GLYPH_FILE, **arrays)
