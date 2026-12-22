# 盘迹 PanTrace

网盘资源聚合搜索。前端 Vue 3 + Vite，后端 FastAPI，数据来自套壳 API。

## 结构

```
backend/
  app/main.py         FastAPI 入口：/api/search /api/platforms /api/health
  app/config.py       配置（从 .env 读）
  app/analytics.py    访问埋点：事件表 + 看板聚合
  app/feedback.py     反馈/求资源：工单表、限流、去重、聚合
  app/group.py        群入口配置：二维码/群号/弹窗策略（app_config 表）
  app/resolver.py     点击时转存：链接映射、单飞、签名跳转（不认识具体网盘）
  app/check.py        链接存活检测：匿名接口探活、五态 + TTL、异步落表
  app/pan.py          网盘账号表 + 多账号轮换 + 失败转移 + 空间回收
  app/sdk/            网盘操作 SDK：夸克/UC/百度/迅雷/光鸭/移动139（见「网盘 SDK」）
  .env                apikey 等敏感配置，已被 gitignore
  requirements.txt
frontend/
  src/App.vue         搜索页、平台筛选、分页、反馈入口
  src/components/ResultCard.vue
  src/components/FeedbackDialog.vue   反馈弹层（纠错 / 求资源 / 报错）
  src/components/QqGroupDialog.vue    群入口弹层（进站 / 获取链接拦截）
  src/admin/          看板（Vue 应用，独立入口）
    App.vue           壳：口令门、区间切换、60s 自动刷新
    api.js            统一请求层（口令、401、错误处理）
    components/       Panel/StatGrid/BarList/Pager + 业务面板（搜不到的词、反馈、网盘账号、群入口、点击记录）
  admin.html          看板的 Vite 入口（与 index.html 一起构建）
  src/api.js          接口封装
  vite.config.js      dev 时 /api、/uploads 代理到 8000；build 双入口
start.bat             生产模式：构建前端 + 单端口 8000
start-dev.bat         开发模式：后端 8000 + 前端 5173
```

看板架构说明：

- `/admin` 页面是 Vue 构建产物（`dist/admin.html`），与主站共用一次 `npm run build`；构建产物入库，服务器 `git pull` 即生效，**不需要在服务器上装 Node**
- 后端优先返回 `dist/admin.html`；构建产物缺失时回退到单文件旧版 `backend/app/admin.legacy.html`（仅作回滚保留，不再维护）
- `/admin` 响应带 `Cache-Control: no-store`，改版后不会看到旧页面；assets 文件名带 hash，长期缓存不受影响

## 启动

生产（单端口，浏览器开 http://127.0.0.1:8000）：

```bat
start.bat
```

开发（前后端分离，热更新，浏览器开 http://127.0.0.1:5173）：

```bat
start-dev.bat
```

手动方式：

```bash
# 后端
cd backend
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000

# 前端
cd frontend
npm run dev
```

首次跑之前确认 `backend/.env` 里 `API_KEY` 已填。`IDR_SIGN` / `IDR_TIME` 默认不用填：`IDR_AUTO_SIGN=true` 会每次请求本地现算签名（不会过期）。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/search?q=关键词&platforms=quark,baidu&page=1&page_size=20` | 搜索。`src=tg\|plugin\|library` 选通道（`library` 只查本地索引，**不烧额度**），`refresh=1`（或 pansou 叫法 `force_refresh=true`）跳过响应缓存强制回源，**会真实消耗额度** |
| GET | `/api/platforms` | 平台列表（前端筛选用） |
| GET | `/api/health` | 健康检查 |
| GET | `/api/ticket` | 领匿名票据（前端进站静默调用，返回 `ticket` + `expiresIn`） |
| GET | `/go/{token}` | 点击跳转过渡页（不缓存、noindex）；解析完自动跳转 |
| POST | `/api/resolve` | token → 可用地址（我们的分享链接，失败则回退原链接），body `{"t":"..."}` |
| POST | `/api/track` | 前端行为上报（内部用，见下节） |
| POST | `/api/feedback` | 提交反馈 / 求资源 |
| POST | `/api/ingest/qq` | QQ 群消息入库（AstrBot 插件调，需 `X-Ingest-Token`，见下节） |
| GET | `/api/today?page=1&page_size=20&days=1` | 今日更新。**只返回 QQ 群采集的资源**（`origin=qq`），按入库时间倒序，链接同样换成 `/go/` 签名地址 |
| GET | `/api/group` | 群入口配置（进站/获取链接弹窗用，公开） |
| GET | `/api/admin/group` | 读群入口配置，需 `X-Admin-Token` |
| POST | `/api/admin/group` | 保存群入口配置（整包提交），需 `X-Admin-Token` |
| POST | `/api/admin/group/upload` | 上传二维码图片（裸字节流，≤2MB），需 `X-Admin-Token` |
| GET | `/api/admin/feedback?days=30&status=new` | 反馈列表，需 `X-Admin-Token` |
| POST | `/api/admin/feedback/{id}` | 标记反馈状态，body `{"status":"done"}` |
| GET | `/api/admin/stats?days=7` | 看板数据，需 `X-Admin-Token` |
| GET | `/api/admin/mirror` | 转存映射：成功/失败/命中数/占用体积 + 最近 30 条，需 `X-Admin-Token` |
| POST | `/api/admin/mirror/test` | 手工验一条链接的转存结果（验 cookie 用），需 `X-Admin-Token` |
| GET | `/api/admin/link-check?state=&limit=30` | 检测概况 + 最近记录，需 `X-Admin-Token` |
| POST | `/api/admin/link-check/test` | 手工检一条链接（验匿名接口是否可用、误判复位），需 `X-Admin-Token` |
| GET | `/admin` | 用户行为看板（Vue 构建产物，`no-store` 不缓存） |
| GET | `/docs` | FastAPI 自带接口文档 |

前端只拿到清洗后的字段（`platform` / `title` / `shareUrl` / `sharePwd` / `fileCount` / `sizeBytes`），**拿不到 apikey，也拿不到上游的 `highlightedTitle`**（那是远端 HTML，直接渲染就是 XSS 口子；高亮由前端自己按关键词标记，且先转义）。开了点击转存后，`shareUrl` 是 `/go/<签名token>` 而不是真实链接，`sharePwd` 恒为空。

取数走 `backend/app/search/`（pansou 的插件机制：每源独立响应窗口、`complete` 语义缓存、失败分类、合并去重）。`providers.py` 现在只负责上游协议（拼请求体 / 鉴权头 / 返回码归一化），**不发请求**。启用哪些源由 `ENABLED_SOURCES` 决定，空 = 全关，默认 `tg_searchers,haisou`。

**通道是三档，各跑各的，没有自动降级**：`src=tg`（只跑 TG 公开频道，零额度，默认）、`src=plugin`（只走 haisou 计费接口）、`src=library`（只查本地资源库索引，秒回、零额度）。**搜不到不会偷偷换源**——换源是用户自己的决定。响应里的 `tier` 告诉你这一轮走的是哪条路。

`library` 这一档不碰上游，也不做统一批量探活：库里的链接有没有失效，走的是搜索时那一次异步探活——`_export_search` 统一 `check.annotate()` 贴结论、`check.schedule()` 后台探，结论写回 `link_check` 与 `resources.check_state`，前端 6s / 16s 后补拉一屏把「可访问 / 已失效」角标刷出来。判坏的隐藏 6 小时（与 `check.py` 的 bad TTL 对齐），过期自动放出来重新检测——**永久隐藏会让误判永远没有自愈的机会**。

**同一条查询同时来多个请求时，只打一次上游**（`search/singleflight.py`，对应 pansou 的 `main_cache_lock.go`）。缓存未命中期间的并发请求里，第一个当 leader 真去取数，其余搭车拿同一份结果（响应带 `shared: true`、`tookMs: 0`）。触发条件是用户连点、首屏多个组件同时发、或者有人拿脚本刷同一个词——正是最容易把额度烧成倍数的地方。leader 失败时搭车的一起失败，不会各自重试（那会把一次失败放大成 N 倍计费）；follower 等超过 30 秒会自己降级跑一遍，不会被 leader 拖死。

`refresh=1`（或 pansou 叫法 `force_refresh=true`）绕过**两层**缓存（响应缓存 + 插件缓存）强制回源。两个细节别改坏：它不能被拼进缓存键（否则刷新和普通查询各留一份，用户刷完再搜还是旧的），它按 3 份限流配额计（30 次/分钟时最多刷 10 次，因为每一次都是真金白银）。

**前端结果头把这些字段摊开给用户看**（`frontend/src/App.vue`）：`cached` + `shared` 翻成「实时结果 / 缓存结果 / 并发合并」，`tier` 翻成「TG 免费通道 / 已切换备用源」；`shared=true` 时耗时显示「复用」而不是那个会让人误以为超快的 `0ms`。右侧「强制刷新」按钮是**唯一**会带 `refresh=1` 的入口——翻页、换平台、检测结论补拉一律走缓存。刷新走独立的 `refreshing` 状态、不进骨架屏：面板原地更新，撞到 429 也只出一条就地提示，不清空用户已经看到的 20 条结果。前端另记一条 `refresh` 埋点，用来区分「首搜」和「用户主动要更新」——后端的 `search` 事件只能看到 `cached=0`，分不出这两者。

### QQ 群采集（AstrBot + NapCat）

资源库的第三个入口：群主/管理员在群里发的分享，自动进库。和表格订阅、影子回填并列，写的是同一个 `library.db`。

链路是 **NapCat → AstrBot 插件 → `POST /api/ingest/qq` → `qq_intake.py` → `store.ingest()`**。插件只判「哪个群、谁发的、有没有网盘链接」，**链接解析只在后端存在一份**（`qq_intake.py` 复用 `search/clean.py` 的正则）。插件侧如果另写一套正则，两边迟早对不上，而且是那种"群里能认、表格导入认不出"的隐蔽偏差。

标题由 AI 定，正则只在 AI 不起作用时兜底。插件先把消息交给 AstrBot 已配置的大模型整理成 `{title, shareUrl, sharePwd}`，随消息一起 POST 上来（`messages[].items`）。但**服务器不信任模型**——

- `shareUrl` 必须能在原文里对出同一个 `platform:pwd_id`，否则整条丢弃（模型补全短链、记错分享 id 是常态，落库就是死链）；
- `sharePwd` 必须在原文里出现过，否则用正则解析的码（模型会照着"4 位码"的规律瞎猜）；
- 只有两态，不是"两边掺着来"：AI 有有效条目就**只入库 AI 交的那批**（AI 没覆盖到的链接直接丢弃，后端日志写明丢了几条）；AI 一条都没给对，才整条退回正则。**这是"标题来源统一"的代价——AI 漏一条，这条就不进库。**
- 单条消息送模型的上限是 **10000 字 / 100 个资源**。合集贴动辄几十个链接，早期 2000 字 / 10 个的上限会把后半段切掉；纯 AI 策略下被切掉的部分等于直接丢失，所以这档必须给够。

不带 `items` 的消息走纯正则，老版本插件不用升级。AI 失败/超时/没配模型全部静默降级。

```ini
# backend/.env
QQ_INGEST_ENABLED=true
QQ_INGEST_TOKEN=<随机串>
QQ_INGEST_MAX_BATCH=0      # 0 = 不限；插件侧另有 200 条内存保护
```

- 令牌**必须单独设**，不要复用 `ADMIN_TOKEN`：AstrBot 可能跑在另一台机器或别人的容器里，不该让它拿着能改后台配置的口令。留空会回退到 `ADMIN_TOKEN`，两个都空只允许本机。
- 采集进来的资源 `source_level = 1`（和自建 TG 频道同级），排序比上游爬取的靠前。`store.ingest()` 现在认调用方显式传的 `sourceLevel`，不传则维持原规则——已接入的通道行为不变。
- 解析器认「标题独占一行 + 链接一行 + 提取码一行」这类群聊排版，空行分段、元信息行不抢标题、一码只配一链。回归点见 `tests/test_qq_intake.py`（规则解析）和 `tests/test_qq_ai_merge.py`（AI 结果校验）。

### 今日更新（主站 `/ ?view=today`）

给访客看"今天群里发了什么"。**只列 QQ 群采集进来的资源**，混进上游回填就等于把它变成第二个搜索页——上游一天几千条，会把真正的群分享淹掉。

- 数据源：`resources.origin = 'qq'`，按 `first_seen_at` 倒序（不做相关性排序）。
- `origin` 是**入库入口**，只在第一次入库时定：一条资源先被群发、后被搜索爬到，仍然记 `qq`。和 `resource_hits.channel`（"通过哪条通道被搜到"）是两个口径，各存各的。
- 老库补列时历史行一律标 `upstream`——那时候确实只有影子回填一个入口，这是事实不是兜底；别试图用 `source_level=1` 反推，它既可能是 TG 频道也可能是 QQ 群。
- 公开接口，不带令牌，但**真实链接不外露**：出口复用 `_public_body`，换成 `/go/<token>`。
- 页面进站拉一次，之后每 60 秒静默刷新一次（标签页在后台时不刷）；顶部有手动刷新。
- 空态是真实的：没有 QQ 采集数据时页面就是空的，文案会说明"群里发了才会出现"。

### 采集上报频率

插件侧**攒批 1.5 秒**一次：群里连着发十条也只发一个请求，每批最多 50 条。上报失败重试一次，仍失败就丢弃——群里消息是流，攒着只会在网络恢复后灌进一批过期数据。

这个 1.5 秒是插件里的常量（`_delayed_flush(1.5)`），不是配置项。想改就改那一行；真要频繁调，再抽成配置。

插件在 `astrbot-plugin-pantrace/`，配置和排查步骤见该目录的 README。

### 启用 TG 通道（只在能直连 t.me 的机器上）

前置：`curl -I https://t.me/s/tgsearchers7` 能拿到响应头。连不上就别开——门会自己关，但首次搜索要白等一个请求窗口。

