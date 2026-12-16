# Decky Compat Loader

<img width="1920" height="1080" alt="20261130131052_1" src="https://github.com/user-attachments/assets/28d20d88-dc48-49ee-900a-70a60e75dd54" />

Decky plugin that installs and updates DroidDeck Proton, DroidDeck Turnip, Lepton 14 (Armada) and
Android apps from GitHub releases. Android apps can also come from Gitea and Forgejo sites such as
Codeberg.

| Component | Source | Installed to |
|---|---|---|
| DroidDeck Proton | [Droid-Deck/DroidDeck-Proton](https://github.com/Droid-Deck/DroidDeck-Proton) `DroidDeck-Proton-*-aarch64.tar.gz` | `~/.steam/steam/compatibilitytools.d/<archive folder>` |
| DroidDeck Turnip | [Droid-Deck/Drivers](https://github.com/Droid-Deck/Drivers) `DD-Turnip-v*.zip` (the `linux/` folder) | `~/.local/share/armada/turnip/DD.Turnip.v<version>` |
| Lepton 14 (Armada) | [evoluketion/lepton14-armada](https://github.com/evoluketion/lepton14-armada) `lepton14_armada-*.tar.gz` | `~/.steam/steam/compatibilitytools.d/lepton14_armada` |

Each component has its own "Allow pre-releases" toggle. Downloads are checked against the
release's `.sha512sum` / `.sha256` file before anything is installed. Older versions are left
in place so games pinned to them keep working. Lepton 14 (Armada) is the exception: it is one folder,
replaced on each update, because Steam ties apps to the tool's name. It runs on Steam's own Lepton 14
(app 5181730), which the panel offers to install when it is missing.

Updates are checked every six hours and with "Check for updates". GitHub allows 60 unauthenticated
requests an hour, one per component or app per check, so a repo checked in the last two minutes reuses
that result. If the limit is reached anyway, checks pause until GitHub's reset time, shown under the
button, and the last known versions stay on screen.

The plugin checks its own releases the same way. When a newer
`decky-compat-loader-v<version>.zip` is out, a notification appears and the panel shows an update
button that hands the zip to Decky's installer. Decky asks you to confirm, checks the zip against
GitHub's SHA-256, replaces the plugin and reloads it. Settings and the app list are kept. The dev
build has no `repository` in its `package.json`, so it never offers to update itself.

## Android apps

Add an app with its repository, a pattern for the APK in its releases (`*` matches anything, such as
`MyApp-*-arm64-v8a.apk`), a name and a folder. The repository is `owner/repo` for GitHub, or a link to a
public GitHub, Gitea or Forgejo repository (`https://codeberg.org/owner/repo`), with the Source setting
picking which. GitLab is not supported. The **?** button in the dialog explains each option. The pattern has to match
exactly one APK per release; "Check pattern" shows what it matches. The APK is saved as
`<folder>/<name>/<name>.apk`, with the folder defaulting to `~/roms/android`. Changing the default only
affects apps added afterwards, and an app's name and folder are fixed once it is added.

Updates overwrite that file. Lepton notices the APK changed the next time the app starts and reinstalls
it, keeping the app's data. The newest release by publish date counts as the latest, and downloads are
checked against the SHA-256 GitHub publishes for each release file. Gitea and Forgejo publish none, so
those downloads are only checked to be a valid APK.

After the first download the app is added to Steam with Lepton 14 (Armada) as its compatibility tool
(Armada's own Lepton when Lepton 14 is not installed), which can be changed per app. A Steam shortcut
that already launches the same APK, such as one made with the Armada Store, is reused and keeps its
compatibility tool. Removing an app stops updating it; "Delete files" also deletes the APK and its
shortcut.

## Build

    npm install
    ./scripts/package.sh      # -> out/decky-compat-loader-v<version>.zip

Install the zip from Decky's Developer settings ("Install plugin from ZIP"), or copy
`out/decky-compat-loader/` to `~/homebrew/plugins/` and restart `plugin_loader`.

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
