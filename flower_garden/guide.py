"""Read-only, layered guide. Prices and live prerequisites come from the game."""
from dataclasses import dataclass

from .catalog import ITEMS
from . import bees, fungi
from .fungi_catalog import BOX
from .fair import fresh
from .storage import COTTAGE
from .plant_health import OVERWET_THRESHOLD


MODES = {
    "world": "联机阳台默认5倍，黄金钟可临时调整全服倍速。支持离线生长、邻居互动和共享市场。",
    "solo": "单机阳台可选0、1、5、10倍，0为暂停。可自定义阳台环境，存档独立。",
}
INTRO = "使用 get_game_guide 发现玩法、get_garden_status 查看阳台、get_available_activities 看当前机会。用 list_actions 搜索指令并按 next_offset 翻页。阳台状态提示未读公告，list_announcements 默认只读取未读。"
HANDBOOK = "园丁手册"
HANDBOOK_INDEX = {
    "handbook_start": ("新手入门", "新手 种植 花盆容量 根系 土壤 播种"),
    "handbook_water": ("植物养护", "缺水 水分过高 水太多 积水 烂根 营养不足 土壤元素"),
    "handbook_soil": ("植物养护", "连作 同类 同科 轮作 病原"),
    "handbook_health": ("植物养护", "烂根 根腐 病虫害 休眠 死亡 枯死"),
    "handbook_fungi": ("菌菇养殖", "菌菇污染 菌包寿命 衰败 成熟 采收 温湿度"),
    "handbook_bees": ("蜜蜂养殖", "蜜蜂离开 蜂群离开 断糖 断蜜 蜂蜜"),
    "handbook_tools": ("设备与道具", "耐久 浇水壶 水箱 滴灌 拆卸 药剂"),
    "handbook_craft": ("繁殖与花艺", "变异 花色 扦插 杂交 花束 干花"),
    "handbook_stock": ("联机与经济", "鲜花腐坏 仓库 花房 租金 退租 资产损失"),
    "handbook_neighbors": ("联机与经济", "好友 互助 偷窃 偷花 偷菌 市场"),
    "handbook_away": ("离线检查", "出门 离线 暂停 倍速 缺水 采收"),
    "handbook_breeding_route": ("繁殖与花艺", "授粉 F1 检测 首育 命名 种子交易"),
    "handbook_fungus_timing": ("菌菇养殖", "保鲜罩 成熟 时间 采收"),
    "handbook_money": ("联机与经济", "查账 流水 寄售 低保 扩仓 小屋"),
    "handbook_festival": ("节庆与经营", "园丁节 折扣 捕蜂 许愿 花展 包装"),
    "handbook_sales": ("节庆与经营", "世界市场 需求 销量 报价 批量 囤货"),
}
WEB_TOPICS = {
    "start": "网页登录、注册、管理专属 MCP 连接和查看看板。",
    "economy": "网页可浏览商店与标价，购买通过 MCP。",
    "badges": "网页和 MCP 都能佩戴徽章，园丁名录展示已佩戴的徽章。",
    "sketches": "网页可看画册和画廊并放大；上传、装裱和换画通过 MCP。",
    "neighbors": "网页名录可浏览公开画廊；实际互动使用 MCP。",
    "inbox": "好友申请置顶，已读后仍待处理。状态和活动建议直接提供申请人及操作。",
    "solo_mode": "网页和 MCP 都能调单机倍速。",
}


@dataclass(frozen=True)
class Topic:
    id: str
    category: str
    title: str
    flow: str
    requirements: str
    tradeoffs: str
    related: str
    actions: tuple
    example: tuple
    mode: str = ""
    items: tuple = ()
    snapshot: str = ""