```bash
# 1) 服务器上确认能通（返回 HTTP 200/302 都算通，超时/连接失败就是不通）
curl -sI https://t.me/s/tgsearchers7 | head -1

# 2) 改 .env（幂等：没有这行就追加，有就覆盖）
cd /srv/pantrace/backend   # 换成你的部署路径
sed -i '/^ENABLED_SOURCES=/d' .env && echo 'ENABLED_SOURCES=tg_searchers,haisou' >> .env
sed -i '/^TG_CHANNELS=/d' .env && echo 'TG_CHANNELS=tgsearchers7' >> .env

# 3) 重启（systemd 启动时才会读 .env）
sudo systemctl restart pantrace
```

**频道列表不用再改 .env**：进 `/admin` →「TG 频道」直接增删，保存即热更，下一次搜索就用新频道。库里的值优先于 `TG_CHANNELS`；「恢复 .env 默认」会删掉覆盖，回到上面那份配置。两点容易踩：`ENABLED_SOURCES` 改的是**源开关**，仍需重启；频道留空表示**暂停 TG 采集**，是有效配置，不会偷偷回退到 `.env`。每个频道可以点「探测」，走线上同一套抓取与解析确认它还在，t.me 不通时会直接报网络错误。

验证顺序，别跳过第一步就去搜：

```bash
# a. 源加载了、门开了（reachable=true，checked_seconds_ago 有数字）
curl -s localhost:8000/api/health | python3 -m json.tool | grep -A6 tgGate

# b. 零成本验一轮：src=tg 只跑 TG，不碰 haisou，一分额度都不花
# 中文关键词必须让 curl 自己编码（-G --data-urlencode）：请求行里放原始 UTF-8 字节
# 会被 uvicorn/h11 直接拒掉，只回一句 "Invalid HTTP request received."
T=$(curl -s localhost:8000/api/ticket | python3 -c 'import sys,json;print(json.load(sys.stdin)["ticket"])')
curl -sG -H "x-ticket: $T" \
  --data-urlencode 'q=电影' \
  --data-urlencode 'src=tg' \
  --data-urlencode 'platforms=quark' \
  --data-urlencode 'page_size=3' \
  localhost:8000/api/search | head -c 600
```

`tier` 字段的含义：`tg` = 这一轮没花钱；`plugin` = TG 没给到能用的结果，兜底花了一份额度。如果 b 步返回空且 `tgGate.reachable=true`，是频道里真没这个词，不是通道坏了——换个更泛的词再试。

## 上游实测踩到的坑（改代码前先看）

这几个都不在文档里，是实际调出来的：

1. **不带浏览器 UA → 403**。请求必须带 `User-Agent`。
2. **`platforms: []` 空数组 → 参数错误**。没有平台筛选时必须整个字段省略。
3. **apikey 的位置跟着协议走**：控制台 MAPI 是放在请求体的 `params.apikey` 里（外层还套一层 `{path, method, params}`），早期直连套壳时才是 query string。别凭印象改。
4. **httpx 必须显式 `trust_env=False`**。本机环境变量里有 `HTTP_PROXY`，httpx 默认会挂上，于是"直连"实际走了代理、表现为读超时。插件层的客户端统一关了（`search/base.build_clients`），别去掉。
5. **平台 key 与文档示例不一致**。实测到的是 `quark` / `baidu` / `ali` / `xunlei` / `guangya` / `yidong`，阿里云盘是 `ali` 不是 `aliyun`。平台中文名一律以上游返回的 `platformName` 为准。插件里用的 `Link.type` 是 pansou 口径（`aliyun`），出口由 `search/adapter.py` 换回 `ali`，两套别混。
6. **上游对连续请求敏感**，同一 query 紧接第二次容易撞 `code 1003`（限流）。处理在插件层：`MAX_CONCURRENCY=5` + `1003 → 429` 退避重试，再加 5 分钟响应缓存挡住重复查询。**`MIN_INTERVAL=2s` 的全局串行排队已经删掉**（那是旧单通道时代的东西，会把多源并发重新串起来、每次搜索白等 2 秒）——别照着老笔记加回去。
7. **鉴权只认 `x-idr-sign`**。拆变量验证过：只带 `sid` 通，带 `sid`+`cf_clearance` 但去掉签名报 `1004`，完全不带 cookie 只有签名也通。所以后端不需要维护浏览器会话，也不需要存 `cf_clearance`。
8. **签名会过期**，过期返回 `code 1004`。这条必须报给用户看，不要当成网络错误含糊过去。

