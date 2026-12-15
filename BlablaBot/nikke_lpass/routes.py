"""LPass 绑定页面 /nikke/lpass/{token}。

登录方式改为「AliceUID 登录专用浏览器助手」：用户在电脑浏览器登录
pass.levelinfinite.com 后，用助手一键读取 lip_* Cookie 并提交到本机 Bot。
另保留手动粘贴 Cookie 与账号密码登录入口。截图登录流程已删除。
"""
from __future__ import annotations

import asyncio
import base64
import html
import secrets
import time

from fastapi.responses import HTMLResponse, JSONResponse
from gsuid_core.logger import logger
from gsuid_core.web_app import app
from pydantic import BaseModel

from ..nikke_login.session import format_pair_code, sessions
from .api import LPassAuthError, LPassError, parse_cookie
from .auth import LoginError, login_with_password, verify
from .store import LPassBind, encrypt_cookie

PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="referrer" content="no-referrer">
<title>LI PASS 账号绑定</title>
<style>
  *{box-sizing:border-box}
  body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px;
       color:#fff;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif;
       background:#0b0d16 url('/nikke/assets/ALICEUID_Login_liberalio_.jpg') center/cover no-repeat fixed}
  .card{width:min(560px,100%);background:rgba(12,14,24,.86);border:1px solid rgba(255,255,255,.22);
        border-radius:18px;padding:24px 26px;box-shadow:0 24px 70px rgba(0,0,0,.55)}
  h1{margin:0 0 4px;font-size:20px}
  .sub{font-size:12px;color:rgba(255,255,255,.62);margin-bottom:16px}
  .tabs{display:flex;gap:8px;margin:12px 0}
  .tabs button{flex:1;height:38px;border:1px solid rgba(255,255,255,.25);border-radius:8px;background:rgba(255,255,255,.08);color:#fff;cursor:pointer}
  .tabs button[aria-selected=true]{background:#7c4dff;border-color:#7c4dff}
  .btn{width:100%;height:44px;border:0;border-radius:10px;background:#7c4dff;color:#fff;font-size:14px;font-weight:600;cursor:pointer;margin-top:14px}
  .btn.ghost{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.28)}
  a.btn{display:flex;align-items:center;justify-content:center;text-decoration:none}
  textarea{width:100%;height:110px;padding:10px;border-radius:8px;border:1px solid #bbb;font:12px monospace}
  input{width:100%;height:42px;padding:0 10px;border-radius:8px;border:1px solid #bbb;margin-top:8px}
  ol{padding-left:20px;line-height:1.9;font-size:13px;color:rgba(255,255,255,.88)}
  code{background:rgba(255,255,255,.12);padding:2px 6px;border-radius:6px;font-size:13px}
  .pair{font-size:15px;padding:10px 12px;border:1px solid rgba(124,77,255,.5);border-radius:10px;background:rgba(124,77,255,.16);margin:10px 0}
  .status{display:none;margin-top:14px;padding:10px 12px;border-radius:10px;font-size:13px;white-space:pre-wrap;line-height:1.6}
  .status.show{display:block}.status.ok{background:rgba(47,158,115,.2)}.status.err{background:rgba(207,75,69,.2)}.status.info{background:rgba(255,255,255,.1)}
  .hint{font-size:11.5px;color:rgba(255,255,255,.62);line-height:1.6}
  .foot{margin-top:16px;font-size:11px;color:rgba(255,255,255,.45)}
</style>
</head>
<body>
<div class="card">
  <h1>LI PASS 账号绑定</h1>
  <div class="sub">此链接 {{TTL}} 分钟内有效 · pass.levelinfinite.com 奖励中心</div>

  <div class="tabs" role="tablist">
    <button id="tab-ext" type="button" role="tab" aria-selected="true">浏览器助手（推荐）</button>
    <button id="tab-cookie" type="button" role="tab" aria-selected="false">粘贴 Cookie</button>
    <button id="tab-password" type="button" role="tab" aria-selected="false">账号密码</button>
  </div>

  <section id="panel-ext">
    <ol>
      <li>下载并解压 <b>blabot-cookie-helper.zip</b>，在 Chrome / Edge 的 <code>chrome://extensions</code>（Edge 为 <code>edge://extensions</code>）打开开发者模式，<b>加载已解压的扩展程序</b>。</li>
      <li>打开 <a href="https://pass.levelinfinite.com/rewards?lang=zh&points=%2Fpoints%2Fsign-in" target="_blank" rel="noopener noreferrer" style="color:#b39bff">pass.levelinfinite.com 奖励中心</a> 并登录您的 LIP 账号。</li>
      <li>点浏览器右上角 <b>BlablaBot Cookie 助手</b> 图标：本页链接会被自动识别，点<b>「确认提取 Cookie 并绑定」</b>即可。</li>
    </ol>
    <div class="pair">本页短匹配码：<code id="pair-code">{{PAIR_CODE}}</code> <button type="button" id="copy-pair" style="float:right">复制</button></div>
    <a class="btn" id="helper-download" href="/nikke/cookie-helper/download" download="blabot-cookie-helper.zip">下载 BlablaBot 浏览器助手</a>
    <p class="hint">助手仅读取 pass.levelinfinite.com 的 lip_* 登录 Cookie，确认后才会上传；本页会自动等待绑定结果。</p>
  </section>

  <section id="panel-cookie" hidden>
    <label>粘贴 pass.levelinfinite.com Cookie</label>
    <textarea id="cookie-input" placeholder="lip_openid=...; lip_token=...; lip_uid=..." autocomplete="off" spellcheck="false"></textarea>
    <button class="btn" id="cookie-submit" type="button">校验 Cookie 并绑定</button>
  </section>

  <section id="panel-password" hidden>
    <p class="hint">账号密码登录由后台无头浏览器完成，可能遇到人机验证；更推荐使用浏览器助手或粘贴 Cookie。</p>
    <input id="email" type="email" placeholder="邮箱地址" autocomplete="username">
    <input id="password" type="password" placeholder="密码" autocomplete="current-password">
    <button class="btn" id="password-submit" type="button">登录并绑定</button>
    <div id="captcha-box" hidden style="margin-top:12px">
      <img id="captcha-img" alt="人机验证" style="width:100%;border-radius:8px">
      <input id="captcha-dx" type="range" min="0" max="400" value="0" style="width:100%">
      <button class="btn ghost" id="captcha-submit" type="button">提交验证</button>
      <p class="hint">拖动滑块使拼图对齐后点「提交验证」。</p>
    </div>
  </section>

  <div class="status" id="status"></div>
  <p class="foot">绑定成功后推荐发送 #LPass开启全量签到，每天自动签到。</p>
</div>

<script>
const TOKEN = "{{TOKEN}}";
const $ = (id) => document.getElementById(id);
let pollTimer = null;

function setStatus(text, kind) {
  const box = $("status");
  box.className = "status show " + (kind || "info");
  box.textContent = text;
}
function showTab(name) {
  for (const tab of ["ext", "cookie", "password"]) {
    $("tab-" + tab).setAttribute("aria-selected", String(tab === name));
    $("panel-" + tab).hidden = tab !== name;
  }
}
async function readJson(resp) {
  const text = await resp.text();
  try { return JSON.parse(text); }
  catch (e) { return { ok: false, msg: "服务端返回了网页而不是数据（网关超时或反代异常），请稍后重试。" }; }
}
let captchaId = "";
function hideCaptcha() { $("captcha-box").hidden = true; }
function showCaptcha(data) {
  $("captcha-box").hidden = false;
  $("captcha-img").src = "data:image/png;base64," + (data.captcha_png || "");
  $("captcha-dx").max = String(data.captcha_width || 300);
  captchaId = data.captcha_id || "";
  setStatus(data.message || "请完成人机验证", "info");
}
function onSuccess(data) {
  hideCaptcha();
  setStatus(data.message || ("绑定成功，账号：" + (data.nickname || "LI PASS 账号")), "ok");
  for (const id of ["cookie-submit", "password-submit"]) $(id).disabled = true;
  clearInterval(pollTimer); pollTimer = null;
}
function onFailure(data) {
  hideCaptcha();
  setStatus(data.msg || data.error || data.message || "绑定失败", "err");
}
async function pollStatus() {
  try {
    const r = await fetch("/nikke/lpass/api/" + TOKEN + "/status", { cache: "no-store" });
    const data = await readJson(r);
    if (data.status === "success") { onSuccess(data); return; }
    if (data.status === "failed") { onFailure(data); return; }
    if (data.status === "captcha") { showCaptcha(data); return; }
    if (data.status === "logging_in") setStatus("正在登录中，请稍候…", "info");
  } catch (e) {}
}
function startPoll() {
  if (!pollTimer) pollTimer = setInterval(pollStatus, 2000);
  pollStatus();
}
$("tab-ext").addEventListener("click", () => showTab("ext"));
$("tab-cookie").addEventListener("click", () => showTab("cookie"));
$("tab-password").addEventListener("click", () => showTab("password"));
$("copy-pair").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("pair-code").textContent.trim()); setStatus("已复制匹配码", "ok"); } catch (e) {}
});
$("cookie-submit").addEventListener("click", async () => {
  const cookie = $("cookie-input").value.trim();
  if (!cookie) { setStatus("请先粘贴 Cookie", "err"); return; }
  setStatus("正在校验 Cookie…", "info");
  const r = await fetch("/nikke/lpass/api/" + TOKEN + "/cookie", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({cookie})
  });
  const data = await readJson(r);
  if (data.status === "success") onSuccess(data); else onFailure(data);
});
$("password-submit").addEventListener("click", async () => {
  const email = $("email").value.trim(), password = $("password").value;
  if (!email || !password) { setStatus("请填写邮箱和密码", "err"); return; }
  setStatus("正在启动登录…", "info");
  const r = await fetch("/nikke/lpass/api/" + TOKEN + "/login", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({email, password})
  });
  const data = await readJson(r);
  if (data.ok) { setStatus("登录进行中，请稍候…", "info"); startPoll(); } else onFailure(data);
});
$("captcha-submit").addEventListener("click", async () => {
  const dx = Number($("captcha-dx").value || 0);
  const r = await fetch("/nikke/lpass/api/" + TOKEN + "/captcha", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({dx: dx, challenge_id: captchaId})
  });
  const data = await readJson(r);
  if (!data.ok) setStatus(data.msg || "验证码提交失败", "err");
  else setStatus("已提交验证，等待结果…", "info");
});
startPoll();
</script>
</body>
</html>"""


class LoginBody(BaseModel):
    email: str = ""
    password: str = ""


class CookieBody(BaseModel):
    cookie: str = ""


class CaptchaBody(BaseModel):
    dx: float = 0
    challenge_id: str = ""


def _bad(msg: str, status: int = 410) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><meta charset="utf-8">'
        '<body style="background:#12101c;color:#e8e6f0;font:15px system-ui;padding:28px">'
        f"{html.escape(msg)}</body>", status_code=status)


async def _notify_session(session, text: str) -> None:
    """把绑定结果发回聊天（与 #bla登录 一致：群里发群、私聊发私聊）。"""
    ws = str(getattr(session, "notify_ws", "") or "")
    if not ws:
        return
    try:
        from gsuid_core.gss import gss

        transport = gss.active_bot.get(ws)
        if transport is None:
            return
        group = str(session.group_id or "")
        if group:
            await transport.target_send(text, "group", group, session.bot_id,
                                        str(getattr(session, "notify_self", "") or ""),
                                        group_id=group, at_sender=False, wait_recall=True)
        else:
            await transport.target_send(text, "direct", str(session.user_id),
                                        session.bot_id,
                                        str(getattr(session, "notify_self", "") or ""),
                                        at_sender=True, wait_recall=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"[Lpass] 绑定结果推送失败 error_type={type(exc).__name__}")


