"""Version information for MCP clients. Change the version when publishing updates."""

GAME_VERSION = "0.5.0"
UPDATE_SUMMARY = (
    "手绘阳台、商店、背包、邻居和收藏，完善手机操作窗口。",
    "花盆与菌菇箱展示长势，详情显示实际可采数量；育苗盘提示炼苗进度和条件。",
    "通知可在原页面查看，账号、存档和原有 MCP 连接继续使用。",
)


def update_details():
    return {"version": GAME_VERSION, "summary": list(UPDATE_SUMMARY)}
