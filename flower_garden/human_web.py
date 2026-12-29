"""Web controls derived from the shared garden action schemas."""
from hashlib import sha256
import hmac
from html import escape
import json
import math
import re
import secrets
from urllib.parse import urlencode

from .catalog import ITEMS, SPECIES

GROUPS = (
    ("social", "邻居与市场", r"^world_"),
    ("fungi", "观赏菌菇", r"fung"),
    ("gallery", "写生与画框", r"sketch|frame|album|gallery"),
    ("bees", "蜜蜂与滴灌", r"bee|honey|drip|tank|irrigation|wish"),
    ("flowers", "鲜花、花束与订单", r"flower|bouquet|order|fair|show|consign|dried"),
    ("seedlings", "育苗与育种", r"seedling|hybrid|breed|propagat|cultivar|cutting|pollinat"),
    ("plants", "花盆、植株与养护", r"plant|pot|soil|water|fertil|prun|pest|treat|diagnos|seed"),
    ("assets", "商店、库存与资产", r"."),
)
PLACEMENT = {"create_pot", "create_fungus_box", "install_beehive", "move_beehive"}

CONFIRM = re.compile(r"^(buy_|purchase_|rent_|pay_|lease_|delete_|discard_|uproot_|sell_|cancel_|remove_|dismantle_|replace_|preserve_|transfer_|fulfill_|submit_|consign_|clear_wilted|clean_seedling|enter_|deliver_|amend_|world_(delete|gift|steal))")
FIELD_NAMES = {
    "item_id": "商品", "species_id": "品种", "plant_id": "植株", "pot_id": "花盆",
    "quantity": "数量", "amount": "数量", "target_id": "园丁编号或昵称", "x_cm": "横向位置（厘米）",
    "y_cm": "纵向位置（厘米）", "title": "标题", "note": "题记", "svg": "SVG 原图",
    "box_id": "菌菇箱", "dedication": "寄语", "body": "留言", "speed": "倍速", "action": "操作",
    "temperature": "温度", "humidity": "湿度", "light": "光照", "air": "通风",
    "amount_ml": "水量（毫升）", "soil_l": "土量（升）", "water_ml": "水量（毫升）", "flower_id": "鲜花编号", "harvest_id": "采收批次",
}
ACTION_NAMES = {
    "buy_item": "购买商品", "get_inventory": "查看库存", "create_pot": "摆放花盆",
    "fill_pot": "填土", "plant_seed": "播种", "water_plant": "给植株浇水", "fertilize_plant": "施肥",
    "upload_garden_sketch": "上传或绘制写生", "world_friend": "处理好友关系",
    "world_friends": "查看好友及申请", "world_visit": "串门", "world_market": "查看世界市场",
}
GROUP_FEATURES = {
    "plants": ("摆盆、播种与日常照料", ("create_pot", "fill_pot", "plant_seed", "water_plant")),
    "assets": ("买物资、查库存与账目", ("buy_item", "get_inventory", "get_transactions")),
    "fungi": ("查看培养箱、调节环境与采收", ("get_fungus_box", "create_fungus_box", "load_fungus_bag", "harvest_fungi")),
    "seedlings": ("从育苗到移栽与繁殖", ("sow_seedling", "get_seedling_status", "transplant_seedling")),
    "bees": ("管理蜂箱和自动滴灌", ("get_bee_status", "feed_bees", "get_irrigation_status")),
    "flowers": ("采花、插花与完成订单", ("harvest_flowers", "make_bouquet", "get_bouquet_catalog")),
    "gallery": ("画一幅写生或布置画廊", ("upload_garden_sketch", "list_garden_sketches", "list_sketch_frames")),
    "social": ("串门、交友或查询行情", ("world_visit", "world_friends", "world_market")),
}
QUICK_HINTS = {"buy_item": "挑选种子、花盆和养护用品", "create_pot": "从库存选盆并放到阳台",
               "plant_seed": "选花盆和种子", "water_plant": "选一株植物补水"}

