# 本会话修改记录

本文件记录本次会话中针对 BlablaBot（原 AliceUID）所做的全部修改：问题、原因、处理与验证。

## 1. 帮助命令崩溃 `KeyError: 'plugins.BlablaBot.BlablaBot'`

- **问题**：`#bla帮助` 执行时报 `KeyError: 'plugins.BlablaBot.BlablaBot'`。
- **原因**：`BlablaBot/nikke_community`、`BlablaBot/nikke_permissions` 缺少 `__init__.py`，被 Python 当作命名空间包；帮助在运行时延迟导入 `..nikke_community.runtime`，热重载后父包不在 `sys.modules`，命名空间路径重算触发 KeyError。
- **处理**：补齐两个 `__init__.py`；`nikke_help/draw.py` 中对 `configured_sign_time` 的导入加 try/except 兜底（默认 `08:33`）。
- **验证**：本地 `python -m unittest discover -s tests` 通过；新增守卫测试检查每个含 .py 的目录都有 `__init__.py`。

## 2. 插件整体导入失败导致大量命令消失

- **问题**：部署后 `#bla帮助` 之外的多数命令消失，SV 服务配置少了一大片。
- **原因**：合并上游时品牌替换脚本把 `AliceUIDConfig` 误改成 `BlablaBotConfig`，`nikke_character/commands.py` 导入失败，`__init__.py` 顺序导入在第 60 行中断，后续所有模块未注册。
- **处理**：改回 `AliceUIDConfig`；`nikke_config/config.py` 增加 `BlablaBotConfig = AliceUIDConfig` 别名兼容；新增守卫测试禁止其他文件出现 `BlablaBotConfig`。
- **验证**：`ruff` F821 全包通过；`unittest` 31 项通过。

## 3. `#LPass解绑` 装饰器被拼成 `a@b`

- **问题**：`TypeError: unsupported operand type(s) for @: 'function' and 'function'`，LPass 及之后模块未注册。
- **原因**：补丁脚本把两行装饰器合并成一行，Python 解析成矩阵乘法。
- **处理**：恢复单行装饰器；`__init__.py` 中 LPass 导入块单独 try/except，避免一个模块失败连带全部命令。
- **验证**：新增守卫测试扫描 AST，装饰器中不允许出现 BinOp；桩环境完整导入 LPass 各模块成功。

## 4. LPass 日常金币统计与好友请求显示错误

- **问题**：报告金币增量与流水不符；好友请求已 3/3 却显示 0/3。
- **原因**：金币用余额差计算；报告用的是动作前的任务快照（好友请求在浏览器里完成）。
- **处理**：金币改用记录页流水；动作后调用 `refresh_tasks()` 再渲染；结算只等本轮新完成项，无新完成项立即返回。
- **验证**：实跑账号，报告显示 `金币:+500（今日流水 6 条）`、好友请求 3/3。

## 5. `#LPass日常` 连发两条相同结果

- **问题**：一次命令收到两条完整报告。
- **原因**：上一版补丁残留了第二段结算逻辑。
- **处理**：删除重复结算块，只保留一处结算与一次补充消息。

## 6. 好友请求点不到「+」

- **问题**：`#LPass日常` 好友请求长期 0/3，日志显示点击 0 次。
- **原因**：抽屉内容在 `pass.levelinfinite.com/friend` 子 frame 内；真正按钮是名字右侧 `span.anticon`，名字块内的空 div 只是占位；旧代码按坐标点击主文档。
- **处理**：在 `/friend` frame 内枚举行，按「名字 → 同级 anticon」取坐标后 `mouse.click`；抽屉可用性以能否枚举出加号为准。
- **验证**：实测点击 3 次，站点返回 `lip_batch_create_invitation ret:0`，任务 0/3 → 3/3。

## 7. 分享交友链接任务无法完成

- **问题**：`[每日]分享交友链接到社交媒体1次` 一直 0/1。
- **原因**：复制按钮坐标算错（超出视口）；链接兜底正则匹配到了字体文件。
- **处理**：点邀请文案同级的 `span.anticon` 复制图标，链接直接从文案 `[https://...searchUser&searchUserName=xx]` 提取，再用无痕窗口打开；`render_compact` 始终输出交友邀请链接。
- **验证**：点击复制后任务 0/1 → 1/1。

## 8. 全量签到与命令精简（参考 #bla）

- **需求**：新增 `#LPass开启全量签到`、`#LPass签到` 别名、签到完成通知、群内按账号依次执行、迁移 08:30 用户、删除 `#LPass日常`/`#LPass自动任务`、大小写不敏感。
- **处理**：
  - `#LPass开启全量签到 [HH:MM]`（默认 08:45，与 #bla 08:33 错峰，开启后立即执行一次，支持 关闭/状态）；
  - `#LPass签到` 为唯一日常入口，默认简要结果，`完整日志` 输出原完整报告；
  - 群内按账号串行执行，完成后发 `✅ [BlablaBot] LIPASS今日自动签到已完成！` 汇总；
  - 启动时把 `auto_enabled=1 且 auto_time='08:30'` 的绑定迁移到 08:45；
  - 每个命令逐个注册 原样/小写/大写 三种触发器。
