"""Picks the releases between the installed version and the one an update installs, for the update window."""

import re

from decky_compat.apps import asset_matches
from decky_compat.components import version_key

SELF_TAG = re.compile(r"^v(?=\d+\.\d+\.\d+$)")
# some projects list every upstream commit; past this a release's notes are cut
MAX_BODY = 20000
MAX_COLLAPSED = 3000

COMMENT = re.compile(r"<!--.*?-->", re.S)
# innermost first, so nested sections are handled by repeating
DETAILS = re.compile(r"<details[^>]*>((?:(?!<details).)*?)</details>", re.S | re.I)
SUMMARY = re.compile(r"<summary[^>]*>(.*?)</summary>", re.S | re.I)


def _open_details(match):
    """A collapsed section's title and text, or only its title when it is long."""
    title = SUMMARY.search(match.group(1))
    title = " ".join(re.sub(r"<[^>]+>", "", title.group(1)).split()) if title else "Details"
    text = SUMMARY.sub("", match.group(1)).strip()
    if len(text) > MAX_COLLAPSED:
        return f"\n\n{title}: see the release page.\n\n"
    return f"\n\n**{title}**\n\n{text}\n\n"


def clean_body(body):
    """(markdown, whether it was cut) without comments and long collapsed sections."""
    text = COMMENT.sub("", (body or "").replace("\r\n", "\n"))
    count = 1
    while count:
        text, count = DETAILS.subn(_open_details, text)
    text = text.strip()
    if len(text) <= MAX_BODY:
        return text, False
    return text[:MAX_BODY].rsplit("\n", 1)[0].rstrip(), True


def _entry(release, version):
    body, cut = clean_body(release.get("body"))
    return {
        "tag": release.get("tag_name", ""),
        "version": version,
        "name": release.get("name") or "",
        "prerelease": bool(release.get("prerelease")),
        "published": release.get("published_at"),
        "body": body,
        "cut": cut,
    }


def _result(entries, complete=True, older=False):
    return {"releases": entries, "complete": complete, "older": older}


def _published(release):
    return release.get("published_at") or release.get("created_at") or ""


def _usable(release, target, allow_prerelease):
    # the release being installed always counts, whatever the settings are now
    return release.get("tag_name") == target or (
        not release.get("draft") and (allow_prerelease or not release.get("prerelease")))


def versioned(releases, prefix, current, target, allow_prerelease=False):
    """Notes for each version after current up to the target tag, newest first.

    Releases are recognised by tag, not by their files: a project can rename its files, and the versions
    from before that still belong in the list. "complete" is False when the list ends before reaching the
    installed version; "older" is True when the target is not newer than what is installed.
    """
    def version_of(release):
        return prefix.sub("", release.get("tag_name") or "")

    found = next((r for r in releases if r.get("tag_name") == target), None)
    if not found:
        return _result([], complete=False)
    newest, oldest = version_key(version_of(found)), version_key(current)
    if not current:
        return _result([_entry(found, version_of(found))])
    if newest <= oldest:
        return _result([_entry(found, version_of(found))], older=True)
    ours = [r for r in releases if r is found or prefix.match(r.get("tag_name") or "")]
    picked = [r for r in ours if _usable(r, target, allow_prerelease)
              and oldest < version_key(version_of(r)) <= newest]
    picked.sort(key=lambda r: version_key(version_of(r)), reverse=True)
    return _result([_entry(r, version_of(r)) for r in picked],
                   complete=any(version_key(version_of(r)) <= oldest for r in ours))


def app(releases, pattern, current, target, allow_prerelease):
    """The same for an Android app, by publish date since other projects' tags follow no common scheme."""
    found = next((r for r in releases if r.get("tag_name") == target), None)
    if not found:
        return _result([], complete=False)
    only = [_entry(found, target)]
    # a rebuild can reuse its tag, as nightly builds do
    if not current or current == target:
        return _result(only)
    installed = next((r for r in releases if r.get("tag_name") == current), None)
    if installed is None:
        return _result(only, complete=False)
    if _published(found) <= _published(installed):
        return _result(only, older=True)
    picked = [r for r in releases
              if _published(installed) < _published(r) <= _published(found)
              and _usable(r, target, allow_prerelease)
              and any(asset_matches(pattern, a.get("name", "")) for a in r.get("assets") or [])]
    picked.sort(key=_published, reverse=True)
    return _result([_entry(r, r.get("tag_name", "")) for r in picked])
