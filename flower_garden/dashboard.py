"""Local snapshot viewer. Run python -m flower_garden.dashboard."""
from contextlib import closing
from datetime import datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sqlite3
from urllib.parse import urlencode

from .catalog import ITEMS, SPECIES
from .announcements import ANNOUNCEMENTS
from .storage import storage
from .config import DB_PATH
from .engine import now_utc
from .seasons import season_board_for, genes
from . import achievements, discovery, irrigation, bees
from .fair import fresh
from .growth import COLORS, describe as growth_description, illustration
from .gallery import frames as view_frames, data_url, art_content
from . import expansion, fungi
from .fungi_catalog import FUNGI
from .shop_usage import product_growth, usage

STYLE = """
:root{color-scheme:light;--ink:#24392f;--muted:#54655b;--leaf:#28513d;--paper:#fffdf7;
  --canvas:#f4f2e9;--line:#dfdfd0;--serif:"Noto Serif SC","Songti SC",SimSun,Georgia,serif}
*{box-sizing:border-box}
body{margin:0;background:var(--canvas);color:var(--ink);font:16px/1.65 system-ui,sans-serif}
main{max-width:1180px;margin:auto;padding:0 clamp(18px,5vw,56px) 56px}
a{color:var(--leaf);text-underline-offset:.2em}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{
  outline:3px solid #a56b30;outline-offset:3px}
h1,h2{font-family:var(--serif);font-weight:600;line-height:1.15}
h1{font-size:clamp(34px,5vw,65px);margin:0;overflow-wrap:anywhere}
h2{font-size:clamp(22px,3vw,30px);margin:35px 0 14px}
p{margin:.55em 0}
small{color:var(--muted)}
.brandbar,.brandbar nav,.balcony-bar,.balcony-switch,.speed-panel,.plant-heading,.section-heading{
  display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.brandbar{justify-content:space-between;min-height:66px;border-bottom:1px solid var(--line);margin-bottom:22px}
.brandbar nav{gap:8px 20px}
.brand{font:600 23px var(--serif);letter-spacing:.12em;color:var(--ink);text-decoration:none}
.brandbar a:not(.brand),.brandbar button{font-size:.88rem}
.garden-time{color:var(--muted);font-size:.88rem;font-variant-numeric:tabular-nums}
.brandbar button{margin:0;padding:0;border:0;background:none;color:var(--leaf);text-decoration:underline}
.hero{position:relative;isolation:isolate;overflow:hidden;display:grid;grid-template-columns:minmax(0,1.5fr) minmax(200px,.7fr);
  align-items:end;gap:24px;background:#254b39;color:#fff9ea;border-radius:24px;padding:clamp(24px,5vw,58px)}
.hero small{color:#e6ead9}
.botanical{position:absolute;z-index:-1;inset:0;pointer-events:none;overflow:hidden;
  background:radial-gradient(ellipse at 84% 12%,#6d875f 0,transparent 62%)}
.botanical::before,.botanical::after{content:"";position:absolute;right:-8%;bottom:-60%;
  width:68%;aspect-ratio:1;border:1px solid #d5dfb43b;border-radius:46% 5% 52% 6%;transform:rotate(-28deg)}
.botanical::after{right:13%;bottom:-67%;transform:rotate(44deg);box-shadow:0 0 0 22px #d5dfb411,0 0 0 44px #d5dfb411}
.hero h1{margin:.22em 0 .14em}
.hero-mode{font-size:.85rem;letter-spacing:.14em}
.social-counts{display:block;margin-top:.25rem;font-size:12px}
.gardener-name small{font-size:.7rem}.gardener-actions a,.gardener-actions button{min-height:0;padding:.25rem .5rem;font-size:.8rem}
.garden-stats{display:grid;grid-template-columns:1fr 1fr;gap:12px 18px;margin:0;padding:16px 18px;
  border:1px solid #ffffff40;border-radius:16px;background:#1c3b2b6b}
.garden-stats dt{font-size:.8rem;color:#e6ead9}
.garden-stats dd{margin:0;font-variant-numeric:tabular-nums;font-size:1.35rem;font-weight:600}
.garden-stats .wallet{grid-column:1/-1}
.balcony-bar{margin-top:18px;justify-content:space-between}
.balcony-switch{gap:4px;border:1px solid var(--line);border-radius:14px;background:#e9eadf;padding:4px}
.balcony-switch a{padding:6px 13px;border-radius:10px;text-decoration:none;font-size:.9rem}
.balcony-switch a[aria-current]{background:var(--paper);color:var(--ink);font-weight:700;box-shadow:0 1px 4px #24392f20}
.speed-panel{gap:8px}
.speed-panel button{margin:0}
.section-heading{justify-content:space-between;margin:27px 0 14px}
.section-heading h2{margin:0}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(250px,100%),1fr));gap:15px}
.pot-grid,.sketch-grid{grid-template-columns:repeat(auto-fill,minmax(min(270px,100%),1fr))}
.dashboard-fold{border:1px solid #dce5da;border-radius:10px;padding:.65rem .85rem;margin:1rem 0;background:var(--paper)}
.dashboard-fold>summary{cursor:pointer;font-weight:700}.dashboard-fold[open]>summary{margin-bottom:.8rem}
.pot-options{display:flex;align-items:center;gap:6px;color:var(--muted);font-size:.9rem}
.pot-options input{width:auto;margin:0;accent-color:var(--leaf)}
main:has(#compact-pots:checked) .pot-grid{grid-template-columns:repeat(auto-fill,minmax(min(155px,100%),1fr));gap:8px}
main:has(#compact-pots:checked) .pot-grid .bed{min-height:76px;padding:5px 6px 8px}
main:has(#compact-pots:checked) .pot-grid .bed svg{width:min(65px,44%)}
main:has(#compact-pots:checked) .pot-grid .pot-content{padding:8px;font-size:.82rem}
.album{padding:14px 17px}
.album>summary{display:flex;justify-content:space-between;gap:9px}
.album-track{display:flex;gap:12px;overflow-x:auto;scroll-snap-type:x mandatory;padding:12px 0}
.album-track>.sketch-card{flex:0 0 min(86%,500px);scroll-snap-align:start;min-width:0}
.album-track .sketch-caption .picture-number{color:var(--leaf);font-variant-numeric:tabular-nums}
.gallery-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(230px,100%),1fr));gap:12px}
.gallery-frame{margin:0;padding:10px}
.gallery-frame[open]{grid-column:1/-1}
.gallery-frame summary{display:grid;gap:6px;list-style:none}
.gallery-frame summary::-webkit-details-marker{display:none}
.gallery-art{display:block;width:100%;aspect-ratio:4/3;object-fit:contain;background:#efeadc;
  border:5px solid #aa8861;border-radius:7px}
.gallery-frame[open] .gallery-art{max-width:850px;margin-inline:auto}
.gallery-meta{padding:3px 8px 6px;overflow-wrap:anywhere}
.fungus-bed{min-height:128px;display:grid;place-items:end center;background:linear-gradient(#e9eee5 72%,#cbb08d 72%);
  border-radius:12px;padding:12px;margin-bottom:10px}
.fungus-bed.night{background:linear-gradient(#1c342c 72%,#716049 72%)}
.fungus-model{position:relative;width:var(--cap);height:var(--stem);min-width:9px;min-height:10px}
.fungus-model::before,.fungus-model::after{content:"";position:absolute}
.fungus-model::before{left:46%;top:22%;bottom:0;width:10%;background:#e5d3b3;border-radius:8px}
.fungus-model::after{inset:0 0 auto;height:45%;background:var(--color);border-radius:55% 55% 20% 20%}
.fungus-model.fly_agaric::after{background:radial-gradient(circle at 29% 38%,#faf1dd 5%,transparent 6%),
  radial-gradient(circle at 64% 27%,#faf1dd 6%,transparent 7%),var(--color)}
.fungus-model.hairy_cup::after{border-radius:5% 5% 50% 50%;border-top:4px solid #7d4527}
.fungus-model.violet_coral::after{height:80%;border-radius:0;clip-path:polygon(8% 100%,16% 31%,30% 35%,36% 66%,
  42% 4%,52% 0,59% 61%,72% 22%,86% 30%,79% 100%)}
.fungus-model.blue_pinkgill::after{border-radius:70% 70% 22% 22%;border-bottom:3px solid #7193d3}
.night .fungus-model.glowing::after{box-shadow:0 0 var(--glow) #afff8b}
.fungus-model.spores::after{border-bottom:4px dotted #f5e6c570}
.fungus-model.decay{opacity:.55;transform:rotate(12deg)}
.fungus-early{width:52px;height:14px;border-radius:50%;background:#e8dbc7}
.fungus-early.primordia{background:radial-gradient(circle at 20% 65%,#c9b39a 0 7px,transparent 8px),
  radial-gradient(circle at 55% 40%,#dfc9a7 0 9px,transparent 10px),#e8dbc7}
.discovery-panel>summary{font:600 clamp(22px,3vw,30px) var(--serif)}
.discovery-panel[open]>summary{margin-bottom:12px}
article,details{background:var(--paper);border:1px solid var(--line);border-radius:16px;padding:18px;overflow-wrap:anywhere}
details{margin:14px 0}
summary{cursor:pointer;font-weight:600}
.pot-card{padding:0;overflow:hidden}
.pot-content{padding:15px 18px 19px}
.bed{background:linear-gradient(0deg,#e6d6b5 0 18%,#d8e4cc 18% 100%);min-height:154px;
  display:flex;align-items:end;justify-content:center;gap:2px;overflow:hidden;padding:10px 12px 16px}
.bed svg{width:min(118px,45%);height:auto;filter:drop-shadow(0 4px 2px #594a3033)}
.pot{width:51px;height:32px;background:#be815f;border-top:5px solid #9d5f42;
  clip-path:polygon(0 0,100% 0,88% 100%,12% 100%);margin-bottom:4px}
.plant-heading{justify-content:space-between;gap:4px;margin-top:12px}
.stage{padding:1px 8px;border-radius:9px;background:#e7eddf;color:var(--leaf);font-size:.78rem}
.metric{display:grid;grid-template-columns:2.5em minmax(0,1fr) 2.2em;gap:8px;align-items:center;
  font-size:.82rem;color:var(--muted);margin-top:5px;font-variant-numeric:tabular-nums}
meter{width:100%;height:10px;accent-color:#598457;display:block}
meter::-webkit-meter-bar{background:#e7eadd;border:0}
meter::-webkit-meter-optimum-value{background:#608956}
.metric.water meter::-webkit-meter-optimum-value{background:#548494}
.metric.nutrients meter::-webkit-meter-optimum-value{background:#a48048}
#sketchbook{scroll-margin-top:18px}
.quick-links,.catalog-nav{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center}
.catalog-nav{margin:18px 0 6px;padding:0;border:0}
.catalog-filter{position:relative}
.catalog-filter input{position:absolute;inline-size:1px;block-size:1px;margin:0;opacity:0}
.catalog-filter label{background:var(--paper);padding:5px 10px;border:1px solid var(--line);
  border-radius:10px;cursor:pointer;font-weight:500}
.catalog-filter input:checked+label{background:var(--leaf);border-color:var(--leaf);color:white}
.catalog-filter input:focus-visible+label{outline:3px solid #a56b30;outline-offset:3px}
.shop-grid{grid-template-columns:repeat(auto-fill,minmax(min(220px,100%),1fr))}
.shop-card{min-height:105px;display:flex;flex-direction:column;justify-content:space-between;gap:10px}
.shop-price{display:flex;align-items:baseline;gap:6px;color:var(--leaf);font-variant-numeric:tabular-nums}
.shop-price strong{font-family:var(--serif);font-size:1.5rem;line-height:1}
.shop-card p{font-size:.86rem;color:var(--muted);margin:0}
.shop-title{margin-top:30px;scroll-margin-top:15px}
.index-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(290px,100%),1fr));
  gap:12px;align-items:start}
.index-card,.index-entry,.unknown-list{margin:0}
.index-card>summary,.index-entry>summary,.unknown-list>summary{list-style:none}
.index-card>summary::-webkit-details-marker,.index-entry>summary::-webkit-details-marker,
.unknown-list>summary::-webkit-details-marker{display:none}
.index-card>summary{display:grid;grid-template-columns:1fr auto 1em;gap:4px 10px;align-items:center}
.index-card>summary::after,.index-entry>summary::after,.unknown-list>summary::after{content:"+";color:var(--leaf)}
.index-card[open]>summary::after,.index-entry[open]>summary::after,
.unknown-list[open]>summary::after{content:"−"}
.index-card progress{display:block;width:100%;height:7px;grid-column:1/3;accent-color:#608956;grid-row:2}
.index-card>small{display:block;margin-top:10px}
.index-card>ul,.index-entry ul{list-style:none;padding:0;margin:10px 0 0;display:grid;gap:5px}
.index-entry,.unknown-list,.index-item{background:#eef0e5;border-radius:9px;padding:7px 10px;border:0}
.index-entry>summary,.unknown-list>summary{display:flex;align-items:baseline;justify-content:space-between;gap:8px}
.index-item small{display:block}
.swatch{display:inline-block;width:.85em;height:.85em;border-radius:50%;border:1px solid #0003;margin-right:.38em}
.unknown-list{margin-top:10px;background:transparent;border:1px dashed var(--line)}
.unknown-list>div{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.unknown-list>div span{border-radius:7px;background:#f3f0e8;color:var(--muted);padding:2px 8px;font-size:.8rem}
.sketch-card{padding:10px 10px 14px}
.sketch-caption{padding:9px 8px 0}
.sketch-caption small{display:block}
.sketch{display:block;width:100%;aspect-ratio:4/3;object-fit:contain;background:#f0ece1;border-radius:10px}
.empty-state{grid-column:1/-1;padding:36px 22px;text-align:center;border-style:dashed;color:var(--muted)}
.visitor-list{list-style:none;margin:0;padding:0;background:var(--paper);border:1px solid var(--line);border-radius:16px}
.visitor-list li{padding:13px 18px;overflow-wrap:anywhere}
.visitor-list li+li{border-top:1px solid var(--line)}
.visitor-event{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px}
.visitor-event time{margin-left:auto;color:var(--muted);font-size:.85rem}
.visitor-detail{margin:4px 0 0;color:var(--muted);white-space:pre-wrap}
.notice-dot{display:inline-block;width:.58em;height:.58em;margin-left:.32em;border-radius:50%;background:#c03736;vertical-align:.36em}
.notice-count{display:inline-grid;place-items:center;min-width:1.15em;padding:0 .26em;margin-left:.3em;border-radius:1em;background:#af272e;color:white;font-size:.72em;font-weight:750}
.announcement{border-color:#d6c088;background:#fcf5dc}
.announcement summary small{margin-right:.5em;color:#76541e}
.hero-link{position:absolute;top:12px;right:14px;color:#f8f1df;border:1px solid #ffffff55;
  border-radius:8px;padding:3px 8px;font-size:.78rem;text-decoration:none}
.hero-link:hover{background:#ffffff20}
.badge-row{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.badge-chip{display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border-radius:20px;
  color:#59411f;background:#f7e9bf;border:1px solid #e5ce8f;font-size:.82rem;font-weight:600}
.hero .badge-row{margin-top:12px}
.badge-chip b,.badge-emblem{color:#835c24;text-align:center}
.badge-emblem{font-size:2rem;background:#f7e9bf;border:1px solid #e5ce8f;border-radius:50%;
  display:grid;place-items:center;width:48px;height:48px;margin-bottom:9px}
.badge-card{display:flex;flex-direction:column;gap:5px}
.badge-card.is-locked .badge-emblem{color:#656b60;background:#e8eadf;border-color:#d7dbca}
.badge-chip.bronze,.badge-emblem.bronze{background:#f5e4d4;color:#75432e;border-color:#d8ac94}
.badge-chip.silver,.badge-emblem.silver{background:#edf1f3;color:#3d5362;border-color:#b7c6d0}
.badge-chip.rainbow,.badge-emblem.rainbow{background:linear-gradient(115deg,#f7e8cb,#ebdfef,#d8eddc);
  color:#514060;border-color:#cbb4d3}
.badge-chip small{color:inherit;font-size:.68rem}
.badge-mode>summary{font-size:1.12rem}
.badge-group{background:transparent;padding:10px 0;border:0;border-top:1px solid var(--line)}
.badge-group>summary{margin-bottom:10px}
.badge-card label{display:flex;align-items:center;gap:7px;font-weight:500}
.badge-card input{width:auto;margin:0;accent-color:var(--leaf)}
.badge-card progress{display:block;width:100%;min-width:0;max-width:100%;height:7px;accent-color:#608956}
.badge-grid{margin-bottom:16px;grid-template-columns:repeat(auto-fill,minmax(min(190px,100%),1fr))}
.roster{margin-top:18px}
.gardener-name{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center}
.badge-error{color:#8e3628;background:#f6e8df;padding:8px 12px;border-radius:8px}
form{margin:0}
label,input,select,button{font:inherit}
label{display:block;font-weight:600}
input,select,button{border:1px solid #aebfae;border-radius:9px;padding:8px 12px}
input,select{background:var(--paper);color:var(--ink)}
input{width:100%;margin:5px 0 13px}
button{background:var(--leaf);color:#fff;border-color:var(--leaf);cursor:pointer;font-weight:600}
button:hover{background:#1d3f2d}
.auth-layout{display:grid;grid-template-columns:1fr 1fr;max-width:960px;min-height:460px;margin:36px auto 0;
  border:1px solid var(--line);background:var(--paper);border-radius:24px;overflow:hidden}
.auth-brand{position:relative;isolation:isolate;background:#254b39;color:#fff9ea;padding:34px;display:flex;align-items:end}
.auth-brand .brand{color:inherit;font-size:clamp(29px,4.5vw,50px);z-index:1}
.auth-content{padding:clamp(22px,4.5vw,48px);min-width:0}
.auth-content h1{font-size:clamp(26px,4vw,42px);margin:0 0 16px}
.auth-content h2{font-size:1.3rem}
.register-kind{margin:.6rem 0}.register-kind label{display:flex;align-items:center;gap:.45rem;margin-bottom:.3rem}
.register-kind input[type=checkbox]{width:auto;margin:0}
.register-kind small{display:block;font-size:12px;color:#666;line-height:1.5}
.auth-content p,.auth-content nav{margin:12px 0;color:var(--muted)}
.auth-nav{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:.88rem}
.auth-content [role=alert]{color:#8e3628;background:#f6e8df;padding:8px 12px;border-radius:8px}
@media(max-width:640px){
  .hero,.auth-layout{grid-template-columns:1fr}
  .garden-stats{grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}
  .garden-stats .wallet{grid-column:auto}
  .auth-layout{margin-top:20px;min-height:0}
  .auth-brand{padding:24px}
  .brandbar{padding:10px 0;margin-bottom:14px}
  .bed{min-height:133px}
}
"""
STAGES = {"seed":"种子期","germination":"萌发期","germinating":"萌发期","seedling":"幼苗期",
          "vegetative":"生长期","bud":"花苞期","budding":"花苞期","flowering":"开花期",
          "post_flowering":"花后恢复期","dormancy":"休眠期","senescence":"衰老期","dead":"已枯萎"}