## 接口防刷

站点没有账号、不收个人信息、搜索即用。防刷靠两道闸门，都在后端（`guard.py`），**两道都要开，缺一不可**：

1. **匿名票据**：前端进站时静默调 `/api/ticket` 领一张，缓存在内存里复用，过期前自动续；搜索时通过 `X-Ticket` 头带上。票据是服务端按来源 IP 用 HMAC 签发的短期凭证（默认 5 分钟），内容只有「IP 摘要 + 时间戳 + 随机串」，**不含任何身份信息，也不写 cookie / localStorage**。票据绑定 IP，换个 IP 就失效。
2. **IP 滑动窗口限流**：默认单 IP 每分钟 30 次，领票和搜索共用一个计数池。用的是单调时钟 + 滑动窗口，比固定窗口更能挡边界突发。

几个关键点，改之前先读：

- **票据不是身份，是门槛**。它只挡得住不带票直接打接口的低级脚本；会复刻「先领票再搜索」流程的人照样能过。真正兜底的是限流。别把票据当成访问控制，也别因为它存在就给接口放宽限流。
- **限流顺序**：先限流、再验票。反了的话，脚本可以无限发无票请求而不占配额，限流形同虚设。
- **403 自动重试**：票据无效/缺失时 `/api/search` 回 `code 403`，前端收到后强制重领一次再重试；真人基本无感。限流 429 不重试——撞到了就是撞到了，如实提示。
- **领票接口也限流**：否则脚本可以无限领票把配额刷满 / 撑爆内存。字典膨胀有上限（4096 个 key），超了清掉过期项。
- **状态全在内存**，重启即清空；多进程部署时每进程各自计数，实际阈值 = 30 × 进程数，接受这个误差。要精确就上 Redis，但这站用不上。
- **密钥**：`TICKET_SECRET` 留空则从 `API_KEY|IDR_SIGN` 派生，重启不变。主动改它可让所有在途票据立即失效（强制全员重领），正常不用动。

## 用户行为埋点

站点没有登录体系，所以做的是**匿名行为统计**：谁来过（随机访客号）、搜了什么、点了什么、从哪来、几点来。

打开 `http://你的域名/admin` 就是看板。没配 `ADMIN_TOKEN` 时只有本机 `127.0.0.1` 能访问，**公网部署必须配一个口令**：

```bash
python -c "import secrets;print(secrets.token_urlsafe(18))"   # 生成
# 写进 backend/.env 的 ADMIN_TOKEN=，重启服务
```

### 采了什么

| 事件 | 来源 | 记录内容 |
|---|---|---|
| `pv` / `leave` | 前端 | 进页面、停留时长、来源 referer、设备类型 |
| `search` | **后端** | 关键词、平台筛选、页码、结果数、耗时、是否缓存、失败原因 |
| `click` | 前端 | 点开了哪条资源（标题 + 平台），带 `sendBeacon` 保证跳转前发出 |
| `copy_pwd` | 前端 | 复制了提取码 |
| `mirror` | **后端** | 点击转存的落地结果：`ok`/耗时/`source=cached/fresh/fallback`/失败原因 |
| `filter` / `page` / `retry` | 前端 | 换平台、翻页、失败重试 |
| `refresh` | 前端 | 结果页主动点「强制刷新」：跳过缓存回源，记录词、平台、刷新后条数与通道 |

搜索走服务端记录，不怕广告拦截插件；点击这类动作必须前端报，所以用 `navigator.sendBeacon`，页面跳走也能发出去。

**机器人过滤**：按 UA 识别已知爬虫/脚本（curl、python-requests、spider 等），事件落库时打 `bot=1` 标记。识别只打标不拦截——误伤真人比多记几行代价大。看板汇总一律剔除 bot 行，机器人搜索量单独显示一个数。

### 看板里能看到

分三层，避免一屏全是数字：

- **首屏（每天必看）**：搜索次数、**点击转化率**、**零结果率**；下面一行小字是 PV/UV、点击次数、平均停留时长。
- **健康指标（出问题才看，折叠）**：失败率、上游平均耗时、缓存命中率、机器人搜索量、24 小时搜索分布。
- **决策参考（要拍板才看，折叠）**：关键词榜（带次数）、**搜不到的词**（这个词库缺什么，最有用）、被点开最多的资源、来源站、平台分布、新客与回头客；另有最近 30 条行为流水。

几个口径记一下：

- **UV** = 去重访客号。访客号是 `localStorage` 里的随机 UUID，清缓存就是新访客，所以 UV 偏大属于正常。
- **点击转化率** = 点击次数 / 搜索次数。不是人数口径。
- **零结果率** = 成功返回但 0 条的搜索 / 成功的搜索。这个数高说明要么关键词太偏，要么上游覆盖不够。看板上的"搜不到的词"榜直接列出这些词，补词库看它。
- 所有汇总数字均排除机器人流量；机器人搜索量单独显示。
- 会话 30 分钟无操作算断。

### 数据在哪

`backend/data/analytics.db`，SQLite 单文件，已在 `.gitignore` 里。默认留 180 天，每天自动清一次。

```bash
# 备份
cp backend/data/analytics.db ~/pantrace-analytics-$(date +%F).db
# 清空重来（服务停掉再删，否则 WAL 文件会留半条）
systemctl stop pantrace && rm -f backend/data/analytics.db* && systemctl start pantrace
```

### 隐私边界

- 不接任何第三方统计，数据不出服务器。
- 不写 cookie、不取指纹、不存精确位置；只有 IP（用于去重和排障）和 UA。
- 防刷票据只存在浏览器内存里，内容是 IP 摘要 + 时间戳 + 随机串，不含任何身份信息，刷新页面即重新申领。
- 看板上 IP 一律脱敏成 `1.2.3.x` 再展示。
- 关键词只存搜索词本身，不存用户身份信息——本来也没有。

## 用户反馈与求资源

只有一个功能站，用户能反馈的其实很集中：链接失效、提取码不对、内容不符、页面报错，以及**搜不到**——最后这类本质上是在提交需求。所以反馈和求资源共用一张工单表，因为落地动作是同一个。

### 入口

四个触点，全部自动带上上下文，用户不用重复描述：

| 位置 | 形态 | 带上什么 |
|---|---|---|
| 结果卡「这条有问题」 | 三选一，可以不打字 | 标题、平台、分享链接、当时的搜索词 |
| 零结果页「告诉我你要找什么」 | 资源名 + 补充说明 | 关键词 |
| 报错页「上报这个错误」 | 错误原文 + 一句说明 | 错误信息、关键词 |
| 页脚「求资源 / 反馈问题」 | 兜底入口 | — |

结果卡上那个最重要。用户判断"这条有问题"的时机只在他看结果的那一屏，放到页脚或者独立页面等于没有。

### 类型（kind）

`dead_link` 链接失效 · `pwd_wrong` 提取码不对 · `wrong_content` 内容不符 · `missing` 求资源 · `bug` 页面报错 · `other` 其他。

固定枚举，不收自由文本分类：十条"打不开"没法聚合，十个 `dead_link` 能直接定位到一条该隐藏的链接。

### 防滥用

- 单 IP 10 分钟 5 条，**只对通过校验的提交计数**。用户忘填关键词不该消耗额度，重复点同一条也不该（同访客 + 同链接 24 小时内只存一条，重复提交直接返回成功）。
- 链接只放行 `http/https`，`javascript:` 之类在入口就清空。
- 字段统一截断：说明 500 字、关键词 100 字、联系方式 120 字。
- 联系方式选填，只进库，前后端都不展示给第三方。

### 自动闭环

同一条链接被 **2 个不同访客** 报 `dead_link`，30 天内从搜索结果里隐藏。阈值取 2 而不是 3：这个站流量小，凑齐 3 个人可能永远等不到。

隐藏列表在内存里缓存 60 秒。过滤只发生在响应出口，缓存里存的仍是上游原始结果，否则隐藏要等缓存过期（最长 5 分钟）才生效。`total` 保持上游原值——本地过滤和上游分页本来就对不齐，为了数字好看去改它只会让翻页出现空洞。

看板顶部的「已被自动隐藏」区块会列出这批链接，自动隐藏误伤了能立刻看见。

### 数据在哪

和埋点同一个 SQLite 文件 `backend/data/analytics.db`，表名 `feedback`，备份一份就够。

```bash
# 看全部待办（本机装了 sqlite3 才需要）
sqlite3 backend/data/analytics.db \
  "select id, datetime(ts,'unixepoch','+8 hours'), kind, target, query \
   from feedback where status='new' order by ts desc;"

# 看某个词的求资源人数
sqlite3 backend/data/analytics.db \
  "select query, count(*) from feedback where kind='missing' group by query order by 2 desc;"
```

`FEEDBACK_ENABLED=false` 可以单独关掉反馈，不影响埋点——统计和工单是两件事，不该互相绑死。

## 链接存活检测

