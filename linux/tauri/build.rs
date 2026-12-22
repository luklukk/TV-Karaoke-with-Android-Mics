use std::{env, path::PathBuf, process::Command};

fn main() {
    for path in ["../receiver.cpp", "../panel.h", "../core.h", "../voices.h", "../../app/src/main/cpp/queue.h", "../../app/src/main/cpp/vocal.h", "../VERSION"] {
        println!("cargo:rerun-if-changed={path}");
    }
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    let flags = Command::new("pkg-config").args(["--cflags", "libpipewire-0.3", "libcrypto"])
        .output().expect("pkg-config");
    assert!(flags.status.success(), "PipeWire and OpenSSL development headers required");
    let object = out.join("receiver.o");
    assert!(Command::new("g++").args(["-std=c++20", "-fPIC", "-O2", "-Wall", "-pthread", "-DROOMMIC_EMBEDDED"])
        .args(String::from_utf8(flags.stdout).unwrap().split_whitespace())
        .args(["-c", "../receiver.cpp", "-o"]).arg(&object).status().unwrap().success());
    assert!(Command::new("ar").arg("rcs").arg(out.join("libreceiver.a")).arg(object)
        .status().unwrap().success());
    println!("cargo:rustc-link-search=native={}",out.display());
    println!("cargo:rustc-link-lib=static=receiver");
    for name in ["pipewire-0.3","crypto","stdc++"] {
        println!("cargo:rustc-link-lib={name}");
    }
    tauri_build::build();
}