- **验证**：31 项单元测试通过；帮助页与维护文档同步更新。

## 9. 帮助图仍显示已删除命令

- **原因**：帮助图片有 30 天磁盘缓存，`CACHE_VERSION` 未变。
- **处理**：提升 `CACHE_VERSION`，并删除重复的 `#LPass开启全量签到` 帮助条目。

## 10. 账号密码登录：验证码与网关超时

- **问题**：登录接口被 Cloudflare 100 秒网关超时打断返回 524 HTML；验证码无法在页面完成；出现「验证码截图失败」「点提交无反应」。
- **处理**：
  - 登录改为「立即返回 + 轮询状态」，避免网关超时；
  - 新增 `LoginFlow` / `BrowserLoginFlow`：后台真实 Chromium 打开 LIP 页面，页面内嵌远程视图（截图 + 输入转发）；
  - 只截取登录弹窗区域（含 LEVEL INFINITE logo），2x DPI + JPEG 85，1:1 显示；
  - 去掉外层标题栏/边框/多余按钮，仅保留登录框自带关闭；
  - Ctrl+V 通过 paste 事件转发剪贴板文本，Ctrl+A/C/X 转发按键；
  - 每秒轮询，检测到 `lip_*` Cookie 立即判定成功、隐藏窗口并保存绑定；
  - `/screen` 截图异常改为 503 + 日志；补回 `fastapi.Response` 导入修复 500。
- **验证**：本地演示登录后抓到 Cookie（openid `1148****9457`，剩余 29 天），用该 Cookie 调用 LPass 接口成功：`points=15689`、`tasks=18`。

## 11. 反向代理方案（已废弃）

- **尝试**：把 `pass.levelinfinite.com` 反代到同域，用 iframe 直接登录。
- **结论**：LIP 为 wujie 微前端 + 多子域 + Service Worker，子应用 iframe 使用根路径、SW scope 限制、多个外部接口 CORS，代理无法完整还原；相关提交与代码已删除。

## 12. 合并上游 1.1.37 → 1.2.07

- **内容**：Dildoro 赛季/区服识别、风控策略与刷新速度、妮姬公开/隐藏隐私命令（`nikke_privacy`）、阵容查询临时解锁、信息卡重发修复、帮助图样式、日志与用户服务调整。
- **处理**：新增文件整包复制并做品牌替换；冲突文件（`nikke_help/cache.py`、`nikke_help/draw.py`、`nikke_login/commands.py`、`version.py`、`README.md`）取上游内容后重新套用 `#bla` 前缀与 BlablaBot 品牌；修正上游新代码里被误替换的 `BlablaBotConfig`（`nikke_help/cache.py`、`nikke_login/commands.py`、`nikke_user/pacing.py`）。
- **验证**：`compileall` 全包通过；`ruff` F821 全包通过；31 项单元测试通过；确认 `#LPass*` 五个命令、`#bla` 前缀、`nikke_privacy` 注册均存在；触发器重复检查 0 冲突。

## 验证方式汇总

```bash
python -m compileall -q BlablaBot
python -m ruff check BlablaBot --select F821,F822,F823,E9
python -m unittest discover -s tests
```

## 遗留与注意

- `#LPass` 绑定链接有效期 10 分钟，过期需重新发送命令。
- 帮助图片缓存 30 天，改动帮助内容后需提升 `CACHE_VERSION`。
- 真实腾讯验证码需在远程视图中人工完成，无法离线自动化。
## 13. 合并上游 1.2.08 → 1.2.14（2026-11-16）

- **问题/需求**：继续同步 dddada123/AliceUID 最新代码，并保持 `#bla` / `#LPass` 全部命令可用。
- **上游内容**：
  - 1.2.08 优化各类卡片美术效果；
  - 1.2.09 修复 nk 卡片生成延迟、优化美术；
  - 1.2.10/1.2.11 资源查询卡片 CSS、会战出刀卡片优化；
  - 1.2.12 资源查询接口速度与卡片排版；
  - 1.2.13 增加四档可选风控策略、优化信息返回速度；
  - 1.2.14 移除极速档位确保稳定性。
  - 新增 `nikke_resource/display.py`、`identity_card.py`、`nikke_roster/finish.py`、`nikke_union/progression.py` 及多个模板（avatar_glass、commander_header、squad_badges）。
- **处理**：
  - 新增文件整包复制并做品牌替换（AliceUID→BlablaBot）；
  - 冲突文件：`config_default.py` 保留本项目自定义键（LPass、签到通知黑白名单）并合并上游键；`nikke_user/pacing.py`、`templates/roster.html`、`templates/status.html`、`README.md` 取上游后重套品牌/`#bla`；
  - 去重合并产生的重复配置键，补回被误删的 `AliceUID_AutoCDKEnabled`；
  - 修正上游代码中被品牌替换误伤的 `BlablaBotConfig` → `AliceUIDConfig`（`nikke_user/pacing.py`）。
- **验证**：
  - `compileall` 全包通过；
  - `ruff F821/F822/F823/E9` 全包通过；
  - 31 项单元测试通过；
  - 配置键对比：上游 51 个键全部存在，本项目额外保留 3 个 LPass/签到通知键；
  - 触发器 77 个、无重名；`#LPass绑定/签到/开启全量签到/状态/解绑` 与 `#bla` 前缀均在。
