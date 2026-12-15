"""LIP 登录态获取：Cookie 导入与账号密码登录（Playwright）。

登录入口实测（2026-11-07，pass.levelinfinite.com/rewards）：
- 页面右上角头像 → 弹窗默认是「邮箱 + 验证码」注册/登录；
- 点弹窗里的「密码登录」才切到 邮箱/密码 两个输入框，提交按钮文案是「注册/登录」；
- 提交后可能弹腾讯 TCaptcha（iframe 域名含 captcha），需要拖拼图。
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Optional

try:
    from gsuid_core.logger import logger
except Exception:  # 离线测试
    import logging
    logger = logging.getLogger('BlablaBot.lpass')

from .api import LPassAPI, LPassAuthError, LPassCookie, LPassError, parse_cookie

REWARDS_URL = "https://pass.levelinfinite.com/rewards?lang=zh&points=%2Fpoints%2Fsign-in"
MODAL_ENTRY = "密码登录"
SUBMIT_TEXT = "登录"


class LoginError(Exception):
    """登录流程失败，消息可直接展示。"""


async def verify(cookie: LPassCookie, *, user_agent: Optional[str] = None) -> dict:
    """用金币接口验证登录态，成功时返回账号摘要。"""
    kwargs = {"user_agent": user_agent} if user_agent else {}
    async with LPassAPI(cookie, **kwargs) as api:
        # 前端登录后第一件事是建会话；失败不致命，奖励接口仍靠 Cookie。
        try:
            await api.open_session()
        except LPassError:
            pass
        points = await api.points()
        try:
            info = await api.user_info()
        except LPassError:
            info = {}
    nickname = (
        str(info.get("username") or info.get("user_name") or "")
        or cookie.user_name
    )
    return {
        "nickname": nickname,
        "points": points.get("total", 0),
        "openid": cookie.openid,
    }


SUBMIT_JS = """
() => {
  const hits = [...document.querySelectorAll('*')].filter(
    e => e.children.length === 0 && (e.textContent || '').trim() === '登录');
  if (!hits.length) return null;
  let best = null, bestW = 0;
  for (const el of hits) {
    const btn = el.closest('button') || el.parentElement || el;
    const r = btn.getBoundingClientRect();
    if (r.width > bestW) { bestW = r.width; best = btn; }
  }
  if (!best || bestW < 120) return null;
  const r = best.getBoundingClientRect();
  return {x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width};
}
"""


async def _submit(page) -> bool:
    """密码表单的提交按钮文案是「登录」；按最宽的候选点击，避开「邮箱登录」。"""
    box = None
    try:
        box = await page.evaluate(SUBMIT_JS)
    except Exception:  # noqa: BLE001
        box = None
    if isinstance(box, dict):
        try:
            await page.mouse.click(float(box["x"]), float(box["y"]))
            return True
        except Exception:  # noqa: BLE001
            pass
    try:
        await page.get_by_text(SUBMIT_TEXT, exact=True).first.click(timeout=6000)
        return True
    except Exception:  # noqa: BLE001
        return False


async def _open_login_modal(page) -> None:
    """点右上角头像打开登录弹窗（坐标按视口宽度推算，避开 svg 选择器）。"""
    width = page.viewport_size["width"] if page.viewport_size else 1500
    candidates = [(width - 53, 44), (width - 106, 44), (width - 70, 60)]
    for x, y in candidates:
        try:
            await page.mouse.click(x, y)
        except Exception:  # noqa: BLE001
            continue
        try:
            await page.get_by_text(MODAL_ENTRY, exact=True).first.wait_for(timeout=6000)
            return
        except Exception:  # noqa: BLE001
            continue
    raise LoginError("没能打开登录弹窗（页面结构可能变化），请改用 Cookie 绑定。")


CAPTCHA_BOX_JS = r"""
() => {
  const walk = (root, out) => {
    for (const el of root.querySelectorAll('*')) { out.push(el); if (el.shadowRoot) walk(el.shadowRoot, out); }
    return out;
  };
  const all = walk(document, []);
  const sels = ['#tcaptcha_iframe', '.tcaptcha-transform', 'iframe[src*="captcha"]', '[id*="tcaptcha"]'];
  for (const sel of sels) {
    const el = all.find(e => { try { return e.matches && e.matches(sel); } catch (x) { return false; } });
    if (el) {
      const r = el.getBoundingClientRect();
      if (r.width > 150 && r.height > 80) return {x: r.x, y: r.y, width: r.width, height: r.height};
    }
  }
  const ifr = all.find(e => e.tagName === 'IFRAME' && (e.src || '').toLowerCase().includes('captcha'));
  if (ifr) {
    const r = ifr.getBoundingClientRect();
    if (r.width > 150 && r.height > 80) return {x: r.x, y: r.y, width: r.width, height: r.height};
  }
  return null;
}
"""


async def _captcha_box(page):
    """返回验证码组件在页面上的实际矩形（CSS 像素）。"""
    # 1) Playwright 定位器（可穿透 shadow DOM）
    for sel in ("#tcaptcha_iframe", ".tcaptcha-transform", "iframe[src*='captcha']"):
        try:
            loc = page.locator(sel).first
            if await loc.count():
                box = await loc.bounding_box()
                if box and 150 < box.get("width", 0) <= 900 and 80 < box.get("height", 0) <= 900:
                    return {"x": box["x"], "y": box["y"],
                            "width": box["width"], "height": box["height"]}
        except Exception:  # noqa: BLE001
            continue
    # 2) DOM 选择器（最准确）
    try:
        box = await page.evaluate(CAPTCHA_BOX_JS)
        if box and 150 < box.get("width", 0) <= 900 and 80 < box.get("height", 0) <= 900:
            return box
    except Exception:  # noqa: BLE001
        pass
    # 再试真正的 captcha 第三方 frame（排除 pass 主站自身）
    try:
        for fr in page.frames:
            url = (fr.url or "").lower()
            if "captcha" not in url or "pass.levelinfinite.com" in url:
                continue
            try:
                el = await fr.frame_element()
                box = await el.bounding_box()
            except Exception:  # noqa: BLE001
                box = None
            if not box:
                continue
            w, h = box.get("width", 0), box.get("height", 0)
            if 150 < w <= 900 and 80 < h <= 900:
                return {"x": box["x"], "y": box["y"], "width": w, "height": h}
    except Exception:  # noqa: BLE001
        pass
    return None


async def _captcha_present(page_or_ctx) -> bool:
    page = getattr(page_or_ctx, "page", page_or_ctx)
    try:
        pages = getattr(page_or_ctx, "pages", None) or [page]
    except Exception:  # noqa: BLE001
        pages = [page]
    for p in pages:
        try:
            if await _captcha_box(p):
                return True
        except Exception:  # noqa: BLE001
            continue
    # 兜底 1：任意 captcha frame（不限制尺寸，移动端验证码可能较小）
    try:
        for fr in page.frames:
            if "captcha" not in (fr.url or "").lower():
                continue
            try:
                el = await fr.frame_element()
                box = await el.bounding_box()
            except Exception:  # noqa: BLE001
                continue
            if box and box.get("width", 0) > 80 and box.get("height", 0) > 60:
                return True
    except Exception:  # noqa: BLE001
        pass
    # 兜底 2：页面文字出现安全验证类提示
    try:
        text = await page.evaluate("() => (document.body && document.body.innerText) || ''")
        for kw in ("安全验证", "人机验证", "请完成验证", "拖动滑块", "最相似的图像", "请输入验证码"):
            if kw in text:
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


async def _solve_captcha(ctx, page, *, attempts: int = 4) -> bool:
    """腾讯 TCaptcha 拼图：截图 → 定位缺口 → 拟人拖动。失败返回 False。"""
    try:
        from ..nikke_login.browser import _analyze, _find_captcha, _human_drag
    except Exception:  # noqa: BLE001
        return False

    for _ in range(attempts):
        _, el, box = await _find_captcha(ctx)
        if el is None or not box:
            return False
        try:
            shot = await el.screenshot(scale="css")
            _, target = _analyze(shot)
        except Exception:  # noqa: BLE001
            return False
        if not target:
            return False
        dx, sy, sx = target
        try:
            await _human_drag(page, box["x"] + sx, box["y"] + sy, dx)
        except Exception:  # noqa: BLE001
            return False
        await page.wait_for_timeout(3000)
        _, el2, _ = await _find_captcha(ctx)
        if el2 is None:
            return True
    return False


async def _wait_lip_cookie(context, *, timeout: float) -> Optional[LPassCookie]:
    """轮询 context.cookies，直到出现 lip_token。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        station = await context.cookies("https://pass.levelinfinite.com")
        merged = "; ".join(f"{c['name']}={c['value']}" for c in station)
        cookie = parse_cookie(merged)
        if cookie is not None:
            return cookie
        await asyncio.sleep(2)
    return None


