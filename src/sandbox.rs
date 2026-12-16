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
    // Some PAM sessions grant ambient capabilities such as CAP_WAKE_ALARM.
    // A decoder never needs those. Drop them before entering bubblewrap.
    let mut cmd = Command::new("/usr/bin/setpriv");
    cmd.args([
        "--ambient-caps=-all",
        "--inh-caps=-all",
        "--no-new-privs",
        "--",
    ]);
    cmd.arg(if cfg!(debug_assertions) {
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
        "268435456",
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
    .arg(root.join("gallery"))
    .arg("/app");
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
        "--setenv",
        "OPENBLAS_NUM_THREADS",
        "1",
        "--chdir",
        "/tmp",
        "--",
        "/usr/bin/prlimit",
        "--as=1610612736",
        "--cpu=40",
        "--nofile=96",
        "--fsize=134217728",
        "--core=0",
        "--",
        "/usr/bin/python3",
        "-IB",
        "/app/worker.py",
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
        assert_eq!(cmd.get_program(), "/usr/bin/setpriv");
        assert_eq!(args[0], "--ambient-caps=-all");
        assert_eq!(args[1], "--inh-caps=-all");
        assert_eq!(args[2], "--no-new-privs");
        assert_eq!(args[3], "--");
        assert!(args[4].to_string_lossy().ends_with("bwrap"));
        assert!(args.iter().any(|a| *a == "--unshare-all"));
        assert!(args.iter().any(|a| *a == "--clearenv"));
        assert!(!args.iter().any(|a| *a == "--bind"));
        assert_eq!(args[args.len() - 2], "/app/worker.py");
        Ok(())
    }
}
