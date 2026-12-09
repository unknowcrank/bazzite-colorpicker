use std::path::Path;

fn main() {
    println!("cargo:rerun-if-changed=build.rs");

    let candidates = [
        "/usr/lib64/libsystemd.so.0",
        "/lib64/libsystemd.so.0",
        "/usr/lib/x86_64-linux-gnu/libsystemd.so.0",
        "/usr/lib/libsystemd.so.0",
    ];

    for path in candidates {
        if Path::new(path).exists() {
            println!("cargo:rustc-link-arg={path}");
            return;
        }
    }

    // Fallback when -devel symlink libsystemd.so exists in standard linker paths
    println!("cargo:rustc-link-lib=systemd");
}
