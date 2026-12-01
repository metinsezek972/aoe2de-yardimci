"""Maç analiz motoru: bir .aoe2record dosyasından oyuncu bazında istatistik çıkarır.

Bitmiş maçın tekrarını analiz eder; oyunun kendi tekrar izleme ekranı da
bütün oyuncuların komutlarını gösterdiği için bu dereceli maçlarda da serbesttir.

Kayıt ölümleri yazmaz; o yüzden bütün sayılar ÜRETİM ve KOMUT temellidir.
"Bölge" analizi (destek, savunma, baskı) oyuncuların komut verdiği
koordinatlardan yapılır ve yaklaşıktır.
"""
import hashlib
import io
import json
import math
import os
import statistics
from collections import Counter, defaultdict

from mgz import fast

from aoe2helper.advisor import (AGE_RESEARCH_SEC, AGE_TECHS, CIVILIAN_IDS, SIEGE_IDS,
                                TC_TECH_SEC, VILLAGER_IDS, TcQueue, archetypes, load_kb,
                                type_line)
from aoe2helper.recparser import _operation, read_header

ANALIZ_SURUMU = 3
VERI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "veri", "maclar")

ECO_TECHS = {22, 213, 249, 14, 13, 12, 202, 203, 221, 55, 182, 278, 279, 8, 280}
SMITH_TECHS = {67, 68, 75, 81, 82, 80, 74, 76, 77, 199, 200, 201, 211, 212, 219}
MOVE_KINDS = {"MOVE", "ORDER", "DE_ATTACK_MOVE", "PATROL", "FOLLOW", "GUARD"}
BASE_RADIUS = 22          # karo: bir üssün çevresi sayılan yarıçap
KEY_BUILDINGS = {70: "Ev", 109: "Şehir Merkezi", 12: "Kışla", 87: "Okçuluk Binası",
                 101: "Ahır", 49: "Kuşatma Atölyesi", 104: "Manastır", 82: "Kale",
                 79: "Gözcü Kulesi", 103: "Demirci", 84: "Market", 209: "Üniversite",
                 45: "Rıhtım", 50: "Tarla"}


def mac_id(path):
    st = os.stat(path)
    return hashlib.sha1(f"{os.path.basename(path)}|{st.st_size}".encode()).hexdigest()[:16]


