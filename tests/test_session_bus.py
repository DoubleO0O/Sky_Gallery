import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from gallery import session_bus as session
from gallery.instance import Instance, valid


class LoginScope(unittest.TestCase):
    def descriptor(self):
        fd = os.pidfd_open(os.getpid())
        self.addCleanup(self.close_if_needed, fd)
        return fd

    @staticmethod
    def close_if_needed(fd):
        try:
            os.close(fd)
        except OSError:
            pass

    def test_missing_process_handle_or_wrong_user_cannot_fall_back_to_pid(self):
        bus, reply, fds = Mock(), Mock(), Mock()
        fds.get_length.return_value = 1
        bus.call_with_unix_fd_list_sync.return_value = reply, fds
        for metadata in ({}, {"ProcessFD": -1}, {"ProcessFD": 1}, {"ProcessFD": True},
                         {"ProcessFD": 0, "UnixUserID": os.getuid()+1}):
            with self.subTest(fields=metadata):
                reply.unpack.return_value = ({"UnixUserID": os.getuid(), "ProcessID": os.getpid(), **metadata},)
                with self.assertRaises(ValueError):
                    session.credentials(bus, ":1.7")
        fds.get.assert_not_called()

    def test_stale_owner_and_different_login_are_refused_and_handles_closed(self):
        for owner, login in ((":1.19", "ours"), (":1.7", "other")):
            fd = self.descriptor()
            with self.subTest(owner=owner, login=login), \
                    patch.object(session, "credentials", return_value=(os.getpid(), fd)), \
                    patch.object(session, "login", side_effect=["ours", login]), \
                    patch.object(session, "query", side_effect=[":1.7", owner]):
                with self.assertRaises(ValueError), session.pinned(Mock(), "example.App"):
                    self.fail("wrong connection")
                with self.assertRaises(OSError):
                    os.fstat(fd)

    def test_dead_handle_cannot_be_replaced_by_live_process_with_apparent_pid(self):
        with subprocess.Popen([sys.executable, "-B", "-c", "pass"]) as child:
            fd = os.pidfd_open(child.pid)
            child.wait(timeout=6)
        self.addCleanup(self.close_if_needed, fd)
        with patch.object(session, "query", return_value=":1.5"), \
                patch.object(session, "credentials", return_value=(os.getpid(), fd)), \
                patch.object(session, "login") as check:
            with self.assertRaises(ValueError), session.pinned(Mock(), "example.App"):
                self.fail("accepted exited process")
            check.assert_not_called()

    def test_forward_is_sent_only_to_pinned_unique_address_without_activation(self):
        relay = Instance(Mock())
        relay.bus = Mock()
        role, reply = Mock(), Mock()
        role.unpack.return_value, reply.unpack.return_value = (3,), (True,)
        relay.bus.call_sync.side_effect = [role, reply]
        with patch.object(session, "query", return_value=":1.9"), \
                patch.object(session, "credentials", return_value=(os.getpid(), self.descriptor())), \
                patch.object(session, "login", return_value="our-login"):
            self.assertTrue(relay.forward(["/tmp/test sample.png"]))
        sent = relay.bus.call_sync.call_args_list[-1].args
        self.assertEqual((sent[0], sent[3], sent[6]), (":1.9", "Open", session.NO_START))
        self.assertEqual(sent[4].unpack(), (["/tmp/test sample.png"],))

    def test_remote_open_set_is_bounded_and_local(self):
        self.assertTrue(valid([]))
        self.assertTrue(valid(["/tmp/带 # 号.png", "/tmp/-2.png"]))
        for paths in (["x.png"], ["file://example.invalid/x.png"], ["//share/foo"],
                      ["/tmp/../file"], ["/"+"z"*4096], ["/a"]*20001, ["/"+"q"*4000]*1100):
            with self.subTest(length=len(paths)):
                self.assertFalse(valid(paths))

    def test_no_session_service_preserves_local_mode(self):
        relay = Instance(Mock())
        relay.bus = Mock()
        with patch.object(session, "login", side_effect=OSError):
            self.assertFalse(relay.forward([str(Path("/tmp/image.png"))]))
        relay.bus.call_sync.assert_not_called()