ACTION_NAMES.update({
    "apply_nutrient": "给植株施肥", "water_with_can": "用水壶浇水", "inspect_plant": "查看植株",
    "get_inventory": "查看库存", "get_transactions": "查看交易流水", "get_fungus_box": "查看培养箱",
    "create_fungus_box": "摆放培养箱", "load_fungus_bag": "装入菌包", "harvest_fungi": "采收菌菇",
    "get_seedling_status": "查看幼苗", "sow_seedling": "在育苗盘播种", "transplant_seedling": "移栽幼苗",
    "get_bee_status": "查看蜂箱", "feed_bees": "喂蜜蜂", "get_irrigation_status": "查看滴灌",
    "harvest_flowers": "采收鲜花", "make_bouquet": "制作花束", "get_bouquet_catalog": "查看花束配方",
    "list_garden_sketches": "打开写生画册", "list_sketch_frames": "查看画框",
})
FIELD_NAMES.update({"label": "标签", "ok": "状态", "coins": "花币", "error": "原因",
                    "cost": "花费", "stage": "阶段", "name": "名称", "balance": "余额",
                    "balance_after": "剩余花币", "price": "价格", "added_l": "新增土量（升）"})

CSS = """<style>
.play{max-width:1050px;margin:auto;color:var(--ink)}
.play a{color:#285b43}.play p{margin:.45rem 0;color:#4e6557}
.play-header,.play-bar,.play-links{display:flex;align-items:center;gap:.65rem;flex-wrap:wrap}
.play-header{justify-content:space-between;margin:1.15rem 0 .9rem}.play-header a,.play-links a{font-size:.94rem}
.play-switch{display:flex;gap:4px;padding:4px;background:#e9eee6;border-radius:10px}
.play-switch a{padding:.48rem .8rem;text-decoration:none;border-radius:7px}
.play-switch a[aria-current]{background:#fff;font-weight:700}
.play-bar{justify-content:space-between;margin:1rem 0}.play-search{display:flex;gap:.55rem;flex:1;max-width:32rem}
.play-search input{flex:1;min-width:0}.play-search button{white-space:nowrap;margin:0;padding:.58rem .85rem;align-self:center}
.play h1{margin:.5rem 0;font-size:clamp(1.65rem,4vw,2.35rem)}
.play h2{margin:.2rem 0 .75rem;color:var(--ink);font-size:1.2rem}
.play-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:.7rem}
.play-tile,.play-panel{border:1px solid #dce5da;border-radius:12px;background:#fffdf7;padding:1rem;min-width:0}
.play-tile a{display:block;text-decoration:none}.play-tile a:hover{text-decoration:underline}
.play-tile b{display:block;font-size:1rem;overflow-wrap:anywhere}.play-tile small{display:block;line-height:1.5;color:#4e6557;margin-top:.32rem}
.play-panel{max-width:780px;padding:clamp(1rem,3vw,1.6rem);margin:1rem 0}
.play>section{display:block}.play>details>summary{font-weight:700;margin-bottom:.65rem}.play-feature{margin:1.3rem 0}.play-panel details{margin-top:.85rem}
.play label{display:block;font-weight:600}.play input,.play textarea,.play select{max-width:100%;box-sizing:border-box}
.play :is(.fields,.play-extra) :is(input,textarea,select){width:100%;display:block;margin-top:.32rem}
.play :is(input,textarea,select){border:1px solid #9eb5a5;border-radius:8px;background:#fff;padding:.58rem;color:inherit;font:inherit}
.play textarea{min-height:5rem}.play fieldset{min-width:0;border:0;padding:0;margin:1rem 0}
.play .fields{display:grid;gap:.9rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr))}
.play .wide{grid-column:1/-1}.play .form-actions{border-top:1px solid #e3eae1;margin-top:1rem;padding-top:.8rem;display:flex;align-items:center;gap:.85rem}
.play-status{padding:.75rem;background:#eaf2e9;border-radius:8px;margin-bottom:.75rem}.play-status.error{background:#f7eae3;color:#743c28}
.play dl{display:grid;grid-template-columns:minmax(5rem,auto) 1fr;gap:.35rem .85rem;overflow-wrap:anywhere}
.play dt{font-weight:600}.play dd{margin:0;min-width:0}.play dd dl{grid-template-columns:1fr}
.play-list{display:grid;gap:.45rem;padding:0;list-style:none}.play-list li{border-bottom:1px solid #e3eae1;padding:.5rem 0}
.play-list small{display:block}.play-canvas{display:block;width:100%;max-width:520px;touch-action:none;background:#faf6e7;border:1px solid #dce5da;border-radius:10px;margin:.65rem 0}
.placement{margin:1rem 0}.placement-board{position:relative;width:min(100%,450px);aspect-ratio:1/1;
  background-color:#edf2e8;background-image:linear-gradient(#d9e3d7 1px,transparent 1px),linear-gradient(90deg,#d9e3d7 1px,transparent 1px);
  background-size:10% 10%;border:2px solid #668a70;border-radius:10px;overflow:hidden;cursor:crosshair}
.placement-mark{position:absolute;display:grid;place-items:center;pointer-events:none;overflow:hidden;
  font-size:clamp(.55rem,2vw,.82rem);border:1px solid #80957c;border-radius:6px;background:#d1dbc8;color:#274733}
.placement-mark[data-kind=hive]{background:#ead9a4}.placement-mark[data-kind=fungus]{background:#e1d4e8}
.placement-mark.preview{background:#f5f9de;border:2px solid #3e7955;z-index:1}
.placement-mark.invalid{background:#f6d9cb;border-color:#9a422c}
.play :focus-visible{outline:2px solid #285b43;outline-offset:3px}
@media(min-width:920px){.play-feature .play-grid{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:560px){.play-bar,.play-search{width:100%;max-width:none}.play-header{align-items:flex-start}.play-grid{grid-template-columns:1fr 1fr}.play-tile{padding:.72rem}}
</style>"""


