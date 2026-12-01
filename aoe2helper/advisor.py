"""Kural motoru: oyun bilgisi + komutlar + ekran -> öneriler.

Panelin üç sekmesine veri üretir:
  - Uyarılar : active_tips() + own_events   (ekonomi, çağ, ev, geliştirmeler, savaş)
  - Rakip    : enemy_view() + enemy_events   (rakibin çağı, ordusu, binaları)
  - Irkım    : start_card() + counter_advice() (bonusların ve rakibe karşı ne basmalı)

Görünen bütün isimler oyunun Türkçe metinlerinden (kb.json "name") gelir.
"""
import json
import math
import re
from collections import Counter, deque
from dataclasses import dataclass, field

from .paths import KB_FILE, KNOWLEDGE_FILE

VILLAGER_IDS = {83, 293}
# Ordu sayılmayan sivil birimler: Balıkçı Gemisi, Ticaret Teknesi/Arabası, Taşıma Gemisi
CIVILIAN_IDS = {13, 17, 128, 545}
# Bina yıkıcı birimler: Koçbaşı serisi, Mancınık serisi, Katapult, Bombardıman Topu, Patlatıcı
SIEGE_IDS = {1258, 422, 548, 280, 550, 588, 331, 42, 36, 440}
TC_TECH_SEC = {22: 25, 213: 75, 249: 55, 8: 25}
HOUSE_ID, TC_ID, CASTLE_ID, TOWER_ID, FARM_ID = 70, 109, 82, 79, 50
MILITARY_BUILDINGS = (12, 87, 101)                # Kışla, Okçuluk Binası, Ahır
PRODUCTION_BUILDINGS = (12, 87, 101, 49, 104)     # + Kuşatma Atölyesi, Manastır
AGE_TECHS = {101: 2, 102: 3, 103: 4}
AGE_RESEARCH_SEC = {101: 130, 102: 160, 103: 190}
NO_HOUSE_CIVS = {"Huns"}
NO_AGE_REQ_CIVS = {"Khmer"}

# Bina geliştirmeleri: (teknoloji, çağ)
ECO_GROUPS = {
    "mill":   ("Değirmenini geliştir", [(14, 2), (13, 3), (12, 4)]),
    "lumber": ("Kereste Kampını geliştir", [(202, 2), (203, 3), (221, 4)]),
    "gold":   ("Maden Kampını geliştir (altın)", [(55, 2), (182, 3)]),
    "stone":  ("Maden Kampını geliştir (taş)", [(278, 2), (279, 3)]),
    "tc":     ("Köylülerini geliştir (Şehir Merkezinde)", [(213, 2), (249, 3)]),
}
# Demirci geliştirmeleri ordu türüne göre: (teknoloji, çağ)
SMITH_GROUPS = {
    "cav":    [(67, 2), (81, 2), (68, 3), (82, 3)],
    "archer": [(199, 2), (211, 2), (200, 3), (212, 3)],
    "inf":    [(67, 2), (74, 2), (68, 3), (76, 3)],
}
SMITH_OF_GROUP = {"Knight": "cav", "Scout": "cav", "Camel": "cav", "Archer": "archer",
                  "Cavalry Archer": "archer", "Skirmisher": "archer", "Gunpowder": "archer",
                  "Infantry": "inf", "Spear": "inf", "Eagle": "inf"}

ARCHETYPE_GROUP = {
    "Cavalry": "Knight", "Cavalry Archer": "Cavalry Archer", "Foot Archer": "Archer",
    "Archer": "Archer", "Infantry": "Infantry", "Siege": "Mangonel", "Elephant": "Knight",
    "Monk": "Monk", "Gunpowder": "Gunpowder", "Camel": "Camel", "Naval": "Galley",
}

RES_NAME = {"food": "Yiyecek", "wood": "Odun", "gold": "Altın", "stone": "Taş"}
RES_LOC = {"food": "yiyecekte", "wood": "odunda", "gold": "altında", "stone": "taşta"}


def ek_da(name):
    """Bulunma eki: 'Feodal Çağ' -> "Feodal Çağ'da", 'Kale Çağı' -> "Kale Çağı'nda"."""
    return f"{name}'nda" if name.endswith("ı") else f"{name}'da"


def ek_a(name):
    """Yönelme eki: 'Feodal Çağ' -> "Feodal Çağ'a", 'Kale Çağı' -> "Kale Çağı'na"."""
    return f"{name}'na" if name.endswith("ı") else f"{name}'a"


def bulunma(name):
    """Türkçe bulunma eki (ünlü uyumu ve sertleşmeyle): Değirmen -> Değirmende,
    Şehir Merkezi -> Şehir Merkezinde, Kışla -> Kışlada, Ahır -> Ahırda."""
    low = name.lower()
    vowels = [c for c in low if c in "aeıioöuü"]
    back = bool(vowels) and vowels[-1] in "aıou"
    if low[-1] in "aeıioöuü":
        # Tamlama ile biten isimler (…Merkezi, …Binası) kaynaştırma 'n' alır
        return name + ("nda" if back else "nde") if " " in name else name + ("da" if back else "de")
    hard = low[-1] in "çfhkpsşt"
    return name + (("ta" if back else "te") if hard else ("da" if back else "de"))


def sure(sec):
    sec = int(max(0, sec))
    return f"{sec // 60} dk {sec % 60} sn" if sec >= 60 else f"{sec} sn"


def load_kb():
    with open(KB_FILE, encoding="utf-8") as f:
        kb = json.load(f)
    with open(KNOWLEDGE_FILE, encoding="utf-8") as f:
        kn = json.load(f)
    return kb, kn


