"""Frame order and normalized pan around the centre of a comparison view."""


def next_part(index, count, completed, plays, first=0):
    if not (0 <= index < count <= 1024 and 0 <= first < count and min(completed, plays) >= 0):
        raise ValueError("帧序号无效")
    if index + 1 < count:
        return index+1, completed
    if plays and completed+1 >= plays:
        return None
    return first, completed+1


def translated_transform(view, source, target):
    if view.zoom == 0:
        return 0., 0., 0.
    if source == target:
        return view.zoom, view.dx, view.dy
    return view.zoom, view.dx*target[0]/source[0], view.dy*target[1]/source[1]