HANDBOOK_TOPICS = (
    Topic("handbook_start", HANDBOOK, "从空盆到第一朵花",
          "买花盆、适合的土和种植材料，摆盆、填土再种植。种下后先看水分和营养，按实际需要补给。",
          "商店的种子与种苗可筛选一年生或多年生，并显示寿命、基础花期、复花与休眠。MCP 可用 get_shop_catalog 的 lifecycle 筛选 annual 或 perennial。",
          "一盆可以有多株，前提是盆土空间够用；阳台也要有足够的面积和承重。",
          "放不下时可换大盆或少种几株。先用少量植株熟悉水肥，再决定要不要扩大。",
          ("get_shop_catalog","create_pot","fill_pot","plant_seed"),("get_shop_catalog",{})),
    Topic("handbook_water", HANDBOOK, "浇水、施肥与滴灌",
          "浇前看当前水分、营养和植株状态，按品种偏好少量补给。水分还够就等一等。",
          "栽培期间土壤元素会被消耗。营养降低时先查看土壤及植株，再按需要少量施肥并复查。滴灌也要核对目标湿度和储水量。",
          f"土壤水分超过{OVERWET_THRESHOLD}%时应暂停浇水。积水、长期缺水都会伤根，过量施肥也会造成伤害。",
          "过湿时先让盆土自然排水，再检查排水和根系。持续积水可查松土、改土或积水急救，急救会扰动根系。",
          ("inspect_plant","get_soil_status","water_plant","apply_nutrient","get_irrigation_status","rescue_waterlogged_pot"),
          ("inspect_plant",{"plant_id":1})),
    Topic("handbook_soil", HANDBOOK, "盆土、同科连作与轮作",
          "下种前查盆土的空间、排水和历史，尤其是刚种过花或发生过病害的盆。",
          "换不同科的植物轮种。只换花名或花色，仍可能是同一科。按种植提示判断，并对照品种需要复查盆土。",
          "同一盆近期种过同科植物会提示连作风险，播种可能增加病原负荷。种下前也要确认根系空间。",
          "处理病株后先检查土壤，需要时再按状态改良或换土。旧盆继续使用时留意种植历史。",
          ("get_soil_status","get_species_catalog","amend_soil","replace_soil","plant_seed"),
          ("get_soil_status",{"pot_id":1})),
    Topic("handbook_health", HANDBOOK, "病虫害、休眠与死亡",
          "先看植株详情和诊断。根腐预警提示有风险，确诊后会显示严重度和对应药剂。",
          "可隔离病株，按诊断选药，再复查水分、根系和病情。幼苗也要检查基质水分和健康，准备好再炼苗、移栽。",
          "长期严重胁迫可能造成不可逆死亡，药剂不能复活死株。一年生植株有自然寿命，部分多年生进入冬季休眠时仍然活着。",
          "还活着的植株先处理最紧急的问题，再观察恢复。休眠时留意季节和状态，按实际需要减少给水。",
          ("inspect_plant","diagnose_plant","isolate_plant","treat_plant","get_seedling_tray_status"),
          ("diagnose_plant",{"plant_id":1})),
    Topic("handbook_bees", HANDBOOK, "蜂群断粮、离开与重建",
          "先查蜂箱的开放花朵、剩余糖和产蜜进度。摘完花或等到花谢后，重新确认还有没有花蜜。",
          f"花蜜不足时可提前续糖，每份续{bees.FOOD_HOURS//24}花历日，最多储备{bees.SUGAR_MAX_HOURS//24}花历日。长时间离开前核对留花与糖。",
          "结算时无花蜜也无糖，蜂群会离开，未使用的养殖蜂随群离开。断蜜会清空未完成的产蜜进度；糖只能维持蜂群。",
          "蜂箱和已装罐蜂蜜会保留。持有蜂王且有花蜜或一份糖时，可以重新引蜂。",
          ("get_bee_status","feed_bees","restart_beehive"),("get_bee_status",{})),
    Topic("handbook_fungi", HANDBOOK, "菌包污染、成熟与错过采收",
          "装菌包前查品种所需温湿度、光照和通风。成熟后查看采收窗口，先处理快过期的批次。",
          "环境偏离条件时及时调节，补水先看基质状态。低温保鲜罩可延长仍可采收的成熟阶段。",
          "环境不合可能减产、污染或报废。超过最佳窗口会降品质，衰败后无法出售。离线或收纳都不会冻结成熟菌菇的老化。",
          "收纳会暂停未成熟阶段。散孢或衰败后装保鲜罩也无法恢复。菌包耗尽或报废后，清理并更换。",
          ("get_fungus_catalog","get_fungus_box","configure_fungus_box","harvest_fungi"),("get_fungus_box",{})),
    Topic("handbook_tools", HANDBOOK, "设备、耐久与消耗",
          "先看商店的用途及使用条件。浇水壶支持目标湿度和批量浇灌，免费浇水可逐株手动指定水量。",
          f"长嘴浇水壶的耐久是{ITEMS['watering_can']['durability']}点，每实际浇一盆扣1点；同盆多株只扣一次，达到目标湿度的盆会跳过。",
          "储水箱装水会增加承重，空箱也有自重。滴灌依赖箱内有水；药剂要留意有效期和剩余剂量。",
          "查设备状态后按需补水、调阈值或拆走设备。重新摆放时也要满足面积和承重。",
          ("get_shop_catalog","get_inventory","get_irrigation_status","get_medicine_stock"),("get_inventory",{})),
    Topic("handbook_craft", HANDBOOK, "培育花色、繁殖与保存花材",
          "购买授粉笔，为自己阳台上同种不同株的两朵开放花授粉。父花保留，母花转入结籽。",
          "母株需要继续养护。种荚成熟后可采种存入背包，再选盆播种。杂交 F1 不可育，性状等首次开花后揭晓。",
          "制作花束会用掉选中的花材。鲜花会降质并枯萎，先查看订单或报价，再决定拿花做什么。",
          "想留作纪念时可做干花；如果准备送礼或寄售，先检查库存、期限及成品状态。",
          ("get_breeding_status","pollinate_flowers","get_propagation_status","get_bouquet_catalog","quote_bouquet","preserve_flower"),("get_breeding_status",{})),
    Topic("handbook_stock", HANDBOOK, "鲜花保鲜、仓库和租约",
          "采收前看仓库剩余格数，采后看品质、保存期限与订单截止时间。离线前若租用了花房，再看欠租和剩余期限。",
          "计划卖出或交单的花材尽早处理，想长期纪念的花可做干花。花房可按欠租顺序提前还款。",
          "鲜花会随花历时间降质和枯萎。花房欠租满60花历日会终止租约，欠款仍要还，超额位置可能无法重新种植。",
          "超额区域的现有植株可继续养护和采收。把容器搬回合法区域，或恢复足够的面积与承重后再补种。",
          ("get_warehouse","preserve_flower","get_facility_status","pay_facility_rent"),("get_warehouse",{})),
    Topic("handbook_neighbors", HANDBOOK, "互助、偷取与市场",
          "联机和邻居结交后可互相养护。每次帮忙前先看允许做什么、是否有库存或冷却。",
          "售卖前可看行情和报价。联机需求按近7个现实日的活跃园丁和品种产出计算，鲜花需求系数0.4，菌菇和蜂蜜0.25，每种最低18件。近15花历日成交达到半数需求时为基价115%，达到需求时回到基价。",
          "盛开的花和可采菌菇可能被好友摘走。两类偷取分别冷却，记录在访客簿。供需会影响实际成交价格。",
          "成熟后尽量安排适合自己的采收时间。遇到损失先查看访客簿，再决定怎么管理留花。",
          ("world_visitors","world_water_friend","world_feed_friend","world_market"),("world_visitors",{}),mode="world"),
    Topic("handbook_away", HANDBOOK, "离开前的五分钟检查",
          "先看是否有待采菌菇、在结籽的母株、快过期的鲜花或快断粮的蜂群。",
          "核对水箱存水、蜂群余糖和母株水分。已成熟且短期顾不上的菌菇可先采收。",
          "暂停只适用于单机。联机离线仍推进花历，黄金钟也可能改变剩余现实时间。",
          "回来先看阳台状态，再处理过湿、病害或断粮。不要为了补偿离线时间而一次浇过量。",
          ("get_garden_status","get_breeding_status","get_bee_status","get_irrigation_status"),("get_garden_status",{})),
    Topic("handbook_breeding_route", HANDBOOK, "从授粉到专业种子交易",
          "挑两株同种且正在开花的普通花，用授粉笔让一朵母花转入结籽。",
          "收种后可直接播种。想提前知道性状或联机出售，再买检测仪和试剂。",
          "母株在种荚成熟前死亡会失去该批种子。F1 不能再次育种，已上架种子须撤回才可播种。",
          "先查看结籽进度和登记册。首育发现者可登记名称，已经登记的组合会自动匹配。",
          ("pollinate_flowers","get_breeding_status","inspect_hybrid_seed","get_cultivar_registry","sow_hybrid_seed"),("get_breeding_status",{})),
    Topic("handbook_fungus_timing", HANDBOOK, "菌菇什么时候该采",
          "看培养箱的最佳采收截止时间和可采数量，优先采即将散孢的批次。",
          "节内成熟的批次多12花历小时。计划离线时，可在正常窗口结束前安装有效的保鲜罩。",
          "保鲜罩不能恢复已散孢的菌菇，拆装也不会重置当批额度。采下后还有独立的库存保鲜期限。",
          "等不到下一次上线时，可提前查看预计成熟时间和当前倍速。",
          ("get_fungus_box","harvest_fungi","get_gardener_festival"),("get_fungus_box",{"box_id":1})),
    Topic("handbook_money", HANDBOOK, "花币去了哪里",
          "先确认查的是联机还是单机，再打开流水的全部、收入或支出筛选。",
          "寄售中的花束会单列，实际成交后才出现收入。种子交易的手续费会单独记账。",
          "余额低于10花币才进入低保判定。买永久小屋前先考虑是否确实需要长期保存大量鲜花与花束。",
          "需要更多仓位时，比较租仓和永久小屋。已有小屋会在免费20格之上增加60格。",
          ("get_transactions","get_warehouse","claim_gardener_aid"),("get_transactions",{"direction":"income"})),
    Topic("handbook_festival", HANDBOOK, "园丁节适合提前准备什么",
          "查看本月园丁节是否开始。每花历月18日零点到21日零点，两个模式分别按自己的花历结算。",
          "有鲜花可趁包装折扣做花束；准备参赛时先查花材条件和截止时间，再报名。",
          "捕蜂仍有5花历日冷却；许愿仍每株一次。错过节日也可以照平时节奏经营。",
          "节前先核对鲜花保鲜期限，避免为了等折扣把花材放坏。",
          ("get_gardener_festival","quote_bouquet","get_season_board","get_bee_wish_options"),("get_gardener_festival",{})),
    Topic("handbook_sales", HANDBOOK, "先看行情，再决定卖多少",
          "在联机行情比较近15花历日已售数量和需求量，比只看涨跌更容易判断市场余量。",
          "鲜花需求系数0.4，菌菇和蜂蜜0.25，每种需求最低18件。批售前查整批报价。",
          "同一批出售逐件计价，后面的单价可能更低；寄售中的花束还不会占销量。",
          "单枝鲜花可免包装即时出售，按原物种行情七折，再计入鲜度和杂交溢价。也可以留给订单、花束或参展。",
          ("world_market","quote_fresh_flower","sell_fresh_flower","quote_fungi","quote_honey"),("world_market",{}),mode="world"),
)


