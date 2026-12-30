import os
import tempfile
import unittest
from pathlib import Path

from decky_compat import lepton_screen


class LeptonScreenTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.file = self.home / ".local/share/lepton14-dcl/second-screen-off"

    def test_available_with_tool_support_and_a_second_screen(self):
        tool, run = self.home / "tool", self.home / "run"
        session = run / str(os.stat(self.home).st_uid)
        tool.mkdir()
        session.mkdir(parents=True)

        def available():
            return lepton_screen.available(self.home, tool, run)

        self.assertFalse(available())
        (tool / "second-screen.jar").touch()
        self.assertFalse(available())
        (session / "gamescope-secondary").touch()
        self.assertTrue(available())
        (tool / "second-screen.jar").unlink()
        self.assertFalse(available())

    def test_on_until_turned_off(self):
        one, two = Path("/games/My App/My App.apk"), Path("/games/B/B.apk")
        self.assertTrue(lepton_screen.enabled(self.home, one))
        lepton_screen.choose(self.home, one, True)
        self.assertFalse(self.file.exists())
        lepton_screen.choose(self.home, one, False)
        lepton_screen.choose(self.home, two, False)
        lepton_screen.choose(self.home, two, False)
        self.assertEqual(self.file.read_text(), f"{one}\n{two}\n")
        lepton_screen.choose(self.home, one, True)
        self.assertTrue(lepton_screen.enabled(self.home, one))
        self.assertFalse(lepton_screen.enabled(self.home, two))
        self.assertEqual(self.file.read_text(), f"{two}\n")


if __name__ == "__main__":
    unittest.main()
