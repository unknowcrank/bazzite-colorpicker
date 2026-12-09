mod color;
mod config;
mod sdbus;

use std::env;
use std::ffi::{c_int, c_void};
use std::fs::{File, OpenOptions};
use std::io::{Error, Write};
use std::os::unix::io::AsRawFd;
use std::path::PathBuf;
use std::process::{Command, ExitCode, Stdio};
use std::time::{Duration, Instant};

use color::{generate_swatch_rgb, Color, OutputFormat};
use config::{append_history, AppConfig};
use sdbus::{Bus, BusError, MessageReader, SdBusError, SdBusMessage};

const LOCK_EX: c_int = 2;
const LOCK_NB: c_int = 4;

extern "C" {
    fn flock(fd: c_int, operation: c_int) -> c_int;
}

fn acquire_picker_lock() -> Option<File> {
    let lock_dir = env::var("XDG_RUNTIME_DIR")
        .ok()
        .filter(|s| !s.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(env::temp_dir);
    let lock_path = lock_dir.join("bazzite-colorpicker.lock");

    let file = OpenOptions::new()
        .create(true)
        .write(true)
        .open(lock_path)
        .ok()?;

    // SAFETY: `file.as_raw_fd()` is a valid open descriptor for `flock`.
    let rc = unsafe { flock(file.as_raw_fd(), LOCK_EX | LOCK_NB) };
    if rc == 0 {
        Some(file)
    } else {
        let err = Error::last_os_error();
        if err.raw_os_error() == Some(11) {
            None
        } else {
            Some(file)
        }
    }
}

const PICK_TIMEOUT: Duration = Duration::from_secs(120);
const SHORT_DBUS_TIMEOUT_USEC: u64 = 5_000_000;
const PORTAL_CALL_TIMEOUT_USEC: u64 = 25_000_000;
const PICK_TIMEOUT_USEC: u64 = 120_000_000;
const SWATCH_SIZE: usize = 64;

struct CliOptions {
    lower: bool,
    no_hash: bool,
    rgb: bool,
    hsl: bool,
    no_notify: bool,
    no_preview: bool,
    force_portal: bool,
    open_settings: bool,
    self_test: bool,
    show_help: bool,
    show_version: bool,
}

impl Default for CliOptions {
    fn default() -> Self {
        Self {
            lower: false,
            no_hash: false,
            rgb: false,
            hsl: false,
            no_notify: false,
            no_preview: false,
            force_portal: false,
            open_settings: false,
            self_test: false,
            show_help: false,
            show_version: false,
        }
    }
}

impl CliOptions {
    fn output_format(&self, cfg: &AppConfig) -> OutputFormat {
        if self.hsl {
            OutputFormat::HslCss
        } else if self.rgb {
            OutputFormat::RgbCss
        } else if self.no_hash {
            if self.lower {
                OutputFormat::HexBareLower
            } else {
                OutputFormat::HexBareUpper
            }
        } else if self.lower {
            OutputFormat::HexLower
        } else {
            cfg.format
        }
    }
}

enum PickOutcome {
    Picked(Color),
    Cancelled,
    OpenSettings,
}

enum PickError {
    BackendUnavailable,
    Fatal(String),
}

struct PortalWaitState {
    expected_path: String,
    done: bool,
    result: Option<Result<PickOutcome, String>>,
}

fn parse_args() -> Result<CliOptions, String> {
    let mut opts = CliOptions::default();

    for arg in env::args().skip(1) {
        match arg.as_str() {
            "-l" | "--lower" => opts.lower = true,
            "-n" | "--no-hash" => opts.no_hash = true,
            "--rgb" => opts.rgb = true,
            "--hsl" => opts.hsl = true,
            "-q" | "--no-notify" => opts.no_notify = true,
            "--no-preview" => opts.no_preview = true,
            "--portal" => opts.force_portal = true,
            "-s" | "--settings" => opts.open_settings = true,
            "--self-test" => opts.self_test = true,
            "-h" | "--help" => opts.show_help = true,
            "-V" | "--version" => opts.show_version = true,
            _ => return Err(format!("Unbekannte Option: {arg}")),
        }
    }

    Ok(opts)
}

fn print_help() {
    println!(
        "bazzite-colorpicker {} — Schneller Wayland-Farbwähler für Bazzite / KDE Plasma

VERWENDUNG:
    bazzite-colorpicker [OPTIONEN]

OPTIONEN:
    -l, --lower       Hex-Code in Kleinbuchstaben ausgeben (#rrggbb)
    -n, --no-hash     Führendes '#' weglassen (RRGGBB)
        --rgb         Als CSS rgb(r, g, b) formatieren
        --hsl         Als CSS hsl(h, s%, l%) formatieren
    -q, --no-notify   Keine Desktop-Benachrichtigung anzeigen
        --no-preview  Direkten KWin-Modus ohne Lupe/Hex-Vorschau nutzen
        --portal      XDG-Desktop-Portal statt Overlay/KWin erzwingen
    -s, --settings    Einstellungsmenü öffnen
        --self-test   Nicht-interaktiven D-Bus- und Clipboard-Systemcheck ausführen
    -h, --help        Diese Hilfe anzeigen
    -V, --version     Version anzeigen

STEUERUNG BEIM AUSWÄHLEN:
    Linksklick / Enter  Farbe aufnehmen und in Zwischenablage speichern
    Pfeiltasten         1px-Feinjustierung des Cursors
    S / F1              Einstellungsmenü öffnen
    Rechtsklick / Esc   Abbrechen (Zwischenablage bleibt unverändert)",
        env!("CARGO_PKG_VERSION")
    );
}

fn is_kwin_cancelled(err: &BusError) -> bool {
    let name_lc = err.dbus_name.to_ascii_lowercase();
    let msg_lc = err.message.to_ascii_lowercase();
    name_lc.contains("cancel")
        || msg_lc.contains("cancel")
        || msg_lc.contains("already in progress")
}

fn is_backend_unavailable(err: &BusError) -> bool {
    matches!(
        err.dbus_name.as_str(),
        "org.freedesktop.DBus.Error.ServiceUnknown"
            | "org.freedesktop.DBus.Error.NameHasNoOwner"
            | "org.freedesktop.DBus.Error.UnknownObject"
            | "org.freedesktop.DBus.Error.UnknownInterface"
            | "org.freedesktop.DBus.Error.UnknownMethod"
    )
}

fn pick_via_kwin(bus: &Bus) -> Result<PickOutcome, PickError> {
    let msg = bus
        .new_method_call(
            "org.kde.KWin",
            "/ColorPicker",
            "org.kde.kwin.ColorPicker",
            "pick",
        )
        .map_err(|e| PickError::Fatal(e.to_string()))?;

    let reply = match bus.call(&msg, PICK_TIMEOUT_USEC) {
        Ok(r) => r,
        Err(err) => {
            if is_kwin_cancelled(&err) {
                return Ok(PickOutcome::Cancelled);
            }
            if is_backend_unavailable(&err) {
                return Err(PickError::BackendUnavailable);
            }
            return Err(PickError::Fatal(format!("KWin ColorPicker fehlgeschlagen: {err}")));
        }
    };

    let reader = reply.reader();
    let argb = match reader
        .peek_type()
        .map_err(|e| PickError::Fatal(e.to_string()))?
    {
        Some(b'r') => {
            if !reader
                .enter_container(b'r', "u")
                .map_err(|e| PickError::Fatal(e.to_string()))?
            {
                return Err(PickError::Fatal(
                    "KWin-Antwort konnte nicht als Struct (u) geöffnet werden".into(),
                ));
            }
            let val = reader.read_u32().map_err(|e| PickError::Fatal(e.to_string()))?;
            reader
                .exit_container()
                .map_err(|e| PickError::Fatal(e.to_string()))?;
            val
        }
        Some(b'u') => reader.read_u32().map_err(|e| PickError::Fatal(e.to_string()))?,
        other => {
            return Err(PickError::Fatal(format!(
                "Unerwartete KWin-Rückgabesignatur: {other:?}"
            )));
        }
    };

    Ok(PickOutcome::Picked(Color::from_kwin_argb(argb)))
}

fn sanitize_bus_sender(unique_name: &str) -> String {
    unique_name
        .strip_prefix(':')
        .unwrap_or(unique_name)
        .replace('.', "_")
}

fn parse_portal_response(reader: &MessageReader<'_>) -> Result<PickOutcome, String> {
    let response_code = reader.read_u32().map_err(|e| e.to_string())?;
    if response_code != 0 {
        return Ok(PickOutcome::Cancelled);
    }

    if !reader
        .enter_container(b'a', "{sv}")
        .map_err(|e| e.to_string())?
    {
        return Err("Portal-Antwort enthält kein Ergebnis-Dict".into());
    }

    let mut picked: Option<Color> = None;
    while reader
        .enter_container(b'e', "sv")
        .map_err(|e| e.to_string())?
    {
        let key = reader.read_string().map_err(|e| e.to_string())?;
        if key == "color" {
            if !reader
                .enter_container(b'v', "(ddd)")
                .map_err(|e| e.to_string())?
            {
                return Err("Portal-Farbwert hat unerwarteten Variant-Typ".into());
            }
            if !reader
                .enter_container(b'r', "ddd")
                .map_err(|e| e.to_string())?
            {
                return Err("Portal-Farbwert hat unerwartete Struct-Signatur".into());
            }
            let r = reader.read_f64().map_err(|e| e.to_string())?;
            let g = reader.read_f64().map_err(|e| e.to_string())?;
            let b = reader.read_f64().map_err(|e| e.to_string())?;
            picked = Some(Color::from_portal_rgb(r, g, b));

            reader.exit_container().map_err(|e| e.to_string())?;
            reader.exit_container().map_err(|e| e.to_string())?;
            reader.exit_container().map_err(|e| e.to_string())?;
            break;
        } else {
            reader.skip("v").map_err(|e| e.to_string())?;
        }
        reader.exit_container().map_err(|e| e.to_string())?;
    }

    reader.exit_container().map_err(|e| e.to_string())?;
    picked
        .map(PickOutcome::Picked)
        .ok_or_else(|| "Portal-Antwort enthält keinen 'color'-Eintrag".to_string())
}

unsafe extern "C" fn on_portal_response(
    m: *mut SdBusMessage,
    userdata: *mut c_void,
    _ret_error: *mut SdBusError,
) -> c_int {
    if m.is_null() || userdata.is_null() {
        return 0;
    }

    // SAFETY: `userdata` points to `PortalWaitState` pinned on the stack of `pick_via_portal`.
    let state = unsafe { &mut *userdata.cast::<PortalWaitState>() };
    if state.done {
        return 0;
    }

    // SAFETY: `m` is a valid borrowed sd_bus_message for the duration of this callback.
    let reader = unsafe { MessageReader::from_borrowed(m) };
    if reader.path() != Some(state.expected_path.as_str()) {
        return 0;
    }

    state.result = Some(parse_portal_response(&reader));
    state.done = true;
    1
}

fn pick_via_portal(bus: &Bus) -> Result<PickOutcome, String> {
    let unique = bus.unique_name().map_err(|e| e.to_string())?;
    let sender = sanitize_bus_sender(&unique);
    let token = format!("bazzite_cp_{}", std::process::id());
    let expected_path = format!("/org/freedesktop/portal/desktop/request/{sender}/{token}");

    let mut state = PortalWaitState {
        expected_path,
        done: false,
        result: None,
    };

    let _slot = bus
        .match_signal(
            None,
            None,
            "org.freedesktop.portal.Request",
            "Response",
            on_portal_response,
            (&mut state as *mut PortalWaitState).cast::<c_void>(),
        )
        .map_err(|e| e.to_string())?;

    let mut msg = bus
        .new_method_call(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Screenshot",
            "PickColor",
        )
        .map_err(|e| e.to_string())?;

    msg.append_string("").map_err(|e| e.to_string())?;
    msg.open_container(b'a', "{sv}").map_err(|e| e.to_string())?;
    msg.open_container(b'e', "sv").map_err(|e| e.to_string())?;
    msg.append_string("handle_token").map_err(|e| e.to_string())?;
    msg.open_container(b'v', "s").map_err(|e| e.to_string())?;
    msg.append_string(&token).map_err(|e| e.to_string())?;
    msg.close_container().map_err(|e| e.to_string())?;
    msg.close_container().map_err(|e| e.to_string())?;
    msg.close_container().map_err(|e| e.to_string())?;

    let reply = bus
        .call(&msg, PORTAL_CALL_TIMEOUT_USEC)
        .map_err(|e| format!("XDG Portal PickColor fehlgeschlagen: {e}"))?;

    let handle_path = reply.reader().read_object_path().map_err(|e| e.to_string())?;
    if !handle_path.is_empty() {
        state.expected_path = handle_path;
    }

    let deadline = Instant::now() + PICK_TIMEOUT;
    while !state.done {
        while bus.process().map_err(|e| e.to_string())? {
            if state.done {
                break;
            }
        }
        if state.done {
            break;
        }

        let now = Instant::now();
        if now >= deadline {
            return Err("Zeitüberschreitung beim Warten auf Portal-Antwort".into());
        }
        let rem_usec = ((deadline - now).as_micros() as u64).min(500_000);
        bus.wait(rem_usec).map_err(|e| e.to_string())?;
    }

    state
        .result
        .unwrap_or_else(|| Err("Portal-Antwort wurde nicht empfangen".into()))
}

fn format_overlay_arg(fmt: OutputFormat) -> &'static str {
    match fmt {
        OutputFormat::HexUpper => "hex-upper",
        OutputFormat::HexLower => "hex-lower",
        OutputFormat::HexBareUpper => "hex-bare-upper",
        OutputFormat::HexBareLower => "hex-bare-lower",
        OutputFormat::RgbCss => "rgb",
        OutputFormat::HslCss => "hsl",
    }
}

fn find_support_script(filename: &str) -> Option<PathBuf> {
    if let Ok(home) = env::var("HOME") {
        let installed = PathBuf::from(home)
            .join(".local/share/bazzite-colorpicker")
            .join(filename);
        if installed.is_file() {
            return Some(installed);
        }
    }

    if let Ok(exe) = env::current_exe() {
        if let Some(dir) = exe.parent() {
            let sibling = dir.join(filename);
            if sibling.is_file() {
                return Some(sibling);
            }
            if let Some(repo_root) = dir.parent().and_then(|p| p.parent()) {
                let dev_script = repo_root.join(filename);
                if dev_script.is_file() {
                    return Some(dev_script);
                }
            }
        }
    }

    None
}

fn pick_via_overlay(fmt: OutputFormat, cfg: &AppConfig) -> Result<PickOutcome, PickError> {
    let script = find_support_script("overlay.py").ok_or(PickError::BackendUnavailable)?;
    let output = Command::new("python3")
        .arg(&script)
        .arg("--format")
        .arg(format_overlay_arg(fmt))
        .arg("--loupe")
        .arg(if cfg.show_loupe { "1" } else { "0" })
        .arg("--grid")
        .arg(cfg.loupe_grid.to_string())
        .arg("--zoom")
        .arg(cfg.loupe_zoom.to_string())
        .arg("--show-name")
        .arg(if cfg.show_color_name { "1" } else { "0" })
        .arg("--show-rgb")
        .arg(if cfg.show_rgb_hint { "1" } else { "0" })
        .arg("--show-contrast")
        .arg(if cfg.show_contrast { "1" } else { "0" })
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .output()
        .map_err(|_| PickError::BackendUnavailable)?;

    if !output.status.success() {
        return Err(PickError::BackendUnavailable);
    }

    let stdout = String::from_utf8_lossy(&output.stdout);
    let line = stdout.trim();
    if line.is_empty() || line == "CANCEL" {
        return Ok(PickOutcome::Cancelled);
    }
    if line == "SETTINGS" {
        return Ok(PickOutcome::OpenSettings);
    }

    if let Some(rest) = line.strip_prefix("PICK ") {
        let mut parts = rest.split_whitespace();
        if let (Some(rs), Some(gs), Some(bs), None) =
            (parts.next(), parts.next(), parts.next(), parts.next())
        {
            if let (Ok(r), Ok(g), Ok(b)) = (rs.parse::<u8>(), gs.parse::<u8>(), bs.parse::<u8>()) {
                return Ok(PickOutcome::Picked(Color { r, g, b }));
            }
        }
    }

    Err(PickError::Fatal(format!(
        "Unerwartete Ausgabe vom Vorschau-Overlay: {line}"
    )))
}

fn pick_color(bus: &Bus, opts: &CliOptions, cfg: &AppConfig) -> Result<PickOutcome, String> {
    if !opts.force_portal && !opts.no_preview && cfg.preview_enabled {
        match pick_via_overlay(opts.output_format(cfg), cfg) {
            Ok(outcome) => return Ok(outcome),
            Err(PickError::BackendUnavailable) => {}
            Err(PickError::Fatal(msg)) => return Err(msg),
        }
    }

    if !opts.force_portal {
        match pick_via_kwin(bus) {
            Ok(outcome) => return Ok(outcome),
            Err(PickError::BackendUnavailable) => {}
            Err(PickError::Fatal(msg)) => return Err(msg),
        }
    }
    pick_via_portal(bus)
}

fn open_settings_ui() -> ExitCode {
    let Some(script) = find_support_script("settings.py") else {
        eprintln!("Einstellungsmenü (settings.py) nicht gefunden.");
        return ExitCode::from(1);
    };

    match Command::new("python3").arg(&script).status() {
        Ok(status) if status.success() => ExitCode::SUCCESS,
        Ok(status) => {
            eprintln!("Einstellungsmenü beendet mit Status {status}");
            ExitCode::from(1)
        }
        Err(err) => {
            eprintln!("Konnte Einstellungsmenü nicht starten: {err}");
            ExitCode::from(1)
        }
    }
}

fn copy_via_wl_copy(text: &str) -> Result<(), String> {
    let mut child = Command::new("wl-copy")
        .args(["--type", "text/plain;charset=utf-8"])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| format!("wl-copy konnte nicht gestartet werden: {e}"))?;

    if let Some(mut stdin) = child.stdin.take() {
        stdin
            .write_all(text.as_bytes())
            .map_err(|e| format!("Schreiben an wl-copy fehlgeschlagen: {e}"))?;
    }

    let status = child
        .wait()
        .map_err(|e| format!("Warten auf wl-copy fehlgeschlagen: {e}"))?;
    if status.success() {
        Ok(())
    } else {
        Err(format!("wl-copy beendet mit Status {status}"))
    }
}