def category(action):
    return next(key for key, _, pattern in GROUPS if re.search(pattern, action))


def back_url(mode):
    return "/solo" if mode == "solo" else "/"


def sign(session, *parts):
    payload = json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode()
    return hmac.new(session.encode(), payload, sha256).hexdigest()


def match(session, signature, *parts):
    return hmac.compare_digest(sign(session, *parts).encode(), signature.encode())


def kind(schema):
    variants = [option for option in schema.get("anyOf", [schema]) if option.get("type") != "null"]
    if any(option.get("type") == "string" for option in variants):
        return "string"
    return variants[0].get("type", "object") if variants else "string"


def parse_values(schema, fields):
    values = {}
    for key, definition in schema.get("properties", {}).items():
        if key in {"request_id", "player_key", "confirm"}:
            continue
        raw = fields.get("arg_" + key, "")
        if not raw and key not in schema.get("required", []):
            continue
        typ = kind(definition)
        try:
            if typ == "array" and not raw.lstrip().startswith("[") and definition.get("items", {}).get("type") == "integer":
                raw = "[" + ",".join(part.strip() for part in re.split(r"[,，\s]+", raw) if part.strip()) + "]"
            values[key] = (
                raw if typ == "string" else int(raw) if typ == "integer" else float(raw) if typ == "number"
                else {"true": True, "false": False}[raw] if typ == "boolean" else json.loads(raw)
            )
            if typ == "number" and not math.isfinite(values[key]):
                raise ValueError("non-finite input")
        except (ValueError, KeyError):
            raise ValueError(f"{FIELD_NAMES.get(key, key)}的输入格式有误。") from None
    if "confirm" in schema.get("properties", {}):
        values["confirm"] = True
    return values


def label(action, entry):
    return ACTION_NAMES.get(action, re.split(r"[；。！：\n]", entry["description"], 1)[0] or action)


