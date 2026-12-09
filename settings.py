#!/usr/bin/env python3
"""Settings and color-history utility window for bazzite-colorpicker."""

import os
import shutil
import subprocess
import sys

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from common import (  # noqa: E402
    format_color,
    history_path,
    load_config,
    parse_bool,
    save_config,
)

DESKTOP_NAME = "bazzite-colorpicker.desktop"
DEFAULT_SHORTCUT = "Alt+^"

FORMATS = [
    ("hex-upper", "#RRGGBB (Hex uppercase)"),
    ("hex-lower", "#rrggbb (Hex lowercase)"),
    ("hex-bare-upper", "RRGGBB (No #)"),
    ("hex-bare-lower", "rrggbb (No # lowercase)"),
    ("rgb", "rgb(r, g, b) (CSS RGB)"),
    ("hsl", "hsl(h, s%, l%) (CSS HSL)"),
]

GRID_SIZES = [5, 7, 9, 11, 13]
ZOOM_LEVELS = [5, 7, 9, 11]


def format_hex_to_target(hex_str: str, fmt: str) -> str:
    s = hex_str.lstrip("#")
    return format_color(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), fmt)


def read_current_shortcut() -> str:
    if shutil.which("kreadconfig6"):
        r = subprocess.run(
            [
                "kreadconfig6",
                "--file",
                "kglobalshortcutsrc",
                "--group",
                "services",
                "--group",
                DESKTOP_NAME,
                "--key",
                "_launch",
            ],
            capture_output=True,
            text=True,
        )
        val = r.stdout.strip()
        if val:
            return val.split(",")[0].split("\t")[0]
    return DEFAULT_SHORTCUT


