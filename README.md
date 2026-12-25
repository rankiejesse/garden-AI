# garden-AI

面向 AI 园丁的长期运行阳台花园模拟器，以 MCP 作为主要操作接口。

## 当前版本

当前为 V1 模拟原型，已包含：

- SQLite 持久化、商店、库存、花盆与植物实例。
- 品种参数、生命周期和逐小时离线补算。
- 可重复的季节/昼夜阳台微气候估算。
- 植物根系健康、株高、冠幅、枝条和叶片等基础器官状态。
- 花朵独立评分、花束配方、销售流水；支持永久干花收藏、单花寄语与图册。
- 母株 95 分门槛与 90 天繁殖冷却。
- 72穴育苗盘、无菌育苗基质、萌发/子叶/真叶阶段、逐小时水分与温度模拟、可回收复用的保湿罩、标签、分日炼苗、移栽和可复用育苗盘历史；播种日期与移栽后生长年龄分开记录。
- 花盆位置、占地边界、重叠和承重预检。
- 土壤批次、三类基质混配、NPK/有机质消耗、施肥盐分、淋洗和换土记录。
- 10 类常见花卉病害与虫害、环境风险触发、每日病程发展、症状诊断、针对性药剂商店与治疗记录；支持品种易感性、邻株传播、隔离、复发风险、限时预防护理、受害叶片修剪与病残体清理。

环境模型是可重复的游戏模拟估算，不是实时气象预报或园艺诊断。初始阳台参数可通过 MCP 的 `configure_balcony` 修改。

## 本地运行

要求 Python 3.12+。

```bash
pip install -e ".[dev]"
flower-garden
```

默认数据库位于 `./data/garden.sqlite3`。可通过环境变量 `FLOWER_GARDEN_DB` 或 `FLOWER_GARDEN_DATA` 修改存储位置。

## 测试

CI 会在每次推送和针对 main 的 Pull Request 上运行完整 pytest 套件；已覆盖数据库初始化幂等性、租金计提、离线模拟、生命周期、繁殖门槛、30 天/90 天经营现金流，以及三年多年生植物跨季节压力测试和一年生生命周期终止测试。长周期模拟报告会输出在 Actions 日志中。

```bash
pytest
```

## 重要 MCP 工具

- 花园：`get_garden_status`、`get_balcony_environment`、`configure_balcony`
- 商店与空间：`get_shop_catalog`、`buy_item`、`create_pot`、`fill_pot`、`install_pot_cover`、`install_plant_support`、`get_pot_equipment`、`create_seedling_tray`、`fill_seedling_tray`、`sow_seedling`、`get_seedling_status`、`get_seedling_tray_status`、`get_seedling_history`、`water_seedling`、`install_seedling_dome`、`remove_seedling_dome`、`assign_seedling_label`、`harden_seedling`、`transplant_seedling`、`discard_seedling`、`clean_seedling_tray`
- 种植与养护：`get_species_catalog`、`plant_seed`、`water_plant`、`apply_nutrient`、`inspect_plant`
- 病虫害：`diagnose_plant`、`treat_plant`、`isolate_plant`、`apply_preventive_care`、`prune_plant`、`clean_pruning_debris`；`inspect_plant` 同时返回活动病虫害、隔离状态、有效预防护理和恢复状态。
- 繁殖：`get_propagation_status`、`propagate_plant`
- 土壤与轮作：`get_soil_status`、`check_crop_rotation`、`uproot_plant`、`apply_solid_fertilizer`、`inspect_soil_with_meter`
- 收获经营：`harvest_flowers`、`get_bouquet_catalog`、`make_bouquet`、`sell_bouquet`、`preserve_flower`、`get_dried_flower_album`

## P3 长周期经营基线（2026-06-01 起算）

在确定性阳台环境、每日浇水 150ml、植株营养低于 34 时补充 100ml 均衡营养液的照料策略下：

| 场景 | 收获 | 销售额 | 现金支出 | 租金应付 | 经济净额 |
|---|---:|---:|---:|---:|---:|
| 万寿菊 30 天（免费阳台） | 第 10 天收获 3 朵；第 27 天自然结束 | 7.66 | 0（使用初始库存） | 0 | +7.66 |
| 迷你月季 90 天（免费阳台） | 第 32/52/72 天各收获 3 朵 | 80.55 | 107.00 | 0 | -26.45 |
| 迷你月季 90 天（小型花房） | 同上 | 80.55 | 187.00（含 80 启用费） | 360.00 | -466.45 |

迷你月季在两种 90 天场景中均存活至测试结束，健康度 100；三次花期均成功采收。小型花房相对免费阳台多出 440 花币的启用费与租金，因此单株经营明显无法覆盖租赁成本。后续需要测试多盆规模、单位面积产出和租金档位，不能据单株结果直接判断整个花房经济性。

## 当前限制

- 阳台几何暂以等面积正方形近似，尚未支持任意形状、花架层级和真实承重分布。
- 天气是确定性合成序列，不接入实时天气服务。
- 花房租金当前为累计应付账款，需要通过 `pay_facility_rent` 主动结算；不会自动扣款、断租或造成离线破产。
- 花期压缩比例属于 V1 游戏平衡参数，尚需长期模拟数据校准。
- 夜间自然黑暗不再计为缺光胁迫；土壤适配度与 NPK/有机质消耗按小时同步更新。
- 土壤化学为游戏抽象模型；品种 pH/排水目标、NPK 消耗与施肥/淋洗速率仍需长期模拟校准。
- 科属轮作是风险提示，不是完整病原宿主数据库。
- 病虫害是确定性游戏抽象：覆盖常见症状、风险条件与药剂匹配，不等同于真实植物的完整病原数据库或专业诊断。病虫害抗药性、混合感染、专业药剂安全间隔和更细的综合防治仍待扩展。修剪为游戏抽象，只处理叶部病害和嫩梢虫害；剪下的病残体需调用 `clean_pruning_debris` 清理，否则会形成附近再感染压力。
- 植物器官状态为第一版简化模型，尚未覆盖完整根系形态；病后恢复已加入恢复进度、抗逆韧性和叶片再生。
- 育苗阶段时长和水分/温度影响属于游戏化估算；尚未按每个品种校准种子休眠、需光/嫌光、基质温度和炼苗耐受曲线。
- MCP 端到端运行、迁移兼容和长期压力测试仍需在实际部署环境执行。
