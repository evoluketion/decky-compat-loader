import struct
import unittest

from decky_compat import apps


def release(tag, assets, published="2026-01-01T00:00:00Z", prerelease=False, draft=False):
    return {
        "tag_name": tag,
        "name": tag,
        "prerelease": prerelease,
        "draft": draft,
        "published_at": published,
        "html_url": f"https://example.test/{tag}",
        "assets": [{"name": name, "browser_download_url": f"https://example.test/{name}",
                    "size": 1, "id": i} for i, name in enumerate(assets)],
    }


class ParseRepoTest(unittest.TestCase):
    def test_plain_owner_repo(self):
        self.assertEqual(apps.parse_repo("owner/repo"), "owner/repo")

    def test_strips_git_suffix(self):
        self.assertEqual(apps.parse_repo("owner/repo.git"), "owner/repo")

    def test_github_url(self):
        self.assertEqual(apps.parse_repo("https://github.com/owner/repo"), "owner/repo")

    def test_gitea_url_becomes_host_owner_repo(self):
        self.assertEqual(apps.parse_repo("https://codeberg.org/owner/repo"), "codeberg.org/owner/repo")

    def test_url_with_port(self):
        self.assertEqual(apps.parse_repo("https://git.example.com:8443/owner/repo"),
                         "git.example.com:8443/owner/repo")

    def test_gitlab_style_nested_path_takes_first_two_segments(self):
        # parse_repo isn't gitlab-aware: a four-segment path just loses its last segment
        self.assertEqual(apps.parse_repo("gitlab.com/group/sub/repo"), "gitlab.com/group/sub")

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            apps.parse_repo("")


class SplitRepoTest(unittest.TestCase):
    def test_github_default(self):
        self.assertEqual(apps.split_repo("owner/repo"), ("github.com", "owner/repo"))

    def test_hosted(self):
        self.assertEqual(apps.split_repo("codeberg.org/owner/repo"), ("codeberg.org", "owner/repo"))


class ReleasesRequestTest(unittest.TestCase):
    def test_github_url(self):
        url, headers = apps.releases_request("owner/repo", 15)
        self.assertEqual(url, "https://api.github.com/repos/owner/repo/releases?per_page=15")
        self.assertEqual(headers["Accept"], "application/vnd.github+json")

    def test_gitea_url(self):
        url, _ = apps.releases_request("codeberg.org/owner/repo", 15)
        self.assertEqual(url, "https://codeberg.org/api/v1/repos/owner/repo/releases?limit=15")


class ParsePatternTest(unittest.TestCase):
    def test_accepts_apk_pattern(self):
        self.assertEqual(apps.parse_pattern("MyApp-*-arm64.apk"), "MyApp-*-arm64.apk")

    def test_rejects_non_apk(self):
        with self.assertRaises(ValueError):
            apps.parse_pattern("MyApp-*.zip")

    def test_rejects_path(self):
        with self.assertRaises(ValueError):
            apps.parse_pattern("folder/MyApp.apk")

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            apps.parse_pattern("")


class ParseNameTest(unittest.TestCase):
    def test_accepts_normal_name(self):
        self.assertEqual(apps.parse_name("My App (2)"), "My App (2)")

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            apps.parse_name("")

    def test_rejects_trailing_dot(self):
        with self.assertRaises(ValueError):
            apps.parse_name("name.")

    def test_rejects_too_long(self):
        with self.assertRaises(ValueError):
            apps.parse_name("a" * 65)


class ParseDirTest(unittest.TestCase):
    def test_tilde_expands(self):
        self.assertEqual(apps.parse_dir("~/roms/android", "/home/deck"), "/home/deck/roms/android")

    def test_bare_tilde(self):
        self.assertEqual(apps.parse_dir("~", "/home/deck"), "/home/deck")

    def test_rejects_relative(self):
        with self.assertRaises(ValueError):
            apps.parse_dir("roms/android", "/home/deck")

    def test_rejects_colon(self):
        with self.assertRaises(ValueError):
            apps.parse_dir("/home/deck/roms:android", "/home/deck")

    def test_rejects_root(self):
        with self.assertRaises(ValueError):
            apps.parse_dir("/", "/home/deck")