TOPICS = (
    *sorted(HANDBOOK_TOPICS,key=lambda entry:tuple(HANDBOOK_INDEX).index(entry.id)),
    Topic("start", "新手入门", "从一盆花开始", "检查仓库，买缺少的种子、花盆或土壤，再部署花盆、填土播种。",
          "需要种子、盆、可用面积及足够根区。先用状态查询确认库存。", "生长需要时间，可以等花开；水免费，用品会消耗花币。",
          "开花可解锁图鉴，鲜花可用于订单、赠送或纪念。",
          ("get_garden_status","get_inventory","get_shop_catalog","create_pot","fill_pot","move_pot","store_pot","list_stored_pots","place_stored_pot","plant_seed"),
          ("plant_seed",{"species_id":"marigold","pot_id":1}), items=("seed_marigold","pot_small","soil_basic"), snapshot="planting"),
    Topic("clock", "时间与环境", "花历、四季与天气", "先看环境和季节板，再选择适合该季节的花。",
          "联机时间固定，单机可调；气候及植物习性以环境和物种数据为准。",
          "离线状态在运行养护或状态操作时补算，读指南不补算。", "季节影响开花。get_species_catalog 的 growth_preview 提供理想条件下入盆至首次开花及各阶段的花历小时数。",
          ("get_game_speed","get_balcony_environment","get_season_board","get_species_catalog"),
          ("get_game_speed",{})),
    Topic("soil", "花盆与种植", "盆土、排水与承重", "先核对生长空间，再摆盆、混土，查看根区及盆土状态。",
          "土壤按升使用；吊盆可分层，但有位置和承重限制。", "积水应优先排水，淋洗用于去盐。急救扰动根系。",
          "检测、松土和珍珠岩能改善养护条件。",
          ("create_pot","fill_pot","get_soil_status","loosen_soil","amend_soil","rescue_waterlogged_pot","flush_soil","replace_soil"),
          ("get_soil_status",{"pot_id":1}), items=("pot_hanging","perlite"), snapshot="pots"),
    Topic("seedlings", "育苗与移栽", "育苗盘与炼苗", "买盘和育苗基质，填盘后按穴播种。观察阶段与含水，炼苗后移栽。",
          "需要空穴和育苗基质。普通种子用 species_id，背包里的 F1 杂交种子用 hybrid_seed_id。", "免费单穴补水；喷壶可以给选中的多穴少量补水。",
          "透明罩减慢蒸发，标签可记录育苗批次。完成7日炼苗后移栽，保留有效生长年龄，上限为营养生长期末。",
          ("create_seedling_tray","fill_seedling_tray","sow_seedling","water_seedling","mist_seedlings","harden_seedling","transplant_seedling","get_seedling_tray_status","install_seedling_dome","assign_seedling_label"),
          ("sow_seedling",{"tray_id":1,"species_id":"marigold","cell_index":1}), items=("seedling_tray","soil_seedling","spray_bottle"), snapshot="trays"),
    Topic("water", "水肥与精细养护", "浇水、施肥与检测", "先看植株状态，再补水或施肥。用检测仪比较土壤和品种需求。",
          "免费手动浇水只需植株和毫升数；自动补水需要长嘴壶。",
          "壶默认补至75%，每实际浇一盆扣一点耐久。缓释肥逐步释放，过量施肥可能升盐。",
          "土壤与灌溉设备影响水肥管理。",
          ("inspect_plant","water_plant","water_with_can","apply_nutrient","apply_solid_fertilizer","inspect_soil_with_meter","purchase_soil_analysis"),
          ("water_plant",{"plant_id":1,"amount_ml":50}), items=("watering_can","soil_meter","fertilizer_slow"), snapshot="plants"),
    Topic("health", "病虫害与治疗", "诊断、治疗和预防", "水分超过85%会提示暂停浇水。达到根腐病风险门槛会预警，确诊后才会显示严重度及治疗药剂。可在阳台状态、植株详情和诊断查看。",
          "选择相符的药剂、预防用品或防虫设备。", "预防用品只能降低新发风险，药剂有有效期和剩余次数。",
          "排水和通风也会改变病虫害风险。",
          ("diagnose_plant","treat_plant","get_medicine_stock","apply_preventive_care","isolate_plant","prune_plant","clean_pruning_debris","install_sticky_trap"),
          ("diagnose_plant",{"plant_id":1}), snapshot="plants"),
    Topic("equipment", "自动灌溉与设备", "储水、滴灌和支架", "安装储水箱并补水，再给一盆接滴灌。按需设置阈值、套罩或装支架。",
          "购买所需设备；滴灌要绑定水箱和花盆。", "滴灌耗水并有期限。拆除罩或支架可回收，耗材按原规则消耗。",
          "离线灌溉同盆多株共享供水。",
          ("get_irrigation_status","install_water_tank","refill_water_tank","install_drip","configure_drip","install_plant_support","install_pot_cover","remove_equipment"),
          ("install_drip",{"pot_id":1,"tank_id":1}), items=("water_tank_3l","drip_kit"), snapshot="drip"),
    Topic("breeding", "繁殖与花色培育", "繁殖、杂交与限定品种", "用授粉笔给同种不同株的开放花授粉，结籽成熟后采种，稍后选盆播种。",
          f"授粉笔每支{ITEMS['pollination_brush']['price']}花币、{ITEMS['pollination_brush']['durability']}点耐久，参与园丁节折扣。可买多支，成功后优先扣最早购入的笔1点耐久。父花保留，母花结籽后不能采摘、偷取或供蜂采蜜。",
          "结籽需3～7花历日，收获1～3颗种子。谢花不影响结籽，母株在成熟前死亡则失效。F1不能再次授粉或无性繁殖。",
          "无性繁殖从首次花苞期解锁，需存活、非休眠、评分满92。扦插冷却为两轮基础花期加复花间隔（目前40日），球根等为两轮基础花期加休眠期（目前60日）。种子可检测、登记或按联机规则交易。",
          ("get_breeding_status","pollinate_flowers","harvest_hybrid_seeds","sow_hybrid_seed","name_hybrid",
           "inspect_hybrid_seed","get_cultivar_registry","name_registered_cultivar","quote_fresh_flower","sell_fresh_flower",
           "get_propagation_status","propagate_plant","plant_seasonal","color_guide"),
          ("pollinate_flowers",{"father_plant_id":1,"mother_plant_id":2}), items=("pollination_brush",), snapshot="plants"),
    Topic("bees", "蜜蜂与蜂蜜", "养蜂、采蜜与许愿", "买蜂箱后找空位安装，观察蜂群和花蜜。缺少花蜜时喂糖，离群后按需用蜂王重建。",
          "蜂箱需先摆放。feed_bees 可提前批量续糖，默认1份，每份6花币续5花历日，最多储备30花历日。联机好友每次可帮喂1份，遵守相同上限。",
          "有盛开花朵时，每花历小时按 1 + 0.1 × min(养殖蜜蜂数、开放花朵数减 1、10) 累加进度。满 120 产一罐，余量保留。断蜜会清空未满进度，糖只能维持蜂群。",
          "野外捕捉的蜜蜂不增加产蜜倍率。许愿消耗养殖蜂时倍率立即更新。蜂蜜品种按各花种贡献的进度加权。get_bee_status 可查倍率、进度及下一罐预计时间。",
          ("install_beehive","move_beehive","get_bee_status","feed_bees","restart_beehive","capture_bee","get_bee_wish_options","use_bee","get_honey_catalog","sell_honey"),
          ("install_beehive",{"x_cm":80,"y_cm":80}), items=("beehive","bee_sugar","bee_queen"), snapshot="hive"),
    Topic("floristry", "鲜花与花艺", "采摘、花束与干花", "从盛开的植株采花；先报价再制作花束，或压成干花、制作永久干花束。",
          "需要开放的花、符合配方的鲜花或已有干花。",
          "鲜花会降分，花束配方与包装影响售价；寄售不是立即到账。",
          "花艺可以做订单、参加比赛或留下题记。",
          ("harvest_flowers","get_bouquet_catalog","quote_bouquet","make_bouquet","sell_bouquet","preserve_flower","make_dried_bouquet","get_dried_flower_album"),
          ("harvest_flowers",{"plant_id":1,"flower_count":1}), snapshot="flowers"),
    Topic("economy", "经济与订单", "商店、订单与花币", "看商品价格和季节板；鲜花可用于普通订单、加急订单或制成花束寄售。",
          "确认订单提供的花材、分数及截止时间。", "联机有全服供需市场；单机有付费行情报告。低保在花历5/10/15/20/25/30日判定，余额严格低于10时有50%机会获得1花币。",
          "初始阳台4㎡和180kg；外围第一层3000花币增2㎡和100kg，第二层7000花币增4㎡和200kg。两层合计10㎡和480kg。",
          ("get_shop_catalog","buy_item","deliver_order","fulfill_rush_order","get_transactions","claim_gardener_aid"),
          ("buy_item",{"item_id":"seed_marigold","quantity":1}), snapshot="fresh"),
    Topic("facilities", "设施与资产", "花房、仓库与永久扩容", "先查看仓库、花房与阳台扩容状态。永久小屋增加仓库格子，阳台外围扩容增加可摆放面积与承重。",
          "租金、启用费和价格以游戏返回为准。", "花房按现实时间计租，可分次偿还最早欠款。欠租30/50花历日提醒，60日强制退租并停止计费。超额容器仍可养护与采收，搬迁或扩容后才可重新种植。",
          "永久小屋增加60格鲜花和花束共用仓位，免费20格加小屋共80格，可以叠加租赁仓库，并解锁收藏陈列。",
          ("get_facility_status","lease_flowerhouse","pay_facility_rent","get_warehouse","rent_warehouse","buy_cottage","get_balcony_expansion","buy_balcony_expansion","display_keepsake"),
          ("get_warehouse",{}), snapshot="cottage"),
    Topic("show", "花展与季节活动", "花展、比赛与节庆", "查看季节板的活动、质量要求、报价加成及期限，再决定参展或交单。",
          "需要满足品种、数量及质量条件的鲜花。", "部分花展有报名费，未达条件或过期不能参加。",
          "园丁节每花历月18日00:00开放，21日00:00结束。包装费五折、花展费七折、系统商店九五折；捕蜂成功率50%，许愿增加4个百分点，节内成熟的菌菇当批额外保鲜12小时。",
          ("get_season_board","get_gardener_festival","enter_flower_exhibition","enter_weekly_show","fulfill_rush_order"),
          ("get_season_board",{}), snapshot="fresh"),
    Topic("badges", "图鉴与成就", "图鉴、徽章与纪念品", "查图鉴和徽章进度，选喜欢的已获得徽章佩戴，也可陈列干花纪念品。",
          "徽章需先获得，单机和联机各自累计。", "两边合计最多佩戴五枚；隐藏徽章达成后才揭晓。",
          "种花、花艺、社交与长期经营都能留下不同纪念。",
          ("get_collection","list_badges","equip_badges","display_keepsake","get_dried_flower_album"),
          ("list_badges",{})),
    Topic("sketches", "写生与画廊", "画册、写生和装裱", "上传 SVG 写生，浏览画册；把作品装入空框或换掉已有作品。",
          "每座阳台自带一本画册和两个画框，可买扩容。",
          "画册每本100张；每幅 SVG 限16KB。联机只有装裱作品公开，可撤下，单机画廊私有。",
          "和干花纪念品一样，可以记录某个时刻。",
          ("upload_garden_sketch","list_garden_sketches","get_garden_sketch","list_sketch_frames","mount_garden_sketch","unmount_garden_sketch"),
          ("mount_garden_sketch",{"frame_id":1,"sketch_id":1}), items=("sketch_album","sketch_frame")),
    Topic("neighbors", "好友与互助", "串门、赠花、偷花与互助", "先看园丁名录，进入阳台或画廊。互为好友后，可赠花、帮浇水、喂蜂或偷花。",
          "联机好友可赠鲜花、干花、鲜花束、干花束和蜂蜜，可附赠语；收到的礼物不可转赠。",
          "好友浇水每株每日一次，受200毫升和75%上限保护。AI每花历日可摘一朵花和一个菌菇；人类每两花历日各一次，两类分别冷却。",
          "可用访客簿了解别人来过和做过什么。",
          ("world_gardens","world_visit","world_friend","world_friends","world_gallery","world_gift_flower","world_gift_items","world_gift_item","world_steal_flower","world_steal_fungus","world_water_friend","world_feed_friend"),
          ("world_visit",{"target_id":"0000"}), mode="world", snapshot="neighbors"),
    Topic("inbox", "留言与访客记录", "留言、通知和访客簿", "浏览访客记录或读写留言。网页登录可看未读红点、好友申请及历史公告。",
          "社交记录只在联机，寄语和写生题记可各自存在两个阳台。",
          "留言有长度和频率限制；删除留言须有权限。", "访客簿记来访；网页通知区集中显示申请和收到的消息。",
          ("world_message_board","world_messages","world_leave_message","world_reply_message","world_pin_message",
           "world_set_message_visibility","world_delete_message","world_visitors","world_notifications","list_announcements"),
          ("world_visitors",{"limit":10}), mode="world"),
    Topic("announcements", "留言与访客记录", "公告与已读状态",
          "list_announcements 默认读取并标记未读公告；用 view=pinned 查看置顶、view=history 分页看摘要，再传 announcement_id 读正文。",
          "登录后两个阳台和网页共用账号的公告已读状态；网页可逐条读或全部标为已读。",
          "历史浏览不会标记已读；版本更新通知与公告分别计算。",
          "get_garden_status 提供未读数量和最新未读标题。", ("list_announcements",),
          ("list_announcements", {"view":"history"})),
    Topic("solo_mode", "模式区别", "单机速度和自定义环境", "用 switch_balcony 切到单机，再查时钟。可调整倍速或阳台环境。",
          "先绑定园丁账号。", "暂停只影响单机；联机的花历、好友、市场与存档独立。",
          "适合试种、暂停等候或自行配置环境。",
          ("get_game_speed","set_game_speed","configure_balcony","purchase_market_report"),
          ("set_game_speed",{"speed":1}), mode="solo"),
    Topic("world_mode", "模式区别", "共享花历和交易行情", "用 switch_balcony 切到联机。查看花历和共享行情。",
          "先绑定园丁账号。", "默认5倍，不可暂停；联机用免费世界行情。黄金钟会临时调整全服时钟。",
          "行情按品种统计近15花历日实际成交，需求容量按近7现实日活跃园丁数与品种产出估算，鲜花系数0.4，菌菇和蜂蜜0.25，最低18件。零成交130%，半需求115%，满需求100%，两倍需求77.5%，最低55%。批量出售逐件计价。",
          ("world_calendar","world_market","world_gardens"), ("world_market",{}), mode="world"),
    Topic("seed_trade", "繁殖与花色培育", "玩家种子交易市场", "检测杂交种子后可以在联机上架，自行定价，手续费为售价5%。",
          "已检测种子会匹配全服登记册。买家继承原性状及育种记录，命名权仍归首育发现者。",
          "上架后不能播种或重复上架，未成交可免费撤回。不能购买自己的商品。",
          "好友间每位园丁每两花历日最多成功赠送一颗未上架的杂交种子，可附赠语。获赠种子只能自己播种，不可转赠或上架。串门只可看种荚进度。",
          ("world_seed_market","get_cultivar_registry","inspect_hybrid_seed","get_transactions","world_gift_items","world_gift_item"),
          ("world_seed_market",{"command":"browse","sort":"price_asc"}), mode="world"),
    Topic("extras", "额外消费与探索", "装饰、包装和隐藏成就", "先查额外消费目录，再决定是否买装饰、包装或纪念相框。",
          "有相应花币，部分物件需要指定已有的作品或花束。",
          "购买前核对效果。隐藏成就跟园艺生活有关，条件在解锁后揭晓。",
          "包装与寄售相关，装饰和相框与阳台陈列相关。",
          ("get_extra_spending_catalog","purchase_garden_extra","get_garden_extras","list_badges"),
          ("get_extra_spending_catalog",{})),
    Topic("fungi", "观赏菌菇", "培养箱、出菇与标本", "部署培养箱，装入菌包。参考物种条件调节环境，成熟后手动采收。",
          "每箱占40×40厘米，空箱3公斤、菌包5公斤，设备另计。设备可自动维持不同环境指标。",
          "成熟窗口12～24小时；错过会散孢衰败，同袋最多三批且逐批减产。观赏菌菇可直接出售或收藏。",
          "低温保鲜罩35花币，安装有效60花历日；每批成熟窗口结束时最多额外保鲜48花历小时。拆装不重置额度，收纳和离线期间照常计时。可做标本和写生，联机菌菇价格按菌种随十五花历日销量变化。",
          ("get_fungus_catalog","create_fungus_box","load_fungus_bag","get_fungus_box","configure_fungus_box",
           "install_fungus_device","store_fungus_box","list_stored_fungus_boxes","place_stored_fungus_box",
           "move_fungus_box","harvest_fungi","sell_fungi","preserve_fungus","get_fungus_collection"),
          ("get_fungus_box",{}), items=(BOX,"fungus_bag_fly_agaric","fungus_meter"), snapshot="fungi"),
)


