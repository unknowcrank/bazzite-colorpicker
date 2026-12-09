"""Shared configuration, history, and color formatting helpers for bazzite-colorpicker."""

import os

DEFAULT_CONFIG: dict[str, str] = {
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


def config_dir() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "bazzite-colorpicker")


def config_path() -> str:
    return os.path.join(config_dir(), "config.ini")


def history_path() -> str:
    return os.path.join(config_dir(), "history.txt")


def parse_bool(val: str) -> bool:
    return val.strip().lower() in ("1", "true", "yes", "on")


def load_config() -> dict[str, str]:
    cfg = dict(DEFAULT_CONFIG)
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


def format_color(r: int, g: int, b: int, fmt: str) -> str:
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
