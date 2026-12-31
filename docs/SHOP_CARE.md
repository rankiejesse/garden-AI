# 商店商品与养护

商店和库存的商品说明来自同一份用途目录。AI 可用 `get_shop_catalog`、`get_inventory` 查用途、效果、单位与必需参数，也可用 `garden_call(action="list_actions", args={"query":"商品名或编号"})` 搜索。网页商店和仓库可以展开说明。

| 商品组 | 使用与状态 |
| --- | --- |
| 长嘴浇水壶 | `water_with_can` 选择单盆或全阳台，计算目标和整盆用量。同盆扣一次耐久；`water_plant` 保留免费手动用量。 |
| 手压喷雾壶 | `mist_seedlings` 指定同盘的幼苗编号，按穴反馈实际补水。免费 `water_seedling` 仍可用。 |
| 支撑杆及攀爬架 | `install_plant_support`、`get_plant_support`、`remove_equipment`。杆按根计算；小架 60 cm、大架 120 cm，超过高度后支撑减弱。支架换装可设置 `replace=true`。 |
| 防护罩与滴灌设备 | `install_pot_cover`、`get_pot_equipment`、`remove_equipment`。更换罩可指定 `replace_item_id`。耗材拆除不返还；水箱需先解除滴灌连接。 |
| 检测仪与专业检测 | `inspect_soil_with_meter` 返回趋势、物种适配和建议。专业报告额外给轮作与病原信息；`get_soil_status` 保留免费读数。 |
| 缓释肥与铁肥 | `apply_solid_fertilizer` 按克用肥。缓释 NPK 在 25 个花历日内发放，可查剩余量。铁的效果受 pH 和品种影响。 |
| 吊盆 | `create_pot(hang_height_cm=…)` 部署悬挂层，旧吊盆继续留在原位置。悬挂仍占承重，并遮挡下方部分光照。 |
| 黄粘板 | `install_sticky_trap` 每盆消耗一片，一包十片，有效七日。旧未开封包保留，旧开封剩余使用次数按片迁移一次。 |
| 标签 | `assign_seedling_label` 标注幼苗；`label_garden_item` 支持成株、盆或育苗盘。编辑现有标签免费。 |
| 积水补救 | `loosen_soil`、`amend_soil`、`rescue_waterlogged_pot` 改善排水通气，急救可少量换土并会扰动根系。`flush_soil` 另用于淋洗盐分。 |

单机和联机共用这些养护动作，两个阳台各自保存状态。联机仍通过免费 `world_market` 查看行情；付费报告属于单机。蚯蚓养殖和堆肥留作独立玩法。
