"""The Lepton 14 build the installed lepton14_armada release was tested with, and the copy of it the tool runs.

The tool's launcher keeps the copy itself when Steam has that build installed. This module reports where things
stand and makes the copy from Steam's install, or from a download of the build's depots, in the same folder and
under the same lock as the launcher.
"""
import fcntl
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

from decky_compat.components import LEPTON14_BASE_APPID, find_steam_app

LEPTON_APPID = LEPTON14_BASE_APPID
TESTED_FILE = "tested-lepton"
# Everything the launcher reads from a Lepton 14 folder; keep in step with `required` in its lepton script.
REQUIRED = (
    "lepton", "liblepton/liblepton.sh", "version.txt", "images/rootfs", "images/rootfs_overlay",
    "images/version.txt", "sysbake", "sysbake.xattrs",
)
VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,40}$")
MANIFEST_ID = re.compile(r"^[0-9]{1,20}$")


def data_dir(home):
    return Path(home) / ".local" / "share" / "lepton14-armada"


def steam_root(home):
    return Path(home) / ".local" / "share" / "Steam"


def read_tested(tool_dir):
    """{"version", "images", "depots": [[depot id, manifest id, installed bytes or 0], ...]} from the tool's
    tested-lepton, or None."""
    try:
        lines = (Path(tool_dir) / TESTED_FILE).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    tested = {"version": None, "images": None, "depots": []}
    for line in lines:
        fields = line.split()
        if len(fields) >= 2 and fields[0] in ("version", "images") and VERSION.match(fields[1]):
            tested[fields[0]] = fields[1]
        elif len(fields) >= 3 and fields[0] == "depot" and MANIFEST_ID.match(fields[1]) and MANIFEST_ID.match(fields[2]):
            size = int(fields[3]) if len(fields) >= 4 and MANIFEST_ID.match(fields[3]) else 0
            tested["depots"].append([int(fields[1]), fields[2], size])
    return tested if tested["version"] and tested["images"] else None


def pin_dir(home, tested):
    return data_dir(home) / "lepton" / f"{tested['version']}-{tested['images']}"


def read_build(folder):
    """(version, images) of a Lepton 14 folder, None for a missing part."""
    def read(path):
        try:
            return (Path(folder) / path).read_text(encoding="utf-8", errors="replace").strip() or None
        except OSError:
            return None
    return read("version.txt"), read("images/version.txt")


def is_tested(folder, tested):
    return read_build(folder) == (tested["version"], tested["images"])


def complete(folder):
    return all((Path(folder) / path).exists() or (Path(folder) / path).is_symlink() for path in REQUIRED)


def find_steam_lepton(home):
    """(install folder, app manifest text) of Steam's Lepton 14 in any library, or (None, None)."""
    return find_steam_app(home, LEPTON_APPID)


def settled(manifest):
    """Steam is not installing or updating the app: StateFlags 4, fully installed."""
    return bool(re.search(r'^\s*"StateFlags"\s*"4"\s*$', manifest or "", re.M))


def status(home, tool_dir):
    """Where the tested build stands.

    state is one of:
      unmanaged  the installed tool names no tested build (not installed, or a release before tested-lepton)
      kept       the copy of the tested build exists; apps run it
      keeping    Steam has the tested build fully installed; the copy can be made from it now
      untested   Steam has another build, or is mid-update, and there is no copy
      missing    neither Steam's Lepton 14 nor a copy
    """
    tested = read_tested(tool_dir)
    folder, manifest = find_steam_lepton(home)
    steam = None
    if folder:
        version, images = read_build(folder)
        steam = {"version": version, "images": images, "settled": settled(manifest)}
    result = {"tested": None, "steam": steam, "state": "unmanaged", "steam_untested": False, "depots": []}
    if not tested:
        return result
    result["tested"] = {"version": tested["version"], "images": tested["images"]}
    result["depots"] = tested["depots"]
    steam_is_tested = bool(steam) and (steam["version"], steam["images"]) == (tested["version"], tested["images"])
    result["steam_untested"] = bool(steam) and not steam_is_tested
    if complete(pin_dir(home, tested)):
        result["state"] = "kept"
    elif steam_is_tested and steam["settled"]:
        result["state"] = "keeping"
    elif steam:
        result["state"] = "untested"
    else:
        result["state"] = "missing"
    return result