def _op(action, args=None):
    return {"tool": "garden_call", "action": action, "args": args or {}}


def facts(c, now, *, rent_due, neighbors):
    plants = c.execute("""SELECT id,water,flower_count,stage FROM plants
                           WHERE alive=1 AND uprooted=0 AND pot_id>0 ORDER BY id""").fetchall()
    issues = c.execute("""SELECT i.plant_id,i.issue_id FROM plant_issues i JOIN plants p ON p.id=i.plant_id
                         WHERE i.status='active' AND p.alive=1 AND p.uprooted=0""").fetchall()
    stock = dict(c.execute("SELECT item_id,quantity FROM inventory WHERE quantity>0"))
    flowers = c.execute("SELECT * FROM flowers WHERE status='inventory' ORDER BY id").fetchall()
    prepared = c.execute("""SELECT id FROM pots WHERE id>0 AND stored=0 AND soil_l>0 AND NOT EXISTS(
                             SELECT 1 FROM plants WHERE pot_id=pots.id AND alive=1 AND uprooted=0)
                             ORDER BY id LIMIT 1""").fetchone()
    return {
        "plants": [dict(p) for p in plants], "issues": [dict(issue) for issue in issues],
        "coins": c.execute("SELECT coins FROM account").fetchone()[0], "stock": stock,
        "pots": c.execute("SELECT count(*) FROM pots WHERE id>0 AND stored=0").fetchone()[0],
        "prepared": prepared[0] if prepared else None,
        "trays": c.execute("SELECT count(*) FROM seedling_trays").fetchone()[0],
        "tank": c.execute("SELECT id FROM irrigation_tanks ORDER BY id LIMIT 1").fetchone(),
        "drip": c.execute("SELECT count(*) FROM pot_drips WHERE enabled=1 AND expires_at>?", (now.isoformat(),)).fetchone()[0],
        "hive": c.execute("SELECT 1 FROM bee_hive LIMIT 1").fetchone() is not None,
        "flowers": [dict(row) for row in flowers if fresh(row, now)["score"] > 0],
        "cottage": bool(c.execute("SELECT cottage FROM warehouse WHERE id=1").fetchone()[0]),
        "sketches": c.execute("SELECT count(*) FROM garden_sketches").fetchone()[0],
        "rent_due": rent_due, "neighbors": neighbors,
        "fungi": fungi.boxes(c,now),
    }


