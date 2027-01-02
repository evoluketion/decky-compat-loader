import json
import os
import re
import shutil
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

TURNIP_LIBRARY = "libvulkan_freedreno.so"
PROTON_VDF = "compatibilitytool.vdf"


@dataclass(frozen=True)
class Component:
    key: str
    label: str
    repo: str
    asset: re.Pattern
    tag_prefix: re.Pattern


PROTON = Component(
    key="proton",
    label="DroidDeck Proton",
    repo="gitlab:gitlab.com/droiddeck/DroidDeck-Proton",
    # the repo also publishes DroidDeck-Bionic builds, which are a different tool
    asset=re.compile(r"^DroidDeck-Proton-.+-aarch64\.tar\.gz$"),
    tag_prefix=re.compile(r"^DroidDeck-Proton[- ]"),
)
TURNIP = Component(
    key="turnip",
    label="DroidDeck Turnip",
    repo="gitlab:gitlab.com/droiddeck/Drivers",
    asset=re.compile(r"^DD-Turnip-v.+\.zip$"),
    tag_prefix=re.compile(r"^DD-Turnip-v"),
)
LEPTON14 = Component(
    key="lepton14",
    label="Lepton 14 (DCL-Armada)",
    repo="evoluketion/lepton14-dcl",
    asset=re.compile(r"^lepton14_dcl-.+\.tar\.gz$"),
    tag_prefix=re.compile(r"^v"),
)
COMPONENTS = {c.key: c for c in (PROTON, TURNIP, LEPTON14)}

# Steam ties each app to the tool's internal name, so there is one folder, replaced on update.
LEPTON14_FOLDER = "lepton14_dcl"
# Releases before 0.2.0 were named lepton14_armada. That folder stays until Steam's games are moved to the
# new name, since Steam only learns of a new tool when it starts.
OLD_LEPTON14_FOLDER = "lepton14_armada"
# The wrapper runs Steam's own Lepton 14 install.
LEPTON14_BASE_APPID = 5181730

TURNIP_FOLDER = re.compile(r"^DD\.Turnip\.v(.+)$")
# In this project's own versions, such as 0.5.0-experimental.1: built from a branch, before 0.5.0.
EXPERIMENTAL = "-experimental."
SAFE_NAME = re.compile(r"^[^/:.\x00][^/:\x00]{0,99}$")


def version_key(version):
    base, experimental, build = (version or "").partition(EXPERIMENTAL)
    key = tuple(int(n) for n in re.findall(r"\d+", base))
    if not experimental or not key:
        return key
    # 0.5.0-experimental.2 comes after 0.4.9 and before 0.5.0
    return (*key[:-1], key[-1] - 0.5, *version_key(build))


def display_version(component, tag):
    return component.tag_prefix.sub("", tag or "")


def proton_dir(home):
    return Path(home) / ".steam" / "steam" / "compatibilitytools.d"


def turnip_dir(home):
    return Path(home) / ".local" / "share" / "armada" / "turnip"


def target_dir(component, home):
    return turnip_dir(home) if component is TURNIP else proton_dir(home)


