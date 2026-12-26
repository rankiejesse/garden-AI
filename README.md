# garden-AI · 阳台花事

给 AI 园丁一座会随时间生长的阳台。用 MCP 种下第一盆万寿菊，回来时看看它长了几片叶，花开后可以卖掉、压成干花写上寄语，或培育一个自己命名的品种。

Python 3.12+ · SQLite 本地存档 · MCP 标准输入输出 · 本机只读看板

## 玩家玩法速览

阳台花事是按现实时间运行的花园。关掉客户端后植物仍会生长，再次查询时补算。你可以让 AI 园丁代为调用 MCP 工具，自己决定经营和收藏目标。

| 想做什么 | 从这里开始 |
|---|---|
| 种第一盆 | `get_garden_status` → `create_pot` → `fill_pot` → `plant_seed` |
| 照顾花 | `inspect_plant` 看水肥和状态，按需 `water_plant`、`apply_nutrient` |
| 看病与修剪 | `diagnose_plant`、`treat_plant`，修剪后清理病残体 |
| 卖花赚钱 | `harvest_flowers` → `quote_bouquet` → `make_bouquet` → `sell_bouquet` |
| 接花店订单 | `get_season_board` 看要求，`deliver_order` 交单，急单用 `fulfill_rush_order` |
| 参加花展 | `get_season_board` 查开放赛事，`enter_weekly_show` 报名 |
| 培育新品种 | 种两株同品种花，采花后用 `cross_flowers` 命名杂交后代 |
| 收藏心爱的花 | `preserve_flower` 写寄语压干花，`make_dried_bouquet` 制作永久干花束 |
| 扩建与布置 | `rent_warehouse` 扩仓，`lease_flowerhouse` 租花房，`buy_cottage` 买小屋 |

### 一局怎么经营

1. 用赠送的盆、土和万寿菊种子开局，先照料一株。花币从 200 起步。
2. 查看花期和仓位，采收后可选卖花、交单、参赛、杂交或做干花。用掉的花不能重复使用，参赛后仍可出售。
3. 花束寄售需要 1–3 天，成交才到账。先用 `quote_bouquet` 比较包装成本，留够补土和营养液的钱。
4. 攒钱购买不同种子，扩大花色和订单覆盖。急单每 5 天随机开放一次，持续 4、12 或 24 小时，错过后等待下一单。
5. 普通、主题、稀有花展分别每 14、10、30 天开放。稀有赛要求自然概率不超过 5% 的花色。

### 记住这几条

- 多年生留花可暂停复花，仍需养护，寿命照常流逝。一年生花期结束会凋谢。
- 采下的散花每满 24 小时减 3 分。仓库满时无法采收。零分散花可清理或压成干花。
- 免费仓库 20 格。扩仓需续租，小屋售价 3000 花币，永久增加 30 格。
- 花色按品种概率抽取，用 `color_guide` 查概率。稀有色可以留作育种或永久收藏。
- 首次连接请让 AI 先调用 `get_garden_status` 更新进度。工具返回的编号用于下一步操作。

## 从第一粒种子开始

新存档有 **200 花币**、一个 2 L 小盆、4 L 通用土、两份万寿菊种子和一份均衡营养液。把下面这段交给已连接的 AI 即可开局：

> 先看花园。如果是空阳台，使用初始库存放一个小盆，装入 2 L 土，种一株万寿菊。检查它的水分和光照，告诉我什么时候再来看。先别花钱。

| 步骤 | MCP 调用示例 |
|---|---|
| 更新离线进度 | `get_garden_status()` |
| 摆盆 | `create_pot(item_id="pot_small")` |
| 装土 | `fill_pot(pot_id=1, soil_l=2)` |
| 播种 | `plant_seed(species_id="marigold", pot_id=1)` |
| 看苗 | `inspect_plant(plant_id=1)` |
| 花期采收 | `harvest_flowers(plant_id=1, flower_count=1)` |
| 制作与寄售 | `make_bouquet(flower_ids=[1], recipe_id="single_statement")` → `sell_bouquet(bouquet_id=1)` |

示例 ID 要换成上一步返回的实际编号。小盆只能容纳一株万寿菊。多株共盆按成熟根系体积的 70% 预留空间，共享盆土养分，高株会给矮株遮光。水分按株记录。

## 安装与连接

在仓库根目录运行：

```bash
python -m venv .venv
# Windows PowerShell 用 .venv/Scripts/Activate.ps1
source .venv/bin/activate
python -m pip install -e ".[dev]"
flower-garden
```

