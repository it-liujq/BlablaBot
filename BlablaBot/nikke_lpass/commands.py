"""LPass 命令：绑定 / 解绑 / 状态 / 日常。

触发器名按用户要求写成 ``#LPass绑定``、``#LPass签到``：注册时 prefix=False，
所以不受插件级 ``nk`` 前缀影响；带 nk 的写法不会命中这两个命令。
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import replace
from typing import Optional

from gsuid_core.bot import Bot
from gsuid_core.logger import logger
from gsuid_core.models import Event
from gsuid_core.sv import SV

from ..nikke_commands import command_prefix
from ..nikke_login.commands import get_base_url
from ..nikke_login.session import format_pair_code, sessions
from .api import LPassAPI, LPassAuthError, LPassCookie, LPassError, parse_cookie
from .auth import LoginError, login_with_password, verify
from .report import (render, render_auto_status, render_bind, render_compact,
                     render_status_detail)
from .store import (
    FULL_SIGN_TIME,
    LPassBind,
    decrypt_cookie,
    encrypt_cookie,
    ensure_ready,
    mask_openid,
)
from .tasks import DailyRunner
from .ui import send_friend_requests

sv_lpass = SV("LI PASS 奖励中心", pm=6, priority=4)

_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}


def _lock(user_id: str, bot_id: str) -> asyncio.Lock:
    return _LOCKS.setdefault((str(user_id), str(bot_id)), asyncio.Lock())


def _triggers(name: str) -> tuple[str, ...]:
    """#LPass 命令不区分大小写：同时注册原样/全小写/全大写。"""
    return (name, name.lower(), name.upper())


def _register(sv, names):
    """逐个注册触发器（避免部分 Core 版本对 tuple + prefix=False 支持不一致）。"""
    def deco(func):
        for name in names:
            sv.on_command(name, prefix=False)(func)
        return func
    return deco



async def _reply(bot: Bot, ev: Event, text: str, *, title: str = "LPass", **_ignored) -> None:
    """LPass 回复统一直接 @ 发命令的人，不再使用合并转发。"""
    try:
        await bot.send(str(text), at_sender=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"[Lpass] 回复失败 error_type={type(exc).__name__}")
        raise


_LPASS_LOGIN_GUIDE = (
    "登录方式指引（最推荐方式一：与本地浏览器共享登录态，更持久）\n\n"
    "【方式一：安装 BlablaBot 浏览器助手（推荐 · 自动提取免手动复制）】\n"
    "1. 打开上方登录链接，切到“浏览器助手（推荐）”，点击“下载 BlablaBot 浏览器助手”并按弹窗步骤安装（支持电脑版 Chrome / Edge）。\n"
    "2. 打开 https://pass.levelinfinite.com/rewards?lang=zh&points=%2Fpoints%2Fsign-in 登录自己的账号后，点击浏览器右上角助手图标。\n"
    "3. 助手会自动识别已打开的登录页（也可直接粘贴上方专属链接；记住本 Bot 后可仅贴上方短匹配码），核对目标后点确认即可一步完成绑定。\n\n"
    "【方式二：网页账号密码登录（免装扩展 · 手机端适用）】\n"
    "1. 直接打开上方登录链接，切到“账号密码”模式，无需安装任何浏览器扩展。\n"
    "2. 输入 LIP 账号邮箱与密码并按页面提示完成拼图/点选验证即可绑定；账号密码登录可能因官方风控或验证码无法登录成功，优先使用浏览器助手。\n\n"
    "【方式三：通用兜底 · Get cookies.txt Clean（已装过可直接用）】\n"
    "1. 安装 Get cookies.txt Clean：\n"
    "https://chromewebstore.google.com/detail/get-cookiestxt-clean/ahmnmhfbokciafffnknlekllgcnafnie\n"
    "2. 安装后打开 https://pass.levelinfinite.com/ 并登录自己的账号。\n"
    "3. 点击浏览器中的扩展，复制当前站点Cookie，或导出cookies.txt。\n"
    "4. 回到上方Bot登录链接，选择“粘贴 Cookie”，粘贴或选择导出的文件。\n\n"
    "安全提示：账号密码与 Cookie 请只在登录网页或浏览器助手中录入，不要发到群里。"
)


HELP = (
    "LEVEL INFINITE PASS 奖励中心\n"
    "#LPass绑定 —— 打开网页登录链接（浏览器内完成全部登录操作）\n"
    "#LPass重新绑定 —— 已绑定后更新登录态（同账号更新）\n"
    "#LPass签到 —— 签到 + 好友请求/分享 + 领取，默认回简要结果\n"
    "#LPass签到 完整日志 —— 返回原来的完整任务日志\n"
    "#LPass开启全量签到 [HH:MM] —— 为本人开启每日全量签到（默认 08:45）\n"
    "#LPass状态 / #LPass解绑\n"
    f"Cookie 至少包含 lip_openid 与 lip_token；与 {command_prefix()}登录的 blablalink 账号互不影响。"
)