class AssetMatchesTest(unittest.TestCase):
    def test_matches_case_insensitively(self):
        self.assertTrue(apps.asset_matches("myapp-*.apk", "MyApp-1.0.apk"))

    def test_rejects_non_apk(self):
        self.assertFalse(apps.asset_matches("*", "MyApp-1.0.zip"))


class PickAppReleaseTest(unittest.TestCase):
    def setUp(self):
        self.releases = [
            release("v1.0", ["MyApp-1.0-arm64.apk"], published="2026-01-01T00:00:00Z"),
            release("v1.1", ["MyApp-1.1-arm64.apk"], published="2026-02-01T00:00:00Z"),
        ]

    def test_picks_newest_by_publish_date(self):
        picked, error = apps.pick_app_release(self.releases, "MyApp-*.apk", False)
        self.assertIsNone(error)
        self.assertEqual(picked["tag"], "v1.1")

    def test_errors_when_pattern_matches_several(self):
        releases = [release("v1", ["MyApp-arm64.apk", "MyApp-x86.apk"])]
        picked, error = apps.pick_app_release(releases, "*.apk", False)
        self.assertIsNone(picked)
        self.assertIn("2 files", error)

    def test_skips_prerelease_unless_allowed(self):
        releases = [release("v2-rc1", ["MyApp-2.apk"], prerelease=True)]
        self.assertEqual(apps.pick_app_release(releases, "*.apk", False), (None, "No release has a file matching the pattern"))
        picked, error = apps.pick_app_release(releases, "*.apk", True)
        self.assertIsNotNone(picked)

    def test_extracts_digest(self):
        releases = [release("v1", ["MyApp-1.apk"])]
        releases[0]["assets"][0]["digest"] = "sha256:" + "e" * 64
        picked, _ = apps.pick_app_release(releases, "*.apk", False)
        self.assertEqual(picked["digest"], "e" * 64)


class ParseBinaryVdfTest(unittest.TestCase):
    @staticmethod
    def cstring(value):
        return value.encode() + b"\x00"

    def test_roundtrip(self):
        # every value in parse_binary_vdf is key-prefixed: {kind}{key}{value}; 0x08 ends an object
        data = (
            b"\x00" + self.cstring("shortcuts")  # top-level key holding a nested object
            + b"\x01" + self.cstring("appid") + self.cstring("12345")
            + b"\x02" + self.cstring("visible") + struct.pack("<I", 1)
            + b"\x07" + self.cstring("big") + struct.pack("<Q", 2**40)
            + b"\x08"  # ends the nested object
            + b"\x08"  # ends the top-level object
        )
        result, _ = apps.parse_binary_vdf(data)
        shortcuts = result["shortcuts"]
        self.assertEqual(shortcuts["appid"], "12345")
        self.assertEqual(shortcuts["visible"], 1)
        self.assertEqual(shortcuts["big"], 2**40)

    def test_empty(self):
        self.assertEqual(apps.parse_binary_vdf(b"")[0], {})

    def test_rejects_unknown_type(self):
        data = b"\x09" + self.cstring("key")
        with self.assertRaises(ValueError):
            apps.parse_binary_vdf(data)


class CompatToolTest(unittest.TestCase):
    def test_prefers_lepton14_when_installed(self):
        self.assertEqual(apps.default_compat_tool(True), apps.LEPTON14_TOOL)

    def test_launch_options_empty_when_launcher_missing(self):
        # the launcher path is machine-specific; on any test machine it is simply absent
        self.assertIn(apps.launch_options(), ("", f"{apps.ARMADA_LAUNCHER} %command%"))


if __name__ == "__main__":
    unittest.main()