## 14. 合并上游 1.2.15 → 1.3.04（2026-11-24）

- **上游内容**：
  - 1.2.15 卡片美术优化、兑换码提示调整；1.2.16 角色练度左侧大立绘比例可调；
  - 1.2.17/1.2.18 卡片风格统一与信息卡显示优化；
  - 1.2.19 新增默认「爱丽丝风格」通知，可后台切回说明文风格；
  - 1.2.20 卡片显示优化、补全爱丽丝风格文案；
  - 1.2.21 转发失效 BUG 修复；1.2.22 卡片显示修复；
  - 1.2.23 别名系统优化并预置妮姬别名（新增 `AliceUID_nk_alias.md`）；
  - 1.3.0/1.3.01 nk 卡片只显示主力妮姬、新增 nk 图鉴（显示全部妮姬解锁状态）及报错修复；
  - 1.3.02 收菜提醒物资卡片渲染与其它 BUG 修复；
  - 1.3.03 宽版角色卡半透蒙版问题；1.3.04 nk 信息卡样式优化。
- **新增文件**：`nikke_message/persona.py`、`nikke_character/AliceUID_nk_alias.md`、多套 v2 模板/样式（aliases/character_compact/character_wide/help/profile/solo/status/union、alice_v2_tokens、profile_classic 等），以及 assets 两张 NIKKE 背景图。
- **处理**：
  - 新文件整包复制并做品牌替换；二进制图片原样复制；
  - `config_default.py` 冲突采用「双方键合并」：保留本项目 `AliceUID_AutoCDKEnabled`，同时加入上游新增 `AliceUID_SignNoticeForward`，并做全量去重；
  - `nikke_login/commands.py`、`nikke_message/__init__.py`、`nikke_message/images.py`、`templates/solo.html`、`version.py`、`README.md` 冲突取上游内容后重新套用 BlablaBot 品牌与 `#bla` 前缀；
  - 全局修正新代码中被品牌替换误伤的 `BlablaBotConfig` → `AliceUIDConfig`（`nikke_render/theme.py`、`nikke_message/images.py`、`nikke_message/persona.py`、`nikke_message/__init__.py` 等）。
- **验证**：
  - `compileall` 全包通过；`ruff F821/F822/F823/E9` 全包通过；
  - 31 项单元测试通过；
  - 配置键：上游 51 个全部存在，本项目额外保留 LPass/签到通知等键，无重复；
  - 触发器无重名；`#bla` 前缀与 `#LPass绑定/签到/开启全量签到/状态/解绑` 均在。
## 15. LPass 群签到通知与回复样式对齐 #bla（2026-11-24）

- **问题**：
  1. `#LPass开启全量签到` 的群统计过于简单，只列「名字（未确认签到成功）」，没有 @、失败原因、连续失败天数、未开启人数，与 `#bla自动签到` 不一致；
  2. LPass 所有回复默认走合并转发，不符合「除绑定外直接 @ 人」的要求。
- **处理**：
  - `LPassBind` 新增 `fail_streak` 字段（自动 ALTER 老表）；`mark_ran(success=...)` 成功清零、失败 +1；
  - `scheduler.run_group` 改为按账号执行并收集：成功/失败原因（登录态过期、执行异常、未确认签到成功）、连续失败天数、未开启全量签到人数；
  - `group_message` 输出对齐 #bla：
    ```
    ⚠️ [BlablaBot] LIPASS自动签到处理结束。
    📝 本群共签到成功X人，共签到失败Y人，Z人尚未开启全量签到。
    统计范围：本群已绑定 LPass 的账号。

    异常详情（1/1）：
    昵称 （QQ：xxx）
    原因：登录态已过期，请发送 #LPass绑定 重新绑定；共尝试1轮。
    处理：连续失败1/3天，全量签到保持开启，下个周期继续。
    COOKIE 可能已过期，请发送 #LPass绑定；如为网络或服务异常，请稍后检查。
    ```
  - 发送时对失败用户追加 `@QQ` 提及（MessageSegment.at）；
  - `_reply` 改为所有 LPass 回复直接 `bot.send(text, at_sender=True)`，不再合并转发。
- **验证**：`compileall` / `ruff F,E9` 通过；31 项单元测试通过。
## 16. 合并上游 1.3.05 → 1.4.02，并还原历史通知文案（2026-11-26）

- **上游内容**：
  - 1.3.05~1.3.09 新增角色攻略查询、攻略匹配/性能/并发与超时优化、昼夜/交替主题策略；
  - 1.4.0 重构 README 与开发文档、统一版本号；
  - 1.4.01 多项内部优化；
  - 1.4.02 修复 nk「我的状态」信息读取错误。
  - 新增 `nikke_guide/` 整模块（commands/draw/matcher/registry/scheduler/service/source/store）、`nikke_calendar/assets.py`、`nikke_calendar/draw.py`、`nikke_commands/selection.py`、`nikke_logs/ops.py` 及攻略/日历模板。
