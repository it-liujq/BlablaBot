"""LIP 登录态校验（Cookie 导入 / 浏览器助手）。

账号密码登录已移除：LIP 的验证码无法稳定加载，统一改用 BlablaBot 浏览器助手
或手动粘贴 pass.levelinfinite.com 的 lip_* Cookie 完成绑定。
"""
from __future__ import annotations

from typing import Optional

from .api import LPassAPI, LPassCookie, LPassError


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


__all__ = ["verify"]