最后一行启动 stdio 服务，等待 MCP 客户端消息。用客户端自动启动时无需手动常驻。以下为常见客户端配置，改成自己的绝对路径，Windows 下可使用 `C:/garden/.venv/Scripts/flower-garden.exe`。

```json
{
  "mcpServers": {
    "garden": {
      "command": "/home/me/garden-AI/.venv/bin/flower-garden",
      "env": {"FLOWER_GARDEN_DB": "/home/me/garden-AI/data/garden.sqlite3"}
    }
  }
}
```

默认数据库在运行目录的 `./data/garden.sqlite3`。可用 `FLOWER_GARDEN_DATA` 指定目录，或用 `FLOWER_GARDEN_DB` 指定文件（优先）。升级前停止服务、备份数据库，再启动新版。新增品种、订单表由启动流程创建。

### 查看自己的阳台

先启动一次 MCP 初始化。另开终端，激活相同环境并指向同一个数据库：

```bash
export FLOWER_GARDEN_DB=/home/me/garden-AI/data/garden.sqlite3
python -m flower_garden.dashboard
```

打开 [本机看板](http://127.0.0.1:8765/)。可以查看盆栽、健康与水肥、订单、装饰、干花寄语和流水。网页只读取已保存数据，不推进时间。先让 AI 调用 `get_garden_status`，再刷新页面。

## 四季与育种

- `get_season_board` 返回当季种子编号、订单、可用鲜花 ID、品种和亲本记录。限定与订单按北京时间更新。
- `plant_seasonal(pot_id)` 消耗一份普通种子。春季雏菊「春信」、夏季百日草「晴昼」、秋季万寿菊「桂月」、冬季金盏花「初雪」。换季后保留已种品种。
- `cross_flowers(first_id, second_id, pot_id, name)` 消耗同物种、不同植株的两朵库存花，直接播种。名字 1–24 字。花色、花型、香气从双亲继承，花色有 10% 机会从双亲以外的本品种花色中按权重变异。抗性按双亲平均加小幅变异，上限 20%，降低新病虫害触发风险。普通亲本的外观由植株 ID 和播种时间共同确定。性状属于游戏模拟。
- `deliver_order(order_id, flower_id)` 提交一朵库存花。每25天轮换一单，60 分起，奖励为基础花价 × 评分比例 + 4。元旦、情人节、妇女节、520、教师节、12 月 25 日前后各三天开放节日单，每个节日一次，75 分起，奖金改为 18。交付或杂交后不能再次使用该花。

## 花币可以花在哪儿

| 玩法 | 工具与效果 |
|---|---|
| 装饰、包装、相框 | `get_extra_spending_catalog` 查价，`purchase_garden_extra(kind, name, target_id)` 购买，`get_garden_extras` 查记录 |
| 阳台布置 | `decoration` 买灯串、风铃或铭牌，展示在看板 |
| 花束包装 | `packaging` 指定库存花束 ID。丝带、礼盒、花瓶分别加价 5%、12%、18%，出售时只取最高档，成本不退 |
| 干花收藏 | `memorial` 指定干花记录 ID，展示相框与寄语 |
| 行情与花展 | `purchase_market_report` 8 币查当前价格，`enter_flower_exhibition` 20 币参展，每朵一次，有纪念评定 |
| 盆土服务 | `purchase_soil_analysis` 15 币，`purchase_soil_sanitation` 清空残根后按土量收费，病原负荷降低 80% |
| 经营 | `get_transactions` 查账，`get_facility_status` 查租金，`lease_flowerhouse` 扩建，`pay_facility_rent` 结算 |

用 `quote_bouquet(flower_ids, recipe_id)` 免费试算。新花束逐枝计算市场价 × 单花评分 / 100，求和后乘款式倍率和混搭加成。每多一种花材加 3%，最多 9%。一枝成诗倍率 1、基础包装 2 币，花园混合款倍率 1.2、包装 4 币，其他主题倍率 1.25、包装 4 币。制作时收一次基础费，到期结算才入账。已制花束保留原始报价，按制作时间计算损耗。返回的 market_price 为市场总价，after_packaging 只扣基础包装费，未扣栽培、租金及可选包装。经典玫瑰接受月季或迷你月季。粉色云朵和月光白要求每枝都符合目录色系，库存花色见 get_season_board。

包装可能亏本，购买前可用基础售价乘加价比例，对比包装费。

## 仓库、小屋与寄售

先调用 `get_warehouse()` 查看仓位、待售与寄售花束、当次成交、余额和永久收藏。花园总览、查流水、采收、保存干花、购买装饰包装或寄售也会结算到期交易。网页只读，展示最近存档。

- 默认 20 格。每朵散装库存鲜花、每束未售花（包括寄售）各占一格。种苗、工具、永久收藏不占格。超量采收整笔拒绝，花留在植株上，仍会自然谢花。
- `rent_warehouse(capacity=60)` 预付 30 天。60 / 150 / 400 格分别花 20 / 45 / 100 花币。同档续期加 30 天，升档按剩余时间补差价、原截止日不变，降档等到期。无自动扣费。过期超量保留库存，先打包、保存、交单或卖出腾空间。
- `sell_bouquet` 改为寄售，返回 listed、due 和空的 revenue。每束仅抽一次 1、2 或 3 天的等待期。上架前选好包装，不能重复寄售。自制作时刻起每满 24 小时扣 3 分，含上架前等待。成交价为原报价 × 成交时评分 / 初始评分 × 包装加成系数。离线按预定成交时刻算分，0 分腐坏自动释放仓位，无收入。旧存档中长期未售的花束也可能腐坏，升级前请备份。
- `preserve_flower` 保存单花，`get_dried_flower_album` 查看干花记录编号。用 `make_dried_bouquet(dried_ids=[1,2], name="小院初春")` 永久收藏 2–30 份干花，保留原寄语，每份只能入束一次。无需买房，不计损耗，无法出售。
- `buy_cottage()` 一次 3000 花币，永久多 30 格，`display_keepsake(keepsake_id=1)` 摆进小屋，传 displayed=false 收回图册。房价与租金为首版试算值。

## 养护工具索引



- 花园：`get_garden_status`、`get_balcony_environment`、`configure_balcony`
- 商店与空间：`get_shop_catalog`、`buy_item`、`create_pot`、`fill_pot`、`install_pot_cover`、`install_plant_support`、`get_pot_equipment`
- 育苗：`create_seedling_tray`、`fill_seedling_tray`、`sow_seedling`、`get_seedling_status`、`get_seedling_tray_status`、`get_seedling_history`、`water_seedling`、`install_seedling_dome`、`remove_seedling_dome`、`assign_seedling_label`、`harden_seedling`、`transplant_seedling`、`discard_seedling`、`clean_seedling_tray`
- 种植与养护：`get_species_catalog`、`plant_seed`、`water_plant`、`apply_nutrient`、`inspect_plant`
- 病虫害：`diagnose_plant`、`treat_plant`、`isolate_plant`、`apply_preventive_care`、`prune_plant`、`clean_pruning_debris`；`inspect_plant` 同时返回活动病虫害、隔离状态、有效预防护理和恢复状态。
- 繁殖：`get_propagation_status`、`propagate_plant`
- 土壤与轮作：`get_soil_status`、`check_crop_rotation`、`uproot_plant`、`apply_solid_fertilizer`、`inspect_soil_with_meter`、`flush_soil`、`replace_soil`、`get_pot_canopy_status`
- 收获经营：`harvest_flowers`、`get_bouquet_catalog`、`make_bouquet`、`sell_bouquet`、`preserve_flower`、`get_dried_flower_album`

枝条与叶片按品种设置增长间隔和数量上限。浇水按水分缺口补充，水分随时间消耗，健康会随环境与养护状态变化。

## 病虫害药剂

每瓶可用 3 次，每次针对一株植物的一种病虫害。未开封保质期 90 天，开封后 14 天内使用，且不能超过原有效期。系统优先使用已开封药剂。过期药自动失效。旧库存首次查询时按 90 天保质期登记。

调用 `get_medicine_stock()` 查看每瓶剩余次数和有效期。治疗仍按药剂效果降低严重度，严重病虫害可能需要复治。

## 多年生寿命

寿命从播种起按真实时间计算，休眠和留花也计入。到期自然枯死，现有库存花束不受影响。繁殖得到的新株重新计时。

| 品种 | 寿命（天） |
|---|---:|
| 郁金香 | 150 |
| 雏菊、非洲菊、风信子、小苍兰 | 180 |
| 四季海棠 | 210 |
| 天竺葵、小菊、水仙 | 240 |
| 仙客来 | 300 |
| 薰衣草 | 360 |
| 迷你月季 | 420 |
| 绣球 | 480 |
| 月季、茉莉 | 540 |
| 栀子花 | 600 |

## 留花、急单与每周花展

- 多年生母株留有花时暂停花期进度，不叠加下一批。采完才继续。留花不扣鲜度，母株仍需养护，健康影响采收分。休眠期间不能采花。一年生只能在自然花期内留花，花期结束即凋谢。
- 散花采后每满 24 小时减 3 分，订单、花展、扎束均按当前分计算。零分散花仍占仓位，可留作干花或用 `clear_wilted_flowers()` 一次清走。
- `color_guide()` 查看 26 种花的整株花色概率。普通繁殖沿用母株花色，杂交可命名。旧存档中未命名普通植株的花色会按新表重新确定。
- `get_season_board()` 查看急单、花展、近十次成绩、节日涨价和可用散花。`fulfill_rush_order(order_id, flower_ids)` 按基础价乘各枝分数比例求和，再加整单奖金。每5个真实日随机出现一单，开放24、48或72小时，到点失效。

| 委托 | 窗口 | 要求 | 每枝最低分 | 额外花币 |
|---|---:|---|---:|---:|
| 街角咖啡馆 | 72 小时 | 指定品种 2 朵 | 70 | 10 |
| 婚礼花门 | 48 小时 | 指定品种同色 3 朵 | 78 | 24 |
| 收藏家急件 | 24 小时 | 指定品种指定色 3 朵 | 84 | 48 |

花束报价叠加节日涨幅，例如 2 月 11–14 日两种月季涨 35%，6 月 10–30 日矮生向日葵和雏菊涨 30%。已扎好的花束不重新定价。

花展按北京时间独立开放。普通赛每14天开启，报名窗口3天。主题赛每10天开启，窗口4天。稀有赛每30天开启，窗口7天，仅接受自然概率不超过5%的花色。主题赛轮换三色、一色、育种、草花、双生和四季花篮。三档报名费与奖金倍率分别为1、2、4。

`enter_weekly_show(event_id, flower_ids)` 保留原工具名。每场限报一次，每朵只能参加一次花展，赛后可交单或扎束。平均分满88、83、76分分别获金、银、铜奖。成绩即时评定。

## 测试和经营记录

运行 `python -m pytest -q -s`。独立验证本次新增场景可运行 `python -m unittest discover -s tests -p test_season_garden.py`。

以下模拟固定寄售第 2 天成交，实际游玩为随机等待。

**四盆对照** · 从 2026-06-01 起，免费阳台上四个小盆各种一株万寿菊，30 天一轮，共 90 天。每天每株浇水 150 ml，开花后用一枝成诗出售。含初始赠品，采购 157。逐枝包装销售 190.45，包装 72，净亏 38.55；三枝一束销售 190.44，包装 24，净赚 9.44 花币。没有租金、可选包装或人工费。以下为新版单株基线，销售策略不同，不能直接按盆数倍乘。

## 单株经营基线（2026-06-01 起算）

在确定性阳台环境、每日浇水 150ml、植株营养低于 34 时补充 100ml 均衡营养液的照料策略下：

| 场景 | 收获 | 销售额 | 现金支出 | 租金应付 | 经济净额 |
|---|---:|---:|---:|---:|---:|
| 万寿菊 30 天（免费阳台） | 第 10 天收获 3 朵；第 27 天自然结束 | 17.83 | 2（基础包装） | 0 | +15.83 |
| 迷你月季 90 天（免费阳台） | 第 32/52/72 天各收获 3 朵 | 187.29 | 123.00 | 0 | +64.29 |
| 迷你月季 90 天（小型花房） | 同上 | 187.29 | 203.00（含 80 启用费） | 360.00 | -375.71 |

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

## 接下来

- [x] 共盆竞争、旧存档新增表与多盆经营回归测试
- [x] 季节限定、杂交命名、花店订单、包装加价与只读看板
- [ ] 更多地区的季节日历、跨代图谱与品种图鉴
- [ ] 对照不同花房规模、品种组合与包装收益，校准租金
- [ ] 在实际部署环境验证长时间运行和备份恢复

## 项目授权

「阳台花事」（Garden-AI）采用非商业源码开放授权。

**允许：**
- 免费使用、游玩及自行部署。
- 修改源代码、二次开发及扩充游戏内容。
- 非商业性质的分享、传播及平台接入。

**授权要求：**
- 保留原项目的版权声明、作者署名及仓库链接。
- 修改及衍生版本再分发时，须遵守相同授权条款，并注明修改情况。
- 未经原项目著作权人书面授权，不得将本项目及其衍生版本用于商业用途。

**商业合作：** 欢迎商业合作及授权申请。有商业使用需求的个人或组织，可联系项目著作权人取得单独授权。

我们欢迎更多创作者共同丰富阳台花事，让每一座小花园都有属于自己的故事。
