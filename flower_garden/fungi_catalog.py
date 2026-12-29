"""Fictional ornamental culture parameters, independent of the flower catalog."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Fungus:
    name: str
    appearance: str
    color: str
    temperature: tuple[int, int]
    humidity: tuple[int, int]
    light: tuple[float, float]
    air: tuple[float, float]
    hours: tuple[int, int, int]
    window: int
    yields: tuple[int, int, int]
    price: float
    bag_price: int
    size_mm: tuple[int, int]


FUNGI = {
    "fly_agaric": Fungus("毒蝇伞","朱红伞盖与浅色斑点","#b8453c",(13,23),(67,86),(.08,.45),(.34,.72),(25,10,6),20,(5,3,2),2.0,8,(105,115)),
    "glow_mycena": Fungus("夜光小菇","纤细菌柄与浅绿微光","#a5d390",(17,25),(74,92),(.01,.23),(.28,.66),(29,8,5),16,(7,4,2),1.75,11,(32,64)),
    "blue_pinkgill": Fungus("霍氏粉褶菌","蓝染般的细伞与蓝柄","#426bb5",(12,21),(72,88),(.05,.34),(.40,.76),(31,10,6),14,(5,3,2),2.8,13,(44,78)),
    "hairy_cup": Fungus("毛杯菌","橙褐色杯形杯缘","#ba6438",(14,24),(64,84),(.10,.50),(.36,.80),(21,8,4),24,(6,4,2),1.6,8,(27,21)),
    "violet_coral": Fungus("紫珊瑚菌","淡紫色的分枝珊瑚形","#916ca5",(14,22),(71,88),(.04,.32),(.43,.74),(33,11,7),12,(5,3,2),3.15,15,(70,93)),
}

GROWTH_STAGES = {"mycelium":"菌丝扩张", "primordia":"原基形成", "fruiting":"快速出菇"}


def growth_preview(species_id):
    spec = FUNGI[species_id]
    return dict(milestone="首批成熟", total_game_hours=sum(spec.hours),
                stages=[dict(stage=stage, label=label, game_hours=hours)
                        for (stage, label), hours in zip(GROWTH_STAGES.items(), spec.hours)],
                harvest_window_game_hours=spec.window,
                assumptions="从装入菌包开始，假设环境与基质水分始终适宜，培养箱持续摆放。")


BOX = "fungus_box"
WIDTH_CM = 40
BOX_KG = 8
FRESH_COVER = "fungus_fresh_cover"
COVER_DAYS = 60
FRESH_HOURS = 48
DEVICES = {
    FRESH_COVER: ("菌菇低温保鲜罩",35,"preservation"),
    "fungus_meter": ("菌菇温湿度计",15,"meter"),
    "fungus_humidifier": ("菌菇加湿器",35,"humidity"),
    "fungus_thermostat": ("菌菇温控器",50,"temperature"),
    "fungus_fan": ("菌菇通风设备",30,"air"),
    "fungus_shade": ("菌菇遮光罩",10,"light"),
}

SHOP = {
    BOX: {"name":"观赏菌菇培养箱","kind":"fungus_box","price":40,"unit":"个"},
    **{f"fungus_bag_{key}": {"name":f"{spec.name}菌包","kind":"fungus_bag","price":spec.bag_price,
                           "unit":"包","fungus_species":key} for key, spec in FUNGI.items()},
    **{key: {"name":name,"kind":"fungus_device","price":price,"unit":"件","control":control}
       for key,(name,price,control) in DEVICES.items()},
}
