"""Which Android apps get the bottom screen of a dual-screen device as a second display.

All do unless their APK is listed in the Lepton 14 tool's data folder, one path per line. Its launcher
reads the list each time an app starts.
"""
import os
from pathlib import Path

from decky_compat.lepton_lock import data_dir


def _file(home):
    return data_dir(home) / "second-screen-off"


def available(home, tool_dir, run_dir="/run/user"):
    """The installed tool can use a second screen, and Armada's session is running one."""
    try:
        session = Path(run_dir) / str(os.stat(home).st_uid)
    except OSError:
        return False
    return (Path(tool_dir) / "second-screen.jar").is_file() and (session / "gamescope-secondary").exists()


def _off(home):
    try:
        return [line for line in _file(home).read_text(encoding="utf-8").splitlines() if line]
    except OSError:
        return []


def enabled(home, apk):
    return str(apk) not in _off(home)


def choose(home, apk, on):
    if enabled(home, apk) == bool(on):
        return
    off = [path for path in _off(home) if path != str(apk)]
    if not on:
        off.append(str(apk))
    path = _file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".second-screen-off.tmp")
    tmp.write_text("".join(f"{line}\n" for line in off), encoding="utf-8")
    os.replace(tmp, path)
