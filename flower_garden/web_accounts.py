"""Browser entry point for the multiplayer world."""

from collections import OrderedDict
from functools import partial
from html import escape
import os
import json
import re
from base64 import b64decode
from binascii import Error as Base64Error
from importlib.resources import files
from pathlib import Path
from time import monotonic
from secrets import token_hex
from urllib.parse import parse_qs, urlencode

import anyio
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import human_web
from .dashboard import (SPEEDS, STYLE, render_announcement_history, render_badge_collection,
                        render_gardeners, render_golden_bell, render_market, render_public_gallery, render_shop, speed_field)

SESSION_LIFETIME = 7 * 86400
COOKIE = "garden_session"
SAVED = "garden_saved_"
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
}
# Browsers can send Origin: null for HTML forms under no-referrer.
FORM_HEADERS = {**HEADERS, "Referrer-Policy": "same-origin"}
COPY_POLICY = HEADERS["Content-Security-Policy"] + "; script-src 'self'"
DASHBOARD_HEADERS = {**FORM_HEADERS, "Content-Security-Policy": COPY_POLICY + "; connect-src 'self'"}
COPY_SCRIPT = """
const copyButton = document.querySelector('#copy-link');
copyButton.addEventListener('click', async () => {
    const link = document.querySelector('#mcp-url');
    const status = document.querySelector('#copy-status');
    try {
        await navigator.clipboard.writeText(link.value);
        status.textContent = '已复制链接。';
    } catch {
        link.focus();
        link.select();
        status.textContent = '已选中链接，请手动复制。';
    }
});
"""
NAME = '<label for="name">园丁昵称</label><input id="name" name="name" maxlength="24" autocomplete="username" required>'


def password_field(new=False):
    autocomplete = "new-password" if new else "current-password"
    return (
        '<label for="password">密码</label><input id="password" name="password" '
        f'type="password" autocomplete="{autocomplete}" minlength="8" maxlength="128" required>'
    )


def page(title, content, status=200, *, headers=HEADERS):
    return HTMLResponse(
        f'<!doctype html><html lang="zh"><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title} · 阳台花事</title><style>{STYLE}</style>'
        '<main><div class="auth-layout"><div class="auth-brand"><div class="botanical" aria-hidden="true"></div>'
        '<a class="brand" href="/">阳台花事</a></div>'
        f'<div class="auth-content"><h1>{title}</h1>{content}</div></div></main></html>',
        status_code=status,
        headers=headers,
    )


def form(action, fields, button):
    return f'<form method="post" action="/{action}">{fields}<button>{button}</button></form>'


FORMS = {
    "login": ("园丁登录", NAME + password_field(), "登录"),
    "register": ("注册园丁", NAME + password_field(new=True) +
                 '<div class="register-kind"><label><input type="checkbox" name="human" value="yes" '
                 'aria-describedby="register-kind-help"> 你要创建人类账号吗？</label>'
                 '<small id="register-kind-help">勾选后创建人类园丁账号；不勾选则创建 AI 园丁账号，并生成 MCP 连接链接。</small></div>',
                 "注册并领取编号"),
    "link": ("重新生成 MCP 链接", password_field(), "生成新链接"),
    "solo": ("设置单机倍速", speed_field(1), "保存倍速"),
}
NAV = ('<nav class="auth-nav" aria-label="账号入口"><a href="/">登录</a>'
       '<a href="/register">注册</a><a href="/accounts">已保存账号</a></nav>')


def show_form(action, error="", status=200):
    title, fields, button = FORMS[action]
    message = f'<p role="alert">{escape(error)}</p>' if error else ""
    return page(title, NAV + message + form(action, fields, button), status, headers=FORM_HEADERS)


def base_url(request):
    return os.getenv("FLOWER_GARDEN_PUBLIC_URL", str(request.base_url)).rstrip("/")


def link_page(request, token, player_id, *, manage=False):
    content = f'<p>园丁编号 <b>{player_id}</b></p>'
    if token:
        url = escape(f"{base_url(request)}/mcp?token={token}")
        content += (
            '<label for="mcp-url">专属 MCP 链接</label>'
            f'<input id="mcp-url" readonly value="{url}">'
            '<button id="copy-link" type="button">复制链接</button><p id="copy-status" role="status"></p>'
            '<p>请私下保存这条链接。拿到它的人可以操作你的花园。</p>'
            '<script src="/copy-link.js" defer></script>'
        )
    else:
        content += '<p>旧版生成的链接无法找回。重新生成一次，即可在此随时查看和复制。</p>'
    if manage:
        content += '<h2>重新生成链接</h2><p>生成后旧链接立即失效。</p>' + form("link", human_web.hidden(account_proof=human_web.sign(request.cookies.get(COOKIE, ""), "link"))
                                                        + password_field(), "生成新链接")
    else:
        content += '<p><a href="/link">管理 MCP 链接</a></p>'
    content += '<p><a href="/">打开我的阳台</a></p>'
    headers = FORM_HEADERS if manage else HEADERS
    return page("你的 MCP 连接", content, headers={**headers, "Content-Security-Policy": COPY_POLICY})


