import asyncio
import hashlib
import io
import json
import os
import secrets
import shutil
import ssl
import time
from pathlib import Path

import aiohttp
import decky

from decky_compat import (
    apps,
    check_cache,
    lepton_drivers,
    lepton_lock,
    lepton_rename,
    lepton_screen,
    lepton_wallpaper,
    release_notes,
)
from decky_compat.components import (
    COMPONENTS,
    EXPERIMENTAL,
    LEPTON14,
    LEPTON14_BASE_APPID,
    LEPTON14_FOLDER,
    OLD_LEPTON14_FOLDER,
    PROTON,
    install_lepton14,
    install_proton,
    install_turnip,
    installed,
    lepton14_dir,
    parse_checksum,
    pick_release,
    pick_self_release,
    proton_dir,
    repo_from_url,
    remove_old_proton,
    steam_app_installed,
    target_dir,
    version_key,
)

HOME = decky.DECKY_USER_HOME or os.path.expanduser("~")
SETTINGS_FILE = Path(decky.DECKY_PLUGIN_SETTINGS_DIR) / "settings.json"
WORK_DIR = Path(decky.DECKY_PLUGIN_RUNTIME_DIR) / "work"
CHECKS_FILE = Path(decky.DECKY_PLUGIN_RUNTIME_DIR) / "checks.json"
HEADERS = {"User-Agent": "decky-compat-loader"}
CHUNK = 1 << 20
CHECK_INTERVAL = 6 * 60 * 60
RETRY_INTERVAL = 60 * 60
TICK = 60
RELEASE_CACHE_SECONDS = 120
COMPONENT_RELEASES = 30
APP_RELEASES = 15
# GitHub's most per request, for release notes when the usual list doesn't reach the installed version
ALL_RELEASES = 100
APP_PREFIX = "app:"
SELF_KEY = "plugin"
# notified[] key for "Steam has a Lepton 14 build the tool was not tested with"
LEPTON_UNTESTED_KEY = "lepton_untested"


