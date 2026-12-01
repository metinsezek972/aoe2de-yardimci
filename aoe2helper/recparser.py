"""AoE2 DE kayıt dosyası (.aoe2record) okuyucu.

Başlık (header) için kendi ayrıştırıcımız var. mgz kütüphanesinin header
modülü her yamada bozulabiliyor, bu yüzden oyuncu bloklarını desen
taramasıyla buluyoruz. Komut gövdesi (body) için mgz.fast kullanılıyor.
Bu kısım yamalardan pek etkilenmiyor.

Canlı maçta oyun dosyayı yazmaya devam ederken `RecordingReader.poll()`
sadece yeni eklenen komutları okur.
"""
import io
import os
import struct
import zlib
from dataclasses import dataclass, field

from mgz import fast
from mgz.fast import Action as _A, Operation as _Op, parse_action as _parse_action

DS = b"\x60\x0a"          # DE string işareti
SEP = b"\xa3_\x02\x00"    # DE ayırıcı


@dataclass
class Player:
    number: int
    name: str
    civ_id: int
    team: int
    color_id: int
    is_human: bool
    profile_id: int
    is_ai: bool = False


@dataclass
class GameInfo:
    game_version: str
    build: int
    map_id: int
    game_type: int
    population: int
    starting_age: int
    num_players: int
    players: list = field(default_factory=list)
    ranked: bool = False
    matchmaking: bool = False

    @property
    def competitive(self):
        """Ranked/matchmaking maç mı? (Rakip okuma kilidi buna göre çalışır.)"""
        return self.ranked or self.matchmaking

    def player(self, number):
        return next((p for p in self.players if p.number == number), None)

    def enemies_of(self, number):
        me = self.player(number)
        if me is None:
            return []
        # DE'de takım 1 = "takımsız"; herkes birbirine rakip.
        return [p for p in self.players if p.number != number
                and (me.team == 1 or p.team != me.team)]

    def allies_of(self, number):
        me = self.player(number)
        if me is None or me.team == 1:
            return []
        return [p for p in self.players if p.number != number and p.team == me.team]


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def _i32(b, o):
    return struct.unpack_from("<i", b, o)[0]


def _read_ds(raw, o):
    if raw[o:o + 2] != DS:
        return None, o
    n = struct.unpack_from("<H", raw, o + 2)[0]
    return raw[o + 4:o + 4 + n].decode("utf-8", "replace"), o + 4 + n


def _parse_player(raw, o):
    """o konumundan başlayan bir oyuncu bloğunu ileri yönde okur.

    dlc_id(4) color_id(4) sel_color(1) sel_team(1) team(1) dat_crc(8)
    mp_ver(1) civ_id(4) custom_civ_count(4) custom_civ_ids(4*n)
    ai_type(ds) ai_civ_idx(1) ai_name(ds) censored(ds) name(ds)
    type(4) profile_id(4) ai_unk(4) player_number(4) prefer_random(1)
    custom_ai(1) handicap(8) unk(4) unk_str(ds)
    """
    color_id = _i32(raw, o + 4)
    team = raw[o + 10]
    civ_id = _u32(raw, o + 20)
    n = _u32(raw, o + 24)
    if n > 200 or civ_id > 300:
        raise ValueError("oyuncu bloğu hizalanamadı")
    o += 28 + 4 * n
    _ai_type, o = _read_ds(raw, o)
    o += 1
    ai_name, o = _read_ds(raw, o)
    _censored, o = _read_ds(raw, o)
    name, o = _read_ds(raw, o)
    if None in (_ai_type, ai_name, _censored, name):
        raise ValueError("oyuncu dizgeleri okunamadı")
    ptype, profile, _unk, number = struct.unpack_from("<Iiii", raw, o)
    o += 16 + 1 + 1 + 8 + 4
    _tail, o2 = _read_ds(raw, o)
    if _tail is not None:
        o = o2
    # Bilgisayar oyuncularında (type 4) isim ai_name alanında durur.
    is_ai = ptype == 4 or (not name and bool(ai_name))
    return (Player(number=number, name=name or ai_name or "", civ_id=civ_id, team=team,
                   color_id=color_id, is_human=(ptype == 2), profile_id=profile,
                   is_ai=is_ai), o)


