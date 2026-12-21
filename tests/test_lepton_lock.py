import os
import tempfile
import unittest
from pathlib import Path

from decky_compat import lepton_lock
from decky_compat.components import steam_app_installed

TESTED = "version v3\nimages i3\ndepot 11 111 4096\ndepot 12 222\n"


def write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def lepton_tree(folder, version, images):
    """The parts of a Lepton 14 folder the launcher needs, split as Steam's two depots split them."""
    scripts, image = folder, folder
    if isinstance(folder, tuple):
        scripts, image = folder
    write(scripts / "lepton", "#!/bin/sh\n")
    os.chmod(scripts / "lepton", 0o755)
    write(scripts / "liblepton" / "liblepton.sh")
    write(scripts / "version.txt", f"{version}\n")
    write(scripts / "sysbake.xattrs")
    write(image / "images" / "version.txt", f"{images}\n")
    write(image / "images" / "rootfs" / "system" / "build.prop", "ro.x=1\n")
    os.symlink("system/bin", image / "images" / "rootfs" / "bin")
    write(image / "images" / "rootfs_overlay" / "system" / "etc" / "a")
    (image / "sysbake").mkdir(parents=True, exist_ok=True)


class LeptonLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.tool = self.home / ".steam" / "steam" / "compatibilitytools.d" / "lepton14_armada"
        write(self.tool / "tested-lepton", "# comment\n" + TESTED)
        self.steamapps = self.home / ".local" / "share" / "Steam" / "steamapps"
        self.steam_lepton = self.steamapps / "common" / "Lepton 14"
        self.pins = self.home / ".local" / "share" / "lepton14-armada" / "lepton"
        self.pin = self.pins / "v3-i3"

    def tearDown(self):
        self.tmp.cleanup()

    def install_steam(self, version="v3", images="i3", flags=4):
        lepton_tree(self.steam_lepton, version, images)
        self.manifest(flags)

    def manifest(self, flags):
        write(self.steamapps / "appmanifest_5181730.acf",
              f'"AppState"\n{{\n\t"appid"\t\t"5181730"\n\t"StateFlags"\t\t"{flags}"\n'
              f'\t"installdir"\t\t"Lepton 14"\n}}\n')

    def state(self):
        return lepton_lock.status(self.home, self.tool)

    def test_reads_tested_build(self):
        self.assertEqual(lepton_lock.read_tested(self.tool),
                         {"version": "v3", "images": "i3", "depots": [[11, "111", 4096], [12, "222", 0]]})
        write(self.tool / "tested-lepton", "version v3\ndepot x 1\n")
        self.assertIsNone(lepton_lock.read_tested(self.tool))
        write(self.tool / "tested-lepton", "version ../x\nimages i3\n")
        self.assertIsNone(lepton_lock.read_tested(self.tool))
        (self.tool / "tested-lepton").unlink()
        self.assertIsNone(lepton_lock.read_tested(self.tool))
        self.assertEqual(self.state()["state"], "unmanaged")

    def test_states(self):
        self.assertEqual(self.state()["state"], "missing")
        self.install_steam("v4", "i4")
        state = self.state()
        self.assertEqual((state["state"], state["steam_untested"]), ("untested", True))
        self.assertEqual(state["steam"], {"version": "v4", "images": "i4", "settled": True})
        # the tested build mid-update is not copied yet
        self.steam_lepton.rename(self.steam_lepton.with_name("old"))
        self.install_steam(flags=1026)
        self.assertEqual(self.state()["state"], "untested")
        self.manifest(4)
        state = self.state()
        self.assertEqual((state["state"], state["steam_untested"]), ("keeping", False))
        self.assertTrue(steam_app_installed(self.home, 5181730))

    def test_keeps_steam_install(self):
        self.install_steam()
        (self.pins / "v2-i2").mkdir(parents=True)
        (self.pins / ".v3-i3.partial").mkdir()
        self.assertEqual(lepton_lock.keep_from_steam(self.home, self.tool), self.pin)
        self.assertEqual(sorted(p.name for p in self.pins.iterdir()), ["v3-i3"])
        self.assertEqual(os.readlink(self.pin / "images" / "rootfs" / "bin"), "system/bin")
        self.assertTrue(os.access(self.pin / "lepton", os.X_OK))
        # Steam's update to another build and then its removal leave the copy in use
        write(self.steam_lepton / "version.txt", "v4\n")
        state = self.state()
        self.assertEqual((state["state"], state["steam_untested"]), ("kept", True))
        (self.steamapps / "appmanifest_5181730.acf").unlink()
        self.assertEqual(self.state()["state"], "kept")
        self.assertEqual((self.pin / "version.txt").read_text(), "v3\n")

    def test_does_not_keep_other_or_unsettled_builds(self):
        self.install_steam("v4", "i3")
        self.assertIsNone(lepton_lock.keep_from_steam(self.home, self.tool))
        self.assertFalse(self.pins.exists() and any(self.pins.iterdir()))
        write(self.steam_lepton / "version.txt", "v3\n")
        self.manifest(1026)
        self.assertIsNone(lepton_lock.keep_from_steam(self.home, self.tool))
        self.assertFalse(self.pin.exists())

    def depots(self, version="v3", images="i3"):
        content = self.home / ".local" / "share" / "Steam" / "steamrtarm64" / "steamapps" / "content" / "app_5181730"
        lepton_tree((content / "depot_12", content / "depot_11"), version, images)
        return content

    def test_keeps_downloaded_depots(self):
        content = self.depots()
        # as Steam reports them, with backslashes after the platform folder
        reported = [str(content.parent.parent.parent) + "\\steamapps\\content\\app_5181730\\depot_" + d
                    for d in ("11", "12")]
        # what is on disk so far, files only
        self.assertEqual(lepton_lock.download_progress(self.home, 12), len("#!/bin/sh\n") + len("v3\n"))
        self.assertEqual(lepton_lock.download_progress(self.home, 13), 0)
        self.assertEqual(lepton_lock.keep_from_depots(self.home, self.tool, reported), self.pin)
        self.assertEqual(self.state()["state"], "kept")
        self.assertTrue(lepton_lock.complete(self.pin))
        self.assertFalse(content.exists())

    def test_rejects_wrong_downloads(self):
        content = self.depots("v4", "i3")
        both = [str(content / "depot_11"), str(content / "depot_12")]
        with self.assertRaisesRegex(RuntimeError, "not v3"):
            lepton_lock.keep_from_depots(self.home, self.tool, both)
        self.assertEqual([p.name for p in self.pins.iterdir()], [])
        with self.assertRaisesRegex(RuntimeError, "Not every part"):
            lepton_lock.keep_from_depots(self.home, self.tool, both[:1])
        outside = Path(self.tmp.name) / "elsewhere" / "content" / "app_5181730" / "depot_11"
        outside.mkdir(parents=True)
        for folder in (str(outside), str(content / "depot_13"), str(content.parent / "app_1" / "depot_11")):
            with self.assertRaisesRegex(RuntimeError, "Unexpected download folder"):
                lepton_lock.keep_from_depots(self.home, self.tool, [folder, both[1]])


if __name__ == "__main__":
    unittest.main()