def _package_info():
    """name, version and owner/repo from the installed package.json. The dev build has no repository."""
    try:
        package = json.loads((Path(decky.DECKY_PLUGIN_DIR) / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None, None
    return package.get("name"), package.get("version"), repo_from_url(package.get("repository"))


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


class Cancelled(Exception):
    pass


class RepoNotFound(RuntimeError):
    pass


class RateLimited(RuntimeError):
    pass


class Plugin:
    async def _main(self):
        self.settings = self._load_settings()
        self.latest = {key: None for key in COMPONENTS}
        self.errors = {key: None for key in COMPONENTS}
        self.jobs = {}
        self.progress = {}
        self.cancel = set()
        self.ssl = _ssl_context()
        self.last_check = 0.0
        # whether GitHub answered any request of the current check, each of which counts towards its limit
        self.github_answered = False
        # host -> epoch seconds; no release check is sent to that host before then
        self.rate_limited_until = {}
        # (repo, per_page) -> (fetched at, releases); pattern and pre-release filtering happen after, so changing
        # them reuses the list
        self.release_cache = {}
        # path -> (size, mtime_ns, sha256), so state refreshes don't re-hash unchanged APKs
        self.apk_hashes = {}
        shutil.rmtree(WORK_DIR, ignore_errors=True)
        self.package_name, self.version, self.self_repo = _package_info()
        self.self_latest = None
        self.self_error = None
        self.lepton_busy = False
        self.lepton_error = None
        self.driver_lock = asyncio.Lock()
        # a restart within CHECK_INTERVAL of the last check shows its results instead of checking again
        cache = check_cache.load(CHECKS_FILE, self.version, {*COMPONENTS, *self._app_keys()}, time.time())
        self.latest.update(cache["latest"])
        self.self_latest = cache["self_latest"]
        self.last_check = cache["checked_at"]
        self.rate_limited_until = cache["rate_limited_until"]
        self.background = asyncio.get_running_loop().create_task(self._background())

    async def _unload(self):
        self.background.cancel()
        for task in self.jobs.values():
            task.cancel()

    def _load_settings(self):
        defaults = {
            "allow_prerelease": {key: False for key in COMPONENTS},
            "self_prerelease": None,
            "notified": {},
            "android_dir": os.path.join(HOME, "roms", "android"),
            "apps": {},
        }
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            defaults["allow_prerelease"].update(
                {k: bool(v) for k, v in data.get("allow_prerelease", {}).items() if k in COMPONENTS})
            if isinstance(data.get("self_prerelease"), bool):
                defaults["self_prerelease"] = data["self_prerelease"]
            defaults["notified"].update(
                {k: str(v) for k, v in data.get("notified", {}).items()
                 if k in COMPONENTS or k in (SELF_KEY, LEPTON_UNTESTED_KEY) or k.startswith(APP_PREFIX)})
            if isinstance(data.get("android_dir"), str):
                defaults["android_dir"] = data["android_dir"]
            for app_id, app in (data.get("apps") or {}).items():
                if all(isinstance(app.get(f), str) for f in ("name", "repo", "pattern", "dir")):
                    defaults["apps"][app_id] = {
                        "name": app["name"], "repo": app["repo"], "pattern": app["pattern"],
                        "dir": app["dir"], "allow_prerelease": bool(app.get("allow_prerelease")),
                        "compat_tool": apps.current_tool_name(app.get("compat_tool")),
                        "installed": app.get("installed"),
                        "shortcut": app.get("shortcut"),
                    }
        except (OSError, ValueError, AttributeError):
            pass
        return defaults

    def _save_checks(self):
        try:
            check_cache.save(CHECKS_FILE, self.version, self.last_check, self.latest, self.self_latest,
                             self.rate_limited_until)
        except (OSError, TypeError, ValueError) as exc:
            decky.logger.warning(f"saving update check results failed: {exc}")

    def _save_settings(self):
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
        tmp.replace(SETTINGS_FILE)

    def _component_state(self, key):
        component = COMPONENTS[key]
        found = installed(component, HOME)
        current = found[0]["version"] if found else None
        latest = self.latest[key]
        return {
            "key": key,
            "label": component.label,
            "repo": component.repo,
            "target": str(target_dir(component, HOME)),
            "installed": found,
            "current": current,
            "latest": latest,
            "update_available": bool(latest) and (
                current is None or version_key(latest["version"]) > version_key(current)),
            "latest_installed": bool(latest) and any(
                version_key(i["version"]) == version_key(latest["version"]) for i in found),
            "allow_prerelease": self.settings["allow_prerelease"][key],
            "error": self.errors[key],
            "busy": key in self.jobs,
            "progress": self.progress.get(key),
            "prerequisite": self._prerequisite(component),
            "lepton": self._lepton_state() if component is LEPTON14 else None,
            "wallpaper": self._wallpaper_state() if component is LEPTON14 and found else None,
        }

    @staticmethod
    def _prerequisite(component):
        if component is not LEPTON14:
            return None
        # a kept copy of the tested build stands in for Steam's install
        kept = lepton_lock.status(HOME, lepton14_dir(HOME))["state"] == "kept"
        return {
            "label": "Steam's Lepton 14",
            "installed": kept or steam_app_installed(HOME, LEPTON14_BASE_APPID),
            "url": f"steam://install/{LEPTON14_BASE_APPID}",
        }

    def _lepton_state(self):
        state = lepton_lock.status(HOME, lepton14_dir(HOME))
        state["busy"] = self.lepton_busy
        state["error"] = self.lepton_error
        return state

    @staticmethod
    def _wallpaper_state():
        options = lepton_wallpaper.options(HOME, lepton14_dir(HOME))
        return {"options": options, "current": lepton_wallpaper.current(HOME, options)} if options else None

    async def set_lepton_wallpaper(self, choice):
        await asyncio.to_thread(lepton_wallpaper.choose, HOME, lepton14_dir(HOME), str(choice))
        return await self.get_state()

    async def _keep_lepton(self):
        """Copies Steam's Lepton 14 when it is the tested build, before a Steam update can replace it."""
        if self.lepton_busy:
            return
        state = await asyncio.to_thread(lepton_lock.status, HOME, lepton14_dir(HOME))
        if state["state"] != "keeping":
            return
        self.lepton_busy = True
        try:
            pin = await asyncio.to_thread(lepton_lock.keep_from_steam, HOME, lepton14_dir(HOME))
            if pin:
                decky.logger.info(f"kept a copy of Lepton 14 at {pin}")
                self.lepton_error = None
        except Exception as exc:
            decky.logger.error(f"keeping a copy of Lepton 14 failed: {exc}")
            self.lepton_error = f"Keeping a copy of Lepton 14 failed: {exc}"
        finally:
            self.lepton_busy = False
            await decky.emit("dd_state_changed", LEPTON14.key)

    async def _notify_lepton_untested(self):
        """Once per Steam build: Steam's Lepton 14 is not the one the tool was tested with."""
        state = await asyncio.to_thread(lepton_lock.status, HOME, lepton14_dir(HOME))
        steam = state["steam"]
        if not state["steam_untested"] or not steam or not steam["settled"]:
            return
        build = f"{steam['version']} {steam['images']}"
        if self.settings["notified"].get(LEPTON_UNTESTED_KEY) == build:
            return
        self.settings["notified"][LEPTON_UNTESTED_KEY] = build
        await asyncio.to_thread(self._save_settings)
        await decky.emit("dd_lepton_untested", steam["version"], state["tested"]["version"], state["state"] == "kept")

    async def lepton_download_started(self):
        self.lepton_busy = True
        self.lepton_error = None
        await decky.emit("dd_state_changed", LEPTON14.key)
        return await self.get_state()

    async def lepton_download_failed(self, error):
        self.lepton_busy = False
        self.lepton_error = f"Downloading Lepton 14 failed: {str(error)[:300]}"
        decky.logger.error(self.lepton_error)
        await decky.emit("dd_state_changed", LEPTON14.key)
        return await self.get_state()

    async def lepton_download_progress(self, depot):
        return await asyncio.to_thread(lepton_lock.download_progress, HOME, depot)

    async def finish_lepton_download(self, folders):
        """Makes the copy of the tested build from the depot folders Steam reported downloading."""
        try:
            pin = await asyncio.to_thread(lepton_lock.keep_from_depots, HOME, lepton14_dir(HOME), list(folders))
            decky.logger.info(f"kept a copy of Lepton 14 at {pin} from a download")
            self.lepton_error = None
        except Exception as exc:
            decky.logger.error(f"keeping a downloaded Lepton 14 failed: {exc}")
            self.lepton_error = f"Keeping the downloaded Lepton 14 failed: {exc}"
        finally:
            self.lepton_busy = False
            await decky.emit("dd_state_changed", LEPTON14.key)
        return await self.get_state()

    async def get_state(self):
        return await asyncio.to_thread(lambda: {k: self._component_state(k) for k in COMPONENTS})

    async def set_allow_prerelease(self, key, value):
        self.settings["allow_prerelease"][key] = bool(value)
        await asyncio.to_thread(self._save_settings)
        await self._check(key)
        return await self.get_state()

    async def check_updates(self):
        # someone who asks wants GitHub's answer now, not the last one; the release notes still use the old ones
        self.release_cache = {key: (0.0, releases) for key, (_, releases) in self.release_cache.items()}
        await self._check_all()
        return await self.get_state()

    def _app_keys(self):
        return [APP_PREFIX + app_id for app_id in self.settings["apps"]]

    async def _check_all(self):
        """Check everything. False makes the background loop check again next tick."""
        self.github_answered = False
        results = await asyncio.gather(
            self._check_self(), *(self._check(key) for key in [*COMPONENTS, *self._app_keys()]))
        if all(results):
            self.last_check = time.time()
            self._save_checks()
            return True
        if not self.github_answered or time.time() < self.rate_limited_until.get(apps.GITHUB, 0.0):
            # no network, or paused until the limit resets: trying again costs GitHub's limit nothing
            return False
        # one repo keeps failing: checking them all every minute would use up the limit
        self.last_check = max(self.last_check, time.time() - CHECK_INTERVAL + RETRY_INTERVAL)
        self._save_checks()
        return True

    async def _background(self):
        # time.time() rather than asyncio's monotonic clock so time spent asleep counts.
        # last_check stays put with no network, so that retries next tick; see _check_all
        while True:
            try:
                if time.time() - self.last_check >= CHECK_INTERVAL and await self._check_all():
                    await self._update_drivers()
                    await self._notify_self_update()
                    await self._notify_updates()
                    await self._notify_app_updates()
                    for key in [*COMPONENTS, *self._app_keys()]:
                        await decky.emit("dd_state_changed", key)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                decky.logger.error(f"background update check failed: {exc}")
            try:
                await self._keep_lepton()
                await self._notify_lepton_untested()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                decky.logger.error(f"Lepton 14 check failed: {exc}")
            await asyncio.sleep(TICK)

    async def _notify_updates(self):
        state = await self.get_state()
        changed = False
        for key, s in state.items():
            # only for components already installed, so nobody gets nagged about one they skipped
            if not s["current"] or not s["update_available"] or s["latest_installed"]:
                continue
            version = s["latest"]["version"]
            if self.settings["notified"].get(key) == version:
                continue
            self.settings["notified"][key] = version
            changed = True
            await decky.emit("dd_update_available", key, version)
        if changed:
            await asyncio.to_thread(self._save_settings)

    def _self_state(self):
        latest = self.self_latest
        return {
            "enabled": bool(self.self_repo and self.package_name and self.version),
            "current": self.version,
            "latest": latest,
            "update_available": bool(latest and self.version) and (
                version_key(latest["version"]) > version_key(self.version)),
            "allow_prerelease": self._self_prerelease(),
            "error": self.self_error,
        }

    def _self_prerelease(self):
        """Whether the plugin offers pre-releases of itself: until someone chooses, only if it is an experimental one."""
        chosen = self.settings.get("self_prerelease")
        return EXPERIMENTAL in (self.version or "") if chosen is None else chosen

    async def set_self_prerelease(self, value):
        self.settings["self_prerelease"] = bool(value)
        await asyncio.to_thread(self._save_settings)
        # if the check fails, don't keep offering what was just turned off
        self.self_latest = None
        state = await self.check_self_update()
        await decky.emit("dd_state_changed", SELF_KEY)
        return state

    async def get_self_state(self):
        return self._self_state()

    async def check_self_update(self):
        await self._check_self()
        return self._self_state()

    async def _check_self(self):
        if not self._self_state()["enabled"]:
            return True
        try:
            self.self_latest = pick_self_release(
                await self._fetch_releases(self.self_repo), self.package_name, self._self_prerelease())
            self.self_error = None
            self._save_checks()
            return True
        except RateLimited:
            return False
        except Exception as exc:
            decky.logger.warning(f"plugin update check failed: {exc}")
            self.self_error = f"Update check failed: {exc}"
            return False

    async def _notify_self_update(self):
        state = self._self_state()
        if not state["update_available"]:
            return
        version = state["latest"]["version"]
        if self.settings["notified"].get(SELF_KEY) == version:
            return
        self.settings["notified"][SELF_KEY] = version
        await asyncio.to_thread(self._save_settings)
        await decky.emit("dd_self_update_available", version)
        await decky.emit("dd_state_changed", SELF_KEY)

    def _rate_limit_message(self, host):
        resume = time.strftime("%H:%M", time.localtime(self.rate_limited_until[host]))
        name = "GitHub" if host == apps.GITHUB else host
        return f"{name} rate limit reached, checks resume at {resume}"

    async def _rate_limited(self, host, headers):
        """Pause every check on this host until it says the limit resets, then tell the panel."""
        reset, retry_after = headers.get("X-RateLimit-Reset", ""), headers.get("Retry-After", "")
        if reset.isdigit():
            self.rate_limited_until[host] = float(reset)
        else:
            self.rate_limited_until[host] = time.time() + (int(retry_after) if retry_after.isdigit() else 60)
        self._save_checks()
        decky.logger.warning(self._rate_limit_message(host))
        if host == apps.GITHUB:
            await decky.emit("dd_state_changed", "github")
        return RateLimited(self._rate_limit_message(host))

    async def _fetch_releases(self, repo, per_page=COMPONENT_RELEASES):
        cached = self.release_cache.get((repo, per_page))
        if cached and time.time() - cached[0] < RELEASE_CACHE_SECONDS:
            return cached[1]
        host, _ = apps.split_repo(repo)
        if time.time() < self.rate_limited_until.get(host, 0.0):
            raise RateLimited(self._rate_limit_message(host))
        url, headers = apps.releases_request(repo, per_page)
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
            async with session.get(url, headers=headers, ssl=self.ssl) as resp:
                if host == apps.GITHUB:
                    self.github_answered = True
                # 403 with nothing left is the hourly limit; Retry-After marks GitHub's secondary limit
                if resp.status in (403, 429) and (
                        resp.headers.get("X-RateLimit-Remaining") == "0" or "Retry-After" in resp.headers):
                    raise await self._rate_limited(host, resp.headers)
                if resp.status == 404:
                    raise RepoNotFound(f"Repository {repo.removeprefix(apps.GITLAB_PREFIX)} not found")
                resp.raise_for_status()
                try:
                    releases = await resp.json()
                except (aiohttp.ContentTypeError, ValueError):
                    releases = None
                if not isinstance(releases, list):
                    raise RuntimeError(f"{host} did not answer like GitHub, GitLab, Gitea or Forgejo")
        releases = apps.github_format(repo, releases)
        self.release_cache[(repo, per_page)] = (time.time(), releases)
        return releases

    async def _releases_with(self, repo, per_page, tag):
        """The repo's releases, from the last check at any age if the tag is in them, to spare GitHub's limit."""
        cached = self.release_cache.get((repo, per_page))
        if cached and any(r.get("tag_name") == tag for r in cached[1]):
            return cached[1]
        return await self._fetch_releases(repo, per_page)

    def _notes_source(self, key):
        """(repo, usual list length, installed version, release to install, picker) for release_notes, or None."""
        if key == SELF_KEY:
            latest = self.self_latest
            return latest and (self.self_repo, COMPONENT_RELEASES, self.version, latest, lambda releases: (
                release_notes.versioned(releases, release_notes.SELF_TAG, self.version, latest["tag"],
                                        self._self_prerelease())))
        latest = self.latest.get(key)
        if not latest:
            return None
        if key.startswith(APP_PREFIX):
            app = self.settings["apps"].get(key.removeprefix(APP_PREFIX))
            if not app:
                return None
            # a file this plugin didn't install could be any version
            current = (app.get("installed") or {}).get("tag") if self._apk_status(app) == "current" else None
            return app["repo"], APP_RELEASES, current, latest, lambda releases: (
                release_notes.app(releases, app["pattern"], current, latest["tag"], app["allow_prerelease"]))
        component = COMPONENTS[key]
        found = installed(component, HOME)
        current = found[0]["version"] if found else None
        return component.repo, COMPONENT_RELEASES, current, latest, lambda releases: (
            release_notes.versioned(releases, component.tag_prefix, current, latest["tag"],
                                    self.settings["allow_prerelease"][key]))

    async def get_release_notes(self, key):
        """Notes for every version after the installed one, up to the one an update installs."""
        result = {"releases": [], "complete": True, "older": False, "current": None, "error": None}
        try:
            source = await asyncio.to_thread(self._notes_source, key)
            if not source:
                raise RuntimeError("No release found")
            repo, per_page, result["current"], latest, pick = source
            releases = await self._releases_with(repo, per_page, latest["tag"])
            result.update(await asyncio.to_thread(pick, releases))
            # a shorter list than asked for is the whole list
            if not result["complete"] and len(releases) >= per_page:
                more = await self._releases_with(repo, ALL_RELEASES, latest["tag"])
                result.update(await asyncio.to_thread(pick, more))
        except Exception as exc:
            decky.logger.warning(f"release notes for {key} failed: {exc}")
            # notes already picked from the shorter list are still shown, marked incomplete
            if not result["releases"]:
                result["error"] = str(exc) or type(exc).__name__
        return result

    async def _check(self, key):
        if key.startswith(APP_PREFIX):
            return await self._check_app(key)
        component = COMPONENTS[key]
        try:
            releases = await self._fetch_releases(component.repo)
            latest = pick_release(component, releases, self.settings["allow_prerelease"][key])
            self.latest[key] = latest
            self.errors[key] = None if latest else "No matching release found"
            self._save_checks()
            return True
        except RateLimited as exc:
            # the last result stays on screen; the panel shows GitHub's pause once, but no other host's
            if apps.split_repo(component.repo)[0] != apps.GITHUB:
                self.errors[key] = str(exc)
            return False
        except Exception as exc:
            decky.logger.warning(f"update check for {key} failed: {exc}")
            self.errors[key] = f"Update check failed: {exc}"
            # a missing repo stays missing, so retrying every minute would only burn the rate limit
            return isinstance(exc, RepoNotFound)

    async def get_github_status(self):
        until = self.rate_limited_until.get(apps.GITHUB, 0.0)
        return {"rate_limited_until": until if until > time.time() else None}

    async def install(self, key):
        await self._start_install(key)
        return await self.get_state()

    async def install_all(self, keys):
        known = {*COMPONENTS, *self._app_keys()}
        for key in keys:
            if key in known:
                await self._start_install(key)
        return await self.get_state()

    async def _start_install(self, key):
        if key in self.jobs:
            return
        if not self.latest.get(key):
            await self._check(key)
        release = self.latest.get(key)
        if not release:
            return
        self.errors[key] = None
        self.cancel.discard(key)
        self.jobs[key] = asyncio.get_running_loop().create_task(self._install(key, release))
        # the first download progress only comes with the first data, which can take a while
        await self._report(key, "connecting")

    async def remove_old_versions(self, key):
        if key != PROTON.key or key in self.jobs:
            return await self.get_state()
        try:
            removed = await asyncio.to_thread(remove_old_proton, HOME)
            decky.logger.info(f"removed old proton versions: {removed}")
        except Exception as exc:
            decky.logger.error(f"removing old proton versions failed: {exc}")
            self.errors[key] = f"Remove failed: {exc}"
        return await self.get_state()

    async def cancel_install(self, key):
        if key in self.jobs:
            self.cancel.add(key)
        return await self.get_state()

    async def _report(self, key, stage, done=0, total=0):
        self.progress[key] = {"stage": stage, "done": done, "total": total}
        await decky.emit("dd_progress", key, self.progress[key])

    async def _install(self, key, release):
        app_id = key.removeprefix(APP_PREFIX) if key.startswith(APP_PREFIX) else None
        component = COMPONENTS.get(key)
        work = WORK_DIR / key.replace(":", "-")
        outcome = "error"
        try:
            await asyncio.to_thread(shutil.rmtree, work, True)
            work.mkdir(parents=True)
            free = shutil.disk_usage(work).free
            factor = 2 if app_id else 4
            if release["size"] and free < release["size"] * factor:
                raise RuntimeError(
                    f"Not enough free space: need ~{release['size'] * factor >> 20} MB, have {free >> 20} MB")
            timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=60)
            async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
                expected = await self._expected_checksum(session, release)
                archive = work / ("download.apk" if app_id else release["asset"])
                await self._download(session, key, release, archive, expected)
            await self._report(key, "installing")
            staging = work / "extract"
            staging.mkdir()
            if app_id:
                dest = await self._finish_app(app_id, release, archive)
            elif component is PROTON:
                dest = await asyncio.to_thread(install_proton, archive, staging, HOME)
            elif component is LEPTON14:
                dest = await asyncio.to_thread(install_lepton14, archive, staging, HOME)
            else:
                dest = await asyncio.to_thread(install_turnip, archive, staging, HOME, release["version"])
            decky.logger.info(f"installed {release['tag']} to {dest}")
            if component is LEPTON14:
                await self._keep_lepton()
                await self._update_drivers()
            outcome = "done"
            await self._report(key, "done")
        except Cancelled:
            outcome = "cancelled"
            await self._report(key, "cancelled")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            decky.logger.error(f"install of {key} failed: {exc}")
            self.errors[key] = f"Install failed: {exc}"
            await self._report(key, "error")
        finally:
            self.jobs.pop(key, None)
            self.cancel.discard(key)
            await asyncio.to_thread(shutil.rmtree, work, True)
            if app_id and app_id in self.settings["apps"]:
                await self._app_done(app_id, outcome)
            await decky.emit("dd_state_changed", key)

    async def _expected_checksum(self, session, release):
        for checksum in release["checksums"]:
            async with session.get(checksum["url"], ssl=self.ssl) as resp:
                resp.raise_for_status()
                text = await resp.text()
            parsed = parse_checksum(text, release["asset"])
            if parsed:
                return parsed
        if release["checksums"]:
            raise RuntimeError("Checksum file does not list the archive")
        if release.get("digest"):
            return "sha256", release["digest"]
        decky.logger.warning(f"{release['tag']} has no checksum file; skipping verification")
        return None

    async def _download(self, session, key, release, archive, expected):
        digest = hashlib.new(expected[0]) if expected else None
        done, last = 0, 0.0
        async with session.get(release["url"], ssl=self.ssl) as resp:
            resp.raise_for_status()
            total = resp.content_length or release["size"]
            with archive.open("wb") as out:
                async for chunk in resp.content.iter_chunked(CHUNK):
                    if key in self.cancel:
                        raise Cancelled()
                    out.write(chunk)
                    if digest:
                        digest.update(chunk)
                    done += len(chunk)
                    now = time.monotonic()
                    if now - last > 0.5:
                        last = now
                        await self._report(key, "downloading", done, total)
        await self._report(key, "verifying", done, total)
        if digest and digest.hexdigest() != expected[1]:
            raise RuntimeError("Checksum mismatch, download was corrupted")

    def _app_state(self, app_id):
        app = self.settings["apps"][app_id]
        key = APP_PREFIX + app_id
        status = self._apk_status(app)
        installed = app.get("installed") or {}
        latest = self.latest.get(key)
        return {
            "id": app_id,
            "key": key,
            "name": app["name"],
            "repo": app["repo"],
            "pattern": app["pattern"],
            "dir": app["dir"],
            "path": str(apps.apk_path(app)),
            "status": status,
            "current": installed.get("tag") if status == "current" else None,
            "latest": latest,
            "update_available": bool(latest) and (
                status != "current" or (latest["tag"], latest["asset"]) != (installed.get("tag"), installed.get("asset"))),
            "allow_prerelease": app["allow_prerelease"],
            "compat_tool": app.get("compat_tool") or apps.default_compat_tool(self._lepton14_installed()),
            "second_screen": self._second_screen(app),
            "driver": self._driver(app),
            "shortcut": app.get("shortcut"),
            "error": self.errors.get(key),
            "busy": key in self.jobs,
            "progress": self.progress.get(key),
        }

    @staticmethod
    def _second_screen(app):
        """Whether Lepton 14 gives the app the second screen; None when there is none to give."""
        if not lepton_screen.available(HOME, lepton14_dir(HOME)):
            return None
        return lepton_screen.enabled(HOME, apps.apk_path(app))

    @staticmethod
    def _lepton14_installed():
        return bool(installed(LEPTON14, HOME))

    @staticmethod
    def _lepton14_steam_name():
        """The name Steam knows the Lepton 14 tool by: the old one while only it is installed, or until Steam
        has started with the new one, since Steam drops a game's tool when given a name it doesn't know."""
        old, new = proton_dir(HOME) / OLD_LEPTON14_FOLDER, proton_dir(HOME) / LEPTON14_FOLDER
        if (old / "compatibilitytool.vdf").is_file() and not (
                (new / "compatibilitytool.vdf").is_file() and lepton_rename.steam_has(new, HOME)):
            return apps.OLD_LEPTON14_TOOL
        return apps.LEPTON14_TOOL

    def _steam_tool(self, name):
        return self._lepton14_steam_name() if name == apps.LEPTON14_TOOL else name

    def _lepton_rename_state(self):
        """Games to move to the Lepton 14 tool's new name, once Steam knows it; None when there is nothing to do."""
        old, new = proton_dir(HOME) / OLD_LEPTON14_FOLDER, proton_dir(HOME) / LEPTON14_FOLDER
        if not old.is_dir():
            return None
        ready = (new / "compatibilitytool.vdf").is_file() and lepton_rename.steam_has(new, HOME)
        appids = set(lepton_rename.mapped_apps(HOME, apps.OLD_LEPTON14_TOOL))
        appids.update(a["shortcut"] for a in self.settings["apps"].values() if isinstance(a.get("shortcut"), int))
        return {"ready": ready, "from": apps.OLD_LEPTON14_TOOL, "to": apps.LEPTON14_TOOL, "appids": sorted(appids)}

    async def lepton_rename_state(self):
        return await asyncio.to_thread(self._lepton_rename_state)

    async def lepton_rename_log(self, text):
        decky.logger.info(f"Lepton 14 rename: {str(text)[:2000]}")

    async def finish_lepton_rename(self):
        """The frontend moved every game on the old name: the old tool folder goes."""
        state = await asyncio.to_thread(self._lepton_rename_state)
        if state and state["ready"]:
            await asyncio.to_thread(shutil.rmtree, proton_dir(HOME) / OLD_LEPTON14_FOLDER, True)
            decky.logger.info(f"moved Steam's games to {apps.LEPTON14_TOOL} and removed {OLD_LEPTON14_FOLDER}")
            await decky.emit("dd_state_changed", LEPTON14.key)
        return await self.get_state()

    def _apk_status(self, app):
        """missing, current (the file is the one recorded at install) or unknown."""
        path = apps.apk_path(app)
        try:
            st = path.stat()
        except OSError:
            return "missing"
        installed = app.get("installed")
        if not installed:
            return "unknown"
        cached = self.apk_hashes.get(str(path))
        if cached and cached[:2] == (st.st_size, st.st_mtime_ns):
            sha = cached[2]
        else:
            sha = apps.sha256_file(path)
            self.apk_hashes[str(path)] = (st.st_size, st.st_mtime_ns, sha)
        return "current" if sha == installed.get("sha256") else "unknown"

    def _apps_state(self):
        ids = sorted(self.settings["apps"], key=lambda i: self.settings["apps"][i]["name"].lower())
        return {
            "default_dir": self.settings["android_dir"],
            "apps": [self._app_state(app_id) for app_id in ids],
            "drivers": [{"id": driver["id"], "name": f"{driver['name']} {driver['version']}"}
                        for driver in lepton_drivers.tested(lepton14_dir(HOME))],
            "compat_tools": apps.compat_tools(self._lepton14_installed(), self._lepton14_steam_name()),
        }

    async def get_apps_state(self):
        return await asyncio.to_thread(self._apps_state)

    async def _check_app(self, key):
        app = self.settings["apps"].get(key.removeprefix(APP_PREFIX))
        if not app:
            return True
        # False makes the background loop retry everything each minute. Another host being down mustn't do
        # that to GitHub's limit; with no network at all the GitHub checks fail too and bring the retry
        elsewhere = apps.split_repo(app["repo"])[0] != apps.GITHUB
        try:
            releases = await self._fetch_releases(app["repo"], per_page=APP_RELEASES)
            self.latest[key], self.errors[key] = apps.pick_app_release(
                releases, app["pattern"], app["allow_prerelease"])
            self._save_checks()
            return True
        except RateLimited as exc:
            # the panel only shows GitHub's pause, so another host's goes on the app
            if elsewhere:
                self.errors[key] = str(exc)
            return elsewhere
        except Exception as exc:
            decky.logger.warning(f"update check for {app['repo']} failed: {exc}")
            self.errors[key] = f"Update check failed: {exc}"
            # a missing repo stays missing, so retrying every minute would only burn the rate limit
            return elsewhere or isinstance(exc, RepoNotFound)

    async def _notify_app_updates(self):
        state = await self.get_apps_state()
        changed = False
        for s in state["apps"]:
            # only apps whose file is the one this plugin installed, so a hand-replaced APK stays quiet
            if s["status"] != "current" or not s["update_available"]:
                continue
            version = s["latest"]["tag"]
            if self.settings["notified"].get(s["key"]) == version:
                continue
            self.settings["notified"][s["key"]] = version
            changed = True
            await decky.emit("dd_app_update_available", s["id"], s["name"], version)
        if changed:
            await asyncio.to_thread(self._save_settings)

    def _place_apk(self, app, archive):
        apps.check_apk(archive)
        sha = apps.sha256_file(archive)
        dest = apps.apk_path(app)
        apps.install_apk(archive, dest)
        st = dest.stat()
        self.apk_hashes[str(dest)] = (st.st_size, st.st_mtime_ns, sha)
        return dest, sha

    async def _finish_app(self, app_id, release, archive):
        app = self.settings["apps"][app_id]
        dest, sha = await asyncio.to_thread(self._place_apk, app, archive)
        app["installed"] = {"tag": release["tag"], "asset": release["asset"], "sha256": sha}
        self.settings["notified"].pop(APP_PREFIX + app_id, None)
        await asyncio.to_thread(self._save_settings)
        return str(dest)

    def _shortcut_spec(self, app_id):
        """What the frontend needs to add the app to Steam, as the Armada Store does.

        existing lists shortcuts already launching this APK, so one made elsewhere is reused.
        """
        app = self.settings["apps"][app_id]
        path = apps.apk_path(app)
        return {
            "name": app["name"],
            "exe": str(path),
            "startDir": str(path.parent),
            "launchOptions": apps.launch_options(),
            "compatTool": self._steam_tool(app.get("compat_tool") or apps.default_compat_tool(self._lepton14_installed())),
            "existing": apps.find_shortcuts(HOME, path),
        }

    async def _app_done(self, app_id, outcome):
        app = self.settings["apps"][app_id]
        spec = None
        if outcome == "done" and not app.get("shortcut"):
            spec = await asyncio.to_thread(self._shortcut_spec, app_id)
        await decky.emit("dd_app_done", app_id, app["name"], outcome, spec)

    async def shortcut_spec(self, app_id):
        if app_id not in self.settings["apps"]:
            return None
        return await asyncio.to_thread(self._shortcut_spec, app_id)

    async def set_app_shortcut(self, app_id, appid):
        app = self.settings["apps"].get(app_id)
        if app:
            app["shortcut"] = int(appid) if appid else None
            await asyncio.to_thread(self._save_settings)
            await decky.emit("dd_state_changed", APP_PREFIX + app_id)
        return await self.get_apps_state()

    async def set_app_compat_tool(self, app_id, tool):
        app = self.settings["apps"].get(app_id)
        if app and tool in (apps.LEPTON14_TOOL, apps.ARMADA_LEPTON_TOOL):
            app["compat_tool"] = tool
            await asyncio.to_thread(self._save_settings)
        return await self.get_apps_state()

    async def set_app_second_screen(self, app_id, value):
        app = self.settings["apps"].get(app_id)
        if app:
            await asyncio.to_thread(lepton_screen.choose, HOME, apps.apk_path(app), bool(value))
        return await self.get_apps_state()

    @staticmethod
    def _driver(app):
        """The id of the app's driver if the installed tool can use it, otherwise ""."""
        picked = lepton_drivers.current(HOME, apps.apk_path(app))
        return picked if any(d["id"] == picked for d in lepton_drivers.tested(lepton14_dir(HOME))) else ""

    async def set_app_driver(self, app_id, driver_id):
        """Gives the app a driver, downloaded first if it isn't there yet; "" gives it the system's."""
        app = self.settings["apps"].get(app_id)
        if not app:
            return await self._result()
        try:
            if driver_id:
                driver = next(
                    (d for d in lepton_drivers.tested(lepton14_dir(HOME)) if d["id"] == driver_id), None)
                if not driver:
                    raise ValueError("The installed Lepton 14 doesn't support this driver")
                await self._get_driver(driver)
            await asyncio.to_thread(lepton_drivers.choose, HOME, apps.apk_path(app), driver_id)
        except Exception as exc:
            decky.logger.warning(f"setting the driver of {app['name']} failed: {exc}")
            return await self._result(str(exc) or type(exc).__name__)
        return await self._result()

    async def _get_driver(self, driver):
        """Downloads a driver from its author's release, unless this version is there already."""
        async with self.driver_lock:
            if await asyncio.to_thread(lepton_drivers.is_installed, HOME, driver):
                return
            name = f"{driver['name']} {driver['version']}"
            timeout = aiohttp.ClientTimeout(total=300, sock_connect=30, sock_read=60)
            async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
                async with session.get(driver["url"], ssl=self.ssl) as resp:
                    if resp.status == 404:
                        raise RuntimeError(f"{name} is no longer available from its author")
                    resp.raise_for_status()
                    archive = await resp.read()
            if hashlib.sha256(archive).hexdigest() != driver["sha256"]:
                raise RuntimeError(f"The download of {name} isn't the file this was tested with")
            await asyncio.to_thread(lepton_drivers.install, HOME, driver, io.BytesIO(archive))
            decky.logger.info(f"installed the driver {name}")

    async def _update_drivers(self):
        """Brings the drivers apps use to the version the installed tool was tested with. Until that works, they
        keep the one they have."""
        for driver in await asyncio.to_thread(
                lambda: lepton_drivers.outdated(HOME, lepton_drivers.tested(lepton14_dir(HOME)))):
            try:
                await self._get_driver(driver)
            except Exception as exc:
                decky.logger.warning(f"updating the driver {driver['name']} failed: {exc}")

    async def _result(self, error=None):
        return {"error": error, "state": await self.get_apps_state()}

    async def preview_app(self, repo, pattern, allow_prerelease=False, source=None):
        try:
            repo, pattern = apps.parse_repo(repo, source), apps.parse_pattern(pattern)
            releases = await self._fetch_releases(repo, per_page=APP_RELEASES)
            release, error = apps.pick_app_release(releases, pattern, bool(allow_prerelease))
            return {"error": error, "release": release}
        except Exception as exc:
            return {"error": str(exc), "release": None}

    async def add_app(self, repo, pattern, name, folder, source=None, allow_prerelease=False):
        try:
            app = {
                "repo": apps.parse_repo(repo, source),
                "pattern": apps.parse_pattern(pattern),
                "name": apps.parse_name(name),
                "dir": apps.parse_dir(folder, HOME) if (folder or "").strip() else self.settings["android_dir"],
                "allow_prerelease": bool(allow_prerelease),
                "compat_tool": None,
                "installed": None,
                "shortcut": None,
            }
        except ValueError as exc:
            return await self._result(str(exc))
        path = apps.apk_path(app)
        if any(apps.apk_path(other) == path for other in self.settings["apps"].values()):
            return await self._result(f"Another app already uses {path}")
        app_id = secrets.token_hex(4)
        self.settings["apps"][app_id] = app
        await asyncio.to_thread(self._save_settings)
        await self._check(APP_PREFIX + app_id)
        return await self._result()

    async def edit_app(self, app_id, repo, pattern, source=None):
        app = self.settings["apps"].get(app_id)
        if not app:
            return await self._result("App not found")
        try:
            app["repo"], app["pattern"] = apps.parse_repo(repo, source), apps.parse_pattern(pattern)
        except ValueError as exc:
            return await self._result(str(exc))
        self.latest.pop(APP_PREFIX + app_id, None)
        await asyncio.to_thread(self._save_settings)
        await self._check(APP_PREFIX + app_id)
        return await self._result()

    async def remove_app(self, app_id, delete_files=False):
        key = APP_PREFIX + app_id
        app = self.settings["apps"].get(app_id)
        if not app:
            return await self._result()
        if key in self.jobs:
            return await self._result("Wait for the download to finish first")
        if delete_files:
            try:
                await asyncio.to_thread(apps.remove_apk, app)
            except OSError as exc:
                return await self._result(f"Could not delete {apps.apk_path(app)}: {exc}")
        # nothing here could turn it back on once the app is gone
        await asyncio.to_thread(lepton_screen.choose, HOME, apps.apk_path(app), True)
        try:
            await asyncio.to_thread(lepton_drivers.choose, HOME, apps.apk_path(app), "")
        except (OSError, ValueError) as exc:
            decky.logger.warning(f"forgetting the driver of {app['name']} failed: {exc}")
        del self.settings["apps"][app_id]
        self.settings["notified"].pop(key, None)
        for store in (self.latest, self.errors, self.progress):
            store.pop(key, None)
        await asyncio.to_thread(self._save_settings)
        return await self._result()

    async def browse_start(self, folder):
        return await asyncio.to_thread(apps.nearest_dir, folder, HOME)

    async def set_android_dir(self, folder):
        try:
            self.settings["android_dir"] = apps.parse_dir(folder, HOME)
        except ValueError as exc:
            return await self._result(str(exc))
        await asyncio.to_thread(self._save_settings)
        return await self._result()

    async def set_app_prerelease(self, app_id, value):
        app = self.settings["apps"].get(app_id)
        if app:
            app["allow_prerelease"] = bool(value)
            await asyncio.to_thread(self._save_settings)
            await self._check(APP_PREFIX + app_id)
        return await self.get_apps_state()

    async def install_app(self, app_id):
        if app_id in self.settings["apps"]:
            await self._start_install(APP_PREFIX + app_id)
        return await self.get_apps_state()

    async def cancel_app(self, app_id):
        if APP_PREFIX + app_id in self.jobs:
            self.cancel.add(APP_PREFIX + app_id)
        return await self.get_apps_state()