搜索结果里混着大量已删/已取消的分享。原来的兜底只有一条：**2 个不同访客报失效才隐藏**（事后）。检测把判断提前到用户点开之前，同时把 `dead_link` 这一类工单自动闭环。

### 怎么判

只打各网盘的**公开接口**，不碰转存账号——账号是稀缺资源，拿去探活等于烧配额，还会把风控引到账号上。

| 平台 | 接口 | 说明 |
|---|---|---|
| 夸克 | `drive-h.quark.cn/.../sharepage/token` → `drive-pc.quark.cn/.../sharepage/detail` | `code 0` + 详情有 list 才算有效 |
| UC | 同构，`pc-api.uc.cn/1/clouddrive`，`pr=UCBrowser` | 与夸克共用一张码表 |
| 阿里 | `api.alipan.com/.../get_share_by_anonymous` | 最省事，一次请求拿到元信息 |
| 123 | `www.123865.com/api/share/info` | `123pan.com` 已改版成 HTML，只有 123865 还回 JSON |
| 百度 | 有码走 `share/verify` + `share/list`；无码走 `share/init` 页 | `share/list` 匿名一律回 9019「need verify」，所以**没有提取码时改看 init 页**：200 且正文含「请输入提取码」= 存在但要码，404 = 不存在或已失效，3xx 跳转 = 公开分享可访问 |
| 天翼 | `cloud.189.cn/api/open/share/getShareInfoByCodeV2.action` | 回 XML：`<shareVO>` 有 shareId/fileName = 活，`<error>` 按它自己的错误码枚举判死。码表以外一律 `uncertain` |
| 迅雷 | `api-pan.xunlei.com/drive/v1/share` | 要 `x-captcha-token`（9 轮链式 md5 签名换的），`share_status=OK` 或 file_count>0 才算活；403/429 是风控，只报 `uncertain` |
| 115 | `115cdn.com/webapi/share/snap` | 不需要登录，但**没有提取码时问不出结论**（一律回 errno 990002 参数错误）。没码时只提示「需提取码」，绝不判死 |

其余平台（光鸭/移动 139 等）没有可用的匿名接口，落 `unsupported`，前端不显示任何东西——宁可不说，也不能瞎说。

### 五态与 TTL

| 状态 | 含义 | TTL | 出口动作 |
|---|---|---|---|
| `ok` | 可访问 | 6h | 不标记（每条都写"已核验"等于噪声） |
| `bad` | 失效/取消/违规/空分享 | **6h** | 从结果里摘掉，`checkedBad` 计数 |
| `locked` | 需要提取码，结果里没带 | 24h | 只标「需提取码」，不隐藏 |
| `uncertain` | 超时/限流/接口异常/判不了 | 30min | 什么都不做 |
| `unsupported` | 平台没接口 / 链接解析不出 id | 7d | 什么都不做 |

`bad` 的 TTL 特意和 `ok` 一样短：**任何一次误判都会让一条好资源消失，6 小时必须给它自愈的机会**。误判当场要复位就走后台「链接存活检测 → 检测」跑一次，会覆盖旧结论。

### 链路

```
/api/search 返回（缓存或新结果）
   └─ BackgroundTasks → check.schedule(items)   # 只检第一页、最多 20 条
        ├─ 先批量读表，6 小时内检过的直接跳过
        ├─ 单飞：同一 key 已在检就不再提交
        └─ 3 个线程（同域请求间隔 0.25s）→ check_one → 写 link_check 表
下次渲染同一个页面
   └─ check.annotate(items) 读表 → 复制条目写 checkState / 摘掉 bad
```

三条不能改的约束：

1. **绝不在搜索链路里同步检**。搜索本身要等上游 2~60 秒，再加 20 条外部请求会把可用性打穿。检测晚 5 秒生效没人感知，用户刷新一下就有了。
2. **判不准必须是 `uncertain`**。没见过的错误码、非 JSON、网络异常，一律不许落 `bad`——`bad` 会让结果消失，漏放的代价远小于误杀。
3. **标注只复制不改原对象**。`items` 是 `_cache` 里那份的引用，就地写 `checkState` 会把结论固化进缓存，改开关/回滚都无效。

### 配置与排障

`LINK_CHECK_ENABLED`（总闸）/ `WORKERS` / `TIMEOUT` / `PER_PAGE` / `HIDE_BAD`。排查误判先关 `LINK_CHECK_HIDE_BAD`（只标记不摘），别直接关掉整个检测。

数据在 `backend/data/analytics.db` 的 `link_check` 表，键是 `盘类型:分享id`（同一分享的 `/s/xxx`、`?pwd=`、`share/init?surl=` 三种写法算同一条）：

```bash
sqlite3 backend/data/analytics.db \
  "select state, count(*) from link_check group by state;"
```

后台「链接存活检测」面板看两件事：`uncertain` 占比高 = 接口被限流或改版（在空转）；`bad` 突然变多 = 码表映射错了（在误杀）。

## 点击时转存（链接不外露）

2026-11 的主路径：**人工补录关键词库那套已废弃并删除**，改成用户点开时才动手——把上游那条分享用我们自己的网盘账号转存一份，建一个我们名下的分享，再把用户送过去。

### 为什么不补录

补录的前提是"提前知道用户会搜什么"，实际覆盖率永远追不上长尾，而且一条条贴链接是纯人力。改成点击时转存后，**长尾自动被覆盖**：只要有第一个人点，这条资源就进了我们的库，30 分钟内第二个人点开是 0 延迟（过了窗口就重转，见下）。

### 链路

```
搜索 → 返回 /go/<签名token>（不是真实链接）
  ↓ 用户点开
过渡页「正在为你打开」+「链接只保留 30 分钟」
  ↓ POST /api/resolve
  ├ 命中 mirrors 表且还在 30 分钟窗口内 → 直接给我们的分享链接
  ├ 未命中 / 已过窗口 → 转存 → 建分享 → 落库（窗口重新计时）→ 给链接
  └ 失败 → 回退到上游原链接（自动带上提取码）
```

| 环节 | 位置 | 说明 |
|---|---|---|
| 签名 token | `resolver.make_token` | HMAC 签名，只放跳转必需字段。**没有签名就是开放重定向**，别人能拿本站当钓鱼跳板；域名还有白名单，非网盘域名签不出来 |
| 过渡页 | `GET /go/{token}` | 转存要 1–3 秒，直接 302 会把这段时间变成白屏。页面上常驻"链接只保留 N 分钟，打开后请先转存"，并保证至少展示 1.2 秒——一闪而过的提醒等于没提醒 |
| 转存 | `pan.transfer` → `sdk/adapters/*` | 挑账号（按失败次数升序）→ 解析分享 → 转存进临时目录 → 建 **`MIRROR_SHARE_HOURS`（默认 1 天）有效**的分享（不是永久）。失败按语义换账号：登录态失效/空间满才换；链接失效、违规、体积超限直接抛，不折腾账号 |
| 映射表 | `mirrors` | `src_key` 是忽略 `?pwd` 的链接指纹，同一份分享带不同提取码不会重复转存。记 `account_id` / `fids`（回收时才知道去哪个号删哪些文件）和 `expires_at`（我们自己的 30 分钟窗口，不是网盘的有效期） |
| 到期回收 | `pan.recycle_expired` | 每 5 分钟扫一次，窗口过了就删源文件（分享随之失效），状态改 `expired`，下次点击重转。删除留 5 分钟宽限，避免打断正在转存的人 |
| 旧副本清理 | `pan.recycle_trash` | 重转会覆盖 `fids`，上一轮的文件就没人指向了。所以刷新前先把旧 fids 排进 `mirror_trash`，到"旧窗口结束 + 5 分钟"再删（提前 60 秒重建时旧链接还有人可能在用）。删不掉也出队并记日志，否则死条目会把队头堵死 |
| 结果 | `_public_body` | 只在响应出口替换链接，**不写进缓存**：缓存留着原始 URL，`_apply_hidden` 才有东西可比，改密钥/关开关也立刻生效 |

> **为什么分享默认设 1 天，而链接只给 30 分钟**：夸克 `expired_type` 最短只给 1 天（1=永久、2=1天、3=7天、4=30天），百度 `period` 只有 0/1/7 三档，都做不到 30 分钟。竞品那套"缓存半小时"本质是到点删源文件、分享跟着断，分享本身设的是 **1 天**，不是永久。我们照抄：正常 30 分钟由回收任务删文件收口；万一回收任务没跑（进程挂了、升级忘起），1 天后分享自己到期，兜住底。要改这条安全网就调 `MIRROR_SHARE_HOURS`，**不要填 0**——百度 `period=0` 就是永久分享。
>
> **不建永久分享**是刻意选择。永久分享在回收失灵时等于把别人的受限资源永远挂在我们账号上——这是负债，不是保险；而且永久分享越攒越多，风控和投诉都会找上门。

前端只拿到 `/go/xxx`，拿不到真实链接。提取码也不再下发到卡片上（落地页给的码和上游的码可能不是一个），卡片上的"复制提取码"会自动消失。

### 配置

