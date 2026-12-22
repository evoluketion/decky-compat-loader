import os
import tempfile
import time
import unittest
from pathlib import Path

from decky_compat import apps, lepton_rename
from decky_compat.components import lepton14_dir

CONFIG = """"InstallConfigStore"
{
	"Software"
	{
		"Valve"
		{
			"Steam"
			{
				"compattoolmapping"
				{
					"0"
					{
						"name"		"proton_9"
					}
					"3836715451"
					{
						"name"		"lepton14_armada"
						"config"		""
						"priority"		"250"
					}
					"3086528033"
					{
						"name"		"lepton14_dcl"
					}
					"1493710"
					{
						"name"		"lepton14_armada"
					}
				}
				"Name"		"say \\"hi\\" {not a block}"
			}
		}
	}
}
"""


def write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class RenameTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mapped_apps(self):
        self.assertEqual(lepton_rename.mapped_apps(self.home), [])
        write(self.home / ".local/share/Steam/config/config.vdf", CONFIG)
        self.assertEqual(lepton_rename.mapped_apps(self.home), [1493710, 3836715451])
        self.assertEqual(lepton_rename.mapped_apps(self.home, "lepton14_dcl"), [3086528033])

    def test_quoted_braces_and_escapes(self):
        parsed = lepton_rename.parse_vdf(CONFIG)
        steam = parsed["InstallConfigStore"]["Software"]["Valve"]["Steam"]
        self.assertEqual(steam["Name"], 'say \\"hi\\" {not a block}')

    def fake_proc(self, started_ticks, comm="steam", uid_path=None):
        proc = self.home / "proc"
        write(proc / "stat", "cpu 1 2 3\nbtime 1000\n")
        pid = proc / "4242"
        write(pid / "comm", f"{comm}\n")
        # pid (comm) state then fields 4..; start time is field 22
        fields = ["S"] + ["0"] * 18 + [str(started_ticks)] + ["0"] * 5
        write(pid / "stat", f"4242 (st eam) {' '.join(fields)}\n")
        write(proc / "self" / "comm", "python\n")
        return proc

    def test_steam_started_at(self):
        ticks = os.sysconf("SC_CLK_TCK")
        proc = self.fake_proc(50 * ticks)
        self.assertAlmostEqual(lepton_rename.steam_started_at(self.home, proc), 1050)
        self.assertIsNone(lepton_rename.steam_started_at(self.home, self.fake_proc(1, comm="steamwebhelper")))

    def test_steam_has(self):
        folder = self.home / "lepton14_dcl"
        folder.mkdir()
        placed = os.stat(folder).st_ctime
        ticks = os.sysconf("SC_CLK_TCK")
        # Steam started before the folder was put in place, then after
        before = self.fake_proc(int((placed - 1000 - 60) * ticks))
        self.assertFalse(lepton_rename.steam_has(folder, self.home, before))
        after = self.fake_proc(int((placed - 1000 + 60) * ticks))
        self.assertTrue(lepton_rename.steam_has(folder, self.home, after))
        self.assertFalse(lepton_rename.steam_has(self.home / "missing", self.home, after))
        self.assertLess(placed, time.time() + 1)

    def test_tool_folder_and_names(self):
        tools = self.home / ".steam/steam/compatibilitytools.d"
        self.assertEqual(lepton14_dir(self.home), tools / "lepton14_dcl")
        write(tools / "lepton14_armada" / "compatibilitytool.vdf")
        self.assertEqual(lepton14_dir(self.home), tools / "lepton14_armada")
        write(tools / "lepton14_dcl" / "compatibilitytool.vdf")
        self.assertEqual(lepton14_dir(self.home), tools / "lepton14_dcl")
        self.assertEqual(apps.current_tool_name("lepton14_armada"), "lepton14_dcl")
        self.assertEqual(apps.current_tool_name("lepton_armada"), "lepton_armada")
        self.assertIsNone(apps.current_tool_name(None))


if __name__ == "__main__":
    unittest.main()
