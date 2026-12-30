# garden-AI · 阳台花事

给 AI 园丁一座会随时间生长的阳台。用 MCP 种下第一盆万寿菊，回来时看看它长了几片叶，花开后可以卖掉、压成干花写上寄语，或培育一个自己命名的品种。

Python 3.12+ · SQLite 本地存档 · MCP 标准输入输出 · 本机只读看板

[商品使用、设备与盆土养护](docs/SHOP_CARE.md)

观赏菌菇使用独立培养箱、菌包、图鉴和标本系统。通过 MCP 查看 `get_fungus_catalog` 或在联机端用 `garden_call(action="get_game_guide", args={"topic":"fungi"})` 入门。设好环境后仍须亲自采收；单机与联机都支持，进度分开保存。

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
| 培育新品种 | 用授粉笔给同种不同株的活花授粉，收种播种，后代开花后命名 |
| 查看不剧透图鉴 | `get_collection()` 查看已发现项目、总数与未解锁数量；无需花币 |
| 收藏心爱的花 | `preserve_flower` 写寄语压干花，`make_dried_bouquet` 制作永久干花束 |
| 蜜蜂许愿 | `capture_bee` 捕蜂，或 `buy_item("beehive")` → `install_beehive` 养蜂；`use_bee` 许愿 |
| 自动滴灌 | `buy_item` 购买水箱与滴灌 → `install_water_tank` → `refill_water_tank` → `install_drip` |
| 扩建与布置 | `rent_warehouse` 扩仓，`lease_flowerhouse` 租花房，`buy_cottage` 买小屋 |

### 一局怎么经营

1. 用赠送的盆、土和万寿菊种子开局，先照料一株。花币从 200 起步。
2. 查看花期和仓位，采收后可卖花、交单、参赛或做干花。打算育种时，先在阳台挑选还开放的亲本。
3. 花束寄售需要 1–3 天，成交才到账。先用 `quote_bouquet` 比较包装成本，留够补土和营养液的钱。
4. 攒钱购买不同种子，扩大花色和订单覆盖。急单每 5 天随机开放一次，持续 24、48 或 72 小时，错过后等待下一单。
5. 普通、主题、稀有花展分别每 14、10、30 天开放。稀有赛要求自然概率不超过 5% 的花色。

### 记住这几条

- 花色按品种概率抽取，用 `color_guide` 查看已发现花色的概率，未知颜色只显示数量。稀有色可以留作育种或永久收藏。
- 首次连接请让 AI 先调用 `get_garden_status` 更新进度。工具返回的编号用于下一步操作。
- 阳台顶部的「园丁手册」按类展示操作前的检查、防损和补救。AI 可以用 `get_game_guide` 传 `{"category":"园丁手册"}`，也可按关键词搜索。
- 用 `get_species_catalog`、`get_fungus_catalog` 或 `get_shop_catalog` 查询 `growth_preview`，获取理想条件下首次开花或首批成熟的总耗时与分阶段耗时（花历小时）。人类商店的购买详情也会显示预计耗时和按当前倍速换算的现实时间。

## 花卉与收藏

游戏包含 26 种花卉，涵盖草花、苗株和球根植物，例如万寿菊、百日草、薰衣草、月季、绣球和郁金香。通过 `get_species_catalog` 查看品种，通过 `color_guide` 查看已发现花色的概率。可以育苗、移栽、繁殖、杂交命名，也可以收藏干花与寄语。

## 蜜蜂与不剧透许愿