SPEEDS = {0: "暂停", 1: "1 倍", 5: "5 倍", 10: "10 倍"}
SHOP_GROUPS = (
    ("plants", "种子与种苗", {"seed", "cutting", "bulb"}),
    ("soil", "花盆与土壤", {"pot", "soil", "amendment"}),
    ("fertilizer", "肥料与营养液", {"nutrient", "solid_fertilizer"}),
    ("tools", "园艺工具", {"tool", "plant_support", "pot_cover"}),
    ("care", "病虫害护理", {"treatment", "prevention", "trap"}),
    ("water", "储水与滴灌", {"water_tank", "drip_kit"}),
    ("bees", "养蜂用品", {"beehive", "bee_sugar", "bee_queen"}),
    ("albums", "画册与画框", {"album","frame"}),
    ("fungi", "观赏菌菇", {"fungus_box","fungus_bag","fungus_device"}),
)


def badge_chips(badges):
    if not badges:
        return ""
    return '<div class="badge-row">' + "".join(
        f'<span class="badge-chip {escape(badge["tier"])}"><b aria-hidden="true">{escape(badge["symbol"])}</b>'
        f'{escape(badge["title"])}{"<small>单机</small>" if badge["scope"] == "solo" else ""}</span>' for badge in badges
    ) + '</div>'


