if __name__ == "__main__":
    import sys
    from gallery import metrics
    metrics.emit("python")
    from gallery.app import Gallery
    metrics.emit("imports")
    raise SystemExit(Gallery().run(sys.argv))
