use std::ffi::{c_char, c_int, c_void, CStr, CString};
use std::fmt;
use std::marker::PhantomData;
use std::ptr;

#[repr(C)]
pub struct SdBus {
    _private: [u8; 0],
}

#[repr(C)]
pub struct SdBusMessage {
    _private: [u8; 0],
}

#[repr(C)]
pub struct SdBusSlot {
    _private: [u8; 0],
}

#[repr(C)]
pub struct SdBusError {
    pub name: *const c_char,
    pub message: *const c_char,
    pub _need_free: c_int,
}

impl Default for SdBusError {
    fn default() -> Self {
        Self {
            name: ptr::null(),
            message: ptr::null(),
            _need_free: 0,
        }
    }
}

impl Drop for SdBusError {
    fn drop(&mut self) {
        // SAFETY: sd_bus_error_free is safe to call on zero-initialized or sd_bus-populated errors.
        unsafe { sd_bus_error_free(self) };
    }
}

impl SdBusError {
    pub fn is_set(&self) -> bool {
        !self.name.is_null()
    }

    pub fn name_str(&self) -> &str {
        if self.name.is_null() {
            return "";
        }
        // SAFETY: sd-bus guarantees non-null error names are NUL-terminated C strings.
        unsafe { CStr::from_ptr(self.name) }.to_str().unwrap_or("")
    }

    pub fn message_str(&self) -> &str {
        if self.message.is_null() {
            return "";
        }
        // SAFETY: sd-bus guarantees non-null error messages are NUL-terminated C strings.
        unsafe { CStr::from_ptr(self.message) }
            .to_str()
            .unwrap_or("")
    }
}

pub type SignalCallback =
    unsafe extern "C" fn(*mut SdBusMessage, *mut c_void, *mut SdBusError) -> c_int;

extern "C" {
    fn sd_bus_open_user(ret: *mut *mut SdBus) -> c_int;
    fn sd_bus_unref(bus: *mut SdBus) -> *mut SdBus;
    fn sd_bus_get_unique_name(bus: *mut SdBus, unique: *mut *const c_char) -> c_int;
    fn sd_bus_error_free(e: *mut SdBusError);

    fn sd_bus_message_new_method_call(
        bus: *mut SdBus,
        m: *mut *mut SdBusMessage,
        destination: *const c_char,
        path: *const c_char,
        interface: *const c_char,
        member: *const c_char,
    ) -> c_int;
    fn sd_bus_message_unref(m: *mut SdBusMessage) -> *mut SdBusMessage;
    fn sd_bus_call(
        bus: *mut SdBus,
        m: *mut SdBusMessage,
        usec: u64,
        ret_error: *mut SdBusError,
        reply: *mut *mut SdBusMessage,
    ) -> c_int;

    fn sd_bus_message_append_basic(
        m: *mut SdBusMessage,
        type_: c_char,
        p: *const c_void,
    ) -> c_int;
    fn sd_bus_message_append_array(
        m: *mut SdBusMessage,
        type_: c_char,
        ptr: *const c_void,
        size: usize,
    ) -> c_int;
    fn sd_bus_message_open_container(
        m: *mut SdBusMessage,
        type_: c_char,
        contents: *const c_char,
    ) -> c_int;
    fn sd_bus_message_close_container(m: *mut SdBusMessage) -> c_int;

    fn sd_bus_message_peek_type(
        m: *mut SdBusMessage,
        type_: *mut c_char,
        contents: *mut *const c_char,
    ) -> c_int;
    fn sd_bus_message_enter_container(
        m: *mut SdBusMessage,
        type_: c_char,
        contents: *const c_char,
    ) -> c_int;
    fn sd_bus_message_exit_container(m: *mut SdBusMessage) -> c_int;
    fn sd_bus_message_read_basic(m: *mut SdBusMessage, type_: c_char, p: *mut c_void) -> c_int;
    fn sd_bus_message_skip(m: *mut SdBusMessage, types: *const c_char) -> c_int;
    fn sd_bus_message_get_path(m: *mut SdBusMessage) -> *const c_char;

    fn sd_bus_match_signal(
        bus: *mut SdBus,
        ret: *mut *mut SdBusSlot,
        sender: *const c_char,
        path: *const c_char,
        interface: *const c_char,
        member: *const c_char,
        callback: Option<SignalCallback>,
        userdata: *mut c_void,
    ) -> c_int;
    fn sd_bus_slot_unref(slot: *mut SdBusSlot) -> *mut SdBusSlot;
    fn sd_bus_process(bus: *mut SdBus, ret: *mut *mut SdBusMessage) -> c_int;
    fn sd_bus_wait(bus: *mut SdBus, timeout_usec: u64) -> c_int;
}

