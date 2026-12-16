use std::ffi::OsString;
use std::io;
use std::path::Path;
use std::process::Command;

/// The caller validates the worker's bounded wire format too. Failure to
/// construct a namespace is terminal for this request, with no direct fallback.
pub(super) fn decoder(root: &Path, args: &[OsString]) -> io::Result<Command> {
    if args.len() != 1 || args[0].len() > 8192 {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let mut cmd = Command::new(if cfg!(debug_assertions) {
        "bwrap"
    } else {
        "/usr/bin/bwrap"
    });
    cmd.args([
        "--unshare-all",
        "--new-session",
        "--die-with-parent",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
        "--tmpfs",
        "/usr/local",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--symlink",
        "usr/bin",
        "/bin",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--size",
        "67108864",
        "--tmpfs",
        "/tmp",
        "--ro-bind-try",
        "/etc/fonts",
        "/etc/fonts",
        "--ro-bind-try",
        "/etc/ld.so.cache",
        "/etc/ld.so.cache",
        "--ro-bind",
    ])
    .arg(root.join("gallery/worker.py"))
    .arg("/worker.py");
    #[cfg(debug_assertions)]
    if let Some(dev) = std::env::var_os("SKY_GALLERY_DEV_LIBS") {
        let dev = Path::new(&dev);
        cmd.arg("--ro-bind").arg(dev).arg("/devlibs").args([
            "--setenv",
            "LD_LIBRARY_PATH",
            "/devlibs/lib/x86_64-linux-gnu",
        ]);
    }
    cmd.args([
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "PATH",
        "/usr/bin",
        "--setenv",
        "OMP_NUM_THREADS",
        "1",
        "--setenv",
        "MAGICK_THREAD_LIMIT",
        "1",
        "--setenv",
        "VIPS_CONCURRENCY",
        "1",
        "--chdir",
        "/tmp",
        "--",
        "/usr/bin/prlimit",
        "--as=1610612736",
        "--cpu=15",
        "--nofile=96",
        "--fsize=67108864",
        "--core=0",
        "--",
        "/usr/bin/python3",
        "-IB",
        "/worker.py",
    ])
    .args(args);
    Ok(cmd)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refuses_unbounded_or_missing_parameters() {
        for args in [
            vec![],
            vec!["x".repeat(8193).into()],
            vec!["a".into(), "b".into()],
        ] {
            assert!(decoder(Path::new("/app"), &args).is_err());
        }
    }

    #[test]
    fn data_cannot_add_mounts_or_change_the_entry_point() -> io::Result<()> {
        let cmd = decoder(Path::new("/app"), &["--bind / /".into()])?;
        let args: Vec<_> = cmd.get_args().collect();
        assert!(args.iter().any(|a| *a == "--unshare-all"));
        assert!(args.iter().any(|a| *a == "--clearenv"));
        assert!(!args.iter().any(|a| *a == "--bind"));
        assert_eq!(args[args.len() - 2], "/worker.py");
        Ok(())
    }
}