def field(key, schema, required, context):
    value = str(context.get(key, schema.get("default", "")))
    value = "" if value == "None" else value
    name = "arg_" + key
    attrs = f'name="{name}" id="{name}"' + (" required" if required else "")
    heading = escape(FIELD_NAMES.get(key, key))
    typ = kind(schema)
    options = schema.get("enum", [])
    if key == "action" and context.get("_action") == "world_friend":
        options = ["request", "accept", "remove"]
    if typ == "boolean":
        options = ["true", "false"]
        value = value.lower()
    choices = context.get("_choices", {}).get(key, {})
    if key in {"item_id", "soil_item_id"}:
        choices = {item_id: item["name"] for item_id, item in ITEMS.items()
                   if key == "item_id" or item["kind"] == "soil"}
    if key == "species_id" and context.get("_action") != "load_fungus_bag":
        choices = {item_id: item["name"] for item_id, item in SPECIES.items()}
    if key == "species_id" and context.get("_action") == "load_fungus_bag":
        from .fungi_catalog import FUNGI
        choices = {item_id: item.name for item_id, item in FUNGI.items()}
    action = context.get("_action", "")
    item_kind = {"create_pot": "pot", "install_fungus_device": "fungus_device",
                 "remove_fungus_device": "fungus_device", "install_water_tank": "tank"}.get(action)
    if key == "item_id" and item_kind:
        filtered = {item_id: title for item_id, title in choices.items()
                    if ITEMS[item_id]["kind"] == item_kind}
        choices = filtered or choices
    if key in {"item_id", "soil_item_id"}:
        inventory = context.get("_inventory", {})
        choices = {item_id: (
            f'{title} · {ITEMS[item_id]["price"]:g} 花币/{ITEMS[item_id]["unit"]}' if action == "buy_item"
            else f"{title} · 库存 {inventory[item_id]:g}" if inventory.get(item_id, 0) else title
        ) for item_id, title in choices.items()}
    select_choices = (key in {"item_id", "soil_item_id", "species_id"} or
                      (key in {"pot_id", "plant_id", "box_id", "flower_id"} and not action.startswith("world_")))
    if choices and select_choices:
        if value and value not in {str(option) for option in choices}:
            choices = {**choices, value: value}
        opts = "".join(f'<option value="{escape(str(option))}" {"selected" if str(option) == value else ""}>'
                       f'{escape(str(title))}</option>' for option, title in choices.items())
        control = f'<select {attrs}><option value="">请选择{heading}</option>{opts}</select>'
    elif options:
        names = {"request": "发送申请", "accept": "接受申请", "remove": "解除好友", "true": "是", "false": "否"}
        opts = "".join(f'<option value="{escape(str(opt))}" {"selected" if str(opt) == value else ""}>'
                       f'{escape(names.get(str(opt), str(opt)))}</option>' for opt in options)
        control = f'<select {attrs}><option value="">请选择</option>{opts}</select>'
    elif typ in {"array", "object"} or key in {"svg", "note", "body", "dedication"}:
        placeholder = ("输入编号，如 1，2，3" if schema.get("items", {}).get("type") == "integer"
                       else "请输入列表，例如 [1, 2]") if typ == "array" else ""
        control = f'<textarea {attrs} placeholder="{placeholder}">{escape(value)}</textarea>'
        if key == "svg":
            control += '<label>选择 SVG 文件 <input type="file" id="sketch-file" accept=".svg,image/svg+xml"></label>'
            control += '<canvas id="sketch-pad" width="520" height="320" class="play-canvas" aria-label="写生画板"></canvas><button type="button" id="clear-sketch">清空画板</button>'
    else:
        input_type = "number" if typ in {"integer", "number"} else "text"
        step = ' step="any"' if typ == "number" else ""
        control = f'<input {attrs} type="{input_type}"{step} value="{escape(value)}" list="{name}-options">'
        if choices:
            control += f'<datalist id="{name}-options">' + "".join(
                f'<option value="{escape(str(key))}">{escape(str(title))}</option>' for key, title in choices.items()
            ) + "</datalist>"
    wide = ' class="wide"' if key in {"svg","body","note","dedication"} else ""
    if key == "svg":
        return f'<div{wide}><label for="{name}">{heading}</label>{control}</div>'
    return f'<label{wide} for="{name}">{heading}{control}</label>'


def operation_url(mode, **params):
    return "/play?" + urlencode({"mode": mode, **params})


def play_header(mode):
    tabs = "".join(f'<a href="{escape(operation_url(key))}" {"aria-current=page" if mode == key else ""}>{title}</a>'
                   for key, title in (("world", "联机"), ("solo", "单机")))
    return (f'<header class="play-header"><a href="{back_url(mode)}">‹ 返回阳台</a>'
            f'<nav class="play-switch" aria-label="选择阳台">{tabs}</nav></header>')


def action_tiles(mode, keys, catalog, *, compact=False):
    cards = []
    for key in keys:
        if key in catalog:
            entry = catalog[key]
            title = label(key, entry)
            description = QUICK_HINTS.get(key, entry["description"]) if compact else entry["description"]
            detail = f'<small>{escape(description[:80])}{"…" if len(description)>80 else ""}</small>' if title != description else ""
            cards.append(f'<article class="play-tile"><a href="{escape(operation_url(mode, action=key))}">'
                         f'<b>{escape(title)}</b>{detail}</a></article>')
    return '<div class="play-grid">' + "".join(cards) + '</div>'


def placement_map(action, context):
    layout = context.get("_layout", {"side": 150, "objects": []})
    sizes = {key: info["footprint_cm2"] ** .5 for key, info in ITEMS.items() if info["kind"] == "pot"}
    data = escape(json.dumps({**layout, "action": action, "sizes": sizes}, ensure_ascii=False))
    return (
        '<div class="placement"><h2>选择摆放位置</h2>'
        '<p id="placement-guide">点击平面图上的空位。用键盘时可按方向键移动，再按 Enter 选定。</p>'
        f'<div class="placement-board" tabindex="0" role="group" aria-label="阳台平面图" '
        f'aria-describedby="placement-guide placement-status" data-placement="{data}"></div>'
        '<p id="placement-status" role="status">尚未选定位置。</p>'
        '<noscript><p>请启用 JavaScript 后在平面图上选位置。</p></noscript>'
        + hidden(arg_x_cm=str(context.get("x_cm", "")), arg_y_cm=str(context.get("y_cm", "")))
        + '</div>'
    )


