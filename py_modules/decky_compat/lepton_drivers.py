"""Vulkan drivers for Lepton 14 apps: the ones the installed tool was tested with, picked per app.

The tool lists them, with their download and checksums, in tested-drivers.json, so a newer driver only comes with a
tool release that was tested with it. They are downloaded from their author's release into the tool's data folder. The
picks are in one file there, a line per app with the driver's id and the APK's path, which the tool's launcher reads
each time an app starts.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path

from decky_compat.lepton_lock import data_dir

TESTED_FILE = "tested-drivers.json"
LIBRARY = "driver.so"
DETAILS = "driver.json"
# a driver is about 12 MB; more than this isn't one, and mustn't fill the drive
MAX_LIBRARY = 200 << 20
TEXTS = ("id", "name", "version", "page", "url", "sha256", "library", "library_sha256")
# the plugin runs each request in a thread of its own
_lock = threading.Lock()


def _picks_file(home):
    return data_dir(home) / "vulkan-drivers"


def _folder(home, driver):
    return data_dir(home) / "drivers" / driver["id"]


def _valid(driver):
    return (isinstance(driver, dict) and all(isinstance(driver.get(key), str) for key in TEXTS)
            and re.fullmatch(r"[a-z0-9]+", driver["id"]) and driver["url"].startswith("https://"))


def tested(tool_dir):
    """The drivers the installed tool was tested with; [] for a tool that can't use any."""
    tool = Path(tool_dir)
    if not (tool / "vulkan-dispatcher.so").is_file():
        return []
    try:
        listed = json.loads((tool / TESTED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [driver for driver in listed if _valid(driver)] if isinstance(listed, list) else []


def is_installed(home, driver):
    """Whether this version of the driver is there."""
    folder = _folder(home, driver)
    try:
        details = json.loads((folder / DETAILS).read_text(encoding="utf-8"))
        return (folder / LIBRARY).is_file() and details["library_sha256"] == driver["library_sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _library(driver, archive):
    """The driver from its zip, with the tool's change to it, which its list explains."""
    with zipfile.ZipFile(archive) as files, files.open(driver["library"]) as source:
        library = bytearray(source.read(MAX_LIBRARY + 1))
    change = driver.get("change")
    if change:
        if library[change["offset"]] != change["from"]:
            raise ValueError("it isn't the version this was tested with")
        library[change["offset"]] = change["to"]
    if hashlib.sha256(library).hexdigest() != driver["library_sha256"]:
        raise ValueError("it isn't the version this was tested with")
    return bytes(library)


def install(home, driver, archive):
    """Puts the driver in a downloaded zip in place of an older version."""
    try:
        library = _library(driver, archive)
    except (zipfile.BadZipFile, KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError(f"The download of {driver['name']} can't be used: {exc}") from None
    target = _folder(home, driver)
    with _lock:
        target.parent.mkdir(parents=True, exist_ok=True)
        # left by an install that was cut off
        for old in target.parent.glob(".new-*"):
            shutil.rmtree(old, ignore_errors=True)
        staging = Path(tempfile.mkdtemp(prefix=".new-", dir=target.parent))
        try:
            (staging / LIBRARY).write_bytes(library)
            (staging / DETAILS).write_text(
                json.dumps({key: driver[key] for key in ("name", "version", "page", "library_sha256")}),
                encoding="utf-8")
            # the app, which is another user in Android, has to be able to read it
            for entry, mode in ((staging, 0o755), (staging / LIBRARY, 0o644), (staging / DETAILS, 0o644)):
                os.chmod(entry, mode)
            if target.exists():
                shutil.rmtree(target)
            os.rename(staging, target)
        finally:
            shutil.rmtree(staging, ignore_errors=True)


def _picks(home):
    """{APK path: driver id}"""
    try:
        # split like the launcher does; whatever bytes a path has are kept
        lines = _picks_file(home).read_bytes().decode("utf-8", "surrogateescape").split("\n")
    except OSError:
        return {}
    return {apk: driver for driver, _, apk in (line.partition(" ") for line in lines) if apk}


def current(home, apk):
    """The id of the app's driver, or "" for the system's."""
    return _picks(home).get(str(apk), "")


def outdated(home, drivers):
    """The drivers that an app was given, but that aren't there in this version."""
    picked = set(_picks(home).values())
    return [driver for driver in drivers if driver["id"] in picked and not is_installed(home, driver)]


def choose(home, apk, driver_id):
    """Gives the app a driver from its next start; "" gives it the system's."""
    if "\n" in str(apk):
        raise ValueError("The app's folder has a line break in its name")
    with _lock:
        picks = _picks(home)
        if picks.get(str(apk), "") == driver_id:
            return
        picks.pop(str(apk), None)
        if driver_id:
            picks[str(apk)] = driver_id
        path = _picks_file(home)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(".vulkan-drivers.tmp")
        text = "".join(f"{driver} {app}\n" for app, driver in picks.items())
        tmp.write_bytes(text.encode("utf-8", "surrogateescape"))
        os.replace(tmp, path)
