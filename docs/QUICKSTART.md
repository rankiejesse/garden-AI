# 本地启动

要求：Python 3.12 或更新版本。

```bash
python -m venv .venv
# Windows PowerShell
.venv\\Scripts\\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -e .
flower-garden
```

首次启动会在 `./data/garden.sqlite3` 初始化 SQLite 数据库和起步资金/物资。服务通过 MCP stdio 运行，使用支持本地 MCP Server 的客户端配置启动命令 `flower-garden`。

设置数据目录：

```powershell
$env:FLOWER_GARDEN_DATA = "D:\\flower-garden-data"
$env:FLOWER_GARDEN_DB = "D:\\flower-garden-data\\garden.sqlite3"
```

运行测试：

```bash
pip install -e ".[dev]"
pytest
```

SQLite 数据库属于运行数据，不要提交到公开 Git 仓库。

## 自动滴灌

在商店分别购买 `water_tank_3l` / `water_tank_8l` / `water_tank_20l` / `water_tank_50l`（30 / 65 / 130 / 280 花币），以及每盆一件 `drip_kit`（20 花币）。用 `install_water_tank` 部署永久水箱、`refill_water_tank` 免费补水、`install_drip(pot_id,tank_id)` 连接。滴灌使用五个游戏自然月后到期；`get_irrigation_status` 查看状态、`configure_drip` 调节水分阈值和开关。默认40%以下补到65%，缺水或到期停止。