| 变量 | 默认 | 说明 |
|---|---|---|
| `MIRROR_ENABLED` | `true` | 总闸。关掉恢复老行为（直接给上游链接） |
| `MIRROR_LINK_MINUTES` | `30` | 我们发的链接活多少分钟。到点删源文件、分享失效，再点重转。**别调到 10 分钟以下**——用户来不及转存，转发出去的链接也全死 |
| `MIRROR_SHARE_HOURS` | `24` | 分享**本身**的有效期（小时，24～168 即 1～7 天）。这是安全网不是主闸门：回收任务没跑时靠它自己到期。**别填 0**——百度 `period=0` 就是永久分享，正是要避免的。**实际只有 24 和 168 两个有效档**：各家只有 1/7（/30）天，填 25～167 会被静默抬到下一档（夸克、百度直接 7 天），而且不触发任何降级告警 |
| `MIRROR_MAX_GB` | `0` | 单条资源的体积闸门。**`0` = 不限制**（当前默认）。填正数才启用，超过的资源不转、直接回退。要收紧先看账号剩余空间：满了以后所有转存会集体失败并回退，而且失败会缓存 10 分钟，那段时间里换账号也不重试 |
| `MIRROR_FAIL_TTL` | `600` | 失败结果缓存 10 分钟，避免每个点击都去打接口 |
| `MIRROR_MAX_ATTEMPTS` | `3` | 一次转存最多试几个账号，失败换下一个 |
| `MIRROR_MIN_INTERVAL` | `3` | 同一平台两次转存的最小间隔（秒）。**别调小**，并发转存是最容易被风控的行为 |
| `MIRROR_COLD_DAYS` | `30` | 零点击超过这么多天的映射，连文件一起回收（30 分钟窗口之外的兜底） |
| `MIRROR_TIMEOUT` | `15` | 单次请求超时（秒） |
| `MIRROR_SECRET` | 空 | token 签名密钥，留空由 `API_KEY` 派生。换掉 = 已发出的旧链接全部失效（回退，不 404） |
| `MIRROR_FALLBACK` | `true` | 失败是否回退原链接。`false` 则提示"资源暂时打不开" |
| `MIRROR_QUARK_COOKIE` | 空 | **只用于升级迁移**：库里一个夸克账号都没有时导入一次，之后以表为准。新部署别填 |

### 账号在哪配

在 `/admin` 的「网盘账号」面板，**不再靠环境变量**。同一个平台可以放多个账号。

- **测试**：发一次轻量请求验登录态，失败会累加 `fail_count` 并记下原因，不会静默失灵
- **测试与维护 → 手工验一条链接**：绕开成功/失败缓存，真跑一遍「解析 → 转存 → 建分享」。新接的网盘先用它验，别等真人点击；**存量旧映射要翻新成 30 分钟窗口，也是用它逐条重跑**
- **怎么选号**：`fail_count` 升序 + 同分随机打散，最多试 `MIRROR_MAX_ATTEMPTS` 个。只有「登录态失效」和「空间满」会换号；链接失效、内容违规、体积超限换号也没用，直接抛
- **凭据自动回写**：夸克响应头里的 `__puus`、百度轮换的 refresh_token、迅雷 / 光鸭刷新出的 access_token 都会落库，重启不用重填

| 平台 | 必填 | 备注 |
|---|---|---|
| 夸克 / UC | Cookie（含 `__puus`、`__uid`） | 请求中自动续期 |
| 百度 | Cookie（含 BDUSS + STOKEN）或 refresh_token | 有 refresh_token 可自愈过期 |
| 迅雷 | refresh_token | 每请求都要现换 access_token 并带 `x-captcha-token` |
| 光鸭 | refresh_token 或 access_token | 转存不回 fid，靠目录前后 diff 找文件，别并发 |
| 移动 139 | Cookie（含 `authorization`）+ 临时目录 | 请求体 AES-128-CBC 加密，临时目录必须先在盘里建好 |

抓 cookie：浏览器登录对应网盘 → F12 → Network → 任意接口请求 → 复制整条 `Cookie` 请求头。填完先验一条：

```bash
curl -s -X POST http://127.0.0.1:8000/api/admin/mirror/test \
  -H "X-Admin-Token: $ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"url":"https://pan.quark.cn/s/xxxx","pwd":""}'
# {"code":0,"data":{"ok":true,"url":"https://pan.quark.cn/s/yyyy","reason":"","cached":false}}
```

看映射表状态：`GET /api/admin/mirror` → `ok` / `fail` / `hits` / `bytes` + 最近 30 条。
`fail` 里清一色"资源不存在或已失效"就是源链接烂了，不用管账号；清一色"登录态"才该换 cookie；如果看到"超出转存容量阈值"，说明有人把 `MIRROR_MAX_GB` 开回了正数，要么调回去、要么换大容量账号。

### 接口从哪来（改之前必读）

夸克**没有**这套 API 的开放文档。`sharepage/token`、`save`、`task`、`share` 全部来自社区逆向，公开出处是 alist 的夸克驱动与 issue（贴过完整请求/响应体）、`Cp0204/quark-auto-save` 这类转存脚本。可信度分档：

| 接口 | 可信度 | 依据 |
|---|---|---|
| `sharepage/token`、`detail` | 高 | `sdk/adapters/quark/client.py` 的 `share_info` 在线上跑了几个月，公开接口、无需登录 |
| `sharepage/save`、`task` | 高 | alist issue #2968 里有原始请求体，参数逐字对得上（fid_list / fid_token_list / stoken / pdir_save_all / status=2 / save_as_top_fids） |
| `POST /share` | 高 | 路径确定；`expired_type` 实测 **1=永久、2=1天、3=7天、4=30天**。2026-11 线上填 4 导致分享只剩 30 天（客户端显示"今天"）；现在按 `MIRROR_SHARE_HOURS`（默认 24 → `expired_type=2`）就近取档 |
| cookie 字段 | 中 | `__pus`/`__puus` 是社区共识，实际可能还需要 `__kp` |

正因为 `expired_type` 没有官方文档，代码里有到期时间自检：建完分享读回真实 `expired_at`，落在请求档位的 **0.5～1.5 倍**之内才算对；不对就按 2 → 3 → 4 换候选值重建。候选里没有 1（永久）——宁可用 30 天兜底，也不留永久分享。**别凭记忆改这些常量**——没有文档，唯一可信的是在自己账号上跑一次。

> 注意：`MIRROR_LINK_MINUTES`（对外 30 分钟）是**删文件**造出来的截止时间，网盘分享的 1 天有效期是另一回事，两者不能倒过来——窗口必须短于分享有效期，否则回收任务还没跑、链接先自己到期了。

要自己核实时抓一次包就行：DevTools → Network → 手动转存一次 → 看 `/share/sharepage/save` 的请求体和 `/task` 的响应，和我们代码里的字段逐条比。

### 三个必须知道的约束

1. **链接只活 30 分钟，这是产品选择不是限制**。竞品的模型是缓存半小时就删源文件，逼用户当场转存到自己的网盘（转存 = 拉新 + 留存）。我们照抄这套：分享建 1 天，靠回收任务删文件制造 30 分钟截止时间；1 天是安全网，回收任务挂了也不会无限期挂着。代价很直接——用户没当场转存就会失去链接，转发出去的链接半小时后也全死，所以过渡页把这句话写死在最显眼的位置，并且保证至少展示 1.2 秒。
   顺带一提，空间压力因此比"永久转存"小得多，但**同一个资源每半小时就要重转一次**，热资源的转存次数会是原来的几十倍。每转一次就多一份文件，旧的那份必须由 `mirror_trash` 排队删掉——不排的话一天就是几十份副本，账号撑不过一天。`MIRROR_MAX_GB` 这道闸门默认已经关了（填 `0`），容量完全交给"30 分钟窗口 + 旧副本回收"控制——意味着**账号什么时候被塞爆只是个时间问题**，`mirror` 事件的 `fallback` 占比突然升高，第一件事就是去后台看账号剩余空间。
2. **账号会一起死**。同一个平台的多个账号往往是用同一批小号一起注册的，风控一波带走一片。多账号能扛住"单个号被限"，扛不住"平台清场"。cookie 全失效时点击会回退到原链接——这比签名过期更隐蔽（用户照样能打开，只是链接不是我们的），所以看板把 `mirror` 事件单独记了 `source=cached/fresh/fallback`，`fallback` 占比突然升高就是账号出事了。
3. **责任主体变了**。上游链接的性质是"网友随手分享"，转存后是**我们名下的分享**——违规内容、侵权投诉的接收方从别人变成你。这一条在技术上无解，只能靠验货时把关。

### 转存的两件收尾事：清广告、撤违规

转存把别人的东西变成我们名下的分享，收尾要处理两类"不属于正片"的东西。两件事都做了，但都不在点击链路的主判断里——失败了只脏，不影响转存。

**1. 清掉夹带的广告文件**（一级常开，二级 `MIRROR_AD_FILTER` 默认关）

源分享里常见"加群领福利.txt""更多资源.jpg"这类引流文件。处理分两级，原因是这两级的位置决定了代价完全不同：