- **合并处理**：
  - 新文件整包复制并品牌替换；图片等二进制原样复制；
  - 冲突文件：`nikke_help/draw.py` 取上游新版帮助结构，并重新补回「LI PASS 奖励中心」分节；`nikke_logs/store.py`、`version.py`、`CHANGELOG.md`、`DEVELOPMENT.md`、`README.md` 取上游后重套品牌；
  - 全局修正 `BlablaBotConfig` → `AliceUIDConfig`；配置键去重并核对上游键全部存在。
- **通知风格还原**：
  - 用户要求去掉「兔子先生」相关描述，恢复历史消息提醒；
  - `AliceUID_NoticeStyle` 默认改为「默认说明文」且仅保留该选项；
  - `persona.py` 的 `normalize_notice_style()` / `get_notice_style()` 固定返回「默认说明文」，`is_alice_style()` 固定返回 False（旧配置保存的「爱丽丝/兔子先生」值会自动回退）；
  - 全包将「兔子先生」统一替换为「指挥官」，不再出现该称呼。
- **验证**：
  - `compileall` 全包通过；`ruff F821/F822/F823/E9` 全包通过；
  - 31 项单元测试通过；
  - 配置键：上游全部存在，本项目 LPass/签到通知等额外键保留，无重复；
  - 帮助页重新包含 LPass 分节；`#bla` 与 `#LPass*` 命令保持。
## 17. 帮助图 LI PASS 奖励中心改为两行展示（2026-11-26）

- **问题**：`#bla帮助` 图片里「LI PASS 奖励中心」5 条命令竖排 5 行，占用过高。
- **处理**：
  - `nikke_help/draw.py` 中 LPass 分节设置 `columns=3, full_width=True`；
  - `section_bands` 支持按分节 `columns` 生成行（5 条 → 3+2 两行），并向模板传递 `cols`；
  - `templates/help.html` 增加 `cols-{{ section.cols }}` 类，`help_v2.css` 增加 `.section.cols-3 .item-row` 三列网格；
  - `CACHE_VERSION` 提升为 `1.4.02:lpass-2rows`，强制重建 30 天帮助图缓存；
  - 顺带移除 `nikke_help/cache.py` 未使用的 `random` 导入。
- **验证**：`compileall` / `ruff F,E9` 通过；31 项单元测试通过（帮助图实际渲染需部署环境 jinja2）。
## 18. 合并上游 1.4.03 → 1.4.15（2026-12-01）

- **上游内容**：
  - 1.4.03 紧凑版资源查询 + 卡片美术迭代；
  - 1.4.04 图库迁移外置仓库、用户自定义上传图片、亮色主题登录界面；
  - 1.4.05 修复下载器拉取失败；1.4.06 修复卡片渲染模糊；
  - 1.4.07 BUG 修复；1.4.08/1.4.09 新增并美化 nk 自检卡片；
  - 1.4.10 资源查询智能面部识别；1.4.11 特殊立绘；1.4.12 官方公告功能、SP 立绘修复、帮助卡片优化；
  - 1.4.13 修复 SP 立绘变高、公告默认转发/视频截图/换行；1.4.14 修复立绘发糊；1.4.15 公告系统优化。
  - 新增 `nikke_news/` 公告模块、`nikke_render/wallpaper_focus.py`、`nikke_resource/pic_sync.py`、`special_art.py`、`nikke_logs/draw.py`、`self_check` 模板及人脸识别模型/图库清单。
- **合并处理**：
  - 跳过上游 `_备份_*`、`assets/css_backup*`、`assets/doc_backup*` 等备份产物，避免把备份目录带进插件；
  - 新增文件整包复制并品牌替换；二进制（onnx/图片/字体）原样复制；
  - `config_default.py` 取上游新版键并去重，保留本项目 LPass/签到通知等自定义键；
  - `version.py` 更新为 1.4.15；修正 `BlablaBotConfig` → `AliceUIDConfig`；
  - 帮助系统采用上游新版卡片布局，同时保留本项目「LI PASS 奖励中心」分节与两行三列展示（`columns=3` + `cols-3` CSS），`CACHE_VERSION` 提升为 `1.4.15:lpass-2rows`；
  - 通知风格继续固定「默认说明文」，全包无「兔子先生」。
- **验证**：`compileall` 通过；`ruff F821/F822/F823/E9` 通过；31 项单元测试通过；触发器 99 个无重名；5 个 LPass 入口与 `#bla` 前缀保留。
## 19. 合并上游 1.4.16 → 1.5.0：接入 AliceUID 登录专用浏览器插件，删除 LPass 截图登录（2026-12-15）

- **上游内容**：
  - 1.4.16 细化 nk 公告匹配；1.4.17 优化账密登录体验；1.4.18 修复邮箱登录验证码；
  - 1.4.19/1.4.20 个人突袭查论文案优化；1.4.21 新增 AliceUID 登录专用浏览器插件（MV3 Cookie 助手）；
  - 1.4.22 优化浏览器插件体验（8 位短匹配码、自动识别登录页、CORS 白名单接口）；
  - 1.5.0 文档维护、大版本更新与细节优化。
  - 新增 `assets/cookie_helper/*` + `assets/blabot-cookie-helper.zip`；`nikke_browser/runtime.py` 统一 Playwright 启动/安装管理器；登录路由新增 `/nikke/api/ext/session`、`/nikke/api/ext/cookie` 与扩展 CORS。
