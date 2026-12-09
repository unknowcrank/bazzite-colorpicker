#!/usr/bin/env python3
"""Fullscreen Wayland overlay with live pixel loupe and hex preview for bazzite-colorpicker."""

import argparse
import math
import os
import subprocess
import sys
import tempfile


NAMED_COLORS = (
    ("Pure black", (0, 0, 0)),
    ("Charcoal", (36, 39, 46)),
    ("Dark slate", (47, 79, 79)),
    ("Slate gray", (112, 128, 144)),
    ("Cool gray", (148, 163, 184)),
    ("Silver", (192, 192, 192)),
    ("Light gray", (218, 222, 228)),
    ("Off white", (244, 245, 247)),
    ("Pure white", (255, 255, 255)),
    ("Crimson", (220, 20, 60)),
    ("Red", (239, 68, 68)),
    ("Scarlet", (255, 36, 0)),
    ("Rose", (244, 63, 94)),
    ("Coral", (255, 127, 80)),
    ("Salmon", (250, 128, 114)),
    ("Pink", (244, 114, 182)),
    ("Magenta", (217, 70, 239)),
    ("Burgundy", (128, 0, 32)),
    ("Maroon", (128, 0, 0)),
    ("Brown", (139, 69, 19)),
    ("Sienna", (160, 82, 45)),
    ("Terracotta", (204, 78, 92)),
    ("Orange", (249, 115, 22)),
    ("Tangerine", (255, 159, 67)),
    ("Amber", (245, 158, 11)),
    ("Gold", (250, 204, 21)),
    ("Yellow", (234, 179, 8)),
    ("Cream", (255, 253, 208)),
    ("Beige", (245, 245, 220)),
    ("Olive", (128, 128, 0)),
    ("Lime", (132, 204, 22)),
    ("Mint", (110, 231, 183)),
    ("Emerald", (16, 185, 129)),
    ("Green", (34, 197, 94)),
    ("Forest green", (34, 139, 34)),
    ("Sage", (156, 175, 136)),
    ("Teal", (20, 184, 166)),
    ("Turquoise", (64, 224, 208)),
    ("Cyan", (6, 182, 212)),
    ("Aqua", (0, 255, 255)),
    ("Sky blue", (168, 199, 210)),
    ("Light blue", (125, 211, 252)),
    ("Azure", (59, 130, 246)),
    ("Cobalt", (37, 99, 235)),
    ("Royal blue", (65, 105, 225)),
    ("Steel blue", (70, 130, 180)),
    ("Navy", (30, 58, 138)),
    ("Midnight blue", (25, 25, 112)),
    ("Indigo", (99, 102, 241)),
    ("Violet", (139, 92, 246)),
    ("Purple", (168, 85, 247)),
    ("Plum", (142, 69, 133)),
    ("Lavender", (196, 181, 253)),
)


def nearest_color_name(r: int, g: int, b: int) -> str:
    best_name = "Custom"
    best_dist = float("inf")
    for name, (nr, ng, nb) in NAMED_COLORS:
        dr = r - nr
        dg = g - ng
        db = b - nb
        # Weighted perceptual RGB distance
        dist = 2.0 * dr * dr + 4.0 * dg * dg + 3.0 * db * db
        if dist < best_dist:
            best_dist = dist
            best_name = name
    return best_name


def rgb_to_hsl(r: int, g: int, b: int) -> tuple[int, int, int]:
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(rf, gf, bf), min(rf, gf, bf)
    l = (mx + mn) / 2.0
    if abs(mx - mn) < 1e-9:
        return 0, 0, round(l * 100)
    d = mx - mn
    s = d / (2.0 - mx - mn) if l > 0.5 else d / (mx + mn)
    if abs(mx - rf) < 1e-9:
        h = (gf - bf) / d + (6.0 if gf < bf else 0.0)
    elif abs(mx - gf) < 1e-9:
        h = (bf - rf) / d + 2.0
    else:
        h = (rf - gf) / d + 4.0
    h /= 6.0
    return round(h * 360) % 360, round(s * 100), round(l * 100)