| | 一级：转存**前**拦截 | 二级：转存**后**清理 |
|---|---|---|
| 触发 | `MIRROR_AD_PRESKIP=true`（默认开） | `MIRROR_AD_FILTER=true`（默认关） |
| 位置 | `base.mirror()` → `transfer()` 之前 | 独立后台线程 |
| 依据 | `share_info()` 已经拿到的顶层文件名 | 转存后再列目录 |
| 代价 | 零请求、零等待 | 列目录 + 删除，几十个请求 |
| 覆盖面 | 顶层文件/目录 | 目录内部两层 |
| 实现 | `sdk/adfilter.py` | `base.scrub_ads()` |

**判据是"三条全中"，缺一条就放过**——这条比什么都重要，因为误杀的代价是用户拿到残缺资源，而他不会回来投诉，只会觉得资源坏了：

1. 名字命中关键词（只匹配文件名，不匹配路径——路径里带上层目录名，"资源/微信"这种会被误杀）
2. 是附件型后缀：文本类（`.txt`/`.url`/`.html`/`.ini`）命中词就判；**图片类判得更严**，文件名主干要正好等于某个拦截词。**视频、压缩包、doc/pdf 不在名单里**："某某电影[更多资源见xxx].mp4" 是常态，删了就是删正片
   - 图片为什么单独一道闸：微信保存的图片默认叫 `微信图片_20240101.jpg`，它命中"微信"，而图集资源里全是这种名字。只用"包含"判断，一次能删掉用户几百张图。真正的广告图名字通常就是一句广告语（"更多资源.jpg"），主干能和词对上
3. 体积小于 `MIRROR_AD_MAX_MB`（默认 2MB）。正片最低也有几十 MB

目录**永远不判广告**——目录里可能装着正片。二级清理也只删文件、不删目录；老版本"目录名命中就连目录一起删"已经撤掉。顶层全部命中时一级会放弃过滤、整条照转，宁可多几个广告也不给用户一个空分享。

- 夸克走 `exclude_fids`（保持全量转存，只排除那几个 fid）；其余四个平台本来就是按 `info.files` 的 fid 逐个转，剔掉即生效
- 二级清理**不在点击链路上**：`transfer()` 返回前只往线程池丢一个任务，列目录和删除都在后台跑。老版本是同步的，最多 24 请求 / 8 秒全压在"点击 → 拿到链接"上
- 二级清理会翻页列全（老版本只看第一页 100 条，超过 100 个子项的目录整块漏扫）
- 后台线程**重开一个 client**，不能复用调用方的：`transfer()` 的 finally 会 close 掉它。重开时带凭据回写回调，否则夸克的 `__puus` 刷了不落库，下次就是死 cookie

**配置在后台改，不用改 .env 重启**：管理端「广告过滤」面板可以开关两级、编辑拦截词、调体积上限和清理深度，保存即热更 `pan._cfg`，下一次点击转存就用新值。值落在 `pan_settings` 表里（key-value），启动时**库覆盖环境变量**，所以改完重启也不会回退。

面板下半部分有个「试一个文件名」的试算框：填名字和体积，走的是线上同一个 `adfilter.explain()`，直接告诉你会不会被拦、卡在哪一条。别在前端复刻判据——复刻的那种过两个月一定和线上对不上。

**2. 撤销违规分享**（`MIRROR_VIOLATED_AUTO`，默认开，30 分钟一次）

内容被平台判违规后，**分享条目会挂在账号上**，代价是限流甚至封号。注意这里是"撤销"，和回收任务干的"删文件"是两件事：

| | 删文件 `delete()` | 撤销分享 `revoke_shares()` |
|---|---|---|
| 旧链接 | 变死链 | 立刻 404 |
| 分享条目 | 还在账号里 | 消失 |
| 空间 | 进回收站（**多数盘仍占容量**） | 不释放 |
| 用途 | 30 分钟窗口、空间回收 | 合规兜底 |

- SDK 侧：`list_shares(only_violated=True)` 走 `/share/mypage/detail`（`_filter=violated`），`revoke_shares()` 走 `/share/delete`（`{share_ids}`，批 50）。两个接口都是竞品线上跑着的，参数没文档
- **不需要 `mirrors` 里有 `share_id`**：扫的是账号不是映射，历史数据不用补。上一版讨论里说"要补一列 share_id"是另一条路（按映射精确撤），这里没走
- **硬保护：窗口内还在用的分享绝不撤**。`_filter=violated` 万一被上游当未知参数忽略（没文档，不敢赌），返回的就是账号下全部分享，照撤等于把用户手上的链接当场打死。所以撤销前先用 `mirrors` 里 `status='ok' 且 expires_at > now` 的行反解出 share_id（从 `our_url` 的 `/s/<id>` 取），整条摘掉——列表里出现也跳过，日志计 `protected`
- 只有夸克/UC 实现了这两个接口。其他盘抛 `UnsupportedError`，巡检静默跳过、计入"跳过平台数"，不拖累别的账号
- 建分享被拒（`ViolationError`）时，`base.mirror()` 会把已经转存下来的副本**立刻删掉**——不删就是孤儿：`mirrors` 里没有它的行，回收任务永远扫不到，账号上白挂违规内容

手工跑一轮：

```bash
# 只列不撤，先看要撤的是哪几条（返回前 5 条样本）
curl -X POST -H "x-admin-token: $TOKEN" \
  "http://127.0.0.1:8000/api/admin/maintain/violated?dry_run=true"
# {"code":0,"data":{"accounts":1,"skipped":4,"scanned":7,"revoked":0,"failed":0,
#  "protected":2,"samples":["quark#1:2f1a..."],"errors":[]}}

# 真撤
curl -X POST -H "x-admin-token: $TOKEN" \
  http://127.0.0.1:8000/api/admin/maintain/violated
```

`skipped` 是"这个盘没实现撤销接口"的账号数，不是错误。`protected` 是被窗口保护挡下来的条数——它非零是正常的，说明这批里有正在被用的链接。`failed` 里大多是"已经失效的分享"——上游会报错，不影响下一批。

## 网盘 SDK（`backend/app/sdk/`）

把"下载分享 → 转存到自己盘 → 建新分享"这套动作抽象成统一接口，业务层不认识任何一家网盘。目前接入了 **夸克 / UC / 百度 / 迅雷 / 光鸭 / 移动 139**。

```
sdk/
  errors.py     语义异常（按"该做什么"分类，不按网盘、不按错误码）
  types.py      Account / ShareInfo / File / ShareLink / TaskResult
  cookie.py     cookie 解析、合并、脱敏
  http.py       请求层：注入公共头、回收 Set-Cookie、网络重试
  urls.py       分享链接识别（7 种 URL 形态 + 域名白名单）
  base.py       PanClient 抽象基类 + mirror() 统一流水线
  registry.py   类型注册表 + 工厂
  adapters/
    quark/  baidu/  xunlei/  guangya/  c139/
```

### 唯一要记住的东西：异常决定动作

上层只判断四件事，不查任何错误码：

| 异常 | `account_bad` | `share_bad` | 上层动作 |
|---|---|---|---|
| `AuthError` | ✓ | | 标记账号失效，换下一个，别重试 |
| `QuotaExceededError` | ✓ | | 换账号，不重试 |
| `ShareInvalidError` / `ShareExpiredError` | | ✓ | 下架这条资源，回退原链接 |
| `PasscodeRequired/WrongError` | | ✓ | 提示用户补码，**不下架** |
| `ViolationError` | | ✓ | 下架 + 删已转存的文件 |
| `TooLargeError` | | | 直接回退。换账号没用，也别记在账号头上 |
| `TaskTimeoutError` / `UpstreamError` | | | 可以重试一次 |
| `ConfigError` / `UnsupportedError` | | | 我们自己的问题，重试没意义，要报警 |

新增网盘时**只做一件事**：在它的 `ERROR_MAP` 里把码映射到上面已有的类。映射不出来说明遇到了新情况——先加类，别塞进 `UpstreamError`，否则线上排查又只剩一句"转存失败"。

### 加一个网盘

1. 新建 `sdk/adapters/<名字>/client.py`，继承 `PanClient`，实现 `share_info` / `transfer` / `list_files` / `delete` / `_build_requester`，建议覆盖 `probe`
   想参与违规巡检的盘，再实现 `list_shares` / `revoke_shares`；不实现时基类抛 `UnsupportedError`，巡检按"跳过"处理，不算错
2. 类上写 `type = "<名字>"`，加 `@register`
3. 在 `sdk/adapters/__init__.py` 里 import 一次
4. 如果搜索上游用的平台 key 和这里的 type 不一致，在 `registry._ALIASES` 里对齐（比如 `yidong → c139`）

业务层、后台面板、清理任务都不用改——注册表就是为这个存在的。

### 几条踩出来的坑（改之前必读）

