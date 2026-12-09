#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
SHARE_DIR="${HOME}/.local/share/bazzite-colorpicker"
APP_DIR="${HOME}/.local/share/applications"
BIN_PATH="${BIN_DIR}/bazzite-colorpicker"
DESKTOP_NAME="bazzite-colorpicker.desktop"
DESKTOP_PATH="${APP_DIR}/${DESKTOP_NAME}"
DEFAULT_SHORTCUT="Alt+^"

SKIP_BUILD=0
if [[ "${1:-}" == "--skip-build" ]]; then
    SKIP_BUILD=1
fi

if [[ "${SKIP_BUILD}" -eq 0 ]]; then
    echo "-> Kompiliere Release-Binary..."
    cargo build --release --manifest-path "${SCRIPT_DIR}/Cargo.toml"
fi

RELEASE_BIN="${SCRIPT_DIR}/target/release/bazzite-colorpicker"
if [[ ! -x "${RELEASE_BIN}" ]]; then
    echo "Fehler: Release-Binary nicht gefunden unter ${RELEASE_BIN}" >&2
    exit 1
fi

install -Dm755 "${RELEASE_BIN}" "${BIN_PATH}"
echo "-> Binary installiert: ${BIN_PATH}"

install -Dm644 "${SCRIPT_DIR}/overlay.py" "${SHARE_DIR}/overlay.py"
echo "-> Vorschau-Overlay installiert: ${SHARE_DIR}/overlay.py"

install -Dm644 "${SCRIPT_DIR}/settings.py" "${SHARE_DIR}/settings.py"
echo "-> Einstellungsmenü installiert: ${SHARE_DIR}/settings.py"

mkdir -p "${APP_DIR}"
cat > "${DESKTOP_PATH}" <<EOF
[Desktop Entry]
Type=Application
Name=Farbwähler
Name[en]=Color Picker
GenericName=Wayland Color Picker
Comment=Farbe per Linksklick vom Bildschirm aufnehmen und als Hex-Code kopieren
Exec=${BIN_PATH}
Icon=color-picker
Terminal=false
StartupNotify=false
Categories=Graphics;Utility;
Keywords=color;picker;hex;farbwähler;eyedropper;pipette;
X-KDE-Shortcuts=${DEFAULT_SHORTCUT}
Actions=OpenSettings;PickLowercase;PickRgb;

[Desktop Action OpenSettings]
Name=Einstellungen & Farb-Historie
Exec=${BIN_PATH} --settings

[Desktop Action PickLowercase]
Name=Farbe aufnehmen (#rrggbb)
Exec=${BIN_PATH} --lower

[Desktop Action PickRgb]
Name=Farbe aufnehmen (rgb)
Exec=${BIN_PATH} --rgb
EOF
chmod 0644 "${DESKTOP_PATH}"
echo "-> Desktop-Eintrag installiert: ${DESKTOP_PATH}"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APP_DIR}" >/dev/null 2>&1 || true
fi

if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 >/dev/null 2>&1 || true
    echo "-> KDE Sycoca-Cache aktualisiert"
fi

# Register default shortcut in kglobalshortcutsrc only if not yet configured by the user.
if command -v kwriteconfig6 >/dev/null 2>&1; then
    CONFIG_FILE="${HOME}/.config/kglobalshortcutsrc"
    EXISTING=""
    if command -v kreadconfig6 >/dev/null 2>&1; then
        EXISTING="$(kreadconfig6 --file kglobalshortcutsrc --group services --group "${DESKTOP_NAME}" --key _launch 2>/dev/null || true)"
    fi
    if [[ -z "${EXISTING}" || "${EXISTING}" == "Meta+Shift+C" ]]; then
        CONFLICT=0
        if [[ -f "${CONFIG_FILE}" ]] && grep -qF "=${DEFAULT_SHORTCUT}" "${CONFIG_FILE}"; then
            CONFLICT=1
            echo "-> Hinweis: ${DEFAULT_SHORTCUT} ist in ${CONFIG_FILE} bereits vergeben; weise unter Systemeinstellungen -> Kurzbefehle einen freien Kurzbefehl zu."
        fi
        if [[ "${CONFLICT}" -eq 0 ]]; then
            kwriteconfig6 --file kglobalshortcutsrc --group services --group "${DESKTOP_NAME}" --key _launch "${DEFAULT_SHORTCUT}"
            if command -v busctl >/dev/null 2>&1; then
                # 134217822 = 0x0800005E (Qt::ALT | Qt::Key_AsciiCircum)
                busctl --user call org.kde.kglobalaccel /kglobalaccel org.kde.KGlobalAccel setForeignShortcut asai 4 "${DESKTOP_NAME}" "_launch" "Farbwähler" "Farbwähler" 1 134217822 >/dev/null 2>&1 || true
            fi
            if command -v kbuildsycoca6 >/dev/null 2>&1; then
                kbuildsycoca6 >/dev/null 2>&1 || true
            fi
            echo "-> KDE Global Shortcut registriert: ${DEFAULT_SHORTCUT}"
        fi
    else
        echo "-> Bestehender KDE Global Shortcut beibehalten: ${EXISTING}"
    fi
fi

echo "Fertig! Starte den Farbwähler mit ${DEFAULT_SHORTCUT} oder '${BIN_PATH}'."