/// Structured D-Bus error preserving remote error name and message when available.
#[derive(Debug, Clone)]
pub struct BusError {
    pub dbus_name: String,
    pub message: String,
}

impl BusError {
    fn from_rc(rc: c_int, context: &str) -> Self {
        let errno = if rc < 0 { -rc } else { 0 };
        Self {
            dbus_name: String::new(),
            message: format!("{context}: errno {errno}"),
        }
    }

    fn from_sd_error(rc: c_int, err: &SdBusError, context: &str) -> Self {
        if err.is_set() {
            Self {
                dbus_name: err.name_str().to_owned(),
                message: err.message_str().to_owned(),
            }
        } else {
            Self::from_rc(rc, context)
        }
    }
}

impl fmt::Display for BusError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.dbus_name.is_empty() {
            write!(f, "{}", self.message)
        } else if self.message.is_empty() {
            write!(f, "{}", self.dbus_name)
        } else {
            write!(f, "{}: {}", self.dbus_name, self.message)
        }
    }
}

pub type Result<T> = std::result::Result<T, BusError>;

fn check_rc(rc: c_int, context: &str) -> Result<c_int> {
    if rc < 0 {
        Err(BusError::from_rc(rc, context))
    } else {
        Ok(rc)
    }
}

fn to_cstring(s: &str, label: &str) -> Result<CString> {
    CString::new(s).map_err(|_| BusError {
        dbus_name: String::new(),
        message: format!("{label} contains interior NUL byte"),
    })
}

/// RAII handle to the user session D-Bus connection.
pub struct Bus {
    raw: *mut SdBus,
}

impl Drop for Bus {
    fn drop(&mut self) {
        if !self.raw.is_null() {
            // SAFETY: `self.raw` was allocated by `sd_bus_open_user` and is uniquely owned here.
            unsafe { sd_bus_unref(self.raw) };
            self.raw = ptr::null_mut();
        }
    }
}

impl Bus {
    /// Opens a connection to the user's session D-Bus.
    pub fn open_user() -> Result<Self> {
        let mut raw = ptr::null_mut();
        // SAFETY: `raw` is a valid out-pointer.
        let rc = unsafe { sd_bus_open_user(&mut raw) };
        check_rc(rc, "sd_bus_open_user")?;
        Ok(Self { raw })
    }

    /// Returns the bus connection's unique name (e.g. `:1.42`).
    pub fn unique_name(&self) -> Result<String> {
        let mut ptr = ptr::null();
        // SAFETY: `self.raw` is a valid bus handle and `ptr` is a valid out-pointer.
        let rc = unsafe { sd_bus_get_unique_name(self.raw, &mut ptr) };
        check_rc(rc, "sd_bus_get_unique_name")?;
        if ptr.is_null() {
            return Err(BusError::from_rc(-22, "sd_bus_get_unique_name returned null"));
        }
        // SAFETY: `ptr` is owned by `self.raw` and NUL-terminated.
        let name = unsafe { CStr::from_ptr(ptr) }
            .to_str()
            .unwrap_or_default()
            .to_owned();
        Ok(name)
    }

