use ckb_hash::blake2b_256;
use std::{env, fs};

pub fn main() {
    let crate_dir = env::current_dir().unwrap();
    let libckblua_path = crate_dir.join("lua/libckblua.so");
    println!("cargo:rerun-if-changed={}", libckblua_path.display());
    println!("cargo:rerun-if-env-changed=SPORE_LUA_ARTIFACT_DIR");
    let libckblua = std::fs::read(libckblua_path).expect("load libckblua.so");
    let code_hash = blake2b_256(&libckblua);
    let file = format!("pub const CKB_LUA_LIB_CODE_HASH: [u8; 32] = {code_hash:?};\n");
    fs::write(
        std::path::PathBuf::from(env::var("OUT_DIR").unwrap()).join("hash.rs"),
        file,
    )
    .unwrap();

    let repo_dir = crate_dir.join("../..");
    let build_path = match env::var_os("SPORE_LUA_ARTIFACT_DIR") {
        Some(dir) => repo_dir.join(dir),
        None => repo_dir.join("build").join(env::var("PROFILE").unwrap()),
    };
    fs::create_dir_all(&build_path).unwrap();
    fs::write(build_path.join("libckblua.so"), libckblua)
        .expect("stage libckblua.so");
}