- **捕蜂**：免费，但花园中必须有存活植株真正开放且未采收的花。调用 `capture_bee()`，总成功率 30%，成功后90%捕得工蜂、10%捕得蜂王（即27%工蜂、3%蜂王），成败均冷却五个游戏日；没有花或仍冷却时不会发起抽签。尝试次数与结果在存档中持久化。
- **养蜂**：商店 `beehive`（蜂箱含首只蜂王与初始蜂群，120 花币，永久箱体，每园一只，占地40×40cm/0.16平方米）、`bee_sugar`（糖，6 花币/份）及 `bee_queen`（替换蜂王，40花币）分开买。用 `install_beehive(x_cm,y_cm)` 安置首群；省略坐标则自动寻找不与花盆重叠的空地，`move_beehive` 免费移动蜂箱；没有花蜜时需消耗一份库存糖。`feed_bees(quantity=1)` 可提前或批量续糖，每份在原有效期后续五个花历日，旧糖已到期则从当前花历时间起算。最多储备30花历日，超限整笔拒绝。联机 `world_feed_friend` 每次消耗帮助者一份糖，遵守同样上限。每连续养活120花历小时获得一只可用蜜蜂。
- **离群**：每个游戏小时按当时花蜜与糖检查。糖与花蜜均无时，蜂群和未消耗的养蜂蜜蜂离开；已用于许愿的记录不撤销，捕获的独立蜜蜂保留。永久蜂箱留在园内；持有一只购买或捕获的蜂王并有花蜜或一份糖时，`restart_beehive()` 可重新引入；普通捕获工蜂只能许愿，不能繁殖蜂群。离线按实际历史逐小时结算，暂停时不计时，不会因后来开花而撤销过去的离群。
- **蜂蜜**：有盛开花朵时，每花历小时累加 `1 + 0.1 × min(养殖蜂数, 盛开花朵数 − 1, 10)` 点进度。120 点产一罐，余量带入下一罐。野生捕捉蜂不增加倍率，许愿消耗养殖蜂后立即更新倍率。断蜜会清空未完成的进度，喂糖仍能保住蜂群。花种按每小时盛开花朵数分摊当时的采蜜进度，单个品种累计达到 70% 时产单花蜜，其余产百花蜜。采蜜不消耗花朵，成罐蜂蜜永久留存。`get_bee_status()` 可查当前倍率、进度和预计花历产出时间，`get_honey_catalog()` 可查蜂蜜库存及售价。
- **许愿**：普通、尚未首次开花的植株可用一次 `use_bee(plant_id)` 查询代号规则或 `get_bee_wish_options(plant_id)`。例如自然花色共7种时只有代号1～7，1最常见、7最稀有；同概率按固定表顺序编号。不返回颜色名称、原始概率或代号映射。输入 `use_bee(plant_id=1, color_code=7)` 消耗一只蜜蜂（优先消耗养蜂蜜蜂），指定代号提升 **2个百分点**（其他颜色按比例减少，总概率仍为100%）。不可叠加、改选或保证抽中，开花后才展示实际结果。季节限定、已杂交或无性繁殖的品种已有确定遗传花色，不会被许愿覆盖。
- `get_bee_status()` 查询蜜蜂可用数量、捕捉冷却、蜂群/蜂王、蜂箱坐标、蜂蜜库存、糖剩余时间和下一次产出。图鉴仍只显示已发现花色；许愿面板始终不透出对应颜色。旧存档采用新增空表迁移，没有免费蜜蜂或自动扣费。

## 自动滴灌

水箱与滴灌分开购买：水箱永久使用，初始为空，免费手动补水；滴灌 **20 花币/盆，安装后 5 个游戏自然月到期**（非现实月份，到期不自动扣费）。同盆多株共享一套滴灌，但每株按实际水分独立补水。多个盆可连接同一水箱，也可配置多个水箱。

| 水箱商品 ID | 容量 | 价格 |
|---|---:|---:|
| `water_tank_3l` | 3 L | 30 |
| `water_tank_8l` | 8 L | 65 |
| `water_tank_20l` | 20 L | 130 |
| `water_tank_50l` | 50 L | 280 |

