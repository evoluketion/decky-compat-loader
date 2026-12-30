import asyncio
import importlib
import logging
import sys
import tempfile
import types
import unittest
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

    def test_asking_for_a_check_skips_recent_answers(self):
        self.plugin.release_cache = {("a/b", 1): (self.main.time.time(), ["old"])}
        self.plugin._check_all = mock.AsyncMock()
        self.plugin.get_state = mock.AsyncMock()
        asyncio.run(self.plugin.check_updates())
        self.assertEqual(self.plugin.release_cache, {("a/b", 1): (0.0, ["old"])})


if __name__ == "__main__":
    unittest.main()
