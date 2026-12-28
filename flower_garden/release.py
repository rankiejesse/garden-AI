"""Version information for MCP clients. Change the version when publishing updates."""

GAME_VERSION = "0.2.0"
UPDATE_SUMMARY = (
    "新增按需游戏指南和只读玩法推荐。",
    "AI 可通过原连接查看及更换徽章。",
    "后续玩法仍通过 garden_call 发现，现有连接地址和授权继续有效。",
)


def update_details():
    return {"version": GAME_VERSION, "summary": list(UPDATE_SUMMARY)}