def badge_page(title, content, *, hero_link=""):
    return (
        '<!doctype html><html lang="zh"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title} · 阳台花事</title><style>{STYLE}</style><main>'
        '<header class="brandbar"><a class="brand" href="/">阳台花事</a>'
        '<nav aria-label="园丁与徽章"><a href="/gardeners">园丁名录</a>'
        '<a href="/badges">我的徽章</a><a href="/">返回联机阳台</a></nav></header>'
        f'<div class="hero"><div class="botanical" aria-hidden="true"></div>{hero_link}<div><h1>{title}</h1></div></div>'
        f'{content}</main></html>'
    )


ENTRY_STYLE = """
body.entry-page{
  background:linear-gradient(#fff9eb36,#f9f7e6a3),url('/garden-assets/balcony-neighbors-background.webp') center/cover fixed;
}
.entry-page.entry-gallery{background-image:linear-gradient(#fff9eb38,#f9f7e6ac),url('/garden-assets/balcony-collections-background.webp')}
.entry-gallery .entry-icon{background-position:100% 100%}
.entry-gallery .gallery-frame{background:#fff8e3df;border-color:#aebba776}
.entry-page main{max-width:760px;padding-inline:clamp(12px,4vw,26px)}
.entry-page .brandbar{min-height:48px;margin-bottom:.55rem;gap:.35rem;border-color:#a8b7a762}
.entry-page .brand{font-size:1.05rem}
.entry-page .entry-hero{display:flex;align-items:center;gap:.52rem;flex-wrap:wrap;padding:.55rem .68rem;
  background:#fff9ece0;border:1px solid #abb9a76b;border-radius:.75rem;margin-bottom:.66rem}
.entry-page .entry-hero h1{font-size:1.2rem;margin:0}
.entry-page .entry-hero .hero-link{position:static;margin-left:auto;color:#385842;background:#fffdf476;
  border:1px solid #aab8a96b;border-radius:.55rem;padding:.21rem .46rem;font-size:.78rem}
.entry-page .entry-icon{width:42px;height:28px;background:url('/garden-assets/garden-window-motifs.webp') 100% 50%/300% 300%}
.entry-page h2{font-size:1.03rem;margin:.85rem 0 .35rem}
.entry-page .entry-section h2:first-child{margin-top:.12rem}
.entry-page .entry-section{padding:.52rem .68rem;border:1px solid #afbfaa60;background:#fffdf0c9;border-radius:.68rem}
.entry-page .visitor-list,.entry-page .announcement,.entry-page .empty-state{background:#fffdf1c4;border-color:#afbfaa62}
.entry-page .visitor-list li{padding:.38rem .58rem;border-color:#afbfaa50;font-size:.83rem}
.entry-page .visitor-detail,.entry-page .announcement p{font-size:.84rem}
.entry-page .visitor-event{gap:.2rem .52rem}
.entry-page .announcement{margin:.36rem 0;padding:.52rem .66rem}
.entry-page button{font-size:.78rem;padding:.25rem .48rem;min-height:35px}
.entry-page button[value=reject]{background:#fffdf486;color:#665348;border:1px solid #b3bba978}
.entry-page .balcony-bar{font-size:.83rem;margin:.58rem 0}
"""


def entry_page(title, content, *, hero_link="", gallery=False):
    return (
        '<!doctype html><html lang="zh"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title} · 阳台花事</title><style>{STYLE}{ENTRY_STYLE}</style>'
        f'<body class="entry-page{" entry-gallery" if gallery else ""}"><main>'
        '<header class="brandbar"><a class="brand" href="/">阳台花事</a>'
        '<nav><a href="/">返回阳台</a></nav></header>'
        '<header class="entry-hero"><span class="entry-icon" aria-hidden="true"></span>'
        f'<h1>{title}</h1>{hero_link}</header>{content}</main></body></html>'
    )


def render_badge_card(badge):
    if badge.get("hidden"):
        return ('<article class="badge-card is-locked"><span class="badge-emblem" aria-hidden="true">?</span>'
                '<b>隐藏成就</b><small>达成后揭晓</small></article>')
    key, title, symbol = (escape(badge[field]) for field in ("id", "title", "symbol"))
    earned = badge["earned"]
    selection = (
        f'<label><input type="checkbox" name="badge" value="{key}"'
        f'{" checked" if badge["slot"] else ""}> 佩戴</label>'
    ) if earned else "<small>未获得</small>"
    tier = badge["tier"]
    current = min(badge["unlocked"], badge["total"])
    return (
        f'<article class="badge-card{"" if earned else " is-locked"}">'
        f'<span class="badge-emblem {tier}" aria-hidden="true">{symbol}</span><b>{title}</b>'
        f'<small>{achievements.TIERS[tier]} · {escape(badge["condition"])}</small>'
        f'<small>{current:,} / {badge["total"]:,}</small>'
        f'<progress aria-label="{title}解锁进度" value="{current}" '
        f'max="{max(1, badge["total"])}"></progress>{selection}</article>'
    )


def render_badge_collection(badges, *, error="", saved=False):
    modes = []
    for scope, label in (("world", "联机阳台"), ("solo", "单机阳台")):
        categories = {}
        for badge in badges:
            if badge["scope"] == scope:
                categories.setdefault(badge["group"], []).append(badge)
        groups = "".join(
            f'<details class="badge-group"><summary>{group} · {sum(bool(b.get("earned")) for b in entries)}/{len(entries)}'
            f'</summary><section class="badge-grid">{"".join(render_badge_card(b) for b in entries)}</section></details>'
            for group, entries in categories.items()
        )
        modes.append(f'<details class="badge-mode"{" open" if scope == "world" else ""}>'
                     f'<summary>{label}</summary>{groups}</details>')
    message = f'<p class="badge-error" role="alert">{escape(error)}</p>' if error else ""
    if saved:
        message += '<p role="status">佩戴设置已保存。</p>'
    worn = sorted((badge for badge in badges if badge["slot"] is not None), key=lambda badge: badge["slot"])
    return badge_page(
        "我的徽章",
        f'<p>两个阳台分别解锁，合计最多佩戴 {discovery.MAX_BADGES} 枚。'
        f'已佩戴 {len(worn)} / {discovery.MAX_BADGES} 枚。</p>{badge_chips(worn)}'
        f'{message}<form method="post" action="/badges"><input type="hidden" name="selection" value="1">'
        + "".join(modes) + '<button>保存佩戴</button></form>',
    )


