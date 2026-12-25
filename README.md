# garden-AI

面向 AI 园丁的长期运行阳台花园模拟器，以 MCP 作为主要操作接口。

## 当前版本

当前为 V1 模拟原型，已包含：

- SQLite 持久化、商店、库存、花盆与植物实例。
- 品种参数、生命周期和逐小时离线补算。
- 可重复的季节/昼夜阳台微气候估算。
- 植物根系健康、株高、冠幅、枝条和叶片等基础器官状态。
- 花朵独立评分、花束配方、销售流水。
- 母株 95 分门槛与 90 天繁殖冷却。
- 花盆位置、占地边界、重叠和承重预检。
- 土壤批次、三类基质混配、NPK/有机质消耗、施肥盐分、淋洗和换土记录。

环境模型是可重复的游戏模拟估算，不是实时气象预报或园艺诊断。初始阳台参数可通过 MCP 的 `configure_balcony` 修改。

## 本地运行

要求 Python 3.12+。

```bash
pip install -e ".[dev]"
flower-garden
```

默认数据库位于 `./data/garden.sqlite3`。可通过环境变量 `FLOWER_GARDEN_DB` 或 `FLOWER_GARDEN_DATA` 修改存储位置。

## 测试

CI 会在每次推送和针对 main 的 Pull Request 上运行完整 pytest 套件；已覆盖数据库初始化幂等性、租金计提、离线模拟、生命周期、繁殖门槛，以及 30 天/90 天养护、开花、销售和租金现金流场景。长周期模拟报告会输出在 Actions 日志中。

```bash
pytest
```

## 重要 MCP 工具

- 花园：`get_garden_status`、`get_balcony_environment`、`configure_balcony`
- 商店与空间：`get_shop_catalog`、`buy_item`、`create_pot`、`fill_pot`
- 种植与养护：`get_species_catalog`、`plant_seed`、`water_plant`、`apply_nutrient`、`inspect_plant`
- 繁殖：`get_propagation_status`、`propagate_plant`
- 土壤与轮作：`get_soil_status`、`check_crop_rotation`、`uproot_plant`
- 收获经营：`harvest_flowers`、`get_bouquet_catalog`、`make_bouquet`、`sell_bouquet`

## 当前限制

- 阳台几何暂以等面积正方形近似，尚未支持任意形状、花架层级和真实承重分布。
- 天气是确定性合成序列，不接入实时天气服务。
- 花房租金当前为累计应付账款，需要通过 `pay_facility_rent` 主动结算；不会自动扣款、断租或造成离线破产。
- 花期压缩比例属于 V1 游戏平衡参数，尚需长期模拟数据校准。
- 夜间自然黑暗不再计为缺光胁迫；土壤适配度与 NPK/有机质消耗按小时同步更新。
- 土壤化学为游戏抽象模型；品种 pH/排水目标、NPK 消耗与施肥/淋洗速率仍需长期模拟校准。
- 科属轮作是风险提示，不是完整病原宿主数据库。
- 植物器官状态为第一版简化模型，尚未覆盖完整根系形态、病虫害和修剪响应。
- MCP 端到端运行、迁移兼容和长期压力测试仍需在实际部署环境执行。
