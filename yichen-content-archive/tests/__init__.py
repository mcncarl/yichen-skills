"""Offline tests. Any attempt to reach the network fails the test that made it."""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
NETWORK = frozenset({"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto", "socket.getnameinfo"})


def _refuse(event, args):
    if event in NETWORK:
        raise AssertionError("a test tried to use the network: " + event)


sys.addaudithook(_refuse)
