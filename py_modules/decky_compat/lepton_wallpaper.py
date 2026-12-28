"""The wallpaper of the Android home screen that shows while a Lepton 14 app loads.

The choice is one word in the tool's data folder, which its launcher reads each time an app starts. No file
means Lepton's logo.
"""
import os
from pathlib import Path

from decky_compat.lepton_lock import data_dir, steam_root

DEFAULT = "lepton"
# Android's own wallpaper, which needs no image from the tool
ANDROID = "android"


def _file(home):
    return data_dir(home) / "wallpaper"


def options(home, tool_dir):
    """The choices that have an image; none when the installed tool has no wallpaper support."""
    wallpapers = Path(tool_dir) / "wallpapers"
    if not wallpapers.is_dir():
        return []
    # keep in step with armada_wallpaper in the tool's liblepton.sh
    images = {
        DEFAULT: wallpapers / "lepton.webp",
        "armada": wallpapers / "armada.webp",
        "steamos": steam_root(home) / "steamui" / "images" / "startup_steamos.png",
    }
    return [*(name for name, image in images.items() if image.is_file()), ANDROID]


def current(home, available):
    try:
        choice = _file(home).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return DEFAULT
    return choice if choice in available else DEFAULT


def choose(home, tool_dir, choice):
    if choice not in options(home, tool_dir):
        raise ValueError(f"No such wallpaper: {choice}")
    path = _file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".wallpaper.tmp")
    tmp.write_text(f"{choice}\n", encoding="utf-8")
    os.replace(tmp, path)
