"""Oyunun üstünde duran küçük köşe paneli (tkinter).

Sekmeler:
  Uyarılar : kendi ekonomin, çağ, ev, boşta köylü uyarıları
  Rakip    : rakibin çağı, ordusu, binaları (rakip okuma açıkken)
  Irkım    : rakibe karşı ne basmalı, bonusların, açılış planı, harita

Oyunu "Pencereli" ya da "Kenarlıksız" modda çalıştır; tam ekran modunda
hiçbir pencere oyunun üstünde görünemez. Paneli başlığından sürükle.
"""
import ctypes
import os
import time
import tkinter as tk
import traceback

from .advisor import fmt_time, load_kb
from .session import MatchSession, Watcher, save_config

# Oyunun arayüzüne yakın renkler
BG = "#1b1510"
BG2 = "#241c15"
BORDER = "#5a4526"
GOLD = "#e0b94f"
TEXT = "#eadfc8"
DIM = "#9a8d78"
LEVEL = {"alert": "#ff6b5b", "enemy": "#ffa94d", "warn": "#f2d15c", "info": "#8fc7ff"}
OK = "#7fd48f"
F = "Segoe UI"
WIDTH = 360
BODY_H = 330
TABS = (("warn", "Uyarılar"), ("enemy", "Rakip"), ("civ", "Irkım"))
TICK_MS = 250          # panel saniyede 4 kez günceller
SCAN_EVERY_S = 2.0     # yeni maç dosyası araması (klasör taraması) aralığı


def exclude_from_capture(root):
    """Paneli ekran görüntülerinden hariç tut (Windows 10 2004+).

    Böylece panel kaynak çubuğunun üstüne gelse bile ekran okuma oyunu görür.
    """
    if os.environ.get("AOE2HELPER_SHOW_IN_CAPTURE"):  # test/ekran görüntüsü için
        return
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetAncestor(root.winfo_id(), 2)  # GA_ROOT
        user32.SetWindowDisplayAffinity(hwnd, 0x11)    # WDA_EXCLUDEFROMCAPTURE
    except Exception:
        pass


