"""Oyun dosyalarından bilgi tabanı (data/kb.json) üretir.

Kaynaklar:
  - civilizations.json  : ırk listesi (sıra = civ_id)
  - CivTechTrees/*.json : her ırkın birim/teknoloji/bina ağacı
  - maps.json           : harita kimlikleri
  - resources/<dil>/strings/key-value/key-value-strings-utf8.txt :
        oyunun kendi metinleri. Gösterilen her isim ve açıklama oyunun
        TÜRKÇE metninden alınır ("name"). Kural motoru için İngilizce metin
        de saklanır ("en"): birimlerin "Strong vs / Weak vs" bilgisi ve ırk
        tipleri İngilizce metinden çözümlenir, çünkü kalıbı sabittir.

Oyun güncellenince tekrar çalıştırmak yeterli:
    python -m aoe2helper.kb_build
"""
import glob
import json
import os
import re

from .paths import DAT_DIR, DATA_DIR, GAME_DIR, KB_FILE

UNIT_NODE_TYPES = {"Unit", "UniqueUnit", "UnitUpgrade", "RegionalUnit"}
TECH_NODE_TYPES = {"Research", "UniqueTech", "RegionalTech"}

# Tech tree dosyalarında olmayan temel nesneler (İngilizce adlarından Türkçesi bulunur)
EXTRA_UNITS = {83: "Villager", 293: "Villager", 13: "Fishing Ship", 545: "Transport Ship",
               17: "Trade Cog", 128: "Trade Cart", 125: "Monk", 448: "Scout Cavalry",
               751: "Eagle Scout", 1755: "Camel Scout"}
EXTRA_BUILDINGS = {70: "House", 109: "Town Center", 68: "Mill", 562: "Lumber Camp",
                   584: "Mining Camp", 50: "Farm", 72: "Palisade Wall",
                   117: "Stone Wall", 79: "Watch Tower", 82: "Castle", 276: "Wonder",
                   621: "Town Center", 12: "Barracks", 87: "Archery Range", 101: "Stable",
                   103: "Blacksmith", 84: "Market", 45: "Dock", 104: "Monastery",
                   209: "University", 49: "Siege Workshop"}
EXTRA_TECHS = {101: "Feudal Age", 102: "Castle Age", 103: "Imperial Age",
               22: "Loom", 213: "Wheelbarrow", 249: "Hand Cart",
               14: "Horse Collar", 13: "Heavy Plow", 12: "Crop Rotation",
               202: "Double-Bit Axe", 203: "Bow Saw", 221: "Two-Man Saw",
               55: "Gold Mining", 182: "Gold Shaft Mining", 278: "Stone Mining",
               279: "Stone Shaft Mining", 8: "Town Watch", 280: "Town Patrol"}


def strings_file(lang):
    return os.path.join(GAME_DIR, "resources", lang, "strings", "key-value",
                        "key-value-strings-utf8.txt")


def load_strings(lang):
    out = {}
    rx = re.compile(r'^(\d+)\s+"(.*)"\s*$')
    path = strings_file(lang)
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = rx.match(line.strip())
            if m:
                out[int(m.group(1))] = m.group(2).replace("\\n", "\n")
    return out


def clean(text):
    text = re.sub(r"<[^>]*>", "", text or "")
    return re.sub(r"[ \t]+", " ", text).strip()


def strong_weak(help_text):
    t = clean(help_text)
    strong = re.search(r"Strong vs\.?\s*([^.]*)\.", t)
    weak = re.search(r"Weak vs\.?\s*([^.]*)\.", t)
    split = lambda m: [x.strip() for x in re.split(r",| and ", m.group(1)) if x.strip()] if m else []
    return split(strong), split(weak)


