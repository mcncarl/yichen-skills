"""Offline tests. Any attempt to reach the network fails the test that made it."""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
NETWORK = frozenset({"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto", "socket.getnameinfo"})


def _refuse(event, args):
    here = args and args[-1][0] == "127.0.0.1" if event == "socket.connect" and isinstance(args[-1], tuple) else event == "socket.getaddrinfo" and args[0] == "127.0.0.1"
    if event in NETWORK and not here:  # a server that a test runs in this process is no network
        raise AssertionError("a test tried to use the network: " + event)


sys.addaudithook(_refuse)
