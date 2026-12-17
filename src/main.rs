//! Sky Gallery starts the GTK process and constructs the restricted decoder.
//! An untrusted file is passed as read-only stdin, never as shell syntax.
mod sandbox;

use std::env;
use std::ffi::OsString;
use std::io;
use std::os::unix::process::CommandExt;
use std::path::PathBuf;
use std::process::{Command, ExitCode};

fn app_dir() -> io::Result<PathBuf> {
    let exe = env::current_exe()?;
    if let Some(root) = exe.parent().and_then(|p| p.parent()) {
        let installed = root.join("lib/sky-gallery");
        if installed.join("gallery/worker.py").is_file() {
            return Ok(installed);
        }
    }
    #[cfg(debug_assertions)]
    {
        let dev = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        if dev.join("gallery/worker.py").is_file() {
            return Ok(dev);
        }
    }
    Err(io::ErrorKind::NotFound.into())
}

fn command(args: Vec<OsString>) -> io::Result<Command> {
    let root = app_dir()?;
    if args.first().is_some_and(|arg| arg == "--worker") {
        return sandbox::decoder(&root, &args[1..]);
    }
    if !cfg!(feature = "desktop") {
        return Err(io::ErrorKind::Unsupported.into());
    }
    let mut cmd = Command::new("/usr/bin/python3");
    cmd.arg("-sB")
        .arg(root.join("launcher.py"))
        .args(args)
        .env("SKY_GALLERY_ENGINE", env::current_exe()?);
    if !cfg!(debug_assertions) {
        cmd.env_remove("PYTHONPATH").env_remove("PYTHONHOME");
    }
    Ok(cmd)
}

fn main() -> ExitCode {
    let args: Vec<_> = env::args_os().skip(1).collect();
    if args.as_slice() == ["--version"] {
        println!("Sky Gallery {}", env!("CARGO_PKG_VERSION"));
        return ExitCode::SUCCESS;
    }
    let err = match command(args) {
        Ok(mut cmd) => cmd.exec(),
        Err(err) => err,
    };
    eprintln!("Sky Gallery · SG-BOOT · {:?}", err.kind());
    ExitCode::FAILURE
}