def _first_player_offset(raw, start):
    """İlk oyuncunun isim dizgeleri (censored==name) bulunur, ondan önceki SEP döner."""
    p = start
    while True:
        p = raw.find(DS, p, start + 20000)
        if p < 0:
            raise ValueError("oyuncu listesi bulunamadı")
        try:
            a, o = _read_ds(raw, p)
            o += 1
            b, o = _read_ds(raw, o)
            c, o = _read_ds(raw, o)
            d, o = _read_ds(raw, o)
            if None not in (a, b, c, d) and c == d and d:
                s = raw.rfind(SEP, start, p)
                if s >= 0:
                    return s + 4
        except struct.error:
            pass
        p += 2


def parse_header_bytes(raw):
    end = raw.index(b"\x00")
    game_version = raw[:end].decode("ascii", "replace")
    o = end + 1
    save_ver = struct.unpack_from("<f", raw, o)[0]
    o += 4
    if save_ver == -1.0:
        o += 4  # yeni sürüm biçimi: ek int32 sürüm numarası
    build = _u32(raw, o)
    o += 4 + 4 + 4 + 4 + 4  # build, timestamp, version, interval, game_options
    dlc_count = _u32(raw, o)
    o += 4 + 4 * dlc_count
    (_dataset, _diff, _sel_map, res_map, _reveal, _victory, _start_res,
     start_age, _end_age, game_type) = struct.unpack_from("<10I", raw, o)
    o += 40
    if raw[o:o + 8] != SEP * 2:
        raise ValueError("Beklenmeyen başlık yapısı (oyun yaması formatı değiştirmiş olabilir)")
    o += 8
    _speed, _treaty, population, num_players = struct.unpack_from("<fIII", raw, o)
    o += 16

    info = GameInfo(game_version=game_version, build=build, map_id=res_map,
                    game_type=game_type, population=population,
                    starting_age=start_age, num_players=num_players)

    # Oyuncu blokları (DE'de her zaman 8 yuva).
    p = _first_player_offset(raw, o)
    for _ in range(8):
        pl, p = _parse_player(raw, p)
        if pl.number >= 1 and pl.name:
            info.players.append(pl)
    last_end = p

    # Oyuncu bloklarından sonraki ayırıcının ardında: ranked, allow_specs,
    # lobby_visibility(int32), hidden_civs, matchmaking
    s = raw.find(SEP, last_end, last_end + 4000)
    if s > 0:
        b = s + 4
        info.ranked = bool(raw[b])
        info.matchmaking = bool(raw[b + 1 + 1 + 4 + 1])
    return info


def read_header(path):
    with open(path, "rb") as f:
        header_len = struct.unpack("<I", f.read(4))[0]
        f.read(4)
        comp = f.read(header_len - 8)
    raw = zlib.decompress(comp, -15)
    return parse_header_bytes(raw), header_len


@dataclass
class Action:
    time_ms: int
    player: int
    kind: str          # "QUEUE", "BUILD", "RESEARCH", "RESIGN", ...
    data: dict


_KEEP = {
    "DE_QUEUE": "QUEUE", "QUEUE": "QUEUE", "BUILD": "BUILD",
    "RESEARCH": "RESEARCH", "RESIGN": "RESIGN", "WALL": "WALL",
    "DELETE": "DELETE", "BUY": "BUY", "SELL": "SELL",
    "DE_TRIBUTE": "TRIBUTE", "TOWN_BELL": "TOWN_BELL",
    "MAKE": "QUEUE",   # bilgisayar (AI) oyuncuları üniteyi bu komutla üretir
}