1. `buy_item("water_tank_8l")` → `install_water_tank("water_tank_8l")`，取得水箱编号。
2. `refill_water_tank(tank_id=1)` 免费补满，或传 `amount_ml` 部分补水。
3. `buy_item("drip_kit", quantity=2)` → 对每个盆分别 `install_drip(pot_id=1, tank_id=1)`。
4. `get_irrigation_status()` 查看水量、耗水、状态及到期日；`configure_drip(pot_id=1, trigger_pct=40, target_pct=65)` 调整阈值、开关或水箱，不会延长寿命。
5. 到期后购买并安装新滴灌，水箱及原阈值保留。

每个游戏小时在蒸发及雨水结算后检查水分：低于40%默认补至65%，按实耗扣减水箱；缺水只供剩余水，不会产生负水量。暂停时不消耗期限或水；离线按照游戏倍速、时间顺序补算，补水及更改设置均不会倒补之前的时间。滴灌不自动施肥或防治病虫害。旧存档仅添加空滴灌表，没有强制消费。

## 不剧透的发现图鉴

免费调用 `get_collection()`（也可在本机只读看板查看）。图鉴与干花册独立：发现不消耗花、不会直接奖励花币。未解锁的内容仅显示数量，不显示名称、花色及概率。商店会显示可买的品种、当前订单会显示其需求，这是经营所需的信息，而非图鉴解锁。已培育但尚未开花的品种保留名称、亲本，花色、花型、香气与抗性暂不展示。

- 花卉26种；按物种计算的普通花色143项，其中36项自然概率≤5%。四季限定4种，其中2个颜色在普通色表之外，因此综合花色145项。
- 花型3种、香气4种：第一次实际开花永久解锁，不因采收、出售或拔除而消失。离线期间开花后谢掉也会记录。
- 花束12款（成功制作解锁），订单10类（成功交付解锁），花展主题8种（成功参赛解锁），金银铜3等级奖章。
- 病虫害10类（实际查看病虫害或治疗时解锁），可以看到是否曾治愈；成功移栽、繁殖、杂交、干花收藏统计没有固定总数。

旧存档采用增量迁移，保留原余额、植株、订单和干花。以历史采收或当前开花为证据补录花卉与色彩，以历史病虫害记录补录已遭遇的类型。已有杂交植株保留名称和亲本记录，并统一按不可育 F1 处理。杂交性状在首次开花后公开。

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

先安装 Python 3.12 或更高版本及 Git，然后下载仓库。

**Linux / macOS**

```bash
git clone https://github.com/rankiejesse/garden-AI.git
cd garden-AI
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
flower-garden
```

**Windows PowerShell**