async def _capture_login_captcha(page, box):
    shot = b""
    for sel in ("#tcaptcha_iframe", ".tcaptcha-transform", "iframe[src*='captcha']"):
        try:
            loc = page.locator(sel).first
            if await loc.count():
                shot = await loc.screenshot(scale="css", timeout=15000)
                if shot:
                    break
        except Exception:  # noqa: BLE001
            continue
    if not shot:
        try:
            import io
            from PIL import Image
            full = await page.screenshot(timeout=20000)
            img = Image.open(io.BytesIO(full)).convert("RGB")
            left, top = int(box["x"]), int(box["y"])
            img = img.crop((left, top, left + int(box["width"]), top + int(box["height"])))
            buf = io.BytesIO(); img.save(buf, format="PNG"); shot = buf.getvalue()
        except Exception:  # noqa: BLE001
            shot = b""
    return shot


async def _apply_captcha_answer(page, box, answer):
    if isinstance(answer, (int, float)) and not isinstance(answer, bool):
        from ..nikke_login.browser import _human_drag
        await _human_drag(page, box["x"] + 40, box["y"] + box["height"] - 24, float(answer))
    elif isinstance(answer, list):
        for pt in answer[:12]:
            await page.mouse.click(box["x"] + float(pt.get("x", 0)),
                                   box["y"] + float(pt.get("y", 0)))
            await page.wait_for_timeout(300)
        await page.mouse.click(box["x"] + box["width"] * 0.88, box["y"] + box["height"] * 0.93)