- **顺序敏感的 cookie 串**：`cookie.merge` 用 dict 保序。乱序会导致明明填了正确 cookie 却一直 401。
- **`trust_env = False`**：本机开着代理时 requests 会走代理，表现成"读超时"而不是连接失败，排查半天看不出是代理。
- **每线程一个 Session**：`requests.Session` 不是线程安全的（cookie jar 会竞争），但每请求新建又丢掉连接复用。转存一次要打六七次同一个域名，复用很值。
- **HTTP 404 ≠ 上游故障**：分享被删时夸克直接回 404。分享侧的请求要传 `gone_error=ShareInvalidError`，否则会变成"上游故障"，还会把账号的失败计数加上去。
- **转存失败要能看出来是哪一头坏了**：后台「手工验链」默认绕开失败缓存，否则改完配置再验，拿到的还是上次那句缓存原因。
- **百度是两套凭据，不是二选一**：Cookie（BDUSS）负责读分享 / 转存 / 建分享——网页端接口只认它；OAuth（access_token + client_id/secret）只负责官方 OpenAPI 的盘内文件管理（容量、列目录、文件元信息、删除）。只填 token 转不了存，`probe()` 会直接判死并说明原因。官方接口要求开放平台应用已开通文件权限并绑定授权目录，否则回 `20020 该路径不在允许的访问范围内`——那是应用权限问题，不是 cookie 掉了，报错里写清楚了。这个分工和竞品一致（`fs_openapi.ts` 管盘内，`fs_share_api.ts` 管分享）。


## 群入口（进站 / 获取链接弹二维码）

两个触发点，配置全在 `/admin` 看板的「群入口配置」面板里改，**改完即时生效，不用重启**：

| 触发点 | 行为 |
|---|---|
| 进站 | 页面打开后延迟（默认 800ms）弹一次；默认每次打开都弹，频率设为「每天一次」时按天抑制 |
| 点「打开链接」 | **每次点击都弹**，弹窗里有「不进群了，直接打开资源」兜底，该出口只管这一次，下一条链接仍会弹 |
| 页脚「进群交流」 | 手动入口，随时能看 |

配置存在同一个 SQLite（`app_config` 表），支持最多 4 个群（QQ / 微信 / 其他），每个群可传二维码（落到 `backend/data/uploads/`，通过 `/uploads/<文件名>` 访问）、填群号（弹窗里可复制）、填手机端一键加群链接。`GROUP_ENABLED=false` 是总闸。

点击行为记在埋点里，kind 是 `group`（show / close / copy_number / continue），看板流水里能看到。

> **弹层的类名别用 `popup` / `modal` / `mask` / `overlay` / `dialog` 这类词。** 广告拦截器（uBlock、AdGuard 等）的“烦人元素”规则会按类名批量隐藏，命中的结果是**蒙层还在、卡片消失**——看起来像弹窗坏了，其实是 CSS 被注入的隐藏规则盖掉了。当前用的是 `pt-veil`（蒙层）+ `pt-panel`（卡片），前缀 `pt-` 是项目缩写，不含任何可疑词。2026-11 线上弹窗不显示就是 `.gg-mask` / `.gg-box` 被拦导致的。

## 已知问题

- 上游单次查询耗时波动大：快的 2 秒，慢的接近 60 秒。后端超时设为 75 秒（官方要求 >60 秒，否则提前中断照样扣费）。
- `credits` 字段实测多次为 0，计费逻辑以上游账单为准，不要用这个字段估算成本。
- **只有一条通道，没有降级**。签名过期时搜索直接失败并提示重新抓取。这是刻意的：以前挂过降级链，签名失效的请求会被悄悄转到慢通道，日志里只剩“慢”，看不出真因。
- **删文件 ≠ 释放空间**。夸克 `delete()` 走的是 `action_type: 2`，文件进回收站；目前没有任何地方清回收站，配额要等平台自己清才回来。竞品也只对光鸭调了 `clearRecycleBin()`，夸克同样没清（`quarkUC-sdk/src/fs_api.ts:538` 有现成接口 `/file/recycle/remove`，我们没接）。所以"账号被塞爆"会比按副本体积估的更早到——这是下一步，不是已经解决的。
- **链接检测依赖各家的匿名接口，随时可能失效**。这是刻意的取舍：判不了就落 `uncertain`，页面照常显示，不会误杀。接口改版时的症状是后台 `uncertain` 占比突然升高——看到就先跑一次后台「检测」，别再往下查缓存或前端。
- **百度没有提取码也能验**：`share/list` 匿名一律回 9019「need verify」，但 `share/init` 页不查 cookie——存在且要码回 200 并带「请输入提取码」，不存在回 404。实测 7 条样本两轮全稳。代价是 404 这条路只能给「不存在或已失效」，分不出是取消还是删除；真要细分得带码走 verify + list。若哪天百度开始对 init 页上风控，症状会是一批 `uncertain` 突然出现（200 但不是提取码页），不会误判成失效。

## 上线前要做的

- [ ] `backend/.env` 不要提交到任何仓库
- [ ] 设 `ADMIN_TOKEN`，否则公网打不开 `/admin` 看板
- [ ] 在 `/admin` 的「网盘账号」里至少加一个账号并点「测试」通过，否则点击转存全走回退（等于没开）
- [ ] 用「测试与维护 → 手工验一条链接」跑通一次完整转存，别等真人点击来发现配置错了
- [ ] 关掉 `--reload`，保持 `--workers 1`（多进程会让缓存和串行锁各自独立，详见下文 Linux 部署说明）
- [ ] 前面挂 Nginx，加 HTTPS
- [ ] 加访问频率限制，否则一个脚本就能把 apikey 的余额刷空
- [ ] `CORS_ORIGINS` 改成正式域名，别留 localhost

---

# 部署到 Linux

## 1. 服务器依赖

需要 **Python 3.10+**（代码用了 `X | None` 语法）和 venv。

```bash
# Ubuntu / Debian
sudo apt update && sudo apt install -y python3 python3-venv python3-pip nginx

# Rocky / CentOS / Alma
sudo dnf install -y python3 python3-pip nginx
```

建一个专用账号，别用 root 跑：

```bash
sudo useradd -r -s /sbin/nologin pantrace
sudo mkdir -p /opt/pantrace
sudo chown -R pantrace:pantrace /opt/pantrace
```

## 2. 拉取代码

代码托管在 GitHub（私有仓库 `zhummq/pantrace`），服务器直接 clone。前端产物 `frontend/dist` **已经入库**（构建只在本地做，服务器不用装 Node），所以拉下来就是完整的：

```bash
cd /opt
sudo git clone git@github.com:zhummq/pantrace.git pantrace
sudo chown -R pantrace:pantrace /opt/pantrace
```

> 服务器 clone 私有仓库需要 deploy key：`ssh-keygen` 生成一对，公钥加到 GitHub 仓库的 Settings → Deploy keys（只读即可）。装 Nginx 前先 `sudo ./deploy/install-nginx.sh` 的前置检查会兜住大部分配置问题。

clone 下来的东西**没有**（都不在 git 里，需要手动补）：

- `backend/.env`——下一节自己建
- `backend/.venv/`——按第 1 节建 venv 装依赖
- `backend/data/`——埋点库，服务启动后自动生成

## 3. 配置

```bash
cd /opt/pantrace
cp backend/.env.example backend/.env
vim backend/.env          # 填 API_KEY（IDR_SIGN / IDR_TIME 默认不用填）
chmod 600 backend/.env    # 里面是钱和凭据，别人别读
```

必填一项：

| 变量 | 说明 |
|---|---|
| `API_KEY` | `idr_` 开头的 36 位 key |

签名相关：

| 变量 | 说明 |
|---|---|
| `IDR_AUTO_SIGN` | 默认 `true`：每次请求用控制台同一套算法（`v1:` + MD5(`v1:_t=<ms>path=/api/user/app/mapi secret=…`) 大写）本地现算 `x-idr-sign` / `x-idr-time`，**绑定毫秒时间戳，不会过期** |
| `IDR_SIGN` | 仅 `IDR_AUTO_SIGN=false` 时使用：`v1:` + 32 位十六进制，浏览器控制台抓的签名 |
| `IDR_TIME` | 仅 `IDR_AUTO_SIGN=false` 时使用：与签名同一次请求里的 `x-idr-time`（毫秒时间戳） |

手工模式（`IDR_AUTO_SIGN=false`）下 `IDR_SIGN` 会过期，过期后搜索会返回「IDR 签名已失效（1004）」，重新抓法：

> 控制台随便搜一次 → F12 → Network → 找 `mapi` 请求 → 复制请求头 `x-idr-sign` 和 `x-idr-time` → 填进 `.env` → 重启服务

前端会把这个提示原样显示给用户，不会假装是网络问题。

`SERVE_FRONTEND` 保持默认 `true`：Nginx 是纯反代，前端页面全靠后端托管（见第 6 节）。改成 false 页面就 404。

## 4. 先手动跑一遍

```bash
cd /opt/pantrace
chmod +x start.sh
./start.sh
```

看到 `Uvicorn running on http://0.0.0.0:8000` 就正常，`Ctrl+C` 停掉，交给 systemd。

## 5. systemd 守护（关掉 SSH 也不停）

`./start.sh` 跑的是当前会话的前台进程，**关掉 SSH 窗口就会收到 SIGHUP 挂掉**。交给 systemd 才是正解：断线不受影响、崩溃自动重启、服务器重启自动拉起。

用脚本装，路径和用户按实际情况自动生成（不写死 `/opt/pantrace`）：

