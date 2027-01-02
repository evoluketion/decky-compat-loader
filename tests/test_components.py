import struct
import unittest

from decky_compat import apps
from decky_compat.components import (
    LEPTON14,
    PROTON,
    TURNIP,
    parse_checksum,
    pick_release,
    pick_self_release,
    repo_from_url,
    version_key,
)


def release(tag, assets, prerelease=False, name=None, published="2026-01-01T00:00:00Z"):
    return {
        "tag_name": tag,
        "name": name or tag,
        "prerelease": prerelease,
        "draft": False,
        "published_at": published,
        "html_url": f"https://github.com/owner/repo/releases/tag/{tag}",
        "assets": [{"name": name, "browser_download_url": f"https://example.test/{name}", "size": 1}
                   for name in assets],
    }


class GitLabReleaseTest(unittest.TestCase):
    def test_picks_droiddeck_files_and_checksums(self):
        for component, tag, name, other in (
                (PROTON, "DroidDeck-Proton-11-19.12", "DroidDeck-Proton-11-19.12-aarch64.tar.gz",
                 "DroidDeck-Proton-11-19.12-x86_64.tar.gz"),
                (TURNIP, "DD-Turnip-v1.9.0", "DD-Turnip-v1.9.0.zip", "DD-Turnip-Emu-v1.9.0.zip")):
            links = [{"name": n, "direct_asset_url": f"https://gitlab.com/{n}"}
                     for n in (other, f"{name}.sha256", name)]
            releases = apps.github_format(component.repo, [{"tag_name": tag, "assets": {"links": links}}])
            picked = pick_release(component, releases, False)
            self.assertEqual((picked["asset"], picked["url"]), (name, f"https://gitlab.com/{name}"))
            self.assertEqual([c["name"] for c in picked["checksums"]], [f"{name}.sha256"])


class VersionKeyTest(unittest.TestCase):
    def test_orders_numerically_not_lexically(self):
        self.assertLess(version_key("1.2.9"), version_key("1.2.10"))
        self.assertLess(version_key("1.9"), version_key("1.10"))

    def test_handles_missing_parts(self):
        self.assertEqual(version_key(""), ())
        self.assertEqual(version_key(None), ())
        self.assertEqual(version_key("no digits"), ())

    def test_orders_equal_length_tuples(self):
        self.assertEqual(version_key("1.2.3"), (1, 2, 3))

    def test_experimental_comes_before_its_release(self):
        ordered = ["0.4.9", "0.5.0-experimental.1", "0.5.0-experimental.2", "0.5.0-experimental.10", "0.5.0", "0.5.1"]
        self.assertEqual(sorted(reversed(ordered), key=version_key), ordered)


class RepoFromUrlTest(unittest.TestCase):
    def test_plain_owner_repo(self):
        self.assertEqual(repo_from_url("Droid-Deck/DroidDeck-Proton"), "Droid-Deck/DroidDeck-Proton")

    def test_https_url(self):
        self.assertEqual(repo_from_url("https://github.com/evoluketion/decky-compat-loader"),
                         "evoluketion/decky-compat-loader")

    def test_git_suffix_and_trailing_slash(self):
        self.assertEqual(repo_from_url("https://github.com/owner/repo.git/"), "owner/repo")

    def test_rejects_non_github_host(self):
        self.assertIsNone(repo_from_url("https://codeberg.org/owner/repo"))

    def test_rejects_empty(self):
        self.assertIsNone(repo_from_url(None))
        self.assertIsNone(repo_from_url(""))


class ParseChecksumTest(unittest.TestCase):
    def test_picks_named_line(self):
        text = (
            "deadbeef  other-file.tar.gz\n"
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa  mine.tar.gz\n"
        )
        self.assertEqual(parse_checksum(text, "mine.tar.gz"), ("sha256", "a" * 64))

    def test_single_unnamed_entry(self):
        digest = "b" * 128
        self.assertEqual(parse_checksum(f"{digest}\n", "anything.tar.gz"), ("sha512", digest))

    def test_rejects_truncated_digest(self):
        self.assertIsNone(parse_checksum("abcd1234  file.tar.gz\n", "file.tar.gz"))

    def test_empty_text(self):
        self.assertIsNone(parse_checksum("", "file.tar.gz"))

    def test_strips_leading_star(self):
        digest = "c" * 64
        self.assertEqual(parse_checksum(f"{digest} *file.tar.gz\n", "file.tar.gz"), ("sha256", digest))