    /// Allocates a new D-Bus method call message.
    pub fn new_method_call(
        &self,
        destination: &str,
        path: &str,
        interface: &str,
        member: &str,
    ) -> Result<Message> {
        let dest_c = to_cstring(destination, "destination")?;
        let path_c = to_cstring(path, "path")?;
        let iface_c = to_cstring(interface, "interface")?;
        let member_c = to_cstring(member, "member")?;

        let mut msg = ptr::null_mut();
        // SAFETY: All CStrings live for the duration of the FFI call.
        let rc = unsafe {
            sd_bus_message_new_method_call(
                self.raw,
                &mut msg,
                dest_c.as_ptr(),
                path_c.as_ptr(),
                iface_c.as_ptr(),
                member_c.as_ptr(),
            )
        };
        check_rc(rc, "sd_bus_message_new_method_call")?;
        Ok(Message { raw: msg })
    }

    /// Synchronously invokes a method call and returns the reply message.
    /// `timeout_usec == 0` uses libsystemd's default timeout (~25s).
    pub fn call(&self, msg: &Message, timeout_usec: u64) -> Result<Message> {
        let mut err = SdBusError::default();
        let mut reply = ptr::null_mut();
        // SAFETY: `self.raw` and `msg.raw` are valid handles; `err` and `reply` are valid out-pointers.
        let rc = unsafe { sd_bus_call(self.raw, msg.raw, timeout_usec, &mut err, &mut reply) };
        if rc < 0 {
            return Err(BusError::from_sd_error(rc, &err, "sd_bus_call"));
        }
        Ok(Message { raw: reply })
    }

    /// Subscribes to a D-Bus signal; unregisters automatically when the returned `Slot` drops.
    pub fn match_signal(
        &self,
        sender: Option<&str>,
        path: Option<&str>,
        interface: &str,
        member: &str,
        callback: SignalCallback,
        userdata: *mut c_void,
    ) -> Result<Slot> {
        let sender_c = sender.map(|s| to_cstring(s, "sender")).transpose()?;
        let path_c = path.map(|s| to_cstring(s, "path")).transpose()?;
        let iface_c = to_cstring(interface, "interface")?;
        let member_c = to_cstring(member, "member")?;

        let mut slot = ptr::null_mut();
        // SAFETY: CStrings remain valid during registration; `userdata` lifetime is managed by caller.
        let rc = unsafe {
            sd_bus_match_signal(
                self.raw,
                &mut slot,
                sender_c.as_ref().map_or(ptr::null(), |c| c.as_ptr()),
                path_c.as_ref().map_or(ptr::null(), |c| c.as_ptr()),
                iface_c.as_ptr(),
                member_c.as_ptr(),
                Some(callback),
                userdata,
            )
        };
        check_rc(rc, "sd_bus_match_signal")?;
        Ok(Slot { raw: slot })
    }

    /// Processes pending bus events. Returns `true` if work was processed and more may be queued.
    pub fn process(&self) -> Result<bool> {
        // SAFETY: `self.raw` is valid; null reply ignores unhandled messages.
        let rc = unsafe { sd_bus_process(self.raw, ptr::null_mut()) };
        Ok(check_rc(rc, "sd_bus_process")? > 0)
    }

    /// Waits for bus I/O up to `timeout_usec` microseconds.
    pub fn wait(&self, timeout_usec: u64) -> Result<()> {
        // SAFETY: `self.raw` is valid.
        let rc = unsafe { sd_bus_wait(self.raw, timeout_usec) };
        check_rc(rc, "sd_bus_wait")?;
        Ok(())
    }
}

/// RAII handle to a signal match slot.
pub struct Slot {
    raw: *mut SdBusSlot,
}

impl Drop for Slot {
    fn drop(&mut self) {
        if !self.raw.is_null() {
            // SAFETY: `self.raw` was created by `sd_bus_match_signal`.
            unsafe { sd_bus_slot_unref(self.raw) };
            self.raw = ptr::null_mut();
        }
    }
}

/// RAII handle to an owned D-Bus message.
pub struct Message {
    raw: *mut SdBusMessage,
}