def _all_actions(path, header_len):
    """Kayıttaki bütün komutlar: (zaman_ms, tür, veri)."""
    with open(path, "rb") as f:
        data = f.read()
    s = io.BytesIO(data)
    s.seek(header_len)
    fast.meta(s)
    t, out = 0, []
    while True:
        try:
            op, payload = _operation(s)
        except Exception:
            break
        if op == fast.Operation.SYNC:
            t += payload[0]
        elif op == fast.Operation.ACTION:
            atype, d = payload
            if atype is None:
                continue
            out.append((t, atype.name, d))
    return t, out


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def analiz_et(path, kb=None, kn=None):
    kb, kn = (kb, kn) if kb else load_kb()
    info, header_len = read_header(path)
    duration_ms, actions = _all_actions(path, header_len)
    players = {p.number: p for p in info.players}
    name_of = lambda kind, i: kb[kind].get(str(i), {}).get("name", f"#{i}")
    group_label = kn.get("category_labels", {})

    st = {n: {
        "tc": TcQueue(), "age_click": {}, "age_start": {}, "techs": [], "researched": set(),
        "units": [], "buildings": [], "walls": 0, "bell": 0, "actions": 0,
        "moves": [], "resign": None, "tribute_out": 0, "market": 0,
    } for n in players}

    for t, kind, d in actions:
        n = d.get("player_id")
        if n not in st:
            continue
        s = st[n]
        if kind not in ("GAME", "WORK", "AI_ORDER", "SPECIAL"):
            s["actions"] += 1
        if kind in ("DE_QUEUE", "QUEUE", "MAKE"):
            uid, amt = d.get("unit_id"), int(d.get("amount", 1) or 1)
            for _ in range(amt):
                if uid in VILLAGER_IDS:
                    s["tc"].villager(t)
                else:
                    s["units"].append((t, uid))
        elif kind == "RESEARCH":
            tid = d.get("technology_id")
            if tid in s["researched"]:
                continue
            s["researched"].add(tid)
            if tid in AGE_TECHS:
                s["age_click"][tid] = t
                start, _ = s["tc"].add(t, AGE_RESEARCH_SEC[tid])
                s["age_start"][tid] = start
            elif tid in TC_TECH_SEC:
                s["tc"].add(t, TC_TECH_SEC[tid])
            s["techs"].append((t, tid))
        elif kind == "BUILD":
            s["buildings"].append((t, d.get("building_id"), d.get("x"), d.get("y")))
        elif kind == "WALL":
            s["walls"] += 1
        elif kind == "TOWN_BELL":
            s["bell"] += 1
        elif kind == "RESIGN":
            s["resign"] = s["resign"] or t
        elif kind == "DE_TRIBUTE":
            s["tribute_out"] += sum(float(d.get(r, 0) or 0) for r in ("food", "wood", "gold", "stone"))
        elif kind in ("BUY", "SELL"):
            s["market"] += 1
        if kind in MOVE_KINDS and d.get("x") is not None and d.get("y") is not None:
            x, y = float(d["x"]), float(d["y"])
            if 0 <= x < 500 and 0 <= y < 500:
                s["moves"].append((t, x, y, len(d.get("object_ids") or [])))

    # --- üs konumları: ilk 10 dakikadaki inşaatların ortası
    bases = {}
    for n, s in st.items():
        pts = [(x, y) for t, b, x, y in s["buildings"] if t < 600_000 and x is not None]
        if len(pts) >= 3:
            bases[n] = (statistics.median(p[0] for p in pts), statistics.median(p[1] for p in pts))

    def region(x, y):
        best, bd = None, BASE_RADIUS
        for n, c in bases.items():
            d = _dist((x, y), c)
            if d < bd:
                best, bd = n, d
        return best

    def team_of(n):
        return players[n].team

    def enemies(n):
        me = players[n]
        return [m for m in players if m != n and (me.team == 1 or players[m].team != me.team)]

    def allies(n):
        me = players[n]
        return [] if me.team == 1 else [m for m in players if m != n and players[m].team == me.team]

    # Bölgeye göre dakikalık komut sayıları: region_counts[oyuncu][dakika][hedef_üs]
    region_counts = {n: defaultdict(Counter) for n in st}
    for n, s in st.items():
        for t, x, y, cnt in s["moves"]:
            r = region(x, y)
            region_counts[n][int(t // 60000)][r if r is not None else "orta"] += 1

    # Baskı: rakiplerin bir oyuncunun üssüne verdiği komutlar
    pressure = {n: Counter() for n in st}           # dakika -> rakip komut sayısı
    for n in st:
        for e in enemies(n):
            for m, c in region_counts[e].items():
                if c.get(n):
                    pressure[n][m] += c[n]

    minutes = max(1, int(duration_ms // 60000) + 1)
    result = winner(info, st, players)

    out_players = []
    for n, p in players.items():
        s = st[n]
        civ = kb["civs"].get(str(p.civ_id), {})
        reached = {}
        for tid, start in s["age_start"].items():
            reached[tid] = start + AGE_RESEARCH_SEC[tid] * 1000
        vill_done = sorted(s["tc"].vill_done)
        vills_at = {str(m): 3 + sum(1 for x in vill_done if x <= m * 60000) for m in (5, 10, 15, 20, 25, 30)}
        idle_until = reached.get(102, min(duration_ms, 20 * 60000))
        idle_s = _tc_idle(s["tc"], idle_until)

        groups = Counter()
        timeline = defaultdict(Counter)
        first_mil = None
        siege = 0
        for t, uid in s["units"]:
            if uid in CIVILIAN_IDS:
                continue
            g = kn["unit_categories"].get(str(uid))
            label = group_label.get(g) if g else name_of("units", uid)
            groups[label] += 1
            timeline[int(t // 300000) * 5][label] += 1
            first_mil = first_mil if first_mil is not None else t
            if uid in SIEGE_IDS:
                siege += 1

        bcount = Counter()
        for t, b, x, y in s["buildings"]:
            if b in KEY_BUILDINGS:
                bcount[KEY_BUILDINGS[b]] += 1

        # Takım: destek ve savunma
        support = []
        for a in allies(n):
            for m, pr in sorted(pressure[a].items()):
                if pr < 8:
                    continue
                helped = sum(region_counts[n][mm].get(a, 0) for mm in (m, m + 1, m + 2))
                support.append({"dakika": m, "arkadas": players[a].name, "rakip_komut": pr,
                                "senin_komutun": helped})
        attacks_on_me = [{"dakika": m, "rakip_komut": c} for m, c in sorted(pressure[n].items()) if c >= 8]
        my_attacks = Counter()
        for m, c in region_counts[n].items():
            for target, k in c.items():
                if target != "orta" and target in enemies(n):
                    my_attacks[m] += k
        # İlk 4 dakikadaki komutlar genelde keşif (Gözcü Süvari); saldırı sayma
        first_attack = min((m for m, k in my_attacks.items() if k >= 5 and m >= 4), default=None)

        out_players.append({
            "numara": n, "isim": p.name, "yapay_zeka": p.is_ai, "takim": p.team,
            "irk": civ.get("name", "?"), "irk_tipi": type_line(civ), "irk_tipleri_en": archetypes(civ.get("description_en", "")),
            "kazandi": None if result is None else (p.team == result if p.team != 1 else n == result),
            "cekildi_dk": round(s["resign"] / 60000, 1) if s["resign"] else None,
            "apm": round(s["actions"] / (duration_ms / 60000), 1) if duration_ms else 0,
            "cag": {name_of("techs", tid): {"tiklama_dk": round(s["age_click"][tid] / 60000, 2),
                                             "gecis_dk": round(reached[tid] / 60000, 2)}
                    for tid in sorted(s["age_click"])},
            "koylu": vills_at,
            "toplam_koylu_uretimi": len(vill_done),
            "sehir_merkezi_bosta_sn": idle_s,
            "ekonomi_gelistirmeleri": [{"isim": name_of("techs", tid), "dk": round(t / 60000, 1)}
                                       for t, tid in s["techs"] if tid in ECO_TECHS],
            "demirci_gelistirmeleri": [{"isim": name_of("techs", tid), "dk": round(t / 60000, 1)}
                                       for t, tid in s["techs"] if tid in SMITH_TECHS],
            "toplam_arastirma": len(s["techs"]),
            "ordu": dict(groups.most_common()),
            "ordu_zaman": {f"{k}-{k + 5}. dk": dict(v.most_common(4)) for k, v in sorted(timeline.items())},
            "ilk_asker_dk": round(first_mil / 60000, 1) if first_mil is not None else None,
            "kusatma_birimi": siege,
            "binalar": dict(bcount.most_common()),
            "sur_komutu": s["walls"], "alarm_cani": s["bell"], "market_islemi": s["market"],
            "yollanan_hediye": int(s["tribute_out"]),
            "ilk_saldiri_dk": first_attack,
            "rakibe_saldiri_komutu_dakika": dict(sorted((m, k) for m, k in my_attacks.items() if k >= 5)),
            "usse_gelen_baski": attacks_on_me,
            "arkadasa_destek": support,
            "us_konumu": [round(v) for v in bases[n]] if n in bases else None,
        })

    mp = kb["maps"].get(str(info.map_id), {})
    return {
        "surum": ANALIZ_SURUMU,
        "id": mac_id(path),
        "dosya": os.path.basename(path),
        "tarih": _date_from_name(path),
        "harita": mp.get("name", "?"),
        "sure_dk": round(duration_ms / 60000, 1),
        "dereceli": info.competitive,
        "oyuncu_sayisi": len(players),
        "takimlar": sorted({p.team for p in players.values()}),
        "kazanan_takim": result,
        "oyuncular": out_players,
    }


def _tc_idle(tc, until_ms):
    """Şehir Merkezi'nin 'until' anına kadar boş kaldığı toplam süre (sn)."""
    # TcQueue.idle_total_ms kuyruk boyunca biriken boşluk; 'until'dan sonrasını sayma.
    busy_end = tc.end_ms
    idle = tc.idle_total_ms
    if until_ms > busy_end:
        idle += until_ms - busy_end
    return int(idle // 1000)


def winner(info, st, players):
    """Çekilmelere göre kazanan takım (takımsızsa oyuncu numarası). Bilinmiyorsa None."""
    teams = defaultdict(list)
    for n, p in players.items():
        teams[p.team if p.team != 1 else f"p{n}"].append(n)
    alive = [t for t, members in teams.items() if not all(st[m]["resign"] for m in members)]
    if len(alive) == 1:
        t = alive[0]
        return int(t[1:]) if isinstance(t, str) else t
    return None


def _date_from_name(path):
    """'MP Replay v101... @2026.12.01 184131 (1).aoe2record' -> '2026-12-01 18:41'."""
    import re
    m = re.search(r"@(\d{4})\.(\d{2})\.(\d{2}) (\d{2})(\d{2})(\d{2})", os.path.basename(path))
    if m:
        y, mo, d, h, mi, _ = m.groups()
        return f"{y}-{mo}-{d} {h}:{mi}"
    import time
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))


def analiz(path, kb=None, kn=None, yenile=False):
    """Önbellekli analiz: aynı maç bir kez hesaplanır."""
    os.makedirs(VERI_DIR, exist_ok=True)
    cache = os.path.join(VERI_DIR, f"{mac_id(path)}.json")
    if not yenile and os.path.exists(cache):
        with open(cache, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("surum") == ANALIZ_SURUMU:
            return data
    data = analiz_et(path, kb, kn)
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


def mac_ozeti(path, kb):
    """Liste için hızlı özet (sadece başlık okunur)."""
    info, _ = read_header(path)
    mp = kb["maps"].get(str(info.map_id), {})
    return {
        "id": mac_id(path), "dosya": os.path.basename(path), "yol": path,
        "tarih": _date_from_name(path), "harita": mp.get("name", "?"),
        "dereceli": info.competitive,
        "oyuncular": [{"isim": p.name, "irk": kb["civs"].get(str(p.civ_id), {}).get("name", "?"),
                       "takim": p.team, "yapay_zeka": p.is_ai, "numara": p.number}
                      for p in info.players],
        "boyut_kb": os.path.getsize(path) // 1024,
    }
