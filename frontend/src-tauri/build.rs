fn main() {
    // STOCKSMITH_EDITION=dev builds "StockSmith Dev": lib.rs reads it as cfg!(dev_edition). A
    // cached build must not survive a change of edition.
    println!("cargo:rerun-if-env-changed=STOCKSMITH_EDITION");
    println!("cargo:rustc-check-cfg=cfg(dev_edition)");
    if std::env::var("STOCKSMITH_EDITION").as_deref() == Ok("dev") {
        println!("cargo:rustc-cfg=dev_edition");
    }
    tauri_build::build()
}