def _looks_like_cookie(text: str) -> bool:
    return "lip_openid" in text or "lip_token" in text or text.count("=") >= 2


def _split_credentials(text: str) -> Optional[tuple[str, str]]:
    parts = [p for p in re.split(r"[\s,，|]+", text.strip()) if p]
    if len(parts) == 2 and "@" in parts[0]:
        return parts[0], parts[1]
    return None


async def _load_api(user_id: str, bot_id: str) -> tuple[Optional[LPassBind], Optional[LPassCookie]]:
    bind = await LPassBind.get_bind(user_id, bot_id)
    if bind is None:
        return None, None
    cookie = decrypt_cookie(bind.cookie_enc)
    if cookie is not None and not cookie.expire_at and bind.expire_at:
        cookie = replace(cookie, expire_at=int(bind.expire_at))
    return bind, cookie


@_register(sv_lpass, _triggers("#LPass绑定"))
async def lpass_bind(bot: Bot, ev: Event):
    """发送绑定链接。所有登录操作都在网页内完成（浏览器助手/页面内选择）。"""
    active = sessions.active(ev.user_id, ev.bot_id)
    if active is not None and active.mode == "lpass":
        session = active
    else:
        session = sessions.create(ev.user_id, ev.bot_id, ev.group_id, area_id=0, ttl=600)
        session.mode = "lpass"
        session.notify_ws = str(getattr(ev, "WS_BOT_ID", "") or "")
        session.notify_self = str(getattr(ev, "bot_self_id", "") or "")
    url = f"{get_base_url()}/nikke/lpass/{session.token}"
    pair = format_pair_code(getattr(session, "pair_code", ""))
    text = (
        "[BlablaBot·账号绑定]\n"
        "区服：LI PASS 奖励中心\n"
        "请在10分钟内打开下方链接，登录账号或导入Cookie。\n"
        f"{url}\n"
        + (f"{pair}\n" if pair else "")
        + "已安装 BlablaBot 浏览器助手并记住本 Bot 后，可直接复制下方短匹配码快速验证。\n"
        "仅绑定本人 LIP 账号，不自动换号。\n"
        "登录后加密保存Cookie，请勿在聊天中发送密码。\n"
        "链接与短匹配码仅供本人使用，请勿转发；请不要使用其他人的链接。\n"
        "如有拼图验证，按页面提示完成。\n"
        + _LPASS_LOGIN_GUIDE
    )
    await _reply(bot, ev, text, at_sender=True)


@_register(sv_lpass, _triggers("#LPass重新绑定"))
async def lpass_rebind(bot: Bot, ev: Event):
    """已绑定用户更新登录态：只更新本人同账号，失败保留原绑定。"""
    bind = await LPassBind.get_bind(ev.user_id, ev.bot_id)
    if bind is None:
        await _reply(bot, ev, "还没有绑定。请先发送 #LPass绑定。", at_sender=True)
        return
    active = sessions.active(ev.user_id, ev.bot_id)
    if active is not None and active.mode == "lpass":
        session = active
    else:
        session = sessions.create(ev.user_id, ev.bot_id, ev.group_id, area_id=0, ttl=600)
        session.mode = "lpass"
        session.notify_ws = str(getattr(ev, "WS_BOT_ID", "") or "")
        session.notify_self = str(getattr(ev, "bot_self_id", "") or "")
    session.replace_revision = str(bind.lip_openid or "")
    url = f"{get_base_url()}/nikke/lpass/{session.token}"
    pair = format_pair_code(getattr(session, "pair_code", ""))
    text = (
        "[BlablaBot·重新登录]\n"
        "区服：LI PASS 奖励中心\n"
        f"请在10分钟内打开链接，登录原 LIPASS 账号或导入其Cookie：\n{url}\n"
        + (f"{pair}\n" if pair else "")
        + "\n已安装 BlablaBot 浏览器助手并记住本 Bot 后，也可直接复制下方短匹配码一键更新。\n"
        "仅更新本人同账号的Cookie；失败保留原绑定。链接与短匹配码仅供本人使用，请勿转发。\n"
        "同号更新后将自动尝试延续已开启的全量签到，每日预算不会重置。\n\n"
        "登录方式指引（最推荐方式一：与本地浏览器共享登录态，更持久）\n\n"
        "【方式一：安装 BlablaBot 浏览器助手（推荐 · 自动提取免手动复制）】\n"
        "1. 打开上方登录链接，切到“浏览器助手（推荐）”，点击“下载 BlablaBot 浏览器助手”并按弹窗步骤安装（支持电脑版 Chrome / Edge）。\n"
        "2. 打开 https://pass.levelinfinite.com/rewards?lang=zh&points=%2Fpoints%2Fsign-in 登录自己的账号后，点击浏览器右上角助手图标。\n"
        "3. 助手会自动识别已打开的登录页（也可直接粘贴上方专属链接；记住本 Bot 后可仅贴上方短匹配码），核对目标后点确认即可一步完成绑定。\n\n"
        "【方式二：网页账号密码登录（免装扩展 · 手机端适用）】\n"
        "1. 直接打开上方登录链接，切到“账号密码”模式，无需安装任何浏览器扩展。\n"
        "2. 输入 LIP 账号邮箱与密码并按页面提示完成拼图/点选验证即可绑定；账号密码登录可能因官方风控或验证码无法登录成功，优先使用浏览器助手。\n\n"
        "【方式三：通用兜底 · Get cookies.txt Clean（已装过可直接用）】\n"
        "1. 安装 Get cookies.txt Clean：\n"
        "https://chromewebstore.google.com/detail/get-cookiestxt-clean/ahmnmhfbokciafffnknlekllgcnafnie\n"
        "2. 安装后打开 https://pass.levelinfinite.com/ 并登录自己的账号。\n"
        "3. 点击浏览器中的扩展，复制当前站点Cookie，或导出cookies.txt。\n"
        "4. 回到上方Bot登录链接，选择“粘贴 Cookie”，粘贴或选择导出的文件。\n\n"
        "安全提示：账号密码与 Cookie 请只在登录网页或浏览器助手中录入，不要发到群里。"
    )
    await _reply(bot, ev, text, at_sender=True)


