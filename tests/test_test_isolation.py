import os
from pathlib import Path
import socket
import sqlite3

import pytest


def test_production_like_paths_are_blocked_before_opening():
    root = Path(os.environ["GARDEN_TEST_ROOT"])
    outside = root.parent / "unmounted-world.sqlite3"
    with pytest.raises(PermissionError, match="temporary directory"):
        sqlite3.connect(outside.as_uri() + "?mode=ro", uri=True)
    with pytest.raises(PermissionError, match="temporary directory"):
        (root.parent / "unmounted-world.sqlite3.link-key").read_bytes()


def test_sqlite_fixtures_can_use_own_temp_and_memory(tmp_path):
    for path in (tmp_path/"fixture.sqlite3", ":memory:"):
        with sqlite3.connect(path) as connection:
            assert connection.execute("SELECT 1").fetchone() == (1,)


def test_external_connections_blocked_before_dns_or_connect():
    with pytest.raises(PermissionError, match="loopback"):
        socket.getaddrinfo("example.invalid", 443)
    with socket.socket() as client:
        with pytest.raises(PermissionError, match="loopback"):
            client.connect(("192.0.2.1", 443))
    assert socket.getaddrinfo("127.0.0.1", 0)