def find_steam_app(home, appid):
    """(install folder, app manifest text) of a Steam app in any library, or (None, None)."""
    steamapps = Path(home) / ".local" / "share" / "Steam" / "steamapps"
    libraries = [steamapps.parent]
    try:
        vdf = (steamapps / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        libraries += [Path(m) for m in re.findall(r'^\s*"path"\s*"(.*)"\s*$', vdf, re.M)]
    except OSError:
        pass
    for library in libraries:
        try:
            manifest = (library / "steamapps" / f"appmanifest_{appid}.acf").read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = re.search(r'^\s*"installdir"\s*"(.+)"\s*$', manifest, re.M)
        if match and (library / "steamapps" / "common" / match.group(1)).is_dir():
            return library / "steamapps" / "common" / match.group(1), manifest
    return None, None


def steam_app_installed(home, appid):
    """True when any Steam library has the app's manifest and its install folder."""
    return find_steam_app(home, appid)[0] is not None


def _proton_version(folder):
    # the "version" file reads "<timestamp> DroidDeck-Proton-11-12.8"
    try:
        parts = (folder / "version").read_text(encoding="utf-8", errors="replace").split()
    except OSError:
        parts = []
    if len(parts) >= 2 and PROTON.tag_prefix.match(parts[1]):
        return display_version(PROTON, parts[1])
    if PROTON.tag_prefix.match(folder.name):
        return display_version(PROTON, folder.name)
    return None


def lepton14_dir(home):
    """The installed Lepton 14 tool's folder: the new name's, unless only the old one is installed."""
    new, old = proton_dir(home) / LEPTON14_FOLDER, proton_dir(home) / OLD_LEPTON14_FOLDER
    return old if not (new / PROTON_VDF).is_file() and (old / PROTON_VDF).is_file() else new


def _lepton14_installed(home):
    folder = lepton14_dir(home)
    if not (folder / PROTON_VDF).is_file():
        return []
    try:
        version = (folder / "version").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return []
    return [{"version": version, "name": folder.name, "path": str(folder)}] if version else []


def installed(component, home):
    if component is LEPTON14:
        return _lepton14_installed(home)
    base = target_dir(component, home)
    found = []
    try:
        entries = list(base.iterdir())
    except OSError:
        return []
    for entry in entries:
        if not entry.is_dir():
            continue
        if component is PROTON:
            if not (entry / PROTON_VDF).is_file():
                continue
            version = _proton_version(entry)
        else:
            match = TURNIP_FOLDER.match(entry.name)
            if not match or not (entry / TURNIP_LIBRARY).is_file():
                continue
            version = match.group(1)
        if version:
            found.append({"version": version, "name": entry.name, "path": str(entry)})
    found.sort(key=lambda item: version_key(item["version"]), reverse=True)
    return found


def remove_old_proton(home):
    """Delete every DroidDeck Proton install except the newest; returns the removed folder names."""
    base = proton_dir(home).resolve()
    removed = []
    for item in installed(PROTON, home)[1:]:
        path = Path(item["path"])
        # only ever a direct child of compatibilitytools.d, never through a symlink
        if path.is_symlink() or path.resolve().parent != base:
            continue
        shutil.rmtree(path)
        removed.append(item["name"])
    return removed


def repo_from_url(url):
    """owner/repo from a package.json repository URL, or None."""
    match = re.match(r"^(?:https?://github\.com/)?([\w.-]+/[\w.-]+?)(?:\.git)?/?$", (url or "").strip())
    return match.group(1) if match else None


def pick_self_release(releases, package_name, experimental=False):
    """The newest release carrying this plugin's <package name>-v<version>.zip. Experimental ones are only for a
    plugin that is one itself, and never count as stable, however they are marked."""
    pattern = re.compile(
        rf"^{re.escape(package_name)}-v(\d+\.\d+\.\d+(?:{re.escape(EXPERIMENTAL)}\d+)?)\.zip$")
    best = None
    for release in releases:
        if release.get("draft"):
            continue
        for asset in release.get("assets") or []:
            match = pattern.match(asset.get("name", ""))
            if not match:
                continue
            if (release.get("prerelease") or EXPERIMENTAL in match.group(1)) and not (
                    experimental and EXPERIMENTAL in match.group(1)):
                continue
            digest = asset.get("digest") or ""
            candidate = {
                "version": match.group(1),
                "tag": release.get("tag_name", ""),
                "url": asset["browser_download_url"],
                "size": asset.get("size") or 0,
                # Decky checks the zip against this; empty skips the check
                "hash": digest.removeprefix("sha256:") if digest.startswith("sha256:") else "",
            }
            if best is None or version_key(candidate["version"]) > version_key(best["version"]):
                best = candidate
    return best


def pick_release(component, releases, allow_prerelease):
    best = None
    for release in releases:
        if release.get("draft") or (release.get("prerelease") and not allow_prerelease):
            continue
        assets = release.get("assets") or []
        archive = next((a for a in assets if component.asset.match(a.get("name", ""))), None)
        if not archive:
            continue
        tag = release.get("tag_name", "")
        candidate = {
            "tag": tag,
            "version": display_version(component, tag),
            "name": release.get("name") or tag,
            "prerelease": bool(release.get("prerelease")),
            "published": release.get("published_at"),
            "page": release.get("html_url"),
            "asset": archive["name"],
            "url": archive["browser_download_url"],
            "size": archive.get("size") or 0,
            "checksums": [
                {"name": a["name"], "url": a["browser_download_url"]}
                for a in assets
                if re.search(r"\.sha(256|512)(sum)?$", a.get("name", ""))
            ],
        }
        if best is None or version_key(candidate["version"]) > version_key(best["version"]):
            best = candidate
    return best


def parse_checksum(text, asset_name):
    """Return (algorithm, hexdigest) for asset_name from a sha*sum-style file, or None."""
    entries = []
    for line in text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if not parts or not re.fullmatch(r"[0-9a-fA-F]{64}|[0-9a-fA-F]{128}", parts[0]):
            continue
        name = parts[1].lstrip("*").strip() if len(parts) > 1 else ""
        entries.append((parts[0].lower(), name))
    for digest, name in entries:
        if name == asset_name or (not name and len(entries) == 1):
            return ("sha256" if len(digest) == 64 else "sha512"), digest
    return None


def _single_root(staging):
    children = [p for p in staging.iterdir()]
    if len(children) != 1 or not children[0].is_dir():
        raise RuntimeError("Archive should contain exactly one top-level folder")
    return children[0]


def _replace(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    old = dest.with_name(f".{dest.name}.old")
    if old.exists():
        shutil.rmtree(old)
    if dest.exists():
        dest.rename(old)
    try:
        shutil.move(str(source), str(dest))
    except BaseException:
        if old.exists() and not dest.exists():
            old.rename(dest)
        raise
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)


def install_proton(archive, staging, home):
    with tarfile.open(archive, "r:*") as tar:
        # "data" rejects absolute paths, device nodes and links escaping the folder
        tar.extractall(staging, filter="data")
    root = _single_root(staging)
    if not (root / PROTON_VDF).is_file():
        raise RuntimeError(f"{PROTON_VDF} not found in archive")
    if not SAFE_NAME.match(root.name):
        raise RuntimeError(f"Unexpected folder name: {root.name!r}")
    dest = proton_dir(home) / root.name
    _replace(root, dest)
    return str(dest)


def install_lepton14(archive, staging, home):
    with tarfile.open(archive, "r:*") as tar:
        tar.extractall(staging, filter="data")
    root = _single_root(staging)
    if root.name != LEPTON14_FOLDER:
        raise RuntimeError(f"Unexpected folder name: {root.name!r}")
    for name in (PROTON_VDF, "toolmanifest.vdf", "version"):
        if not (root / name).is_file():
            raise RuntimeError(f"{name} not found in archive")
    launcher = root / "lepton"
    if not launcher.is_file() or not os.access(launcher, os.X_OK):
        raise RuntimeError("lepton launcher missing or not executable in archive")
    dest = proton_dir(home) / LEPTON14_FOLDER
    _replace(root, dest)
    return str(dest)


def install_turnip(archive, staging, home, fallback_version):
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            target = (staging / info.filename).resolve()
            if not target.is_relative_to(staging.resolve()):
                raise RuntimeError(f"Unsafe path in archive: {info.filename!r}")
        zf.extractall(staging)
    linux = staging / "linux"
    if not (linux / TURNIP_LIBRARY).is_file():
        raise RuntimeError(f"linux/{TURNIP_LIBRARY} not found in archive")
    version = fallback_version
    try:
        manifest = json.loads((staging / "manifest.json").read_text(encoding="utf-8"))
        version = str(manifest.get("version") or version)
    except (OSError, ValueError, AttributeError):
        pass
    name = f"DD.Turnip.v{version}"
    if not SAFE_NAME.match(name) or not TURNIP_FOLDER.match(name):
        raise RuntimeError(f"Unexpected version string: {version!r}")
    for path in linux.rglob("*"):
        if path.is_file():
            os.chmod(path, 0o644)
    dest = turnip_dir(home) / name
    _replace(linux, dest)
    return str(dest)
