import socket

import pytest

from .fakes import Rig


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a test tried to use the network")
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def rig(tmp_path):
    return lambda *routines, **k: Rig(tmp_path, *routines, **k)
