# NX

An unofficial, native Linux desktop companion app for Nothing audio devices, built with Python 3, GTK4, Libadwaita, BlueZ D-Bus, and Bluetooth Classic RFCOMM.
<img width="1639" height="1148" alt="image" src="https://github.com/user-attachments/assets/8851645f-7f5a-409b-9c50-7e106d3842ab" />
<img width="1639" height="1148" alt="image" src="https://github.com/user-attachments/assets/fd5b94c2-9ba4-4fd3-83b1-f10aa1861d8a" />
<img width="1639" height="1148" alt="image" src="https://github.com/user-attachments/assets/df3be18f-240b-4453-92f7-183ec6ae07a7" />

## Features

- **Live Battery Telemetry** — Left, Right, and Case battery levels with charging indicators and color thresholds (`>= 50%` green, `30%–49%` yellow/amber, `< 30%` red).
- **Noise Control (ANC)** — Switch between Off, Transparency, and Noise Cancelling modes/levels (`Low`, `Mid`, `High`, `Adaptive`).
- **Equalizer & Enhanced Bass** — Built-in presets (`Balanced`, `Voice`, `More Treble`, `More Bass`), 3-band custom EQ sliders, Enhanced Bass controls, and persistent saved custom EQ presets.
- **Connection Popup HUD** — Compact, non-focus-stealing connection overlay preferring `gtk4-layer-shell` (`Layer.OVERLAY`) on compatible Wayland compositors, with automatic fallback to `notify-send` desktop notifications or an `Adw.Window` HUD.
- **System Tray Icon** — Optional background tray icon (`AyatanaAppIndicator3` via isolated helper subprocess) with live battery readout, ANC toggles, quick EQ submenu, and **Keep Running in Tray**.
- **Per-Device Profiles & Finish Variants** — Saves `auto_restore`, color finish (`Black`, `Silver`, `White`, `Yellow`, etc.), metadata cache, and local gesture bindings in `$XDG_CONFIG_HOME/nx/config.json`.
- **Hot-Connect Handling** — Settle delay, silent retry backoff, and clean RFCOMM socket teardown on disconnects/resets.

## Supported Devices

### Live-Verified / Primary Profiles
| Model | Internal ID | Status |
| :--- | :--- | :--- |
| Nothing Ear (3) | `B173` | Live-verified (FW `1.0.1.69`) |
| Nothing Ear (a) (2024) | `B162` | Profile & assets complete |

### Added other products in Nothing Lineup
| Model | Internal ID | Matching |
| :--- | :--- | :--- |
| Nothing Ear (1) | `B181` | Model ID & name |
| Nothing Ear (2) | `B155` | Model ID & name |
| Nothing Ear (2024) | `B171` | Model ID & name |
| Nothing Ear (stick) | — | Name/alias |
| Nothing Ear (open) | — | Name/alias |
| Nothing Ear (3a) | — | Name/alias |
| Nothing Headphone (1) | — | Name/alias |
| Nothing Headphone (a) | — | Name/alias |

## Installation

### Fedora / RHEL / openSUSE (`.rpm`)
```bash
./packaging/build-rpm.sh
sudo dnf install ./dist/nx-*.noarch.rpm
```

### Debian / Ubuntu / Linux Mint (`.deb`)
```bash
./packaging/build-deb.sh
sudo apt install ./dist/nx_*_all.deb
```

### Arch Linux / Manjaro / EndeavourOS (`.pkg.tar.zst`)
```bash
cd packaging
PKGDEST=../dist makepkg -f --nodeps
sudo pacman -U ../dist/nx-*.pkg.tar.zst
```

### Build All Available Packages Locally
```bash
./packaging/build-all.sh
```
Artifacts are written to `dist/`. Packagers not installed on the current host are skipped cleanly.

### Run From Source
```bash
./dev              # Launch GTK4 GUI
./dev --demo       # Launch with in-memory mock Nothing Ear (3) state
./dev test         # Run unit test suite
./dev probe scan   # Run CLI verification probe
NX_DEBUG=1 ./dev   # Enable verbose TX/RX frame logging
```

## License & Assets Disclaimer

- **Source Code, Packaging & Tests:** Licensed under the [MIT License](LICENSE) (`© 2026 Pixelwalk`).
- **Third-Party Assets & Trademarks:** Product images/artwork in `assets/devices/` (and `Product images/`) and all "Nothing" product names/trademarks are **excluded from the MIT License** and remain the property of **Nothing Technology Limited**. See [NOTICE](NOTICE).

NX is an independent, unofficial companion app and is **not** affiliated with, sponsored by, or endorsed by Nothing Technology Limited.