class Overlay:
    def __init__(self, cfg, replay_path=None, speed=30.0):
        self.cfg = cfg
        self.replay_path = replay_path
        self.speed = speed
        self.kb, self.kn = load_kb()
        self.watcher = Watcher()
        self.session = None
        self.tab = cfg.get("tab", "warn")
        self.collapsed = False
        self._sig = None
        self._alert_seen = set()

        r = self.root = tk.Tk()
        r.title("AoE2 Yardımcı")
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.attributes("-alpha", cfg["window"].get("alpha", 0.92))
        r.configure(bg=BORDER)
        x, y = cfg["window"].get("x"), cfg["window"].get("y")
        if x is None or y is None or (x, y) == (20, 120):  # eski varsayılan -> sağ üst köşe
            x, y = r.winfo_screenwidth() - WIDTH - 12, 90
        r.geometry(f"{WIDTH}x{BODY_H + 92}+{x}+{y}")

        inner = tk.Frame(r, bg=BG)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        # --- başlık (sürüklenebilir)
        head = tk.Frame(inner, bg=BG2)
        head.pack(fill="x")
        self.title = tk.Label(head, text="AoE2 Yardımcı", bg=BG2, fg=GOLD,
                              font=(F, 10, "bold"), anchor="w")
        self.title.pack(side="left", padx=8, pady=5)
        tk.Button(head, text="✕", command=self.close, bg=BG2, fg=DIM, bd=0, relief="flat",
                  activebackground="#4a2020", activeforeground=TEXT, font=(F, 10),
                  cursor="hand2").pack(side="right", padx=(0, 6))
        self.min_btn = tk.Button(head, text="—", command=self.toggle_collapse, bg=BG2, fg=DIM,
                                 bd=0, relief="flat", activebackground=BORDER, font=(F, 10),
                                 cursor="hand2")
        self.min_btn.pack(side="right", padx=2)
        self.clock = tk.Label(head, text="", bg=BG2, fg=TEXT, font=(F, 10))
        self.clock.pack(side="right", padx=6)
        for w in (head, self.title, self.clock):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)

        # --- durum satırı
        self.status = tk.Label(inner, text="", bg=BG, fg=DIM, font=(F, 8), anchor="w")
        self.status.pack(fill="x", padx=8, pady=(3, 0))

        # --- sekmeler
        self.tabbar = tk.Frame(inner, bg=BG)
        self.tabbar.pack(fill="x", padx=6, pady=(4, 0))
        self.tab_btns = {}
        for key, label in TABS:
            b = tk.Label(self.tabbar, text=label, bg=BG, fg=DIM, font=(F, 9, "bold"),
                         padx=10, pady=4, cursor="hand2")
            b.pack(side="left", padx=(0, 2))
            b.bind("<Button-1>", lambda _e, k=key: self.select_tab(k))
            self.tab_btns[key] = b
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", padx=6)

        # --- içerik (kaydırılabilir metin)
        self.body = tk.Text(inner, bg=BG, fg=TEXT, bd=0, highlightthickness=0, wrap="word",
                            font=(F, 9), padx=10, pady=6, cursor="arrow", height=1)
        self.body.pack(fill="both", expand=True)
        self.body.bind("<MouseWheel>", lambda e: self.body.yview_scroll(-e.delta // 60, "units"))
        t = self.body
        t.tag_configure("h", foreground=GOLD, font=(F, 9, "bold"), spacing1=6, spacing3=2)
        t.tag_configure("big", foreground=TEXT, font=(F, 10, "bold"), spacing1=3, spacing3=3)
        t.tag_configure("dim", foreground=DIM, font=(F, 8))
        t.tag_configure("unit", foreground=GOLD, font=(F, 10, "bold"))
        t.tag_configure("ok", foreground=OK, font=(F, 9, "bold"))
        t.tag_configure("li", lmargin1=6, lmargin2=16)
        for lvl, col in LEVEL.items():
            t.tag_configure(lvl, foreground=col, font=(F, 10, "bold"), spacing1=3, spacing3=3,
                            lmargin1=0, lmargin2=14)

        # --- rakip okuma kutusu (Rakip sekmesinde görünür)
        self.opp_var = tk.BooleanVar(value=bool(cfg.get("read_opponents")))
        self.opp_chk = tk.Checkbutton(
            inner, text="Rakip komutlarını oku", variable=self.opp_var,
            command=self.on_toggle_opp, bg=BG, fg=TEXT, selectcolor=BG2,
            activebackground=BG, activeforeground=TEXT, font=(F, 9), anchor="w")

        self.select_tab(self.tab if self.tab in dict(TABS) else "warn", render=False)
        r.after(50, lambda: exclude_from_capture(r))

    # ---------------------------------------------------------------- pencere
    def _drag_start(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _drag_end(self, _e):
        self.cfg["window"].update({"x": self.root.winfo_x(), "y": self.root.winfo_y()})
        save_config(self.cfg)

    def close(self):
        save_config(self.cfg)
        self.root.destroy()

    def toggle_collapse(self):
        self.collapsed = not self.collapsed
        h = 32 if self.collapsed else BODY_H + 92
        self.root.geometry(f"{WIDTH}x{h}")
        self.min_btn.config(text="▢" if self.collapsed else "—")

    def select_tab(self, key, render=True):
        self.tab = key
        self.cfg["tab"] = key
        for k, b in self.tab_btns.items():
            b.config(bg=BG2 if k == key else BG, fg=GOLD if k == key else DIM)
        if key == "enemy":
            self.opp_chk.pack(fill="x", padx=8, pady=(0, 4), before=self.body)
        else:
            self.opp_chk.pack_forget()
        if key == "warn" and self.session:
            self._alert_seen = {t.key for t in self.session.advisor.active_tips()
                                if t.level == "alert"}
        self._sig = None
        if render:
            self.render()

    def on_toggle_opp(self):
        self.cfg["read_opponents"] = bool(self.opp_var.get())
        save_config(self.cfg)
        if self.session:
            self.session.refresh_permissions()
        self._sig = None

    # ----------------------------------------------------------------- çizim
    def _w(self, text, *tags):
        self.body.insert("end", text, tags)

    def _render_warn(self, s):
        a = s.advisor
        tips = a.active_tips()
        if not tips:
            self._w("✓ Şu an uyarı yok, böyle devam.\n", "ok")
        for t in tips:
            self._w("● " + t.text + "\n", t.level)
        ev = list(a.own_events)[:5]
        if ev:
            self._w("\nOlaylar\n", "h")
            for e in ev:
                self._w(e.text + "\n", "dim")

    def _render_enemy(self, s):
        a = s.advisor
        reason = s.opponent_lock_reason()
        if reason:
            self._w("🔒 " + reason + "\n", "warn")
            return
        if not a.read_opponents:
            self._w("Rakip okuma kapalı. Yukarıdaki kutuyu işaretlersen rakibin "
                    "çağını, ordusunu ve binalarını burada görürsün.\n", "dim")
            return
        if not a.enemies:
            self._w("Bu maçta rakip bulunamadı.\n", "dim")
            return
        army = a.my_army_now()
        if army is not None:
            self._w("Senin ordun şu an: ", "li")
            self._w(f"{army} asker\n", "unit")
            self._w("Rakibin nüfusu oyunda gizli; aşağıdaki sayılar rakibin ürettikleri.\n", "dim")
        for e in a.enemy_view():
            self._w(f"{e['civ']} — {e['name']}\n", "h")
            self._w(f"{e['age']} · ~{e['villagers']} köylü · toplam {e['total_army']} asker üretti\n", "li")
            if e["army"]:
                self._w("Son 3 dk: ", "li")
                self._w(", ".join(f"{n} {name}" for name, n in e["army"]) + "\n", "unit")
            else:
                self._w("Son 3 dakikada asker üretmedi.\n", "dim")
            if e["buildings"]:
                self._w("Binalar: " + ", ".join(f"{n} {b}" for b, n in e["buildings"]) + "\n", "dim")
        ev = list(a.enemy_events)[:6]
        if ev:
            self._w("\nOlaylar\n", "h")
            for e in ev:
                self._w(e.text + "\n", e.level if e.level == "alert" else "dim")

    def _render_civ(self, s):
        c, a = s.card, s.advisor
        self._w("Rakibe karşı\n", "h")
        adv = a.counter_advice()
        if not adv:
            self._w("Rakip bilgisi yok.\n", "dim")
        for item in adv:
            self._w(("● " if item["live"] else "") + item["title"] + "\n", "li")
            self._w("  → " + (", ".join(item["units"]) or "-") + "\n", "unit")
            if item["tip"]:
                self._w("  " + item["tip"] + "\n", "dim")
        self._w(f"\n{c['civ']} — {c['type']}\n", "h")
        for b in c["bonuses"]:
            self._w("• " + b + "\n", "li")
        if c["unique_unit"]:
            self._w("Özgün birim: ", "dim")
            self._w(c["unique_unit"] + "\n", "li")
        for t in c["unique_techs"]:
            self._w("Özgün teknoloji: ", "dim")
            self._w(t + "\n", "li")
        if c["team_bonus"]:
            self._w("Takım bonusu: ", "dim")
            self._w(c["team_bonus"] + "\n", "li")
        if c["missing"]:
            self._w("Eksiklerin: " + ", ".join(c["missing"]) + "\n", "dim")
        self._w("\nAçılış planı: " + c["build_name"] + "\n", "h")
        for i, st in enumerate(c["build_steps"], 1):
            self._w(f"{i}. {st}\n", "li")
        self._w(f"\nHarita: {c['map_name']}\n", "h")
        self._w(c["map_tip"] + "\n", "li")

    def render(self):
        s = self.session
        # sekme rozetleri
        if s:
            tips = s.advisor.active_tips()
            alerts = {t.key for t in tips if t.level == "alert"}
            new_alert = bool(alerts - self._alert_seen) and self.tab != "warn"
            self.tab_btns["warn"].config(
                text=f"Uyarılar ({len(tips)})" if tips else "Uyarılar",
                fg=LEVEL["alert"] if new_alert else (GOLD if self.tab == "warn" else DIM))
            if self.tab == "warn":
                self._alert_seen = alerts
            n_enemy = len(s.advisor.enemy_events)
            self.tab_btns["enemy"].config(text=f"Rakip ({n_enemy})" if n_enemy else "Rakip")

        sig = (self.tab, s and self._content_sig(s))
        if sig == self._sig:
            return
        self._sig = sig
        top = self.body.yview()[0]
        self.body.config(state="normal")
        self.body.delete("1.0", "end")
        if not s:
            self._w("Maç bekleniyor...\n\n", "big")
            self._w("Oyunu pencereli ya da kenarlıksız modda aç ve bir maça gir. "
                    "Panel maç başlayınca kendiliğinden dolacak.\n", "dim")
        else:
            {"warn": self._render_warn, "enemy": self._render_enemy, "civ": self._render_civ}[self.tab](s)
        self.body.config(state="disabled")
        self.body.yview_moveto(top)

    def _content_sig(self, s):
        a = s.advisor
        return (tuple((t.level, t.text) for t in a.active_tips()),
                tuple(e.text for e in a.own_events), tuple(e.text for e in a.enemy_events),
                repr(a.enemy_view()) if self.tab in ("enemy", "civ") else "",
                repr(a.counter_advice()) if self.tab == "civ" else "",
                a.read_opponents, s.opponent_lock_reason())

    # ------------------------------------------------------------------ döngü
    def tick(self):
        try:
            self._tick()
        except Exception:
            traceback.print_exc()
            self.status.config(text="Bir hata oluştu; takip devam ediyor.", fg=LEVEL["alert"])
        self.root.after(TICK_MS, self.tick)

    def _tick(self):
        if self.replay_path:
            if self.session is None:
                self.session = MatchSession(self.replay_path, self.cfg, self.kb, self.kn, replay=True)
            if not self.session.finished:
                self.session.tick(replay_speed=self.speed, step_ms=TICK_MS)
            mode = f"Tekrar izleme ×{self.speed:g}" + (" (bitti)" if self.session.finished else "")
        else:
            live = self._live_path()
            if live and (self.session is None or self.session.path != live):
                self.session = MatchSession(live, self.cfg, self.kb, self.kn)
                self._sig = None
            if self.session and live:
                self.session.tick()
                mode = "● Canlı"
            elif self.session:
                mode = "Oyun duraklatıldı ya da bitti"
            else:
                mode = "Maç bekleniyor"

        s = self.session
        if s:
            a = s.advisor
            self.title.config(text=s.card["title"])
            self.clock.config(text=fmt_time(a.time_ms))
            vils = a.villager_count()
            parts = [mode, f"Köylü {'' if a.hud_fresh() else '≈'}{vils}"]
            army = a.my_army_now()
            if army is not None:
                parts.append(f"Ordun {army}")
            prog = a.age_progress()
            if prog:
                parts.append(prog)
            if not s.replay:
                parts.append("Ekran: " + s.hud_status)
            self.status.config(text="  ·  ".join(parts), fg=DIM)
            locked = s.opponent_lock_reason() is not None
            self.opp_chk.config(state="disabled" if locked else "normal")
        else:
            self.status.config(text=mode, fg=DIM)
        self.render()

    def _live_path(self):
        """Canlı maç dosyası. Maç sürerken sadece o dosyaya bakar (hızlı);
        klasörleri ancak 2 sn'de bir tarar."""
        s = self.session
        if s and not s.replay:
            try:
                if time.time() - os.path.getmtime(s.path) < self.watcher.live_seconds:
                    return s.path
            except OSError:
                pass
        now = time.time()
        if now - getattr(self, "_last_scan", 0) >= SCAN_EVERY_S:
            self._last_scan = now
            self._scan_result = self.watcher.live_recording()
        return getattr(self, "_scan_result", None)

    def run(self):
        self.root.after(200, self.tick)
        self.root.mainloop()
