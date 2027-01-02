import asyncio
import hashlib
import importlib
import io
import json
import logging
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock


class UpdateChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        decky = types.ModuleType("decky")
        for name in ("DECKY_USER_HOME", "DECKY_HOME", "DECKY_PLUGIN_DIR", "DECKY_PLUGIN_RUNTIME_DIR",
                     "DECKY_PLUGIN_SETTINGS_DIR", "DECKY_PLUGIN_LOG_DIR"):
            setattr(decky, name, tmp.name)
        decky.DECKY_PLUGIN_VERSION = "0.0.0"
        decky.DECKY_USER = "user"
        decky.logger = logging.getLogger("test_update_checks")
        decky.logger.disabled = True
        decky.emit = mock.AsyncMock()
        # main.py is loaded fresh, against these instead of Decky's own
        patch = mock.patch.dict(sys.modules, {"decky": decky, "aiohttp": mock.MagicMock()})
        patch.start()
        self.addCleanup(patch.stop)
        sys.modules.pop("main", None)
        self.main = importlib.import_module("main")
        self.plugin = self.main.Plugin.__new__(self.main.Plugin)
        self.plugin.settings = {"apps": {}, "allow_prerelease": {key: False for key in self.main.COMPONENTS}}
        self.plugin.latest, self.plugin.errors, self.plugin.release_cache = {}, {}, {}
        self.plugin.last_check = 0.0
        self.plugin.github_answered, self.plugin.rate_limited_until, self.plugin.ssl = False, {}, None
        self.plugin._save_checks = lambda: None
        self.plugin._check_self = mock.AsyncMock(return_value=True)

    def check_all(self, error=None):
        self.plugin._fetch_releases = mock.AsyncMock(side_effect=error, return_value=[])
        return asyncio.run(self.plugin._check_all())

    def test_a_missing_repo_does_not_repeat_the_check(self):
        self.assertTrue(self.check_all(self.main.RepoNotFound("Repository a/b not found")))
        self.assertGreater(self.plugin.last_check, 0)
        self.assertIn("not found", self.plugin.errors["proton"])

    def test_other_failures_do(self):
        self.assertFalse(self.check_all(RuntimeError("no network")))
        self.assertFalse(self.check_all(self.main.RateLimited("limit reached")))
        self.assertEqual(self.plugin.last_check, 0.0)

    def requests_in_six_hours(self, answer):
        """Requests sent by the background loop's checks, one tick a minute, when answer(url) replies."""
        sent, now = [], [1_000_000.0]

        def get(url, **_):
            sent.append(url)
            response = mock.MagicMock()
            response.__aenter__ = mock.AsyncMock(side_effect=lambda: answer(url, now[0]))
            response.__aexit__ = mock.AsyncMock(return_value=False)
            return response

        session = mock.MagicMock()
        session.__aenter__ = mock.AsyncMock(return_value=mock.Mock(get=get))
        session.__aexit__ = mock.AsyncMock(return_value=False)
        self.main.aiohttp.ClientSession = mock.Mock(return_value=session)

        async def ticks():
            for _ in range(6 * 60):
                if now[0] - self.plugin.last_check >= self.main.CHECK_INTERVAL:
                    await self.plugin._check_all()
                now[0] += self.main.TICK

        with mock.patch.object(self.main.time, "time", lambda: now[0]):
            asyncio.run(ticks())
        return sent

    @staticmethod
    def reply(status=200, headers=None):
        response = mock.Mock(status=status, headers=headers or {}, json=mock.AsyncMock(return_value=[]))
        if status >= 400:
            response.raise_for_status.side_effect = RuntimeError(f"status {status}")
        return response

    def test_a_repo_that_keeps_failing_is_checked_hourly(self):
        sent = self.requests_in_six_hours(lambda url, _: self.reply(500 if "Proton" in url else 200))
        self.assertEqual(len(sent), 6 * len(self.main.COMPONENTS))

    def test_no_network_retries_every_tick(self):
        def answer(*_):
            raise OSError("no network")
        self.assertEqual(len(self.requests_in_six_hours(answer)), 6 * 60 * len(self.main.COMPONENTS))
        self.assertEqual(self.plugin.last_check, 0.0)

    def test_checks_resume_when_the_limit_resets(self):
        reset = 1_000_000 + 1800
        limited = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)}
        sent = self.requests_in_six_hours(
            lambda _, now: self.reply(403, limited) if now < reset else self.reply())
        self.assertLessEqual(len(sent), 2 * len(self.main.COMPONENTS))
        self.assertEqual(self.plugin.last_check, reset)

    def test_a_failure_does_not_bring_the_next_check_forward(self):
        self.plugin.last_check = recent = self.main.time.time() - 60
        self.plugin._fetch_releases = mock.AsyncMock(side_effect=self.answered_then_failed)
        asyncio.run(self.plugin._check_all())
        self.assertEqual(self.plugin.last_check, recent)

    def answered_then_failed(self, *_, **__):
        self.plugin.github_answered = True
        raise RuntimeError("status 500")

    def test_only_githubs_limit_is_left_to_the_panel(self):
        self.check_all(self.main.RateLimited("gitlab.com rate limit reached"))
        self.assertIn("gitlab.com", self.plugin.errors["proton"])
        self.assertNotIn("lepton14", self.plugin.errors)

    def test_asking_for_a_check_skips_recent_answers(self):
        self.plugin.release_cache = {("a/b", 1): (self.main.time.time(), ["old"])}
        self.plugin._check_all = mock.AsyncMock()
        self.plugin.get_state = mock.AsyncMock()
        asyncio.run(self.plugin.check_updates())
        self.assertEqual(self.plugin.release_cache, {("a/b", 1): (0.0, ["old"])})

    def test_adding_an_app_can_allow_prereleases(self):
        folder = self.main.HOME
        self.plugin.settings["android_dir"] = str(folder)
        self.plugin._save_settings = lambda: None
        self.plugin.get_apps_state = mock.AsyncMock(return_value={})
        self.plugin._fetch_releases = mock.AsyncMock(return_value=[
            {"tag_name": "v1", "prerelease": True, "published_at": "2027-01-01T00:00:00Z",
             "assets": [{"name": "App-1.apk", "browser_download_url": "https://x.test/App-1.apk"}]}])
        for name, allowed in (("Stable", False), ("Beta", True)):
            result = asyncio.run(self.plugin.add_app("a/b", "App-*.apk", name, "", "github", allowed))
            self.assertIsNone(result["error"])
        found = {app["name"]: (app["allow_prerelease"], self.plugin.latest[self.main.APP_PREFIX + app_id])
                 for app_id, app in self.plugin.settings["apps"].items()}
        self.assertEqual(found["Stable"], (False, None))
        self.assertTrue(found["Beta"][0])
        self.assertEqual(found["Beta"][1]["tag"], "v1")

    def test_an_install_shows_before_the_server_answers(self):
        key = self.main.PROTON.key
        self.plugin.latest[key] = {"tag": "v1"}
        self.plugin.jobs, self.plugin.progress, self.plugin.cancel = {}, {}, set()

        async def start():
            self.plugin._install = mock.AsyncMock(side_effect=asyncio.Event().wait)
            await asyncio.gather(self.plugin._start_install(key), self.plugin._start_install(key))
            await asyncio.sleep(0)
            self.plugin._install.assert_called_once()
            self.plugin.jobs[key].cancel()

        asyncio.run(start())
        connecting = {"stage": "connecting", "done": 0, "total": 0}
        self.assertEqual(self.plugin.progress[key], connecting)
        self.main.decky.emit.assert_awaited_once_with("dd_progress", key, connecting)

    def test_update_all_starts_each_known_key_once(self):
        self.plugin.settings["apps"] = {"aa": {}}
        app = self.main.APP_PREFIX + "aa"
        self.plugin.latest.update({"proton": {"tag": "v1"}, app: {"tag": "v2"}})
        self.plugin.jobs, self.plugin.progress, self.plugin.cancel = {}, {}, set()
        self.plugin._install, self.plugin.get_state = mock.AsyncMock(), mock.AsyncMock()
        asyncio.run(self.plugin.install_all(["proton", app, "app:gone", "proton"]))
        self.assertEqual(list(self.plugin.jobs), ["proton", app])

    def test_the_plugin_offers_pre_releases_of_itself_when_allowed(self):
        del self.plugin._check_self
        self.plugin.package_name, self.plugin.self_repo = "dcl", "a/b"
        self.plugin.self_latest = self.plugin.self_error = None
        self.plugin.settings = self.plugin._load_settings()
        self.plugin._fetch_releases = mock.AsyncMock(return_value=[
            {"tag_name": tag, "prerelease": "-" in tag,
             "assets": [{"name": f"dcl-{tag}.zip", "browser_download_url": "https://x.test/a.zip"}]}
            for tag in ("v0.9.5", "v0.10.0-experimental.2")])

        async def steps():
            # starts on only in an experimental version
            for version, allowed in (("0.9.5", False), ("0.10.0-experimental.1", True)):
                self.plugin.version = version
                state = await self.plugin.check_self_update()
                self.assertEqual((state["allow_prerelease"], state["update_available"]), (allowed, allowed))
            self.assertFalse((await self.plugin.set_self_prerelease(False))["update_available"])
            self.plugin.version = "0.9.5"
            state = await self.plugin.set_self_prerelease(True)
            self.assertEqual(state["latest"]["version"], "0.10.0-experimental.2")
            self.assertTrue(state["update_available"])
            self.assertIs(self.plugin._load_settings()["self_prerelease"], True)
            self.plugin._fetch_releases.side_effect = self.main.RateLimited("paused")
            self.assertFalse((await self.plugin.set_self_prerelease(False))["update_available"])

        asyncio.run(steps())

    def driver_setup(self, archive, status=200):
        """An app, a tool that lists one driver, and a server that answers with the archive"""
        home = Path(self.main.HOME)
        library = b"new driver"
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as file:
            file.writestr("a.so", library)
        good = out.getvalue()
        tool = self.main.proton_dir(home) / self.main.LEPTON14_FOLDER
        tool.mkdir(parents=True)
        (tool / "vulkan-dispatcher.so").touch()
        (tool / "tested-drivers.json").write_text(json.dumps([{
            "id": "turnipz", "name": "TurnipZ", "version": "0.6.0", "page": "https://x.test", "library": "a.so",
            "url": "https://x.test/a.zip", "sha256": hashlib.sha256(good).hexdigest(),
            "library_sha256": hashlib.sha256(library).hexdigest()}]))
        self.plugin.settings["apps"] = {"aa": {"name": "App", "dir": str(home / "App")}}
        self.plugin.driver_lock = asyncio.Lock()
        self.plugin.get_apps_state = mock.AsyncMock(return_value={})
        response = mock.MagicMock(status=status)
        response.read = mock.AsyncMock(return_value=archive or good)
        get = mock.MagicMock()
        get.return_value.__aenter__ = mock.AsyncMock(return_value=response)
        get.return_value.__aexit__ = mock.AsyncMock(return_value=False)
        session = self.main.aiohttp.ClientSession.return_value
        session.__aenter__ = mock.AsyncMock(return_value=mock.MagicMock(get=get))
        session.__aexit__ = mock.AsyncMock(return_value=False)
        return get, home / ".local/share/lepton14-dcl/drivers/turnipz"

    def test_a_driver_is_downloaded_once(self):
        get, folder = self.driver_setup(None)
        app = self.plugin.settings["apps"]["aa"]

        async def steps():
            for driver in ("turnipz", "", "turnipz"):
                self.assertIsNone((await self.plugin.set_app_driver("aa", driver))["error"])
                self.assertEqual(self.plugin._driver(app), driver)
            get.assert_called_once()
            # the tool was updated, and lists another version
            (folder / "driver.json").write_text("{}")
            await self.plugin._update_drivers()
            self.assertEqual(get.call_count, 2)
            self.assertIn("support", (await self.plugin.set_app_driver("aa", "other"))["error"])
            self.assertEqual(self.plugin._driver(app), "turnipz")

        asyncio.run(steps())
        self.assertEqual((folder / "driver.so").read_bytes(), b"new driver")

    def test_a_wrong_or_missing_download_changes_nothing(self):
        get, folder = self.driver_setup(b"something else")
        result = asyncio.run(self.plugin.set_app_driver("aa", "turnipz"))
        self.assertIn("isn't the file this was tested with", result["error"])
        get.return_value.__aenter__.return_value.status = 404
        self.plugin.driver_lock = asyncio.Lock()
        result = asyncio.run(self.plugin.set_app_driver("aa", "turnipz"))
        self.assertIn("no longer available", result["error"])
        self.assertFalse(folder.exists())
        self.assertEqual(self.plugin._driver(self.plugin.settings["apps"]["aa"]), "")


if __name__ == "__main__":
    unittest.main()
