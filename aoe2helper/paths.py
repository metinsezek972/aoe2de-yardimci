"""Oyun ve profil klasörlerinin yolları.

Oyun klasörü sırayla şöyle bulunur:
  1) AOE2DE_DIR ortam değişkeni (elle vermek istersen)
  2) Steam'in kayıt defterindeki yolu ve tüm Steam kütüphaneleri (libraryfolders.vdf)
  3) Bilinen varsayılan yollar
"""
import glob
import os
import re

GAME_SUBDIR = os.path.join("steamapps", "common", "AoE2DE")


def _steam_roots():
    roots = []
    try:
        import winreg
        for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            roots.append(winreg.QueryValueEx(k, name)[0])
                        except OSError:
                            pass
            except OSError:
                pass
    except ImportError:
        pass
    roots += [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"]
    # Diğer Steam kütüphaneleri (ör. D:\SteamLibrary)
    libs = []
    for r in roots:
        vdf = os.path.join(r, "steamapps", "libraryfolders.vdf")
        if os.path.exists(vdf):
            try:
                with open(vdf, encoding="utf-8", errors="ignore") as f:
                    libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
            except OSError:
                pass
    seen, out = set(), []
    for r in roots + libs:
        n = os.path.normcase(os.path.normpath(r))
        if n not in seen:
            seen.add(n)
            out.append(r)
    return out


def find_game_dir():
    env = os.environ.get("AOE2DE_DIR")
    if env:
        return env
    for root in _steam_roots():
        cand = os.path.join(root, GAME_SUBDIR)
        if os.path.isdir(os.path.join(cand, "resources")):
            return cand
    return os.path.join(r"C:\Program Files (x86)\Steam", GAME_SUBDIR)


GAME_DIR = find_game_dir()
DAT_DIR = os.path.join(GAME_DIR, "resources", "_common", "dat")
PROFILE_ROOT = os.path.join(os.path.expanduser("~"), "Games", "Age of Empires 2 DE")

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_DIR, "data")
KB_FILE = os.path.join(DATA_DIR, "kb.json")              # oyunun dosyalarından üretilir (depoda yok)
KNOWLEDGE_FILE = os.path.join(DATA_DIR, "knowledge.json")  # elle yazılan strateji bilgisi
CONFIG_FILE = os.path.join(PROJECT_DIR, "config.json")    # kişisel ayarlar (depoda yok)


def all_recordings():
    """Tüm profillerdeki kayıtlar, en yenisi sonda."""
    files = glob.glob(os.path.join(PROFILE_ROOT, "*", "savegame", "*.aoe2record"))
    return sorted(files, key=os.path.getmtime)