@contextmanager
def _locked(home):
    """The launcher's lock, so a launch never sees a copy half made."""
    data = data_dir(home)
    data.mkdir(parents=True, exist_ok=True)
    with open(data / ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _nocow(folder):
    try:
        out = subprocess.run(["lsattr", "-d", str(folder)], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "C" in (out.split() or [""])[0]


def _copy(sources, home, tested):
    """Copies the sources' contents, merged, to the tested build's folder, which appears only when complete."""
    pin = pin_dir(home, tested)
    partial = pin.parent / f".{pin.name}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    try:
        # On btrfs the copy shares the source's data only when both folders have the same copy-on-write
        # setting, and Steam turns it off for its folders. Files take the setting of their folder.
        if _nocow(sources[0]):
            subprocess.run(["chattr", "+C", str(partial)], capture_output=True, timeout=10)
        for source in sources:
            done = subprocess.run(["cp", "-a", "--reflink=auto", f"{source}/.", f"{partial}/"],
                                  capture_output=True, text=True)
            if done.returncode:
                raise RuntimeError(f"Copying {source} failed: {done.stderr.strip()[:300]}")
        if not complete(partial):
            raise RuntimeError("The copy is missing parts of Lepton 14")
        if not is_tested(partial, tested):
            version, images = read_build(partial)
            raise RuntimeError(f"The copy is Lepton 14 {version} (image {images}), not {tested['version']}")
        partial.rename(pin)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    # Copies of builds an earlier release was tested with are no longer used.
    for other in pin.parent.iterdir():
        if other != pin:
            shutil.rmtree(other, ignore_errors=True)
    return pin


def keep_from_steam(home, tool_dir):
    """Copies Steam's install when it is the tested build and fully installed; returns the copy or None."""
    tested = read_tested(tool_dir)
    if not tested:
        return None
    with _locked(home):
        pin = pin_dir(home, tested)
        if complete(pin):
            return pin
        folder, manifest = find_steam_lepton(home)
        if not folder or not settled(manifest) or not is_tested(folder, tested):
            return None
        shutil.rmtree(pin, ignore_errors=True)
        pin = _copy([folder], home, tested)
        # Steam may have started an update during the copy; the copy is then of mixed builds.
        _, manifest = find_steam_lepton(home)
        if not settled(manifest) or not is_tested(folder, tested):
            shutil.rmtree(pin, ignore_errors=True)
            return None
        return pin


def depot_folder(home, reported, tested):
    """The folder a download_depot of one of the tested build's depots reported, checked; raises otherwise.

    Steam reports it with backslashes after the platform folder, as in
    /home/u/.local/share/Steam/steamrtarm64\\steamapps\\content\\app_5181730\\depot_5181731.
    """
    path = Path(str(reported).replace("\\", "/"))
    match = re.fullmatch(r"depot_([0-9]+)", path.name)
    ids = {depot[0] for depot in tested["depots"]}
    if not match or int(match.group(1)) not in ids or path.parent.name != f"app_{LEPTON_APPID}":
        raise RuntimeError(f"Unexpected download folder: {reported}")
    root = steam_root(home).resolve()
    real = path.resolve()
    if not real.is_relative_to(root) or real.parent.parent.name != "content" or not real.is_dir():
        raise RuntimeError(f"Unexpected download folder: {reported}")
    return real


def download_progress(home, depot):
    """Bytes of one Lepton 14 depot that download_depot has written so far; Steam fills the files as it goes."""
    total = 0
    for folder in steam_root(home).glob(f"*/steamapps/content/app_{LEPTON_APPID}/depot_{int(depot)}"):
        for path in folder.rglob("*"):
            try:
                if not path.is_symlink() and path.is_file():
                    total += path.stat().st_size
            except OSError:
                pass
    return total


def keep_from_depots(home, tool_dir, reported):
    """Makes the copy from downloaded depot folders, one per depot of the tested build, then deletes them."""
    tested = read_tested(tool_dir)
    if not tested or not tested["depots"]:
        raise RuntimeError("The installed Lepton 14 (Armada) names no tested build to download")
    folders = [depot_folder(home, path, tested) for path in reported]
    if sorted(int(f.name.removeprefix("depot_")) for f in folders) != sorted(d[0] for d in tested["depots"]):
        raise RuntimeError("Not every part of the tested Lepton 14 was downloaded")
    with _locked(home):
        pin = pin_dir(home, tested)
        if not complete(pin):
            shutil.rmtree(pin, ignore_errors=True)
            pin = _copy(folders, home, tested)
    shutil.rmtree(folders[0].parent, ignore_errors=True)
    return pin
