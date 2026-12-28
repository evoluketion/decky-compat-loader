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

    def test_gitlab_url(self):
        for link in ("https://gitlab.com/owner/repo", "gitlab.com/owner/repo.git", "https://www.gitlab.com/owner/repo/",
                     "https://gitlab.com/owner/repo/-/releases/v1.0", "https://gitlab.com/owner/repo?ref=x#readme"):
            self.assertEqual(apps.parse_repo(link), "gitlab:gitlab.com/owner/repo", link)

    def test_gitlab_nested_groups(self):
        self.assertEqual(apps.parse_repo("gitlab.com/group/sub/repo"), "gitlab:gitlab.com/group/sub/repo")

    def test_self_hosted_gitlab_needs_source_or_gitlab_page(self):
        self.assertEqual(apps.parse_repo("https://git.example.com/a/b/c", "gitlab"), "gitlab:git.example.com/a/b/c")
        self.assertEqual(apps.parse_repo("https://git.example.com/a/b/-/releases"), "gitlab:git.example.com/a/b")
        self.assertEqual(apps.parse_repo("https://git.example.com/a/b", "gitea"), "git.example.com/a/b")

    def test_gitlab_owner_repo(self):
        self.assertEqual(apps.parse_repo("owner/repo", "gitlab"), "gitlab:gitlab.com/owner/repo")
        self.assertEqual(apps.parse_repo("group/sub/repo.git", "gitlab"), "gitlab:gitlab.com/group/sub/repo")
        self.assertEqual(apps.parse_repo("first.last/repo", "gitlab"), "gitlab:gitlab.com/first.last/repo")
        self.assertEqual(apps.parse_repo("owner/repo", "github"), "owner/repo")

    def test_gitlab_rejects_a_missing_repo(self):
        for text in ("", "owner", "gitlab.com/owner", "https://gitlab.com/owner", "https://git.example.com/owner"):
            with self.assertRaises(ValueError, msg=text):
                apps.parse_repo(text, "gitlab")

    def test_github_url_wins_over_gitlab_source(self):
        self.assertEqual(apps.parse_repo("https://github.com/owner/repo", "gitlab"), "owner/repo")

    def test_rejects_bad_gitlab_path(self):
        for link in ("https://gitlab.com/owner/../repo", "https://gitlab.com/owner/re%2Fpo"):
            with self.assertRaises(ValueError, msg=link):
                apps.parse_repo(link)

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            apps.parse_repo("")


class SplitRepoTest(unittest.TestCase):
    def test_github_default(self):
        self.assertEqual(apps.split_repo("owner/repo"), ("github.com", "owner/repo"))

    def test_hosted(self):
        self.assertEqual(apps.split_repo("codeberg.org/owner/repo"), ("codeberg.org", "owner/repo"))

    def test_gitlab(self):
        self.assertEqual(apps.split_repo("gitlab:gitlab.com/group/sub/repo"), ("gitlab.com", "group/sub/repo"))


class ReleasesRequestTest(unittest.TestCase):
    def test_github_url(self):
        url, headers = apps.releases_request("owner/repo", 15)
        self.assertEqual(url, "https://api.github.com/repos/owner/repo/releases?per_page=15")
        self.assertEqual(headers["Accept"], "application/vnd.github+json")

    def test_gitea_url(self):
        url, _ = apps.releases_request("codeberg.org/owner/repo", 15)
        self.assertEqual(url, "https://codeberg.org/api/v1/repos/owner/repo/releases?limit=15")

    def test_gitlab_url(self):
        url, _ = apps.releases_request("gitlab:gitlab.com/group/sub/repo", 15)
        self.assertEqual(url, "https://gitlab.com/api/v4/projects/group%2Fsub%2Frepo/releases?per_page=15")


def gitlab_release(tag, links, released="2026-01-01T00:00:00Z", upcoming=False):
    return {
        "tag_name": tag,
        "name": tag,
        "description": f"notes for {tag}",
        "released_at": released,
        "upcoming_release": upcoming,
        "_links": {"self": f"https://gitlab.com/owner/repo/-/releases/{tag}"},
        "assets": {"sources": [], "links": [
            {"id": i, "name": name, "url": url, "direct_asset_url": url} for i, (name, url) in enumerate(links)]},
    }


class GithubFormatTest(unittest.TestCase):
    REPO = "gitlab:gitlab.com/owner/repo"

    def test_other_hosts_are_untouched(self):
        releases = [release("v1", ["a.apk"])]
        self.assertIs(apps.github_format("owner/repo", releases), releases)

    def test_picks_newest_stable_unless_prereleases_are_allowed(self):
        releases = apps.github_format(self.REPO, [
            gitlab_release("v3", [("App-3.apk", "https://x.test/App-3.apk")], "2026-04-01T00:00:00Z", upcoming=True),
            gitlab_release("v2-beta.1", [("App-2b.apk", "https://x.test/App-2b.apk")], "2026-03-01T00:00:00Z"),
            gitlab_release("v1.1", [("App.zip", "https://x.test/App.zip")], "2026-02-01T00:00:00Z"),
            gitlab_release("v1", [("App-1.apk", "https://x.test/App-1.apk")]),
        ])
        stable, error = apps.pick_app_release(releases, "App-*.apk", False)
        self.assertIsNone(error)
        self.assertEqual((stable["tag"], stable["url"], stable["size"], stable["digest"]),
                         ("v1", "https://x.test/App-1.apk", 0, None))
        self.assertEqual(stable["page"], "https://gitlab.com/owner/repo/-/releases/v1")
        self.assertEqual(releases[3]["body"], "notes for v1")
        beta, _ = apps.pick_app_release(releases, "App-*.apk", True)
        self.assertEqual((beta["tag"], beta["prerelease"]), ("v2-beta.1", True))

    def test_file_name_comes_from_the_address_when_the_link_has_a_title(self):
        found = apps.github_format(self.REPO, [
            gitlab_release("v1", [("Android app", "https://x.test/dl/My%20App.apk?x=1")])])
        self.assertEqual(found[0]["assets"][0]["name"], "My App.apk")

    def test_skips_links_that_are_not_https(self):
        found = apps.github_format(self.REPO, [gitlab_release("v1", [("App.apk", "http://x.test/App.apk")])])
        self.assertEqual(found[0]["assets"], [])

    def test_prerelease_tags(self):
        for tag in ("v1.7.3-beta.3", "1.0rc1", "2.0-alpha", "nightly", "v1-PRE"):
            self.assertTrue(apps.PRERELEASE_TAG.search(tag), tag)
        for tag in ("v1.7.2.4", "release-1.0", "v2-arch", "device-3", "present-1"):
            self.assertFalse(apps.PRERELEASE_TAG.search(tag), tag)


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