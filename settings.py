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

DESKTOP_NAME = "bazzite-colorpicker.desktop"
DEFAULT_SHORTCUT = "Alt+^"

FORMATS = [
    ("hex-upper", "#RRGGBB (Hex Großbuchstaben)"),
    ("hex-lower", "#rrggbb (Hex Kleinbuchstaben)"),
    ("hex-bare-upper", "RRGGBB (Ohne #)"),
    ("hex-bare-lower", "rrggbb (Ohne # klein)"),
    ("rgb", "rgb(r, g, b) (CSS RGB)"),
    ("hsl", "hsl(h, s%, l%) (CSS HSL)"),
]

GRID_SIZES = [5, 7, 9, 11, 13]
ZOOM_LEVELS = [5, 7, 9, 11]


def config_dir() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "bazzite-colorpicker")


def config_path() -> str:
    return os.path.join(config_dir(), "config.ini")


def history_path() -> str:
    return os.path.join(config_dir(), "history.txt")


def load_config() -> dict[str, str]:
    cfg = {
        "FORMAT": "hex-upper",
        "PREVIEW_ENABLED": "true",
        "SHOW_LOUPE": "false",
        "LOUPE_GRID": "9",
        "LOUPE_ZOOM": "7",
        "SHOW_COLOR_NAME": "false",
        "SHOW_RGB_HINT": "false",
        "SHOW_CONTRAST": "false",
        "NOTIFY_ENABLED": "true",
        "AUTO_COPY": "true",
        "HISTORY_MAX": "10",
    }
    path = config_path()
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k, v = k.strip(), v.strip()
                if k in cfg:
                    cfg[k] = v
    return cfg