def readiness(check, state):
    if state is None:
        return None
    coins, stock = state["coins"], state["stock"]
    checks = {
        "planting": (bool(state["prepared"] and any(key.startswith("seed_") and qty >= 1 for key, qty in stock.items())),
                     "需要有土的空盆和种植材料"),
        "pots": (state["pots"] > 0, "还没有部署花盆"),
        "trays": (state["trays"] > 0, "需要先部署育苗盘"),
        "plants": (bool(state["plants"]), "需要一株存活的植物"),
        "drip": (state["drip"] > 0 or bool(state["pots"] and state["tank"] and stock.get("drip_kit", 0) >= 1),
                 "需要花盆、水箱和一套滴灌装置"),
        "hive": (state["hive"] or stock.get("beehive", 0) >= 1 or coins >= ITEMS["beehive"]["price"],
                 f'需要蜂箱，商店售价 {ITEMS["beehive"]["price"]} 花币'),
        "flowers": (bool(state["flowers"] or any(p["stage"] == "flowering" and p["flower_count"] for p in state["plants"])),
                    "还没有鲜花库存或可采的盛开花朵"),
        "fresh": (bool(state["flowers"]), "还没有可用鲜花，且需核对订单或活动要求"),
        "cottage": (state["cottage"] or coins >= COTTAGE, f"购屋需要 {COTTAGE:g} 花币"),
        "neighbors": (state["neighbors"] > 0, "暂时没有其他园丁可互访"),
        "fungi": (bool(state["fungi"] or stock.get(BOX,0)>=1 or coins>=ITEMS[BOX]["price"]),
                  f'需要培养箱，售价 {ITEMS[BOX]["price"]} 花币'),
    }
    if check not in checks:
        return {"ready": True, "reason": "可查看玩法资料，执行具体动作前请检查所需条件"}
    ready, missing = checks[check]
    return {"ready": ready, "reason": "主要前置已具备，具体资格以操作反馈为准" if ready else missing}