- **LPass 适配浏览器插件**：
  - `nikke_login/routes.py` 的 `/nikke/api/ext/session`、`/nikke/api/ext/cookie`、`/nikke/api/status` 对 `session.mode == "lpass"` 转交 LPass：返回 LIPass 区服、短匹配码 `pair_code`、状态、TTL，接收 `lip_*` Cookie 走 `verify + LPassBind.save_bind`；
  - `nikke_lpass/routes.py` 重写绑定页为三入口：**浏览器助手（推荐）** / 粘贴 Cookie / 账号密码；显示 `{{PAIR_CODE}}` 与 `/nikke/cookie-helper/download` 下载；新增 `lpass_status_data`、`lpass_cookie_submit`、`lpass_ext_session_data`、`lpass_ext_cookie_submit`；
  - 扩展 `assets/cookie_helper/popup.js`：`LOGIN_URL_RE` 同时接受 `/nikke/i/...` 与 `/nikke/lpass/...`；新增 `LPASS_WHITELIST_KEYS`（`lip_openid/lip_token/lip_uid/lip_channelid/lip_adult_status/lip_user_name/lip_region/lip_email/lip_expire_time`）与 `readWhitelistedLpassCookies()`（读 `*.levelinfinite.com` Cookie，拼 `k=v;`）；`state.service` 区分来源；`manifest.json` 增加 `https://*.levelinfinite.com/*` host 权限、版本 1.1.0；重新打包 zip；
  - `#LPass绑定` 消息增加短匹配码与浏览器助手安装步骤；`nikke_help/draw.py` 更新 LPass 帮助描述；`auth.login_with_password` 改走共享 `nikke_browser.runtime.playwright` 管理器（单次启动单次关闭）。
- **删除截图登录方式**：
  - 删除 `nikke_lpass/auth.py` 的 `LoginFlow`、`BrowserLoginFlow`、截图/远程输入/验证码桥接等全部代码（只保留 verify / cookie 解析 / login_with_password）；
  - 删除 `nikke_lpass/routes.py` 的 `/screen`、`/input`、`/captcha`、`/email-code`、remote HTML/JS、`_FLOWS`、`_RESULTS` 旧状态机及 `Response` 依赖；
  - 页面不再有 remote 图片、剪贴板转发、键盘/滚轮/拖拽逻辑。
- **无头浏览器 CPU 占满排查**：
  - 原因 1：旧 `BrowserLoginFlow.start()` 每个 token 自起 `async_playwright().start()` + Chromium，存在 `_FLOWS[token]`/`session.login_flow`，无统一回收；`sessions.create()` 删除旧 owner session 时只 `session.cancel()`，没调用 flow.close()，导致老 Chromium/Driver 一直驻留；频繁 `#LPass绑定` 可叠多个进程。
  - 原因 2：`_watch_browser_login` 的 deadline 900s > session ttl 600s，600s cleanup 后轮询仍继续到 900s；期间 `/screen` 每 900ms 截图刷新，浏览器渲染+截图循环持续吃 CPU。
  - 原因 3：`flow.start()` 若在 `remote` 前抛错/被取消，没有 watcher，全靠 GC 不会关浏览器。
  - 处理：整个截图登录链路已删除，LPass 主登录不再启动任何 Playwright；残留的 `login_with_password` 也改走 `nikke_browser.runtime` 的 `async with playwright(...)` + `browser.close()`，由共享 manager 管生命周期和自动安装。
- **验证**：`compileall` 通过；`ruff F821/F822/F823/E9` 通过；31 项单元测试通过；node --check 扩展 JS 通过；`LOGIN_URL_RE` 实测可匹配 `/nikke/lpass/<token>`；配置键全部存在无重复；版本 1.5.0。
## 20. LPass 重新绑定命令与登录提示文案整理（2026-12-15）

- **需求**：
  1. 新增 `#LPass重新绑定`，提示参考 #bla 重新登录的格式；
  2. `#LPass绑定` 不再提供 `#LPass绑定 Cookie内容` / 浏览器助手 / 邮箱密码 等参数式用法，一个命令发登录链接，全部在网页内完成；
  3. #bla 登录提示里 URL、短匹配码与「登录方式指引」文本节点无分隔粘在一起，需要换行/分隔。
- **处理**：
  - `nikke_lpass/commands.py` 新增 `@_register(sv_lpass, _triggers("#LPass重新绑定"))` 的 `lpass_rebind`：已有绑定才可用；创建/复用 lpass session，记录 `session.replace_revision = 原 lip_openid`；发送 `[BlablaBot·重新登录]` 提示（区服：LI PASS 奖励中心、10 分钟链接、短匹配码、只更新本人同账号、失败保留原绑定、每日预算不会重置、三种登录方式指引）；
  - `lpass_bind` 删除全部参数分支（Cookie 文本/邮箱密码），只保留一条 `[BlablaBot·账号绑定]` 链接消息；`HELP` 同步删除参数式说明并加入 `#LPass重新绑定`；帮助图 LPass 分节命令文案同步；
  - `lpass_cookie_submit` / `_complete_binding` 增加重新绑定同账号校验：`session.replace_revision` 存在且新 `cookie.openid` 不一致时失败且原绑定保留；
  - `nikke_login/commands.py::_send_login_link`：在各 MessageSegment.text 节点间补 `\n`（explanation、url、pair_code、二维码后、登录方式指引前后），避免「链接...登录方式指引 RKTAY-FNWU」粘连。
