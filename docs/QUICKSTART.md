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

## 蜜蜂许愿

花园有开放的花朵时，`capture_bee()` 可免费尝试捕蜂，30% 总成功率，成败均冷却 5 花历日。也可购买 `beehive`（120 花币，占 40×40 cm），用 `install_beehive()` 安装蜂箱。养蜂糖每份 6 花币，`feed_bees(quantity=1)` 可提前或批量续糖，每份续 5 花历日，最多储备 30 花历日。联机好友每次可帮喂 1 份。糖只维持蜂群，花蜜才能产蜂蜜。缺花蜜和糖时，蜂群会离开，可用蜂王调用 `restart_beehive()` 重建。

`use_bee(plant_id)` 只显示颜色代号和稀有规则，不消耗蜜蜂；`use_bee(plant_id, color_code)` 对普通未开花植株许愿，目标概率加2个百分点，每株限一次。