impl Drop for Message {
    fn drop(&mut self) {
        if !self.raw.is_null() {
            // SAFETY: `self.raw` is uniquely owned by this `Message`.
            unsafe { sd_bus_message_unref(self.raw) };
            self.raw = ptr::null_mut();
        }
    }
}

impl Message {
    pub fn reader(&self) -> MessageReader<'_> {
        MessageReader {
            raw: self.raw,
            _marker: PhantomData,
        }
    }

    pub fn append_string(&mut self, value: &str) -> Result<()> {
        let cstr = to_cstring(value, "string arg")?;
        // SAFETY: For D-Bus 's', `sd_bus_message_append_basic` expects `const char*` directly.
        let rc = unsafe {
            sd_bus_message_append_basic(self.raw, b's' as c_char, cstr.as_ptr().cast::<c_void>())
        };
        check_rc(rc, "append string")?;
        Ok(())
    }

    pub fn append_u32(&mut self, value: u32) -> Result<()> {
        // SAFETY: `value` is a valid 32-bit unsigned integer.
        let rc = unsafe {
            sd_bus_message_append_basic(
                self.raw,
                b'u' as c_char,
                (&value as *const u32).cast::<c_void>(),
            )
        };
        check_rc(rc, "append u32")?;
        Ok(())
    }

    pub fn append_i32(&mut self, value: i32) -> Result<()> {
        // SAFETY: `value` is a valid 32-bit signed integer.
        let rc = unsafe {
            sd_bus_message_append_basic(
                self.raw,
                b'i' as c_char,
                (&value as *const i32).cast::<c_void>(),
            )
        };
        check_rc(rc, "append i32")?;
        Ok(())
    }

    pub fn append_bool(&mut self, value: bool) -> Result<()> {
        // CRITICAL: D-Bus 'b' in sd-bus is a 4-byte `c_int` (0 or 1), NOT a 1-byte Rust `bool`.
        let int_val: c_int = if value { 1 } else { 0 };
        // SAFETY: `int_val` is a 4-byte `c_int`.
        let rc = unsafe {
            sd_bus_message_append_basic(
                self.raw,
                b'b' as c_char,
                (&int_val as *const c_int).cast::<c_void>(),
            )
        };
        check_rc(rc, "append bool")?;
        Ok(())
    }

    pub fn append_byte_array(&mut self, bytes: &[u8]) -> Result<()> {
        // SAFETY: `bytes.as_ptr()` is valid for `bytes.len()` bytes.
        let rc = unsafe {
            sd_bus_message_append_array(
                self.raw,
                b'y' as c_char,
                bytes.as_ptr().cast::<c_void>(),
                bytes.len(),
            )
        };
        check_rc(rc, "append byte array")?;
        Ok(())
    }

    pub fn open_container(&mut self, container_type: u8, contents: &str) -> Result<()> {
        let contents_c = to_cstring(contents, "container contents")?;
        // SAFETY: `self.raw` is valid and `contents_c` is NUL-terminated.
        let rc = unsafe {
            sd_bus_message_open_container(
                self.raw,
                container_type as c_char,
                contents_c.as_ptr(),
            )
        };
        check_rc(rc, "open_container")?;
        Ok(())
    }

    pub fn close_container(&mut self) -> Result<()> {
        // SAFETY: Caller pairs every `open_container` with `close_container`.
        let rc = unsafe { sd_bus_message_close_container(self.raw) };
        check_rc(rc, "close_container")?;
        Ok(())
    }
}

/// Non-owning cursor over a D-Bus message (safe to use inside signal callbacks).
pub struct MessageReader<'a> {
    raw: *mut SdBusMessage,
    _marker: PhantomData<&'a SdBusMessage>,
}

impl<'a> MessageReader<'a> {
    /// Wraps a borrowed message pointer provided by an `sd-bus` callback.
    ///
    /// # Safety
    /// `raw` must be a valid non-null `*mut SdBusMessage` alive for `'a`.
    pub unsafe fn from_borrowed(raw: *mut SdBusMessage) -> Self {
        Self {
            raw,
            _marker: PhantomData,
        }
    }