- **验证**：`compileall` / `ruff F821 F822 F823 E9` 通过；31 项单元测试通过；`#LPass重新绑定` 已注册且命令列表无残留参数式文案。
## 21. LPass 账号密码登录：参考 #bla 账密登录流程（2026-12-15）

- **参考**：上游 1.4.17 `优化账密登录体验`、1.4.18 `尝试修复邮箱登录刷不出验证问题` 的 #bla 账号密码登录做法。
- **改动**：
  - `nikke_lpass/auth.py::login_with_password` 重写：改用共享 `nikke_browser.runtime.playwright` 管理器；新增 `on_captcha` 回调、`timeout`（默认 600s）、阶段 `step()` 消息；提交后检测腾讯验证码，截取验证码区域 PNG 交回页面，不再依赖旧的整页截图登录。
  - 支持 `on_captcha` 返回的滑块 `dx`（调 `_human_drag`）或点选坐标列表；无回调时仍保留 `_analyze` 自动识别兜底；验证码轮次上限 8 次。
  - `nikke_lpass/routes.py`：`_finish_password_login` 内建立 `on_captcha`：写 `session.captcha_id/png/size/kind`、`status="captcha"`、`captcha_event.wait()`；新增 `CaptchaBody`、`POST /nikke/lpass/api/{token}/captcha`（校验 challenge_id、dx 0~500，`captcha_event.set()`）；`lpass_status_data` 对 `captcha` 返回 `captcha_png(base64)/captcha_width/captcha_id`；页面 `账号密码` 区新增验证码图片 + 滑块 + 提交按钮，轮询 `captcha` 状态展示并 POST `/captcha`。
- **验证**：`compileall` / `ruff F821 F822 F823 E9` / 31 项 unittest 通过。
## 22. #LPass绑定 提示语参照 #bla登录补全 + Cookie 助手 LIPASS 文案（2026-12-15）

- **问题 1**：`#LPass绑定` 文案之前被删得只剩一句链接，缺少 #bla登录 同款的完整「登录方式指引」。
- **处理**：新增 `_LPASS_LOGIN_GUIDE`，按 #bla登录格式完整列出三种方式（浏览器助手推荐 / 账号密码 / Get cookies.txt Clean），适配 pass.levelinfinite.com，并在方式二明确「账号密码登录可能因官方风控或验证码无法登录成功，优先使用浏览器助手」；`#LPass重新绑定` 同步加该提示。
- **问题 2**：Cookie 助手在 LPass 页面也显示「已检测到 Blablalink 登录态」「前往 Blablalink 官网」。
- **处理**：popup.js 新增 `serviceLabel()/serviceUrl()` 根据 `state.service` 动态显示 LIPASS 文案；`open-blabla` 按服务打开 pass.levelinfinite.com 奖励中心；popup.html 默认文案改通用（Blablalink / LEVEL INFINITE PASS）。重新打包 zip。
- **验证**：compileall / ruff / 31 unittest 通过；node --check popup.js 通过。
## 23. Cookie 助手改名 blabot-cookie-helper，并同时检测两种登录态（2026-12-15）

- 改名：`assets/aliceuid-cookie-helper.zip` → `assets/blabot-cookie-helper.zip`，`COOKIE_HELPER_FILENAME` / `COOKIE_HELPER_RAW_URL` / 页面下载链接 / 文案全部同步（`BlablaBot 浏览器助手` / `BlablaBot Cookie 助手`）；zip 由 `assets/cookie_helper` 重新打包。
- 扩展 popup：登录态检测区改为两行独立状态——`Blablalink 登录态` 与 `LEVEL INFINITE PASS 登录态` 同时检测、各自显示「已检测到 N 项白名单字段 / 未检测到」；新增快速链接按钮「前往 Blablalink 官网 ↗」「前往 LEVEL INFINITE PASS ↗」，`refreshCookieState` 同时调用 `readWhitelistedBlablaCookies()` 与 `readWhitelistedLpassCookies()`。
- 验证：node --check popup.js、compileall、ruff、31 unittest 通过。
## 24. #LPass绑定 标题改为 [LI PASS·账号绑定]（2026-12-15）

- 按用户要求：`#LPass绑定` 提示语中 `[BlablaBot·账号绑定]` + `区服：LI PASS 奖励中心` 两行改为单行 `[LI PASS·账号绑定]`；其余提示内容不变。
- 另：本地可见窗口 Playwright 已验证 LPass 页面可到达「密码登录」输入框（email_inputs=1, password_inputs=1, submit_box valid）；等待用户手动输入账号密码与验证码后抓取 Cookie。
- 按要求本轮不提交 git。
- **2026-12-15 验证结果**：本地可见 Playwright 窗口由用户手动输入 LIP 账号密码并完成验证码后，自动抓到 lip_* Cookie（openid 1148****9457，剩余 29 天，token len 40），`verify` 成功：nickname=qingge，points=31989。LPass 账号密码登录本地端到端验证通过。
## 25. LPass 代码审计与 Playwright 生命周期复核（2026-12-15，未提交）