def _mask(openid: str) -> str:
    if not openid:
        return ""
    return openid[:4] + "*" * 8 + openid[-4:]


def _success_payload(nickname: str, points: int, days: int, openid: str) -> dict:
    lines = ["绑定成功", f"账号：{nickname or 'LI PASS 账号'}", f"金币：{points}"]
    lines.append(f"登录态剩余约 {days} 天" if days else "登录态有效期未知，失效后需重新绑定")
    lines.append("推荐发送 #LPass开启全量签到，每天自动签到")
    hint = f"登录态剩余约 {days} 天" if days else "登录态有效期未知，失效后需重新绑定"
    return {"ok": True, "status": "success", "nickname": nickname, "points": points,
            "days": days, "masked": _mask(openid), "message": "\n".join(lines),
            "area": "LI PASS 奖励中心", "uid": "", "expiry_hint": hint, "relogin": False}


_RESULTS: dict[str, dict] = {}


async def _complete_binding(token: str, session, cookie) -> None:
    """登录成功后统一落库、更新会话并推送聊天。"""
    try:
        summary = await verify(cookie)
    except LPassAuthError:
        session.status = "failed"
        session.error = "登录完成但未拿到有效 LIP 登录态，请改用 Cookie 绑定。"
        await _notify_session(session, "LEVELINFINITEPASS绑定失败：未拿到有效登录态，请改用 Cookie 绑定。")
        return
    except LPassError as exc:
        session.status = "failed"
        session.error = f"登录态校验失败：{exc}"
        await _notify_session(session, f"LEVELINFINITEPASS绑定失败：{exc}")
        return
    nickname = str(summary.get("nickname") or cookie.user_name or "")
    if getattr(session, "replace_revision", "") and str(session.replace_revision) != str(cookie.openid):
        session.status = "failed"
        session.error = "重新绑定须使用原账号；原绑定未替换。"
        await _notify_session(session, "LEVELINFINITEPASS绑定失败：重新绑定须使用原账号；原绑定未替换。")
        return
    try:
        await LPassBind.save_bind(
            session.user_id, session.bot_id, session.group_id,
            cookie_enc=encrypt_cookie(cookie),
            lip_openid=cookie.openid,
            nickname=nickname,
            expire_at=cookie.expire_at,
        )
    except Exception as exc:  # noqa: BLE001
        session.status = "failed"
        session.error = "登录成功但保存绑定失败，请稍后重试。"
        logger.error(f"[Lpass] 绑定保存异常 error_type={type(exc).__name__}")
        await _notify_session(session, "LEVELINFINITEPASS绑定失败：保存绑定失败，请稍后重试。")
        return
    session.nickname = nickname
    session.status = "success"
    payload = _success_payload(nickname, int(summary.get("points") or 0),
                               cookie.days_left, cookie.openid)
    _RESULTS[token] = payload
    logger.info("[Lpass] 网页登录绑定成功")
    await _notify_session(session, "LEVELINFINITEPASS" + payload["message"])


