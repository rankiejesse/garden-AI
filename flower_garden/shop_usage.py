"""Canonical Chinese usage information shared by the shop and inventory."""

from . import fungi_catalog, lifecycle
from .catalog import ITEMS

GROUPS = {
    "fungus_box": ("安放观赏菌菇培养箱", ("create_fungus_box","get_fungus_box","store_fungus_box","place_stored_fungus_box"), "提供独立培养环境；收纳保留菌包及设备", "占40×40厘米，空箱3公斤，菌包另计5公斤；成熟批次收纳期间继续老化", "永久箱，每处部署一个"),
    "fungus_bag": ("接种观赏菌菇", ("load_fungus_bag","get_fungus_catalog","harvest_fungi"), "同包可分三批出菇", "须有培养箱，成熟后及时采收", "每次装入一包"),
    "fungus_device": ("安装菌菇设备", ("install_fungus_device","configure_fungus_box","remove_fungus_device","get_fungus_box"), "检测或自动改善一项箱内环境", "每箱每种一件，支持拆回，无自动采收", "永久设备，每箱每种一件"),
    "album": ("永久扩充写生画册", ("buy_item", "upload_garden_sketch", "list_garden_sketches"), "每本增加100幅容量", "每座阳台限购2本，原有免费画册保留，上传从第一本开始填", "购买后立即写入画册，不需要再安装"),
    "frame": ("装裱和展示写生画", ("list_sketch_frames", "mount_garden_sketch", "unmount_garden_sketch"), "每框展示一幅，可更换、可撤下，原画与画册容量照常", "每座阳台送2个，额外限购10个，联机访客只能看装裱作品", "永久画框，装裱不消耗"),
    "seed": ("播种育苗", ("plant_seed", "sow_seedling"), "发芽并长成对应植物", "需要有土的花盆或已填基质的育苗穴", "每次 1 包"),
    "cutting": ("栽种扦插苗", ("plant_seed",), "建立一株对应植物", "需要有土的花盆及根区空间", "每次 1 株"),
    "bulb": ("栽种球根", ("plant_seed",), "建立对应球根植株", "需要有土的花盆及根区空间", "每次 1 个"),
    "pot": ("布置花盆", ("create_pot", "fill_pot"), "提供可种植容积", "受位置、空间及承重限制", "每次部署 1 个"),
    "soil": ("填土及混土", ("fill_pot",), "按体积混合盆土性质", "不得超过盆容量", "按升"),
    "nutrient": ("根区施肥", ("apply_nutrient",), "补充植株营养并改变盆土养分", "过量增加盐分，促花液有条件与时限", "每瓶购入，按毫升使用"),
    "solid_fertilizer": ("整盆施肥", ("apply_solid_fertilizer",), "改变土壤养分或可用铁", "有土方可用，过量增加盐分", "整包装买入，按克使用"),
    "treatment": ("针对已诊断病虫害用药", ("treat_plant", "get_medicine_stock"), "降低对应病虫害严重度", "每瓶三次，未开封90日，开封最多14日", "按次"),
    "prevention": ("预防病虫害", ("apply_preventive_care",), "在有效期内降低对应新发风险", "不能治疗已有病虫害", "每次一剂"),
    "plant_support": ("支撑植株", ("install_plant_support", "get_plant_support", "remove_equipment"), "降低风损，攀爬架引导株型", "一株一件，超过架高后保护减弱", "每株一件"),
    "pot_cover": ("给盆内植株加防护", ("install_pot_cover", "get_pot_equipment", "remove_equipment"), "调节光照、低温或新发虫害风险", "一种罩同盆只装一件，可拆回换装", "每盆每种一件"),
    "water_tank": ("储存滴灌用水", ("install_water_tank", "refill_water_tank", "get_irrigation_status", "remove_equipment"), "向连接的滴灌装置供水", "容量有限，连接滴灌时须先解除连接才可回收", "每个水箱一件，补水按毫升"),
    "drip_kit": ("自动滴灌", ("install_drip", "configure_drip", "get_irrigation_status", "remove_equipment"), "湿度低于阈值时自动补水", "须有水箱，使用期五个花历月", "每盆一套"),
    "beehive": ("建立蜂群", ("install_beehive", "move_beehive", "get_bee_status"), "让蜜蜂采蜜、积累蜂蜜", "每园一个，须放在不重叠的位置", "每园一箱"),
    "bee_sugar": ("喂养蜂群", ("feed_bees",), "每份续五个花历日，可提前续喂", "须有活跃蜂群，最多储备30花历日；糖不参与产蜜", "按所选整数份数扣除"),
    "bee_queen": ("重建蜂群", ("restart_beehive",), "在已有蜂箱中恢复蜂群", "只用于离群后的蜂箱", "每次一只"),
    "trap": ("捕捉蕈蚊成虫", ("install_sticky_trap", "get_pot_equipment", "remove_equipment"), "降低盆内新发蕈蚊风险", "同盆不叠加，七个花历日后失效", "每包10片，每盆一片"),
    "amendment": ("改良盆土", ("amend_soil",), "提高排水与通气", "最多占盆土体积的20%，不够空间时不能添加", "按升"),
}

