def desktop_arguments(argv):
    """Pass operands literally after the desktop entry's end-of-options marker."""
    if argv[1:2] != ["--"]:
        return argv
    # GApplication can retain the separator when followed by a relative
    # dash-prefixed operand. Preserve its identity without parsing options.
    return [argv[0], *("./"+name if name.startswith("-") else name for name in argv[2:])]


if __name__ == "__main__":
    import sys
    from gallery import metrics
    metrics.emit("python")
    from gallery.app import Gallery
    metrics.emit("imports")
    raise SystemExit(Gallery().run_local(desktop_arguments(sys.argv)))
