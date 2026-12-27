"""Local snapshot viewer. Run python -m flower_garden.dashboard."""
from base64 import b64encode
from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sqlite3

from .catalog import SPECIES
from .storage import storage
from .config import DB_PATH
from .engine import now_utc
from .seasons import calendar, genes
from . import discovery, irrigation, bees
from .fair import fresh
from .growth import describe as growth_description, illustration

STYLE = """
*{box-sizing:border-box}body{background:#faf8f1;color:#254639;font:16px/1.65 system-ui;margin:0}
main{max-width:1040px;margin:auto;padding:5vw}header,summary{display:flex;align-items:center;justify-content:space-between}
header{border-bottom:1px solid #bac9b9;padding-bottom:15px}a{color:inherit}
h1,h2{font-family:serif;font-weight:500}h1{font-size:clamp(32px,6vw,64px);margin:28px 0 0}
small{color:#526a5d}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(245px,100%),1fr));gap:16px}
article,details{background:#fffef9;border:1px solid #e2e4d8;border-radius:18px;padding:20px;overflow-wrap:anywhere}
details{margin:14px 0}summary{cursor:pointer}summary:after{content:'＋'}details[open] summary:after{content:'−'}
meter{width:70%;accent-color:#598457}p{margin:8px 0}.bed{border-radius:12px;background:linear-gradient(#d9e9e6,#f7edd4);text-align:center;padding:15px;overflow:hidden;margin-bottom:12px}
 .bed svg{width:112px;height:125px;vertical-align:bottom}
.pot{width:82px;height:40px;background:#c67a56;border-top:8px solid #a8563c;clip-path:polygon(0 0,100% 0,87% 100%,13% 100%);margin:auto}
.stem{display:inline-block;width:4px;background:#477554;position:relative;margin:30px 15px 0;vertical-align:bottom}
.stem:after{content:'';position:absolute;right:2px;bottom:5px;background:#638853;width:17px;height:10px;border-radius:0 100%}
.stem:before{content:'✿';color:var(--c);position:absolute;top:-30px;left:-14px;font:34px/1 serif}
.sketch{display:block;width:100%;aspect-ratio:4/3;object-fit:contain;background:#f2f0e7;border-radius:10px;margin-bottom:12px}
form{max-width:32rem}label,input,button{display:block;font:inherit}
input,button{border:1px solid #bac9b9;border-radius:8px;padding:9px 12px;margin-top:8px}
input{width:100%;background:#fffef9}button{background:#254639;color:white;cursor:pointer}
"""
STAGES = {"seed":"种子","germination":"萌发","seedling":"幼苗","vegetative":"生长",
          "flowering":"开花","dormancy":"休眠","budding":"花苞","senescence":"衰老"}
SPEEDS = {0: "暂停", 1: "1 倍", 5: "5 倍", 10: "10 倍"}


def speed_field(speed):
    options = "".join(
        f'<option value="{value}"{" selected" if speed == value else ""}>{label}</option>'
        for value, label in SPEEDS.items()
    )
    return f'<label for="speed">游戏倍速</label><select id="speed" name="speed">{options}</select>'


def render_sketches(c):
    parts = ["<h2>写生画册</h2><section>"]
    sketches = []
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='garden_sketches'").fetchone():
        sketches = c.execute("SELECT title,svg,note,plant_id FROM garden_sketches ORDER BY id DESC").fetchall()
    if not sketches:
        parts.append("<article>画册还是空的。可以请 AI 用 upload_garden_sketch 上传一幅写生。</article>")
    for title, svg, note, plant_id in sketches:
        image = b64encode(svg.encode("utf-8")).decode("ascii")
        plant = f"<small>关联植株 #{plant_id}</small>" if plant_id is not None else ""
        parts.append(
            f'<article><img class="sketch" loading="lazy" src="data:image/svg+xml;base64,{image}" '
            f'alt="{escape(title)}"><b>{escape(title)}</b>{plant}<p>{escape(note)}</p></article>'
        )
    return "".join(parts) + "</section>"