SPECIAL = {
    "fungus_fresh_cover": ("延长成熟菌菇的采收窗口", ("install_fungus_device","get_fungus_box","remove_fungus_device"),
        "正常成熟窗口结束后自动延长最多48花历小时，保留成熟度、品质和数量",
        "每箱一件，首次安装起有效60花历日；未到期可拆回换箱，离箱继续计时；同批最多延长一次，散孢后无法恢复", "每箱装一件，到期需更换"),
    "soil_seedling": ("填充育苗基质", ("fill_seedling_tray",), "为育苗穴提供无菌基质", "仅限育苗盘", "按升"),
    "shears": ("剪除受损枝叶", ("prune_plant",), "缓解符合条件的病害", "永久工具，每株遵守修剪冷却", "不消耗"),
    "pollination_brush": ("给阳台上的活花人工授粉", ("pollinate_flowers", "get_breeding_status", "harvest_hybrid_seeds"), "母本转入结籽，3～7个花历日后可收获1～3颗杂交种子", f"每支{ITEMS['pollination_brush']['durability']}点耐久，可持有多支，先用最早购入的笔。双亲须同种、不同株且正在开花", "每次成功扣1点，耗尽自动移除"),
    "seed_trait_analyzer": ("检查背包中杂交种子的性状", ("inspect_hybrid_seed", "get_cultivar_registry"), "提前揭晓花色、花型、香气及抗性并匹配登记册", "检测后才可在联机市场上架", "仪器永久使用，每颗消耗1份试剂"),
    "seed_trait_reagent": ("检测一颗未检测的杂交种子", ("inspect_hybrid_seed",), "记录检测结果并匹配品种", "需要种子性状检测仪，已检测种子无需再消耗", "每颗消耗1份"),
    "watering_can": ("设定目标湿度并批量浇灌", ("water_with_can", "water_plant"), "按差值自动补水，达标跳过", "默认75%，同盆只扣一次；手动逐株免费", "每实际浇灌一盆扣1点耐久"),
    "spray_bottle": ("给育苗穴雾化补水", ("mist_seedlings", "water_seedling"), "少量提高选中幼苗的基质水分", "单穴最多4毫升，一次最多12穴；免费单穴浇水仍可用", "永久工具，水免费"),
    "soil_meter": ("分析盆土与历史趋势", ("inspect_soil_with_meter", "get_soil_status"), "给出物种适配和修改建议", "仪器永久，免费基础读数仍保留", "不消耗"),
    "seedling_tray": ("部署及清理育苗盘", ("create_seedling_tray", "clean_seedling_tray", "get_seedling_tray_status"), "容纳72穴，可复用", "需要育苗基质", "部署一盘"),
    "seedling_dome": ("幼苗保湿", ("install_seedling_dome", "remove_seedling_dome"), "蒸发乘0.72", "每盘一个，可拆回", "安装一罩"),
    "plant_labels": ("给幼苗、成株或花盆命名", ("assign_seedling_label", "label_garden_item"), "记录名称或批次备注", "修改旧标签免费", "一包20枚，新标签一枚"),
    "plant_stakes": ("竖直支撑高株", ("install_plant_support", "get_plant_support", "remove_equipment"), "降低风损，不改变攀爬株型", "每套5根，拆下可回收", "每株一根"),
    "fertilizer_slow": ("分期补充氮磷钾", ("apply_solid_fertilizer", "get_soil_status"), "25个花历日内逐步释放", "重复施用会增加盐分", "每袋500克，按克使用"),
    "fertilizer_iron": ("补充可利用铁", ("apply_solid_fertilizer", "inspect_soil_with_meter"), "改善缺铁限制与黄化风险", "效果有上限，过量仍会升盐", "每瓶100克，按克使用"),
    "pot_hanging": ("部署低层或悬挂花盆", ("create_pot", "fill_pot"), "悬挂位置独立并影响下方光照", "仍受承重、边界和垂直净距限制", "部署一个"),
}


def usage(item_id, item, tools=None):
    purpose, actions, effects, limits, consumption = SPECIAL.get(item_id) or GROUPS[item["kind"]]
    entries = []
    for name in actions:
        tool = tools.get_tool(name) if tools else None
        entries.append({"action": name, "required": tool.parameters.get("required", []) if tool else []})
    return dict(purpose=purpose, use_actions=entries, effects=effects, limits=limits,
                purchase_unit=item["unit"], consumption_unit=consumption, implemented=True)


def product_growth(item):
    if species_id := item.get("species_id"):
        return lifecycle.growth_preview(species_id)
    if fungus_id := item.get("fungus_species"):
        return fungi_catalog.growth_preview(fungus_id)
    return None