def screen(mode, catalog, session, *, group="", action="", query="", context=None, error=""):
    header = play_header(mode)
    groups = {key: name for key, name, _ in GROUPS if any(category(item) == key for item in catalog)}
    if not action:
        search = (f'<form class="play-search" action="/play"><input type="hidden" name="mode" value="{mode}">'
                  f'<input name="q" aria-label="搜索玩法" placeholder="搜索浇水、蜂箱、订单…" value="{escape(query)}" maxlength="80">'
                  '<button>搜索</button></form>')
        if group or query:
            keys = [key for key, entry in catalog.items() if
                    (not group or category(key) == group) and
                    (not query or query.casefold() in f'{key} {label(key, entry)} {entry["description"]}'.casefold())]
            title = "搜索结果" if query else groups.get(group, "玩法操作")
            featured = [key for key in GROUP_FEATURES.get(group, ("", ()))[1] if key in keys]
            keys = featured + [key for key in keys if key not in featured]
            body = action_tiles(mode, keys, catalog) if keys else '<p>没有匹配的操作。试试其他关键词。</p>'
            return (header + f'<div class="play-bar"><a href="{escape(operation_url(mode))}">全部分类</a>{search}</div>'
                    f'<h1>{title}</h1>{body}')
        home_actions = ("buy_item", "create_pot", "plant_seed", "water_plant")
        cards = "".join(f'<article class="play-tile"><a href="{escape(operation_url(mode, group=key))}">'
                        f'<b>{groups[key]} ›</b><small>{description}</small></a></article>'
                        for key, (description, _) in GROUP_FEATURES.items() if key in groups)
        return (header + f'<div class="play-bar"><h1>阳台操作</h1>{search}</div>'
                f'<details class="play-feature" data-fold="quick" open><summary>常用操作</summary>{action_tiles(mode, home_actions, catalog, compact=True)}</details>'
                f'<details data-fold="groups" open><summary>玩法分类</summary><div class="play-grid">{cards}</div></details>')
    entry = catalog[action]
    schema = entry["parameters"]
    required = schema.get("required", [])
    context = {**(context or {}), "_action": action}
    title = label(action, entry)
    fields, extra = [], []
    for key, definition in schema["properties"].items():
        if key in {"request_id", "player_key", "confirm"} or (action in PLACEMENT and key in {"x_cm", "y_cm"}):
            continue
        rendered = field(key, definition, key in required, context)
        if key in {"x_cm", "y_cm", "hang_height_cm", "limit", "offset", "before_id"} and key not in required:
            extra.append(rendered)
        else:
            fields.append(rendered)
    advanced = (f'<details><summary>更多设置</summary><fieldset class="fields">{"".join(extra)}</fieldset></details>'
                if extra else "")
    nonce = secrets.token_hex(16)
    token = sign(session, "play", mode, action, nonce)
    group = category(action)
    message = f'<p class="play-status error" role="alert">{escape(error)}</p>' if error else ""
    help_text = f'<p>{escape(entry["description"])}</p>' if title != entry["description"] else ""
    placement = placement_map(action, context) if action in PLACEMENT else ""
    return (header + f'<a href="{escape(operation_url(mode, group=group))}">‹ {groups[group]}</a>'
            f'<article class="play-panel"><h1>{escape(title)}</h1>{help_text}{message}'
            f'<form method="post" action="/play">{hidden(mode=mode, action=action, nonce=nonce, token=token)}'
            f'<fieldset class="fields">{"".join(fields)}</fieldset>{advanced}{placement}'
            f'<div class="form-actions"><button {"disabled data-place-submit" if placement else ""}>{"检查并继续" if CONFIRM.search(action) else escape(ACTION_NAMES.get(action, "执行"))}</button>'
            f'<a href="{back_url(mode)}">取消</a></div></form></article>'
            + ('<script src="/sketch-pad.js" defer></script>' if action == "upload_garden_sketch" else ""))


def hidden(**fields):
    return "".join(f'<input type="hidden" name="{key}" value="{escape(value)}">' for key, value in fields.items())


def confirmation(mode, action, nonce, session, values, entry):
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    signature = sign(session, "confirm", mode, action, nonce, payload)
    shown = dict(values)
    item = ITEMS.get(values.get("item_id"))
    if item:
        shown["item_id"] = item["name"]
    if action == "buy_item" and item:
        shown["cost"] = f'{item["price"] * values.get("quantity", 1):g} 花币'
    return (play_header(mode) + f'<article class="play-panel"><h1>确认{escape(label(action, entry))}</h1>{display(shown)}'
            f'<form method="post" action="/play">{hidden(mode=mode, action=action, nonce=nonce, payload=payload, token=signature)}'
            f'<button>确认执行</button> <a href="{escape(operation_url(mode, action=action))}">取消</a></form></article>')


