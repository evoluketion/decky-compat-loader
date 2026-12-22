"""Moving Steam's games from the Lepton 14 tool's old name, lepton14_armada, to lepton14_dcl.

Steam only reads compatibilitytools.d when it starts, and a game given a tool Steam doesn't know loses its tool,
so games move only once Steam has started with the new tool installed.
"""

import os
import re
from pathlib import Path

OLD_TOOL = "lepton14_armada"
NEW_TOOL = "lepton14_dcl"
TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def parse_vdf(text):
    """Steam's text KeyValues as nested dicts; later keys win, as in Steam."""
    root, stack, key = {}, [], None
    node = root
    for match in TOKEN.finditer(text):
        string, brace = match.groups()
        if brace == "{":
            child = {}
            if key is not None:
                node[key] = child
            stack.append(node)
            node, key = child, None
        elif brace == "}":
            if not stack:
                break
            node, key = stack.pop(), None
        elif key is None:
            key = string
        else:
            node[key] = string
            key = None
    return root


def _find(node, name):
    """The first dict under node whose key is name, case-insensitively, as Steam reads its keys."""
    if not isinstance(node, dict):
        return None
    for key, value in node.items():
        if key.lower() == name.lower() and isinstance(value, dict):
            return value
    for value in node.values():
        found = _find(value, name)
        if found is not None:
            return found
    return None


def mapped_apps(home, tool=OLD_TOOL):
    """App ids that Steam's saved config sets to the tool. Steam saves it a little after a change, so the
    frontend checks each app's live tool before moving it."""
    path = Path(home) / ".local" / "share" / "Steam" / "config" / "config.vdf"
    try:
        mapping = _find(parse_vdf(path.read_text(encoding="utf-8", errors="replace")), "CompatToolMapping")
    except OSError:
        return []
    found = []
    for appid, entry in (mapping or {}).items():
        if appid.isdigit() and int(appid) and isinstance(entry, dict) and entry.get("name") == tool:
            found.append(int(appid))
    return sorted(found)


def _uid(home):
    try:
        return os.stat(home).st_uid
    except OSError:
        return None


def steam_started_at(home, proc="/proc"):
    """Epoch seconds the user's Steam client started, or None when it isn't running."""
    uid = _uid(home)
    try:
        with open(os.path.join(proc, "stat"), encoding="ascii") as f:
            boot = next(int(line.split()[1]) for line in f if line.startswith("btime "))
        ticks = os.sysconf("SC_CLK_TCK")
        entries = os.listdir(proc)
    except (OSError, StopIteration, ValueError):
        return None
    started = []
    for pid in entries:
        if not pid.isdigit():
            continue
        base = os.path.join(proc, pid)
        try:
            if uid is not None and os.stat(base).st_uid != uid:
                continue
            with open(os.path.join(base, "comm"), encoding="utf-8", errors="replace") as f:
                if f.read().strip() != "steam":
                    continue
            with open(os.path.join(base, "stat"), encoding="utf-8", errors="replace") as f:
                # the fields after the command's closing bracket; start time is field 22 of the whole line
                fields = f.read().rsplit(")", 1)[1].split()
            started.append(boot + int(fields[19]) / ticks)
        except (OSError, IndexError, ValueError):
            continue
    return min(started) if started else None


def steam_has(folder, home, proc="/proc"):
    """True when Steam started after the tool's folder was put in place, so Steam has read it."""
    try:
        placed = os.stat(folder).st_ctime
    except OSError:
        return False
    started = steam_started_at(home, proc)
    return started is not None and started > placed