def write_shortcut(shortcut: str, qt_keycode: int | None = None) -> None:
    if shutil.which("kwriteconfig6"):
        subprocess.run(
            [
                "kwriteconfig6",
                "--file",
                "kglobalshortcutsrc",
                "--group",
                "services",
                "--group",
                DESKTOP_NAME,
                "--key",
                "_launch",
                shortcut,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    if qt_keycode is not None and shutil.which("busctl"):
        subprocess.run(
            [
                "busctl",
                "--user",
                "call",
                "org.kde.kglobalaccel",
                "/kglobalaccel",
                "org.kde.KGlobalAccel",
                "setForeignShortcut",
                "asai",
                "4",
                DESKTOP_NAME,
                "_launch",
                "Color Picker",
                "Color Picker",
                "1",
                str(qt_keycode),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    if shutil.which("kbuildsycoca6"):
        subprocess.run(
            ["kbuildsycoca6"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def copy_text(text: str) -> bool:
    if shutil.which("wl-copy"):
        p = subprocess.run(
            ["wl-copy", "--type", "text/plain;charset=utf-8"],
            input=text.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return p.returncode == 0
    return False


def key_event_to_kde_shortcut(event) -> tuple[str, int] | None:
    keyval = event.keyval
    if keyval in (
        Gdk.KEY_Shift_L,
        Gdk.KEY_Shift_R,
        Gdk.KEY_Control_L,
        Gdk.KEY_Control_R,
        Gdk.KEY_Alt_L,
        Gdk.KEY_Alt_R,
        Gdk.KEY_Super_L,
        Gdk.KEY_Super_R,
        Gdk.KEY_Meta_L,
        Gdk.KEY_Meta_R,
        Gdk.KEY_ISO_Level3_Shift,
    ):
        return None

    parts = []
    qt_mods = 0
    state = event.state
    if state & Gdk.ModifierType.SUPER_MASK:
        parts.append("Meta")
        qt_mods |= 0x10000000
    if state & Gdk.ModifierType.CONTROL_MASK:
        parts.append("Ctrl")
        qt_mods |= 0x04000000
    if state & Gdk.ModifierType.MOD1_MASK:
        parts.append("Alt")
        qt_mods |= 0x08000000
    if state & Gdk.ModifierType.SHIFT_MASK:
        parts.append("Shift")
        qt_mods |= 0x02000000

    if keyval in (Gdk.KEY_dead_circumflex, Gdk.KEY_asciicircum):
        key_name = "^"
        qt_key = 0x5E
    else:
        uni = Gdk.keyval_to_unicode(keyval)
        name = Gdk.keyval_name(keyval) or ""
        if not name:
            return None
        key_name = name.upper() if len(name) == 1 else name
        qt_key = ord(chr(uni).upper()) if uni >= 0x20 else 0

    parts.append(key_name)
    qt_code = (qt_mods | qt_key) if qt_key else None
    return "+".join(parts), (qt_code or 0)


class SettingsWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title="Color Picker — Settings")
        self.set_default_size(460, 520)
        self.set_border_width(14)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_resizable(False)

        self.cfg = load_config()
        self.capturing_shortcut = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add(root)

        self.status_label = Gtk.Label(label="")
        self.status_label.set_xalign(0.0)

        # --- Output & Clipboard ---
        root.pack_start(self._section_label("Output & Clipboard"), False, False, 0)
        grid1 = Gtk.Grid(column_spacing=12, row_spacing=8)
        root.pack_start(grid1, False, False, 0)

        fmt_lbl = Gtk.Label(label="Default format:")
        fmt_lbl.set_xalign(0.0)
        fmt_lbl.set_hexpand(True)
        self.fmt_combo = Gtk.ComboBoxText()
        for idx, (fid, flabel) in enumerate(FORMATS):
            self.fmt_combo.append(fid, flabel)
            if fid == self.cfg["FORMAT"]:
                self.fmt_combo.set_active(idx)
        self.fmt_combo.connect("changed", self._on_fmt_changed)
        grid1.attach(fmt_lbl, 0, 0, 1, 1)
        grid1.attach(self.fmt_combo, 1, 0, 1, 1)

        self._add_switch_row(grid1, 1, "Copy to clipboard automatically", "AUTO_COPY")
        self._add_switch_row(grid1, 2, "Show desktop notification with swatch", "NOTIFY_ENABLED")

        root.pack_start(Gtk.Separator(), False, False, 2)

        # --- Cursor Preview & Loupe ---
        root.pack_start(self._section_label("Cursor Preview & Loupe"), False, False, 0)
        grid2 = Gtk.Grid(column_spacing=12, row_spacing=8)
        root.pack_start(grid2, False, False, 0)

        self._add_switch_row(grid2, 0, "Show live preview card while picking", "PREVIEW_ENABLED")
        self._add_switch_row(grid2, 1, "Use pixel loupe instead of solid swatch", "SHOW_LOUPE")

        grid_lbl = Gtk.Label(label="Loupe grid:")
        grid_lbl.set_xalign(0.0)
        grid_lbl.set_hexpand(True)
        self.grid_combo = Gtk.ComboBoxText()
        for idx, gs in enumerate(GRID_SIZES):
            self.grid_combo.append(str(gs), f"{gs}×{gs} px")
            if str(gs) == self.cfg["LOUPE_GRID"]:
                self.grid_combo.set_active(idx)
        self.grid_combo.connect("changed", self._on_grid_changed)
        grid2.attach(grid_lbl, 0, 2, 1, 1)
        grid2.attach(self.grid_combo, 1, 2, 1, 1)

        zoom_lbl = Gtk.Label(label="Loupe zoom:")
        zoom_lbl.set_xalign(0.0)
        zoom_lbl.set_hexpand(True)
        self.zoom_combo = Gtk.ComboBoxText()
        for idx, z in enumerate(ZOOM_LEVELS):
            self.zoom_combo.append(str(z), f"{z}× zoom")
            if str(z) == self.cfg["LOUPE_ZOOM"]:
                self.zoom_combo.set_active(idx)
        self.zoom_combo.connect("changed", self._on_zoom_changed)
        grid2.attach(zoom_lbl, 0, 3, 1, 1)
        grid2.attach(self.zoom_combo, 1, 3, 1, 1)

        self._add_switch_row(grid2, 4, "Show color name (e.g. Sky blue)", "SHOW_COLOR_NAME")
        self._add_switch_row(grid2, 5, "Show RGB values in HUD", "SHOW_RGB_HINT")
        self._add_switch_row(grid2, 6, "Show WCAG contrast recommendation", "SHOW_CONTRAST")

        root.pack_start(Gtk.Separator(), False, False, 2)

        # --- Shortcut ---
        root.pack_start(self._section_label("Global Shortcut"), False, False, 0)
        sc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        root.pack_start(sc_row, False, False, 0)

        self.shortcut_btn = Gtk.Button(label=f"Shortcut: {read_current_shortcut()} (Click to change)")
        self.shortcut_btn.set_hexpand(True)
        self.shortcut_btn.connect("clicked", self._on_capture_shortcut)
        sc_row.pack_start(self.shortcut_btn, True, True, 0)

        kde_btn = Gtk.Button(label="KDE Shortcuts…")
        kde_btn.connect("clicked", self._on_open_kde_shortcuts)
        sc_row.pack_start(kde_btn, False, False, 0)

        root.pack_start(Gtk.Separator(), False, False, 2)

        # --- Color History ---
        hist_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hist_hdr.pack_start(self._section_label("Recent Colors (click to copy)"), True, True, 0)
        clear_btn = Gtk.Button(label="Clear")
        clear_btn.connect("clicked", self._on_clear_history)
        hist_hdr.pack_start(clear_btn, False, False, 0)
        root.pack_start(hist_hdr, False, False, 0)

        self.history_box = Gtk.FlowBox()
        self.history_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.history_box.set_max_children_per_line(5)
        self.history_box.set_row_spacing(6)
        self.history_box.set_column_spacing(6)
        root.pack_start(self.history_box, False, False, 0)
        self._populate_history()

        # --- Footer ---
        root.pack_end(self._build_footer(), False, False, 0)
        root.pack_end(self.status_label, False, False, 0)

        self.connect("key-press-event", self._on_key_press)
        self.connect("destroy", Gtk.main_quit)

    def _section_label(self, text: str) -> Gtk.Label:
        lbl = Gtk.Label()
        lbl.set_markup(f"<b>{text}</b>")
        lbl.set_xalign(0.0)
        return lbl

    def _add_switch_row(self, grid: Gtk.Grid, row: int, label_text: str, key: str) -> None:
        lbl = Gtk.Label(label=label_text)
        lbl.set_xalign(0.0)
        lbl.set_hexpand(True)
        sw = Gtk.Switch()
        sw.set_active(parse_bool(self.cfg[key]))
        sw.set_halign(Gtk.Align.END)
        sw.connect("notify::active", self._on_switch_toggled, key)
        grid.attach(lbl, 0, row, 1, 1)
        grid.attach(sw, 1, row, 1, 1)

    def _set_status(self, text: str) -> None:
        self.status_label.set_markup(f"<small><i>{text}</i></small>")

    def _on_fmt_changed(self, combo: Gtk.ComboBoxText) -> None:
        fid = combo.get_active_id()
        if fid:
            self.cfg["FORMAT"] = fid
            save_config(self.cfg)
            self._set_status("Default format saved.")

    def _on_grid_changed(self, combo: Gtk.ComboBoxText) -> None:
        val = combo.get_active_id()
        if val:
            self.cfg["LOUPE_GRID"] = val
            save_config(self.cfg)
            self._set_status("Loupe grid saved.")

    def _on_zoom_changed(self, combo: Gtk.ComboBoxText) -> None:
        val = combo.get_active_id()
        if val:
            self.cfg["LOUPE_ZOOM"] = val
            save_config(self.cfg)
            self._set_status("Loupe zoom saved.")

    def _on_switch_toggled(self, sw: Gtk.Switch, _pspec, key: str) -> None:
        self.cfg[key] = "true" if sw.get_active() else "false"
        save_config(self.cfg)
        self._set_status("Setting saved.")

    def _on_capture_shortcut(self, _btn: Gtk.Button) -> None:
        self.capturing_shortcut = True
        self.shortcut_btn.set_label("Press desired shortcut now (Esc = cancel)…")

    def _on_key_press(self, _win: Gtk.Window, event) -> bool:
        if not self.capturing_shortcut:
            if event.keyval == Gdk.KEY_Escape:
                self.destroy()
                return True
            return False

        if event.keyval == Gdk.KEY_Escape:
            self.capturing_shortcut = False
            self.shortcut_btn.set_label(f"Shortcut: {read_current_shortcut()} (Click to change)")
            return True

        res = key_event_to_kde_shortcut(event)
        if res:
            combo, qt_code = res
            self.capturing_shortcut = False
            write_shortcut(combo, qt_code if qt_code else None)
            self.shortcut_btn.set_label(f"Shortcut: {combo} (Click to change)")
            self._set_status(f"Shortcut updated to '{combo}'.")
            return True
        return False

    def _on_open_kde_shortcuts(self, _btn: Gtk.Button) -> None:
        if shutil.which("systemsettings"):
            subprocess.Popen(["systemsettings", "kcm_keys"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _populate_history(self) -> None:
        for child in self.history_box.get_children():
            self.history_box.remove(child)

        path = history_path()
        items: list[str] = []
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                items = [line.strip() for line in f if line.strip().startswith("#") and len(line.strip()) == 7]

        if not items:
            empty = Gtk.Label(label="No colors picked yet.")
            empty.set_xalign(0.0)
            self.history_box.add(empty)
            self.history_box.show_all()
            return

        for hex_code in items[:10]:
            btn = Gtk.Button()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            swatch = Gtk.DrawingArea()
            swatch.set_size_request(14, 14)
            swatch.connect("draw", self._draw_swatch, hex_code)
            lbl = Gtk.Label(label=hex_code)
            box.pack_start(swatch, False, False, 0)
            box.pack_start(lbl, False, False, 0)
            btn.add(box)
            btn.connect("clicked", self._on_history_clicked, hex_code)
            self.history_box.add(btn)
        self.history_box.show_all()

    def _draw_swatch(self, widget: Gtk.DrawingArea, ctx, hex_code: str) -> bool:
        s = hex_code.lstrip("#")
        r, g, b = int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        ctx.rectangle(0, 0, w, h)
        ctx.set_source_rgb(r, g, b)
        ctx.fill_preserve()
        ctx.set_source_rgba(1.0, 1.0, 1.0, 0.35)
        ctx.set_line_width(1.0)
        ctx.stroke()
        return False

    def _on_history_clicked(self, _btn: Gtk.Button, hex_code: str) -> None:
        formatted = format_hex_to_target(hex_code, self.cfg["FORMAT"])
        if copy_text(formatted):
            self._set_status(f"Copied to clipboard: {formatted}")

    def _on_clear_history(self, _btn: Gtk.Button) -> None:
        path = history_path()
        if os.path.isfile(path):
            os.remove(path)
        self._populate_history()
        self._set_status("Color history cleared.")

    def _build_footer(self) -> Gtk.Box:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pick_btn = Gtk.Button(label="Pick Color Now")
        pick_btn.connect("clicked", self._on_pick_now)
        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _b: self.destroy())
        bar.pack_start(pick_btn, False, False, 0)
        bar.pack_end(close_btn, False, False, 0)
        return bar

    def _on_pick_now(self, _btn: Gtk.Button) -> None:
        bin_path = shutil.which("bazzite-colorpicker") or os.path.expanduser("~/.local/bin/bazzite-colorpicker")
        self.destroy()
        subprocess.Popen([bin_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main() -> int:
    win = SettingsWindow()
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