def save_config(cfg: dict[str, str]) -> None:
    os.makedirs(config_dir(), exist_ok=True)
    lines = ["# bazzite-colorpicker configuration"]
    for k, v in cfg.items():
        lines.append(f"{k}={v}")
    with open(config_path(), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def parse_bool(val: str) -> bool:
    return val.strip().lower() in ("1", "true", "yes", "on")


def format_hex_to_target(hex_str: str, fmt: str) -> str:
    s = hex_str.lstrip("#")
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    if fmt == "hex-lower":
        return f"#{r:02x}{g:02x}{b:02x}"
    if fmt == "hex-bare-upper":
        return f"{r:02X}{g:02X}{b:02X}"
    if fmt == "hex-bare-lower":
        return f"{r:02x}{g:02x}{b:02x}"
    if fmt == "rgb":
        return f"rgb({r}, {g}, {b})"
    if fmt == "hsl":
        rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
        mx, mn = max(rf, gf, bf), min(rf, gf, bf)
        l = (mx + mn) / 2.0
        if abs(mx - mn) < 1e-9:
            h = s_pct = 0
        else:
            d = mx - mn
            sat = d / (2.0 - mx - mn) if l > 0.5 else d / (mx + mn)
            if abs(mx - rf) < 1e-9:
                hue = (gf - bf) / d + (6.0 if gf < bf else 0.0)
            elif abs(mx - gf) < 1e-9:
                hue = (bf - rf) / d + 2.0
            else:
                hue = (rf - gf) / d + 4.0
            h = round((hue / 6.0) * 360) % 360
            s_pct = round(sat * 100)
        return f"hsl({h}, {s_pct}%, {round(l * 100)}%)"
    return f"#{r:02X}{g:02X}{b:02X}"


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
                "Farbwähler",
                "Farbwähler",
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
        super().__init__(title="Farbwähler — Einstellungen")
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

        # --- Sektion 1: Ausgabe & Zwischenablage ---
        root.pack_start(self._section_label("Ausgabe & Zwischenablage"), False, False, 0)
        grid1 = Gtk.Grid(column_spacing=12, row_spacing=8)
        root.pack_start(grid1, False, False, 0)

        fmt_lbl = Gtk.Label(label="Standard-Format:")
        fmt_lbl.set_xalign(0.0)
        fmt_lbl.set_hexpand(True)
        self.fmt_combo = Gtk.ComboBoxText()
        active_idx = 0
        for idx, (fid, flabel) in enumerate(FORMATS):
            self.fmt_combo.append(fid, flabel)
            if fid == self.cfg["FORMAT"]:
                active_idx = idx
        self.fmt_combo.set_active(active_idx)
        self.fmt_combo.connect("changed", self._on_fmt_changed)
        grid1.attach(fmt_lbl, 0, 0, 1, 1)
        grid1.attach(self.fmt_combo, 1, 0, 1, 1)

        self._add_switch_row(grid1, 1, "Automatisch in Zwischenablage kopieren", "AUTO_COPY")
        self._add_switch_row(grid1, 2, "Benachrichtigung mit Farbfeld anzeigen", "NOTIFY_ENABLED")

        root.pack_start(Gtk.Separator(), False, False, 2)

        # --- Sektion 2: Cursor-Vorschau & Lupe ---
        root.pack_start(self._section_label("Cursor-Vorschau & Lupe"), False, False, 0)
        grid2 = Gtk.Grid(column_spacing=12, row_spacing=8)
        root.pack_start(grid2, False, False, 0)

        self._add_switch_row(grid2, 0, "Live-Vorschau beim Auswählen anzeigen", "PREVIEW_ENABLED")
        self._add_switch_row(grid2, 1, "Pixel-Lupe statt Farbfeld verwenden", "SHOW_LOUPE")

        grid_lbl = Gtk.Label(label="Lupen-Raster:")
        grid_lbl.set_xalign(0.0)
        grid_lbl.set_hexpand(True)
        self.grid_combo = Gtk.ComboBoxText()
        for idx, gs in enumerate(GRID_SIZES):
            self.grid_combo.append(str(gs), f"{gs}×{gs} Pixel")
            if str(gs) == self.cfg["LOUPE_GRID"]:
                self.grid_combo.set_active(idx)
        self.grid_combo.connect("changed", self._on_grid_changed)
        grid2.attach(grid_lbl, 0, 2, 1, 1)
        grid2.attach(self.grid_combo, 1, 2, 1, 1)

        zoom_lbl = Gtk.Label(label="Lupen-Zoom:")
        zoom_lbl.set_xalign(0.0)
        zoom_lbl.set_hexpand(True)
        self.zoom_combo = Gtk.ComboBoxText()
        for idx, z in enumerate(ZOOM_LEVELS):
            self.zoom_combo.append(str(z), f"{z}× Vergrößerung")
            if str(z) == self.cfg["LOUPE_ZOOM"]:
                self.zoom_combo.set_active(idx)
        self.zoom_combo.connect("changed", self._on_zoom_changed)
        grid2.attach(zoom_lbl, 0, 3, 1, 1)
        grid2.attach(self.zoom_combo, 1, 3, 1, 1)

        self._add_switch_row(grid2, 4, "Farbnamen anzeigen (z. B. Sky blue)", "SHOW_COLOR_NAME")
        self._add_switch_row(grid2, 5, "RGB-Zeile im HUD anzeigen", "SHOW_RGB_HINT")
        self._add_switch_row(grid2, 6, "WCAG-Kontrastempfehlung anzeigen", "SHOW_CONTRAST")

        root.pack_start(Gtk.Separator(), False, False, 2)

        # --- Sektion 3: Tastenkürzel ---
        root.pack_start(self._section_label("Tastenkürzel"), False, False, 0)
        sc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        root.pack_start(sc_row, False, False, 0)

        self.shortcut_btn = Gtk.Button(label=f"Shortcut: {read_current_shortcut()} (Klicken zum Ändern)")
        self.shortcut_btn.set_hexpand(True)
        self.shortcut_btn.connect("clicked", self._on_capture_shortcut)
        sc_row.pack_start(self.shortcut_btn, True, True, 0)

        kde_btn = Gtk.Button(label="KDE Kurzbefehle…")
        kde_btn.connect("clicked", self._on_open_kde_shortcuts)
        sc_row.pack_start(kde_btn, False, False, 0)

        root.pack_start(Gtk.Separator(), False, False, 2)

        # --- Sektion 4: Farb-Historie ---
        hist_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hist_hdr.pack_start(self._section_label("Letzte Farben (Klick kopiert)"), True, True, 0)
        clear_btn = Gtk.Button(label="Leeren")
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

        # --- Status & Aktionsleiste ---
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
            self._set_status("Standard-Format gespeichert.")

    def _on_grid_changed(self, combo: Gtk.ComboBoxText) -> None:
        val = combo.get_active_id()
        if val:
            self.cfg["LOUPE_GRID"] = val
            save_config(self.cfg)
            self._set_status("Lupen-Raster gespeichert.")

    def _on_zoom_changed(self, combo: Gtk.ComboBoxText) -> None:
        val = combo.get_active_id()
        if val:
            self.cfg["LOUPE_ZOOM"] = val
            save_config(self.cfg)
            self._set_status("Lupen-Zoom gespeichert.")

    def _on_switch_toggled(self, sw: Gtk.Switch, _pspec, key: str) -> None:
        self.cfg[key] = "true" if sw.get_active() else "false"
        save_config(self.cfg)
        self._set_status("Einstellung gespeichert.")

    def _on_capture_shortcut(self, _btn: Gtk.Button) -> None:
        self.capturing_shortcut = True
        self.shortcut_btn.set_label("Drücke jetzt die gewünschte Tastenkombination (Esc = Abbruch)…")

    def _on_key_press(self, _win: Gtk.Window, event) -> bool:
        if not self.capturing_shortcut:
            if event.keyval == Gdk.KEY_Escape:
                self.destroy()
                return True
            return False

        if event.keyval == Gdk.KEY_Escape:
            self.capturing_shortcut = False
            self.shortcut_btn.set_label(f"Shortcut: {read_current_shortcut()} (Klicken zum Ändern)")
            return True

        res = key_event_to_kde_shortcut(event)
        if res:
            combo, qt_code = res
            self.capturing_shortcut = False
            write_shortcut(combo, qt_code if qt_code else None)
            self.shortcut_btn.set_label(f"Shortcut: {combo} (Klicken zum Ändern)")
            self._set_status(f"Shortcut auf '{combo}' gesetzt.")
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
            empty = Gtk.Label(label="Noch keine Farben aufgenommen.")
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
            self._set_status(f"In Zwischenablage kopiert: {formatted}")

    def _on_clear_history(self, _btn: Gtk.Button) -> None:
        path = history_path()
        if os.path.isfile(path):
            os.remove(path)
        self._populate_history()
        self._set_status("Farb-Historie geleert.")

    def _build_footer(self) -> Gtk.Box:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pick_btn = Gtk.Button(label="Farbe jetzt aufnehmen")
        pick_btn.connect("clicked", self._on_pick_now)
        close_btn = Gtk.Button(label="Schließen")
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