async def login_with_password(email: str, password: str, *,
                              timeout: int = 600,
                              on_step: Optional[Callable[[str], None]] = None,
                              on_captcha: Optional[Callable[[dict], object]] = None) -> LPassCookie:
    """用账号密码在网页端登录，回捞 lip_* Cookie。

    参考 #bla 账号密码登录：共享浏览器管理器、阶段提示、验证码回传网页由用户提交。
    """
    from ..nikke_browser.runtime import playwright as browser_playwright

    def step(text: str):
        if on_step is not None:
            try:
                on_step(text)
            except Exception:  # noqa: BLE001
                pass

    deadline = time.time() + max(120, int(timeout))
    async with browser_playwright(error_type=LoginError, operation="LPass 账号密码登录") as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await browser.new_context(
                locale="zh-CN", viewport={"width": 1500, "height": 950})
            page = await context.new_page()
            step("打开奖励中心")
            await page.goto(REWARDS_URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(9000)
            for label in ("接受所有可选 cookies", "接受全部", "Accept all"):
                try:
                    await page.get_by_role("button", name=label).first.click(timeout=2500)
                    break
                except Exception:  # noqa: BLE001
                    continue

            step("打开登录弹窗")
            await _open_login_modal(page)
            step("切换密码登录")
            await page.get_by_text(MODAL_ENTRY, exact=True).first.click(timeout=15000)
            await page.wait_for_timeout(2500)

            step("填写邮箱与密码")
            await page.get_by_placeholder("邮箱地址").first.fill(email, timeout=15000)
            await page.get_by_placeholder("密码").first.fill(password, timeout=15000)

            step("提交登录")
            if not await _submit(page):
                raise LoginError("没找到登录提交按钮，请改用浏览器助手登录。")

            step("处理可能的人机验证")
            await page.wait_for_timeout(4000)
            rounds = 0
            while time.time() < deadline:
                cookie = await _wait_lip_cookie(context, timeout=2)
                if cookie is not None:
                    return cookie
                if await _captcha_present(context):
                    rounds += 1
                    if rounds > 8:
                        raise LoginError("人机验证多次未通过，请改用浏览器助手登录。")
                    box = await _captcha_box(page)
                    shot = await _capture_login_captcha(page, box) if box else b""
                    if not box or not shot:
                        await page.wait_for_timeout(1000)
                        continue
                    step("等待验证码确认")
                    answer = None
                    if on_captcha is not None:
                        answer = await on_captcha({"png": shot,
                                                   "width": int(box["width"]),
                                                   "height": int(box["height"]),
                                                   "kind": "slider"})
                        if answer is None:
                            raise LoginError("验证码等待超时，请重试。")
                    else:
                        from ..nikke_login.browser import _analyze
                        _, target = _analyze(shot)
                        if not target:
                            raise LoginError("出现人机验证，请改用浏览器助手登录。")
                        answer = target[0]
                    try:
                        await _apply_captcha_answer(page, box, answer)
                    except Exception:  # noqa: BLE001
                        pass
                    await page.wait_for_timeout(3000)
                    continue
                await page.wait_for_timeout(1000)
            raise LoginError("登录超时，请重试或改用浏览器助手。")
        finally:
            await browser.close()


__all__ = ["LPassAuthError", "LoginError", "login_with_password", "verify"]
