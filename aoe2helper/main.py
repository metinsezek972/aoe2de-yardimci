"""AoE2 DE Helper giriş noktası.

Kullanım:
  python -m aoe2helper.main                  # overlay, canlı maçı bekler
  python -m aoe2helper.main --replay [dosya] # bitmiş maçı hızlandırılmış oynat (test/analiz)
  python -m aoe2helper.main --text --replay  # pencere açmadan konsola yaz
  python -m aoe2helper.main --card [dosya]   # sadece maç başı kartını yaz
"""
import argparse
import os
import sys

from .advisor import fmt_time
from .paths import KB_FILE, all_recordings
from .session import MatchSession, guess_my_names, load_config, save_config


def ensure_setup(cfg):
    if not os.path.exists(KB_FILE):
        from .kb_build import build
        print("Bilgi tabanı oyun dosyalarından üretiliyor...")
        build()
    if not cfg.get("my_names"):
        names = guess_my_names()
        if names:
            cfg["my_names"] = names
            save_config(cfg)
            print(f"Oyuncu adın otomatik bulundu: {names[0]} (config.json'dan değiştirebilirsin)")


def print_card(s):
    c = s.card
    a = s.advisor
    print("=" * 70)
    print(c["title"], "-", c["type"])
    print("-" * 70)
    print("IRKIM")
    for l in c["bonuses"]:
        print("  •", l)
    if c["unique_unit"]:
        print("  Özgün birim:", c["unique_unit"])
    for l in c["unique_techs"]:
        print("  Özgün teknoloji:", l)
    if c["team_bonus"]:
        print("  Takım bonusu:", c["team_bonus"])
    if c["missing"]:
        print("  Eksiklerin:", ", ".join(c["missing"]))
    print("RAKİBE KARŞI")
    for adv in a.counter_advice():
        print(f"  ⚔ {adv['title']}: {', '.join(adv['units']) or '-'}")
        if adv["tip"]:
            print(f"     {adv['tip']}")
    print("HARİTA:", c["map_tip"])
    print("AÇILIŞ PLANI:", c["build_name"])
    for st in c["build_steps"]:
        print("   -", st)
    print("=" * 70)


def run_text(s, speed):
    print_card(s)
    print(f"Rakip okuma: {'AÇIK' if s.advisor.read_opponents else 'KAPALI'}")
    shown = set()
    seen = {"own": 0, "enemy": 0}
    while not s.finished:
        s.tick(replay_speed=speed, step_ms=1000)
        for key, dq in (("own", s.advisor.own_events), ("enemy", s.advisor.enemy_events)):
            ev = list(dq)
            new = len(ev) - seen[key] if len(ev) >= seen[key] else len(ev)
            for e in reversed(ev[:new]):
                print("   ", ("[Rakip] " if key == "enemy" else "") + e.text)
            seen[key] = len(ev)
        for t in s.advisor.active_tips():
            k = (t.key, t.text)
            if k not in shown:
                shown.add(k)
                print(f"[{fmt_time(s.advisor.time_ms)}] ({t.level}) {t.text}")
    print("-" * 70)
    for e in s.advisor.enemy_view():
        print(f"RAKİP {e['name']} ({e['civ']}): {e['age']}, ~{e['villagers']} köylü, "
              f"toplam {e['total_army']} asker; binalar: {e['buildings']}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", nargs="?", const="latest")
    ap.add_argument("--card", nargs="?", const="latest")
    ap.add_argument("--text", action="store_true")
    ap.add_argument("--speed", type=float, default=30.0)
    ap.add_argument("--opponents", action="store_true", help="rakip okumayı bu çalıştırma için aç")
    args = ap.parse_args(argv)

    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    ensure_setup(cfg)
    if args.opponents:
        cfg["read_opponents"] = True

    def pick(v):
        return all_recordings()[-1] if v == "latest" else v

    if args.card:
        print_card(MatchSession(pick(args.card), cfg, replay=True))
        return
    if args.text:
        run_text(MatchSession(pick(args.replay or "latest"), cfg, replay=True), args.speed)
        return

    from .overlay import Overlay
    Overlay(cfg, replay_path=pick(args.replay) if args.replay else None,
            speed=args.speed).run()


if __name__ == "__main__":
    main()
