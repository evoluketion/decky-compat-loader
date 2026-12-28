import tempfile
import unittest
from pathlib import Path

from decky_compat import lepton_wallpaper


class LeptonWallpaperTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.tool = self.home / "tool"
        self.file = self.home / ".local/share/lepton14-dcl/wallpaper"

    def add_images(self, steam=True):
        (self.tool / "wallpapers").mkdir(parents=True)
        for name in ("lepton", "armada"):
            (self.tool / f"wallpapers/{name}.webp").touch()
        if steam:
            images = self.home / ".local/share/Steam/steamui/images"
            images.mkdir(parents=True)
            (images / "startup_steamos.png").touch()

    def current(self):
        return lepton_wallpaper.current(self.home, lepton_wallpaper.options(self.home, self.tool))

    def test_tool_without_support_offers_nothing(self):
        self.assertEqual(lepton_wallpaper.options(self.home, self.tool), [])
        with self.assertRaises(ValueError):
            lepton_wallpaper.choose(self.home, self.tool, "armada")
        self.assertFalse(self.file.exists())

    def test_offers_only_images_that_exist(self):
        self.add_images(steam=False)
        self.assertEqual(lepton_wallpaper.options(self.home, self.tool), ["lepton", "armada", "android"])

    def test_choice_is_kept(self):
        self.add_images()
        self.assertEqual(self.current(), "lepton")
        for choice in ("armada", "steamos", "android", "lepton"):
            lepton_wallpaper.choose(self.home, self.tool, choice)
            self.assertEqual(self.file.read_text(), f"{choice}\n")
            self.assertEqual(self.current(), choice)

    def test_unknown_choice(self):
        self.add_images()
        with self.assertRaises(ValueError):
            lepton_wallpaper.choose(self.home, self.tool, "../other")
        self.file.parent.mkdir(parents=True)
        self.file.write_text("other\n")
        self.assertEqual(self.current(), "lepton")


if __name__ == "__main__":
    unittest.main()