- 发现并修复：`lpass_login_submit` 只在 status=="logging_in" 时阻止重入；进入 `captcha` 状态后再次点「登录并绑定」会再建 task 再起一个浏览器（旧 task 仍在等 captcha_event，最多 300s）→ 可能多个 Playwright 浏览器并存。改为 `if session.status in ("logging_in","captcha"): return 当前 status`。
- Playwright 生命周期审计：`lpass/auth.py::login_with_password` 为 `async with browser_playwright(...)` + `try/finally: await browser.close()`；`nikke_lpass/ui.py::send_friend_requests/open_link_anonymous` 均有 finally close；`nikke_login/browser.py::login` 有 finally ctx.close()+browser.close()；`nikke_browser/runtime.py` 的 prepare/probe 内 browser.close()；无其他 async_playwright call。本地可见窗口登录完成后已查无残留 Chrome for Testing/headless 进程。
- 另：`login_with_password` 的 `on_captcha` 回调路径尚未实际手动走通（用户手动完成的是站点自带的验证码界面，不是 /captcha route）；需后续测试。
## 26. 签到加速 1-4 项修改（2026-12-15，未提交）

- **#LPass settle 长等待拆除**：`DailyRunner.settle(result, *, attempts=3, interval=10)`（原 10×30s→3×10s 上限）；`run_group` 中调 `_execute(..., settle=False)`，全群账号结束后 `_settle_group()` 以 Semaphore(2) 并发做短复检。
- **#LPass 群内并发**：`run_group` 改用 `asyncio.gather` 全部 members，`LPASS_GROUP_CONCURRENCY = 2`；`_execute` 增加 `settle` 参数并返回 `DailyResult`，`logger.info('LPass execute done ... elapsed_ms')` 阶段计时；`_settle_group` 2 并发。
- **#bla 去全局串行**：`Policy.concurrency`（1~5）+ `CommunityService._serial` 从 `asyncio.Lock` 改 `asyncio.Semaphore(concurrency)`；`CommunityScheduler.tick` 按 `policy.concurrency` 分组成批 `asyncio.gather(_run_row)`，notify 加锁；`community.store` 新增 `account_pacing(account,next_at)` 表（CREATE IF NOT EXISTS），`reserve` 改按账号读写下一次的 `next_at`，`finish_request` 不再写全局 switch barrier（无全局 pacing 读取）；`community.integration.setup` 增加 `concurrency` 参数，`runtime.setup_community` 读 `AliceUID_CommunityConcurrency`（default 2, 1~5），config_default 新增该项。
- **验证**：compileall / ruff F821 F822 F823 E9 / 31 unittest 通过；临时 store 测试：a1 send → a2 wait → b1 send（账号间互不阻塞）。
- **未做/后续**：`#bla` 浏览/点赞循环的提前 break、LPass ui 的 wait_for_selector 替换、share_link 浏览器复用未动。
## 27. 去除 LPass 账号密码登录（2026-12-15，未提交）

- 原因：实登验证发现 LPass 页面进入账号密码登录后验证码无法加载，页面只显示空白截屏和滑块；按用户要求去除该登录方式。
- 改动：
  - `nikke_lpass/routes.py`：删除「账号密码」tab、panel-password、captcha-image/滑块 UI 及 JS；删除 `LoginBody`/`CaptchaBody`、`_finish_password_login`、`POST /nikke/lpass/api/{token}/login`、`POST /nikke/lpass/api/{token}/captcha`、status 的 captcha 分支；清理 imports（asyncio/base64/secrets）与 `login_with_password` 引用；页面仅保留「浏览器助手（推荐）」与「粘贴 Cookie」两个入口。
  - `nikke_lpass/auth.py`：重写为仅 `verify()`（LPassAPI 校验）；删除 Playwright/login_with_password/验证码相关全部代码。
  - `nikke_lpass/commands.py`：删除 `login_with_password/LoginError` 导入；#LPass绑定 与 #LPass重新绑定 的登录指引删除「方式二：网页账号密码登录」，原方式三顺延为方式二；安全提示去掉「账号密码」。
  - `nikke_help/draw.py`：LPass 帮助节删除「#LPass绑定 邮箱 密码」等条目，保留 #LPass绑定（简洁描述）、#LPass签到、#LPass开启全量签到、#LPass重新绑定、#LPass状态/#LPass解绑 5 条。
- 验证：compileall / ruff F821 F822 F823 E9 / 31 unittest 通过；抽取 PAGE 的 <script> 经 node --check 通过。
## 28. 修复 #bla 社区签到「未执行2人」误报（2026-12-18，未提交）

