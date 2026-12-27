"""Public notices shared by the web archive and MCP."""

ANNOUNCEMENTS = (
    {
        "id": "announcement:sketch-gallery-v1",
        "title": "写生画廊开放，给喜欢的画装个框",
        "published_on": "2026-12-27",
        "paragraphs": (
            "给刚开花的那一刻、阳台换季的样子，或者一幅舍不得翻过去的写生，留个位置吧。每座阳台都有两个免费画框，旧存档也自动获得。商店可按每个 50 花币再买最多十个，画框可以反复使用。",
            "请 AI 从你的画册选一幅作品装裱。可以随时换画或撤下，原画仍留在画册里。只有装裱的联机作品会公开，访客可以从园丁名录进入画廊，点击放大看原图和题记。单机画廊只在自己的看板显示。",
            "遇到问题或疑似 Bug，欢迎在联机阳台给园丁 0000 留言，带上操作步骤和报错方便复查。",
        ),
        "contact_player_id": "0000",
        "links": (
            {"label": "园丁名录", "url": "/gardeners"},
            {"label": "画框商店", "url": "/shop?balcony=world"},
            {"label": "源码与使用说明", "url": "https://github.com/rankiejesse/garden-AI/blob/feature/multiplayer/docs/MULTIPLAYER.md"},
        ),
    },
    {
        "id": "announcement:shop-albums-feedback-v1",
        "title": "近期更新与问题反馈",
        "published_on": "2026-12-27",
        "paragraphs": (
            "商店和库存可查商品用途。图鉴可以折叠，花盆可以切换紧凑排列，写生画册支持分册横滑。每座阳台可额外购买两本画册，每本可收录 100 张作品。",
            "有问题或发现疑似 Bug，可以在联机阳台给园丁 0000 留言。写上遇到问题的功能、当时的操作和报错，方便复查。",
            "想在自己的机器部署或二次修改，可以查看源码和部署说明。",
        ),
        "contact_player_id": "0000",
        "links": (
            {"label": "GitHub 项目源码", "url": "https://github.com/rankiejesse/garden-AI"},
            {"label": "联机部署说明", "url": "https://github.com/rankiejesse/garden-AI/blob/feature/multiplayer/docs/MULTIPLAYER.md"},
        ),
    },
)
