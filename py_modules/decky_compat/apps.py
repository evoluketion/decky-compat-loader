import fnmatch
import hashlib
import os
import re
import shutil
import struct
import zipfile
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
REPO_URL = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([^/\s]+/[^/\s#?]+)", re.I)
# a dot or a port is what tells host/owner/repo from a GitHub owner, which can have neither
HOST_URL = re.compile(
    r"^(?:https?://)?((?:[a-z0-9-]+\.)+[a-z0-9-]+(?::\d{1,5})?|[a-z0-9-]+:\d{1,5})/([^/\s]+)/([^/\s#?]+)", re.I)
HOST_REPO_PART = re.compile(r"^(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}$")
GITHUB = "github.com"
GITLAB = "gitlab.com"
# marks a stored repo as GitLab's, since a self-hosted one can't be told from Gitea by its address
GITLAB_PREFIX = "gitlab:"
# GitLab has no pre-release flag, so the tag has to say it: v1.2-beta.3, 1.2rc1, nightly
PRERELEASE_TAG = re.compile(
    r"(?<![a-z])(?:alpha|beta|rc|pre|preview|prerelease|dev|nightly|canary|snapshot)(?![a-z])", re.I)
APP_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.+()&'!-]{0,63}$")
DIGEST = re.compile(r"^sha256:([0-9a-fA-F]{64})$")

LEPTON14_TOOL = "lepton14_dcl"
# the Lepton 14 tool's name before 0.2.0
OLD_LEPTON14_TOOL = "lepton14_armada"
ARMADA_LEPTON_TOOL = "lepton_armada"
ARMADA_LEPTON_DIR = Path("/usr/share/steam/compatibilitytools.d/lepton-armada")
ARMADA_LAUNCHER = Path("/usr/libexec/armada/armada-game-launch")
CHUNK = 1 << 20


def _parse_gitlab(host, text):
    """gitlab:host/group/repo from a link, where groups can be nested and /-/ starts GitLab's own pages."""
    path = re.split(r"[?#\s]", re.sub(r"^https?://", "", text, flags=re.I))[0].partition("/")[2]
    path = path.partition("/-/")[0].removesuffix("/-").strip("/").removesuffix(".git")
    parts = path.split("/")
    if len(parts) < 2 or not all(HOST_REPO_PART.match(part) for part in parts):
        raise ValueError(f"Repository link should look like owner/repo or https://{host}/owner/repo")
    return f"{GITLAB_PREFIX}{host}/{path}"


def parse_repo(text, source=None):
    """Accept owner/repo or any URL inside a GitHub, GitLab, Gitea or Forgejo repo.

    Returns owner/repo for GitHub, gitlab:host/group/repo for GitLab and host/owner/repo for anything else.
    source "gitlab" says that owner/repo is on gitlab.com, and that a link to a site of its own is a GitLab one.
    """
    text = (text or "").strip()
    match = REPO_URL.match(text)
    if match:
        text = match.group(1)
    elif match := HOST_URL.match(text):
        host, owner, name = match.group(1).lower(), match.group(2), match.group(3).removesuffix(".git")
        if source == "gitlab" or host in (GITLAB, f"www.{GITLAB}") or "/-/" in text:
            return _parse_gitlab(host.removeprefix("www."), text)
        if not HOST_REPO_PART.match(owner) or not HOST_REPO_PART.match(name):
            raise ValueError(f"Repository link should look like https://{host}/owner/repo")
        return f"{host}/{owner}/{name}"
    elif source == "gitlab":
        # a link that stops at the owner would otherwise pass as owner/repo
        if "://" in text or re.match(r"(?:www\.)?gitlab\.com(?:/|$)", text, re.I):
            raise ValueError(f"Repository link should look like https://{GITLAB}/owner/repo")
        return _parse_gitlab(GITLAB, f"{GITLAB}/{text}")
    text = text.removesuffix(".git").strip("/")
    if not REPO.match(text):
        raise ValueError("Repository should look like owner/repo, or be a full link if it isn't on GitHub")
    return text


def split_repo(repo):
    """(host, owner/repo) for a repo as parse_repo returns it."""
    if repo.startswith(GITLAB_PREFIX):
        host, path = repo.removeprefix(GITLAB_PREFIX).split("/", 1)
        return host, path
    if repo.count("/") == 2:
        host, path = repo.split("/", 1)
        return host, path
    return GITHUB, repo


def releases_request(repo, per_page):
    """(url, headers) listing a repo's releases. Gitea and Forgejo answer in GitHub's format, GitLab in its own."""
    host, path = split_repo(repo)
    if host == GITHUB:
        return (f"https://api.github.com/repos/{path}/releases?per_page={per_page}",
                {"Accept": "application/vnd.github+json"})
    if repo.startswith(GITLAB_PREFIX):
        return (f"https://{host}/api/v4/projects/{quote(path, safe='')}/releases?per_page={per_page}",
                {"Accept": "application/json"})
    return f"https://{host}/api/v1/repos/{path}/releases?limit={per_page}", {"Accept": "application/json"}


def _gitlab_asset(link):
    """A release link as a GitHub asset, or None if it isn't https, since GitLab gives no checksum to check it by."""
    url = link.get("direct_asset_url") or link.get("url") or ""
    if not url.lower().startswith("https://"):
        return None
    name = link.get("name") or ""
    # a link's name is free text, such as "Android app"; the file's name is then in one of its addresses
    if not name.lower().endswith(".apk"):
        files = [unquote(urlsplit(u or "").path).rsplit("/", 1)[-1] for u in (url, link.get("url"))]
        name = next((f for f in files if f.lower().endswith(".apk")), name)
    return {"id": link.get("id"), "name": name, "browser_download_url": url}


def github_format(repo, releases):
    """Releases as GitHub lists them, whichever host they came from."""
    if not repo.startswith(GITLAB_PREFIX):
        return releases
    result = []
    for release in releases:
        tag = release.get("tag_name") or ""
        links = (release.get("assets") or {}).get("links") or []
        result.append({
            "tag_name": tag,
            "name": release.get("name"),
            "body": release.get("description"),
            "draft": bool(release.get("upcoming_release")),
            "prerelease": bool(PRERELEASE_TAG.search(tag)),
            "created_at": release.get("created_at"),
            "published_at": release.get("released_at"),
            "html_url": (release.get("_links") or {}).get("self"),
            "assets": [asset for asset in map(_gitlab_asset, links) if asset],
        })
    return result


def parse_pattern(text):
    text = (text or "").strip()
    if not text or "/" in text:
        raise ValueError("Enter a file name pattern such as MyApp-*.apk")
    if not text.lower().endswith(".apk"):
        raise ValueError("The pattern has to match an .apk file")
    return text


def parse_name(text):
    text = (text or "").strip()
    if not APP_NAME.match(text) or text.endswith("."):
        raise ValueError("Name can use letters, numbers, spaces and _ . + ( ) & ' ! - (up to 64)")
    return text


def parse_dir(text, home):
    text = (text or "").strip()
    if text == "~" or text.startswith("~/"):
        text = str(home) + text[1:]
    if not text.startswith("/") or "\x00" in text:
        raise ValueError("Folder should be an absolute path or start with ~/")
    # Lepton hands the APK's folder to podman -v, which splits on these
    if ":" in text or "," in text:
        raise ValueError("Folder can't contain : or ,")
    path = os.path.normpath(text)
    if path == "/":
        raise ValueError("Pick a folder other than /")
    return path


def nearest_dir(text, home):
    """The closest existing folder to text, for starting a folder picker there."""
    text = (text or "").strip()
    if text == "~" or text.startswith("~/"):
        text = str(home) + text[1:]
    path = Path(text) if text.startswith("/") else Path(home)
    while not path.is_dir() and path != path.parent:
        path = path.parent
    return str(path)


def apk_path(app):
    return Path(app["dir"]) / app["name"] / f"{app['name']}.apk"


def asset_matches(pattern, name):
    return name.lower().endswith(".apk") and fnmatch.fnmatchcase(name.lower(), pattern.lower())


def pick_app_release(releases, pattern, allow_prerelease):
    """Return (release, error) for the newest published release with exactly one matching APK.

    Release tags in other projects follow no common scheme, so recency decides.
    """
    usable = [r for r in releases
              if not r.get("draft") and (allow_prerelease or not r.get("prerelease"))]
    usable.sort(key=lambda r: r.get("published_at") or r.get("created_at") or "", reverse=True)
    for release in usable:
        assets = [a for a in release.get("assets") or [] if asset_matches(pattern, a.get("name", ""))]
        if not assets:
            continue
        tag = release.get("tag_name", "")
        if len(assets) > 1:
            names = ", ".join(a["name"] for a in assets)
            return None, f"Pattern matches {len(assets)} files in {tag}: {names}"
        asset = assets[0]
        digest = DIGEST.match(asset.get("digest") or "")
        return {
            "tag": tag,
            "version": tag,
            "name": release.get("name") or tag,
            "prerelease": bool(release.get("prerelease")),
            "published": release.get("published_at"),
            "page": release.get("html_url"),
            "asset": asset["name"],
            "asset_id": asset.get("id"),
            "url": asset["browser_download_url"],
            "size": asset.get("size") or 0,
            "checksums": [],
            "digest": digest.group(1).lower() if digest else None,
        }, None
    return None, "No release has a file matching the pattern"


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def check_apk(path):
    try:
        with zipfile.ZipFile(path) as apk:
            if "AndroidManifest.xml" not in apk.namelist():
                raise RuntimeError("Download is not an APK (no AndroidManifest.xml)")
    except zipfile.BadZipFile:
        raise RuntimeError("Download is not an APK") from None


def install_apk(source, dest):
    """Put source at dest in one rename, so Lepton never sees a partial APK.

    Lepton overlays the APK's folder into the app, so the temporary copy needed when dest is on
    another filesystem is hidden and exists only for the length of the copy.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(source, 0o644)
    if os.stat(source).st_dev == os.stat(dest.parent).st_dev:
        os.replace(source, dest)
        return
    tmp = dest.with_name(f".{dest.name}.part")
    try:
        shutil.copyfile(source, tmp)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def remove_apk(app):
    """Delete the APK, then its folder if nothing else is left in it."""
    path = apk_path(app)
    path.unlink(missing_ok=True)
    try:
        path.parent.rmdir()
    except OSError:
        pass


def _read_cstring(data, pos):
    end = data.index(b"\x00", pos)
    return data[pos:end].decode("utf-8", errors="replace"), end + 1


def parse_binary_vdf(data, pos=0):
    """Parse Steam's binary KeyValues (shortcuts.vdf) into nested dicts with lowercased keys."""
    result = {}
    while pos < len(data):
        kind = data[pos]
        pos += 1
        if kind == 0x08:
            return result, pos
        key, pos = _read_cstring(data, pos)
        if kind == 0x00:
            value, pos = parse_binary_vdf(data, pos)
        elif kind == 0x01:
            value, pos = _read_cstring(data, pos)
        elif kind == 0x02:
            value = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        elif kind == 0x07:
            value = struct.unpack_from("<Q", data, pos)[0]
            pos += 8
        else:
            raise ValueError(f"Unknown binary VDF type {kind:#x}")
        result[key.lower()] = value
    return result, pos


def find_shortcuts(home, exe):
    """App ids of every Steam user's non-Steam shortcuts that launch exe."""
    found = []
    userdata = Path(home) / ".local" / "share" / "Steam" / "userdata"
    try:
        users = list(userdata.iterdir())
    except OSError:
        return found
    for user in users:
        try:
            data = (user / "config" / "shortcuts.vdf").read_bytes()
            shortcuts = parse_binary_vdf(data)[0].get("shortcuts", {})
        except (OSError, ValueError, IndexError, struct.error):
            continue
        if not isinstance(shortcuts, dict):
            continue
        for entry in shortcuts.values():
            if not isinstance(entry, dict) or not isinstance(entry.get("appid"), int):
                continue
            if str(entry.get("exe", "")).strip().strip('"') == str(exe):
                found.append(entry["appid"])
    return found


def current_tool_name(name):
    """A saved compatibility tool name, with the Lepton 14 tool's old name replaced by the new one."""
    return LEPTON14_TOOL if name == OLD_LEPTON14_TOOL else name


def compat_tools(lepton14_installed, lepton14_steam_name=LEPTON14_TOOL):
    """steam_name is what to give Steam: the Lepton 14 tool's old name until Steam has started with the new."""
    return [
        {"name": LEPTON14_TOOL, "steam_name": lepton14_steam_name, "label": "Lepton 14 (DCL-Armada)",
         "available": lepton14_installed},
        {"name": ARMADA_LEPTON_TOOL, "steam_name": ARMADA_LEPTON_TOOL, "label": "Lepton (Armada)",
         "available": ARMADA_LEPTON_DIR.is_dir()},
    ]


def default_compat_tool(lepton14_installed):
    return LEPTON14_TOOL if lepton14_installed or not ARMADA_LEPTON_DIR.is_dir() else ARMADA_LEPTON_TOOL


def launch_options():
    return f"{ARMADA_LAUNCHER} %command%" if ARMADA_LAUNCHER.is_file() else ""