def wcag_best_contrast(r: int, g: int, b: int) -> str:
    def lin(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    luma = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    c_white = 1.05 / (luma + 0.05)
    c_black = (luma + 0.05) / 0.05
    if c_white >= c_black:
        return f"Text: Weiß ({c_white:.1f}:1)"
    return f"Text: Schwarz ({c_black:.1f}:1)"


def format_color_label(r: int, g: int, b: int, fmt: str) -> str:
    if fmt == "hex-lower":
        return f"#{r:02x}{g:02x}{b:02x}"
    if fmt == "hex-bare-upper":
        return f"{r:02X}{g:02X}{b:02X}"
    if fmt == "hex-bare-lower":
        return f"{r:02x}{g:02x}{b:02x}"
    if fmt == "rgb":
        return f"rgb({r}, {g}, {b})"
    if fmt == "hsl":
        h, s, l = rgb_to_hsl(r, g, b)
        return f"hsl({h}, {s}%, {l}%)"
    return f"#{r:02X}{g:02X}{b:02X}"


def draw_rounded_rect(ctx, x: float, y: float, w: float, h: float, radius: float) -> None:
    r = min(radius, w / 2.0, h / 2.0)
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
    ctx.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
    ctx.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3.0 * math.pi / 2.0)
    ctx.close_path()


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--format",
        default="hex-upper",
        choices=["hex-upper", "hex-lower", "hex-bare-upper", "hex-bare-lower", "rgb", "hsl"],
    )
    parser.add_argument("--loupe", type=int, default=0)
    parser.add_argument("--grid", type=int, default=9)
    parser.add_argument("--zoom", type=int, default=7)
    parser.add_argument("--show-name", type=int, default=0)
    parser.add_argument("--show-rgb", type=int, default=0)
    parser.add_argument("--show-contrast", type=int, default=0)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    if args.check:
        import gi

        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gdk, GdkPixbuf, Gtk, GtkLayerShell  # noqa: F401
        import cairo  # noqa: F401

        display = Gdk.Display.get_default()
        if display is None:
            print("NO_DISPLAY", file=sys.stderr)
            return 1
        print(f"OK monitors={display.get_n_monitors()}")
        return 0

    shm_dir = "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()
    fd, ppm_path = tempfile.mkstemp(prefix="bazzite-cp-", suffix=".ppm", dir=shm_dir)
    os.close(fd)

    # Start screen capture immediately so it runs in parallel with GTK/GI module imports.
    capture_proc = subprocess.Popen(
        ["spectacle", "-b", "-n", "-f", "-e", "-o", ppm_path],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        import gi

        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gdk, GdkPixbuf, Gtk, GtkLayerShell
        import cairo

        rc = capture_proc.wait()
        if rc != 0 or not os.path.exists(ppm_path) or os.path.getsize(ppm_path) == 0:
            return 2

        pixbuf = GdkPixbuf.Pixbuf.new_from_file(ppm_path)
    finally:
        if capture_proc.poll() is None:
            capture_proc.kill()
            capture_proc.wait()
        try:
            os.remove(ppm_path)
        except OSError:
            pass

    display = Gdk.Display.get_default()
    if display is None or display.get_n_monitors() == 0:
        return 2

    pb_w = pixbuf.get_width()
    pb_h = pixbuf.get_height()
    n_channels = pixbuf.get_n_channels()
    rowstride = pixbuf.get_rowstride()
    pixels = memoryview(pixbuf.get_pixels())

    monitors = []
    for i in range(display.get_n_monitors()):
        mon = display.get_monitor(i)
        geom = mon.get_geometry()
        monitors.append((mon, geom.x, geom.y, geom.width, geom.height))

    min_x = min(m[1] for m in monitors)
    min_y = min(m[2] for m in monitors)
    max_x = max(m[1] + m[3] for m in monitors)
    max_y = max(m[2] + m[4] for m in monitors)
    logical_w = max(1, max_x - min_x)
    logical_h = max(1, max_y - min_y)
    scale_x = pb_w / float(logical_w)
    scale_y = pb_h / float(logical_h)

    state = {
        "active_idx": -1,
        "cursor_x": 0.0,
        "cursor_y": 0.0,
        "picked": None,
        "cancelled": False,
        "open_settings": False,
    }
    areas = []

    def sample_pixel(mon_idx: int, lx: float, ly: float):
        _, gx, gy, _, _ = monitors[mon_idx]
        px = int(round((gx - min_x + lx) * scale_x))
        py = int(round((gy - min_y + ly) * scale_y))
        px = max(0, min(pb_w - 1, px))
        py = max(0, min(pb_h - 1, py))
        idx = py * rowstride + px * n_channels
        return px, py, pixels[idx], pixels[idx + 1], pixels[idx + 2]

    def finish_pick(mon_idx: int, lx: float, ly: float) -> None:
        _, _, r, g, b = sample_pixel(mon_idx, lx, ly)
        state["picked"] = (r, g, b)
        Gtk.main_quit()

    def on_draw(widget, ctx, mon_idx: int) -> bool:
        _, _, _, gw, gh = monitors[mon_idx]

        # Keep the overlay completely transparent; only draw the floating HUD near the cursor.
        ctx.save()
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.set_source_rgba(0.0, 0.0, 0.0, 0.0)
        ctx.paint()
        ctx.restore()

        if state["active_idx"] != mon_idx:
            return False

        cx = state["cursor_x"]
        cy = state["cursor_y"]
        px, py, r, g, b = sample_pixel(mon_idx, cx, cy)
        primary_text = format_color_label(r, g, b, args.format)

        sub_lines: list[tuple[str, tuple[float, float, float, float]]] = []
        if args.show_name:
            sub_lines.append((nearest_color_name(r, g, b), (0.64, 0.68, 0.74, 1.0)))
        if args.show_rgb:
            sub_lines.append((f"RGB({r}, {g}, {b})", (0.64, 0.68, 0.74, 1.0)))
        if args.show_contrast:
            sub_lines.append((wcag_best_contrast(r, g, b), (0.55, 0.82, 0.75, 1.0)))

        # Measure text dynamically so the dark card always fits cleanly without overflow.
        ctx.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(15.0)
        max_text_w = ctx.text_extents(primary_text).width

        ctx.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        ctx.set_font_size(11.5)
        for line_txt, _ in sub_lines:
            max_text_w = max(max_text_w, ctx.text_extents(line_txt).width)

        # Compact HUD dimensions
        pad = 5.0
        gap = 10.0
        right_pad = 14.0
        if args.loupe:
            loupe_cells = args.grid if args.grid in (5, 7, 9, 11, 13) else 9
            cell_px = max(4, min(16, args.zoom))
            box_size = float(loupe_cells * cell_px)
        else:
            box_size = 40.0

        text_h = 17.0 + len(sub_lines) * 14.0
        card_w = pad + box_size + gap + max(68.0, max_text_w) + right_pad
        card_h = max(pad + box_size + pad, pad + text_h + pad)

        # Position card bottom-right of cursor, flipping near monitor edges.
        offset = 18.0
        card_x = cx + offset
        card_y = cy + offset
        if card_x + card_w > gw - 8:
            card_x = cx - card_w - 14.0
        if card_y + card_h > gh - 8:
            card_y = cy - card_h - 14.0
        card_x = max(8.0, card_x)
        card_y = max(8.0, card_y)

        # Subtle tight drop shadow
        draw_rounded_rect(ctx, card_x + 0.5, card_y + 1.0, card_w, card_h, 9.0)
        ctx.set_source_rgba(0.0, 0.0, 0.0, 0.28)
        ctx.fill()

        # Background #202326 + thin 5% lighter border (#2B2E31)
        draw_rounded_rect(ctx, card_x, card_y, card_w, card_h, 9.0)
        ctx.set_source_rgb(0x20 / 255.0, 0x23 / 255.0, 0x26 / 255.0)
        ctx.fill()

        draw_rounded_rect(ctx, card_x + 0.5, card_y + 0.5, card_w - 1.0, card_h - 1.0, 9.0)
        ctx.set_source_rgb(0x2B / 255.0, 0x2E / 255.0, 0x31 / 255.0)
        ctx.set_line_width(0.75)
        ctx.stroke()

        lx0 = card_x + pad
        ly0 = card_y + (card_h - box_size) / 2.0

        if args.loupe:
            half = loupe_cells // 2
            ctx.save()
            draw_rounded_rect(ctx, lx0, ly0, box_size, box_size, 6.0)
            ctx.clip()
            ctx.set_antialias(cairo.ANTIALIAS_NONE)

            for dy in range(-half, half + 1):
                sy = max(0, min(pb_h - 1, py + dy))
                row_off = sy * rowstride
                for dx in range(-half, half + 1):
                    sx = max(0, min(pb_w - 1, px + dx))
                    sidx = row_off + sx * n_channels
                    rx = lx0 + (dx + half) * cell_px
                    ry = ly0 + (dy + half) * cell_px
                    ctx.rectangle(rx, ry, cell_px, cell_px)
                    ctx.set_source_rgb(
                        pixels[sidx] / 255.0,
                        pixels[sidx + 1] / 255.0,
                        pixels[sidx + 2] / 255.0,
                    )
                    ctx.fill()

            mid_x = lx0 + half * cell_px
            mid_y = ly0 + half * cell_px
            ctx.rectangle(mid_x + 0.5, mid_y + 0.5, cell_px - 1.0, cell_px - 1.0)
            ctx.set_source_rgb(0.0, 0.0, 0.0)
            ctx.stroke()
            ctx.rectangle(mid_x + 1.5, mid_y + 1.5, cell_px - 3.0, cell_px - 3.0)
            ctx.set_source_rgb(1.0, 1.0, 1.0)
            ctx.stroke()
            ctx.restore()
        else:
            # Clean rounded color swatch
            draw_rounded_rect(ctx, lx0, ly0, box_size, box_size, 6.0)
            ctx.set_source_rgb(r / 255.0, g / 255.0, b / 255.0)
            ctx.fill()

        # Thin inner border around swatch/loupe (5% lighter than #202326)
        draw_rounded_rect(ctx, lx0 + 0.5, ly0 + 0.5, box_size - 1.0, box_size - 1.0, 6.0)
        ctx.set_source_rgb(0x2B / 255.0, 0x2E / 255.0, 0x31 / 255.0)
        ctx.set_line_width(0.75)
        ctx.stroke()

        # Text column vertically centered inside the card
        tx = lx0 + box_size + gap
        block_top = card_y + (card_h - text_h) / 2.0

        ctx.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(15.0)
        ctx.set_source_rgb(0.95, 0.96, 0.98)
        ctx.move_to(tx, block_top + 13.5)
        ctx.show_text(primary_text)

        next_y = block_top + 29.5
        ctx.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        ctx.set_font_size(11.5)
        for line_txt, rgba_col in sub_lines:
            ctx.set_source_rgba(*rgba_col)
            ctx.move_to(tx, next_y)
            ctx.show_text(line_txt)
            next_y += 14.0

        return False

    def on_motion(_widget, event, mon_idx: int) -> bool:
        prev = state["active_idx"]
        state["active_idx"] = mon_idx
        state["cursor_x"] = event.x
        state["cursor_y"] = event.y
        if prev != -1 and prev != mon_idx:
            areas[prev].queue_draw()
        areas[mon_idx].queue_draw()
        return True

    def on_enter(_widget, event, mon_idx: int) -> bool:
        return on_motion(_widget, event, mon_idx)

    def on_button(_widget, event, mon_idx: int) -> bool:
        if event.button == 1:
            finish_pick(mon_idx, event.x, event.y)
            return True
        if event.button == 3:
            state["cancelled"] = True
            Gtk.main_quit()
            return True
        return False

    def on_key(_widget, event) -> bool:
        keyval = event.keyval
        if keyval == Gdk.KEY_Escape:
            state["cancelled"] = True
            Gtk.main_quit()
            return True
        if keyval in (Gdk.KEY_s, Gdk.KEY_S, Gdk.KEY_F1):
            state["open_settings"] = True
            Gtk.main_quit()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            if state["active_idx"] >= 0:
                finish_pick(state["active_idx"], state["cursor_x"], state["cursor_y"])
            else:
                state["cancelled"] = True
                Gtk.main_quit()
            return True

        # 1px precision nudge with arrow keys
        dx = dy = 0.0
        if keyval == Gdk.KEY_Left:
            dx = -1.0
        elif keyval == Gdk.KEY_Right:
            dx = 1.0
        elif keyval == Gdk.KEY_Up:
            dy = -1.0
        elif keyval == Gdk.KEY_Down:
            dy = 1.0

        if (dx != 0.0 or dy != 0.0) and state["active_idx"] >= 0:
            _, _, _, gw, gh = monitors[state["active_idx"]]
            state["cursor_x"] = max(0.0, min(gw - 1.0, state["cursor_x"] + dx))
            state["cursor_y"] = max(0.0, min(gh - 1.0, state["cursor_y"] + dy))
            areas[state["active_idx"]].queue_draw()
            return True
        return False

    crosshair = Gdk.Cursor.new_from_name(display, "crosshair")
    windows = []

    for idx, (mon, _, _, _, _) in enumerate(monitors):
        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        screen = win.get_screen()
        rgba = screen.get_rgba_visual()
        if rgba is not None:
            win.set_visual(rgba)
        win.set_app_paintable(True)
        win.set_decorated(False)

        GtkLayerShell.init_for_window(win)
        GtkLayerShell.set_namespace(win, "bazzite-colorpicker")
        GtkLayerShell.set_monitor(win, mon)
        GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_exclusive_zone(win, -1)
        GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        for edge in (
            GtkLayerShell.Edge.TOP,
            GtkLayerShell.Edge.BOTTOM,
            GtkLayerShell.Edge.LEFT,
            GtkLayerShell.Edge.RIGHT,
        ):
            GtkLayerShell.set_anchor(win, edge, True)

        area = Gtk.DrawingArea()
        area.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.BUTTON_PRESS_MASK
        )
        area.connect("draw", on_draw, idx)
        area.connect("motion-notify-event", on_motion, idx)
        area.connect("enter-notify-event", on_enter, idx)
        area.connect("button-press-event", on_button, idx)

        win.connect("key-press-event", on_key)
        win.connect("realize", lambda w: w.get_window().set_cursor(crosshair) if crosshair else None)
        win.add(area)
        areas.append(area)
        windows.append(win)

    for win in windows:
        win.show_all()

    Gtk.main()

    for win in windows:
        win.destroy()

    if state["open_settings"]:
        print("SETTINGS")
        return 0

    if state["picked"] is not None:
        r, g, b = state["picked"]
        print(f"PICK {r} {g} {b}")
        return 0

    print("CANCEL")
    return 0


if __name__ == "__main__":
    sys.exit(main())
