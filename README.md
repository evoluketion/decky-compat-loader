# Decky Compat Loader

<img width="1920" height="1080" alt="20261130131052_1" src="https://github.com/user-attachments/assets/28d20d88-dc48-49ee-900a-70a60e75dd54" />

Decky plugin that installs and updates DroidDeck Proton, DroidDeck Turnip, Lepton 14 (DCL-Armada) and
Android apps from GitHub releases. Android apps can also come from GitLab, and from Gitea and
Forgejo sites such as Codeberg.

| Component | Source | Installed to |
|---|---|---|
| DroidDeck Proton | [droiddeck/DroidDeck-Proton](https://gitlab.com/droiddeck/DroidDeck-Proton) `DroidDeck-Proton-*-aarch64.tar.gz` | `~/.steam/steam/compatibilitytools.d/<archive folder>` |
| DroidDeck Turnip | [droiddeck/Drivers](https://gitlab.com/droiddeck/Drivers) `DD-Turnip-v*.zip` (the `linux/` folder) | `~/.local/share/armada/turnip/DD.Turnip.v<version>` |
| Lepton 14 (DCL-Armada) | [evoluketion/lepton14-dcl](https://github.com/evoluketion/lepton14-dcl) `lepton14_dcl-*.tar.gz` | `~/.steam/steam/compatibilitytools.d/lepton14_dcl` |

Each component has its own "Allow pre-releases" toggle. Downloads are checked against the
release's `.sha512sum` / `.sha256` file before anything is installed. Older versions are left
in place so games pinned to them keep working. Lepton 14 (DCL-Armada) is the exception: it is one folder,
replaced on each update, because Steam ties apps to the tool's name.

Lepton 14 (DCL-Armada) runs on Steam's Lepton 14 (app 5181730). Each release names the Lepton 14 build it
was tested with, and runs a copy of that build kept in `~/.local/share/lepton14-dcl/lepton/`, so a
Lepton 14 update from Steam doesn't change what apps run on. The plugin keeps the copy as soon as
Steam has that build installed, and tells you when Steam moves to a build that hasn't been tested yet.
When Steam has another build, or no Lepton 14 at all, the panel offers "Get tested Lepton 14", which
downloads the tested build through Steam, about 500 MB. On a btrfs drive the copy shares its data with
Steam's install.

"Loading wallpaper" in its settings changes what Android's home screen shows for a moment while an app
loads: Lepton's logo (the default), Armada's logo, the SteamOS image from your Steam install, or Android's
own wallpaper. It applies to every Lepton 14 app from its next start, and only appears when the installed
tool supports it, from 0.3.0.

Lepton 14 (DCL-Armada) was called Lepton 14 (Armada), `lepton14_armada`, before its 0.2.0 release. It is
not made by Armada's developers, and the new name keeps it apart from any Lepton 14 tool Armada ships.
Updating from an old release installs `lepton14_dcl` next to the old folder. Steam only learns of a new
tool when it starts, and drops a game's tool if given one it doesn't know, so after the Steam restart the
plugin moves each game set to the old name over, checks that Steam took the change, and then removes the
old folder.

Updates are checked every six hours and with "Check for updates". The results are kept across
restarts of Decky and Steam, so a restart within six hours of a check shows them instead of checking
again. GitHub allows 60 unauthenticated requests an hour, one per component or app per check, so a repo
checked in the last two minutes reuses that result. If the limit is reached anyway, checks pause until
GitHub's reset time, shown under the button, even across a restart, and the last known versions stay on
screen.

An update button opens a window with the release notes of every version since the installed one, newest
first, and **Update** there starts the update. Compatibility tools and the plugin are compared by version,
Android apps by publish date. Pre-releases are only listed where they are allowed. If the notes can't be
loaded, or the installed version isn't among the repo's releases, the window says so and the update still
works. Very long notes are shortened. Installing or reinstalling starts straight away.

"Update all", under "Check for updates", starts every available update at once without showing the notes.
It skips components that aren't installed, APKs that were replaced by hand, and the plugin itself. When an
installed tool needs Steam to restart, the plugin asks once, after every download has finished.

The plugin checks its own releases the same way. When a newer
`decky-compat-loader-v<version>.zip` is out, a notification appears and the panel shows a row for it.
**Update** there hands the zip to Decky's installer, and pressing the name shows the release notes. Decky asks
you to confirm, checks the zip against GitHub's SHA-256, replaces the plugin and reloads it. Settings and the app list are kept. The dev
build has no `repository` in its `package.json`, so it never offers to update itself.
The cog beside the plugin's name opens its settings, where "Allow pre-releases" also offers experimental versions
of it.

## Android apps

Add an app with its repository, a pattern for the APK in its releases (`*` matches anything, such as
`MyApp-*-arm64-v8a.apk`), a name and a folder. The repository is `owner/repo` for GitHub or gitlab.com,
or a link to a public GitHub, GitLab, Gitea or Forgejo repository (`https://gitlab.com/owner/repo`), with
the Source setting picking which. Self-hosted GitLab servers and nested groups work too. The **?** button
in the dialog explains each option. The pattern has to match exactly one APK per release; "Check pattern"
shows what it matches. The APK is saved as `<folder>/<name>/<name>.apk`, with the folder defaulting to
`~/roms/android`. Changing the default only affects apps added afterwards, and an app's name and folder
are fixed once it is added.

Updates overwrite that file. Lepton notices the APK changed the next time the app starts and reinstalls
it, keeping the app's data. The newest release by publish date counts as the latest, and downloads are
checked against the SHA-256 GitHub publishes for each release file. GitLab, Gitea and Forgejo publish
none, so those downloads are only checked to be a valid APK.

Pre-releases are skipped unless "Allow pre-releases" is on, either when adding the app or later in its
settings. A repository that only publishes pre-releases needs it.

GitLab doesn't mark pre-releases, so a release there counts as one when its tag has a word such as
`alpha`, `beta`, `rc` or `nightly` in it. Its APKs have to be links in the release's assets, not only in
the release notes, and the links have to be `https`.

After the first download the app is added to Steam with Lepton 14 (DCL-Armada) as its compatibility tool
(Armada's own Lepton when Lepton 14 is not installed), which can be changed per app. A Steam shortcut
that already launches the same APK, such as one made with the Armada Store, is reused and keeps its
compatibility tool.

On a dual-screen device in game mode, "Second screen" in an app's settings decides whether Lepton 14 gives
it the bottom screen as a second display. It is on until you turn it off, applies from the app's next start,
and only appears when the installed tool supports it, from 0.4.0.

"Graphics driver" in an app's settings is experimental. It runs the app on a Vulkan driver of its own instead of
Lepton's, from its next start. For now that is [TurnipZ](https://github.com/AlexSanz0902/turnip-sd865-z) by
AlexSanz0902, which is made for emulators and can be faster or slower depending on the game. It is downloaded from
its author's release the first time an app is given it, and checked. Only the version that the installed Lepton 14
(DCL-Armada) was tested with is offered, so a newer one comes with an update of that. One setting in the downloaded
copy is changed, without which it is slow here; lepton14-dcl's `scripts/update-turnipz.py` explains it. In an emulator,
pick the system driver, since this also replaces a driver picked inside the app. After a change it may have to prepare
its shaders again, which can take minutes per game. OpenGL keeps Lepton's driver.

Removing an app stops updating it; "Delete files" also deletes the APK and its shortcut. If the second screen
was off for it, that is forgotten.

## Build

    npm install
    ./scripts/package.sh      # -> out/decky-compat-loader-v<version>.zip

Install the zip from Decky's Developer settings ("Install plugin from ZIP"), or copy
`out/decky-compat-loader/` to `~/homebrew/plugins/` and restart `plugin_loader`.

## Test

    npm run typecheck
    PYTHONPATH=py_modules python3 -m unittest discover -s tests

CI runs both on pull requests and on pushes to `main` and `experimental`.

## Experimental versions

These come from the `experimental` branch, without merging it: publish a pre-release tagged `v<next
version>-experimental.<number>` with that branch as its target, and CI attaches the zip. CI refuses such a tag
on a normal release. To be offered them, turn on "Allow pre-releases" in the plugin's settings, or install the
zip with "Install plugin from ZIP" in Decky's Developer settings, which releases up to 0.9.5 need. It keeps
the settings, and the switch then starts on. An experimental version also offers the next release once that is
out. Turn on "Allow pre-releases" for Lepton 14 (DCL-Armada) to get experimental versions of that too.

## Development build

    ./scripts/package.sh --dev              # -> out/decky-compat-loader-dev-v<version>.zip
    ./scripts/deploy-dev.sh user@host       # build it and copy it to a device over SSH

The dev build is called "Decky Compat Loader (Dev)" and lives in `decky-compat-loader-dev`, so it
installs as its own entry with its own settings and leaves the released plugin alone.
`deploy-dev.sh` copies the build to `~/.cache/decky-compat-loader-dev` on the device with `rsync`, then
asks for `sudo` once to move it into `~/homebrew/plugins` and restart `plugin_loader`. Decky makes
plugin folders root-owned whenever it starts, so the copy can't go there directly. Run it from a real
terminal, because `sudo` needs one to ask for the password.

Both builds manage the same compatibility tool folders, so installing a component from both
overwrites the same files. Disable the released plugin while testing to avoid duplicate toasts and
update checks.

## License

Copyright (c) 2026 evoluketion

[GPL-3.0](LICENSE). Anyone who shares a changed version has to share its source under the same license.
