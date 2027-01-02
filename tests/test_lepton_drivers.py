import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

from decky_compat import lepton_drivers

ORIGINAL, CHANGED = b"driver\0code", b"driver\1code"


def packed(library=ORIGINAL, name="libvulkan_freedreno.so"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, library)
    return out.getvalue()


def listed(**changes):
    return {"id": "turnipz", "name": "TurnipZ", "version": "0.6.0", "page": "https://x.test", "size": 1,
            "url": "https://x.test/a.zip", "sha256": hashlib.sha256(packed()).hexdigest(),
            "library": "libvulkan_freedreno.so", "change": {"offset": 6, "from": 0, "to": 1},
            "library_sha256": hashlib.sha256(CHANGED).hexdigest(), **changes}


class LeptonDriversTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.data = self.home / ".local/share/lepton14-dcl"
        self.file = self.data / "drivers/turnipz/driver.so"

    def install(self, driver=None, library=ORIGINAL, **kwargs):
        lepton_drivers.install(self.home, driver or listed(), io.BytesIO(packed(library, **kwargs)))

    def test_only_what_the_tool_was_tested_with(self):
        tool = self.home / "tool"
        tool.mkdir()
        file = tool / "tested-drivers.json"
        file.write_text(json.dumps([listed()]))
        self.assertEqual(lepton_drivers.tested(tool), [])
        (tool / "vulkan-dispatcher.so").touch()
        self.assertEqual(lepton_drivers.tested(tool), [listed()])
        file.write_text(json.dumps([listed(id="../a"), listed(url="http://x.test"), listed(name=5), {}, 5]))
        self.assertEqual(lepton_drivers.tested(tool), [])
        for text in ("{", "{}", "null"):
            file.write_text(text)
            self.assertEqual(lepton_drivers.tested(tool), [])
        file.unlink()
        self.assertEqual(lepton_drivers.tested(tool), [])

    def test_install_with_the_change(self):
        self.assertFalse(lepton_drivers.is_installed(self.home, listed()))
        (self.data / "drivers/.new-old").mkdir(parents=True)
        self.install()
        self.assertEqual(self.file.read_bytes(), CHANGED)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o644)
        self.assertEqual(self.file.parent.stat().st_mode & 0o777, 0o755)
        self.assertEqual([f.name for f in (self.data / "drivers").iterdir()], ["turnipz"])
        self.assertTrue(lepton_drivers.is_installed(self.home, listed()))

    def test_a_new_version_replaces_the_old_one(self):
        self.install()
        new = listed(version="0.7.0", library_sha256=hashlib.sha256(b"new").hexdigest())
        del new["change"]
        self.assertEqual(lepton_drivers.outdated(self.home, [new]), [])
        lepton_drivers.choose(self.home, "/a.apk", "turnipz")
        self.assertEqual(lepton_drivers.outdated(self.home, [listed()]), [])
        self.assertEqual(lepton_drivers.outdated(self.home, [new]), [new])
        self.install(new, b"new")
        self.assertEqual(self.file.read_bytes(), b"new")
        self.assertEqual(lepton_drivers.outdated(self.home, [new]), [])

    def test_anything_else_leaves_the_driver_alone(self):
        self.install()
        for bad in ({"library": b"other, longer library"}, {"library": b"x"}, {"library": CHANGED}, {"name": "b.so"}):
            with self.assertRaisesRegex(ValueError, "download of TurnipZ can't be used"):
                self.install(**bad)
        with self.assertRaisesRegex(ValueError, "can't be used"):
            lepton_drivers.install(self.home, listed(), io.BytesIO(b"not a zip"))
        self.assertEqual(self.file.read_bytes(), CHANGED)
        self.assertEqual([f.name for f in (self.data / "drivers").iterdir()], ["turnipz"])

    def test_choose(self):
        one, two = Path("/games/My App/My App.apk"), Path("/games/B/B.apk")
        picks = self.data / "vulkan-drivers"
        self.assertEqual(lepton_drivers.current(self.home, one), "")
        lepton_drivers.choose(self.home, one, "")
        self.assertFalse(picks.exists())
        lepton_drivers.choose(self.home, one, "turnipz")
        lepton_drivers.choose(self.home, two, "turnipz")
        self.assertEqual(picks.read_text(), f"turnipz {one}\nturnipz {two}\n")
        self.assertEqual(lepton_drivers.current(self.home, one), "turnipz")
        lepton_drivers.choose(self.home, one, "")
        self.assertEqual(lepton_drivers.current(self.home, one), "")
        self.assertEqual(picks.read_text(), f"turnipz {two}\n")

    def test_picks_at_the_same_time(self):
        apks = [f"/games/{n}.apk" for n in range(20)]
        threads = [threading.Thread(target=lepton_drivers.choose, args=(self.home, a, "turnipz")) for a in apks]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([lepton_drivers.current(self.home, apk) for apk in apks], ["turnipz"] * 20)

    @unittest.skipUnless(shutil.which("bash"), "needs bash")
    def test_odd_paths_read_the_same_by_the_launcher(self):
        picks = self.data / "vulkan-drivers"
        self.data.mkdir(parents=True)
        picks.write_bytes(b"gone /bad\xff.apk\n")
        apks = ["/a b/ c .apk", "/é\x85\u2028/x.apk", "/back\\slash\t/x.apk"]
        for apk in apks:
            lepton_drivers.choose(self.home, apk, "turnipz")
        self.assertEqual([lepton_drivers.current(self.home, apk) for apk in apks], ["turnipz"] * 3)
        # as in armada_vulkan_driver in the launcher's liblepton.sh
        script = 'while IFS= read -r LINE; do printf "%s|%s\\0" "${LINE%% *}" "${LINE#* }"; done <"$1"'
        read = subprocess.run(["bash", "-c", script, "_", picks], capture_output=True, check=True).stdout
        self.assertEqual(read.split(b"\0")[:-1], [b"gone|/bad\xff.apk", *(f"turnipz|{a}".encode() for a in apks)])
        with self.assertRaises(ValueError):
            lepton_drivers.choose(self.home, "/a\nb.apk", "turnipz")


if __name__ == "__main__":
    unittest.main()
