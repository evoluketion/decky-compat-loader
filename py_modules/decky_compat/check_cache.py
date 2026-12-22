"""The last update check's results, kept across restarts of Decky and Steam.

Without it every restart checks every repo again, and a few restarts in an hour use up GitHub's 60 unauthenticated
requests. A pause for a rate limit is kept too, so a restart doesn't run into the limit again.
"""

import json
import os


def load(path, version, keys, now):
    """{"checked_at", "latest", "self_latest", "rate_limited_until"} saved by this plugin version, with results
    only for the given keys. Anything from another version, or dated in the future, is dropped."""
    empty = {"checked_at": 0.0, "latest": {}, "self_latest": None, "rate_limited_until": {}}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return empty
    if not isinstance(data, dict) or data.get("version") != version:
        return empty
    checked_at = data.get("checked_at")
    if not isinstance(checked_at, (int, float)) or checked_at > now:
        return empty
    latest = data.get("latest") if isinstance(data.get("latest"), dict) else {}
    limits = data.get("rate_limited_until") if isinstance(data.get("rate_limited_until"), dict) else {}
    self_latest = data.get("self_latest")
    return {
        "checked_at": float(checked_at),
        "latest": {k: v for k, v in latest.items() if k in keys and (v is None or isinstance(v, dict))},
        "self_latest": self_latest if isinstance(self_latest, dict) else None,
        # an hour is the longest GitHub pauses for, so a later time is a bad clock or file
        "rate_limited_until": {h: float(t) for h, t in limits.items()
                               if isinstance(h, str) and isinstance(t, (int, float)) and now < t <= now + 3600},
    }


def save(path, version, checked_at, latest, self_latest, rate_limited_until):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": version, "checked_at": checked_at, "latest": latest, "self_latest": self_latest,
                   "rate_limited_until": rate_limited_until}, f)
    os.replace(tmp, path)
