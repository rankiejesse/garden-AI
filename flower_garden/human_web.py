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
CSS = '''<style>
.play{max-width:1050px;margin:auto;padding:16px}.play nav{display:flex;flex-wrap:wrap;gap:.8rem;margin:.8rem 0}
.play label{display:block}.play input,.play textarea,.play select{max-width:100%;width:100%;box-sizing:border-box}
.play input[type=checkbox]{width:auto}.play textarea{min-height:6rem}.play fieldset{min-width:0;border:0;padding:0}
.play .fields{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr))}
.play pre{white-space:pre-wrap;overflow-wrap:anywhere}.play dt{font-weight:700}.play dd{margin:0 0 .5rem}
.play details{margin:.5rem 0}.play svg{max-width:100%;height:auto}
</style>'''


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
    return ACTION_NAMES.get(action, re.split(r"[；。！\n]", entry["description"], 1)[0] or action)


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
    if options:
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
            control += '<canvas id="sketch-pad" width="520" height="320" style="max-width:100%;touch-action:none;background:ivory" aria-label="写生画板"></canvas><button type="button" id="clear-sketch">清空画板</button>'
    else:
        input_type = "number" if typ in {"integer", "number"} else "text"
        step = ' step="any"' if typ == "number" else ""
        control = f'<input {attrs} type="{input_type}"{step} value="{escape(value)}" list="{name}-options">'
        if choices:
            control += f'<datalist id="{name}-options">' + "".join(
                f'<option value="{escape(str(key))}">{escape(str(title))}</option>' for key, title in choices.items()
            ) + "</datalist>"
    return f'<label for="{name}">{heading}{control}</label>'


def operation_url(mode, **params):
    return "/play?" + urlencode({"mode": mode, **params})


def screen(mode, catalog, session, *, group="", action="", query="", context=None):
    nav = '<nav><a href="/">联机阳台</a><a href="/solo">单机阳台</a><a href="/shop">查看商店</a><a href="/gardeners">园丁名录</a></nav>'
    nav += "<nav>" + "".join(f'<a href="{escape(operation_url(mode, group=key))}">{title}</a>' for key, title, _ in GROUPS) + "</nav>"
    nav += (f'<form action="/play"><input type="hidden" name="mode" value="{mode}"><label>搜索玩法 '
            f'<input name="q" value="{escape(query)}" maxlength="80"></label><button>搜索</button></form>')
    if not action:
        links = []
        for key, entry in catalog.items():
            category = next(group_id for group_id, _, pattern in GROUPS if re.search(pattern, key))
            if (group and category != group) or (query and query.casefold() not in (key + entry["description"]).casefold()):
                continue
            if group or query:
                links.append(f'<li><a href="{escape(operation_url(mode, action=key))}">{escape(label(key, entry))}</a></li>')
        return nav + ("<ul>" + "".join(links) + "</ul>" if links else "<p>选择一类玩法，或搜索对应操作。</p>")
    entry = catalog[action]
    schema = entry["parameters"]
    required = schema.get("required", [])
    context = {**(context or {}), "_action": action}
    controls = "".join(field(key, definition, key in required, context)
                       for key, definition in schema["properties"].items()
                       if key not in {"request_id", "player_key", "confirm"})
    nonce = secrets.token_hex(16)
    token = sign(session, "play", mode, action, nonce)
    return (nav + f'<h2>{escape(label(action, entry))}</h2><p>{escape(entry["description"])}</p>'
            f'<form method="post" action="/play">{hidden(mode=mode, action=action, nonce=nonce, token=token)}'
            f'<fieldset class="fields">{controls}</fieldset><button>{"检查并继续" if CONFIRM.search(action) else "提交"}</button></form>'
            + ('<script src="/sketch-pad.js" defer></script>' if action == "upload_garden_sketch" else ""))


def hidden(**fields):
    return "".join(f'<input type="hidden" name="{key}" value="{escape(value)}">' for key, value in fields.items())


def confirmation(mode, action, nonce, session, values, entry):
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    signature = sign(session, "confirm", mode, action, nonce, payload)
    return (f'<h2>确认{escape(label(action, entry))}</h2>{display(values)}'
            f'<form method="post" action="/play">{hidden(mode=mode, action=action, nonce=nonce, payload=payload, token=signature)}'
            f'<button>确认执行</button> <a href="{escape(operation_url(mode, action=action))}">取消</a></form>')


def result_screen(mode, action, result):
    def link(operation, title, **params):
        return f'<a href="{escape(operation_url(mode, action=operation, **params))}">{title}</a>'
    back = "/solo" if mode == "solo" else "/"
    nav = (f'<nav><a href="{back}">返回阳台</a><a href="{escape(operation_url(mode))}">更多操作</a>'
           f'{link(action, "再次操作")}</nav>')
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
    return nav + "<nav>" + "".join(links) + "</nav>" + display(result)


def display(value):
    if isinstance(value, dict):
        return "<dl>" + "".join(f"<dt>{escape(FIELD_NAMES.get(k, k))}</dt><dd>{display(v)}</dd>" for k, v in value.items()) + "</dl>"
    if isinstance(value, list):
        return "<ul>" + "".join(f"<li>{display(v)}</li>" for v in value) + "</ul>"
    if isinstance(value, bool):
        return "是" if value else "否"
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
