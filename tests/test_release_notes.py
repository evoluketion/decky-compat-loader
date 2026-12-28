import unittest

from decky_compat import release_notes
from decky_compat.components import LEPTON14, PROTON, TURNIP


def release(tag, day=1, prerelease=False, draft=False, assets=("app.apk",), body=None):
    return {"tag_name": tag, "name": tag, "prerelease": prerelease, "draft": draft,
            "published_at": f"2026-01-{day:02}T00:00:00Z", "body": f"notes {tag}" if body is None else body,
            "assets": [{"name": name} for name in assets]}


def tags(result):
    return [r["tag"] for r in result["releases"]]


def component(releases, comp, current, target, allow_prerelease=False):
    return release_notes.versioned(releases, comp.tag_prefix, current, target, allow_prerelease)


class VersionedTest(unittest.TestCase):
    def test_every_version_since_installed_newest_first(self):
        releases = [release(f"v0.1.{n}") for n in (8, 11, 9, 10)]
        result = component(releases, LEPTON14, "0.1.8", "v0.1.11")
        self.assertEqual(tags(result), ["v0.1.11", "v0.1.10", "v0.1.9"])
        self.assertEqual(result["releases"][0]["version"], "0.1.11")
        self.assertTrue(result["complete"])

    def test_versions_from_before_the_files_were_renamed(self):
        releases = [release("v0.2.0", assets=["lepton14_dcl-0.2.0.tar.gz"]),
                    release("v0.1.10", assets=["lepton14_armada-0.1.10.tar.gz"]),
                    release("v0.1.9", assets=["lepton14_armada-0.1.9.tar.gz"])]
        self.assertEqual(tags(component(releases, LEPTON14, "0.1.9", "v0.2.0")), ["v0.2.0", "v0.1.10"])

    def test_other_products_in_the_repo_are_left_out(self):
        releases = [release("DroidDeck-Proton-11-19.2"), release("DroidDeck-Bionic-19.6-r160"),
                    release("DroidDeck-Proton-11-19.1")]
        self.assertEqual(tags(component(releases, PROTON, "11-19.1", "DroidDeck-Proton-11-19.2")),
                         ["DroidDeck-Proton-11-19.2"])

    def test_prereleases_and_drafts(self):
        releases = [release("v3"), release("v2", prerelease=True), release("v1.5", draft=True), release("v1")]
        self.assertEqual(tags(component(releases, LEPTON14, "1", "v3")), ["v3"])
        self.assertEqual(tags(component(releases, LEPTON14, "1", "v3", True)), ["v3", "v2"])

    def test_nothing_newer_than_the_target(self):
        releases = [release("v3"), release("v2"), release("v1")]
        self.assertEqual(tags(component(releases, LEPTON14, "1", "v2")), ["v2"])

    def test_list_ends_before_installed(self):
        result = component([release("v3"), release("v2")], LEPTON14, "1", "v3")
        self.assertEqual(tags(result), ["v3", "v2"])
        self.assertFalse(result["complete"])

    def test_target_older_than_installed(self):
        result = component([release("DD-Turnip-v2"), release("DD-Turnip-v1")], TURNIP, "2", "DD-Turnip-v1")
        self.assertEqual(tags(result), ["DD-Turnip-v1"])
        self.assertTrue(result["older"])

    def test_target_missing(self):
        self.assertEqual(component([release("v1")], LEPTON14, "1", "v2"),
                         {"releases": [], "complete": False, "older": False})

    def test_plugin(self):
        releases = [release("v0.8.2"), release("v0.8.1"), release("nightly-9"), release("v0.8.0")]
        result = release_notes.versioned(releases, release_notes.SELF_TAG, "0.8.0", "v0.8.2")
        self.assertEqual(tags(result), ["v0.8.2", "v0.8.1"])


class AppTest(unittest.TestCase):
    def setUp(self):
        self.releases = [release("delta", 4), release("ios", 3, assets=["app.ipa"]),
                         release("beta", 3, prerelease=True), release("bravo", 2), release("alpha", 1)]

    def pick(self, current, target="delta", allow_prerelease=False):
        return release_notes.app(self.releases, "*.apk", current, target, allow_prerelease)

    def test_since_installed_by_date(self):
        self.assertEqual(tags(self.pick("alpha")), ["delta", "bravo"])
        self.assertEqual(tags(self.pick("alpha", allow_prerelease=True)), ["delta", "beta", "bravo"])
        self.assertEqual(tags(self.pick("bravo")), ["delta"])

    def test_unknown_installed_version_shows_only_the_target(self):
        self.assertEqual(tags(self.pick(None)), ["delta"])

    def test_installed_release_gone(self):
        result = self.pick("removed")
        self.assertEqual(tags(result), ["delta"])
        self.assertFalse(result["complete"])

    def test_reused_tag(self):
        self.assertEqual(self.pick("delta")["complete"], True)
        self.assertEqual(tags(self.pick("delta")), ["delta"])

    def test_going_back_from_a_prerelease(self):
        result = self.pick("beta", "bravo")
        self.assertEqual(tags(result), ["bravo"])
        self.assertTrue(result["older"])


class CleanBodyTest(unittest.TestCase):
    def test_missing_body(self):
        self.assertEqual(release_notes.clean_body(None), ("", False))

    def test_comments_removed(self):
        self.assertEqual(release_notes.clean_body("<!-- template\r\n -->\r\nFixed")[0], "Fixed")

    def test_short_collapsed_section_is_opened(self):
        body = "A\n<details><summary><b>Fixes</b></summary>\n\n- one\n</details>"
        self.assertEqual(release_notes.clean_body(body)[0], "A\n\n\n**Fixes**\n\n- one")

    def test_long_collapsed_section_is_dropped(self):
        body = f"A\n<details><summary>Commits</summary>{'x' * 5000}</details>\nB"
        self.assertEqual(release_notes.clean_body(body)[0], "A\n\n\nCommits: see the release page.\n\n\nB")

    def test_nested_and_unclosed(self):
        body = "<details><summary>Out</summary><details><summary>In</summary>x</details></details>"
        text = release_notes.clean_body(body)[0]
        self.assertNotIn("<", text)
        self.assertIn("**In**", text)
        self.assertEqual(release_notes.clean_body("<details>open")[0], "<details>open")

    def test_long_body_is_cut_at_a_line(self):
        text, cut = release_notes.clean_body("line of text\n" * 5000)
        self.assertTrue(cut)
        self.assertLessEqual(len(text), release_notes.MAX_BODY)
        self.assertTrue(text.endswith("line of text"))