def result_screen(mode, action, result):
    def link(operation, title, **params):
        return f'<a href="{escape(operation_url(mode, action=operation, **params))}">{title}</a>'
    nav = f'<a href="{escape(operation_url(mode))}">更多操作</a>{link(action, "再次操作")}'
    if action == "get_inventory":
        rows = "".join(f'<li><b>{escape(item.get("name", item["item_id"]))}</b>'
                       f' · {item["quantity"]:g} {escape(ITEMS.get(item["item_id"], {}).get("unit", ""))}'
                       f'<small>{escape(item.get("purpose", ""))}</small></li>' for item in result)
        return (play_header(mode) + f'<article class="play-panel"><h1>库存</h1><nav class="play-links">'
                f'{link("buy_item", "购买商品")}</nav>'
                + (f'<ul class="play-list">{rows}</ul>' if rows else "<p>库存还是空的。</p>") + '</article>')
    if action == "world_market":
        rows = "".join(f'<li><b>{escape(item["name"])}</b> · {item["market_price"]:g} 花币'
                       f'<small>近{result["window_flower_days"]}个花历日售出 {item["sold_last_15_days"]:g} 件</small></li>'
                       for item in result.get("items", []))
        return (play_header(mode) + '<article class="play-panel"><h1>世界市场</h1>'
                f'<ul class="play-list">{rows}</ul></article>')
    links = []
    if action == "world_visit" and result.get("ok"):
        target = result["player_id"]
        links.extend(link(key, title, target_id=target) for key, title in (
            ("world_friend", "好友申请"), ("world_leave_message", "留言"),
            ("world_gift_flower", "赠花"), ("world_feed_friend", "帮忙喂蜂")))
        links.append(f'<a href="/gallery/{escape(target)}">欣赏画廊</a>')
        for plant in result["plants"]:
            links.extend((link("world_water_friend", f'给植株 #{plant["id"]} 浇水', target_id=target, plant_id=plant["id"]),
                          link("world_steal_flower", f'摘植株 #{plant["id"]} 的花', target_id=target, plant_id=plant["id"])))
        for box in result["fungi"]:
            links.append(link("world_mist_fungus_friend", f'给培养箱 #{box["box_id"]} 补水',
                              target_id=target, box_id=box["box_id"]))
    if action == "world_friends":
        links.extend(link("world_friend", f'接受 {escape(friend["name"])} 的申请',
                          target_id=friend["player_id"], action_value="accept")
                     for friend in result.get("friends", []) if friend["status"] == "received")
    result_values = result if isinstance(result, dict) else {}
    next_operations = {
        "create_pot": (("fill_pot", "给新花盆填土", "pot_id"),),
        "fill_pot": (("plant_seed", "在这盆播种", "pot_id"),),
        "plant_seed": (("water_plant", "给新苗浇水", "plant_id"),),
        "create_fungus_box": (("load_fungus_bag", "装入菌包", "box_id"),),
        "harvest_fungi": (("sell_fungi", "出售本批菌菇", "harvest_id"),),
        "upload_garden_sketch": (("mount_garden_sketch", "装裱这幅画", "sketch_id"),),
    }
    for operation, title, key in next_operations.get(action, ()):
        if key in result_values:
            links.append(link(operation, title, **{key: result_values[key]}))
    failed = result_values.get("ok") is False
    headline = result_values.get("error", "操作未完成") if failed else "操作完成"
    details = {key: value for key, value in result_values.items() if key not in {"ok", "error"}}
    if not isinstance(result, dict):
        details = result
    return (play_header(mode) + f'<article class="play-panel"><h1>{escape(ACTION_NAMES.get(action, "操作结果"))}</h1>'
            f'<p role="status" class="play-status{" error" if failed else ""}">{escape(str(headline))}</p>'
            f'<nav class="play-links">{nav}{"".join(links)}</nav>'
            + (f'<details{" open" if action.startswith(("get_", "list_", "world_")) else ""}>'
               f'<summary>查看详情</summary>{display(details)}</details>' if details else "") + '</article>')