def build(lang="tr"):
    EN = load_strings("en")
    TR = load_strings(lang) or EN
    by_en = {}
    for i in sorted(EN):  # İngilizce ad -> ilk kimlik (Türkçesini bulmak için)
        by_en.setdefault(EN[i], i)

    def one_line(text):
        # Oyunun metinlerinde bazı isimler satır sonu içerir ("Kuşatma\nMancınığı").
        return " ".join(clean(text).split())

    def tr_name(en_name):
        i = by_en.get(en_name)
        return one_line(TR.get(i, en_name)) if i is not None else en_name

    def tr_id(sid, fallback):
        return one_line(TR.get(sid) or EN.get(sid) or fallback)

    civs_raw = json.load(open(os.path.join(DAT_DIR, "civilizations.json"),
                              encoding="utf-8"))["civilization_list"]
    maps_raw = json.load(open(os.path.join(DAT_DIR, "maps.json"), encoding="utf-8"))["map_list"]

    kb = {"lang": lang, "civs": {}, "units": {}, "buildings": {}, "techs": {}, "maps": {}}

    for mid, en in EXTRA_UNITS.items():
        kb["units"][str(mid)] = {"name": tr_name(en), "en": en, "strong": [], "weak": [], "age": 1}
    for bid, en in EXTRA_BUILDINGS.items():
        kb["buildings"][str(bid)] = {"name": tr_name(en), "en": en}
    for tid, en in EXTRA_TECHS.items():
        kb["techs"][str(tid)] = {"name": tr_name(en), "en": en}

    tree_by_name = {}
    for path in glob.glob(os.path.join(DAT_DIR, "CivTechTrees", "*.json")):
        t = json.load(open(path, encoding="utf-8"))
        tree_by_name[t["civ_id"]] = t

    for civ_id, c in enumerate(civs_raw):
        if civ_id == 0:
            continue
        tree = tree_by_name.get(c.get("tech_tree_name"))
        did = c.get("tech_tree_description_string_id", -1)
        nid = c.get("name_string_id", -1)
        entry = {
            "name": tr_id(nid, c["internal_name"]),
            "en": clean(EN.get(nid, c["internal_name"])),
            "internal": c["internal_name"],
            "description": clean(TR.get(did, "")),      # gösterim (Türkçe, çok satırlı)
            "description_en": clean(EN.get(did, "")),   # kural motoru (İngilizce)
            "units": [], "missing_units": [],
            "techs": [], "missing_techs": [],
            "unique_units": [],
        }
        if tree:
            for node in tree["civ_techs_units"]:
                nt, st = node.get("Node Type"), node.get("Node Status")
                nid_ = node.get("Node ID")
                name_sid = node.get("Name String ID", -1)
                if nt in UNIT_NODE_TYPES:
                    # Tech tree'deki 105xxx kimliği, oyunun "Create ..." açıklaması olan 26xxx'e denk gelir.
                    hid = node.get("Help String ID", -1)
                    help_en = EN.get(hid - 100000 + 21000, "") or EN.get(hid, "")
                    strong, weak = strong_weak(help_en)
                    u = kb["units"].setdefault(str(nid_), {
                        "name": tr_id(name_sid, node["Name"]), "en": node["Name"],
                        "strong": strong, "weak": weak, "age": node.get("Age ID"),
                        "building": node.get("Building ID")})
                    if not u["strong"] and strong:
                        u["strong"], u["weak"] = strong, weak
                    (entry["missing_units"] if st == "NotAvailable" else entry["units"]).append(nid_)
                    if nt == "UniqueUnit":
                        entry["unique_units"].append(nid_)
                elif nt in TECH_NODE_TYPES:
                    kb["techs"].setdefault(str(nid_), {"name": tr_id(name_sid, node["Name"]),
                                                       "en": node["Name"], "age": node.get("Age ID")})
                    (entry["missing_techs"] if st == "NotAvailable" else entry["techs"]).append(nid_)
            for node in tree["civ_techs_buildings"]:
                bid = node.get("Building ID", node.get("Node ID"))
                kb["buildings"].setdefault(str(bid), {
                    "name": tr_id(node.get("Name String ID", -1), node["Name"]),
                    "en": node["Name"], "age": node.get("Age ID")})
        kb["civs"][str(civ_id)] = entry

    for m in maps_raw:
        sid = m.get("name_string_id", -1)
        kb["maps"][str(m.get("storage_id", -1))] = {
            "name": tr_id(sid, m.get("const_name", "?")),
            "const": m.get("const_name"),
            "land": m.get("land"), "style": m.get("style"),
        }

    # Türkçe oyunda Wheelbarrow ve Hand Cart'ın ikisi de "El Arabası"; ikincisini ayırt et
    t1, t2 = kb["techs"].get("213"), kb["techs"].get("249")
    if t1 and t2 and t1["name"] == t2["name"]:
        t2["name"] += " II"

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(KB_FILE, "w", encoding="utf-8") as f:
        json.dump(kb, f, ensure_ascii=False, indent=1)
    return kb


if __name__ == "__main__":
    kb = build()
    print(f"{len(kb['civs'])} ırk, {len(kb['units'])} birim, {len(kb['techs'])} teknoloji, "
          f"{len(kb['maps'])} harita ({kb['lang']}) -> {KB_FILE}")