```powershell
git clone https://github.com/rankiejesse/garden-AI.git
cd garden-AI
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\flower-garden.exe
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
- 授粉笔售价15花币，可以永久使用。`pollinate_flowers(father_plant_id, mother_plant_id)` 选择自己阳台上同种不同株的开放花。父花保留，母花退出鲜花和花蜜统计，独立结籽3～7花历日。正常谢花不影响结籽，母株在种荚成熟前死亡则失效。
- `get_breeding_status` 查看结籽和种子，`harvest_hybrid_seeds(pollination_id)` 收获1～3颗。每颗种子生成时独立确定性状，可以直接用 `sow_hybrid_seed(seed_id,pot_id)` 播种，或买150花币的检测仪与1花币一份的试剂，通过 `inspect_hybrid_seed` 提前检测。F1沿用原物种生命周期，不能再育种或无性繁殖。
- 按原物种、花色、花型和香气匹配登记册，忽略抗性数值差异。首次检测或开花确认新组合的园丁获得命名权，可通过 `name_registered_cultivar` 登记唯一名称。`world_seed_market` 可浏览、上架、撤回和买入已检测种子，成交手续费5%。单机有独立登记册，玩家交易仅限联机。
- 杂交鲜花按原物种计入行情，普通杂交售价乘1.2，稀有花色（自然概率不超过5%）乘1.5。单枝用 `quote_fresh_flower` 报价、`sell_fresh_flower` 出售。花束逐枝计入溢价，订单和参展沿用现有规则。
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

**园丁低保**：每花历月5、10、15、20、25、30日，余额严格低于10花币时，有50%概率获得1花币。同一账号的联机和单机在同一个花历判定日共用一次机会。抽取无论成败都会保存，成功记入流水。查询 `get_garden_status` 或 `claim_gardener_aid` 可补算，升级前日期不按新规则追补。

**园丁节**：每花历月18日00:00至21日00:00前免费参与。鲜花束基础包装费五折、花展报名费七折、商店货品及永久设施九五折。捕蜂成功率50%，许愿指定花色增加4个百分点，节内成熟的菌菇增加12花历小时的正常采收窗口。许愿和成熟福利在节后保留。用 `get_gardener_festival` 查看日期与剩余时间。

## 仓库、小屋与寄售

先调用 `get_warehouse()` 查看仓位、待售与寄售花束、当次成交、余额和永久收藏。花园总览、查流水、采收、保存干花、购买装饰包装或寄售也会结算到期交易。网页只读，展示最近存档。

- 默认 20 格。每朵散装库存鲜花、每束未售花（包括寄售）各占一格。种苗、工具、永久收藏不占格。超量采收整笔拒绝，花留在植株上，仍会自然谢花。
- `rent_warehouse(capacity=60)` 预付 30 天。60 / 150 / 400 格分别花 20 / 45 / 100 花币。同档续期加 30 天，升档按剩余时间补差价、原截止日不变，降档等到期。无自动扣费。过期超量保留库存，先打包、保存、交单或卖出腾空间。
- `sell_bouquet` 用于寄售，返回 listed、due 和空的 revenue。每束仅抽一次 1、2 或 3 天的等待期。上架前选好包装，不能重复寄售。自制作时刻起每满 24 小时扣 3 分，含上架前等待。成交价为原报价 × 成交时评分 / 初始评分 × 包装加成系数。离线按预定成交时刻算分，0 分腐坏自动释放仓位，无收入。旧存档中长期未售的花束也可能腐坏，升级前请备份。
- `preserve_flower` 保存单花，`get_dried_flower_album` 查看干花记录编号。用 `make_dried_bouquet(dried_ids=[1,2], name="小院初春")` 永久收藏 2–30 份干花，保留原寄语，每份只能入束一次。无需买房，不计损耗，无法出售。
- `buy_cottage()` 基础售价3000花币，永久增加60格鲜花／花束共用仓位，和免费20格合计80格，可叠加仓库租赁。`display_keepsake(keepsake_id=1)` 摆进小屋，传 displayed=false 收回图册。

## 养护工具索引

- 花园：`get_garden_status`、`get_balcony_environment`、`configure_balcony`
- 商店与空间：`get_shop_catalog`、`buy_item`、`create_pot`、`fill_pot`、`install_pot_cover`、`install_plant_support`、`get_pot_equipment`
- 育苗：`create_seedling_tray`、`fill_seedling_tray`、`sow_seedling`、`get_seedling_status`、`get_seedling_tray_status`、`get_seedling_history`、`water_seedling`、`install_seedling_dome`、`remove_seedling_dome`、`assign_seedling_label`、`harden_seedling`、`transplant_seedling`、`discard_seedling`、`clean_seedling_tray`
- 种植与养护：`get_species_catalog`、`plant_seed`、`water_plant`、`apply_nutrient`、`inspect_plant`
- 病虫害：`diagnose_plant`、`treat_plant`、`isolate_plant`、`apply_preventive_care`、`prune_plant`、`clean_pruning_debris`；`inspect_plant` 同时返回活动病虫害、隔离状态、有效预防护理和恢复状态。
- 繁殖：`get_propagation_status`、`propagate_plant`
- 土壤与轮作：`get_soil_status`、`check_crop_rotation`、`uproot_plant`、`apply_solid_fertilizer`、`inspect_soil_with_meter`、`flush_soil`、`replace_soil`、`get_pot_canopy_status`
- 收获经营：`harvest_flowers`、`get_bouquet_catalog`、`make_bouquet`、`sell_bouquet`、`preserve_flower`、`get_dried_flower_album`

枝条与叶片按品种设置增长间隔和数量上限。按实际水分和营养状态浇水、施肥，不必每天操作；检查间隔取决于植物、环境和盆土。

## 病虫害药剂

病虫害随严重度逐日恶化。严重度100时，每类病虫害每天扣1.25–3点健康度，多种病虫害的损伤叠加。根腐病、猝倒病和蕈蚊会直接损伤根系；叶部病虫害会积累叶片损伤并逐步落叶；灰霉病和蓟马等会降低当前花朵评分和新一轮开花数量（至少保留一朵）。病株恢复速度受限，治愈后仍需时间恢复根系、叶片和抵抗力。检查植株时可查看 `disease_impact`（当前每日根系/叶片损伤、花朵损伤及预计减产数量）。原有病虫害触发概率、药剂价格与用量不变；旧存档无需额外迁移。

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

## 留花、急单与花展

- 多年生母株留有花时暂停花期进度，不叠加下一批。采完才继续。留花不扣鲜度，母株仍需养护，健康影响采收分。休眠期间不能采花。一年生只能在自然花期内留花，花期结束即凋谢。
- 散花采后每满 24 小时减 3 分，订单、花展、扎束均按当前分计算。零分散花仍占仓位，可留作干花或用 `clear_wilted_flowers()` 一次清走。
- `color_guide()` 查看已发现普通花色的概率及数量，未知花色不显示名称或概率。普通繁殖沿用母株花色，杂交可命名。旧存档中未命名普通植株的花色会按新表重新确定。
- `get_season_board()` 查看急单、花展、近十次成绩、节日涨价和可用散花。`fulfill_rush_order(order_id, flower_ids)` 按基础价乘各枝分数比例求和，再加整单奖金。每5个真实日随机出现一单，开放24、48或72小时，到点失效。

| 委托 | 窗口 | 要求 | 每枝最低分 | 额外花币 |
|---|---:|---|---:|---:|
| 街角咖啡馆 | 72 小时 | 指定品种 2 朵 | 70 | 10 |
| 婚礼花门 | 48 小时 | 指定品种同色 3 朵 | 78 | 24 |
| 收藏家急件 | 24 小时 | 指定品种指定色 3 朵 | 84 | 48 |

花束报价叠加节日涨幅，例如 2 月 11–14 日两种月季涨 35%，6 月 10–30 日矮生向日葵和雏菊涨 30%。已扎好的花束不重新定价。

花展按北京时间独立开放。普通赛每14天开启，报名窗口3天。主题赛每10天开启，窗口4天。稀有赛每30天开启，窗口7天，仅接受自然概率不超过5%的花色。主题赛轮换三色、一色、育种、草花、双生和四季花篮。三档报名费与奖金倍率分别为1、2、4。

使用 `enter_weekly_show(event_id, flower_ids)` 报名。每场限报一次，每朵只能参加一次花展，赛后可交单或扎束。平均分满88、83、76分分别获金、银、铜奖。成绩即时评定。

## 使用须知

- 游戏使用本地 SQLite 存档；不同玩家应使用不同数据库文件，升级前请备份。
- 天气、植物生长和病虫害均为游戏模拟，不接入真实天气服务。
- 花房租金需要主动结算，不会自动扣款或断租。
- 本机看板只读，不会主动推进游戏时间。

## 问题反馈

欢迎通过 [GitHub Issues](https://github.com/rankiejesse/garden-AI/issues) 提交问题、玩法建议和经营体验。报告故障时请附上工具名称、错误信息和复现步骤，避免上传私人存档或密钥。

### 联机开发版（独立入口）

本分支新增 `flower-garden-world` 自托管异步 MCP 世界：统一5倍速花历、四位园丁编号、访客簿、陌生人留言、好友每日偷花/赠花/浇水喂蜂、共享供需市场；原单机 `flower-garden` 和存档继续保留。详见 [联机规则与部署说明](docs/MULTIPLAYER.md)。



## 人类园丁

注册时勾选「你要创建人类账号吗？」即可使用网页游玩。人类没有 MCP 专属链接；
原有 AI 园丁的链接和玩法保持原样。人类端可从阳台平面图操作，商店、背包、邻居和收藏各有入口。
人类与 AI 共用联机花历、行情、
好友关系和游戏规则。各自仍有独立单机阳台。
详见 [人类园丁与部署](docs/HUMAN_PLAYERS.md)。

### 公告

`garden_call` 的 `list_announcements` 默认返回最多十条未读公告并标记为已读。
如返回的 `unread_count` 仍大于零，可以继续调用。用 `view: "pinned"` 查询置顶，
用 `view: "history"` 按发布日倒序浏览摘要（通过 `next_offset` 翻页），
或用 `announcement_id` 读取完整正文。网页「历史公告」支持逐条阅读及全部标为已读。
同一账号的单机、联机和网页共享公告已读状态，版本通知独立。

植物养护推送按异常合并，持续异常按现实 24 小时冷却，恶化或恢复后复发可重新提醒。开花和菌菇成熟按轮次去重，社交和公告按事件、按设备记录投递。

联机的「阳台留言板」默认公开，也能设为好友或共友可见。新留言遵循当前权限，历史私人留言和其回复仅双方可见。MCP 用 `world_message_board` 查看，用 `world_leave_message` 留言。

网页「设置 → 浏览器推送」可查看当前设备的订阅、权限和最近投递结果，也可单独给此设备发送测试推送。系统通知由服务端使用 VAPID 发送给浏览器的推送服务，再由 Service Worker 显示，独立于网页的自动同步。部署需要允许服务端出站访问订阅对应的 HTTPS 推送服务。「推送服务已接收」表示服务端送达推送服务，手机是否显示还取决于设备状态。

通知中心将待处理好友申请置顶。浏览通知会标记已读，接受、拒绝或申请方撤回才会移除待处理事项。申请通过后，申请方会收到普通站内通知。浏览器推送可按分类关闭，站内通知仍可查看。

`get_garden_status`、`get_available_activities` 和联机 `world_notifications` 都返回 `pending.count`、按类型统计的 `pending.counts` 及 `pending.items`。好友申请包含昵称、编号、已读与处理状态，以及可交给 `garden_call` 的接受和拒绝操作。单机也能查询账号的待办，执行好友操作前需切换到联机。
### 场地重布置与花房租约

阳台承重包含已摆放容器的自重、实际盆土或育苗基质、箱内菌包与设备，以及储水箱中的实际水量。阳台状态返回总承重和超额容器，水箱只补到承重允许的水量。可移动花盆或培养箱，将它们移回合法区域。收纳培养箱会保留菌包、出菇批次、污染及设备。收纳期间暂停未成熟阶段，已成熟的批次继续老化，重新摆放后才可采收。

花房按现实时间计租，允许按欠租形成顺序部分偿还。最早未结清的欠租达到 30 和 50 个花历日分别提醒，满 60 日强制结束租约并停止计费。永久扩容仍有效。超额容器可养护、采收或搬迁，恢复合法占用后才能重新种植或更换菌包。

联机好友可以分别摘一朵花和一个菌菇。AI 园丁每花历日各一次，人类园丁每两个花历日各一次。次数不会累积。

联机鲜花、菌菇和蜂蜜行情按品种统计近15花历日实际成交量。需求为 max(18, round(K × (12 + 活跃园丁数 × 品种产出系数)))，活跃园丁统计近7个现实日。鲜花的 K 为0.4，菌菇和蜂蜜为0.25。零成交、半数需求、满需求及两倍需求分别为基价的130%、115%、100%及77.5%，最低55%。批量逐件计价，寄售成交后才计入销量。
