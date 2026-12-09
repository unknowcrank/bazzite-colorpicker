/// RGB color value with 8-bit channels.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Color {
    pub r: u8,
    pub g: u8,
    pub b: u8,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OutputFormat {
    HexUpper,
    HexLower,
    HexBareUpper,
    HexBareLower,
    RgbCss,
    HslCss,
}

impl Color {
    /// Decodes a packed 32-bit ARGB color returned by KWin's `QColor` D-Bus struct `(u)`.
    pub const fn from_kwin_argb(argb: u32) -> Self {
        Self {
            r: ((argb >> 16) & 0xFF) as u8,
            g: ((argb >> 8) & 0xFF) as u8,
            b: (argb & 0xFF) as u8,
        }
    }

    /// Converts normalized sRGB `[0.0, 1.0]` doubles from `org.freedesktop.portal.Screenshot.PickColor`.
    pub fn from_portal_rgb(r: f64, g: f64, b: f64) -> Self {
        Self {
            r: channel_to_u8(r),
            g: channel_to_u8(g),
            b: channel_to_u8(b),
        }
    }

    pub fn format(&self, fmt: OutputFormat) -> String {
        match fmt {
            OutputFormat::HexUpper => format!("#{:02X}{:02X}{:02X}", self.r, self.g, self.b),
            OutputFormat::HexLower => format!("#{:02x}{:02x}{:02x}", self.r, self.g, self.b),
            OutputFormat::HexBareUpper => format!("{:02X}{:02X}{:02X}", self.r, self.g, self.b),
            OutputFormat::HexBareLower => format!("{:02x}{:02x}{:02x}", self.r, self.g, self.b),
            OutputFormat::RgbCss => format!("rgb({}, {}, {})", self.r, self.g, self.b),
            OutputFormat::HslCss => {
                let (h, s, l) = self.to_hsl();
                format!("hsl({h}, {s}%, {l}%)")
            }
        }
    }

    /// Converts RGB8 to rounded `(hue_deg, saturation_pct, lightness_pct)`.
    pub fn to_hsl(&self) -> (u16, u8, u8) {
        let r = f64::from(self.r) / 255.0;
        let g = f64::from(self.g) / 255.0;
        let b = f64::from(self.b) / 255.0;
        let max = r.max(g).max(b);
        let min = r.min(g).min(b);
        let l = (max + min) / 2.0;

        if (max - min).abs() < 1e-9 {
            return (0, 0, (l * 100.0).round() as u8);
        }

        let d = max - min;
        let s = if l > 0.5 {
            d / (2.0 - max - min)
        } else {
            d / (max + min)
        };

        let mut h = if (max - r).abs() < 1e-9 {
            (g - b) / d + if g < b { 6.0 } else { 0.0 }
        } else if (max - g).abs() < 1e-9 {
            (b - r) / d + 2.0
        } else {
            (r - g) / d + 4.0
        };
        h /= 6.0;

        (
            ((h * 360.0).round() as u16) % 360,
            (s * 100.0).round() as u8,
            (l * 100.0).round() as u8,
        )
    }
}

fn channel_to_u8(val: f64) -> u8 {
    let clamped = if val.is_nan() { 0.0 } else { val.clamp(0.0, 1.0) };
    (clamped * 255.0).round() as u8
}

/// Generates a square RGB24 (`size x size x 3` bytes) swatch with a 2-pixel contrasting border
/// for `org.freedesktop.Notifications` `image-data` `(iiibiiay)`.
pub fn generate_swatch_rgb(color: Color, size: usize) -> Vec<u8> {
    let mut buf = vec![0u8; size * size * 3];

    // Perceived luminance (ITU-R BT.601) decides dark vs light 2px frame.
    let luma = 0.299 * f64::from(color.r) + 0.587 * f64::from(color.g) + 0.114 * f64::from(color.b);
    let border = if luma > 128.0 {
        Color { r: 40, g: 40, b: 40 }
    } else {
        Color {
            r: 220,
            g: 220,
            b: 220,
        }
    };

    let border_px = 2usize.min(size / 2);
    for y in 0..size {
        let is_y_border = y < border_px || y >= size - border_px;
        for x in 0..size {
            let px = if is_y_border || x < border_px || x >= size - border_px {
                border
            } else {
                color
            };
            let idx = (y * size + x) * 3;
            buf[idx] = px.r;
            buf[idx + 1] = px.g;
            buf[idx + 2] = px.b;
        }
    }

    buf
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn kwin_argb_unpacks_correctly() {
        assert_eq!(
            Color::from_kwin_argb(0xFF3A_86FF),
            Color {
                r: 0x3A,
                g: 0x86,
                b: 0xFF
            }
        );
        assert_eq!(Color::from_kwin_argb(0x0000_0000), Color { r: 0, g: 0, b: 0 });
        assert_eq!(
            Color::from_kwin_argb(0xFFFF_FFFF),
            Color {
                r: 255,
                g: 255,
                b: 255
            }
        );
    }

    #[test]
    fn portal_rgb_clamps_and_rounds() {
        assert_eq!(
            Color::from_portal_rgb(0.0, 0.5, 1.0),
            Color {
                r: 0,
                g: 128,
                b: 255
            }
        );
        assert_eq!(
            Color::from_portal_rgb(-0.2, f64::NAN, 1.5),
            Color { r: 0, g: 0, b: 255 }
        );
    }

    #[test]
    fn formatting_variants_match_spec() {
        let c = Color {
            r: 0x3A,
            g: 0x86,
            b: 0xFF,
        };
        assert_eq!(c.format(OutputFormat::HexUpper), "#3A86FF");
        assert_eq!(c.format(OutputFormat::HexLower), "#3a86ff");
        assert_eq!(c.format(OutputFormat::HexBareUpper), "3A86FF");
        assert_eq!(c.format(OutputFormat::HexBareLower), "3a86ff");
        assert_eq!(c.format(OutputFormat::RgbCss), "rgb(58, 134, 255)");
        assert_eq!(c.format(OutputFormat::HslCss), "hsl(217, 100%, 61%)");
    }

    #[test]
    fn swatch_has_expected_size_and_contrasting_border() {
        let white = Color {
            r: 255,
            g: 255,
            b: 255,
        };
        let buf_white = generate_swatch_rgb(white, 64);
        assert_eq!(buf_white.len(), 64 * 64 * 3);
        // Corner pixel (0,0) should be dark border (40, 40, 40)
        assert_eq!(&buf_white[0..3], &[40, 40, 40]);
        // Center pixel (32,32) should be pure white
        let center = (32 * 64 + 32) * 3;
        assert_eq!(&buf_white[center..center + 3], &[255, 255, 255]);

        let black = Color { r: 0, g: 0, b: 0 };
        let buf_black = generate_swatch_rgb(black, 64);
        // Corner pixel (0,0) should be light border (220, 220, 220)
        assert_eq!(&buf_black[0..3], &[220, 220, 220]);
        assert_eq!(&buf_black[center..center + 3], &[0, 0, 0]);
    }
}
