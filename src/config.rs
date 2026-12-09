use std::env;
use std::fs;
use std::path::PathBuf;

use crate::color::{Color, OutputFormat};

#[derive(Debug, Clone)]
pub struct AppConfig {
    pub format: OutputFormat,
    pub preview_enabled: bool,
    pub show_loupe: bool,
    pub loupe_grid: usize,
    pub loupe_zoom: usize,
    pub show_color_name: bool,
    pub show_rgb_hint: bool,
    pub show_contrast: bool,
    pub notify_enabled: bool,
    pub auto_copy: bool,
    pub history_max: usize,
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            format: OutputFormat::HexUpper,
            preview_enabled: true,
            show_loupe: false,
            loupe_grid: 9,
            loupe_zoom: 7,
            show_color_name: false,
            show_rgb_hint: false,
            show_contrast: false,
            notify_enabled: true,
            auto_copy: true,
            history_max: 10,
        }
    }
}

pub fn config_dir() -> Option<PathBuf> {
    if let Ok(xdg) = env::var("XDG_CONFIG_HOME") {
        if !xdg.is_empty() {
            return Some(PathBuf::from(xdg).join("bazzite-colorpicker"));
        }
    }
    env::var("HOME")
        .ok()
        .filter(|h| !h.is_empty())
        .map(|h| PathBuf::from(h).join(".config/bazzite-colorpicker"))
}

pub fn config_file_path() -> Option<PathBuf> {
    config_dir().map(|d| d.join("config.ini"))
}

pub fn history_file_path() -> Option<PathBuf> {
    config_dir().map(|d| d.join("history.txt"))
}

fn parse_bool(val: &str, default: bool) -> bool {
    match val.trim().to_ascii_lowercase().as_str() {
        "1" | "true" | "yes" | "on" => true,
        "0" | "false" | "no" | "off" => false,
        _ => default,
    }
}

pub fn parse_format(val: &str) -> Option<OutputFormat> {
    match val.trim().to_ascii_lowercase().as_str() {
        "hex-upper" => Some(OutputFormat::HexUpper),
        "hex-lower" => Some(OutputFormat::HexLower),
        "hex-bare-upper" => Some(OutputFormat::HexBareUpper),
        "hex-bare-lower" => Some(OutputFormat::HexBareLower),
        "rgb" => Some(OutputFormat::RgbCss),
        "hsl" => Some(OutputFormat::HslCss),
        _ => None,
    }
}

impl AppConfig {
    pub fn load() -> Self {
        let mut cfg = Self::default();
        let Some(path) = config_file_path() else {
            return cfg;
        };
        let Ok(content) = fs::read_to_string(path) else {
            return cfg;
        };

        for raw_line in content.lines() {
            let line = raw_line.trim();
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            let Some((key, val)) = line.split_once('=') else {
                continue;
            };
            let key = key.trim();
            let val = val.trim();
            match key {
                "FORMAT" => {
                    if let Some(fmt) = parse_format(val) {
                        cfg.format = fmt;
                    }
                }
                "PREVIEW_ENABLED" => cfg.preview_enabled = parse_bool(val, cfg.preview_enabled),
                "SHOW_LOUPE" => cfg.show_loupe = parse_bool(val, cfg.show_loupe),
                "LOUPE_GRID" => {
                    if let Ok(n) = val.parse::<usize>() {
                        if matches!(n, 5 | 7 | 9 | 11 | 13) {
                            cfg.loupe_grid = n;
                        }
                    }
                }
                "LOUPE_ZOOM" => {
                    if let Ok(n) = val.parse::<usize>() {
                        if (4..=16).contains(&n) {
                            cfg.loupe_zoom = n;
                        }
                    }
                }
                "SHOW_COLOR_NAME" => cfg.show_color_name = parse_bool(val, cfg.show_color_name),
                "SHOW_RGB_HINT" => cfg.show_rgb_hint = parse_bool(val, cfg.show_rgb_hint),
                "SHOW_CONTRAST" => cfg.show_contrast = parse_bool(val, cfg.show_contrast),
                "NOTIFY_ENABLED" => cfg.notify_enabled = parse_bool(val, cfg.notify_enabled),
                "AUTO_COPY" => cfg.auto_copy = parse_bool(val, cfg.auto_copy),
                "HISTORY_MAX" => {
                    if let Ok(n) = val.parse::<usize>() {
                        cfg.history_max = n.min(50);
                    }
                }
                _ => {}
            }
        }
        cfg
    }
}

/// Prepends `color` as `#RRGGBB` to the color history file, deduplicating and capping at `max_items`.
pub fn append_history(color: Color, max_items: usize) {
    if max_items == 0 {
        return;
    }
    let Some(path) = history_file_path() else {
        return;
    };
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }

    let entry = color.format(OutputFormat::HexUpper);
    let mut items = Vec::with_capacity(max_items);
    items.push(entry.clone());

    if let Ok(existing) = fs::read_to_string(&path) {
        for line in existing.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() || trimmed == entry {
                continue;
            }
            items.push(trimmed.to_owned());
            if items.len() >= max_items {
                break;
            }
        }
    }

    let mut out = items.join("\n");
    out.push('\n');
    let _ = fs::write(path, out);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_config_values_are_sane() {
        let cfg = AppConfig::default();
        assert_eq!(cfg.format, OutputFormat::HexUpper);
        assert!(cfg.preview_enabled);
        assert_eq!(cfg.loupe_grid, 9);
        assert_eq!(cfg.loupe_zoom, 7);
        assert!(cfg.notify_enabled);
        assert!(cfg.auto_copy);
        assert_eq!(cfg.history_max, 10);
    }

    #[test]
    fn parse_format_handles_all_variants() {
        assert_eq!(parse_format("hex-upper"), Some(OutputFormat::HexUpper));
        assert_eq!(parse_format("hex-lower"), Some(OutputFormat::HexLower));
        assert_eq!(
            parse_format("hex-bare-upper"),
            Some(OutputFormat::HexBareUpper)
        );
        assert_eq!(
            parse_format("hex-bare-lower"),
            Some(OutputFormat::HexBareLower)
        );
        assert_eq!(parse_format("rgb"), Some(OutputFormat::RgbCss));
        assert_eq!(parse_format("hsl"), Some(OutputFormat::HslCss));
        assert_eq!(parse_format("unknown"), None);
    }
}