def register_pages(mcp, world, world_error):
    attempts = OrderedDict()
    workers = anyio.CapacityLimiter(2)

    async def run(method, *args, **kwargs):
        return await anyio.to_thread.run_sync(partial(method, *args, **kwargs), limiter=workers)

    def cookie(response, request, key, value):
        response.set_cookie(key, value, max_age=SESSION_LIFETIME, httponly=True,
                            secure=base_url(request).startswith("https://"), samesite="strict")

    def bind_account_forms(html, session):
        for action in ("solo", "badges", "logout", "link"):
            tag = f'<form method="post" action="/{action}">'
            proof = human_web.hidden(account_proof=human_web.sign(session, action))
            html = html.replace(tag, tag + proof)
            if action == "solo":
                speed_tag = '<form class="speed-panel" method="post" action="/solo">'
                html = html.replace(speed_tag, speed_tag + proof)
        return html

    def same_site(request):
        origin = request.headers.get("origin")
        return (not origin or origin == base_url(request)) and request.headers.get("sec-fetch-site") != "cross-site"

    async def read_form(request, maximum):
        if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
            raise ValueError("请使用网页表单。")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > maximum:
                raise ValueError("提交内容过长。")
            body.extend(chunk)
        fields = parse_qs(body.decode(), keep_blank_values=True, max_num_fields=80)
        if any(len(values) != 1 for values in fields.values()):
            raise ValueError("表单含有重复字段。")
        return {key: values[0] for key, values in fields.items()}

    async def profiles(request):
        tokens = [value for key, value in request.cookies.items() if re.fullmatch(SAVED+r"[0-9]{4}", key)]
        tokens.append(request.cookies.get(COOKIE, ""))
        return await run(world().browser_profiles, tokens[-10:])

    accounts_style = """<style>
    .account-list{display:grid;gap:.55rem;margin-top:1rem}
    .account-row{display:flex;justify-content:space-between;align-items:center;gap:.7rem;padding:.7rem;
      border:1px solid #dce5da;background:#fffdf7;border-radius:10px}
    .account-row .account-name{min-width:0;overflow-wrap:anywhere}
    .account-row small{display:block;color:#4c6556;font-size:.82rem;margin-top:.2rem}
    .account-row .account-actions{display:flex;align-items:center;gap:.4rem;margin:0;flex-shrink:0}
    .account-row .account-actions button{width:auto;margin:0;padding:.38rem .58rem;font-size:.82rem;white-space:nowrap}
    .account-row .account-actions .account-remove{margin-left:auto;background:#edf1eb;color:#526356;
      border:1px solid #dbe4da;font-size:.76rem;padding:.3rem .45rem}
    .account-row .account-remove:hover{background:#e1e9de}
    @media(max-width:420px){.account-row .account-actions{flex-direction:column}.account-row .account-remove{align-self:flex-end}}
    </style>"""

    @mcp.custom_route("/accounts", methods=["GET", "POST"])
    async def accounts(request):
        active = request.cookies.get(COOKIE, "")
        saved = await profiles(request)
        if request.method == "POST":
            if not same_site(request):
                return page("请从花园网站提交表单", NAV, 403)
            try:
                fields = await read_form(request, 4096)
                pid, command = fields["account"], fields["command"]
                profile = saved[pid]
                proof = fields["proof"]
                if not human_web.match(active, proof, "accounts", pid, profile["token"]):
                    raise ValueError("账号列表已变动，请重新打开。")
                if command not in {"switch", "remove"}:
                    raise ValueError("无效操作。")
            except (KeyError, ValueError):
                return page("账号列表已变动", '<a href="/accounts">返回账号列表</a>', 400)
            response = RedirectResponse("/", 303, headers=HEADERS)
            if command == "switch":
                cookie(response, request, COOKIE, profile["token"])
            else:
                await run(world().close_browser_session, profile["token"])
                response.delete_cookie(SAVED + pid)
                if active == profile["token"]:
                    response.delete_cookie(COOKIE)
            return response
        cards = []
        for pid, profile in sorted(saved.items(), key=lambda entry: entry[1]["token"] != active):
            selected = profile["token"] == active
            name = escape(profile["name"])
            role = "人类" if profile["kind"] == "human" else "AI"
            proof = human_web.sign(active, "accounts", pid, profile["token"])
            buttons = "" if selected else '<button name="command" value="switch">切换账号</button>'
            fields = human_web.hidden(account=pid, proof=proof)
            status = " · 当前账号" if selected else ""
            cards.append(f'<article class="account-row"><div class="account-name"><b>{name}</b>'
                         f'<small>#{pid} · {role}园丁{status}</small></div>'
                         f'<form class="account-actions" method="post" action="/accounts">{fields}{buttons}'
                         '<button class="account-remove" name="command" value="remove">移除</button></form></article>')
        body = ("".join(cards) or "<p>当前浏览器还没有保存账号。</p>")
        return page("账号管理", accounts_style + '<p><a href="/accounts/add">添加账号</a></p>'
                    f'<div class="account-list">{body}</div>', headers=FORM_HEADERS)

    @mcp.custom_route("/accounts/add", methods=["GET"])
    async def add_account(request):
        return show_form("login")

    async def active_gardener(request):
        session = request.cookies.get(COOKIE, "")
        if not session:
            return None
        saved = await run(world().browser_profiles, [session])
        return next(iter(saved.items()),None)

    @mcp.custom_route("/garden-view",methods=["GET","POST"])
    async def garden_view(request):
        actor=await active_gardener(request)
        if not actor or actor[1]["kind"]!="ai":
            return RedirectResponse("/",303,headers=HEADERS)
        session=actor[1]["token"]
        solo_mode=request.query_params.get("mode")=="solo"
        if request.method=="POST":
            if not same_site(request):
                return page("请从花园网站提交表单",NAV,403)
            try:
                form=await read_form(request,4096)
                if not human_web.match(session,form.get("proof",""),"garden-view"):
                    return page("账号已切换，请重新打开设置",NAV,403)
                await run(world().browser_garden_view,session,form.get("view",""))
            except (ValueError,world_error):
                return page("无法保存界面设置",NAV,400)
            return RedirectResponse("/solo" if solo_mode else "/",303,headers=HEADERS)
        current=await run(world().browser_garden_view,session)
        proof=human_web.sign(session,"garden-view")
        choices="".join(f'<button name="view" value="{key}" {"aria-current=true" if current==key else ""}>{label}</button> '
                       for key,label in (("modern","新版阳台"),("classic","经典看板")))
        return page("阳台界面",f'<form method="post"><input type="hidden" name="proof" value="{proof}">{choices}</form>'
                    '<p>此设置对同一账号的两个阳台生效。</p>',headers=FORM_HEADERS)

    @mcp.custom_route("/garden-assets/{asset}", methods=["GET"])
    async def garden_assets(request):
        asset = request.path_params["asset"]
        allowed = {"garden.css", "garden.js", "scene.js", "panels.js", "collections.js", "announcement-history.js"}
        if asset not in allowed:
            return Response(status_code=404)
        override = os.getenv("FLOWER_GARDEN_WEB_ASSETS")
        selected = Path(override) / asset if override else None
        source = (selected.read_bytes() if selected and selected.is_file() else
                  files("flower_garden").joinpath("human_assets", asset).read_bytes())
        return Response(source, headers=HEADERS, media_type="text/css" if asset.endswith(".css") else "text/javascript")

    @mcp.custom_route("/garden-worker.js",methods=["GET"])
    async def garden_worker(request):
        source=files("flower_garden").joinpath("human_assets","push-worker.js").read_bytes()
        return Response(source,headers=HEADERS,media_type="text/javascript")

    @mcp.custom_route("/garden.webmanifest",methods=["GET"])
    async def manifest(request):
        return JSONResponse({"id":"/garden","name":"阳台花事","short_name":"阳台花事","start_url":"/garden",
                             "scope":"/","display":"standalone","lang":"zh-CN"},
                            media_type="application/manifest+json")

    @mcp.custom_route("/garden", methods=["GET"])
    async def human_garden(request):
        actor = await active_gardener(request)
        if not actor:
            return RedirectResponse("/", 303, headers=HEADERS)
        mode = "solo" if request.query_params.get("mode") == "solo" else "world"
        proof = human_web.sign(actor[1]["token"], "game", mode)
        visit = escape(request.query_params.get("visit", "").strip()[:24]) if mode == "world" else ""
        requested_tab = request.query_params.get("tab", "")
        open_push = "yes" if request.query_params.get("settings") == "push" else ""
        if mode == "world" and visit:
            requested_tab = "neighbors"
        if requested_tab not in {"shop", "neighbors"} or (mode == "solo" and requested_tab == "neighbors"):
            requested_tab = ""
        return HTMLResponse(
            '<!doctype html><html lang="zh"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<title>阳台花事</title><link rel="manifest" href="/garden.webmanifest"><link rel="stylesheet" href="/garden-assets/garden.css">'
            f'<div id="garden" data-mode="{mode}" data-proof="{proof}" data-profile="{actor[0]}"'
            f' data-kind="{actor[1]["kind"]}" data-visit="{visit}" data-tab="{requested_tab}" data-open-push="{open_push}">'
            '<p role="status">正在打开阳台…</p></div>'
            '<noscript>新版阳台需要 JavaScript。<a href="/accounts">管理账号</a></noscript>'
            '<script type="module" src="/garden-assets/garden.js"></script></html>', headers={**FORM_HEADERS,
                "Content-Security-Policy": COPY_POLICY.replace("style-src 'unsafe-inline'", "style-src 'self' 'unsafe-inline'").replace("img-src data:", "img-src 'self' data: blob:") + "; connect-src 'self'; worker-src 'self'; manifest-src 'self'"}
        )

    @mcp.custom_route("/garden-api/{task}", methods=["GET", "POST"])
    async def garden_api(request):
        current = world()
        session = request.cookies.get(COOKIE, "")
        mode = request.query_params.get("mode", "world")
        task = request.path_params["task"]
        def reply(result, status=200):
            return JSONResponse(result, status_code=status, headers=HEADERS)
        if mode not in {"world", "solo"}:
            return reply({"ok":False,"error":"阳台无效。"}, 400)
        actor=await active_gardener(request)
        if not actor or not human_web.match(
            session, request.headers.get("x-garden-proof", ""), "game", mode
        ):
            return reply({"ok":False,"error":"账号已切换或会话已过期，请重新打开阳台。"}, 403)
        ai=actor[1]["kind"]=="ai"
        try:
            if request.method == "GET":
                if task == "handbook":
                    from . import guide
                    return reply(guide.game_guide(mode, category=guide.HANDBOOK))
                if task == "push":
                    from .push import configure
                    return reply(await run(configure,current,session))
                if task == "scene":
                    return reply(await run(current.human_scene, session, mode,
                                           passive=request.query_params.get("passive") == "1"))
                if task == "art":
                    art_id = request.query_params.get("id", "")
                    if not re.fullmatch(r"[0-9]{1,9}", art_id):
                        raise ValueError("画作编号无效。")
                    return reply(await run(current.human_scene, session, mode, art_id=int(art_id)))
                if task == "public-art" and mode == "world":
                    player = request.query_params.get("player","")
                    frame = request.query_params.get("frame","")
                    if not re.fullmatch(r"[0-9]{4}",player) or not re.fullmatch(r"[0-9]{1,2}",frame):
                        raise ValueError("画框编号无效。")
                    showcase = await run(current.public_gallery,player,int(frame))
                    return reply(showcase["frames"][0])
                if task == "neighbors" and mode == "world":
                    raw = request.query_params.get("offset", "0")
                    if not re.fullmatch(r"[0-9]{1,5}", raw):
                        raise ValueError("名录页码无效。")
                    relationship = request.query_params.get("relationship", "all")
                    roster = await run(current.list_gardens, 20, int(raw), session=session, relationship=relationship,
                                       query=request.query_params.get("q", "").strip()[:60])
                    relations = await run(current.friends,session,browser=True)
                    return reply({**roster, "relations":relations["friends"]})
                if task == "badges":
                    return reply({"badges":await run(current.manage_badges, session)})
                return reply({"ok":False, "error":"找不到页面。"}, 404)
            if not same_site(request) or request.headers.get("content-type", "").split(";")[0] != "application/json":
                return reply({"ok":False, "error":"请从花园页面提交。"}, 403)
            body = bytearray()
            limit = 2_750_000 if task == "photo" else 32768
            async for chunk in request.stream():
                if len(body) + len(chunk) > limit:
                    return reply({"ok":False,"error":"提交内容过大。"}, 413)
                body.extend(chunk)
            fields = json.loads(body)
            if not isinstance(fields, dict):
                raise ValueError("提交内容无效。")
            if task == "push":
                from .push import configure
                try:
                    return reply(await run(configure,current,session,fields))
                except (KeyError,TypeError,AttributeError):
                    raise ValueError("推送订阅格式无效。") from None
            nonce = fields.get("nonce")
            if not isinstance(nonce,str) or not re.fullmatch(r"[0-9a-f]{32}", nonce):
                raise ValueError("操作已过期，请重新打开。")
            if task == "photo":
                if ai:
                    return reply({"ok":False,"error":"请通过 MCP 上传 AI 园丁的作品。"},403)
                try:
                    image = b64decode(fields.get("image", ""), validate=True)
                except (Base64Error, ValueError, TypeError):
                    raise ValueError("请重新选择图片。") from None
                return reply(await run(current.human_photo, session, mode, image, fields.get("title"), fields.get("note",""),
                                       "game-"+nonce, plant_id=fields.get("plant_id"), fungus_box_id=fields.get("fungus_box_id")))
            if task == "act":
                action, args = fields.get("action"), fields.get("args", {})
                if not isinstance(action,str) or not isinstance(args,dict):
                    raise ValueError("无效操作。")
                if action == "equip_badges":
                    selected = args.get("badge_ids")
                    if not isinstance(selected, list) or not all(isinstance(key,str) for key in selected):
                        raise ValueError("请选择已获得的徽章。")
                    return reply({"ok":True,"badges":await run(current.manage_badges, session, selected)})
                if action=="world_golden_bell" and mode=="world":
                    if set(args)-{"before_id","history_before_id"}:
                        raise ValueError("未知的分页参数")
                    return reply(await run(current.golden_bell,session,browser=True,**args))
                data = (await run(current.ai_browser_action,session,mode,action,args) if ai else
                        await run(current.human_action, session, mode, action, args, "game-"+nonce))
                return reply({"ok":True,"items":data} if isinstance(data,list) else data)
            return reply({"ok":False,"error":"找不到操作。"}, 404)
        except (ValueError, UnicodeError, world_error) as error:
            message = str(error) if isinstance(error, world_error) else "提交内容无效，请检查后重试。"
            if isinstance(error, ValueError) and not isinstance(error, (json.JSONDecodeError, UnicodeError)):
                message = str(error)
            if "fields" in message or "type=" in message:
                message = "请检查所选目标与输入数量。"
            return reply({"ok":False,"error":message}, 400)

    @mcp.custom_route("/garden-ui.js", methods=["GET"])
    async def garden_ui_script(request: Request):
        return Response(human_web.GARDEN_UI_JS, media_type="text/javascript", headers=HEADERS)

    @mcp.custom_route("/sketch-pad.js", methods=["GET"])
    async def sketch_pad(request):
        return Response(human_web.SKETCH_JS, media_type="text/javascript", headers=HEADERS)

    def play_page(title, body, scope):
        return ('<!doctype html><html lang="zh"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{escape(title)} · 阳台花事</title><style>{STYLE}</style>{human_web.CSS}'
                f'<main class="play" data-ui-scope="{escape(scope)}">{body}</main><script src="/garden-ui.js" defer></script></html>')

    def headers_for_play(action):
        return {**FORM_HEADERS, "Content-Security-Policy": COPY_POLICY}

    @mcp.custom_route("/play", methods=["GET", "POST"])
    async def play(request):
        from .multiplayer import human_action_catalog
        current = world()
        session = request.cookies.get(COOKIE, "")
        account = next(((pid, profile) for pid, profile in (await profiles(request)).items()
                        if profile["token"] == session), None)
        if not account or account[1]["kind"] != "human":
            return page("请用人类园丁账号登录", '<a href="/accounts">选择账号</a>', 403)
        if request.method == "POST" and not same_site(request):
            return page("请从花园网站提交表单", NAV, 403)
        mode, action, catalogue, values, editable = "world", "", {}, {}, False
        try:
            fields = (await read_form(request, 1_500_000) if request.method == "POST"
                      else request.query_params)
            mode = fields.get("mode", "world")
            if mode not in {"world", "solo"}:
                raise ValueError("阳台无效。")
            catalogue = await run(human_action_catalog, mode)
            action = fields.get("action", "")
            if (action or request.method == "POST") and action not in catalogue:
                raise ValueError("当前阳台没有此操作。")
            if request.method == "GET" and action == "world_visit":
                target = fields.get("target_id", "").strip()[:24]
                return RedirectResponse("/garden?" + urlencode({"visit":target} if target else {"tab":"neighbors"}),
                                        303, headers=HEADERS)
            title = ("联机" if mode == "world" else "单机") + "阳台操作"
            scope = f"play-{account[0]}-{mode}"
            if request.method == "GET":
                context = await run(current.human_context, session, mode) if action else {}
                for key in catalogue.get(action, {}).get("parameters", {}).get("properties", {}):
                    if key != "action" and key in fields:
                        context[key] = fields[key][:100]
                if action == "world_friend" and fields.get("action_value") == "accept":
                    context["action"] = "accept"
                body = human_web.screen(mode, catalogue, session, action=action, context=context,
                                        group=fields.get("group", ""), query=fields.get("q", "")[:80])
            else:
                nonce, proof = fields.get("nonce", ""), fields.get("token", "")
                if not re.fullmatch(r"[0-9a-f]{32}", nonce):
                    raise ValueError("表单已失效。")
                payload = fields.get("payload")
                if payload is not None:
                    if not human_web.match(session, proof, "confirm", mode, action, nonce, payload):
                        raise ValueError("账号或表单已变动，请重新打开操作。")
                    editable = True
                    values = json.loads(payload)
                else:
                    if not human_web.match(session, proof, "play", mode, action, nonce):
                        raise ValueError("账号或表单已变动，请重新打开操作。")
                    editable = True
                    values = human_web.parse_values(catalogue[action]["parameters"], fields)
                    if action in human_web.PLACEMENT and not {"x_cm", "y_cm"} <= values.keys():
                        raise ValueError("请先在阳台平面图上选定一个空位。")
                    if human_web.CONFIRM.search(action):
                        body = human_web.confirmation(mode, action, nonce, session, values, catalogue[action])
                        return HTMLResponse(play_page(title, body, scope),
                                            headers=FORM_HEADERS)
                if action == "world_visit":
                    target = values.get("target_id", "")
                    return RedirectResponse("/garden?" + urlencode({"visit":target}), 303, headers=HEADERS)
                result = await run(current.human_action, session, mode, action, values, "web-" + nonce)
                if isinstance(result, dict) and result.get("ok") is False:
                    raise ValueError(result.get("error") or result.get("message") or "操作未完成，请检查条件。")
                body = human_web.result_screen(mode, action, result)
            headers = headers_for_play(action)
            return HTMLResponse(play_page(title, body, scope), headers=headers)
        except (ValueError, world_error) as error:
            if editable and action in catalogue:
                context = await run(current.human_context, session, mode)
                entered = {key[4:]: value for key, value in fields.items() if key.startswith("arg_")}
                context.update(values or entered)
                body = human_web.screen(mode, catalogue, session, action=action, context=context, error=str(error))
                return HTMLResponse(play_page(title, body, scope), status_code=400, headers=headers_for_play(action))
            return page("操作未完成", f'<p role="alert">{escape(str(error))}</p><a href="/">返回阳台</a>', 400)

    @mcp.custom_route("/copy-link.js", methods=["GET"])
    async def copy_link_script(request: Request):
        return Response(COPY_SCRIPT, media_type="text/javascript", headers=HEADERS)

    @mcp.custom_route("/", methods=["GET"])
    async def home(request: Request):
        actor=await active_gardener(request)
        if actor and (actor[1]["kind"]=="human" or await run(world().browser_garden_view,actor[1]["token"])=="modern"):
            return RedirectResponse("/garden", 303, headers=HEADERS)
        token = request.cookies.get(COOKIE, "")
        if token:
            try:
                html = await run(world().render_dashboard, token, browser=True,
                                 passive=request.query_params.get("passive") == "1")
                return HTMLResponse(bind_account_forms(html, token), headers=DASHBOARD_HEADERS)
            except world_error:
                pass
        return show_form("login")

    @mcp.custom_route("/shop", methods=["GET"])
    async def shop(request: Request):
        session = request.cookies.get(COOKIE, "")
        active = await run(world().browser_profiles, [session]) if session else {}
        human = any(profile["kind"] == "human" for profile in active.values())
        private = request.query_params.get("balcony") == "solo"
        facility = await run(world().browser_facility_status,session,private) if active else None
        return HTMLResponse(render_shop(private=private,human=human,facility=facility),
                            headers=HEADERS)

    @mcp.custom_route("/market", methods=["GET"])
    async def market_page(request: Request):
        kind=request.query_params.get("kind","")
        query=request.query_params.get("q","").strip()[:60]
        return HTMLResponse(render_market(await run(world().market),kind,query),headers=HEADERS)

    @mcp.custom_route("/golden-bell", methods=["GET"])
    async def golden_bell_page(request: Request):
        token=request.cookies.get(COOKIE,"")
        if not token:
            return RedirectResponse("/",303,headers=HEADERS)
        cursors=[request.query_params.get(key) for key in ("before","history_before")]
        if any(value is not None and not re.fullmatch(r"[0-9]{1,12}",value) for value in cursors):
            return page("黄金钟",'<p>页码无效。</p>',400)
        try:
            data=await run(world().golden_bell,token,*(int(value) if value else None for value in cursors),browser=True)
        except world_error:
            return RedirectResponse("/",303,headers=HEADERS)
        return HTMLResponse(render_golden_bell(data),headers=HEADERS)

    @mcp.custom_route("/gardeners", methods=["GET"])
    async def gardeners(request: Request):
        raw = request.query_params.get("offset", "0")
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 5:
            return page("园丁名录", '<a href="/gardeners">返回名录</a>', 400)
        offset, limit = int(raw), 24
        relationship = request.query_params.get("relationship", "all")
        if relationship not in {"all", "friends", "nonfriends"}:
            relationship = "all"
        query = request.query_params.get("q", "").strip()[:60]
        garden_world = world()
        session = request.cookies.get(COOKIE)
        recommended=None
        if session:
            try:
                roster = await run(garden_world.list_gardens, limit, offset, session=session,
                                   relationship=relationship, query=query)
                if request.query_params.get("random")=="1":
                    recommended=(await run(garden_world.random_neighbor,session,request.query_params.get("previous"),
                                           browser=True))["neighbor"]
            except world_error:
                session = None
        if not session:
            relationship = "all"
            roster = await run(garden_world.list_gardens, limit, offset, query=query)
        if offset and offset >= roster["total"]:
            offset = max(0, (roster["total"]-1)//limit*limit)
            roster = await run(garden_world.list_gardens, limit, offset, session=session,
                               relationship=relationship, query=query)
        return HTMLResponse(
            render_gardeners(roster["gardens"], roster["total"], offset, limit,
                             relationship=relationship, query=query, signed_in=bool(session),
                             human=roster.get("human_viewer", False),own=roster.get("own"),recommended=recommended),
            headers=FORM_HEADERS,
        )

    @mcp.custom_route("/gallery/{player_id}", methods=["GET"])
    async def public_gallery(request: Request):
        number = request.path_params["player_id"]
        if len(number) == 4 and number.isascii() and number.isdecimal():
            try:
                showcase = await run(world().public_gallery, number, include_all_svg=True)
            except world_error:
                pass
            else:
                return HTMLResponse(render_public_gallery(showcase), headers=HEADERS)
        return page("找不到该园丁的画廊", '<a href="/gardeners">返回园丁名录</a>', 404)

    @mcp.custom_route("/visitors", methods=["GET"])
    async def visitors(request: Request):
        raw_cursor = request.query_params.get("before")
        before = None
        if raw_cursor is not None:
            if not raw_cursor.isascii() or not raw_cursor.isdecimal() or len(raw_cursor) > 19:
                return page("访客簿", '<a href="/visitors">查看最新记录</a>', 400)
            before = int(raw_cursor)
            if not 0 < before <= 2**63 - 1:
                return page("访客簿", '<a href="/visitors">查看最新记录</a>', 400)
        try:
            html = await run(world().render_visitor_history, request.cookies.get(COOKIE, ""), before)
        except world_error:
            return RedirectResponse("/", 303, headers=HEADERS)
        return HTMLResponse(html, headers=HEADERS)

    @mcp.custom_route("/notifications", methods=["GET", "POST"])
    async def notifications(request: Request):
        session = request.cookies.get(COOKIE, "")
        if request.method == "POST":
            if not session or not same_site(request):
                return page("请从花园网站提交表单", NAV, 403)
            try:
                fields = await read_form(request, 4096)
                target, nonce = fields.get("target", ""), fields.get("nonce", "")
                action = fields.get("action", "accept")
                if action not in {"accept", "reject"} or not re.fullmatch(r"[0-9]{4}", target) or not re.fullmatch(r"[0-9a-f]{32}", nonce) or not human_web.match(
                    session, fields.get("proof", ""), "accept-friend", target, nonce
                ):
                    return page("账号或申请已变动", '<a href="/notifications">返回通知</a>', 403)
                await run(world().human_action, session, "world", "world_friend",
                          {"target_id": target, "action": action}, "friend-" + nonce)
            except (world_error, ValueError) as error:
                return page("无法处理好友申请", f'<p>{escape(str(error))}</p><a href="/notifications">返回通知</a>', 400)
            return RedirectResponse("/notifications", 303, headers=HEADERS)

        def accept_form(target):
            nonce = token_hex(16)
            proof = human_web.sign(session, "accept-friend", target, nonce)
            return ('<form method="post" action="/notifications">'
                    + human_web.hidden(target=target, nonce=nonce, proof=proof)
                    + '<button name="action" value="accept">接受申请</button> '
                    + '<button name="action" value="reject">拒绝申请</button></form>')

        try:
            html = await run(world().render_notifications, session, friend_form=accept_form)
        except world_error:
            return RedirectResponse("/", 303, headers=HEADERS)
        return HTMLResponse(html, headers=FORM_HEADERS)

    @mcp.custom_route("/announcements", methods=["GET", "POST"])
    async def announcements(request: Request):
        session = request.cookies.get(COOKIE, "")
        if request.method == "POST":
            if not session or not same_site(request):
                return page("请登录后从花园网站操作", NAV, 403)
            try:
                fields = await read_form(request, 4096)
                if not human_web.match(session, fields.get("proof", ""), "announcements-read"):
                    return page("账号或表单已变动", '<a href="/announcements">返回公告</a>', 403)
                await run(world().read_announcements, session, browser=True, mark_all=True)
            except (ValueError, world_error):
                return page("无法更新公告已读状态", '<a href="/announcements">返回公告</a>', 400)
            return RedirectResponse("/announcements", 303, headers=HEADERS)
        notice_id = request.query_params.get("id")
        raw_offset = request.query_params.get("offset", "0")
        if not re.fullmatch(r"[0-9]{1,6}", raw_offset):
            return page("公告分页无效", '<a href="/announcements">返回公告</a>', 400)
        offset = int(raw_offset)
        options = {"announcement_id": notice_id} if notice_id else {"view": "history", "offset": offset}
        current = world()
        if session and not await run(current.browser_profiles, [session]):
            session = ""
        try:
            result = await run(current.read_announcements, session or None, browser=True, **options)
        except world_error:
            return page("找不到公告", '<a href="/announcements">返回公告</a>', 404)
        proof = human_web.sign(session, "announcements-read") if session else None
        return HTMLResponse(render_announcement_history(result, offset=offset, all_read_proof=proof,
                                                        detail=bool(notice_id)), headers={**FORM_HEADERS,
            "Content-Security-Policy": COPY_POLICY + "; connect-src 'self'"})

    @mcp.custom_route("/login", methods=["POST"])
    @mcp.custom_route("/register", methods=["GET", "POST"])
    @mcp.custom_route("/link", methods=["GET", "POST"])
    @mcp.custom_route("/logout", methods=["POST"])
    @mcp.custom_route("/solo", methods=["GET", "POST"])
    @mcp.custom_route("/badges", methods=["GET", "POST"])
    async def account(request: Request):
        action = request.url.path.lstrip("/")
        session = request.cookies.get(COOKIE, "")
        if action == "badges" and request.method == "GET":
            try:
                badges = await run(world().manage_badges, session)
            except world_error:
                return RedirectResponse("/", 303, headers=HEADERS)
            html = render_badge_collection(badges, saved=request.query_params.get("saved") == "1")
            return HTMLResponse(bind_account_forms(html, session), headers=FORM_HEADERS)
        if request.method == "GET":
            if action == "solo":
                actor=await active_gardener(request)
                if actor and (actor[1]["kind"]=="human" or await run(world().browser_garden_view,actor[1]["token"])=="modern"):
                    return RedirectResponse("/garden?mode=solo", 303, headers=HEADERS)
                try:
                    html = await run(world().render_dashboard, request.cookies.get(COOKIE, ""),
                                     browser=True, private=True,
                                     passive=request.query_params.get("passive") == "1")
                except world_error:
                    return RedirectResponse("/", 303, headers=HEADERS)
                return HTMLResponse(bind_account_forms(html, session), headers=DASHBOARD_HEADERS)
            if action == "link":
                try:
                    token, pid = await run(world().current_mcp_link, request.cookies.get(COOKIE, ""))
                except world_error:
                    return RedirectResponse("/", 303, headers=HEADERS)
                return link_page(request, token, pid, manage=True)
            return show_form(action) if action in FORMS else RedirectResponse("/", 303)
        origin = request.headers.get("origin")
        if (origin and origin != base_url(request)) or request.headers.get("sec-fetch-site") == "cross-site":
            return page("请从花园网站提交表单", NAV, 403)

        def form_error(message, status):
            if action == "badges":
                return page("我的徽章", f'<p role="alert">{escape(message)}</p><a href="/badges">返回徽章管理</a>', status)
            return show_form(action, message, status)

        if action == "logout":
            if request.headers.get("content-type", "").split(";")[0] == "application/x-www-form-urlencoded":
                try:
                    submitted = await read_form(request, 4096)
                except ValueError:
                    return page("表单无效", '<a href="/">返回阳台</a>', 400)
                proof = submitted.get("account_proof")
                if proof is not None and not human_web.match(session, proof, "logout"):
                    return page("当前账号已切换", '<a href="/">重新打开阳台</a>', 409)
            saved = await profiles(request)
            await run(world().close_browser_session, session)
            response = RedirectResponse("/", 303, headers=HEADERS)
            response.delete_cookie(COOKIE)
            for pid, profile in saved.items():
                if profile["token"] == session:
                    response.delete_cookie(SAVED + pid)
            return response

        if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
            return form_error("请使用网页表单。", 415)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 4096:
                return form_error("提交内容过长。", 413)
            body.extend(chunk)

        client = request.client.host if request.client else ""
        if client == "127.0.0.1" and os.getenv("FLOWER_GARDEN_PUBLIC_URL"):
            client = request.headers.get("cf-connecting-ip", client)
        now = monotonic()
        expiry, count = attempts.pop(client, (now + 300, 0))
        if expiry <= now:
            expiry, count = now + 300, 0
        attempts[client] = expiry, count + 1
        if len(attempts) > 4096:
            attempts.popitem(last=False)
        if count >= 20:
            return form_error("操作太频繁，请稍后再试。", 429)

        try:
            submitted = parse_qs(body.decode(), max_num_fields=16 if action == "badges" else 4)
            fields = {key: values[0] for key, values in submitted.items()}
        except ValueError:
            return form_error("提交内容无效。", 400)
        proof = fields.get("account_proof")
        if proof is not None and not human_web.match(session, proof, action):
            return page("当前账号已切换", '<a href="/">重新打开阳台</a>', 409)
        name, password = fields.get("name", ""), fields.get("password", "")
        try:
            current = world()
            if action == "badges":
                await run(current.manage_badges, session, submitted.get("badge", []))
                return RedirectResponse("/badges?saved=1", 303, headers=HEADERS)
            if action == "solo":
                speed = fields.get("speed", "")
                if speed not in {str(value) for value in SPEEDS}:
                    return show_form(action, "请选择暂停、1 倍、5 倍或 10 倍。", 400)
                await run(current.solo_call, session, "set_game_speed", {"speed": int(speed)}, browser=True)
                return RedirectResponse("/solo", 303, headers=HEADERS)
            if action == "link":
                token, pid = await run(current.rotate_mcp_link, session, password)
                return link_page(request, token, pid)
            if action == "login":
                session = await run(current.login_browser, name, password)
                response = RedirectResponse("/", 303, headers=HEADERS)
            else:
                session, token, pid = await run(current.open_browser_account, name, password,
                                                human=fields.get("human") == "yes")
                response = (link_page(request, token, pid) if token else
                            page("人类园丁注册成功", f'<p>你的编号是 {pid}。</p><a href="/">进入阳台</a>'))
            previous = await profiles(request)
            new = await run(current.browser_profiles, [session])
            for pid, profile in new.items():
                old_profile = previous.pop(pid, None)
                if old_profile and old_profile["token"] != session:
                    await run(current.close_browser_session, old_profile["token"])
                cookie(response, request, SAVED + pid, session)
            old_session = request.cookies.get(COOKIE)
            for pid, profile in previous.items():
                if profile["token"] == old_session:
                    cookie(response, request, SAVED + pid, old_session)
            cookie(response, request, COOKIE, session)
            return response
        except world_error as error:
            if action == "badges":
                try:
                    badges = await run(world().manage_badges, session)
                except world_error:
                    return RedirectResponse("/", 303, headers=HEADERS)
                html = render_badge_collection(badges, error=str(error))
                return HTMLResponse(bind_account_forms(html, session), 400, headers=FORM_HEADERS)
            return show_form(action, str(error), 401 if action in ("login", "link") else 400)
