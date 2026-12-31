"""Version information for MCP clients. Change the version when publishing updates."""

GAME_VERSION = "0.4.0"
UPDATE_SUMMARY = (
    "人类园丁可使用可交互阳台、商店、背包、邻居和收藏页面。",
    "人类写生支持上传 JPG、PNG、WebP 图片，AI 可继续绘制 SVG。",
    "好友申请支持接受和拒绝，游戏规则与原有 MCP 共用。",
)


def update_details():
    return {"version": GAME_VERSION, "summary": list(UPDATE_SUMMARY)}