fn copy_via_klipper(bus: &Bus, text: &str) -> Result<(), String> {
    let mut msg = bus
        .new_method_call(
            "org.kde.klipper",
            "/klipper",
            "org.kde.klipper.klipper",
            "setClipboardContents",
        )
        .map_err(|e| e.to_string())?;
    msg.append_string(text).map_err(|e| e.to_string())?;
    bus.call(&msg, SHORT_DBUS_TIMEOUT_USEC)
        .map_err(|e| format!("Klipper D-Bus fehlgeschlagen: {e}"))?;
    Ok(())
}

fn copy_to_clipboard(bus: &Bus, text: &str) -> Result<(), String> {
    match copy_via_wl_copy(text) {
        Ok(()) => Ok(()),
        Err(wl_err) => copy_via_klipper(bus, text).map_err(|klipper_err| {
            format!("Zwischenablage fehlgeschlagen ({wl_err}; Fallback: {klipper_err})")
        }),
    }
}

fn send_notification(bus: &Bus, color: Color, formatted: &str) -> Result<(), BusError> {
    let swatch = generate_swatch_rgb(color, SWATCH_SIZE);
    let body = format!(
        "In die Zwischenablage kopiert · RGB({}, {}, {})",
        color.r, color.g, color.b
    );

    let mut msg = bus.new_method_call(
        "org.freedesktop.Notifications",
        "/org/freedesktop/Notifications",
        "org.freedesktop.Notifications",
        "Notify",
    )?;

    msg.append_string("Farbwähler")?;
    msg.append_u32(0)?;
    msg.append_string("")?;
    msg.append_string(formatted)?;
    msg.append_string(&body)?;

    // actions: as (empty)
    msg.open_container(b'a', "s")?;
    msg.close_container()?;

    // hints: a{sv}
    msg.open_container(b'a', "{sv}")?;

    msg.open_container(b'e', "sv")?;
    msg.append_string("transient")?;
    msg.open_container(b'v', "b")?;
    msg.append_bool(true)?;
    msg.close_container()?;
    msg.close_container()?;

    msg.open_container(b'e', "sv")?;
    msg.append_string("image-data")?;
    msg.open_container(b'v', "(iiibiiay)")?;
    msg.open_container(b'r', "iiibiiay")?;
    msg.append_i32(SWATCH_SIZE as i32)?;
    msg.append_i32(SWATCH_SIZE as i32)?;
    msg.append_i32((SWATCH_SIZE * 3) as i32)?;
    msg.append_bool(false)?;
    msg.append_i32(8)?;
    msg.append_i32(3)?;
    msg.append_byte_array(&swatch)?;
    msg.close_container()?;
    msg.close_container()?;
    msg.close_container()?;

    msg.close_container()?;

    // expire_timeout: i (2.5s)
    msg.append_i32(2500)?;

    let _ = bus.call(&msg, SHORT_DBUS_TIMEOUT_USEC)?;
    Ok(())
}

