import socket

import pytest

from run import main
from tests.conftest import FIXTURES, ROOT


def test_no_network(monkeypatch, tmp_path):
    def blocked(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    assert main([str(FIXTURES / "mil_sample.csv"), "--profile",
                 str(ROOT / "profiles" / "mil-std-11991c.yaml"), "--out", str(tmp_path)]) == 0
