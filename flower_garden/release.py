"""Version information for MCP clients. Change the version when publishing updates."""

GAME_VERSION = "0.3.0"
UPDATE_SUMMARY = (
    "新增独立观赏菌菇，支持三批出菇、限时采收和直接出售。",
    "商店新增菌包、培养箱和环境设备，另有菌菇图鉴与标本。",
    "联机可观赏好友菌菇，或为正在生长的菌包少量补水。",
)


def update_details():
    return {"version": GAME_VERSION, "summary": list(UPDATE_SUMMARY)}