def display(value, field=None):
    if isinstance(value, dict):
        return "<dl>" + "".join(f"<dt>{escape(FIELD_NAMES.get(k, k))}</dt><dd>{display(v,k)}</dd>" for k, v in value.items()) + "</dl>"
    if isinstance(value, list):
        return "<ul>" + "".join(f"<li>{display(v)}</li>" for v in value) + "</ul>"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value,str) and field in {"stage","next_stage"}:
        from .dashboard import STAGES
        from .fungi import STAGES as FUNGUS_STAGES
        nursery={"cotyledon":"子叶期","true_leaves":"真叶期","ready_to_harden":"待炼苗",
                 "hardening":"炼苗中","transplant_ready":"可移栽","empty":"空箱"}
        return STAGES.get(value) or FUNGUS_STAGES.get(value) or nursery.get(value,"未知阶段")
    if isinstance(value,str) and field == "status":
        states={"active":"生效中","inactive":"未启用","failed":"已失败","transplanted":"已移栽",
                "discarded":"已丢弃","listed":"寄售中","inventory":"在库","sold":"已售出","spoiled":"已枯萎",
                "pending":"待处理","friends":"已是好友","received":"收到申请","sent":"已发申请","removed":"已移除",
                "expired":"已到期","ready":"就绪","empty_tank":"水箱缺水","disabled":"已停用"}
        return states.get(value,"未知状态")
    return escape(str(value)) if value is not None else "—"


SKETCH_JS = """
const canvas = document.querySelector('#sketch-pad');
const text = document.querySelector('#arg_svg');
const ctx = canvas.getContext('2d');
const paths = [];
let path = null;
function point(event) {
  const bounds = canvas.getBoundingClientRect();
  return [(event.clientX-bounds.left)*canvas.width/bounds.width,
          (event.clientY-bounds.top)*canvas.height/bounds.height].map(Math.round);
}
canvas.addEventListener('pointerdown', event => {
  canvas.setPointerCapture(event.pointerId);
  path = [point(event)];
  paths.push(path);
});
canvas.addEventListener('pointermove', event => {
  if (!path) return;
  const next = point(event);
  ctx.strokeStyle = '#336b50';
  ctx.lineWidth = 3;
  ctx.lineCap = 'round';
  ctx.beginPath();
  ctx.moveTo(...path.at(-1));
  ctx.lineTo(...next);
  ctx.stroke();
  path.push(next);
});
function finish() {
  if (!path) return;
  path = null;
  text.value = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 520 320">' +
    paths.filter(points => points.length > 1).map(points =>
      '<polyline fill="none" stroke="#336b50" stroke-width="3" points="' +
      points.map(p => p.join(',')).join(' ') + '"/>').join('') + '</svg>';
}
canvas.addEventListener('pointerup', finish);
canvas.addEventListener('pointercancel', finish);
document.querySelector('#clear-sketch').addEventListener('click', () => {
  paths.length = 0; ctx.clearRect(0, 0, canvas.width, canvas.height); text.value = '';
});
document.querySelector('#sketch-file').addEventListener('change', async event => {
  const file = event.target.files[0];
  if (file && file.size <= 1000000) text.value = await file.text();
});
"""