def _valid_time(value: str) -> bool:
    return re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value) is not None


@_register(sv_lpass, _triggers("#LPass开启全量签到"))
async def lpass_full_sign(bot: Bot, ev: Event):
    """参考 #bla开启全量签到：为本人开启每日全量签到（默认 08:45，与 #bla 错峰）。"""
    await ensure_ready()
    argument = (ev.text or "").strip()
    parts = [p for p in argument.split() if p]
    option = parts[0] if parts else ""
    bind = await LPassBind.get_bind(ev.user_id, ev.bot_id)
    if bind is None:
        await _reply(bot, ev, "还没有绑定。发送 #LPass绑定 查看绑定方式。", at_sender=True)
        return
    if option in ("关闭", "关", "停止"):
        await LPassBind.set_auto(ev.user_id, ev.bot_id, enabled=False)
        await _reply(bot, ev, "已关闭你的 LPass 全量签到。", at_sender=True)
        return
    if option in ("状态", "查询"):
        days = max(0, (int(bind.expire_at or 0) - int(time.time())) // 86400) if bind.expire_at else 0
        await _reply(bot, ev, render_auto_status(
            enabled=bool(bind.auto_enabled),
            at=bind.auto_time or FULL_SIGN_TIME,
            last_day=bind.last_run_day or "",
            last_result=bind.last_result or "",
            expire_days=days), at_sender=True)
        return
    at = parts[0] if parts and _valid_time(parts[0]) else (
        parts[1] if len(parts) > 1 and _valid_time(parts[1]) else FULL_SIGN_TIME)
    if not _valid_time(str(at)):
        await _reply(bot, ev, "时间格式应为 HH:MM，例如 #LPass开启全量签到 08:45。", at_sender=True)
        return
    ok = await LPassBind.set_auto(
        ev.user_id, ev.bot_id, enabled=True, at=str(at),
        ws=str(getattr(ev, "WS_BOT_ID", "") or ""),
        self_id=str(getattr(ev, "bot_self_id", "") or ""))
    if not ok:
        await _reply(bot, ev, "开启失败，请稍后重试。", at_sender=True)
        return
    await bot.send(
        "[LPass] 已为你本人开启全量签到（签到、好友请求/分享、全部领取），不影响其他用户。\n"
        "[LPass] 签到任务已受理⏳ 正在排队或执行，完成后会返回结果，请勿重复发送。",
        at_sender=True)
    # 参考 #bla：开启后立即执行一次，并只回简要结果（不再发“开始执行日常”与长报告）
    try:
        bind, cookie = await _load_api(ev.user_id, ev.bot_id)
        if cookie is None:
            await bot.send("[LPass] 登录态已失效，请重新发送 #LPass绑定。", at_sender=True)
            return
        async with LPassAPI(cookie) as api:
            friend = None
            try:
                friend = await send_friend_requests(cookie, api, count=3,
                                                    headless=True, timeout_s=90)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"[Lpass] 全量签到好友步骤跳过 error_type={type(exc).__name__}")
            runner = DailyRunner(api)
            result = await runner.run(settle=False)
            await runner.refresh_tasks(result)
            if friend is not None and friend.share_link:
                result.friend_link = friend.share_link
            text = render_compact(result, friend) + f"\n⏰ 此后每天北京时间 {at} 开始自动签到，按账号依次执行。"
            await bot.send(text, at_sender=True)
            try:
                before = result.today_earned
                await runner.settle(result)
                if result.today_earned != before:
                    await bot.send(render_compact(result, friend)
                                   + f"\n⏰ 此后每天北京时间 {at} 开始自动签到，按账号依次执行。",
                                   at_sender=True)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"[Lpass] 全量签到结算复查失败 error_type={type(exc).__name__}")
    except LPassAuthError:
        await bot.send("[LPass] 登录态已失效，请重新发送 #LPass绑定。", at_sender=True)
    except Exception as exc:  # noqa: BLE001
        logger.error(f"[Lpass] 全量签到执行异常 error_type={type(exc).__name__}")
        await bot.send("[LPass] 本轮全量签到执行异常，请稍后重试。", at_sender=True)