async def _finish_password_login(token: str, email: str, password: str) -> None:
    """后台账号密码登录（共享浏览器，验证码回传页面由用户提交）。"""
    session = sessions.get(token)
    if session is None:
        return

    async def on_captcha(challenge: dict):
        if sessions.get(token) is not session:
            return None
        session.captcha_id = secrets.token_urlsafe(12)
        session.captcha_png = challenge.get("png") or b""
        session.captcha_size = {"width": int(challenge.get("width") or 0),
                                "height": int(challenge.get("height") or 0)}
        session.captcha_kind = str(challenge.get("kind") or "slider")
        session.captcha_dx = None
        session.captcha_points = None
        session.captcha_event.clear()
        session.status = "captcha"
        try:
            await asyncio.wait_for(session.captcha_event.wait(), timeout=300)
        except asyncio.TimeoutError:
            session.captcha_png = None
            session.captcha_id = ""
            session.status = "logging_in"
            return None
        session.status = "logging_in"
        session.captcha_png = None
        return session.captcha_dx

    try:
        cookie = await login_with_password(email, password, timeout=600, on_captcha=on_captcha)
    except LoginError as exc:
        session.status = "failed"
        session.error = str(exc)
        await _notify_session(session, "LEVELINFINITEPASS绑定失败：" + str(exc)[:200])
        return
    except Exception as exc:  # noqa: BLE001
        logger.error(f"[Lpass] 账号密码登录异常 error_type={type(exc).__name__}")
        session.status = "failed"
        session.error = "登录未完成，请改用浏览器助手或 Cookie 绑定。"
        return
    await _complete_binding(token, session, cookie)


