import socket
from io import StringIO
from unittest import mock

from django.core.management import call_command

from translator.paths import PROFILES_DIR
from translator.tests.support import FIXTURES, TempDirTestCase


def blocked(*args, **kwargs):
    raise AssertionError("network access attempted")


class OfflineTests(TempDirTestCase):
    def test_no_network(self):
        with mock.patch.object(socket.socket, "connect", blocked), \
                mock.patch.object(socket.socket, "connect_ex", blocked), \
                mock.patch.object(socket, "create_connection", blocked), \
                mock.patch.object(socket, "getaddrinfo", blocked):
            call_command("translate", str(FIXTURES / "mil_sample.csv"), "--profile",
                         str(PROFILES_DIR / "mil-std-11991c.yaml"), "--out", str(self.tmp_path), stdout=StringIO())
