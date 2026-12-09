#!/usr/bin/env bash
set -euo pipefail

BIN_PATH="${HOME}/.local/bin/bazzite-colorpicker"
DESKTOP_NAME="bazzite-colorpicker.desktop"
DESKTOP_PATH="${HOME}/.local/share/applications/${DESKTOP_NAME}"

rm -f "${BIN_PATH}" "${DESKTOP_PATH}"
rm -rf "${HOME}/.local/share/bazzite-colorpicker"
echo "-> Binary, Overlay und Desktop-Eintrag entfernt"

if command -v kwriteconfig6 >/dev/null 2>&1; then
    kwriteconfig6 --file kglobalshortcutsrc --group services --group "${DESKTOP_NAME}" --key _launch --delete >/dev/null 2>&1 || true
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${HOME}/.local/share/applications" >/dev/null 2>&1 || true
fi

if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 >/dev/null 2>&1 || true
fi

echo "Deinstallation abgeschlossen."