def _read_action(stream):
    """mgz.fast.action ile aynı, ama bilgisayar (AI) oyuncularının kısa
    araştırma komutunu da çözer.

    AI'ın RESEARCH (101) komutu 16 bayttır ve mgz bunu çözemeyip ERROR döndürür:
      oyuncu(1) ?(2) bina_kimliği(4) ?(2) teknoloji(2) -1(4) ?(1)
    """
    length, = struct.unpack("<I", stream.read(4))
    action_id = stream.read(1)[0]
    ab = stream.read(length - 1)
    sequence, = struct.unpack("<I", stream.read(4))
    if len(ab) < length - 1:
        raise EOFError
    try:
        atype = _A(action_id)
    except ValueError:
        return None, {}
    if atype == _A.POSTGAME:
        return atype, {}
    try:
        payload = _parse_action(atype, ab)
    except struct.error:
        if atype == _A.RESEARCH and len(ab) >= 11:
            payload = {"player_id": ab[0], "technology_id": struct.unpack_from("<H", ab, 9)[0],
                       "object_ids": [struct.unpack_from("<i", ab, 3)[0]], "ai": True}
        else:
            return None, {}
    payload["sequence"] = sequence
    return atype, payload


def _operation(stream):
    """Bir işlem oku: aksiyonları kendi çözücümüzle, diğerlerini mgz ile."""
    start = stream.tell()
    head = stream.read(4)
    if len(head) < 4:
        raise EOFError
    op_id, = struct.unpack("<I", head)
    if op_id == _Op.ACTION.value:
        try:
            return _Op.ACTION, _read_action(stream)
        except struct.error:
            raise EOFError
    stream.seek(start)
    return fast.operation(stream)


class RecordingReader:
    """Bir kayıt dosyasını baştan okur, sonra büyüdükçe kaldığı yerden devam eder."""

    def __init__(self, path):
        self.path = path
        self.info, self.header_len = read_header(path)
        self.pos = None
        self.time_ms = 0
        self.totals = {}  # oyuncu -> toplam kaynak (sync verisi)
        self.finished = False

    def poll(self):
        """Yeni komutları döndürür (Action listesi).

        Dosyanın tamamını değil, sadece son okunan yerden sonra eklenen baytları
        okur; maç uzadıkça yavaşlamaz.
        """
        out = []
        with open(self.path, "rb") as f:
            if self.pos is None:
                f.seek(self.header_len)
                head = f.read(64)
                hs = io.BytesIO(head)
                try:
                    fast.meta(hs)
                except ValueError:
                    return out  # meta henüz yazılmamış
                self.pos = self.header_len + hs.tell()
            f.seek(self.pos)
            data = f.read()
        if not data:
            return out
        stream = io.BytesIO(data)
        while True:
            start = stream.tell()
            try:
                op, payload = _operation(stream)
            except Exception:
                # Yarım yazılmış veri olabilir; bir sonraki turda kaldığı yerden devam.
                stream.seek(start)
                break
            if stream.tell() > len(data):
                stream.seek(start)
                break
            if op == fast.Operation.SYNC:
                inc, _chk, extra = payload
                self.time_ms += inc
                for pid, v in extra.items():
                    if isinstance(pid, int):
                        self.totals[pid] = v.get("total_res", 0)
            elif op == fast.Operation.ACTION:
                atype, adata = payload
                if atype is None:
                    continue
                name = getattr(atype, "name", str(atype))
                kind = _KEEP.get(name)
                if kind:
                    d = {k: v for k, v in adata.items() if k != "bytes"}
                    if name == "MAKE":
                        d.setdefault("amount", 1)
                    out.append(Action(self.time_ms, d.get("player_id", 0), kind, d))
            elif op == fast.Operation.POSTGAME:
                self.finished = True
        self.pos += stream.tell()
        return out

    def is_live(self, seconds=20):
        """Dosya son N saniyede değiştiyse maç sürüyor demektir."""
        import time
        return time.time() - os.path.getmtime(self.path) < seconds
