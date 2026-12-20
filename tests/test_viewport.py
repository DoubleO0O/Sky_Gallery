"""Geometry regressions without creating a window or requiring a display server."""
from pathlib import Path
from types import SimpleNamespace
import unittest

from gallery.canvas import Canvas
from gallery.model import View


class Surface:
    scale = Canvas.scale
    geometry = Canvas.geometry
    magnify = Canvas.magnify
    set_zoom = Canvas.set_zoom
    move_drag = Canvas.move_drag
    edit_drag = False
    pan = (0, 0)

    def __init__(self):
        self.parent = SimpleNamespace(view=View([Path("image.png")], zoom=1.2, dx=19, dy=15.6))
        self.frame = object()
        self.pointer = self.temporary = None

    def logical_size(self):
        return 960, 640

    def get_width(self):
        return 568

    def get_height(self):
        return 468

    def changed(self):
        pass

    def at(self, x, y):
        ox, oy, k = self.geometry()
        return (x-ox)/k, (y-oy)/k


class PointerTests(unittest.TestCase):
    def test_middle_press_uses_event_coordinates_even_after_a_leave(self):
        surface = Surface()
        view = surface.parent.view
        start = (view.zoom, view.dx, view.dy)
        point = (189, 156)
        before = surface.at(*point)
        for cached in (None, (200, 210)):
            surface.pointer = cached
            Canvas.middle_pressed(surface, None, 1, *point)
            self.assertAlmostEqual(view.zoom, 2.4)
            for a, b in zip(surface.at(*point), before):
                self.assertAlmostEqual(a, b)
            surface.magnify(False)
            self.assertEqual((view.zoom, view.dx, view.dy), start)

    def test_first_pan_locks_the_visible_fit_scale_for_the_other_pane(self):
        from gallery.sequence import translated_transform
        surface = Surface()
        view = surface.parent.view
        view.fit()
        surface.move_drag(None, 0, 0)
        self.assertEqual(view.zoom, 0)
        visible = surface.scale()
        surface.move_drag(None, 49, 29)
        self.assertEqual((view.zoom, view.dx, view.dy), (visible, 49, 29))
        self.assertEqual(translated_transform(view, (960, 640), (960, 640)), (visible, 49, 29))
        self.assertEqual(translated_transform(view, (960, 640), (1920, 1920)), (visible, 98, 87))

    def test_same_size_transform_avoids_repeated_rounding(self):
        from gallery.sequence import translated_transform
        view = View([Path("right.png")], zoom=1.44, dx=70.5000061035156, dy=72.32000000000005)
        self.assertEqual(translated_transform(view, (960, 640), (960, 640)), (view.zoom, view.dx, view.dy))

    def test_held_space_uses_hover_point_and_restores_fit(self):
        surface = Surface()
        view = surface.parent.view
        view.fit()
        surface.pointer = (50, 60)
        before = surface.at(*surface.pointer)
        surface.magnify(True)
        surface.magnify(True)
        self.assertAlmostEqual(view.zoom, 2*568/960)
        for a, b in zip(surface.at(*surface.pointer), before):
            self.assertAlmostEqual(a, b)
        surface.magnify(False)
        self.assertEqual((view.zoom, view.dx, view.dy), (0, 0, 0))