- **现象**：新版并发后，群里经常收到「社区自动签到⚠️ 成功5 失败0 未执行2 未绑定1，异常详情：无名/TOG雾散 原因：本轮尚未确认签到成功」；但 #bla我的状态 显示本地凭据可用、自动签到开启正常。
- **根因**：第26节把 `CommunityService._serial` 改 Semaphore(2)+scheduler gather 后，`CommunityStore.acquire()` 仍保留旧的**全局租约**检查：
  `if db.execute("SELECT 1 FROM accounts WHERE lease_until>?", (now,)).fetchone(): return False`
  并发批次第一个账号取得 lease，同批第二个账号 acquire 直接返回 False → `_execute` 返回 `skipped` → service.run 当 cancelled → 通知计入「未执行」；两人一组必然有 1 人被跳过，看起来像随机两人失败（实际未执行，不是 Cookie 过期）。
- **修复**：`CommunityStore.acquire()` 改按账号自身 `row["lease_until"] > now` 才拒绝（per-account lease）；同一账号重复 acquire 仍为 False（临时测试：acquire a True / acquire b True / acquire a again False）。
- **验证**：`compileall`/`ruff`/31 unittest 通过。
## 29. 合并上游 1.5.01 → 1.5.03（2026-12-25）

- **上游内容**：
  - 1.5.01 新增仿官方 UI 风格卡片（`templates/nikke_official_v3.css`）+ 社区渲染图空行 BUG 修复；
  - 1.5.02 修复随机主题没包括新主题的问题；
  - 1.5.03 修复 nk 资源查询错误触发其它回复问题。
- **合并处理**：59 个文件覆盖合并（模板/渲染/状态/日历/角色等）；`nikke_help/cache.py` CACHE_VERSION 冲突保留为 `1.5.03:lpass-2rows`（同时保留 LPass 两行布局缓存键）；修复合并中 `nikke_logs/ops.py` 的 `BlablaBotConfig`→`AliceUIDConfig` 误替换；`config_default` 配置键无缺失无重复。
- **验证**：compileall / ruff F821 F822 F823 E9 / 31 unittest 通过；版本 1.5.03。
## 30. 合并上游 1.5.04 → 1.5.05（2026-12-29）

- **1.5.04 登录链路加固**：Playwright 自动桥接容器 HTTPS_PROXY/HTTP_PROXY/ALL_PROXY/no_proxy；Linux 启动参数 --disable-quic/--disable-blink-features=AutomationControlled/--disable-dev-shm-usage；按平台与浏览器版本动态生成 UA（隐藏 navigator.webdriver）；首页加载 3 次退避重试；登录框等待加速；存在 on_captcha 时直接交人工验证（不再盲拖触发风控升级）；visibilitychange/pageshow 心跳续接。
- **1.5.05**：账号密码登录错误码精准化（1600/2002/2001/2108/2123 等）+ 瞬态重试；登录成功自动打开项目 GitHub；私聊/普通回退文本相邻段自动补 \n\n；CDK 失败转发与登录态排查。
- **合并**：15 文件覆盖；冲突 `nikke_cdk/runtime.py`、`nikke_login/commands.py` 取上游新逻辑并恢复我们新增的换行分隔；`nikke_help/cache.py` 保留 `1.5.05:lpass-2rows`；`BlablaBotConfig`→`AliceUIDConfig` 修正。
- **验证**：compileall / ruff / 31 unittest 通过。
## 31. 修复 Cookie 助手 LIPASS 登录态检测 / LPass 4 条合并转发 / 社区签到人数（2026-12-29）

- **Cookie 助手 LIPASS 假在线**：此前只判断本地有 lip_openid/lip_token cookie 且 expirationDate 未过，服务端已失效仍显示“已检测到登录态”。新增服务端 `POST /nikke/api/ext/lpass/validate`（`parse_cookie`→`verify()` 真实调 LPoints 接口，返回 valid true/false/null 未知），并加入扩展 CORS 白名单；popup `refreshCookieState` 检测到 LIP cookie 后调用该接口：`valid:false` 显示「LEVEL INFINITE PASS 登录态已失效，请重新登录」并把 ready 置 false；同时 readWhitelistedLpassCookies 增加 `lip_expire_time` 过期判断；重新打包 blabot-cookie-helper.zip。
- **#LPass绑定 群回复改合并转发**：新增 `_send_lpass_login_link`：按 #bla 登录格式 4 条 MessageSegment 节点（说明 / 链接 / 短匹配码 / 登录方式指引）调用 send_with_forward(config_key='AliceUID_LoginForward')；`#LPass绑定` 与 `#LPass重新绑定` 均改用该函数；文本不再混在一条里。
- **#bla 社区签到人数/失败提示**：`notifications.summarize` 中 receipt confirmed 但 `state.paused` 或 `result.reason` 的人原被同时计入「成功」与「后续任务暂停」→ 改为只计「后续任务暂停」，不再计「成功」；`complete` 判断加入「后续任务暂停」→ 有后续暂停时显示 ⚠️ 而非 ✅；详情原因去掉“签到已成功；后续任务：”前缀，直接显示真实错误（如 社区业务异常（错误码1200022）/连接未建立，签到请求未发出）。
- **验证**：compileall/ruff/31 unittest/node --check 通过。
