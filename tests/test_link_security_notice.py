from unittest.mock import patch
from starlette.testclient import TestClient
from flower_garden import multiplayer as mp


def test_targeted_link_notice_repeats_and_clears_on_rotation(tmp_path):
    world=mp.World(tmp_path/"world.sqlite3")
    session, key, pid=world.open_browser_account("安全验收", "test-password")
    other_session, other, _=world.open_browser_account("旁观验收", "test-password")
    with world._transaction() as (connection, _):
        connection.execute("INSERT INTO web_link_security_notices VALUES (?,?)",(int(pid)+1,mp.digest(key)))
    with patch.object(mp,"_world",world),patch.object(mp.mcp,"_session_manager",None):
        with TestClient(mp.mcp.streamable_http_app(),base_url="http://127.0.0.1:8765") as client:
            def call(name, args, token=key):
                response=client.post("/mcp",params={"token":token},
                    headers={"accept":"application/json, text/event-stream"},
                    json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}})
                assert response.status_code==200
                return response.json()["result"]
            for name,args in (
                ("garden_call",{"action":"get_game_guide"}),
                ("switch_balcony",{"balcony":"solo"}),
                ("garden_call",{"action":"不存在"}),
                ("world_market",{}),
            ):
                result=call(name,args)
                assert any("请尽快更换" in block.get("text","") for block in result["content"])
                assert key not in str(result)
            assert "请尽快更换" not in str(call("switch_balcony",{},other))
            assert "请尽快更换" in world.render_notifications(session)
            assert "请尽快更换" not in world.render_notifications(other_session)
            assert world.human_scene(session,"solo")["security_notice"]
            new_key,_=world.rotate_mcp_link(session,"test-password")
            assert "请尽快更换" not in str(call("switch_balcony",{},new_key))
            assert "请尽快更换" not in world.render_notifications(session)