fn ping_dbus_service(bus: &Bus, destination: &str, path: &str) -> Result<u128, BusError> {
    let start = Instant::now();
    let msg = bus.new_method_call(destination, path, "org.freedesktop.DBus.Peer", "Ping")?;
    bus.call(&msg, SHORT_DBUS_TIMEOUT_USEC)?;
    Ok(start.elapsed().as_micros())
}

fn run_self_test() -> ExitCode {
    let total_start = Instant::now();
    let bus = match Bus::open_user() {
        Ok(b) => b,
        Err(err) => {
            eprintln!("[FAIL] Session D-Bus Verbindung fehlgeschlagen: {err}");
            return ExitCode::from(1);
        }
    };
    let bus_us = total_start.elapsed().as_micros();
    let unique = bus.unique_name().unwrap_or_else(|_| "unbekannt".into());
    println!("[OK]   Session D-Bus verbunden ({unique}) in {bus_us} µs");

    let kwin_ok = match ping_dbus_service(&bus, "org.kde.KWin", "/ColorPicker") {
        Ok(us) => {
            println!("[OK]   KWin ColorPicker erreichbar (org.kde.KWin /ColorPicker) in {us} µs");
            true
        }
        Err(err) => {
            println!("[WARN] KWin ColorPicker nicht erreichbar: {err}");
            false
        }
    };

    let portal_ok = match ping_dbus_service(
        &bus,
        "org.freedesktop.portal.Desktop",
        "/org/freedesktop/portal/desktop",
    ) {
        Ok(us) => {
            println!("[OK]   XDG Desktop Portal erreichbar in {us} µs");
            true
        }
        Err(err) => {
            println!("[WARN] XDG Desktop Portal nicht erreichbar: {err}");
            false
        }
    };

    let wl_copy_ok = Command::new("wl-copy")
        .arg("--version")
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .is_ok_and(|s| s.success());
    if wl_copy_ok {
        println!("[OK]   wl-copy (Wayland-Zwischenablage) verfügbar");
    } else {
        println!("[WARN] wl-copy nicht verfügbar");
    }

    let klipper_ok = match ping_dbus_service(&bus, "org.kde.klipper", "/klipper") {
        Ok(us) => {
            println!("[OK]   KDE Klipper D-Bus erreichbar in {us} µs");
            true
        }
        Err(err) => {
            println!("[WARN] KDE Klipper D-Bus nicht erreichbar: {err}");
            false
        }
    };

    let notify_ok = match ping_dbus_service(
        &bus,
        "org.freedesktop.Notifications",
        "/org/freedesktop/Notifications",
    ) {
        Ok(us) => {
            println!("[OK]   Desktop-Benachrichtigungen erreichbar in {us} µs");
            true
        }
        Err(err) => {
            println!("[WARN] Desktop-Benachrichtigungen nicht erreichbar: {err}");
            false
        }
    };

    let overlay_ok = match find_support_script("overlay.py") {
        Some(script) => {
            let check_ok = Command::new("python3")
                .arg(&script)
                .arg("--check")
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status()
                .is_ok_and(|s| s.success());
            let spectacle_ok = Command::new("spectacle")
                .arg("--version")
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status()
                .is_ok_and(|s| s.success());
            if check_ok && spectacle_ok {
                println!(
                    "[OK]   Live-Vorschau-Overlay bereit ({})",
                    script.display()
                );
                true
            } else {
                println!("[WARN] Live-Vorschau-Overlay unvollständig (GTK3/LayerShell/Spectacle)");
                false
            }
        }
        None => {
            println!("[WARN] overlay.py nicht gefunden (Fallback auf KWin-Direktmodus)");
            false
        }
    };

    println!(
        "[INFO] Gesamtprüfung abgeschlossen in {} µs (Overlay: {}, Notify: {})",
        total_start.elapsed().as_micros(),
        if overlay_ok { "aktiv" } else { "Fallback" },
        if notify_ok { "aktiv" } else { "inaktiv" }
    );

    if (kwin_ok || portal_ok) && (wl_copy_ok || klipper_ok) {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

fn main() -> ExitCode {
    let opts = match parse_args() {
        Ok(o) => o,
        Err(msg) => {
            eprintln!("Fehler: {msg}");
            eprintln!("Nutze --help für eine Übersicht aller Optionen.");
            return ExitCode::from(2);
        }
    };

    if opts.show_help {
        print_help();
        return ExitCode::SUCCESS;
    }

    if opts.show_version {
        println!("bazzite-colorpicker {}", env!("CARGO_PKG_VERSION"));
        return ExitCode::SUCCESS;
    }

    if opts.open_settings {
        return open_settings_ui();
    }

    if opts.self_test {
        return run_self_test();
    }

    let Some(_instance_lock) = acquire_picker_lock() else {
        // Another picker instance is already active; ignore duplicate shortcut press.
        return ExitCode::SUCCESS;
    };

    let cfg = AppConfig::load();

    let bus = match Bus::open_user() {
        Ok(b) => b,
        Err(err) => {
            eprintln!("Session D-Bus nicht erreichbar: {err}");
            return ExitCode::from(1);
        }
    };

    let color = match pick_color(&bus, &opts, &cfg) {
        Ok(PickOutcome::Picked(c)) => c,
        Ok(PickOutcome::Cancelled) => return ExitCode::SUCCESS,
        Ok(PickOutcome::OpenSettings) => return open_settings_ui(),
        Err(msg) => {
            eprintln!("{msg}");
            return ExitCode::from(1);
        }
    };

    let formatted = color.format(opts.output_format(&cfg));

    if cfg.auto_copy {
        if let Err(err) = copy_to_clipboard(&bus, &formatted) {
            eprintln!("{err}");
            return ExitCode::from(1);
        }
    }

    append_history(color, cfg.history_max);
    println!("{formatted}");

    if !opts.no_notify && cfg.notify_enabled {
        let _ = send_notification(&bus, color, &formatted);
    }

    ExitCode::SUCCESS
}
