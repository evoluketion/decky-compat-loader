import json
import tempfile
import unittest
from pathlib import Path

from decky_compat import check_cache

RELEASE = {"tag": "v0.2.0", "version": "0.2.0", "asset": "lepton14_dcl-0.2.0.tar.gz", "size": 1}


class CheckCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "data" / "checks.json")

    def tearDown(self):
        self.tmp.cleanup()

    def save(self, version="0.8.0", checked_at=1000.0, limits=None):
        check_cache.save(self.path, version, checked_at, {"lepton14": RELEASE, "app:gone": RELEASE, "turnip": None},
                         {"tag": "v0.8.0"}, limits or {})

    def test_round_trip(self):
        self.save(limits={"github.com": 2000.0})
        loaded = check_cache.load(self.path, "0.8.0", {"lepton14", "turnip", "proton"}, now=1500.0)
        self.assertEqual(loaded["checked_at"], 1000.0)
        # results for apps or components no longer there are dropped
        self.assertEqual(loaded["latest"], {"lepton14": RELEASE, "turnip": None})
        self.assertEqual(loaded["self_latest"], {"tag": "v0.8.0"})
        self.assertEqual(loaded["rate_limited_until"], {"github.com": 2000.0})

    def test_missing_or_damaged(self):
        empty = check_cache.load(self.path, "0.8.0", {"lepton14"}, now=1500.0)
        self.assertEqual(empty, {"checked_at": 0.0, "latest": {}, "self_latest": None, "rate_limited_until": {}})
        Path(self.path).parent.mkdir(parents=True)
        Path(self.path).write_text("{not json")
        self.assertEqual(check_cache.load(self.path, "0.8.0", {"lepton14"}, now=1500.0), empty)
        Path(self.path).write_text(json.dumps(["a list"]))
        self.assertEqual(check_cache.load(self.path, "0.8.0", {"lepton14"}, now=1500.0), empty)

    def test_another_version_checks_again(self):
        self.save(version="0.7.0")
        self.assertEqual(check_cache.load(self.path, "0.8.0", {"lepton14"}, now=1500.0)["checked_at"], 0.0)

    def test_future_check_or_limit_dropped(self):
        self.save(checked_at=5000.0)
        self.assertEqual(check_cache.load(self.path, "0.8.0", {"lepton14"}, now=1500.0)["checked_at"], 0.0)
        # a pause that has passed, or one further off than GitHub ever asks for, is dropped
        self.save(limits={"github.com": 1400.0, "codeberg.org": 99999.0, "gitea.example": 1600.0})
        loaded = check_cache.load(self.path, "0.8.0", {"lepton14"}, now=1500.0)
        self.assertEqual(loaded["rate_limited_until"], {"gitea.example": 1600.0})


if __name__ == "__main__":
    unittest.main()