class PickReleaseTest(unittest.TestCase):
    def setUp(self):
        self.releases = [
            release("DroidDeck-Proton-10-aarch64", ["DroidDeck-Proton-10-aarch64.tar.gz"]),
            release("DroidDeck-Proton-11-aarch64", ["DroidDeck-Proton-11-aarch64.tar.gz"]),
        ]

    def test_picks_newest_by_version_not_order(self):
        # version_key compares numerically, so 11-aarch64 > 10-aarch64 even when the list is reversed
        picked = pick_release(PROTON, list(reversed(self.releases)), allow_prerelease=False)
        self.assertEqual(picked["version"], "11-aarch64")

    def test_ignores_assets_from_other_tools_in_same_repo(self):
        releases = [release("Bionic-1", ["DroidDeck-Bionic-1-aarch64.tar.gz"])]
        self.assertIsNone(pick_release(PROTON, releases, allow_prerelease=False))

    def test_skips_prerelease_unless_allowed(self):
        releases = [release("DroidDeck-Proton-12-aarch64", ["DroidDeck-Proton-12-aarch64.tar.gz"],
                            prerelease=True)]
        self.assertIsNone(pick_release(PROTON, releases, allow_prerelease=False))
        self.assertIsNotNone(pick_release(PROTON, releases, allow_prerelease=True))

    def test_no_matching_asset(self):
        releases = [release("v1.0", ["something-else.zip"])]
        self.assertIsNone(pick_release(TURNIP, releases, allow_prerelease=False))

    def test_empty_releases(self):
        self.assertIsNone(pick_release(LEPTON14, [], allow_prerelease=False))

    def test_collects_checksum_assets(self):
        releases = [release("v1", ["lepton14_dcl-1.tar.gz", "lepton14_dcl-1.tar.gz.sha512sum"])]
        picked = pick_release(LEPTON14, releases, allow_prerelease=False)
        self.assertEqual([c["name"] for c in picked["checksums"]],
                         ["lepton14_dcl-1.tar.gz.sha512sum"])


class PickSelfReleaseTest(unittest.TestCase):
    def setUp(self):
        self.releases = [
            release("v1.0.0", ["decky-compat-loader-v1.0.0.zip"]),
            release("v1.2.0", ["decky-compat-loader-v1.2.0.zip"]),
            release("v1.3.0", ["decky-compat-loader-v1.3.0.zip"], prerelease=True),
        ]

    def test_picks_newest_stable(self):
        picked = pick_self_release(self.releases, "decky-compat-loader")
        self.assertEqual(picked["version"], "1.2.0")

    def test_experimental_only_where_pre_releases_are_allowed(self):
        name = "decky-compat-loader"
        # the second one was published without marking it as a pre-release
        for number, marked in ((1, True), (2, False)):
            tag = f"v1.4.0-experimental.{number}"
            self.releases.append(release(tag, [f"{name}-{tag}.zip"], prerelease=marked))
        self.assertEqual(pick_self_release(self.releases, name)["version"], "1.2.0")
        self.assertEqual(pick_self_release(self.releases, name, True)["version"], "1.4.0-experimental.2")
        self.releases.append(release("v1.4.0", [f"{name}-v1.4.0.zip"]))
        self.assertEqual(pick_self_release(self.releases, name, True)["version"], "1.4.0")

    def test_reads_digest(self):
        self.releases[1]["assets"][0]["digest"] = "sha256:" + "d" * 64
        picked = pick_self_release(self.releases, "decky-compat-loader")
        self.assertEqual(picked["hash"], "d" * 64)

    def test_nothing_matching(self):
        self.assertIsNone(pick_self_release([release("v1", ["other.zip"])], "decky-compat-loader"))


if __name__ == "__main__":
    unittest.main()