@_register(sv_lpass, _triggers("#LPass解绑"))
async def lpass_unbind(bot: Bot, ev: Event):
    bind = await LPassBind.get_bind(ev.user_id, ev.bot_id)
    if bind is None:
        await _reply(bot, ev, "当前没有 LPass 绑定。", at_sender=True)
        return
    count = await LPassBind.delete_bind(ev.user_id, ev.bot_id)
    await _reply(bot, ev, "LPass 绑定已解除。" if count else "解绑未完成，请稍后重试。", at_sender=True)


@_register(sv_lpass, _triggers("#LPass状态"))
async def lpass_status(bot: Bot, ev: Event):
    bind, cookie = await _load_api(ev.user_id, ev.bot_id)
    if bind is None or cookie is None:
        await _reply(bot, ev, "还没有绑定。发送 #LPass绑定 查看绑定方式。", at_sender=True)
        return
    try:
        async with LPassAPI(cookie) as api:
            result = await DailyRunner(api, dry_run=True).build_status()
    except LPassAuthError:
        await _reply(bot, ev, "登录态已失效，请重新发送 #LPass绑定。", at_sender=True)
        return
    except LPassError as exc:
        await _reply(bot, ev, f"状态读取失败：{exc}", at_sender=True)
        return
    await _reply(
        bot, ev,
        render_status_detail(result, nickname=bind.nickname,
                             points_earned=result.points_earned,
                             masked=mask_openid(cookie.openid),
                             expire_days=cookie.days_left),
        at_sender=True)


@_register(sv_lpass, _triggers("#LPass签到"))
async def lpass_daily(bot: Bot, ev: Event):
    argument = (ev.text or "").strip()
    full = argument in ("完整日志", "完整", "full", "日志")
    if argument and not full:
        await _reply(bot, ev, "用法：#LPass签到 / #LPass签到 完整日志", at_sender=True)
        return
    async with _lock(ev.user_id, ev.bot_id):
        bind, cookie = await _load_api(ev.user_id, ev.bot_id)
        if bind is None or cookie is None:
            await _reply(bot, ev, "还没有绑定。发送 #LPass绑定 查看绑定方式。", at_sender=True)
            return
        if cookie.expired:
            await _reply(bot, ev, "登录态已过期，请重新发送 #LPass绑定。", at_sender=True)
            return
        try:
            async with LPassAPI(cookie) as api:
                friend = None
                try:
                    friend = await send_friend_requests(cookie, api, count=3,
                                                        headless=True, timeout_s=90)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        f"[Lpass] 好友自动化跳过 error_type={type(exc).__name__}")
                runner = DailyRunner(api)
                result = await runner.run(settle=False)
                await runner.refresh_tasks(result)
                if friend is not None:
                    if friend.share_link:
                        result.friend_link = friend.share_link
                    if friend.error:
                        result.notes.append(f"⚠ 好友/分享：{friend.summary()}")
                if full:
                    await _reply(bot, ev, render(result))
                else:
                    await bot.send(render_compact(result, friend), at_sender=True)
                before = result.today_earned
                try:
                    await runner.settle(result)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(f"[Lpass] 结算复查失败 error_type={type(exc).__name__}")
                if result.today_earned != before:
                    if full:
                        await _reply(bot, ev, render(result) + "\n\n（以上为结算后更新）",
                                     at_sender=True)
                    else:
                        await bot.send(render_compact(result, friend), at_sender=True)
        except LPassAuthError:
            await _reply(bot, ev, "登录态已失效，请重新发送 #LPass绑定。", at_sender=True)
            return
        except LPassError as exc:
            await _reply(bot, ev, f"签到执行中断：{exc}", at_sender=True)
            return
        except Exception as exc:  # noqa: BLE001
            logger.error(f"[Lpass] 签到执行异常 error_type={type(exc).__name__}")
            await _reply(bot, ev, "签到执行出现内部异常，未确认完成，请稍后重试。", at_sender=True)
            return
