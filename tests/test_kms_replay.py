"""Reconcile KMS requests with the user's choice, visible card and offline state."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from kms_replay import check_login, confirmation, frames, restored


def render(number, index, start, valid=True):
    req = dict(event="request", ns=start, number=number, index=index, count=2)
    ready = dict(event="loaded", ns=start+1, number=number, valid=valid, hit=False)
    paint = dict(event="paint", ns=start+2, number=number, index=index, count=2, hit=False,
                 part=0, preview=False, edited=False, width=720, height=480)
    return [req, ready, paint] if valid else [req, ready]


class KmsReplay(unittest.TestCase):
    def test_saved_photos_stay_hidden_until_dispatch_and_offline_remains_empty(self):
        labels = ["02-harbor", "03-empty", "restore-session", "04-consent", "tab", "accept", "05-resumed",
                  "continued", "06-offline", "07-next", "08-retained", "09-user-stack", "10-user-visible",
                  "manual-placement", "logout"]
        second = 10**9
        events = [dict(event=label, ns=(i+1)*second) for i, label in enumerate(labels)]
        for i in (2, 4, 5):
            events[i].update(event="key", action=labels[i], sent=events[i]["ns"]-100_000_000)
        events[7].update(windows=2, tabs=3, active=[6, 11])
        events[13].update(visible=6, other=11)
        for i, action in ((10, "next-tab"), (9, "next"), (8, "next-tab")):
            events.insert(i, dict(event="key", action=action, sent=i*second+20, ns=i*second+60))
        a, b = render(1, 0, 6*second), render(1, 1, 6*second+1)
        trace = [a[0], b[0], dict(event="session_restored", ns=6*second+2)]
        trace += [r | dict(ns=6*second+t) for t, r in enumerate(a[1:]+b[1:], 3)]
        trace += render(2, 0, 8*second+30, False)+render(3, 1, 9*second+30)+render(4, 0, 10*second+30)
        pixels = {name: [[25, 25, 25]]*4 for name in ("03-empty", "04-consent", "06-offline")}
        pixels["06-offline"][2] = [170, 55, 60]  # Another restored window is allowed here.

        def verify(ev=events, timeline=trace, screens=pixels):
            check_login(ev, timeline, None, screens, [dict(rgb=[170, 55, 60])], usb=True, require_sent=False)

        verify()
        for position in (8, 10, 12):
            for bad in ({"action": "next-card"}, {"sent": events[position]["sent"]+11}):
                changed = deepcopy(events)
                changed[position].update(bad)
                with self.subTest(position=position, bad=bad), self.assertRaises(ValueError):
                    verify(ev=changed)
            with self.subTest(missing=position), self.assertRaises(ValueError):
                verify(ev=events[:position]+events[position+1:])
        for name, slot in (("03-empty", 1), ("03-empty", 2), ("04-consent", 2), ("06-offline", 1)):
            changed = deepcopy(pixels)
            changed[name][slot] = [168, 56, 60]
            with self.subTest(scene=name, slot=slot), self.assertRaises(ValueError):
                verify(screens=changed)
        for change in (dict(active=[11, 6]), dict(tabs=2)):
            with self.assertRaises(ValueError):
                verify(ev=events[:7]+[events[7] | change]+events[8:])
        with self.assertRaises(ValueError):
            verify(timeline=[dict(event="prefetch", ns=5*second+1)]+trace)
        missing = deepcopy(events)
        del missing[5]["sent"]
        with self.assertRaises(ValueError):
            verify(ev=missing)

    def test_first_login_requires_the_action_that_requested_each_visible_frame(self):
        labels = ("02-harbor launched 03-visible next 04-next previous 05-previous 06-located launched "
                  "07-reopened next 08-reopened-next rebound 08-tab next-tab 08-back 09-added 10-stack "
                  "11-exposed previous 12-received 13-returned next 14-front 15-retained cards "
                  "save-session 16-consent tab accept opted-in logout").split()
        second = 10**9
        events = [dict(event=label, ns=(i+1)*second) for i, label in enumerate(labels)]
        events[1].update(generation=1, index=0)
        events[8].update(generation=2, index=6)
        events[25].update(first=6, other=11, selected=6)
        moves = (3, 5, 10, 14, 19, 22)
        for i in (*moves, 26, 28, 29):
            events[i].update(event="key", action=labels[i], sent=i*second+second//2)

        def frame(i, number, index):
            return render(number, index, i*second+second//2+10)

        first = frame(1, 1, 0)+frame(3, 2, 1)+frame(5, 3, 0)
        second_window = frame(8, 1, 0)+frame(10, 2, 1)+frame(13, 3, 0)+frame(14, 4, 1)
        second_window += frame(16, 1, 0)+frame(19, 5, 0)+frame(22, 2, 1)
        second_window.append(dict(event="session_saved", ns=30*second))

        def verify(ev, strict=True):
            check_login(ev, first, second_window, {}, [], usb=False, require_sent=strict)

        verify(events)
        for i in moves:
            changed = deepcopy(events)
            changed[i]["sent"] += 10
            with self.subTest(key=i), self.assertRaises(ValueError):
                verify(changed)
        legacy = deepcopy(events)
        for event in legacy:
            event.pop("sent", None)
        verify(legacy, strict=False)
        with self.assertRaises(ValueError):
            verify(legacy)

    def test_consent_is_dispatched_before_the_action_but_ack_can_arrive_later(self):
        e = [dict(event="key", action="restore-session", ns=1),
             dict(event="04-consent", ns=2),
             dict(event="key", action="tab", ns=3),
             dict(event="key", action="accept", ns=440_000_003, sent=360_000_003),
             dict(event="05-resumed", ns=800_000_000)]
        for when in (390_000_000, 550_000_000):
            confirmation(e, True, when)
        for when in (1, 2, 3, 300_000_000, 355_000_000, 800_000_000):
            with self.subTest(when=when), self.assertRaises(ValueError):
                confirmation(e, True, when)
        for broken in (e[:2]+e[3:], e[:2]+e[3:4]+e[2:3]+e[4:], e+e[:1]):
            with self.assertRaises(ValueError):
                confirmation(broken, True, 390_000_000)
        for stamp in (True, 2, 350_000_000, 450_000_000):
            with self.assertRaises(ValueError):
                confirmation(e[:3]+[e[3] | dict(sent=stamp)]+e[4:], True, 390_000_000)
        e[3].pop("sent")
        confirmation(e, True, 380_000_000)
        with self.assertRaises(ValueError):
            confirmation(e, True, 350_000_002)
        with self.assertRaises(ValueError):
            confirmation(e, True, 380_000_000, require_sent=True)
        e[0].update(action="save-session")
        e[1].update(event="16-consent")
        e[4].update(event="opted-in")
        confirmation(e, False, 380_000_000)
        with self.assertRaises(ValueError):
            confirmation(e, False, 2)

    def test_reopened_windows_reuse_local_numbers_but_not_the_other_cards_frame(self):
        shown = render(1, 0, 10)+render(2, 1, 20)+render(1, 0, 30)
        windows = [(5, 15, 1, 0, True), (15, 25, 2, 1, True), (25, 35, 1, 0, True)]
        frames(shown, windows)
        for i in range(len(shown)):
            with self.subTest(missing=i), self.assertRaises(ValueError):
                frames(shown[:i]+shown[i+1:], windows)
        for i, data in ((0, dict(index=False)), (0, dict(count=3)), (0, dict(ns=4)),
                        (1, dict(number=3)), (1, dict(valid=1)), (2, dict(hit=True)),
                        (2, dict(edited=True)), (2, dict(preview=True)), (2, dict(count=4)),
                        (5, dict(ns=26)), (6, dict(number=3)), (8, dict(index=1))):
            copy = deepcopy(shown)
            copy[i].update(data)
            with self.subTest(change=data), self.assertRaises(ValueError):
                frames(copy, windows)
        for extra in render(2, 1, 36):
            with self.assertRaises(ValueError):
                frames(shown+[extra], windows)

    def test_paired_resume_allows_either_completion_order_and_no_offline_paint(self):
        for usb in (True, False):
            a, b = render(1, 0, 1), render(1, 1, 2)
            receipt = dict(event="session_restored", ns=3)
            scenes = {"05-resumed": 20, "06-offline" if usb else "06-tab": 30,
                      "07-next": 40, "08-retained": 50}
            later = render(2, 0, 22, not usb)+render(3, 1, 32)+render(4, 0, 42)
            for first, other in ((a, b), (b, a)):
                paired = [a[0], b[0], receipt]+[r | dict(ns=t) for t, r in
                                                enumerate(first[1:]+other[1:], 4)]
                series = paired+later
                restored(series, scenes, usb)
                for position in range(len(series)):
                    with self.subTest(missing=position, usb=usb), self.assertRaises(ValueError):
                        restored(series[:position]+series[position+1:], scenes, usb)
                for i, data in ((0, dict(index=1)), (1, dict(count=20)), (3, dict(valid=False)),
                                (4, dict(index=other[0]["index"])), (6, dict(ns=20)), (8, dict(valid=usb))):
                    copy = deepcopy(series)
                    copy[i].update(data)
                    with self.subTest(change=data, usb=usb), self.assertRaises(ValueError):
                        restored(copy, scenes, usb)
                with self.assertRaises(ValueError):
                    restored(paired+render(2, 0, 22, usb)+render(3, 1, 32)+render(4, 0, 42), scenes, usb)
                if usb:
                    with self.assertRaises(ValueError):
                        restored(series[:9]+[render(2, 0, 22)[-1]]+series[9:], scenes, usb)
