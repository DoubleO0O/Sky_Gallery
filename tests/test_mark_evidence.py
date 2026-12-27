"""Incomplete observations must not establish either synchronization or a peer limitation."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_marks import observations


class MarkEvidence(unittest.TestCase):
    def sample(self):
        return {
            "interface": dict(methods=["ShowFolders", "ShowItemProperties", "ShowItems"], same_login=True),
            "harbor-selected": dict(own=True, gallery=False, favorite_control=False),
            "before-gallery-tag": dict(harbor=False, own=False),
            "gallery-selected": dict(harbor=False, own=True),
            "harbor-check": dict(own=True, gallery=False, favorite_control=False),
            "harbor-cleared": dict(own=False, gallery=False, favorite_control=False),
            "gallery-check": dict(harbor=False, own=True),
            "local": dict(count=15, selected=True, revision=2, tag="GalleryBlue", color="#397acc"),
            "unstarred": dict(count=15, selected=False, revision=3, tag="GalleryBlue", color="#397acc"),
            "restored": dict(count=15, selected=True, revision=4, tag="GalleryBlue", color="#397acc"),
            "settled": dict(count=15, selected=True, revision=4, tag="GalleryBlue", color="#397acc"),
        }

    def test_separate_local_state_is_never_scored_as_a_pass(self):
        states = self.sample()
        self.assertEqual(observations(states), {"I2-10": "阻塞", "I2-11": "阻塞"})
        for key, bad in (("interface", dict(same_login=False)), ("interface", dict(methods=["SetFavorite"])),
                         ("harbor-check", dict(gallery=True)), ("harbor-cleared", dict(own=True)),
                         ("harbor-selected", dict(favorite_control=True)),
                         ("gallery-check", dict(own=False)), ("before-gallery-tag", dict(harbor=True)),
                         ("local", dict(tag="")), ("local", dict(count=0)), ("settled", dict(revision=5)),
                         ("unstarred", dict(selected=True)), ("restored", dict(selected=1))):
            copy_of = copy.deepcopy(states)
            copy_of[key].update(bad)
            with self.subTest(key=key), self.assertRaises(ValueError):
                observations(copy_of)
