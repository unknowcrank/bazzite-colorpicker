# bazzite-colorpicker

A fast, lightweight, native Wayland color picker built for **Bazzite (KDE Plasma 6)**.  
Press a global shortcut, hover over any pixel with a sleek dark-mode preview card next to your cursor, left-click, and the color code is instantly in your clipboard.

## Features

- **Zero idle overhead:** No background daemon running; launches on demand via KDE global shortcuts.
- **Sleek dark-mode cursor HUD:** Shows a live color swatch (or optional pixel loupe) and hex code right next to your cursor without flashing a fullscreen window.
- **Single-instance safe:** Pressing the shortcut again while already picking won't open duplicate windows.
- **Settings & color history (`S`):** Customize output format (`#RRGGBB`, `#rrggbb`, `rgb()`, `hsl()`), optional pixel loupe (`5×5`–`13×13`), WCAG contrast hint, shortcut, and click-to-copy recent colors.
- **Immutable-OS friendly:** Zero external Rust crates; links directly against `libsystemd.so.0` and installs cleanly into `~/.local` (survives `rpm-ostree` / Bazzite system updates).

---

## Installation

### 1. Requirements
Bazzite (KDE Plasma 6) already includes almost everything needed (`libsystemd`, `spectacle`, `wl-copy`, GTK3 + `gtk-layer-shell`).  
If you don't have Rust installed yet, install it once:

```bash
brew install rust
```

### 2. Clone & Install

```bash
git clone https://github.com/unknowcrank/bazzite-colorpicker.git
cd bazzite-colorpicker
./install.sh
```

This builds the release binary, installs it to `~/.local/bin/bazzite-colorpicker`, and registers the global shortcut **`Alt + ^`**.

---

## Usage

1. Press **`Alt + ^`** anywhere on your desktop.
2. Move your cursor over any pixel — a compact preview card appears next to it.
3. **Left-click** (or press `Enter` / `Space`) to copy the color code to your clipboard.

### Controls While Picking

| Action | Control |
| :--- | :--- |
| Pick & copy color | **Left-click** / `Enter` / `Space` |
| 1-pixel precision nudge | **Arrow keys** (`↑` `↓` `←` `→`) |
| Open settings & history | **`S`** or **`F1`** |
| Cancel | **Right-click** or **`Esc`** |

---

## Settings & Customization

Open the settings window anytime by pressing **`S`** while picking, running `bazzite-colorpicker --settings`, or launching **Color Picker → Settings & Color History** from your KDE app menu.

All preferences are saved automatically in `~/.config/bazzite-colorpicker/config.ini`:
- **Format:** `#RRGGBB`, `#rrggbb`, `RRGGBB`, `rrggbb`, `rgb(r, g, b)`, or `hsl(h, s%, l%)`
- **Preview style:** Solid color swatch (default) or zoomed pixel loupe (`5×5`, `7×7`, `9×9`, `11×11`, `13×13`)
- **Extras:** Optional color name, RGB line, or WCAG contrast recommendation
- **Shortcut:** Click to record a new key combination or open KDE System Settings
- **Recent colors:** Click any of the last 10 picked colors to copy it again

---

## CLI Options

```text
bazzite-colorpicker [OPTIONS]
  -l, --lower       Output lowercase hex (#rrggbb)
  -n, --no-hash     Omit leading '#' (RRGGBB)
      --rgb         Output CSS rgb(r, g, b)
      --hsl         Output CSS hsl(h, s%, l%)
  -q, --no-notify   Disable desktop notification
      --no-preview  Use direct KWin picker without cursor preview HUD
      --portal      Force XDG Desktop Portal backend
  -s, --settings    Open the settings & color history window
      --self-test   Run a non-interactive D-Bus & clipboard health check
  -h, --help        Show help
  -V, --version     Show version
```

---

## Uninstall

```bash
./uninstall.sh
```

## License

[MIT](LICENSE)
