# bazzite-colorpicker

Ein extrem schlanker, nativer Wayland-Farbwähler für **Bazzite (KDE Plasma 6)** in reinem Rust mit direkter `libsystemd.so.0` (`sd-bus`) Anbindung und **null externen Crate-Abhängigkeiten**.

## Architektur & Performance

- **Live-Cursor-Vorschau (`overlay.py`):** Zeigt beim Auswählen über `zwlr_layer_shell_v1` direkt neben dem Cursor eine **Pixel-Lupe**, ein **Live-Farbfeld**, den **Hex-Code** (`#RRGGBB`) sowie optional `RGB` und WCAG-Kontrast.
- **Einstellungsmenü & Farb-Historie (`settings.py`):** Anpassbares Format (`#RRGGBB`, `#rrggbb`, `rgb`, `hsl`), Lupen-Raster & Zoom, WCAG-Kontrast-Badge, Shortcut-Konfiguration und klickbare Liste der zuletzt aufgenommenen Farben.
- **Zero-Idle-Overhead:** Kein dauerhafter Hintergrund-Daemon. Der Start erfolgt direkt on-demand über KDE `kglobalaccel` (`Alt+^`).
- **KWin Compositor & XDG Portal Fallback:** Mit `--no-preview` (oder falls kein Overlay möglich ist) greift direkt `org.kde.KWin /ColorPicker` bzw. `org.freedesktop.portal.Screenshot.PickColor`.
- **Wayland Clipboard:** Schreibt den exakten Farbcode ohne abschließenden Zeilenumbruch via `wl-copy` in die Wayland-Zwischenablage (mit `org.kde.klipper` D-Bus Fallback).
- **Desktop-Benachrichtigung:** Sendet eine flüchtige KDE-Benachrichtigung inklusive 64×64-Farbfeld (`image-data` mit kontrastierendem 2px-Rahmen).
- **Immutable-OS-tauglich:** Kompiliert ohne `-devel`-Pakete gegen `/usr/lib64/libsystemd.so.0` und installiert ausschließlich ins Benutzerverzeichnis (`~/.local/bin` & `~/.local/share/applications`), vollständig kompatibel mit `rpm-ostree` / Bazzite-Updates.

## Installation

```bash
./install.sh
```

Standard-Tastenkombination: **`Alt + ^`**

Steuerung während der Farbauswahl:
- **Linksklick** oder **Enter**: Pixel-Farbe aufnehmen → `#RRGGBB` in Zwischenablage speichern.
- **Pfeiltasten**: 1px-Feinjustierung des Cursors.
- **S** oder **F1**: Einstellungsmenü öffnen.
- **Rechtsklick** oder **Esc**: Abbrechen (Zwischenablage bleibt unverändert).

### Shortcut anpassen

KDE **Systemeinstellungen → Tastatur → Kurzbefehle → Farbwähler** (oder `bazzite-colorpicker.desktop`). Dort lassen sich auch die Aktionen für `#rrggbb` (Kleinbuchstaben) und `rgb(r, g, b)` direkt auf eigene Shortcuts legen.

## CLI-Optionen

```text
bazzite-colorpicker [OPTIONEN]
  -l, --lower       Hex-Code in Kleinbuchstaben (#rrggbb)
  -n, --no-hash     Führendes '#' weglassen (RRGGBB)
      --rgb         Als CSS rgb(r, g, b) formatieren
  -q, --no-notify   Keine Desktop-Benachrichtigung anzeigen
      --no-preview  Direkten KWin-Modus ohne Lupe/Hex-Vorschau nutzen
      --portal      XDG-Desktop-Portal statt Overlay/KWin erzwingen
  -s, --settings    Einstellungsmenü öffnen
      --self-test   Nicht-interaktiven D-Bus- und Clipboard-Systemcheck ausführen
  -h, --help        Hilfe anzeigen
  -V, --version     Version anzeigen
```

## Deinstallation

```bash
./uninstall.sh
```