    pub fn path(&self) -> Option<&str> {
        // SAFETY: `self.raw` is valid for `'a`.
        let ptr = unsafe { sd_bus_message_get_path(self.raw) };
        if ptr.is_null() {
            return None;
        }
        // SAFETY: sd-bus returns a NUL-terminated path tied to the message lifetime.
        unsafe { CStr::from_ptr(ptr) }.to_str().ok()
    }

    pub fn peek_type(&self) -> Result<Option<u8>> {
        let mut kind: c_char = 0;
        // SAFETY: `self.raw` is valid; `contents` out-pointer may be null.
        let rc = unsafe { sd_bus_message_peek_type(self.raw, &mut kind, ptr::null_mut()) };
        if rc == 0 {
            Ok(None)
        } else {
            check_rc(rc, "peek_type")?;
            Ok(Some(kind as u8))
        }
    }

    pub fn enter_container(&self, container_type: u8, contents: &str) -> Result<bool> {
        let contents_c = to_cstring(contents, "container contents")?;
        // SAFETY: `self.raw` is valid and `contents_c` is NUL-terminated.
        let rc = unsafe {
            sd_bus_message_enter_container(
                self.raw,
                container_type as c_char,
                contents_c.as_ptr(),
            )
        };
        if rc == 0 {
            Ok(false)
        } else {
            check_rc(rc, "enter_container")?;
            Ok(true)
        }
    }

    pub fn exit_container(&self) -> Result<()> {
        // SAFETY: Caller pairs `enter_container` returning `true` with `exit_container`.
        let rc = unsafe { sd_bus_message_exit_container(self.raw) };
        check_rc(rc, "exit_container")?;
        Ok(())
    }

    pub fn skip(&self, signature: &str) -> Result<()> {
        let sig_c = to_cstring(signature, "skip signature")?;
        // SAFETY: `self.raw` is valid and `sig_c` is NUL-terminated.
        let rc = unsafe { sd_bus_message_skip(self.raw, sig_c.as_ptr()) };
        check_rc(rc, "skip")?;
        Ok(())
    }

    pub fn read_u32(&self) -> Result<u32> {
        let mut val: u32 = 0;
        // SAFETY: `val` is a 4-byte `u32`.
        let rc = unsafe {
            sd_bus_message_read_basic(
                self.raw,
                b'u' as c_char,
                (&mut val as *mut u32).cast::<c_void>(),
            )
        };
        check_rc(rc, "read_u32")?;
        Ok(val)
    }

    pub fn read_f64(&self) -> Result<f64> {
        let mut val: f64 = 0.0;
        // SAFETY: `val` is an 8-byte `f64`.
        let rc = unsafe {
            sd_bus_message_read_basic(
                self.raw,
                b'd' as c_char,
                (&mut val as *mut f64).cast::<c_void>(),
            )
        };
        check_rc(rc, "read_f64")?;
        Ok(val)
    }

    pub fn read_string_like(&self, type_byte: u8) -> Result<String> {
        let mut ptr: *const c_char = ptr::null();
        // SAFETY: For 's'/'o', `sd_bus_message_read_basic` writes a `*const c_char` into `ptr`.
        let rc = unsafe {
            sd_bus_message_read_basic(
                self.raw,
                type_byte as c_char,
                (&mut ptr as *mut *const c_char).cast::<c_void>(),
            )
        };
        check_rc(rc, "read_string")?;
        if ptr.is_null() {
            return Ok(String::new());
        }
        // SAFETY: Pointer is NUL-terminated and valid for the lifetime of the message.
        let s = unsafe { CStr::from_ptr(ptr) }
            .to_str()
            .unwrap_or_default()
            .to_owned();
        Ok(s)
    }

    pub fn read_string(&self) -> Result<String> {
        self.read_string_like(b's')
    }

    pub fn read_object_path(&self) -> Result<String> {
        self.read_string_like(b'o')
    }
}
