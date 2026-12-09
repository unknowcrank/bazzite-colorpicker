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
    if ! command -v cargo >/dev/null 2>&1; then
        echo "Error: Rust (cargo) is required to build from source." >&2
        echo "Install it on Bazzite with: brew install rust" >&2
        echo "Or via rustup: https://rustup.rs" >&2
        exit 1
    fi
    echo "-> Building release binary..."
    cargo build --release --manifest-path "${SCRIPT_DIR}/Cargo.toml"
fi

RELEASE_BIN="${SCRIPT_DIR}/target/release/bazzite-colorpicker"
if [[ ! -x "${RELEASE_BIN}" ]]; then
    echo "Error: Release binary not found at ${RELEASE_BIN}" >&2
    exit 1
fi

if ! command -v wl-copy >/dev/null 2>&1; then
    echo "Note: 'wl-copy' (wl-clipboard) not found; KDE Klipper D-Bus fallback will be used."
fi

install -Dm755 "${RELEASE_BIN}" "${BIN_PATH}"
echo "-> Installed binary: ${BIN_PATH}"

install -Dm644 "${SCRIPT_DIR}/common.py" "${SHARE_DIR}/common.py"
install -Dm644 "${SCRIPT_DIR}/overlay.py" "${SHARE_DIR}/overlay.py"
install -Dm644 "${SCRIPT_DIR}/settings.py" "${SHARE_DIR}/settings.py"
echo "-> Installed overlay & settings UI: ${SHARE_DIR}"

mkdir -p "${APP_DIR}"
cat > "${DESKTOP_PATH}" <<EOF
[Desktop Entry]
Type=Application
Name=Color Picker
GenericName=Wayland Color Picker
Comment=Pick any color from your screen and copy its hex code to the clipboard
Exec=${BIN_PATH}
Icon=color-picker
Terminal=false
StartupNotify=false
Categories=Graphics;Utility;
Keywords=color;picker;hex;eyedropper;pipette;
X-KDE-Shortcuts=${DEFAULT_SHORTCUT}
Actions=OpenSettings;PickLowercase;PickRgb;

[Desktop Action OpenSettings]
Name=Settings & Color History
Exec=${BIN_PATH} --settings

[Desktop Action PickLowercase]
Name=Pick Color (#rrggbb)
Exec=${BIN_PATH} --lower

[Desktop Action PickRgb]
Name=Pick Color (rgb)
Exec=${BIN_PATH} --rgb
EOF
chmod 0644 "${DESKTOP_PATH}"
echo "-> Installed desktop entry: ${DESKTOP_PATH}"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APP_DIR}" >/dev/null 2>&1 || true
fi

if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 >/dev/null 2>&1 || true
    echo "-> Refreshed KDE application cache"
fi

# Register default shortcut in kglobalshortcutsrc only if not yet customized by the user.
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
            echo "-> Note: ${DEFAULT_SHORTCUT} is already bound in ${CONFIG_FILE}; assign a free shortcut in System Settings -> Shortcuts."
        fi
        if [[ "${CONFLICT}" -eq 0 ]]; then
            kwriteconfig6 --file kglobalshortcutsrc --group services --group "${DESKTOP_NAME}" --key _launch "${DEFAULT_SHORTCUT}"
            if command -v busctl >/dev/null 2>&1; then
                # 134217822 = 0x0800005E (Qt::ALT | Qt::Key_AsciiCircum)
                busctl --user call org.kde.kglobalaccel /kglobalaccel org.kde.KGlobalAccel setForeignShortcut asai 4 "${DESKTOP_NAME}" "_launch" "Color Picker" "Color Picker" 1 134217822 >/dev/null 2>&1 || true
            fi
            if command -v kbuildsycoca6 >/dev/null 2>&1; then
                kbuildsycoca6 >/dev/null 2>&1 || true
            fi
            echo "-> Registered KDE global shortcut: ${DEFAULT_SHORTCUT}"
        fi
    else
        echo "-> Kept existing KDE global shortcut: ${EXISTING}"
    fi
fi

if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
    echo "-> Tip: Add ~/.local/bin to your PATH to run 'bazzite-colorpicker' from any terminal."
fi

echo ""
echo "Done! Press ${DEFAULT_SHORTCUT} anywhere to pick a color (press S while picking for settings)."
