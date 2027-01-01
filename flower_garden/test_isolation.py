"""Fail-closed boundaries for the project's automated test processes."""

import ipaddress
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
from urllib.request import url2pathname


def install(root: Path) -> None:
    root = root.resolve(strict=True)

    def check_database(value):
        target = os.fsdecode(value)
        if target in (":memory:", ""):
            return
        if target.startswith("file:"):
            uri = urlsplit(target)
            if uri.netloc:
                raise PermissionError("Tests cannot open network database paths.")
            target = url2pathname(uri.path)
        if not Path(target).resolve().is_relative_to(root):
            raise PermissionError("Tests can only open databases in their temporary directory.")

    def audit(event, args):
        if event == "sqlite3.connect":
            check_database(args[0])
        elif event == "open" and isinstance(args[0], (str, bytes)):
            path = Path(os.fsdecode(args[0]))
            if path.name.endswith(".link-key") or path.name in (".env", "world.env") or (
                path.suffix in (".sqlite", ".sqlite3", ".db")
            ):
                check_database(args[0])
        elif event in ("socket.connect", "socket.getaddrinfo"):
            address = args[1] if event == "socket.connect" else args[0]
            host = address[0] if isinstance(address, tuple) else address
            if host not in (None, "localhost", "127.0.0.1", "::1"):
                try:
                    local = ipaddress.ip_address(host).is_loopback
                except (TypeError, ValueError):
                    local = False
                if not local:
                    raise PermissionError("Automated Garden tests may only connect to loopback.")

    sys.addaudithook(audit)
