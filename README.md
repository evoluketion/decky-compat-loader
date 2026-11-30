# Decky Compat Loader

<img width="1920" height="1080" alt="20261130131052_1" src="https://github.com/user-attachments/assets/28d20d88-dc48-49ee-900a-70a60e75dd54" />

Decky plugin that installs and updates DroidDeck Proton, DroidDeck Turnip and Lepton 14 (Armada) from
GitHub releases.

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

## Build

    npm install
    ./scripts/package.sh      # -> out/decky-compat-loader-v<version>.zip

Install the zip from Decky's Developer settings ("Install plugin from ZIP"), or copy
`out/decky-compat-loader/` to `~/homebrew/plugins/` and restart `plugin_loader`.
