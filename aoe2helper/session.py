"""Bir maçın takibi: kayıt dosyası + kural motoru + ayarlar.

Rakip komut okuma kuralı:
  - Ayar kutusu (read_opponents) kullanıcı tarafından açılıp kapatılır.
  - CANLI bir maç ranked/matchmaking ise kutu ne olursa olsun KİLİTLİ (kapalı).
  - Bitmiş bir maçın sonradan analizi (replay modu) her zaman serbest;
    oyunun kendi izleme ekranı da bu bilgileri zaten gösteriyor.
"""
import json
import os
import time
from collections import Counter

from .advisor import Advisor, load_kb, start_card
from .paths import CONFIG_FILE, all_recordings
from .recparser import RecordingReader, read_header

DEFAULT_CONFIG = {
    "my_names": [],            # boşsa kayıtlardan otomatik bulunur
    "read_opponents": False,   # rakip komutlarını oku (rekabetçi olmayan maçlarda)
    "hud_enabled": True,       # Faz 3: kendi kaynak çubuğunu ekrandan oku
    "hud": None,               # None = varsayılan konumlar (screen.DEFAULT_HUD)
    "window": {"x": None, "y": None, "alpha": 0.92},  # None = sağ üst köşe
}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def guess_my_names(limit=30):
    """Kayıtların çoğunda geçen isim büyük ihtimalle senindir."""
    cnt = Counter()
    recs = all_recordings()[-limit:]
    for f in recs:
        try:
            info, _ = read_header(f)
        except Exception:
            continue
        for p in info.players:
            if p.is_human:
                cnt[p.name] += 1
    if not cnt:
        return []
    top, n = cnt.most_common(1)[0]
    return [top] if n >= max(2, len(recs) // 2) else []


def find_me(info, my_names):
    for p in info.players:
        if p.name in my_names:
            return p.number
    humans = [p for p in info.players if p.is_human]
    return humans[0].number if len(humans) == 1 else (info.players[0].number if info.players else 1)


class MatchSession:
    def __init__(self, path, cfg, kb=None, kn=None, replay=False):
        self.path = path
        self.cfg = cfg
        self.replay = replay
        self.kb, self.kn = (kb, kn) if kb else load_kb()
        self.reader = RecordingReader(path)
        self.info = self.reader.info
        self.me = find_me(self.info, cfg.get("my_names", []))
        self.card = start_card(self.info, self.me, self.kb, self.kn)
        self.advisor = Advisor(self.info, self.me, self.kb, self.kn,
                               read_opponents=self.opponents_allowed())
        self.advisor.bo_key = self.card.get("bo_key", "scouts")
        self.hud_status = "kapalı"
        self._pending = []     # replay modunda henüz "zamanı gelmemiş" komutlar
        self._replay_ms = 0

    # Rakip okuma izni
    def opponent_lock_reason(self):
        if self.replay:
            return None
        if self.info.competitive:
            return "Dereceli maç: rakip okuma kilitli"
        return None

    def opponents_allowed(self):
        return bool(self.cfg.get("read_opponents")) and self.opponent_lock_reason() is None

    def refresh_permissions(self):
        self.advisor.read_opponents = self.opponents_allowed()

    def read_screen(self):
        """Arka plandaki ekran okuyucunun son sonucunu al (panel donmasın diye ayrı iş parçacığı)."""
        if not self.cfg.get("hud_enabled", True):
            self.hud_status = "kapalı"
            return None
        reader = HudReader.get(self.cfg)
        st, status, at = reader.latest()
        self.hud_status = status
        if st is None or time.time() - at > 1.5:
            return None
        return st

    def tick(self, replay_speed=None, step_ms=1000):
        """Canlı: yeni komutları oku. Replay: zamanı step_ms*hız kadar ilerlet."""
        self.refresh_permissions()
        if not self.replay:
            acts = self.reader.poll()
            self.advisor.update(acts, self.reader.time_ms, self.reader.totals,
                                hud=self.read_screen())
            return
        if not self._pending and self.reader.pos is None:
            self._pending = self.reader.poll()
            self._end_ms = self.reader.time_ms
        self._replay_ms += step_ms * (replay_speed or 1)
        due = [a for a in self._pending if a.time_ms <= self._replay_ms]
        self._pending = self._pending[len(due):]
        self.advisor.update(due, min(self._replay_ms, self._end_ms))

    @property
    def finished(self):
        return (self.replay and self.reader.pos is not None and not self._pending
                and self._replay_ms >= self._end_ms)


class HudReader:
    """Kaynak çubuğunu arka planda saniyede ~4 kez okur.

    - Sadece oyun penceresi öndeyken okur.
    - Okuma başarısız olursa o anın çubuk görüntüsünü data/calib/hata_*.png
      olarak kaydeder (en fazla 10 tane, 15 sn'de bir).
    """
    _inst = None

    @classmethod
    def get(cls, cfg):
        if cls._inst is None:
            cls._inst = cls(cfg)
        return cls._inst

    def __init__(self, cfg, interval=0.25):
        import threading
        self.cfg = cfg
        self.interval = interval
        self._lock = threading.Lock()
        self._result = (None, "başlatılıyor", 0.0)
        self._fail_count, self._fail_last = 0, 0.0
        threading.Thread(target=self._run, daemon=True, name="ekran-okuyucu").start()

    def latest(self):
        with self._lock:
            return self._result

    def _publish(self, st, status):
        with self._lock:
            self._result = (st, status, time.time())

    def _run(self):
        from . import screen
        while True:
            t0 = time.time()
            try:
                self._read_once(screen)
            except Exception as e:  # ekran hatası takibi durdurmasın
                self._publish(None, f"hata: {e.__class__.__name__}: {e}")
            time.sleep(max(0.05, self.interval - (time.time() - t0)))

    def _read_once(self, screen):
        hud = self.cfg.get("hud") or screen.DEFAULT_HUD
        if not screen.find_game_window():
            self._publish(None, "oyun penceresi bulunamadı")
            return
        if not screen.is_game_foreground():
            self._publish(None, "oyun arka planda, bekleniyor")
            return
        bar = screen.grab_bar(hud)
        st = screen.read_hud(hud, image=bar)
        if not st.ok():
            self._publish(None, "okunamadı (hata görüntüsü kaydedildi)")
            self._save_failure(bar, st)
            return
        w = st.workers
        self._publish(st, f"✓ Yiyecek {w.get('food', '?')} · Odun {w.get('wood', '?')} · "
                          f"Altın {w.get('gold', '?')} · Taş {w.get('stone', '?')}"
                          + (f" · Nüfus {st.pop}/{st.pop_cap}" if st.pop else ""))

    def _save_failure(self, bar, st):
        from .paths import DATA_DIR
        now = time.time()
        if self._fail_count >= 10 or now - self._fail_last < 15:
            return
        self._fail_count += 1
        self._fail_last = now
        out = os.path.join(DATA_DIR, "calib")
        os.makedirs(out, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        try:
            bar.crop((0, 0, min(bar.width, 600), bar.height)).save(os.path.join(out, f"hata_{stamp}.png"))
            with open(os.path.join(out, "hata_log.txt"), "a", encoding="utf-8") as f:
                f.write(f"{stamp}\t{st.raw}\n")
        except Exception:
            pass


class Watcher:
    """Profil klasörlerini izler; yeni/canlı kayıt dosyasını bulur."""

    def __init__(self, live_seconds=20):
        self.live_seconds = live_seconds

    def live_recording(self):
        recs = all_recordings()
        if not recs:
            return None
        newest = recs[-1]
        if time.time() - os.path.getmtime(newest) < self.live_seconds:
            return newest
        return None
