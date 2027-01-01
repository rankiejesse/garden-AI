import sqlite3
import zlib

import pytest

from flower_garden.deployment_guard import check_production
from flower_garden.multiplayer import World, WorldError, public_id


def test_production_rejects_preview_profile_and_world(tmp_path, monkeypatch):
    path = tmp_path / "world.sqlite3"
    monkeypatch.setenv("FLOWER_GARDEN_RUN_PROFILE", "local-preview")
    with pytest.raises(ValueError, match="production"):
        check_production(path)
    monkeypatch.delenv("FLOWER_GARDEN_RUN_PROFILE")
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE preview_clock (speed INTEGER)")
    with pytest.raises(ValueError, match="预览存档"):
        check_production(path)
    with pytest.raises(ValueError, match="预览存档"):
        World(path)


@pytest.mark.parametrize("table", ["players", "solo_balconies"])
def test_preflight_scans_embedded_saves(tmp_path, table, monkeypatch):
    monkeypatch.setenv("FLOWER_GARDEN_RUN_PROFILE", "production")
    ordinary = tmp_path / "normal.sqlite3"
    with sqlite3.connect(ordinary) as conn:
        conn.execute("CREATE TABLE account (coins INTEGER)")
    archive = tmp_path / "world.sqlite3"
    with sqlite3.connect(archive) as conn:
        conn.execute(f"CREATE TABLE {table} (save BLOB)")
        conn.execute(f"INSERT INTO {table} VALUES(?)", (zlib.compress(ordinary.read_bytes()),))
    check_production(archive)
    with sqlite3.connect(ordinary) as conn:
        conn.execute("CREATE TRIGGER preview_unlimited_coins AFTER UPDATE ON account BEGIN SELECT 1; END")
    with sqlite3.connect(archive) as conn:
        conn.execute(f"UPDATE {table} SET save=?", (zlib.compress(ordinary.read_bytes()),))
    with pytest.raises(ValueError, match="预览存档"):
        check_production(archive)


def test_admin_numbers_cannot_use_preview_action(tmp_path):
    world = World(tmp_path / "world.sqlite3")
    players = []
    for index in range(9):
        session, _, _ = world.open_browser_account(f"测试园丁{index}", "test-password-2026", human=index==0)
        players.append(session)
    with world._connect() as conn:
        ids = [public_id(row["id"]) for row in conn.execute("SELECT id FROM players ORDER BY id")]
    assert ids[0] == "0000" and ids[-1] == "0008"
    for mode in ("world", "solo"):
        with pytest.raises(WorldError):
            world.human_action(players[0], mode, "preview_set_speed", {"speed":100}, "preview-attempt")
        with pytest.raises(WorldError):
            world.ai_browser_action(players[8], mode, "preview_set_speed", {"speed":100})