def fmt_time(ms):
    s = int(ms // 1000)
    return f"{s // 60:02d}:{s % 60:02d}"


@dataclass
class Tip:
    key: str
    text: str
    level: str = "info"   # info | warn | alert | enemy
    time_ms: int = 0


class TcQueue:
    """Şehir Merkezi kuyruğu: işler sırayla yapılır; köylü 25 sn, çağ 130-190 sn."""

    def __init__(self):
        self.end_ms = 0
        self.idle_total_ms = 0
        self.vill_done = []

    def add(self, at_ms, seconds):
        """İşi kuyruğa ekle; (başlama, bitiş) döndür."""
        if at_ms > self.end_ms:
            if self.end_ms > 0:
                self.idle_total_ms += at_ms - self.end_ms
            self.end_ms = at_ms
        start = self.end_ms
        self.end_ms += int(seconds * 1000)
        return start, self.end_ms

    def villager(self, at_ms):
        _, end = self.add(at_ms, 25)
        self.vill_done.append(end)

    def villagers_done(self, now):
        return sum(1 for t in self.vill_done if t <= now)

    def queued_ahead(self, now):
        return sum(1 for t in self.vill_done if t > now)


@dataclass
class EnemyState:
    number: int
    name: str
    civ: str
    age: int = 1
    age_start: dict = field(default_factory=dict)      # çağ teknolojisi -> araştırmanın başladığı an
    units: deque = field(default_factory=deque)        # (zaman, birim_id, adet) son 6 dk
    total: Counter = field(default_factory=Counter)
    buildings: Counter = field(default_factory=Counter)
    tc: TcQueue = field(default_factory=TcQueue)


class Advisor:
    RECENT_MS = 180_000     # "son 3 dakika"
    ARMY_MS = 360_000       # biriktirilen ordu için "son 6 dakika"

    def __init__(self, info, me_number, kb, kn, read_opponents=False):
        self.info = info
        self.me = me_number
        self.kb, self.kn = kb, kn
        self.read_opponents = read_opponents
        me = info.player(me_number)
        self.my_civ = kb["civs"].get(str(me.civ_id), {}) if me else {}
        self.my_civ_en = self.my_civ.get("en", "")

        self.time_ms = 0
        self.tc = TcQueue()
        self.vills_queued = 0
        self.units_queued = 0
        self.houses = 0
        self.tcs = 1
        self.buildings = Counter()
        self.researched = set()
        self.age = 1
        self.age_click_ms = {}      # çağ teknolojisine basıldığı an
        self.age_start_ms = {}      # kuyrukta sırası gelip araştırmanın başladığı an
        self._age_announced = set()
        self.army = deque()          # (zaman, birim_id, adet) kendi askerlerin, son 6 dk
        self.army_total = Counter()

        self.enemies = {}
        for p in info.enemies_of(me_number):
            self.enemies[p.number] = EnemyState(p.number, p.name, self.civ_name(p.number))

        self.tips = {}
        self.temp_tips = {}
        self.own_events = deque(maxlen=20)
        self.enemy_events = deque(maxlen=20)
        self.totals = {}
        self.hud = None
        self.hud_ms = -10**9
        self.bo_key = "scouts"

    # ------------------------------------------------------------ yardımcılar
    def name_of(self, kind, oid):
        return self.kb[kind].get(str(oid), {}).get("name", f"#{oid}")

    def civ_name(self, number):
        p = self.info.player(number)
        return self.kb["civs"].get(str(p.civ_id), {}).get("name", "?") if p else "?"

    def age_name(self, age):
        return self.name_of("techs", {2: 101, 3: 102, 4: 103}[age]) if age > 1 else "Karanlık Çağ"

    def _set(self, key, text, level="warn"):
        old = self.tips.get(key)
        self.tips[key] = Tip(key, text, level, old.time_ms if old and old.text == text else self.time_ms)

    def _clear(self, *keys):
        for k in keys:
            self.tips.pop(k, None)

    def _flash(self, key, text, level="enemy", seconds=60):
        if key not in self.temp_tips:
            self.temp_tips[key] = (Tip(key, text, level, self.time_ms), self.time_ms + seconds * 1000)

    def _own_event(self, text, level="info"):
        self.own_events.appendleft(Tip("", f"{fmt_time(self.time_ms)}  {text}", level, self.time_ms))

    def _enemy_event(self, text, level="enemy"):
        self.enemy_events.appendleft(Tip("", f"{fmt_time(self.time_ms)}  {text}", level, self.time_ms))

    def has_unit(self, uid):
        return uid in self.my_civ.get("units", [])

    def has_tech(self, tid):
        return tid not in self.my_civ.get("missing_techs", [])

    def unit_age(self, uid):
        return self.kb["units"].get(str(uid), {}).get("age") or 1

    def unit_group(self, uid):
        return self.kn["unit_categories"].get(str(uid))

    def category_label(self, cat):
        if cat in self.kn.get("category_tr", {}):
            return self.kn["category_tr"][cat]
        ids = self.kn["category_units"].get(cat)
        return self.name_of("units", ids[0]) if ids else cat

    def counter_ids(self, categories, limit=3):
        """Kategorileri, benim ırkımda bu çağda yapılabilen birim kimliklerine çevirir."""
        out = []
        for cat in categories:
            ids = self.kn["category_units"].get(cat, [])
            avail = [i for i in ids if self.has_unit(i)]
            now = [i for i in avail if self.unit_age(i) <= max(self.age, 2)]
            choice = now[-1] if now else (min(avail, key=self.unit_age) if avail else None)
            if choice is not None and choice not in out:
                out.append(choice)
            if len(out) >= limit:
                break
        return out

    def counter_units(self, categories, limit=3):
        return [self.name_of("units", i) for i in self.counter_ids(categories, limit)]

    def building_of(self, uid):
        b = self.kb["units"].get(str(uid), {}).get("building")
        return self.name_of("buildings", b) if b else None

    # ------------------------------------------------------------- canlı akış
    def set_hud(self, st):
        if st is not None and st.ok():
            self.hud, self.hud_ms = st, self.time_ms

    def hud_fresh(self):
        return self.hud is not None and self.time_ms - self.hud_ms <= 6000

    def my_army_now(self):
        """Şu anki asker sayın (kesin): ekrandaki nüfus - köylü sayısı. Ekran yoksa None."""
        if self.hud_fresh() and self.hud.pop is not None and self.hud.vills is not None:
            return max(0, self.hud.pop - self.hud.vills)
        return None

    def villager_count(self):
        if self.hud_fresh() and self.hud.villagers:
            return self.hud.villagers
        return 3 + self.tc.villagers_done(self.time_ms)

    def update(self, actions, time_ms, totals=None, hud=None):
        self.time_ms = time_ms
        if hud is not None:
            self.set_hud(hud)
        if totals:
            self.totals = totals
        for a in actions:
            if a.player == self.me:
                self._own(a)
            elif self.read_opponents and a.player in self.enemies:
                self._enemy(a)
        self._rules()

    def _own(self, a):
        d = a.data
        if a.kind == "QUEUE":
            uid, amt = d.get("unit_id"), int(d.get("amount", 1) or 1)
            self.units_queued += amt
            if uid in VILLAGER_IDS:
                self.vills_queued += amt
                for _ in range(amt):
                    self.tc.villager(a.time_ms)
            elif uid not in CIVILIAN_IDS:
                self.army.append((a.time_ms, uid, amt))
                self.army_total[uid] += amt
        elif a.kind == "BUILD":
            bid = d.get("building_id")
            self.buildings[bid] += 1
            if bid == HOUSE_ID:
                self.houses += 1
            elif bid == TC_ID:
                self.tcs += 1
        elif a.kind == "RESEARCH":
            tid = d.get("technology_id")
            if tid in self.researched:
                return
            self.researched.add(tid)
            if tid in AGE_TECHS:
                self.age_click_ms[tid] = a.time_ms
                ahead = self.tc.queued_ahead(a.time_ms)
                start, _ = self.tc.add(a.time_ms, AGE_RESEARCH_SEC[tid])
                self.age_start_ms[tid] = start
                age = self.name_of("techs", tid)
                if start - a.time_ms > 2000:
                    self._own_event(f"{age} sıraya alındı: önünde {ahead} köylü var, "
                                    f"~{sure((start - a.time_ms) / 1000)} sonra başlar.")
                else:
                    self._age_announced.add(("start", tid))
                    self._own_event(f"{age} araştırması başladı ({self.villager_count()} köylü).")
            elif tid in TC_TECH_SEC:
                self.tc.add(a.time_ms, TC_TECH_SEC[tid])

    def _enemy(self, a):
        e = self.enemies[a.player]
        d = a.data
        who = f"{e.name} ({e.civ})"
        if a.kind == "QUEUE":
            uid, amt = d.get("unit_id"), int(d.get("amount", 1) or 1)
            if uid in VILLAGER_IDS:
                for _ in range(amt):
                    e.tc.villager(a.time_ms)
            elif uid not in CIVILIAN_IDS:
                e.units.append((a.time_ms, uid, amt))
                e.total[uid] += amt
        elif a.kind == "RESEARCH":
            tid = d.get("technology_id")
            if tid in AGE_TECHS and tid not in e.age_start:
                start, _ = e.tc.add(a.time_ms, AGE_RESEARCH_SEC[tid])
                e.age_start[tid] = start
                age = self.name_of("techs", tid)
                self._enemy_event(f"{who} {age} araştırmasına başladı!", "alert")
                self._flash(f"enemy_age_{e.number}_{tid}",
                            f"RAKİP ÇAĞ ATLIYOR: {who} → {age} "
                            f"(~{sure(AGE_RESEARCH_SEC[tid] + (start - a.time_ms) / 1000)} sonra).",
                            "alert", seconds=AGE_RESEARCH_SEC[tid])
            elif tid in TC_TECH_SEC:
                e.tc.add(a.time_ms, TC_TECH_SEC[tid])
        elif a.kind == "BUILD":
            bid = d.get("building_id")
            e.buildings[bid] += 1
            if bid == CASTLE_ID:
                self._enemy_event(f"{who} KALE kuruyor!", "alert")
                self._flash(f"enemy_castle_{e.number}_{e.buildings[bid]}",
                            f"{who} KALE kuruyor! Bitmeden köylülerle ya da askerle durdur; "
                            f"bittiyse {self.siege_hint(castle=True)}.", "alert", seconds=60)
            elif bid == TOWER_ID and self.time_ms < 15 * 60000:
                self._enemy_event(f"{who} erken {self.name_of('buildings', TOWER_ID)} kuruyor!", "alert")
                self._flash(f"enemy_tower_{e.number}",
                            f"Kule baskısı olabilir: {who} erken {self.name_of('buildings', TOWER_ID)} "
                            f"kuruyor. Köylülerinle inşaatı engelle, kaynaklarını uzağa taşı.",
                            "alert", seconds=60)
            elif bid == TC_ID:
                self._enemy_event(f"{who} yeni {self.name_of('buildings', TC_ID)} kuruyor "
                                  f"(ekonomisini büyütüyor).", "enemy")
            elif bid in PRODUCTION_BUILDINGS and e.buildings[bid] <= 3:
                self._enemy_event(f"{who} {self.name_of('buildings', bid)} kuruyor.", "enemy")

    # ----------------------------------------------------------------- çağlar
    def _update_ages(self):
        # Kendi çağın: araştırma kuyrukta sırası gelince başlar, süresi bitince geçilir.
        for tid in sorted(self.age_start_ms):
            start = self.age_start_ms[tid]
            age = self.name_of("techs", tid)
            if self.time_ms >= start and ("start", tid) not in self._age_announced:
                self._age_announced.add(("start", tid))
                self._own_event(f"{age} araştırması başladı ({self.villager_count()} köylü).")
            if self.time_ms >= start + AGE_RESEARCH_SEC[tid] * 1000 and ("done", tid) not in self._age_announced:
                self._age_announced.add(("done", tid))
                self._own_event(f"Artık {ek_da(age)}sın.")
        self.age = 1 + sum(1 for tid, st in self.age_start_ms.items()
                           if self.time_ms >= st + AGE_RESEARCH_SEC[tid] * 1000)
        # Rakiplerin çağı
        for e in self.enemies.values():
            for tid, start in sorted(e.age_start.items()):
                new_age = AGE_TECHS[tid]
                if e.age < new_age and self.time_ms >= start + AGE_RESEARCH_SEC[tid] * 1000:
                    e.age = new_age
                    age = self.name_of("techs", tid)
                    self._enemy_event(f"{e.name} ({e.civ}) artık {ek_da(age)}.", "enemy")
                    self._flash(f"enemy_age_done_{e.number}_{tid}",
                                f"{e.name} ({e.civ}) {ek_a(age)} geçti.", "enemy", seconds=45)

    def age_progress(self):
        """Kendi çağ durumun: 'Feodal Çağ araştırılıyor (40 sn kaldı)' gibi."""
        for tid in sorted(self.age_start_ms, reverse=True):
            start = self.age_start_ms[tid]
            end = start + AGE_RESEARCH_SEC[tid] * 1000
            if self.time_ms < end:
                age = self.name_of("techs", tid)
                if self.time_ms < start:
                    return f"{age} sırada ({sure((start - self.time_ms) / 1000)} sonra başlar)"
                return f"{age} araştırılıyor ({sure((end - self.time_ms) / 1000)} kaldı)"
        return None

    # ----------------------------------------------------------------- ordular
    @staticmethod
    def _trim(dq, now, window):
        while dq and now - dq[0][0] > window:
            dq.popleft()

    def _groups(self, entries, since_ms):
        g = Counter()
        for t, uid, amt in entries:
            if t >= since_ms:
                g[self.unit_group(uid) or f"u:{uid}"] += amt
        return g

    def group_label(self, g):
        if g.startswith("u:"):
            return self.name_of("units", g[2:])
        return self.kn.get("category_labels", {}).get(g, g)

    def counters_for_group(self, g):
        """Bir rakip grubuna karşı (birim kimlikleri, ipucu)."""
        if g.startswith("u:"):
            u = self.kb["units"].get(g[2:], {})
            return self.counter_ids(u.get("weak", [])), ""
        c = self.kn["category_counters"].get(g, {})
        return self.counter_ids(c.get("build", [])), c.get("tip", "")

    def siege_hint(self, castle=False):
        """Bina yıkmak için ırkında olan en uygun kuşatma birimi."""
        if castle or self.age >= 4:
            for uid in (331, 36):
                if self.has_unit(uid) or uid == 331:
                    return f"{self.name_of('units', uid)} ile menzil dışından yık"
        for uid in (548, 422, 1258):
            if self.has_unit(uid) and self.unit_age(uid) <= max(self.age, 3):
                b = self.building_of(uid)
                return f"{self.name_of('units', uid)} üret" + (f" ({b})" if b else "")
        return "kuşatma birimleriyle yık"

    def enemy_view(self):
        out = []
        for e in self.enemies.values():
            self._trim(e.units, self.time_ms, self.ARMY_MS)
            recent = self._groups(e.units, self.time_ms - self.RECENT_MS)
            army = [(self.group_label(g), n) for g, n in recent.most_common(4)]
            notable = [(self.name_of("buildings", b), n) for b, n in e.buildings.items()
                       if b in PRODUCTION_BUILDINGS + (CASTLE_ID, TOWER_ID, TC_ID)]
            age_txt = self.age_name(e.age)
            pending = [t for t in e.age_start if AGE_TECHS[t] > e.age]
            if pending:
                t = max(pending)
                left = (e.age_start[t] + AGE_RESEARCH_SEC[t] * 1000 - self.time_ms) / 1000
                age_txt += f" → {self.name_of('techs', t)} ({sure(left)})"
            out.append({"name": e.name, "civ": e.civ, "age": age_txt,
                        "villagers": 3 + e.tc.villagers_done(self.time_ms), "army": army,
                        "army6": sum(n for _, _, n in e.units), "buildings": notable,
                        "total_army": sum(e.total.values())})
        return out

    def counter_advice(self):
        """Irkım sekmesi: rakibe karşı ne basmalı. Canlı ordu bilgisi varsa önce o."""
        out = []
        for e in self.enemies.values():
            p = self.info.player(e.number)
            civ = self.kb["civs"].get(str(p.civ_id), {})
            if self.read_opponents:
                self._trim(e.units, self.time_ms, self.ARMY_MS)
                groups = self._groups(e.units, self.time_ms - self.ARMY_MS)
                if groups and groups.most_common(1)[0][1] >= 3:
                    g, n = groups.most_common(1)[0]
                    ids, tip = self.counters_for_group(g)
                    out.append({"title": f"{e.civ}: son 6 dakikada {n} {self.group_label(g)}",
                                "units": self._with_building(ids), "tip": tip, "live": True})
                    continue
            for t in archetypes(civ.get("description_en", ""))[:2]:
                g = ARCHETYPE_GROUP.get(t)
                if g:
                    ids, _ = self.counters_for_group(g)
                    out.append({"title": f"{e.civ} ({type_line(civ)})",
                                "units": self._with_building(ids),
                                "tip": self.kn["archetype_counters"].get(t, ""), "live": False})
                    break
            if civ.get("unique_units"):
                u = self.kb["units"].get(str(civ["unique_units"][0]), {})
                ids = self.counter_ids(u.get("weak", []))
                if ids:
                    out.append({"title": f"Özgün birimi {u.get('name')} gelirse",
                                "units": self._with_building(ids), "tip": "", "live": False})
        return out

    def _with_building(self, ids):
        out = []
        for i in ids:
            b = self.building_of(i)
            out.append(self.name_of("units", i) + (f" ({b})" if b else ""))
        return out

    # ----------------------------------------------------------------- kurallar
    def _rules(self):
        self._update_ages()
        self._trim(self.army, self.time_ms, self.ARMY_MS)
        civ_en = self.my_civ_en
        tc = self.name_of("buildings", TC_ID)
        now = self.time_ms

        # 1) Şehir Merkezi boşta mı? (tek merkezli erken oyun)
        if self.tcs == 1 and self.age < 3 and self.tc.end_ms > 0 and now - self.tc.end_ms > 4000:
            idle_now = now - self.tc.end_ms
            total = int((self.tc.idle_total_ms + idle_now) // 1000)
            self._set("tc_idle", f"{tc} BOŞ ({int(idle_now // 1000)} sn)! Köylü üret. "
                                 f"Toplam kayıp: {total} sn", "alert")
        else:
            self._clear("tc_idle")

        # 2) Ev
        if civ_en not in NO_HOUSE_CIVS and self.info.population > 0:
            if self.hud_fresh() and self.hud.pop is not None and self.hud.pop_cap:
                pop, cap, label = self.hud.pop, self.hud.pop_cap, "Nüfus"
            else:
                pop = 4 + self.units_queued
                cap = min(self.info.population, 5 * self.tcs + 5 * self.houses)
                label = "Tahmini nüfus"
            margin = 2 if self.age == 1 else (4 if self.age == 2 else 8)
            if cap < self.info.population and cap - pop <= margin:
                need = 1 if self.age == 1 else (2 if self.age == 2 else 3)
                self._set("house", f"EV KUR! {label} {pop}/{cap}. {need} ev daha yap.", "alert")
            else:
                self._clear("house")
        else:
            self._clear("house")

        # 3) Çağ atlamak için bina şartı
        for tid, req in self.kn["age_requirements"].items():
            if tid.startswith("_"):
                continue
            tid = int(tid)
            prev = {101: None, 102: 101, 103: 102}[tid]
            in_age = (prev is None and self.age == 1) or (prev in self.age_start_ms and self.age == AGE_TECHS[prev])
            if not in_age or tid in self.age_click_ms or civ_en in NO_AGE_REQ_CIVS:
                self._clear(f"agereq{tid}")
                continue
            have = sum(self.buildings[b] for b in req["buildings"])
            vils = self.villager_count()
            near = (tid == 101 and vils >= 17) or (tid == 102 and vils >= 24) or (tid == 103 and vils >= 40)
            if near and have < req["need"]:
                names = ", ".join(self.name_of("buildings", b) for b in req["buildings"][:4])
                self._set(f"agereq{tid}", f"{self.name_of('techs', tid)} için {req['need'] - have} "
                                          f"bina daha kur ({names}).", "warn")
            else:
                self._clear(f"agereq{tid}")

        # 4) Dokuma Tezgahı
        if 101 not in self.age_click_ms and 22 not in self.researched and self.villager_count() >= 19:
            self._set("loom", f"Köylülerini güçlendir: {bulunma(tc)} "
                              f"{self.name_of('techs', 22)} araştır (çağ atlamadan önce).", "info")
        else:
            self._clear("loom")

        # 5) Bina geliştirmeleri (Değirmen, Kereste Kampı, Maden Kampı, Şehir Merkezi)
        self._eco_upgrades()

        # 6) Ekran verisiyle ekonomi
        self._hud_rules()

        # 7) Köylü üretimi (birden çok merkezde)
        if self.tcs >= 2 and self.age >= 3 and self.villager_count() < 90:
            made = sum(1 for t in self.tc.vill_done if now - 120_000 <= t <= now)
            if made < self.tcs * 3:
                self._set("vill_rate", f"Köylü üretimi yavaşladı (son 2 dk: {made}). "
                                       f"{self.tcs} {tc}nden de sürekli köylü üret; hedef 100+ köylü.", "warn")
            else:
                self._clear("vill_rate")
        else:
            self._clear("vill_rate")

        # 8) Ekonomiyi büyüt: Kale Çağı'nda ek Şehir Merkezi
        castle_since = now - self.age_start_ms.get(102, now) - AGE_RESEARCH_SEC[102] * 1000
        if self.age == 3 and self.tcs < 3 and 0 <= castle_since < 8 * 60000 and self.villager_count() < 70:
            self._set("more_tc", f"Ekonomini büyüt: {3 - self.tcs} {tc} daha kur "
                                 f"(275 odun + 100 taş). Taşın yoksa 3-4 köylüyü taşa gönder.", "info")
        else:
            self._clear("more_tc")

        # 9) Askeri bina
        feudal_since = now - self.age_start_ms.get(101, now) - AGE_RESEARCH_SEC[101] * 1000
        if self.age >= 2 and feudal_since > 60_000 and not any(self.buildings[b] for b in MILITARY_BUILDINGS):
            self._set("mil_building", "Askeri bina kur: " + self._suggest_production(), "warn")
        else:
            self._clear("mil_building")

        # 10) Demirci geliştirmeleri
        self._smith_upgrades()

        # 11) Kazanmak için bina yıkıcı birim
        has_siege = any(uid in SIEGE_IDS for uid in self.army_total)
        imp_since = now - self.age_start_ms.get(103, now) - AGE_RESEARCH_SEC[103] * 1000
        if self.age >= 3 and castle_since > 3 * 60000 and not has_siege:
            self._set("siege", "Kazanmak için bina yıkıcı birim üret: " + self.siege_hint()
                               + ". Askerlerin korurken rakibin Şehir Merkezini ve askeri binalarını yık.",
                      "warn")
        elif self.age >= 4 and imp_since > 3 * 60000 and not any(u in (331, 42, 36) for u in self.army_total):
            self._set("siege", "Rakip kalelerini ve kulelerini " + self.siege_hint(castle=True) + ".", "warn")
        else:
            self._clear("siege")

        # 12) Rakip ordusu ve savaş durumu
        self._war_rules()

        # 13) Kaynak biriktirme (ekran verisi yoksa kayıttaki toplamdan)
        my_total = self.totals.get(self.me)
        if not self.hud_fresh() and my_total is not None and now > 300_000 and my_total > 1500:
            self._set("float", f"Elinde ~{my_total} kaynak birikmiş. Harca: üretim, bina ya da geliştirme!",
                      "warn")
        else:
            self._clear("float")

    def _suggest_production(self):
        """Rakibe göre hangi askeri binanın kurulacağı."""
        for adv in self.counter_advice()[:1]:
            if adv["units"]:
                return f"{adv['units'][0]} üretmek için ({adv['title']})."
        return "Kışla, Okçuluk Binası ya da Ahır; rakibinin ordusuna göre seç."

    def _eco_upgrades(self):
        reached = {2: 101, 3: 102, 4: 103}
        workers = self.hud.workers if self.hud_fresh() else {}
        for key, (phrase, techs) in ECO_GROUPS.items():
            if key == "gold" and workers.get("gold", 0) < 3 and self.age < 3:
                self._clear(f"eco_{key}")
                continue
            if key == "stone" and workers.get("stone", 0) < 3:
                self._clear(f"eco_{key}")
                continue
            missing = []
            for tid, age in techs:
                if self.age < age or tid in self.researched or not self.has_tech(tid):
                    continue
                st = self.age_start_ms.get(reached[age])
                # o çağa geçtikten 60 sn sonra hatırlat
                if st is not None and self.time_ms - st - AGE_RESEARCH_SEC[reached[age]] * 1000 > 60_000:
                    missing.append(self.name_of("techs", tid))
            if missing:
                self._set(f"eco_{key}", f"{phrase}: {', '.join(missing)}.", "warn")
            else:
                self._clear(f"eco_{key}")

    def _smith_upgrades(self):
        if self.age < 2 or not self.army:
            self._clear("smith")
            return
        kinds = Counter()
        for _, uid, amt in self.army:
            k = SMITH_OF_GROUP.get(self.unit_group(uid))
            if k:
                kinds[k] += amt
        if not kinds or kinds.most_common(1)[0][1] < 6:
            self._clear("smith")
            return
        kind = kinds.most_common(1)[0][0]
        missing = [self.name_of("techs", t) for t, age in SMITH_GROUPS[kind]
                   if age <= self.age and t not in self.researched and self.has_tech(t)]
        if missing:
            label = {"cav": "süvarilerini", "archer": "okçularını", "inf": "piyadelerini"}[kind]
            self._set("smith", f"Demircide {label} geliştir: {', '.join(missing[:3])}.", "warn")
        else:
            self._clear("smith")

    def _war_rules(self):
        if not self.read_opponents or not self.enemies:
            self._clear("enemy_army", "army_compare")
            return
        now = self.time_ms
        mine = sum(n for t, _, n in self.army if now - t <= self.ARMY_MS)
        best, theirs_total = None, 0
        for e in self.enemies.values():
            self._trim(e.units, now, self.ARMY_MS)
            g = self._groups(e.units, now - self.ARMY_MS)
            theirs_total += sum(g.values())
            if g:
                top, n = g.most_common(1)[0]
                if best is None or n > best[2]:
                    best = (e, top, n, g)
        early = now < 12 * 60000
        if best and best[2] >= (3 if early else 8):
            e, top, n, g = best
            ids, tip = self.counters_for_group(top)
            want = max(3, n)
            lines = []
            for i in ids[:2]:
                b = self.building_of(i)
                lines.append(f"{want} {self.name_of('units', i)}" + (f" ({b})" if b else ""))
            mix = ", ".join(f"{c} {self.group_label(k)}" for k, c in g.most_common(3))
            head = "Erken saldırı gelebilir" if early else "Rakip asker biriktiriyor"
            now_army = self.my_army_now()
            mine_txt = f" Senin şu anki ordun: {now_army} asker." if now_army is not None else ""
            self._set("enemy_army", f"{head}: {e.name} ({e.civ}) son 6 dk'da {mix}. "
                                    f"Buna karşı güçlü olursun: {' + '.join(lines) or '-'}.{mine_txt} {tip}",
                      "enemy")
        else:
            self._clear("enemy_army")

        if theirs_total >= 8 or mine >= 8:
            if mine < 0.6 * theirs_total:
                self._set("army_compare", f"Rakip senden çok asker üretiyor (son 6 dk'da sen {mine}, rakip {theirs_total}). "
                                          f"Üretim binası ekle; sur ve kulelerinin arkasında savun.",
                          "alert")
            elif mine >= 15 and mine > 1.4 * theirs_total and self.age >= 3:
                self._set("army_compare", f"Rakipten çok asker üretiyorsun (son 6 dk'da sen {mine}, rakip {theirs_total}). "
                                          f"Saldırı zamanı: {self.siege_hint()}, "
                                          f"önce {self.name_of('buildings', TC_ID)}ni hedefle.", "info")
            else:
                self._clear("army_compare")
        else:
            self._clear("army_compare")

    # Çağa ve açılış planına göre hedef köylü dağılımı (yüzde)
    TARGET_SPLIT = {
        (1, "any"):         {"food": 65, "wood": 35, "gold": 0, "stone": 0},
        (2, "scouts"):      {"food": 50, "wood": 40, "gold": 10, "stone": 0},
        (2, "archers"):     {"food": 35, "wood": 40, "gold": 25, "stone": 0},
        (2, "fast_castle"): {"food": 55, "wood": 30, "gold": 15, "stone": 0},
        (2, "water"):       {"food": 45, "wood": 45, "gold": 10, "stone": 0},
        (3, "any"):         {"food": 45, "wood": 30, "gold": 20, "stone": 5},
        (4, "any"):         {"food": 40, "wood": 25, "gold": 30, "stone": 5},
    }

    def target_split(self):
        return (self.TARGET_SPLIT.get((self.age, self.bo_key))
                or self.TARGET_SPLIT.get((self.age, "any"))
                or self.TARGET_SPLIT[(2, "scouts")])

    FARM_WOOD = 60   # bir tarlanın odun maliyeti

    def tarla_plani(self, k):
        """k tarla kurmak için odun stoğuna göre ne yapılmalı.

        Odun yetiyorsa tarla kur; kısmen yetiyorsa yettiği kadar kur, gerisi için
        önce odun topla; hiç yetmiyorsa önce odun biriktir, sonra tarla kur."""
        farm = self.name_of("buildings", FARM_ID).lower()
        wood = self.hud.stock.get("wood", 0) if self.hud_fresh() else None
        need = self.FARM_WOOD * k
        if wood is None or wood >= need:
            return f"{k} {farm} kur (tarla başı {self.FARM_WOOD} odun)"
        can = wood // self.FARM_WOOD
        if can >= 1:
            return (f"odunun {can} tarlaya yetiyor ({wood} odun): şimdi {can} {farm} kur, "
                    f"{need - can * self.FARM_WOOD} odun daha birikince kalan {k - can} tarlayı kur")
        return f"önce odun biriktir: {k} tarla için {need} odun gerekiyor, sende {wood} var"

    def _move_advice(self, over, under, k):
        """'Odunda çok köylü var, 3 tanesiyle tarla kur' gibi somut öneri."""
        if under == "food":
            if self.age >= 2 or self.time_ms > 11 * 60000:
                wood = self.hud.stock.get("wood", 0)
                if wood < self.FARM_WOOD * k:
                    # Tarla için odun yok: köylüleri odundan çekmek yerine önce odun biriksin
                    head = f"{RES_LOC[over].capitalize()} çok köylü var ({self.hud.workers.get(over, 0)})"
                    if over == "wood":
                        return (f"{head}, ama odun stoğun az. Şimdilik odunda kalsınlar; "
                                f"{self.tarla_plani(k)}. Tarlalar hazır oldukça köylüleri kaydır.")
                    return (f"{head}. {k} tanesini yiyeceğe kaydırmak için tarla gerekiyor; "
                            f"{self.tarla_plani(k)}.")
                do = f"{k} tanesiyle {self.name_of('buildings', FARM_ID).lower()} kur (her biri 60 odun)"
            else:
                do = f"{k} tanesini koyuna, yaban domuzuna ya da böğürtlene gönder"
        elif under == "wood":
            do = f"{k} tanesini oduna gönder ({self.name_of('buildings', 562)} yakınına)"
        elif under == "gold":
            do = f"{k} tanesini altına gönder (yanında {self.name_of('buildings', 584)} yoksa kur)"
        else:
            do = f"{k} tanesini taşa gönder"
        return f"{RES_LOC[over].capitalize()} çok köylü var ({self.hud.workers.get(over, 0)}). {do}."

    def _hud_rules(self):
        keys = ("idle_vils", "split", "low_wood", "low_food", "age_ready", "hud_float", "farms")
        if not self.hud_fresh():
            self._clear(*keys)
            return
        h = self.hud

        if h.idle:
            self._set("idle_vils", f"{h.idle} köylü BOŞTA! Nokta tuşuyla bul ve işe gönder.", "alert")
        else:
            self._clear("idle_vils")

        total = sum(h.workers.values())
        if total >= 8 and len(h.workers) >= 3:
            target = self.target_split()
            diff = {r: h.workers.get(r, 0) - target[r] * total / 100 for r in target}
            over = max(diff, key=diff.get)
            under = min(diff, key=diff.get)
            move = int(min(diff[over], -diff[under]))
            if move >= max(2, total // 10):
                self._set("split", self._move_advice(over, under, move), "warn")
                split_farm = under == "food" and (self.age >= 2 or self.time_ms > 11 * 60000)
            else:
                self._clear("split")
                split_farm = False
        else:
            self._clear("split")
            split_farm = False

        # Tarla sayısı: Feodal Çağ'dan sonra yiyecek köylüleri tarlaya geçer
        food_w = h.workers.get("food", 0)
        farms = self.buildings[FARM_ID]
        # Aynı tarla önerisi köylü dağılımı uyarısında zaten varsa tekrarlama
        if self.age >= 2 and self.time_ms > 12 * 60000 and food_w - farms >= 4 and not split_farm:
            need = food_w - farms
            self._set("farms", f"Yiyecek köylün {food_w}, tarlan {farms}: {self.tarla_plani(need)}. "
                               f"Koyun ve böğürtlen bitince köylülerin boşta kalmasın.", "warn")
        else:
            self._clear("farms")

        wood = h.stock.get("wood")
        if wood is not None and wood < 75 and h.workers.get("wood", 0) < 4 and self.time_ms > 120_000:
            self._set("low_wood", f"Odun azalıyor ({wood}), odunda sadece "
                                  f"{h.workers.get('wood', 0)} köylü var. 2-3 köylüyü oduna gönder.", "warn")
        else:
            self._clear("low_wood")
        food = h.stock.get("food")
        if food is not None and food < 50 and self.age >= 2:
            if h.stock.get("wood", 0) < self.FARM_WOOD:
                self._set("low_food", f"Yiyecek tükeniyor ({food}) ve tarla için odunun yok "
                                      f"({h.stock.get('wood', 0)}): önce odun biriktir, sonra "
                                      f"{self.name_of('buildings', FARM_ID).lower()} kur.", "warn")
            else:
                self._set("low_food", f"Yiyecek tükeniyor ({food}): "
                                      f"{self.name_of('buildings', FARM_ID).lower()} kur ya da "
                                      f"{bulunma(self.name_of('buildings', 68))} tarla yenile.", "warn")
        else:
            self._clear("low_food")

        ready = None
        food, gold = h.stock.get("food", 0), h.stock.get("gold", 0)
        if self.age == 1 and 101 not in self.age_click_ms and food >= 500:
            ready = f"{self.name_of('techs', 101)} için 500 yiyecek hazır."
        elif self.age == 2 and 102 not in self.age_click_ms and food >= 800 and gold >= 200:
            ready = f"{self.name_of('techs', 102)} için 800 yiyecek ve 200 altın hazır."
        elif self.age == 3 and 103 not in self.age_click_ms and food >= 1000 and gold >= 800:
            ready = f"{self.name_of('techs', 103)} için 1000 yiyecek ve 800 altın hazır."
        if ready:
            self._set("age_ready", ready + " Çağ atlamayı düşün.", "info")
        else:
            self._clear("age_ready")

        floating = {r: v for r, v in h.stock.items() if v >= 700 and r != "stone"}
        if floating and self.time_ms > 300_000:
            parts = ", ".join(f"{v} {RES_NAME[r].lower()}" for r, v in floating.items())
            self._set("hud_float", f"Kaynak birikiyor ({parts}). Harca: üretim binası, "
                                   f"{self.name_of('buildings', TC_ID)} ya da geliştirme!", "warn")
        else:
            self._clear("hud_float")

    def active_tips(self):
        order = {"alert": 0, "enemy": 1, "warn": 2, "info": 3}
        for k, (_tip, until) in list(self.temp_tips.items()):
            if self.time_ms >= until:
                del self.temp_tips[k]
        tips = list(self.tips.values()) + [tip for tip, _ in self.temp_tips.values()]
        return sorted(tips, key=lambda x: order.get(x.level, 9))


# ---------------------------------------------------------------- maç başı kartı
def archetypes(desc_en):
    """İngilizce açıklamanın ilk satırından ırk tipleri: 'Cavalry and Naval civilization'."""
    first = (desc_en or "").split("\n", 1)[0]
    m = re.match(r"(.*?) civilization", first)
    if not m:
        return []
    return [p.strip() for p in re.split(r",| and ", m.group(1)) if p.strip()]


def type_line(civ):
    """Türkçe açıklamanın ilk satırı: 'Süvari medeniyeti'."""
    return (civ.get("description") or "").split("\n", 1)[0].strip()


def parse_description(desc):
    """Oyunun (Türkçe ya da İngilizce) ırk açıklamasını bölümlere ayırır."""
    out = {"bonuses": [], "unique_unit": "", "unique_techs": [], "team_bonus": ""}
    section = "bonuses"
    for line in desc.splitlines()[1:]:
        l = line.strip()
        if not l:
            continue
        if l.endswith(":"):
            low = l.lower()
            if "takım" in low or "team" in low:
                section = "team_bonus"
            elif "teknoloji" in low or "tech" in low:
                section = "unique_techs"
            elif "birim" in low or "unit" in low:
                section = "unique_unit"
            continue
        l = l.lstrip("•").strip()
        if section == "team_bonus":
            out["team_bonus"] = (out["team_bonus"] + " " + l).strip()
        elif section == "unique_unit":
            out["unique_unit"] = (out["unique_unit"] + " " + l).strip()
        else:
            out[section].append(l)
    return out


def start_card(info, me_number, kb, kn):
    me = info.player(me_number)
    my = kb["civs"].get(str(me.civ_id), {}) if me else {}
    mp = kb["maps"].get(str(info.map_id), {})
    map_kn = kn["maps"].get(mp.get("const") or "", kn["maps"]["_default"])

    sec = parse_description(my.get("description", ""))
    missing = [kb["units"][str(u)]["name"] for u in my.get("missing_units", [])
               if str(u) in kb["units"]][:6]
    card = {
        "title": f"{my.get('name', '?')} • {mp.get('name', 'Harita')}",
        "civ": my.get("name", "?"),
        "map_name": mp.get("name", "Harita"),
        "type": type_line(my),
        "bonuses": sec["bonuses"][:6],
        "unique_unit": sec["unique_unit"],
        "unique_techs": sec["unique_techs"],
        "team_bonus": sec["team_bonus"],
        "missing": missing,
        "map_tip": map_kn["tip"],
    }

    my_types = archetypes(my.get("description_en", ""))
    bo_key = map_kn.get("build", "scouts")
    if bo_key != "water":
        for t in my_types:
            if t in kn["archetype_build"]:
                bo_key = kn["archetype_build"][t]
                break
        if map_kn.get("build") == "fast_castle" and bo_key in ("scouts", "archers"):
            bo_key = "fast_castle"
    bo = kn["build_orders"][bo_key]
    card["bo_key"] = bo_key
    card["build_name"] = bo["name"]
    card["build_steps"] = bo["steps"]
    return card