GARDEN_UI_JS = """
(() => {
  let root = document.querySelector('[data-ui-scope]');
  function bindPreferences(root) {
    const key = 'garden-ui-v1/' + root.dataset.uiScope;
    let state = {};
    try { state = JSON.parse(localStorage.getItem(key) || '{}') || {}; } catch {}
    const save = () => { try { localStorage.setItem(key, JSON.stringify(state)); } catch {} };
    for (const panel of root.querySelectorAll('details[data-fold]')) {
      const id = panel.dataset.fold;
      if (typeof state[id] === 'boolean') panel.open = state[id];
      panel.addEventListener('toggle', () => { state[id] = panel.open; save(); });
    }
    const compact = root.querySelector('#compact-pots');
    if (compact) {
      compact.checked = state.compact === true;
      compact.addEventListener('change', () => { state.compact = compact.checked; save(); });
    }
  }
  if (root) bindPreferences(root);

  if (root?.dataset.dashboardRefresh) {
    let lastInteraction = performance.now();
    for (const event of ['pointerdown','keydown','input','scroll','submit']) {
      window.addEventListener(event, () => {lastInteraction=performance.now();}, {capture:true, passive:true});
    }
    const idle = () => {
      const speed = root.querySelector('.speed-panel select');
      return !document.hidden && performance.now()-lastInteraction>15000 &&
        !document.activeElement?.matches('input,select,textarea,[contenteditable]') &&
        (!speed || speed.selectedOptions[0]?.defaultSelected) &&
        !document.querySelector('dialog[open]') && !getSelection()?.toString();
    };
    const url = new URL(root.dataset.dashboardRefresh, location.origin);
    url.searchParams.set('passive','1');
    const schedule = () => setTimeout(async () => {
      try {
        if (!idle()) return;
        const previousInteraction = lastInteraction;
        const response = await fetch(url, {cache:'no-store', redirect:'error'});
        if (!response.ok) return;
        const documentSnapshot = new DOMParser().parseFromString(await response.text(),'text/html');
        const updated = documentSnapshot.querySelector('[data-dashboard-refresh]');
        if (!updated || updated.dataset.uiScope!==root.dataset.uiScope ||
            !idle() || previousInteraction!==lastInteraction) return;
        const top = window.scrollY;
        root.replaceWith(updated);
        root = updated;
        bindPreferences(root);
        window.scrollTo(0,top);
      } catch {
        // Leave the current view in place if the session or network is unavailable.
      } finally {
        schedule();
      }
    },180000+Math.random()*15000);
    schedule();
  }

  const board = document.querySelector('[data-placement]');
  if (!board) return;
  const {side, sizes, objects, action} = JSON.parse(board.dataset.placement);
  const form = board.closest('form');
  const xInput = form.elements.arg_x_cm;
  const yInput = form.elements.arg_y_cm;
  const submit = form.querySelector('[data-place-submit]');
  const status = form.querySelector('#placement-status');
  const pot = form.elements.arg_item_id;
  const heightField = form.elements.arg_hang_height_cm;
  const width = () => pot ? (sizes[pot.value] || 0) : 40;
  let point = null;
  let selected = xInput.value !== '' && yInput.value !== '';
  if (selected) point = {x:Number(xInput.value), y:Number(yInput.value)};
  const height = () => pot && pot.value === 'pot_hanging' ? Number(heightField?.value || 0) : 0;
  const isHive = action === 'install_beehive' || action === 'move_beehive';
  const occupied = () => objects.filter(object =>
    !(isHive && object.type === 'hive') &&
    (isHive ? true : object.type === 'pot' ? Math.abs(height()-object.height) < 100 : !height()));
  function draw(object, css = '') {
    const node = document.createElement('span');
    node.className = 'placement-mark ' + css;
    node.dataset.kind = object.type || '';
    node.style.left = (100 * object.x / side) + '%';
    node.style.top = (100 * object.y / side) + '%';
    node.style.width = node.style.height = (100 * object.width / side) + '%';
    node.textContent = object.label;
    board.append(node);
  }
  function valid(point) {
    if (!point || !width() || point.x < 0 || point.y < 0 ||
        point.x + width() > side || point.y + width() > side) return false;
    return !occupied().some(box => point.x < box.x + box.width && point.x + width() > box.x &&
      point.y < box.y + box.width && point.y + width() > box.y);
  }
  function refresh() {
    board.replaceChildren();
    occupied().forEach(object => draw(object));
    const available = valid(point);
    if (point && width()) draw({...point, width:width(), label:selected && available ? '已选' : '预览'},
                               available ? 'preview' : 'preview invalid');
    if (!available) selected = false;
    xInput.value = selected ? point.x : '';
    yInput.value = selected ? point.y : '';
    submit.disabled = !selected;
    status.textContent = !width() ? '先选择花盆。' : selected ? '已选定位置，可以摆放。' :
      point ? (available ? '这个位置空闲，按 Enter 确认。' : '这里放不下，请挑另一个空位。') : '请点选一个空位。';
  }
  function snap(value) { return Math.min(Math.max(0, Math.round(value / 5) * 5), Math.max(0, side - width())); }
  board.addEventListener('click', event => {
    const rect = board.getBoundingClientRect();
    point = {x:snap((event.clientX - rect.left) * side / rect.width - width()/2),
             y:snap((event.clientY - rect.top) * side / rect.height - width()/2)};
    selected = valid(point);
    refresh();
  });
  board.addEventListener('keydown', event => {
    const steps = {ArrowLeft:[-5,0], ArrowRight:[5,0], ArrowUp:[0,-5], ArrowDown:[0,5]};
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      point ||= {x:0,y:0};
      selected = valid(point);
    } else if (steps[event.key]) {
      event.preventDefault();
      const [dx,dy] = steps[event.key];
      point ||= {x:0,y:0};
      point = {x:snap(point.x+dx),y:snap(point.y+dy)};
      selected = false;
    } else return;
    refresh();
  });
  for (const field of [pot,heightField]) field?.addEventListener('change', () => { selected = false; refresh(); });
  refresh();
})();
"""