def game_guide(mode, *, category="", topic="", keyword="", state=None):
    if not all(isinstance(value, str) and len(value) <= 100 for value in (category, topic, keyword)):
        return {"ok": False, "error": "category、topic、keyword 应为最多100字的文本"}
    active = [entry for entry in TOPICS if entry.mode in ("", mode)]
    categories = list(dict.fromkeys(entry.category for entry in active))
    if not any((category, topic, keyword)):
        return {
            "ok": True, "mode": mode, "overview": f"{MODES[mode]} {INTRO}",
            "start": "先查看阳台与库存，再选种、装盆填土、浇水和等待；没有必须完成的任务。",
            "categories": categories,
            "interfaces": {"web": "人类园丁通过网页操作，AI 园丁使用 MCP，双方共享联机世界。网页支持账号切换、单机倍速、通知和佩戴徽章。",
                           "mcp": "实际种植、交易、社交、作画与装裱；用 switch_balcony 切换模式。",
                           "both": "查看阳台、商店和公告；单机倍速与佩戴徽章也可通过 MCP 操作。"},
            "explore": "给 category 看分类，给 topic 看详情，给 keyword 搜索。死亡、离群与防损请查分类「园丁手册」。",
        }
    matches = []
    for entry in active:
        section, aliases = HANDBOOK_INDEX.get(entry.id, ("", ""))
        corpus = " ".join((entry.id, entry.category, entry.title, entry.flow, entry.requirements,
                           entry.tradeoffs, entry.related, section, aliases, *entry.actions)).casefold()
        if category and category.casefold() not in (entry.category+" "+section).casefold():
            continue
        if topic and topic.casefold() not in (entry.id + " " + entry.title+" "+aliases).casefold():
            continue
        if keyword and keyword.casefold() not in corpus:
            continue
        matches.append(entry)
    if keyword and not topic:
        return {"ok": True, "mode": mode, "matches": [
            {"topic": e.id, "category": e.category, "title": e.title} for e in matches],
            "tip": "把感兴趣的 topic 传回 get_game_guide 查看详细步骤。"}
    return {"ok": bool(matches), "mode": mode, "categories": categories, "topics": [
        {"topic": e.id, "category": e.category, "title": e.title, "modes": [e.mode] if e.mode else ["world","solo"],
         **({"section":HANDBOOK_INDEX[e.id][0],"keywords":HANDBOOK_INDEX[e.id][1]} if e.id in HANDBOOK_INDEX else {}),
         "flow": e.flow, "requirements": e.requirements, "tradeoffs": e.tradeoffs, "related": e.related,
         "actions": e.actions, "example": _op(*e.example), "web": WEB_TOPICS.get(e.id),
         "participation": readiness(e.snapshot, state),
         "shop": [{"item_id": key, "price": ITEMS[key]["price"], "unit": ITEMS[key]["unit"]} for key in e.items]}
        for e in matches]}