def render(c, *, player_name=None, player_id=None, browser=False, private_speed=None):
    c.row_factory = sqlite3.Row
    board = calendar(now_utc())
    coins = c.execute("SELECT coins FROM account").fetchone()[0]
    assets = []
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='economy_assets'").fetchone():
        assets = list(c.execute("SELECT * FROM economy_assets ORDER BY id DESC"))
    plants = list(c.execute("""SELECT p.*,v.name,v.color,v.form,v.scent,v.resistance
                               FROM plants p LEFT JOIN cultivars v ON p.id=v.plant_id
                               WHERE p.uprooted=0 ORDER BY p.id"""))
    pots = list(c.execute("SELECT * FROM pots WHERE id>0 ORDER BY id"))
    heading = "阳台花事" if player_name is None else f"{escape(player_name)}的阳台"
    home_label = "刷新存档" if player_name is None else "返回联机入口"
    if browser:
        home_label = "刷新看板"
    refresh_url = "/solo" if private_speed is not None else "/"
    balcony = "单机阳台" if private_speed is not None else "联机阳台"
    speed_control = ""
    if browser and private_speed is not None:
        speed_control = (
            '<form method="post" action="/solo">'
            f'{speed_field(private_speed)}<button>保存倍速</button></form>'
        )
    account = (
        f'<p>园丁编号 <b>{player_id}</b> · <a href="/link">管理 MCP 链接</a></p>'
        '<nav aria-label="阳台切换">'
        f'<a href="/" {"aria-current=page" if private_speed is None else ""}>联机阳台</a> · '
        f'<a href="/solo" {"aria-current=page" if private_speed is not None else ""}>单机阳台</a>'
        f'</nav><h2>{balcony}</h2>{speed_control}'
        '<form method="post" action="/logout"><button>退出登录</button></form>'
    ) if browser else ""
    parts = [f"""<!doctype html><html lang="zh"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>阳台花事</title>
    <style>{STYLE}</style><main><header><b>花园手记　/　{coins:.2f} 花币</b><a href="{refresh_url}">{home_label}</a></header>
    <h1>{heading}</h1><small>{len(pots)} 盆 · {sum(p['alive'] for p in plants)} 株存活　 当季限定 · {board['name']}</small>
    {account}<p>{'　'.join(escape(x['name']) for x in assets if x['kind']=='decoration')}</p><section>"""]
    if not pots:
        parts.append("<article>阳台还是空的。用 create_pot 放下第一个花盆吧。</article>")
    for pot in pots:
        rows = [p for p in plants if p["pot_id"]==pot["id"]]
        parts.append('<article><div class="bed">')
        for p in rows:
            parts.append(illustration(p,discovery.public_color(c,p["id"])))
        parts.append('</div>')
        parts.append(f'<small>花盆 #{pot["id"]} · 土量 {pot["soil_l"]:g} L</small>')
        for p in rows:
            name = escape(p["name"] or SPECIES[p["species_id"]]["name"])
            stage = STAGES.get(p["stage"],escape(p["stage"])) if p["alive"] else "已枯萎"
            parts.append(f'<p><b>{name}</b>　{stage}</p>')
            view=growth_description(p,discovery.public_color(c,p["id"]))
            parts.append(f'<small>{escape(view["description"])} · {escape(view["color"])} · {view["height_cm"]:g} cm · {view["leaves"]} 片叶 · {view["flowers"]} 朵留花</small>')
            if view["symptoms"]:
                parts.append('<p>'+escape(" · ".join(view["symptoms"]))+'</p>')
            if p["name"] and discovery.has_bloom(c,p["id"]):
                parts.append(f'<small>{escape(p["form"])} · {escape(p["scent"])} · 抗性 {p["resistance"]}%</small>')
            for k,label in [("health","健康"),("water","水分"),("nutrients","营养")]:
                parts.append(f'<div>{label} <meter max="100" value="{p[k]}"></meter> {p[k]:.0f}</div>')
        parts.append('</article>')
    now = now_utc()
    watering=irrigation.status(c,now)
    if watering["tanks"] or watering["drips"]:
        parts.append("</section><h2>滴灌系统</h2><section>")
        for tank in watering["tanks"]:
            parts.append(f'<article><b>水箱 #{tank["id"]} · {escape(tank["name"])}</b><p>{tank["water_ml"]/1000:.2f} / {tank["capacity_ml"]/1000:g} L</p></article>')
        states={"ready":"待命","empty_tank":"缺水","disabled":"关闭","expired":"到期"}
        for line in watering["drips"]:
            parts.append(f'<article><b>花盆 #{line["pot_id"]} · {states[line["status"]]}</b><p>水箱 #{line["tank_id"]} · {line["trigger_pct"]:g}% → {line["target_pct"]:g}%</p><small>剩余 {line["remaining_hours"]/24:.1f} 游戏天</small></article>')
    apiary=bees.status(c,now)
    if apiary["hive"] or apiary["available_bees"]:
        parts.append("</section><h2>蜜蜂花园</h2><section>")
        h=apiary["hive"]
        parts.append(f'<article><b>可用蜜蜂 {apiary["available_bees"]} 只</b><p>捕获 {apiary["wild_bees"]} · 养殖 {apiary["raised_bees"]} · 待用蜂王 {apiary["queen_stock"]}</p></article>')
        if h:
            hive_label="蜂群在园" if h["active"] else "蜂群已离开"
            location="待安放" if h["placement_required"] else f'({h["x_cm"]:g}, {h["y_cm"]:g}) cm'
            parts.append(f'<article><b>{hive_label}</b><p>蜂箱 {location} · 40×40cm</p><p>糖剩余 {h["sugar_remaining_hours"]:g} 小时</p><p>连续采蜜 {h["honey_hours"]}/120 小时 · 已产蜂蜜 {h["honey_produced_total"]} 罐</p></article>')
        for honey in apiary["honey"]:
            if honey["quantity"]:
                parts.append(f'<article><b>{escape(honey["name"])}</b><p>{honey["quantity"]}罐 · {honey["price"]}花币/罐</p></article>')
    room = storage(c,now)
    parts.append(f'</section><h2>仓库 · {room["used"]} / {room["capacity"]} 格</h2>')
    for row in c.execute("SELECT * FROM flowers WHERE status='inventory'"):
        f = fresh(row,now)
        parts.append(f'<p>#{f["id"]} {SPECIES[f["species_id"]]["name"]} · {escape(genes(c,f["plant_id"])[0])} · {f["score"]:g} 分</p>')
    for b in c.execute("""SELECT b.*,s.due FROM bouquets b LEFT JOIN consignments s
                           ON b.id=s.bouquet_id WHERE status IN ('inventory','listed')"""):
        state = "待售" if not b["due"] else "寄售 · "+escape(b["due"][:10])+" UTC 到期"
        parts.append(f'<p>{escape(b["recipe_name"])} · 存档初评 {b["score"]:g} 分 · {state}</p>')
    book=discovery.summary(c)
    parts.append("<h2>发现图鉴</h2><section>")
    for key,label in [("flowers","花卉"),("colors","花色"),("rare_colors","稀有色"),
                      ("seasonal_cultivars","四季限定"),("forms","花型"),("scents","香气"),
                      ("bouquets","花束"),("orders","订单"),("shows","花展"),("medals","奖章"),("issues","病虫害")]:
        item=book[key]
        parts.append(f'<article><b>{label} · {item["unlocked"]}/{item["total"]}</b><p>未解锁 {item["locked"]}</p>')
        for entry in item["entries"]:
            title=entry.get("name",str(entry)) if isinstance(entry,dict) else entry
            if isinstance(entry,dict) and "colors" in entry:
                title += " · " + str(entry["colors"]["unlocked"]) + "/" + str(entry["colors"]["total"]) + " 花色"
            elif isinstance(entry,dict) and "color" in entry:
                title=entry["species"]+" · "+entry["color"]
            parts.append(f'<small>{escape(str(title))}</small><br>')
        parts.append('</article>')
    stats=book["achievements"]
    parts.append(f'<article><b>园丁经历</b><p>移栽 {stats["seedlings_transplanted"]} · 繁殖 {stats["propagations"]} · 杂交开花 {stats["hybrids_bloomed"]}/{stats["hybrids_created"]} · 干花 {stats["dried_flowers"]}</p></article>')
    parts.append("</section>")
    parts.append("<h2>花园小屋</h2>" if room["cottage"] else "<h2>永久干花束</h2>")
    for k in c.execute("SELECT * FROM keepsakes"):
        state = "小屋陈列" if k["displayed"] else "收藏册"
        parts.append(f'<p>{escape(k["name"])} · {state}</p>')
    parts.append('<h2>花店订单</h2>')
    for o in board["orders"]:
        done = c.execute("SELECT 1 FROM fulfilled_orders WHERE order_id=?", (o["id"],)).fetchone()
        state = "已交付" if done else f'单花 ≥ {o["min_score"]} 分 · 奖金 {o["bonus"]}'
        parts.append(f'<p>{o["title"]}　{state}</p>')
    if board["premiums"]:
        parts.append("<h2>节日行情</h2>"+ "　".join(f'{SPECIES[k]["name"]} ×{v}' for k,v in board["premiums"].items()))
    parts.append("<h2>限时委托</h2><small>北京时间 · 散花每满一天减 3 分</small><section>")
    for o in board["rush_orders"]:
        done = c.execute("SELECT 1 FROM fulfilled_orders WHERE order_id=?",(o["id"],)).fetchone()
        state = "已交付" if done else o["deadline"][5:16].replace("T"," ")+" 截止"
        parts.append(f'<article><b>{o["title"]}</b><p>{o["requirement"]}</p>每朵 ≥ {o["min_score"]} 分 · 另奖 {o["bonus"]}<p>{state}</p></article>')
    parts.append("</section><h2>开放中的花展</h2><section>")
    for show in board["shows"]:
        result = c.execute("SELECT grade FROM fair_results WHERE event=?",(show["id"],)).fetchone()
        state = result[0] if result else f'报名 {show["fee"]} · 金奖 {show["prizes"][0]} 花币'
        parts.append(f'<article><b>{show["tier"]} · {show["title"]}</b><p>{show["rule"]} · {show["count"]} 朵</p>{state} · 截止 {show["deadline"][5:16]}</article>')
    parts.append("</section><small>周一零点换赛 · 平均分 88 / 83 / 76 获金 / 银 / 铜奖</small>")
    parts.append('<details><summary>干花与纪念</summary>')
    for d in c.execute("SELECT id,dedication FROM dried_flowers ORDER BY id DESC"):
        frames = [a["name"] for a in assets if a["kind"]=="memorial" and a["target_id"]==d["id"]]
        parts.append(f'<p>#{d["id"]} {escape(" ".join(frames))}　{escape(d["dedication"])}</p>')
    for a in assets:
        if a["kind"] in ("exhibition","packaging"):
            target = "花束" if a["kind"]=="packaging" else "鲜花"
            parts.append(f'<p>{target} #{a["target_id"]} · {escape(a["name"])}</p>')
    parts.append('</details><details><summary>最近 20 笔流水</summary>')
    for t in c.execute("SELECT * FROM transactions ORDER BY id DESC LIMIT 20"):
        parts.append(f'<p>{escape(t["description"])}　{t["amount"]:+.2f}</p>')
    parts.extend(["</details>", render_sketches(c)])
    return "".join(parts)+'<small>读档快照 · 离线生长请在 MCP 内更新</small></main></html>'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            return self.send_error(404)
        try:
            with closing(sqlite3.connect(DB_PATH.resolve().as_uri()+"?mode=ro", uri=True)) as c:
                c.execute("BEGIN")
                body = render(c).encode()
        except sqlite3.OperationalError:
            return self.send_error(503, "Start flower-garden first or retry later")
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__=="__main__":
    with ThreadingHTTPServer(("127.0.0.1",8765),Handler) as server:
        server.serve_forever()
