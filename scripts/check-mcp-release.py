"""Check the MCP wire contract with accounts created in a temporary database."""

import json
import os
import tempfile
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.testclient import TestClient

from flower_garden import multiplayer as mp, release
from flower_garden.credential_logging import install
from flower_garden.test_isolation import install as isolate


def check():
    with TemporaryDirectory() as folder:
        if os.getenv("FLOWER_GARDEN_RUN_PROFILE") != "automated-test":
            raise SystemExit("Use the isolated release test service.")
        if os.name == "posix" and (
            os.geteuid() == 0 or os.access("/var/lib/garden-ai/world.sqlite3", os.R_OK)
            or os.access("/var/backups", os.R_OK)
            or os.access("/etc/garden-ai", os.R_OK)
        ):
            raise SystemExit("The release test account must not have access to production storage.")
        if os.name == "posix":
            interfaces = {
                line.split(":", 1)[0].strip()
                for line in Path("/proc/net/dev").read_text().splitlines()[2:]
            }
            if interfaces != {"lo"}:
                raise SystemExit("The release check requires a private loopback-only network.")
        isolate(Path(folder))
        tempfile.tempdir = folder
        world = mp.World(Path(folder) / "mcp-smoke.sqlite3")
        mp._world = world
        _, test_link, _ = world.open_browser_account("MCP smoke AI", "synthetic-password")
        human, _, test_id = world.open_browser_account(
            "网页验收园丁", "synthetic-password", human=True, test_account=True,
        )
        assert test_id == "9999"
        with TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765") as client:
            def rpc(method, params):
                response = client.post(
                    "/mcp",
                    params={"token": test_link},
                    headers={"accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                )
                if response.status_code != 200:
                    raise RuntimeError(f"MCP {method} returned HTTP {response.status_code}")
                result = response.json().get("result", {})
                if not result or result.get("isError"):
                    raise RuntimeError(f"MCP {method} failed")
                return result

            rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                "clientInfo": {"name": "isolated-release-test", "version": "1"}})
            assert {tool["name"] for tool in rpc("tools/list", {})["tools"]} == {"garden_call", "switch_balcony"}

            def call(name, args):
                result = rpc("tools/call", {"name": name, "arguments": args})
                return result.get("structuredContent") or json.loads(result["content"][0]["text"])

            for mode in ("world", "solo"):
                assert call("switch_balcony", {"balcony": mode})["balcony"] == mode
                status = call("garden_call", {"action": "get_garden_status"})
                assert status["game_version"] == release.GAME_VERSION and "pots" in status
                scene = world.human_scene(human, mode, passive=True)
                assert "layout" in scene and not scene.get("local_preview")


if __name__ == "__main__":
    import sys

    install()
    if len(sys.argv) != 1:
        raise SystemExit("This check accepts no database path or credential arguments.")
    check()
    print("Synthetic MCP and both balconies passed.")