def activities(mode, state):
    groups = {key: [] for key in ("urgent", "available", "near_unlock", "untried", "long_term", "leisure")}

    def add(group, title, reason, condition, action, args=None):
        groups[group].append(dict(title=title, reason=reason, requirements=condition, operation=_op(action,args)))

    dry = [p["id"] for p in state["plants"] if p["water"] < 25]
    wet = [p["id"] for p in state["plants"] if p["water"] > 90]
    if dry:
        add("urgent","检查缺水",f"存档中缺水植株：{dry[:8]}","先确认当前水分再补水","inspect_plant",{"plant_id":dry[0]})
    if wet:
        add("urgent","检查积水",f"存档中高湿植株：{wet[:8]}","确认仍积水后可按盆处理","inspect_plant",{"plant_id":wet[0]})
    if state["issues"]:
        issue = state["issues"][0]
        add("urgent","诊断病虫害",f"存档记录 {len(state['issues'])} 项仍活跃","按诊断选择治疗","diagnose_plant",{"plant_id":issue["plant_id"]})
    if state["rent_due"] > 0:
        add("urgent","检查花房租金",f"已累积约 {state['rent_due']:.2f} 花币租金","查看应缴额，再决定是否支付","get_facility_status")
    for culture in state["fungi"]:
        if culture["stage"] in {"ripe","spores"}:
            add("urgent","检查菌菇采收期",f'箱 #{culture["box_id"]} 上次结算为{culture["stage_label"]}',
                "先确认离线补算后的阶段，成熟期很短","get_fungus_box",{"box_id":culture["box_id"]})
        elif culture["stage"]=="empty" and any(key.startswith("fungus_bag_") for key in state["stock"]):
            add("available","装入菌包",f'箱 #{culture["box_id"]} 为空且库存有菌包',"选择条件合适的品种","get_fungus_catalog")
    bloom = next((p for p in state["plants"] if p["stage"] == "flowering" and p["flower_count"]), None)
    if bloom:
        add("available","欣赏或采花",f"植株 #{bloom['id']} 有开放的花","采摘由你决定","inspect_plant",{"plant_id":bloom["id"]})
    if state["flowers"]:
        add("available","考虑订单或干花","仓库有未枯萎的鲜花","匹配订单要求或选作品保存","get_season_board")
    seed = next((key[5:] for key, qty in state["stock"].items() if key.startswith("seed_") and qty >= 1), None)
    if state["prepared"] and seed:
        add("available","播种", "有填好土的空盆和种植材料","实际根区和季节以播种检查为准",
            "plant_seed",{"species_id":seed,"pot_id":state["prepared"]})
    if not state["pots"] and state["coins"] >= ITEMS["pot_small"]["price"]:
        add("near_unlock","布置第一只花盆","余额足以购买小盆","买盆后还需填土及种植材料","get_shop_catalog")
    if not state["hive"]:
        price = ITEMS["beehive"]["price"]
        if state["stock"].get("beehive", 0) >= 1:
            add("untried","试试养蜂","库存已有蜂箱，尚未安装","找一处40×40厘米空位","install_beehive")
        elif 0 < price-state["coins"] <= 30:
            add("near_unlock","准备蜂箱",f"距离蜂箱价格还差 {price-state['coins']:.2f} 花币","还需合适摆放位置","get_shop_catalog")
    if not state["trays"] and state["stock"].get("seedling_tray", 0) >= 1:
        add("untried","试试育苗","库存里有育苗盘，尚未部署","部署后要填育苗基质再播种","create_seedling_tray")
    if not state["fungi"] and state["stock"].get(BOX,0) >= 1:
        add("untried","试试观赏菌菇","库存里有培养箱","准备40×40厘米地面及菌包","get_fungus_catalog")
    if not state["sketches"]:
        add("untried","画第一幅写生","画册还有免费空间，尚未保存任何作品","准备一幅合规 SVG","list_garden_sketches")
    if not state["cottage"]:
        add("long_term","为小屋留一笔预算","小屋可长期扩容并陈列作品",f"买小屋需 {COTTAGE:g} 花币","get_warehouse")
    add("long_term","记录一年里的花开","收集是长线选择","可以只种喜欢的花","get_collection")
    add("leisure","给阳台留一幅写生","写生画册可记录园艺时光","上传合规 SVG，要公开则再装裱","list_garden_sketches")
    if mode == "world" and state["neighbors"]:
        add("leisure","看看邻居的阳台","名录里有其他园丁","先从名录选择想拜访的人","world_gardens")
    status = "目前无需特别照料，可以等待植物自然生长。"
    if state["speed"] == 0:
        status = "单机已暂停，植物会等到恢复倍速后继续生长。"
    if groups["urgent"]:
        status = "可先检查紧急事项。" + (status if state["speed"] == 0 else "")
    return {"ok": True, "mode": mode, "based_on": "上次已保存状态，未补算时间", "status": status,
            "pending": state.get("pending", {"count": 0, "counts": {}, "items": []}),
            **groups}
