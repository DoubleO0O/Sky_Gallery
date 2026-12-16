"""Coordinates shared by the renderer, protocol validator and isolated decoder."""
import math

MAX_SOURCE = 160_000_000
MAX_REGION = 12_000_000
OVERVIEW_EDGE = 2304
STRIDES = (1, 2, 4, 8, 16)


def validate_region(display, region):
    """Return exact output dimensions of a strided region, or reject the request."""
    w, h = display
    x, y, width, height, step = region
    if (not all(type(n) is int for n in (w, h, x, y, width, height, step))
            or min(w, h, width, height) < 1 or min(x, y) < 0 or max(w, h) > 65535
            or w*h > MAX_SOURCE or x+width > w or y+height > h or step not in STRIDES):
        raise ValueError("invalid region")
    result = (width+step-1)//step, (height+step-1)//step
    if result[0]*result[1] > MAX_REGION:
        raise ValueError("oversized region")
    return result


def raw_box(source, orientation, rect):
    """Map the displayed rectangle back to the original, before reading pixels."""
    w, h = source
    x, y, a, b = rect
    if orientation in (5, 6, 7, 8):
        x, y, a, b = y, x, b, a
    if orientation in (2, 3, 7, 8):
        x = w-x-a
    if orientation in (3, 4, 6, 7):
        y = h-y-b
    return x, y, a, b


def visible_region(source, overview, viewport, geometry):
    """Cover the viewport with a bounded block. Snap edges to reuse small pans."""
    w, h = source
    ox, oy, scale = geometry
    if min(viewport) <= 0 or scale <= max(overview[0]/w, overview[1]/h)*1.08:
        return None
    left, top = max(0, -ox/scale), max(0, -oy/scale)
    right, bottom = min(w, (viewport[0]-ox)/scale), min(h, (viewport[1]-oy)/scale)
    if right <= left or bottom <= top:
        return None
    x = max(0, (math.floor(left/128)-1)*128)
    y = max(0, (math.floor(top/128)-1)*128)
    width = min(w, (math.ceil(right/128)+1)*128)-x
    height = min(h, (math.ceil(bottom/128)+1)*128)-y
    for step in STRIDES:
        if step*scale < .5 and step < STRIDES[-1]:
            continue
        region = x, y, width, height, step
        if (width+step-1)//step * ((height+step-1)//step) <= MAX_REGION:
            validate_region(source, region)
            return region
    return None