@app.get("/nikke/lpass/{token}", response_class=HTMLResponse)
async def lpass_login_page(token: str):
    session = sessions.get(token)
    if session is None or session.mode != "lpass":
        return _bad("链接已失效，请在聊天里重新发送「#LPass绑定」。")
    ttl = max(1, int((session.created_at + session.ttl - time.time()) // 60))
    return HTMLResponse(PAGE.replace("{{TOKEN}}", html.escape(token))
                        .replace("{{TTL}}", str(ttl))
                        .replace("{{PAIR_CODE}}", html.escape(format_pair_code(session.pair_code))),
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@app.post("/nikke/lpass/api/{token}/login")
async def lpass_login_submit(token: str, payload: LoginBody):
    session = sessions.get(token)
    if session is None or session.mode != "lpass":
        return JSONResponse({"ok": False, "status": "failed",
                             "msg": "链接已失效，请重新发送 #LPass绑定。"}, status_code=410)
    if session.status == "success":
        cached = _RESULTS.get(token)
        return JSONResponse(cached or {"ok": True, "status": "success", "nickname": session.nickname})
    if session.status in ("logging_in", "captcha"):
        return JSONResponse({"ok": True, "status": session.status})
    email = payload.email.strip()
    password = payload.password
    if not email or not password:
        return JSONResponse({"ok": False, "status": "failed", "msg": "请填写邮箱和密码"}, status_code=400)
    session.status = "logging_in"
    session.error = ""
    asyncio.create_task(_finish_password_login(token, email, password))
    return JSONResponse({"ok": True, "status": "logging_in"})


@app.post("/nikke/lpass/api/{token}/captcha")
async def lpass_login_captcha(token: str, payload: CaptchaBody):
    session = sessions.get(token)
    if session is None or session.mode != "lpass" or session.status != "captcha":
        return JSONResponse({"ok": False, "msg": "当前不需要验证码"}, status_code=400)
    if payload.challenge_id and payload.challenge_id != session.captcha_id:
        return JSONResponse({"ok": False, "msg": "验证码已更新，请使用当前图片"}, status_code=400)
    if not (0 <= float(payload.dx) <= 500):
        return JSONResponse({"ok": False, "msg": "验证码位移无效"}, status_code=400)
    session.captcha_dx = float(payload.dx)
    session.captcha_event.set()
    return JSONResponse({"ok": True})


def lpass_status_data(token: str) -> dict:
    session = sessions.get(token)
    if session is None or getattr(session, "mode", "") != "lpass":
        return {"ok": False, "status": "failed", "msg": "链接已失效，请重新发送 #LPass绑定。",
                "error": "链接已失效，请重新发送 #LPass绑定。"}
    if session.status == "success":
        cached = _RESULTS.get(token) or {}
        out = dict(cached) if cached else {"ok": True, "status": "success", "nickname": session.nickname}
        out.setdefault("ok", True); out.setdefault("status", "success")
        out.setdefault("area", "LI PASS 奖励中心")
        out.setdefault("relogin", False)
        return out
    if session.status == "failed":
        return {"ok": False, "status": "failed", "msg": session.error or "登录失败，请重试。",
                "error": session.error or "登录失败，请重试。"}
    if session.status == "captcha":
        return {"ok": True, "status": "captcha",
                "message": "请完成人机验证：拖动滑块使拼图对齐后提交。",
                "captcha_png": base64.b64encode(session.captcha_png or b"").decode(),
                "captcha_width": int((session.captcha_size or {}).get("width") or 0),
                "captcha_id": session.captcha_id}
    return {"ok": True, "status": session.status, "message": getattr(session, "error", "") or ""}


@app.get("/nikke/lpass/api/{token}/status")
async def lpass_login_status(token: str):
    session = sessions.get(token)
    if session is None or session.mode != "lpass":
        return JSONResponse({"ok": False, "status": "failed",
                             "msg": "链接已失效，请重新发送 #LPass绑定。"}, status_code=410)
    return JSONResponse(lpass_status_data(token))


@app.post("/nikke/lpass/api/{token}/cookie")
async def lpass_login_cookie(token: str, payload: CookieBody):
    session = sessions.get(token)
    if session is None or session.mode != "lpass":
        return JSONResponse({"ok": False, "status": "failed",
                             "msg": "链接已失效，请重新发送 #LPass绑定。"}, status_code=410)
    return await lpass_cookie_submit(session, payload.cookie)


async def lpass_cookie_submit(session, cookie_text: str) -> JSONResponse:
    cookie = parse_cookie(cookie_text)
    if cookie is None:
        return JSONResponse({"ok": False, "status": "failed",
                             "msg": "这段内容里没有 lip_openid / lip_token，请复制完整 Cookie。"},
                            status_code=400)
    try:
        summary = await verify(cookie)
    except LPassAuthError:
        return JSONResponse({"ok": False, "status": "failed",
                             "msg": "Cookie 无效或已过期。"}, status_code=400)
    except LPassError as exc:
        return JSONResponse({"ok": False, "status": "failed",
                             "msg": f"校验失败：{exc}"}, status_code=400)
    nickname = str(summary.get("nickname") or cookie.user_name or "")
    if getattr(session, "replace_revision", "") and str(session.replace_revision) != str(cookie.openid):
        session.status = "failed"
        session.error = "重新绑定须使用原账号；原绑定未替换。"
        return JSONResponse({"ok": False, "status": "failed", "msg": session.error}, status_code=400)
    try:
        await LPassBind.save_bind(
            session.user_id, session.bot_id, session.group_id,
            cookie_enc=encrypt_cookie(cookie), lip_openid=cookie.openid,
            nickname=nickname, expire_at=cookie.expire_at)
    except Exception as exc:  # noqa: BLE001
        logger.error(f"[Lpass] Cookie 绑定保存异常 error_type={type(exc).__name__}")
        return JSONResponse({"ok": False, "status": "failed",
                             "msg": "校验通过但保存绑定失败，请稍后重试。"}, status_code=500)
    session.nickname = nickname
    session.status = "success"
    result = _success_payload(nickname, int(summary.get("points") or 0),
                              cookie.days_left, cookie.openid)
    _RESULTS[session.token] = result
    await _notify_session(session, "LEVELINFINITEPASS" + result["message"])
    return JSONResponse(result)


def lpass_ext_session_data(session) -> dict:
    """供 BlablaBot Cookie 助手 /nikke/api/ext/session 兼容返回。"""
    ttl_left = max(0, int(session.created_at + session.ttl - time.time()))
    return {
        "ok": True,
        "token": session.token,
        "pair_code": format_pair_code(session.pair_code),
        "area_label": "LI PASS 奖励中心",
        "relogin": False,
        "status": session.status,
        "ttl_left": ttl_left,
        "min_ext_version": "1.0.0",
        "service": "lpass",
    }


async def lpass_ext_cookie_submit(session, cookie_text: str) -> JSONResponse:
    """供 BlablaBot Cookie 助手 /nikke/api/ext/cookie 兼容调用。"""
    if session.status == "success":
        return JSONResponse({"ok": False, "msg": "该链接已完成绑定"})
    if session.status == "logging_in":
        return JSONResponse({"ok": False, "msg": "链接正在使用或已完成"})
    result = await lpass_cookie_submit(session, cookie_text)
    if result.status_code == 200:
        try:
            data = result.body
            import json as _json
            d = _json.loads(bytes(data).decode("utf-8")) if isinstance(data, (bytes, bytearray)) else {}
        except Exception:
            d = {}
        if d.get("status") == "success":
            return JSONResponse({"ok": True, "token": session.token, "generation": session.generation})
    return result