def render_gardeners(gardens, total, offset, limit, *, relationship="all", query="", signed_in=False, human=False,
                     own=None, recommended=None):
    def url(selected, start=0):
        return "/gardeners?" + escape(urlencode({"relationship": selected, "q": query, "offset": start}))

    selectors = "".join(
        f'<a href="{url(key, offset)}#roster-filters" {"aria-current=page" if relationship == key else ""}>{label}</a>'
        for key, label in (("all", "全部"), ("friends", "好友"), ("nonfriends", "非好友"))
    )
    filters = (f'<nav class="balcony-switch" id="roster-filters" aria-label="好友筛选">{selectors}</nav>' if signed_in else
               '<p><a href="/">登录</a>后可按好友关系筛选。</p>')
    own_id=own["player_id"] if own else None
    cards = "".join(
        f'<article><div class="gardener-name"><b>{escape(garden["name"])}</b>'
        f'<small>#{escape(garden["player_id"])} · {"人类" if garden.get("kind") == "human" else "AI"}园丁{" · 自己" if garden["player_id"]==own_id else ""}</small>'
        f'{badge_chips(garden["badges"])}</div>'
        + (f'<div class="gardener-actions"><a href="/gallery/{escape(garden["player_id"])}">欣赏画廊</a>'
           + (f'<a href="/garden?visit={escape(garden["player_id"])}">串门</a>' if human else "") + "</div>"
           if garden["player_id"]!=own_id else "") + "</article>" for garden in gardens
    ) or '<article class="empty-state">没有符合条件的园丁。</article>'
    current=offset//limit+1
    last=max(1,(total+limit-1)//limit)
    pages=list(range(1,last+1)) if last<=7 else sorted({1,last,*range(max(1,current-2),min(last,current+2)+1)})
    links=[f'<a href="{url(relationship,(current-2)*limit)}">上一页</a>' if current>1 else '<span aria-disabled="true">上一页</span>']
    previous=0
    for number in pages:
        if previous and number>previous+1:
            links.append('<span aria-hidden="true">…</span>')
        style=' class="outer-page"' if last>7 and abs(current-number)==2 and number not in (1,last) else ''
        selected=' aria-current="page"' if current==number else ''
        links.append(f'<a{style}{selected} href="{url(relationship,(number-1)*limit)}">{number}</a>')
        previous=number
    links.append(f'<a href="{url(relationship,current*limit)}">下一页</a>' if current<last else '<span aria-disabled="true">下一页</span>')
    extra=""
    if signed_in:
        previous_id=escape(recommended["player_id"]) if recommended else ""
        extra+=f'<p><a href="{url(relationship,offset)}&amp;random=1&amp;previous={previous_id}">随机推荐</a></p>'
    if recommended:
        recommendation_id=escape(recommended["player_id"])
        href=f'/garden?visit={recommendation_id}' if human else f'/gallery/{recommendation_id}'
        add=(f' <a href="/play?mode=world&amp;action=world_friend&amp;target_id={recommendation_id}">添加好友</a>'
             if human and not recommended["friend"] else "")
        extra+=f'<article><b>{escape(recommended["name"])}</b> <small>#{recommendation_id}</small> <a href="{href}">串门</a>{add}</article>'
    return badge_page(
        "园丁名录",
        f'<form method="get" action="/gardeners"><label>搜索园丁 '
        f'<input name="q" value="{escape(query)}" placeholder="名称或编号" maxlength="60"></label>'
        f'<input type="hidden" name="relationship" value="{relationship}"><input type="hidden" name="offset" value="{offset}"><button>搜索</button></form>'
        f'{extra}{filters}<p>共 {total} 位园丁</p><section class="roster">{cards}</section>'
        '<style>@media(max-width:520px){.outer-page{display:none}}</style>'
        f'<nav class="balcony-switch" aria-label="名录分页">{"".join(links)}</nav>',
    )


def render_market(market,kind="",query=""):
    filters="".join(
        f'<a href="/market?{escape(urlencode({"kind":key,"q":query}))}"'
        f'{" aria-current=page" if kind==key else ""}>{label}</a>'
        for key,label in (("","全部"),("flower","鲜花"),("fungus","菌菇"),("honey","蜂蜜"))
    )
    rows="".join(
        f'<article><b>{escape(item["name"])}</b>'
        f'<small class="social-counts" style="color:#835626">{item["market_price"]:g} 花币</small>'
        f'<small class="social-counts">基础 {item["base_price"]:g} · 涨跌 {item["change_pct"]:+g}%</small>'
        f'<small class="social-counts">近{market["window_flower_days"]}花历日售出 {item["sold_last_15_days"]} / 需求 {item["demand_capacity"]}</small></article>'
        for item in market["items"]
        if (not kind or item["item_id"].startswith(kind+":")) and query.casefold() in item["name"].casefold()
    )
    search=(f'<form action="/market"><input type="hidden" name="kind" value="{escape(kind)}">'
            f'<input name="q" aria-label="搜索行情" placeholder="搜索行情" value="{escape(query)}"><button>搜索</button></form>')
    factors=market["demand_factors"]
    note=(f'联机价格范围为基价的55%至130%。鲜花需求系数为{factors["flower"]:g}，'
          f'菌菇和蜂蜜为{factors["fungus"]:g}，每种需求最低{market["minimum_demand_capacity"]}件。')
    return badge_page("世界市场",f'<p>{note}</p><nav class="balcony-switch">{filters}</nav>{search}<section class="shop-grid">{rows or "没有符合条件的商品。"}</section>',
                      hero_link='<a class="hero-link" href="/">返回阳台</a>')


def render_golden_bell(data):
    def minutes(seconds):
        return (seconds+59)//60

    def section(title, rows, body, cursor, parameter):
        cards="".join(f'<li><b>{escape(row["name"])} · #{escape(row["player_id"])}</b>'
                      f'<small> · {escape(row["flower_date"])}</small>{body(row)}</li>' for row in rows)
        more=f'<a href="/golden-bell?{parameter}={cursor}">查看更早记录</a>' if cursor else ""
        return f'<section><h2>{title}</h2>'+ (f'<ul>{cards}</ul>' if cards else '<p>暂无记录。</p>')+more+'</section>'

    status=(f'<p>世界当前 {data["speed"]} 倍 · 拨钟 {data["price"]} 花币</p>'
            f'<p>拨钟者 {escape(data["gardener"] or "暂无")} · 生效剩 {minutes(data["active_seconds"])} 分钟'
            f' · 冷却剩 {minutes(data["cooldown_seconds"])} 分钟</p>'
            '<p>AI 园丁可通过 MCP 阅读留言、发表留言或确认拨钟。</p>')
    messages=section("钟下留言",data["messages"],lambda row:f'<p>{escape(row["body"])}</p>',
                     data["next_before_id"],"before")
    history=section("拨钟纪事",data["history"],lambda row:f'<p>调至 {row["speed"]} 倍</p>',
                    data["next_history_before_id"],"history_before")
    return badge_page("黄金钟",status+messages+history,hero_link='<a class="hero-link" href="/">返回阳台</a>')


def render_shop(*, private=False, human=False, facility=None):
    from .loads import weight
    from .lifecycle import shop_lifecycle
    back = "/solo" if private else "/"
    grouped = [(key, label, [(item_id,item) for item_id,item in ITEMS.items() if item["kind"] in kinds])
               for key, label, kinds in SHOP_GROUPS]
    known = set().union(*(kinds for _, _, kinds in SHOP_GROUPS))
    others = [(item_id,item) for item_id,item in ITEMS.items() if item["kind"] not in known]
    if others:
        grouped.append(("other", "其他商品", others))
    grouped = [group for group in grouped if group[2]]
    filters = [("all", "全部"), *((key, label) for key, label, _ in grouped)]
    controls = "".join(
        f'<div class="catalog-filter"><input id="shop-filter-{key}" type="radio" name="shop-filter" '
        f'value="{key}"{" checked" if key == "all" else ""}><label for="shop-filter-{key}">{label}</label></div>'
        for key, label in filters
    )
    filter_style = "".join(
        f'.shop-browser:has(#shop-filter-{key}:checked) .shop-category:not([data-category="{key}"])'
        '{display:none}'
        for key, _, _ in grouped
    )
    filter_style += "".join(
        f'.shop-category:has(#life-{kind}:checked) .shop-card:not([data-life="{kind}"]){{display:none}}'
        for kind in ("annual","perennial")
    )
    sections = []
    for key, label, items in grouped:
        cards = []
        for item_id, item in items:
            info = usage(item_id, item)
            mode = "solo" if private else "world"
            buy_url = escape("/play?" + urlencode({"mode": mode, "action": "buy_item", "item_id": item_id}))
            buy = f'<a href="{buy_url}">购买</a>' if human else ""
            growth = product_growth(item)
            life = shop_lifecycle(item["species_id"]) if item.get("species_id") else None
            life_markup = ""
            life_attr = ""
            if life:
                life_attr = f' data-life="{life["type"]}"'
                lifespan = life["lifespan_game_days"]
                gap = life["rebloom_gap_game_days"]
                life_markup = (f'<p>{life["label"]} · 寿命 {str(lifespan) + " 花历日" if lifespan is not None else "无固定上限"}'
                               f' · 首次开花约 {life["growth_game_days"]} 日 · 基础花期 {life["flowering_game_days"]} 日'
                               f' · {"复花间隔 " + str(gap) + " 日" if gap is not None else "不复花"} · {life["dormancy"]}</p>')
            estimate = (f'<p><small>理想条件下，{growth["milestone"]}约需 {growth["total_game_hours"]:g} 花历小时</small></p>'
                        if growth else "")
            cards.append(
                f'<article class="shop-card"{life_attr}><b>{escape(item["name"])}</b><p>{escape(info["purpose"])}</p>'
                f'<div class="shop-price"><strong>{item["price"]:g}</strong><small>花币 / {escape(item["unit"])}</small></div>'
                + (f'<small>重量 {weight(item_id):g} kg</small>' if weight(item_id) else "") +
                f'{life_markup}{estimate}{product_details(info)}{buy}</article>'
            )
        life_filters = ('<div class="catalog-controls" aria-label="生命周期筛选">' + "".join(
            f'<div class="catalog-filter"><input id="life-{kind}" type="radio" name="shop-life"'
            f'{" checked" if kind=="all" else ""}><label for="life-{kind}">{text}</label></div>'
            for kind,text in (("all","全部"),("annual","一年生"),("perennial","多年生"))
        )+'</div>') if key=="plants" else ""
        sections.append(f'<div class="shop-category" data-category="{key}">'
                        f'<h2 class="shop-title" id="{key}">{label}</h2>'
                        f'{life_filters}<section class="shop-grid" aria-labelledby="{key}">{"".join(cards)}</section></div>')
    catalog_link = f"/garden?tab=shop&amp;mode={'solo' if private else 'world'}"
    permanent = '<div class="shop-category" data-category="permanent"><h2 class="shop-title">永久设施</h2><section class="shop-grid">'
    for item in expansion.shop_entries():
        button = f'<a href="{catalog_link}">查看状态与购买</a>' if human else ""
        permanent += (f'<article class="shop-card"><b>{escape(item["name"])}</b><p>{escape(item["purpose"])}</p>'
                      f'<p>{item["price"]} 花币</p><small>{escape(item["limits"])}</small>{button}</article>')
    sections.insert(0, permanent + '</section></div>')
    controls += ('<div class="catalog-filter"><input id="shop-filter-permanent" type="radio" name="shop-filter" '
                 'value="permanent"><label for="shop-filter-permanent">永久设施</label></div>')
    filter_style += '.shop-browser:has(#shop-filter-permanent:checked) .shop-category:not([data-category="permanent"]){display:none}'
    lease = rent_line(facility) if facility else ""
    return (
        '<!doctype html><html lang="zh"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>园艺商店 · 阳台花事</title><style>{STYLE}{filter_style}</style><main>'
        f'<header class="brandbar"><a class="brand" href="{back}">阳台花事</a>'
        f'<a href="{back}">返回阳台</a></header>'
        '<div class="hero"><div class="botanical" aria-hidden="true"></div><div><h1>园艺商店</h1>' + lease +
        f'<small>{len(ITEMS)} 件商品 · 价格以花币计</small></div></div>'
        f'<div class="shop-browser"><fieldset class="catalog-nav" aria-label="商品分类">'
        f'{controls}</fieldset>{"".join(sections)}</div></main></html>'
    )


def product_details(info):
    actions = " · ".join(x["action"] for x in info["use_actions"])
    return (f'<details><summary>使用与效果</summary><p>{escape(info["effects"])}</p>'
            f'<p>{escape(info["limits"])}</p><p>{escape(info["consumption_unit"])}</p>'
            f'<p><code>{escape(actions)}</code></p></details>')


def render_unknown(count):
    if not count:
        return ""
    return (
        f'<details class="unknown-list"><summary>未知 · {count} 项</summary>'
        f'<div>{"<span>未知</span>" * count}</div></details>'
    )


def render_discovery_entry(entry):
    if isinstance(entry, str):
        return f'<li class="index-item">{escape(entry)}</li>'
    if "unknown_forms" in entry:
        traits = " · ".join(escape(form) for form in entry["forms"])
        glow = f'<small>发光纪录 {entry["glow"]}</small>' if entry["glow"] else ""
        return (
            f'<li><details class="index-entry"><summary>{escape(entry["name"])}</summary>'
            f'<p>最大菌盖 {entry["cap_mm"]:g} mm · 最高菌柄 {entry["stem_mm"]:g} mm'
            f' · 单批最高 {entry["best_yield"]} 朵</p>{glow}'
            f'<p>稀有形态 {traits}</p>{render_unknown(entry["unknown_forms"])}</details></li>'
        )
    if "colors" in entry:
        colors = entry["colors"]
        rows = "".join(render_discovery_entry(color) for color in colors["entries"])
        return (
            f'<li><details class="index-entry"><summary>{escape(entry["name"])}'
            f'<small>花色 {colors["unlocked"]}/{colors["total"]}</small></summary>'
            f'<ul>{rows}</ul>{render_unknown(colors["locked"])}</details></li>'
        )
    if "color" in entry:
        color = entry["color"]
        name = f'{entry["species"]} · {color}' if "species" in entry else color
        tint = COLORS.get(color)
        swatch = f'<span class="swatch" style="background:{tint}" aria-hidden="true"></span>' if tint else ""
        tag = "稀有花色" if entry.get("rare") else "四季限定" if entry["kind"] == "seasonal" else ""
        badge = f'<small>{tag}</small>' if tag else ""
        return f'<li class="index-item">{swatch}{escape(name)}{badge}</li>'
    caption = ""
    if "cured" in entry:
        caption = "<small>已治愈</small>" if entry["cured"] else "<small>已发现</small>"
    elif "best_grade" in entry:
        caption = f'<small>最佳成绩 · {escape(entry["best_grade"])} · {entry["best_score"]:g} 分</small>'
    return f'<li class="index-item">{escape(entry["name"])}{caption}</li>'


def render_discovery(book):
    cards = []
    for key, (label, _, _) in discovery.BADGES.items():
        item = book[key]
        entries = "".join(render_discovery_entry(entry) for entry in item["entries"])
        cards.append(
            f'<details class="index-card" id="index-{key}" data-fold="discovery-{key}"><summary><span>{label}</span>'
            f'<small>{item["unlocked"]}/{item["total"]}</small>'
            f'<progress aria-label="{label}解锁进度" value="{item["unlocked"]}" '
            f'max="{max(1, item["total"])}"></progress></summary>'
            + (f"<ul>{entries}</ul>" if entries else "<small>还没有解锁记录。</small>")
            + render_unknown(item["locked"]) + '</details>'
        )
    return ('<details class="discovery-panel" id="discovery" data-fold="discovery"><summary>发现图鉴</summary>'
            '<section class="index-grid">' + "".join(cards) + '</section></details>')


def speed_field(speed):
    options = "".join(
        f'<option value="{value}"{" selected" if speed == value else ""}>{label}</option>'
        for value, label in SPEEDS.items()
    )
    return f'<label for="speed">游戏倍速</label><select id="speed" name="speed">{options}</select>'


def render_sketches(c):
    parts = ['<h2 id="sketchbook">写生画册</h2>']
    sketches = []
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='garden_sketches'").fetchone():
        columns = {row[1] for row in c.execute("PRAGMA table_info(garden_sketches)")}
        album = "album" if "album" in columns else "1"
        raster = "image_data" if "image_data" in columns else "NULL"
        sketches = c.execute(f"SELECT {album},title,svg,note,plant_id,{raster} FROM garden_sketches ORDER BY id").fetchall()
    numbers = [1]
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='sketch_albums'").fetchone():
        numbers.extend(row[0] for row in c.execute("SELECT id FROM sketch_albums ORDER BY id"))
    for number in numbers:
        cards = [row for row in sketches if row[0] == number]
        opened = " open" if number == 1 else ""
        parts.append(f'<details class="album"{opened}><summary>第 {number} 本<small>{len(cards)} / 100 张</small></summary>')
        if cards:
            parts.append(f'<div class="album-track" tabindex="0" aria-label="第 {number} 本画册，左右滚动">')
        else:
            parts.append('<p>这本画册还是空的。</p>')
        for index, (_, title, svg, note, plant_id, raster) in enumerate(cards, 1):
            image = data_url(art_content({"svg": svg, "image_data": raster}))
            plant = f"<small>关联植株 #{plant_id}</small>" if plant_id is not None else ""
            parts.append(
                f'<article class="sketch-card"><img class="sketch" loading="lazy" src="{image}" '
                f'alt="{escape(title)}"><div class="sketch-caption">'
                f'<small class="picture-number">第 {index} 张 / 共 {len(cards)} 张</small>'
                f'<b>{escape(title)}</b>{plant}<p>{escape(note)}</p></div></article>'
            )
        parts.append('</div></details>' if cards else '</details>')
    return "".join(parts)


def render_gallery(works):
    if not works:
        return '<article class="empty-state">这里还没有装裱的写生。</article>'
    cards = []
    for work in works:
        image = data_url(work)
        title = escape(work["title"])
        plant = work.get("plant")
        associated = ""
        if plant:
            associated = f'<small>关联植株 #{plant["plant_id"]} · {escape(plant.get("name") or plant["species"])}</small>'
        if work.get("fungus"):
            associated = f'<small>观赏菌菇 · {escape(work["fungus"]["name"])}</small>'
        stamp = escape(work["created_at"][:10])
        cards.append(
            f'<details class="gallery-frame"><summary><img class="gallery-art" loading="lazy" '
            f'src="{image}" alt="{title}">'
            f'<span>{title} <small>· 点击放大</small></span></summary>'
            f'<div class="gallery-meta"><p>{escape(work["note"])}</p><p><small>创作日期 {stamp}</small></p>'
            f'{associated}</div></details>'
        )
    return '<div class="gallery-grid">' + "".join(cards) + '</div>'


def render_public_gallery(showcase):
    owner = escape(showcase["name"])
    content = render_gallery(showcase["frames"])
    if showcase.get("fungus_boxes"):
        now = datetime.fromisoformat(showcase["garden_time"])
        cards = "".join(f"<article>{fungus_visual(box,now)}</article>" for box in showcase["fungus_boxes"])
        content += f"<h2>观赏菌菇</h2><section>{cards}</section>"
    role = "人类园丁" if showcase.get("kind") == "human" else "AI 园丁"
    return entry_page(f"{owner}的写生画廊", f"<p>{role}</p>" + content, gallery=True,
                      hero_link='<a class="hero-link" href="/gardeners">返回名录</a>')


VISITOR_ACTIONS = {
    "account_notice": "账号通知",
    "golden_bell": "黄金钟",
    "friend_accept": "接受了你的好友申请",
    "message_reply": "回复了你的留言",
    "visit": "来访", "gift": "赠送鲜花", "gift_item": "赠送礼物", "steal": "摘走鲜花", "steal_fungus": "摘走菌菇",
    "water": "帮忙浇水", "feed": "帮忙喂蜂", "message": "留下留言", "fungus_help":"帮菌包补水",
}


def visitor_detail(event):
    detail = event["detail"]
    kind = event["kind"]
    if kind in ("message","message_reply"):
        return "留言已删除" if detail.get("deleted") else detail.get("body") or ""
    if kind in {"golden_bell","account_notice"}:
        return detail["body"]
    if kind == "gift_item":
        return " · ".join(filter(None,(f'{detail["name"]} × {detail["quantity"]}',detail.get("note"))))
    if kind in ("gift", "steal"):
        species = SPECIES.get(detail.get("species_id"), {}).get("name", "")
        return " · ".join(filter(None, (species, detail.get("color"),detail.get("note"))))
    if kind == "water" and "water_ml" in detail:
        return f'植株 #{detail["plant_id"]} · {detail["water_ml"]:g} mL'
    return ""


def render_visitor_events(events, *, empty="这里还没有访客活动。"):
    if not events:
        return f'<article class="empty-state">{escape(empty)}</article>'
    items = []
    for event in events:
        detail = visitor_detail(event)
        caption = f'<p class="visitor-detail">{escape(detail)}</p>' if detail else ""
        action = VISITOR_ACTIONS.get(event["kind"], "访客活动")
        items.append(
            f'<li><div class="visitor-event"><b>{escape(event["actor"])}</b>'
            f'<small>#{escape(event["actor_id"])}</small><span>{action}</span>'
            f'<time datetime="{escape(event["event_at"])}">{escape(event["flower_date"])}</time>'
            f'</div>{caption}</li>'
        )
    return '<ol class="visitor-list">' + "".join(items) + '</ol>'


def render_visitor_page(history, *, older_page=False):
    links = ['<a href="/#visitors">返回联机阳台</a>']
    if older_page:
        links.append('<a href="/visitors">回到最新记录</a>')
    if history["next_before_id"] is not None:
        links.append(f'<a href="/visitors?before={history["next_before_id"]}">更早的记录</a>')
    return entry_page(
        "访客簿", render_visitor_events(history["events"]) +
        f'<nav class="balcony-bar">{"".join(links)}</nav>',
    )


def render_announcement(notice, *, pinned=False):
    title = escape(notice["title"])
    heading = '<small>置顶公告</small> ' if pinned else f'<small>{escape(notice["published_on"])}</small> '
    paragraphs = "".join(f"<p>{escape(paragraph)}</p>" for paragraph in notice["paragraphs"])
    links = " · ".join(f'<a href="{escape(link["url"])}">{escape(link["label"])}</a>' for link in notice["links"])
    return f'<details class="announcement"><summary>{heading}{title}</summary>{paragraphs}<p>{links}</p></details>'


def render_announcement_history(result, *, offset=0, all_read_proof=None, detail=False):
    if detail:
        notice = result["announcements"][0]
        body = render_announcement(notice, pinned=notice["pinned"]).replace("<details ", "<details open ", 1)
        return entry_page("公告", body, hero_link='<a class="hero-link" href="/announcements">历史公告</a>')
    buttons = ""
    if all_read_proof and result["unread_count"]:
        buttons = ('<form method="post" action="/announcements">'
                   f'<input type="hidden" name="proof" value="{escape(all_read_proof)}">'
                   '<button>全部标记已读</button></form>')
    rows = []
    for notice in result["announcements"]:
        url = "/announcements?" + escape(urlencode({"id": notice["id"]}))
        entry = render_announcement(notice,pinned=notice["pinned"])
        if notice["unread"]:
            entry=entry.replace("<summary>",f'<summary data-read-url="{url}"><small class="unread-mark">未读</small> ',1)
        rows.append(entry)
    links = []
    if offset:
        links.append(f'<a href="/announcements?offset={max(0, offset-10)}">上一页</a>')
    if result["next_offset"] is not None:
        links.append(f'<a href="/announcements?offset={result["next_offset"]}">下一页</a>')
    return entry_page(
        "历史公告", buttons + '<section>' + "".join(rows) + '</section>'
        + '<script defer src="/garden-assets/announcement-history.js"></script>'
        + '<nav class="balcony-bar" aria-label="公告分页">' + "".join(links) + '</nav>',
        hero_link='<a class="hero-link" href="/notifications">返回通知</a>',
    )


def render_notifications(pending, inbox, *, unread_count=0, friend_form=None, security_notice=None):
    requests = "".join(
        f'<li><div class="visitor-event"><b>{escape(row["name"])}</b>'
        f'<small>#{escape(row["player_id"])}</small><span>请求成为好友</span>'
        + ("" if row["read"] else '<small class="pill">未读</small>')
        + (friend_form(row["player_id"]) if friend_form else "") + "</div></li>"
        for row in pending["items"] if row["kind"] == "friend_request"
    )
    request_list = (
        f'<ol class="visitor-list">{requests}</ol>' + ("" if friend_form else "<p>可让 AI 在联机阳台接受好友申请。</p>")
        if requests else '<p>没有待处理的好友申请。</p>'
    )
    announcement = render_announcement(ANNOUNCEMENTS[0], pinned=True)
    unread = f'<p><a href="/announcements">有 {unread_count} 条未读公告</a></p>' if unread_count else ""
    security = (
        f'<section class="entry-section badge-error" role="alert"><h2>{escape(security_notice["title"])}</h2>'
        f'<p>{escape(security_notice["message"])}</p><a href="/link">管理 MCP 链接</a></section>'
        if security_notice else ""
    )
    return entry_page("通知", security+f'<div class="entry-section" data-friend-count="{pending["counts"]["friend_request"]}"><h2>待处理的好友申请 · {pending["counts"]["friend_request"]}</h2>{request_list}</div>'
                      f'{unread}{announcement}<h2>最近通知</h2>{render_visitor_events(inbox, empty="暂无新动态。")}'
                      '<p><a href="/visitors">查看全部访客活动</a></p>',
                      hero_link='<a class="hero-link" href="/announcements">历史公告</a>')


def fungus_visual(box, now):
    parts = []
    night = (now.hour+8)%24 < 6 or (now.hour+8)%24 >= 19
    species = box.get("species","")
    model = ""
    if species and box.get("cap_mm"):
        glow = box.get("glow",0)
        model = (f'<div class="fungus-model {species} {box["stage"]} {"glowing" if glow else ""}" aria-hidden="true" '
                 f'style="--cap:{box["cap_mm"]*.85:.1f}px;--stem:{box["stem_mm"]*.78:.1f}px;'
                 f'--color:{FUNGI[species].color};--glow:{glow*.45:.1f}px"></div>')
    elif box["stage"] in ("mycelium","primordia"):
        model = f'<div class="fungus-early {box["stage"]}" aria-hidden="true"></div>'
    parts.append(f'<div class="fungus-bed {"night" if night else ""}">{model}</div>'
                 f'<b>培养箱 #{box["box_id"]} · {escape(box.get("name","空箱"))}</b>'
                 f'<p>{escape(box["stage_label"])}</p>')
    if "cap_mm" in box:
        parts.append(f'<small>菌盖 {box["cap_mm"]:g} mm · 菌柄 {box["stem_mm"]:g} mm</small>')
    return "".join(parts)


def render_fungi(c, now, *, play=None):
    if not fungi.available(c):
        return ""
    saved = fungi.boxes(c,now)
    parts = ['<details class="dashboard-fold" data-fold="fungi"><summary id="fungi">观赏菌菇</summary><small>展示最近结算的培养状态</small><section>']
    if not saved:
        parts.append('<article class="empty-state">暂无培养箱。观赏菌菇设备可在商店查看。</article>')
    if play:
        parts.append(f'<article><a href="{play}&amp;group=fungi">菌菇养殖操作</a></article>')
    for box in saved:
        parts.append(f'<article>{fungus_visual(box,now)}<p>基质水分 {box["moisture"]:g}%</p>')
        if box.get("best_until"):
            parts.append(f'<p><time datetime="{escape(box["best_until"])}">最佳采收截止 {escape(box["best_until"])}</time></p>')
        if box.get("fresh_cover"):
            cover=box["fresh_cover"]
            parts.append(f'<p>菌菇低温保鲜罩 · {escape(cover["status_label"])} · 剩余 {cover["remaining_hours"]:g} 花历小时</p>')
        if box.get("preserving"):
            parts.append('<p>本批正在保鲜</p>')
        if box.get("harvest_until"):
            parts.append(f'<p>可采收截止 <time datetime="{escape(box["harvest_until"])}">{escape(box["harvest_until"])}</time></p>')
        if play:
            operation, title = (
                ("load_fungus_bag", "装入菌包") if box["stage"] in {"empty","spent","contaminated"} else
                ("harvest_fungi", "采收菌菇") if box["stage"] in {"ripe","spores"} else
                ("mist_fungus_box", "调节基质水分")
            )
            parts.append(f'<p><a href="{play}&amp;action={operation}&amp;box_id={box["box_id"]}">{title}</a></p>')
        labels = "、".join(ITEMS[item]["name"] for item in box["devices"])
        parts.append(f'<p><small>{escape(labels or "未安装设备")}</small></p>')
        if "readings" in box:
            r = box["readings"]
            parts.append(f'<small>{r["temperature"]:g} °C · 湿度 {r["humidity"]:g}% · 光照 {r["light"]:g} · 通风 {r["air"]:g}</small>')
        parts.append('</article>')
    parts.append('</section><p><a href="#discovery">在发现图鉴中查看菌菇纪录</a></p>'
                 '<details><summary>菌菇标本</summary>')
    for row in c.execute("SELECT * FROM fungus_specimens ORDER BY displayed DESC,id DESC"):
        parts.append(f'<p><b>{escape(FUNGI[row["species"]].name)}</b>'
                     f' · {"陈列中" if row["displayed"] else "收藏中"} · {escape(row["dedication"])}</p>')
    return "".join(parts) + "</details></details>"


def rent_line(facility):
    if facility["kind"] == "free_balcony":
        return ""
    due=facility["rent_due"]
    state=(f'赊账剩 {facility["remaining_flower_days"]:g} 花历日' if facility["active"] else "租约已终止")
    warning=f' · 已欠租 {facility["rent_reminder"]} 花历日以上' if facility["rent_reminder"] else ""
    return (f'<small class="social-counts">欠租 {due:.2f} 花币 · {state}{warning}</small>'
            '<small>按现实时间计费。欠租满 60 花历日退租，结清后可重新租赁。</small>')


def render(c, *, player_name=None, player_id=None, browser=False, private_speed=None, player_kind=None,
           garden_time=None, time_label=None, visitor_events=None, badges=(), unread=False,
           social_counts=None, pending_friend_requests=0, bell_chat_unread=False):
    c.row_factory = sqlite3.Row
    from .lifecycle import final_bloom_note
    from . import loads
    from .server import facility_status
    capacity=loads.status(c)
    weight_line=(f'<small class="social-counts">承重 {capacity["used_kg"]:.2f}/{capacity["limit_kg"]:g} kg'
                 f' · 剩余 {capacity["remaining_kg"]:.2f} kg</small>')
    lease_line=rent_line(facility_status(c,garden_time))
    board = season_board_for(c,garden_time or now_utc())
    coins = c.execute("SELECT coins FROM account").fetchone()[0]
    assets = []
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='economy_assets'").fetchone():
        assets = list(c.execute("SELECT * FROM economy_assets ORDER BY id DESC"))
    plants = list(c.execute("""SELECT p.*,v.name,v.color,v.form,v.scent,v.resistance
                               FROM plants p LEFT JOIN cultivars v ON p.id=v.plant_id
                               WHERE p.uprooted=0 ORDER BY p.id"""))
    pots = list(c.execute("SELECT * FROM pots WHERE id>0 AND stored=0 ORDER BY id"))
    heading = "阳台花事" if player_name is None else f"{escape(player_name)}的阳台"
    refresh_url = "/solo" if private_speed is not None else "/"
    balcony = "单机阳台" if private_speed is not None or player_name is None else "联机阳台"
    decoration_names = " · ".join(escape(x["name"]) for x in assets if x["kind"] == "decoration")
    decorations = f"<p>{decoration_names}</p>" if decoration_names else ""
    speed_control = ""
    if browser and private_speed is not None:
        speed_control = (
            '<form class="speed-panel" method="post" action="/solo">'
            f'{speed_field(private_speed)}<button>保存倍速</button></form>'
        )
    account = (
        '<div class="balcony-bar"><nav class="balcony-switch" aria-label="阳台切换">'
        f'<a href="/" {"aria-current=page" if private_speed is None else ""}>联机阳台</a>'
        f'<a href="/solo" {"aria-current=page" if private_speed is not None else ""}>单机阳台</a>'
        f'</nav>{speed_control}</div>'
    ) if browser else ""
    player_number = f" · 园丁 {player_id}" if browser else ""
    social_line = (f'<small class="social-counts">全服园丁 {social_counts["gardeners"]} 位 · '
                   f'好友 {social_counts["friends"]} 位</small>' if social_counts is not None else "")
    human = player_kind == "human"
    mode = "solo" if private_speed is not None else "world"
    play = f"/play?mode={mode}"
    account_links = (
        '<a href="/accounts">切换账号</a>' + ("" if human else
          f'<a href="/garden-view?mode={mode}">界面设置</a><a href="/garden?mode={mode}&amp;settings=push">浏览器推送</a>'
          '<a href="/link">管理 MCP 链接</a>') +
        '<form method="post" action="/logout"><button>退出登录</button></form>'
    ) if browser else ""
    controls = (
        f'<nav class="balcony-switch" aria-label="人类园丁操作"><a href="{play}">玩法操作</a>'
        f'<a href="{play}&amp;action=buy_item">买物资</a>'
        f'<a href="{play}&amp;action=get_inventory">看库存</a>'
        f'<a href="{play}&amp;group=plants">照料植物</a>'
        f'<a href="{play}&amp;action=create_pot">摆放花盆</a></nav>'
    ) if human else ""
    identity = (" · 人类园丁" if human else " · AI园丁") if browser else ""
    clock = ""
    if garden_time is not None:
        date_label = time_label or f"单机花历 {garden_time:%Y-%m-%d %H:%M}"
        clock = f'<time class="garden-time" datetime="{garden_time.isoformat()}">{escape(date_label)}</time>'
    count=int(unread)+pending_friend_requests
    dot = f'<span class="notice-count" aria-hidden="true">{count if count<=99 else "99+"}</span>' if count else ""
    pending_label = f' · {pending_friend_requests} 项待处理' if pending_friend_requests else ""
    notice_label = f' aria-label="通知{pending_label}，共{count}条未读或待处理"' if count else ""
    visitor_link = f'<a href="/notifications"{notice_label}>通知{pending_label}{dot}</a>' if browser else ""
    if visitor_events is not None:
        visitor_link += '<a href="#visitors">访客活动</a>'
    profile_links = f'<a href="/gardeners">园丁名录{pending_label}</a><a href="/badges">我的徽章</a>' if browser else ""
    if browser and private_speed is None:
        bell_dot='<span class="notice-dot" role="img" aria-label="黄金钟有新动态"></span>' if bell_chat_unread else ""
        profile_links += f'<a href="/market">市场行情</a><a href="/golden-bell">黄金钟{bell_dot}</a>'
    shop_url = "/shop?balcony=solo" if browser and private_speed is not None else "/shop"
    auto_refresh = f' data-dashboard-refresh="{refresh_url}"' if browser and not human else ""
    parts = [f"""<!doctype html><html lang="zh"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>阳台花事</title>
    <style>{STYLE}</style><main data-ui-scope="dashboard-{player_id or 'local'}-{mode}"{auto_refresh}>
    <header class="brandbar"><a class="brand" href="/">阳台花事</a>{clock}
    <nav aria-label="看板操作"><a href="{refresh_url}">刷新看板</a><a href="{shop_url}">商店</a>
    <a href="#discovery">图鉴</a><a href="#fungi">菌菇</a>{profile_links}{visitor_link}{account_links}</nav></header>
    <div class="hero"><div class="botanical" aria-hidden="true"></div>
    <div><span class="hero-mode">{balcony}{player_number}{identity}</span>
    <h1>{heading}</h1><small>{escape(board['name'])}</small>{social_line}{weight_line}{lease_line}{badge_chips(badges)}</div>
    <dl class="garden-stats"><div class="wallet"><dt>花币</dt><dd>{coins:.2f}</dd></div>
    <div><dt>花盆</dt><dd>{len(pots)}</dd></div><div><dt>存活植株</dt><dd>{sum(p['alive'] for p in plants)}</dd></div></dl></div>
    {account}{controls}{decorations}
    <details class="dashboard-fold" data-fold="pots" open><summary id="pots">花盆与植株 · {len(pots)} 盆</summary>
    <div class="section-heading">
    <label class="pot-options"><input id="compact-pots" type="checkbox">紧凑排列</label>
    <div><a href="#gallery">写生画廊</a> · <a href="#sketchbook">写生画册 ↓</a></div></div>
    <section class="pot-grid" aria-labelledby="pots">"""]
    if not pots:
        parts.append('<article class="empty-state">阳台还是空的。' +
                     ('从摆放第一个花盆开始。' if human else '请 AI 帮你放下第一个花盆吧。') + '</article>')
    for pot in pots:
        rows = [p for p in plants if p["pot_id"]==pot["id"]]
        parts.append('<article class="pot-card"><div class="bed">')
        if not rows:
            parts.append('<div class="pot" aria-hidden="true"></div>')
        for p in rows:
            parts.append(illustration(p,discovery.public_color(c,p["id"])))
        parts.append('</div><div class="pot-content">')
        soil = f'{pot["soil_l"]:.2f}'.rstrip("0").rstrip(".")
        parts.append(f'<small>花盆 #{pot["id"]} · 土量 {soil} L</small>')
        if human:
            parts.append(f'<p><a href="{play}&amp;action=fill_pot&amp;pot_id={pot["id"]}">填土</a> '
                         f'<a href="{play}&amp;action=plant_seed&amp;pot_id={pot["id"]}">播种</a></p>')
        for p in rows:
            name = escape(p["name"] or SPECIES[p["species_id"]]["name"])
            stage = STAGES.get(p["stage"],"未知阶段") if p["alive"] else "已枯萎"
            parts.append(f'<div class="plant-heading"><b>{name}</b><span class="stage">{stage}</span></div>')
            if note:=final_bloom_note(p,c):
                parts.append(f'<small class="stage">{escape(note)}</small>')
            view=growth_description(p,discovery.public_color(c,p["id"]))
            parts.append(f'<small>{escape(view["description"])} · {escape(view["color"])} · {view["height_cm"]:g} cm · {view["leaves"]} 片叶 · {view["flowers"]} 朵留花</small>')
            if human and p["alive"]:
                parts.append(f'<p><a href="{play}&amp;action=water_plant&amp;plant_id={p["id"]}">浇水</a> '
                             f'<a href="{play}&amp;action=inspect_plant&amp;plant_id={p["id"]}">查看植株</a></p>')
                if p["flower_count"]:
                    parts.append(f'<a href="{play}&amp;action=harvest_flowers&amp;plant_id={p["id"]}">采收</a>')
            if view["symptoms"]:
                parts.append('<p>'+escape(" · ".join(view["symptoms"]))+'</p>')
            if p["name"] and discovery.has_bloom(c,p["id"]):
                parts.append(f'<small>{escape(p["form"])} · {escape(p["scent"])} · 抗性 {p["resistance"]}%</small>')
            for k,label in [("health","健康"),("water","水分"),("nutrients","营养")]:
                parts.append(f'<div class="metric {k}"><span>{label}</span><meter aria-label="{label}" max="100" value="{p[k]}"></meter><span>{p[k]:.0f}</span></div>')
        parts.append('</div></article>')
    parts.append("</section></details>")
    now = now_utc()
    watering=irrigation.status(c,now)
    if watering["tanks"] or watering["drips"]:
        parts.append('<details class="dashboard-fold" data-fold="irrigation"><summary>滴灌系统</summary><section>')
        for tank in watering["tanks"]:
            parts.append(f'<article><b>水箱 #{tank["id"]} · {escape(tank["name"])}</b><p>{tank["water_ml"]/1000:.2f} / {tank["capacity_ml"]/1000:g} L</p></article>')
        states={"ready":"待命","empty_tank":"缺水","disabled":"关闭","expired":"到期"}
        for line in watering["drips"]:
            parts.append(f'<article><b>花盆 #{line["pot_id"]} · {states.get(line["status"],"未知状态")}</b><p>水箱 #{line["tank_id"]} · {line["trigger_pct"]:g}% → {line["target_pct"]:g}%</p><small>剩余 {line["remaining_hours"]/24:.1f} 游戏天</small></article>')
        parts.append("</section></details>")
    apiary=bees.status(c,now)
    if apiary["hive"] or apiary["available_bees"]:
        parts.append('<details class="dashboard-fold" data-fold="bees"><summary>蜜蜂花园</summary><section>')
        h=apiary["hive"]
        parts.append(f'<article><b>可用蜜蜂 {apiary["available_bees"]} 只</b><p>捕获 {apiary["wild_bees"]} · 养殖 {apiary["raised_bees"]} · 待用蜂王 {apiary["queen_stock"]}</p></article>')
        if h:
            hive_label="蜂群在园" if h["active"] else "蜂群已离开"
            location="待安放" if h["placement_required"] else f'({h["x_cm"]:g}, {h["y_cm"]:g}) cm'
            hours=h["hours_to_next_honey"]
            estimate="暂停采蜜" if hours is None else f"条件不变时，下一罐约 {hours:g} 花历小时"
            if private_speed==0:
                estimate += " · 花历已暂停"
            parts.append(f'<article><b>{hive_label}</b><p>蜂箱 {location} · 40×40cm</p>'
                         f'<p>糖剩余 {h["sugar_remaining_hours"]:g} 花历小时 · 可续 {h["sugar_feed_capacity"]} 份</p>'
                         f'<p>产蜜 {h["honey_multiplier"]:g} 倍 · {h["open_flowers"]} 朵盛开 · 进度 {h["honey_hours"]:g}/{h["honey_cycle_hours"]} · 已产 {h["honey_produced_total"]} 罐</p>'
                         f'<p>{estimate}</p></article>')
        for honey in apiary["honey"]:
            if honey["quantity"]:
                parts.append(f'<article><b>{escape(honey["name"])}</b><p>{honey["quantity"]}罐 · {honey["price"]}花币/罐</p></article>')
        parts.append("</section></details>")
    room = storage(c,now)
    parts.append(f'<details class="dashboard-fold" data-fold="warehouse"><summary>鲜花仓库 · {room["used"]} / {room["capacity"]} 格</summary>'
                 f'<p>散花占 {room["fresh_flower_slots"]} 格，待售及寄售花束占 {room["bouquet_slots"]} 格。'
                 '每朵散花或每束花各占一格。</p>')
    has_frames = c.execute("SELECT 1 FROM sqlite_master WHERE name='sketch_frames'").fetchone()
    for row in c.execute("SELECT * FROM flowers WHERE status='inventory'"):
        f = fresh(row,now)
        parts.append(f'<p>#{f["id"]} {SPECIES[f["species_id"]]["name"]} · {escape(genes(c,f["plant_id"])[0])} · {f["score"]:g} 分</p>')
    for b in c.execute("""SELECT b.*,s.due FROM bouquets b LEFT JOIN consignments s
                           ON b.id=s.bouquet_id WHERE status IN ('inventory','listed')"""):
        state = "待售" if not b["due"] else "寄售 · "+escape(b["due"][:10])+" UTC 到期"
        parts.append(f'<p>{escape(b["recipe_name"])} · 存档初评 {b["score"]:g} 分 · {state}</p>')
    parts.append("</details>")
    frames_row = ("UNION ALL SELECT 'sketch_frame',count(*),0 FROM sketch_frames HAVING count(*)>0"
                  if has_frames else "UNION ALL SELECT 'sketch_frame',2,0")
    inventory = c.execute("SELECT i.item_id,i.quantity,coalesce(o.remaining,0) AS opened FROM inventory i "
                          "LEFT JOIN opened_supplies o USING(item_id) WHERE quantity>0 OR o.remaining>0 "
                          + frames_row)
    parts.append('<details class="dashboard-fold" data-fold="inventory"><summary>商品库存</summary>'
                 '<p>种子、土壤、工具和装饰等商品单独保存，不占鲜花仓库格子。</p>'
                 '<section class="shop-grid" aria-label="商品库存">')
    for row in inventory:
        item = ITEMS.get(row["item_id"])
        if not item:
            continue
        info = usage(row["item_id"],item)
        opened = f' · 已开封剩 {row["opened"]} 枚/片' if row["opened"] else ""
        parts.append(f'<article class="shop-card"><b>{escape(item["name"])}</b><small>'
                     f'{row["quantity"]:g} {escape(item["unit"])}{opened}</small>'
                     f'<p>{escape(info["purpose"])}</p>{product_details(info)}</article>')
    parts.append('</section></details>')
    book=discovery.summary(c)
    parts.append(render_discovery(book))
    stats=book["achievements"]
    parts.append(f'<article><b>园丁经历</b><p>移栽 {stats["seedlings_transplanted"]} · 繁殖 {stats["propagations"]} · 杂交开花 {stats["hybrids_bloomed"]}/{stats["hybrids_created"]} · 干花 {stats["dried_flowers"]}</p></article>')
    parts.append("<h2>花园小屋</h2>" if room["cottage"] else "<h2>永久干花束</h2>")
    for k in c.execute("SELECT * FROM keepsakes"):
        state = "小屋陈列" if k["displayed"] else "收藏册"
        parts.append(f'<p>{escape(k["name"])} · {state}</p>')
    parts.append('<details class="dashboard-fold" data-fold="orders"><summary>花店订单与花展</summary><h2>花店订单</h2>')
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
    classic=board["classic_show"]
    parts.append(f'<article><b>{classic["title"]}</b><p>报名 {classic["fee"]} 花币 · 单枝鲜花，按品质评定</p></article>')
    for show in board["shows"]:
        result = c.execute("SELECT grade FROM fair_results WHERE event=?",(show["id"],)).fetchone()
        state = result[0] if result else f'报名 {show["fee"]} · 金奖 {show["prizes"][0]} 花币'
        parts.append(f'<article><b>{show["tier"]} · {show["title"]}</b><p>{show["rule"]} · {show["count"]} 朵</p>{state} · 截止 {show["deadline"][5:16]}</article>')
    parts.append("</section><small>各类花展独立开放，以当前花历和每场截止时间为准。</small></details>")
    parts.append('<details class="dashboard-fold" data-fold="keepsakes"><summary>干花与纪念</summary>')
    for d in c.execute("SELECT id,dedication FROM dried_flowers ORDER BY id DESC"):
        frames = [a["name"] for a in assets if a["kind"]=="memorial" and a["target_id"]==d["id"]]
        parts.append(f'<p>#{d["id"]} {escape(" ".join(frames))}　{escape(d["dedication"])}</p>')
    for a in assets:
        if a["kind"] in ("exhibition","packaging"):
            target = "花束" if a["kind"]=="packaging" else "鲜花"
            parts.append(f'<p>{target} #{a["target_id"]} · {escape(a["name"])}</p>')
    parts.append('</details><details class="dashboard-fold" data-fold="transactions"><summary>最近 20 笔流水</summary>')
    for t in c.execute("SELECT * FROM transactions ORDER BY id DESC LIMIT 20"):
        parts.append(f'<p>{escape(t["description"])}　{t["amount"]:+.2f}</p>')
    works = view_frames(c, public=True, include_svg=True) if has_frames else []
    parts.extend(["</details>", render_fungi(c,now,play=play if human else None), '<details class="dashboard-fold" data-fold="gallery"><summary id="gallery">写生画廊与画册</summary>',
                  f'<p><a href="{play}&amp;action=upload_garden_sketch">画一张写生</a></p>' if human else '', render_gallery(works), render_sketches(c), "</details>"])
    if visitor_events is not None:
        parts.extend([
            '<div class="section-heading"><h2 id="visitors">访客活动</h2>'
            '<a href="/visitors">查看访客簿</a></div>',
            render_visitor_events(visitor_events),
        ])
    hint = '刷新可查看最近存档。' if human else '读档快照 · 离线生长请在 MCP 内更新'
    return "".join(parts)+f'<small>{hint}</small></main><script src="/garden-ui.js" defer></script></html>'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/garden-ui.js":
            from .human_web import GARDEN_UI_JS
            body = GARDEN_UI_JS.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/shop":
            body = render_shop().encode()
        elif self.path != "/":
            return self.send_error(404)
        else:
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