```bash
cd /opt/pantrace
sudo ./deploy/install-service.sh          # 装好并启动
# 项目在别的目录就加 --root，端口不是 8000 就加 --port
```

脚本会先做前置检查（venv、依赖、`.env`、`frontend/dist`、端口占用），通过后写 `/etc/systemd/system/pantrace.service` 并 `enable`。装完自动打印状态和健康检查结果。

```bash
sudo ./deploy/install-service.sh --print   # 只想看会生成什么，不安装
```

日常命令：

```bash
systemctl status pantrace            # 看状态
systemctl restart pantrace           # 改完代码/配置后重启
journalctl -u pantrace -f            # 实时日志
journalctl -u pantrace -n 100        # 最近 100 行
systemctl disable --now pantrace     # 停止并取消开机自启
```

> 注意：装的路径如果在 `/root` 或 `/home` 下，脚本会自动把 `ProtectHome` 设为 `false`，否则 systemd 会屏蔽这些目录，服务读不到代码。手动改 unit 时别漏了这条。

## 6. Nginx

Nginx 是**纯反代**：所有请求（页面、静态资源、API、看板）都转给后端，前端静态文件由 FastAPI 直接托管（`SERVE_FRONTEND=true`，默认开着）。没有任何"前端产物拷到别的目录"的步骤。

```bash
cd /opt/pantrace
sudo ./deploy/install-nginx.sh                      # 默认 server_name _
sudo ./deploy/install-nginx.sh --domain example.com # 绑域名
sudo ./deploy/install-nginx.sh --domain example.com --ssl --email you@mail.com
                                                    # 绑域名 + 申请证书 + 强制跳 HTTPS
sudo ./deploy/install-nginx.sh --print              # 只看会写什么配置
```

脚本做四件事：准备证书续期校验目录（`/var/www/letsencrypt-acme`，只装一次）、写 `/etc/nginx/conf.d/pantrace.conf`、`nginx -t` 校验（失败自动回滚）、reload 并自测三个路径；带 `--ssl` 时再向 Let's Encrypt 申请证书并把 HTTP 301 到 HTTPS。

`--ssl` 的几个约束：域名必须已经解析到本机、80 端口能公网访问、不能是 IP（Let's Encrypt 不给 IP 签证书）。证书申请失败不会把站点搞挂——脚本会保留 HTTP 配置继续服务。证书续期由 certbot 装好时自动启用的 `certbot.timer` 负责，到期前 30 天自动续，不用管。

**为什么不走"Nginx 托管静态文件"的常规做法**：Nginx worker 读不了项目目录（在 `/root`、`/home` 下就是 403），旧方案为此把 dist 拷一份到 `/var/www`，代价是前端每次改动都要多一步同步。现在这个站流量小、产物只有 80KB，全反代换来部署一步到位，值得。

配置里一条不能动：

- `proxy_read_timeout 90s` 必须大于后端的 75 秒，否则上游还没返回 Nginx 先断，用户看到 504 但那笔已经扣费。

**`SERVE_FRONTEND` 必须保持 `true`**（默认就是）。改成 false 后端只做 API，反代出来的页面全是 404——脚本会检测这种情况并拒绝安装。真想收紧安全面，把 systemd unit 里的 `--host 0.0.0.0` 改成 `127.0.0.1`，但那样 Nginx 一挂就彻底进不去了。

## 7. 防火墙与 HTTPS

```bash
sudo ufw allow 80,443/tcp          # 云服务器还要在控制台安全组放行 80 和 443
```

HTTPS 不用手工跑 certbot，直接用脚本（见上一节）：

```bash
sudo ./deploy/install-nginx.sh --domain example.com --ssl --email you@mail.com
```

> 只绑了域名没配证书时，浏览器敲域名会默认先试 HTTPS，443 没人监听就直接报"无法访问此网站"——手动敲 `http://` 前缀能进，但这不是长久方案，把证书配上。

## 8. 更新代码

本地和服务器两边流程：

```bash
# 本地：改代码 → 构建（改了前端才需要）→ 提交推送
cd frontend && npm run build          # dist 已入库，build 完一起提交
git add -A && git commit -m "..." && git push

# 服务器：拉取 + 重启，完事
cd /opt/pantrace && sudo -u pantrace git pull
sudo systemctl restart pantrace
```

**`requirements.txt` 变了就得先装依赖再重启**，这一条容易漏：

```bash
sudo -u pantrace .venv/bin/pip install -r requirements.txt
```

漏了不会立刻报错，症状很隐蔽——2026-11 加移动 139 时引入了 `cryptography`，没装的话
`adapters` 包里 139 导入失败，早期写法会让**五个网盘一起注册失败**，表现为"所有点击都回退原链接"。
现在改成逐个兜住（缺依赖的盘自己缺席，其余照常），并在后台「测试」里直接报出缺哪个包，但装依赖这一步仍然不能省。

后端、前端、配置的更新方式完全一样——静态页面由后端托管，`git pull` 带下来的新 dist 靠重启生效。

> **缓存策略由后端发头，不写在 nginx 里。** 站点是纯反代（`/docs`、`/openapi.json` 都能通），静态文件由 FastAPI 的 `StaticFiles` 托管，所以 `location = /index.html` 这种写法对用户实际访问的 `/` 是无效的，写错还会让首页 404。现在的规则在 `main.py` 的 `cache_control` 中间件里：
> - `/assets/*` → `public, max-age=31536000, immutable`（文件名带内容 hash，内容永不变）
> - `/` 与 `/index.html` → `no-cache`（每次带 ETag 回源，没变返回 304）
>
> 首页必须禁掉启发式缓存。否则浏览器按 `Last-Modified` 自行估算缓存时长，发版后老访客会继续跑旧 bundle，表现是“新功能没上线”——2026-11 群入口弹窗不出现就是这个原因。

两个注意：

- **服务器上别手改代码**。本地改完 push，服务器 pull。服务器上的 `.env` 和 `data/` 不在 git 里，`git pull` 不会碰它们。
- `git pull` 提示冲突，说明服务器上有本地改动没提交——先 `git status` 看是什么，确认没用就 `git checkout -- <文件>` 丢弃，别在服务器上做开发。

> 记得先 push 再发版：GitHub 上的提交历史就是回滚的底气，改坏了 `git checkout <旧提交>` 找回上一版。

## 9. 从旧部署迁移（一次性）

服务器上跑的还是旧方案（Nginx 托管 /var/www、代码靠上传）时，按这个顺序收编：

```bash
cd /opt/pantrace

# 1. 看现状：有没有在服务器上手改过的文件
git status

# 2. 丢弃服务器上的本地改动（.env 和 data/ 不在 git 里，不受影响）
git checkout -- .

# 3. 拉最新代码（dist 已入库，这一步连前端产物一起带下来）
git pull origin master

# 4. 核对 .env：SERVE_FRONTEND 必须是 true（或干脆没有这一行）；公网必须配 ADMIN_TOKEN
grep -E 'SERVE_FRONTEND|ADMIN_TOKEN' backend/.env

# 5. 重启后端并直连验证——此时静态页面已经改由后端托管
sudo systemctl restart pantrace
curl -s http://127.0.0.1:8000 | grep -o 盘迹 && curl -s http://127.0.0.1:8000/api/health

# 6. 重写 Nginx 配置为纯反代（已有证书会自动跳过申请）
sudo ./deploy/install-nginx.sh --domain 你的域名 --ssl --email 你的邮箱

# 7. 关键：certbot 的续期配置里记着旧的 webroot 路径（/var/www/pantrace），
#    不改的话证书到期会静默续期失败。改成新路径并验证：
sudo sed -i 's#/var/www/pantrace#/var/www/letsencrypt-acme#g' /etc/letsencrypt/renewal/*.conf
sudo certbot renew --dry-run     # 看到 "Congratulations" 或 "simulated renewal" 即成功

# 8. 旧发布目录清掉
sudo rm -rf /var/www/pantrace

# 9. 公网自测：浏览器开 https://域名 、/admin 看板、搜一次真词
```

埋点库不用动：`backend/data/analytics.db` 留在原地，新版启动时会自动给旧表补 `bot` 列。

---

## Linux 上三个必须注意的点

| 点 | 说明 |
|---|---|
| **.env 用绝对路径读取** | 代码已按文件位置定位 `backend/.env`，不再依赖当前工作目录。如果你改了启动方式（比如 `cd /` 再起 uvicorn），也照样能读到。 |
| **只能单 worker** | 插件缓存（L1 内存 + L2 SQLite 合并写）、工作池、存活统计、TG 可达性门全在进程内。`--workers 4` 会变成四份各自独立的缓存和四套健康统计，日志里还分不清哪个进程在报错。要横向扩展必须先把 L1 缓存和统计换成 Redis。 |
| **Nginx 超时要大于 75 秒** | `proxy_read_timeout 90s`。Nginx 默认 60 秒，会在后端还没返回时先断，用户看到 504，但上游其实已经扣了费。 |

另一个容易忽略的：**别在 `.env` 里开 `USE_ENV_PROXY=true`**，除非服务器确实只能通过代理出网。海外机器和大部分云主机都能直连，走代理反而慢。
