"""Browser entry point for the multiplayer world."""

from collections import OrderedDict
from functools import partial
from html import escape
import os
from time import monotonic
from urllib.parse import parse_qs

import anyio
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from .dashboard import (SPEEDS, STYLE, render_announcement_history, render_badge_collection,
                        render_gardeners, render_public_gallery, render_shop, speed_field)

SESSION_LIFETIME = 7 * 86400
COOKIE = "garden_session"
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
    "register": ("注册园丁", NAME + password_field(new=True), "注册并领取编号"),
    "link": ("重新生成 MCP 链接", password_field(), "生成新链接"),
    "solo": ("设置单机倍速", speed_field(1), "保存倍速"),
}
NAV = ('<nav class="auth-nav" aria-label="账号入口"><a href="/">登录</a>'
       '<a href="/register">注册</a></nav>')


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
        content += '<h2>重新生成链接</h2><p>生成后旧链接立即失效。</p>' + form("link", password_field(), "生成新链接")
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

    @mcp.custom_route("/copy-link.js", methods=["GET"])
    async def copy_link_script(request: Request):
        return Response(COPY_SCRIPT, media_type="text/javascript", headers=HEADERS)

    @mcp.custom_route("/", methods=["GET"])
    async def home(request: Request):
        token = request.cookies.get(COOKIE, "")
        if token:
            try:
                html = await run(world().render_dashboard, token, browser=True)
                return HTMLResponse(html, headers=FORM_HEADERS)
            except world_error:
                pass
        return show_form("login")

    @mcp.custom_route("/shop", methods=["GET"])
    async def shop(request: Request):
        return HTMLResponse(render_shop(private=request.query_params.get("balcony") == "solo"), headers=HEADERS)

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
        if session:
            try:
                roster = await run(garden_world.list_gardens, limit, offset, session=session,
                                   relationship=relationship, query=query)
            except world_error:
                session = None
        if not session:
            relationship = "all"
            roster = await run(garden_world.list_gardens, limit, offset, query=query)
        return HTMLResponse(
            render_gardeners(roster["gardens"], roster["total"], offset, limit,
                             relationship=relationship, query=query, signed_in=bool(session)),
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

    @mcp.custom_route("/notifications", methods=["GET"])
    async def notifications(request: Request):
        try:
            html = await run(world().render_notifications, request.cookies.get(COOKIE, ""))
        except world_error:
            return RedirectResponse("/", 303, headers=HEADERS)
        return HTMLResponse(html, headers=HEADERS)

    @mcp.custom_route("/announcements", methods=["GET"])
    async def announcements(request: Request):
        return HTMLResponse(render_announcement_history(), headers=HEADERS)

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
            return HTMLResponse(render_badge_collection(badges, saved=request.query_params.get("saved") == "1"),
                                headers=FORM_HEADERS)
        if request.method == "GET":
            if action == "solo":
                try:
                    html = await run(world().render_dashboard, request.cookies.get(COOKIE, ""),
                                     browser=True, private=True)
                except world_error:
                    return RedirectResponse("/", 303, headers=HEADERS)
                return HTMLResponse(html, headers=FORM_HEADERS)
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
            await run(world().close_browser_session, session)
            response = RedirectResponse("/", 303, headers=HEADERS)
            response.delete_cookie(COOKIE)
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
                session, token, pid = await run(current.open_browser_account, name, password)
                response = link_page(request, token, pid)
            response.set_cookie(
                COOKIE, session, max_age=SESSION_LIFETIME, httponly=True,
                secure=base_url(request).startswith("https://"), samesite="strict",
            )
            return response
        except world_error as error:
            if action == "badges":
                try:
                    badges = await run(world().manage_badges, session)
                except world_error:
                    return RedirectResponse("/", 303, headers=HEADERS)
                return HTMLResponse(render_badge_collection(badges, error=str(error)), 400, headers=FORM_HEADERS)
            return show_form(action, str(error), 401 if action in ("login", "link") else 400)
