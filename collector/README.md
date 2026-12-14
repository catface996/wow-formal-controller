# 模块 1：数据采集（collector）

每隔 `poll_s` 秒（默认 1 秒）把五个角色读一遍，写成**一条记录** `data/snapshot.json`。五个角色和后面的模块都读这同一条记录，除了采集模块，谁都不轮询游戏。

## 运行

在项目根目录（`wow-formal-control`）下：

    python -m collector                 # 一直跑，每轮打印一行
    python -m collector --rounds 3      # 跑 3 轮就停（试用）
    python -m collector --quiet         # 不打印每轮那一行
    python -m collector --parent-pid 1234   # 进程 1234（控制台应用）不在了就自己退出

停止：按 Ctrl+C，或者 `New-Item logs\collector.stop`。平时由控制台 `heal-guard-app` 启动和停止。

旧项目 `wow\teamfight` 的脚本在跑的时候，采集模块会拒绝启动（退出码 3）：`exclusive_with` 里列的旧轮询器、五个旧守护的 pid 文件，以及团队锁 `teamfight\.lock`（第一个字段是持有者 PID），只要有一个的进程还活着就不启动。旧轮询器会让游戏后端的压力翻倍，旧守护和旧战斗脚本会和新守护抢着操作角色（用户规则：旧脚本不要和新守护一起跑）。要先停掉旧的。确实需要一起跑时，加 `--allow-parallel`。

## 配置 `collector/config.json`

| 键 | 默认 | 范围 | 说明 |
|---|---|---|---|
| `poll_s` | 1 | 1–60 整秒 | 两轮之间的间隔（后端报 "Too many open files" 或 502 时也不变，只有额外的读放慢，见下面"后端出错时自动退避"） |
| `status_s` | 2 | 1–600 整秒 | 同一个角色两次 `status` 之间的间隔；不大于 `poll_s` 时每轮都读 |
| `range_yd` | 100 | 1–500 码 | 离五个人都超过这个距离的怪不记录 |
| `bags_s` | 120（2026-12-13 以前 300） | 0–3600 整秒 | 同一个角色两次看包裹（`inventory`）之间的间隔；0 = 不看（见下面"包裹空位"） |
| `bags_low_free` | 4 | 0–100 格 | 空位不多于这么多格就算"快满了"（用户 2026-12-07："剩4格子"） |
| `quest_look_s` | 2 | 0–600 整秒 | 同一个角色两次"只看 NPC"的 `look` 之间至少隔这么久（提前半个 `poll_s` 也算，默认时最短 1.5 秒），给任务 NPC 的标记和敌对 NPC 的预警用；0 = 不看（见下面"任务 NPC"） |
| `loot_window_s` | 0 | 0–600 整秒 | loot+ 的尸体窗口：最后一次战斗迹象之后这么多秒内（全队脱战时），每轮的 `look` 去掉 `alive: true`，记录里多 `corpses`；0 = 关（loot+ 的按请求开窗也跟着关）。见下面"loot+ 第 0 阶段：尸体窗口" |
| `quests_s` | 0 | 0–86400 整秒 | 每个角色每这么多秒读一次 `quest_log`，写进 `data/party_items.json`；0 = 不读。设计里打开时用 600。见下面"队员物品" |
| `equip_s` | 0 | 0–86400 整秒 | 同上，`equipment`；设计里打开时用 1800 |
| `skills_s` | 0 | 0–86400 整秒 | 同上，`skills`（只留武器技能）；设计里打开时用 21600（6 小时） |
| `members` | 五个角色 | | 角色名 → `{server: MCP 服务名, id: 角色 id}` |
| `mcp_config` | `~/.kiro/settings/mcp.json` | | 从这里读 MCP 服务的地址和请求头（凭据不会写进日志） |
| `exclusive_with` | 旧 teamfight 的 pid 文件和团队锁 | | `teamfight\logs\` 下的 party_poller / heal_guard / tank_guard / paladin_guard / frost_guard / rogue_guard `.pid`，以及 `teamfight\.lock`。这些文件里记的进程在跑时，采集和守护都拒绝启动；守护运行中发现时暂停（见 decide/README.md）。守护也从这里读这份清单，不另存一份 |

`poll_s`、`status_s`、`range_yd`、`bags_s`、`bags_low_free`、`quest_look_s`、`loot_window_s`、`quests_s`、`equip_s`、`skills_s` 每轮重读，改完立刻生效，不用重启；写错的值会被忽略，沿用当前值，超出范围的值按边界截取。`members` 等其他项只在启动时读。

## 截止时间和数据年龄

- 每轮最多等 `max(2 秒, 1.5 × poll_s)`（`runner.py` 的 `DEADLINE_MIN_S`、`DEADLINE_ROUNDS`；默认 1 秒一轮时是 2 秒）。到点还没回来的角色这一轮记为读取失败（`ok: false`，`error` 是 `timeout: no reply within 2 s`），用已经回来的角色照常写记录。一个服务器卡住，不再拖住全队。
- 超时的那次调用在后台跑完，跑完之前不再给这个角色发新调用（一个服务器同时只有一个请求在路上）；它迟到的结果丢掉，下一轮重新读。记录里的 `waiting` 列出这样的角色和它的调用已经发出了几秒。
- 记录的 `ts` 是**本轮开始发请求的时刻**，所有数据都是在它之后读的，所以 `现在 - ts` 是每个角色数据年龄的上限；`snapshot.is_stale` 就按它判断。以前 `ts` 是写记录的时刻，一个角色慢 6 秒时，另外四个人 8.9 秒前的数据还算新鲜（审查第 1 条）。写记录的时刻另存在 `written_ts`。
- 每个读到的角色带 `read_ts`：它的 look 回复到达的时刻。`status_age_s` 从 `ts` 算起：`ts - status_age_s` 就是那次 `status` 的读取时刻。
- MCP 单次请求超时 2.5 秒（`mcp.py` 的 `TIMEOUT_S`，原来 8 秒）。会话出错丢掉时，在后台用 1 秒超时关闭旧会话，不阻塞主循环。

## MCP 客户端：复用连接

2026-12-09 起（Supervisor msg_e81509ec6635："MCP 客户端复用连接（keep-alive），每秒约 13 次新建 TCP+TLS 降到几乎 0……注意连接断了要能自动重连，不要卡住守护。"）。起因：游戏后端机器上的 sidecar 每隔几个小时文件句柄用完（"sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)"），接着五个角色全都 "not in world"（2026-12-05 到 12-09），也出现过 502 Bad Gateway；那时每个请求都新建一条 TCP+TLS 连接，全队每秒约 13 条，其中采集约 12.5 条。

- 每个 `mcp.Client`（一个会话）只开一条 HTTPS 连接（`http.client`），会话里的请求都走这条：`initialize`、`notifications/initialized`、每次 `tools/call`、关闭时的 `DELETE`。请求头和以前一样（凭据、`Mcp-Session-Id`、`MCP-Protocol-Version`、urllib 原来的 `User-Agent`），只是不再带 urllib 加的 `Connection: close`。仍然只接受 https、不跟随重定向（3xx 和以前一样报 `HTTPError`），JSON 和 `text/event-stream` 两种回答都整段读完。
- 发请求之前发现连接不能用，就换一条新的，调用方看不出来：服务器上一个回答带了 `Connection: close`（或是 HTTP/1.0）；连接空闲时被服务器关了（发之前查一下套接字：读到 EOF、被重置、或有没人要的字节）；空闲了 `IDLE_REOPEN_S`（4 秒）以上（不少服务器空闲 5 秒就关连接，赶在它之前换，免得请求正好发在服务器关连接的那一刻；服务器回答里带 `Keep-Alive: timeout=N` 时改成 N−1 秒，只会更短；采集默认 1 秒一轮（退避时也是），在 4 秒以内，`poll_s` 设到 4 秒以上时每轮都会换新连接）；上一个请求出错了（任何错误都会关掉那条连接，迟到的回答不会被下一个请求读到）。
- 只有一种情况自动重发一次：在保留下来的连接上**发送**就失败了（连接被重置、管道断了、写的时候 TLS 出错，`STALE_SEND`）。这时请求没有完整发出去，服务器手里没有完整的请求，不可能执行它；在新连接上重发一次，再失败就报错。请求完整发出之后的任何失败（超时、连接被重置、没有回答、回答读不懂）都不重发，哪怕回答的第一个字节都还没到：服务器可能已经执行了（施法、`move_to` 不能执行两次）。这时照旧报错，调用方照旧丢掉会话、下一次开新会话（守护记 `why: "transport"`；events 读超时保留会话）。在新连接上失败也不重发（服务器拒绝连接时不多敲一次）。
- 超时：每个请求开始时按当时的 `Client.timeout` 设置套接字超时，连接、TLS 握手、每次发送、每次读取都受它限制，所以执行器给单次调用改的超时（events 读 1 秒、退出时的 `stop_follow` 1.5 秒）照样生效；`close()` 用自己的 1 秒。上限是按每个套接字操作算的：DNS 解析没有上限，一个每隔不到超时就吐一个字节的服务器也能让一次调用一直拖下去，这两点和以前用 urllib 时一样（审查 review-mcp-keepalive-20261209 第 6 条）。
- 错误类型和以前 urllib 的一样：连不上、发送失败是 `URLError`；读回答时的错误原样抛出（`TimeoutError`、`RemoteDisconnected` 等）；非 2xx 是 `HTTPError`（"HTTP Error 502: Bad Gateway"）。日志里的错误文字和各模块对错误的处理都不变。
- 线程：一个 Client 同一时间只给一个线程用（采集：一个角色同时只有一个读取在路上；守护：单线程；长途移动：每个角色一把锁）。Client 里还是加了一把锁护住连接（`discard()` 在自己的线程里关闭）。
- 代理：设了 `HTTPS_PROXY` / `https_proxy`（Windows 上还有 Internet 设置里的代理，urllib 原来就认这些；`NO_PROXY` 照样排除）时退回老办法：每个请求一个 urllib 请求、一条连接。这台机器现在没有代理。代理地址不保存、不显示。
- 计数：每个进程记下发了多少个请求、新建了多少条连接、每条为什么新建（`first` 新会话的第一条、`idle` 空闲太久、`closed` 服务器已断开、`server_close` 服务器要求断开、`error` 上一个请求出错、`retry` 发送失败重发、`proxy` 走代理）。另外单独记 `closed_mid_request`：保持的连接上请求发出去以后一个字节的回答都没有（`RemoteDisconnected`、连接被重置；超时不算，新连接上的不算），多半是服务器在空闲超时到点时关了连接、请求正好在路上（审查第 4 条），连同那条连接当时空闲了几秒。采集和守护的每分钟统计里是 `mcp_conn`：`{"requests", "connects", "reconnects"（不算新会话的第一条和走代理的）, "why"}`，有这种情况时加 `"closed_mid_request": N, "mid_idle_s": [最短, 最长]`；这一分钟一个请求都没发就不写。控制台写成"新建 MCP 连接 N 次（R 个请求，重连 M；…；请求发出时连接正好被服务器断开 K 次，当时空闲 a–b 秒）"。上线后这个数不为 0、而且空闲秒数接近 4，就该把 `IDLE_REOPEN_S` 降到看到的值以下。长途移动没有每分钟统计，不记。
- 还不知道服务器会不会保持连接（测试只能对本地的假服务器做）。如果它每次都回 `Connection: close`，客户端照样能用，只是每个请求一条连接，和以前一样；这时每分钟统计里 `server_close` 和请求数差不多。

## 后端出错时自动退避

2026-12-09 起（Supervisor msg_e81509ec6635："采集器看到 'Too many open files' 或 502 时自动退避：轮询放慢到 3 秒，恢复正常 60 秒后回到 1 秒，日志和控制台各记一行。"）。放慢什么，后来改了（Supervisor msg_06198deb6b23："选 b+c"，审查 review-mcp-keepalive-20261209 第 1、2 条）：第一版把整轮放慢到 3 秒，五个守护在战斗中也每 3 秒才看到一次新数据，截止时间也跟着变成 4.5 秒；现在每轮和每个人的 `look` 照常，只放慢额外的读，而且只在没人战斗时。

- 什么时候开始：一轮里任何一个调用（`look`、`status`、宽视野、只看 NPC 的 `look`、`inventory`，连同开会话时的 `initialize`）的错误里有 "Too many open files" / "os error 24"（后端 sidecar 文件句柄用完，以工具错误的形式回来：`look: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)`），或者是 HTTP 502（"HTTP Error 502: Bad Gateway"）。超过截止时间、在后台读完的那次读取（下一轮丢掉它的结果、重新读）里有这种错误也算（审查第 3 条）。别的错误（server busy、连接被重置或拒绝、超时）不算。
- 退避期间每次再出这种错都从头计时；最后一次之后满 `BACKOFF_CLEAR_S`（60 秒）没再出就结束。
- 放慢什么：额外的读（`EXTRA_READS`：`status`、宽视野、只看 NPC 的 `look`、包裹，2026-12-09 起还有 `quest_log` / `equipment` / `skills` 三种读数，键名 `qlog` / `equip` / `skills`）最多每 `BACKOFF_POLL_S`（3 秒）一轮（差 0.25 秒以内也算到了），中间的轮只读每个人的 `look`。`poll_s` 是 1 时每三轮里一轮读额外的，2 时每两轮一轮（4 秒），3 秒以上每轮照常。这三种新读数的 "Too many open files" / 502 也会开始退避（日志的 `call` 是 `qlog` / `equip` / `skills`）。
- 不放慢什么：每轮的间隔（配置的 `poll_s`）、每个人每轮的 `look`、截止时间（`max(2, 1.5 × poll_s)`，默认 2 秒）、记录里的 `poll_s`（`snapshot.is_stale` 的过期线照旧，默认 3 秒）。守护的反应时间不变。
- 只在没人战斗时放慢：上一条记录里有队员在战斗或被打（`combat` 或 `attacked`，按读到的算；读不到的人不算，他的读取本来就在出错），这一轮的额外读取照常；打完的下一轮又开始放慢。战斗中守护要的 `status`（谁都看不见的攻击者、光环、生死）照常每 `status_s` 秒读一次（默认 2 秒，即每两轮一次；上一次没读到、刚死或刚复活时下一轮就读，被谁都看不见的怪打时每轮读），和不退避时一样（审查 review-mcp-keepalive-final-20261209 第 3 条：这里原来写成"照常每轮"）。
- 放慢时 `status` 每 3 秒一次（`status_s` 小于 3 时），记录里的 `status_s` 也写成 3（长途移动按它算交通工具标志的稳定时间），每个人的 `status_age_s` 照实写多老。依赖它的地方都还能用：`breath.py` 只在 status 老于 10 秒时不用；`shared.py` 的定身 / 昏迷判断要 3 秒内的 status（`HELD_FRESH_S`），只在战斗中有用，而战斗中不放慢；法师喝水、自身增益的落地检查等的是施法之后的下一次 status，晚到最多 3 秒，不会误判成没喝到 / 没上；长途移动看到的飞行、交通工具标志晚最多 3 秒，它的稳定时间按 `status_s` 3 算是 8 秒；按 zone 判断主城的 `live.ZONE_MAX_AGE_S` 是 10 秒。宽视野每个人约 15 秒一次（平时约 5 秒），只看 NPC 的 `look` 每个人约 7 秒一次，敌对 NPC 的预警晚几秒（只在脱战时）。
- 日志各一行：开始 `{"backoff": "start", "why": "open_files" 或 "http_502", "poll_s"（不变的周期）, "extra_s": 3, "slowed": ["status", "wide", "quest", "bags"], "combat"（开始时有没有人在战斗：有就先不放慢）, "configured_s", "clear_s", "member", "call", "error"（第一个这样的错误）, "errors"（这一轮有几个）, "late": true（是迟到的读取带来的）}`；结束 `{"backoff": "end", "after_s"（退避了多少秒）, "poll_s", "error_rounds"（其间几轮出这种错）, "held_rounds"（几轮只读了 look）, "clear_s"}`。控制台写成"后端出错（…），采集的额外读取（…）放慢到每 3 秒一次（有人在战斗时照常），每人的 look 照常……"（关键事件"错误"）和"后端 60 秒没再出这种错，采集的额外读取恢复照常（退避了 N 秒……）"。第一版的两行（"采集放慢到每 3 秒一轮"）也照样显示。
- 每分钟统计：这一分钟有在退避里的轮时加 `"backoff": {"rounds"（这一分钟在退避里的轮数）, "held_rounds"（其中只读 look 的）, "extra_s", "since_s"（还在退避时，已经多久；这一分钟里结束了是 null）}`（审查第 7 条）。控制台的统计行加"，退避中（已 N 秒；这一分钟 M 轮，其中 K 轮只读 look……）"。
- 守护读 events 失败（包括这种错误）本来就 30 秒内不再读、连续失败翻倍。长途移动跟着下面的共享退避状态放慢自己的调用（2026-12-09 起）。
### 共享的退避状态（记录里的 `backoff`）

2026-12-09 起（Supervisor msg_c559a8784f0f："longmove 也跟着采集器的退避放慢（退避期间它的读和移动命令间隔也拉到 3 秒级），统一一个退避状态，别各自乱重试加重 sidecar 负担。"）。

- 每条记录（`data/snapshot.json`）顶层多一个 `backoff`（只加不改，`schema` 仍是 1）：没在退避时是 `null`；退避期间是 `{"on": true, "since"（开始的时刻，epoch 秒，和 `ts` 一样）, "why"（`open_files` / `http_502`，第一个这种错误的）, "poll_s"（周期，就是配置的）, "configured_s"（配置的 `poll_s`）, "pace_s"（`BACKOFF_POLL_S`，3：别的模块给同一个角色发自己的调用至少隔这么久）, "extra_s"（3：额外的读最多这么久一次）, "slowed"（现在放慢的是哪些：`["status", "wide", "quest", "bags"]`，`quests_s` / `equip_s` / `skills_s` 打开的那几种再加上 `qlog` / `equip` / `skills`（都关着时和以前一样，控制台以后要给这三个键加中文名），有人在战斗时是 `[]`）, "combat"（上一条记录里有没有人在战斗）, "clear_s"（60）, "last"（最后一次这种错误的时刻：最早在它之后 `clear_s` 秒结束）, "error_rounds"（几轮出过这种错）, "held_rounds"（几轮只读了 look）}`（`runner.py` 的 `backoff_state`）。有人在战斗、采集照常读时 `on` 仍是 true：后端还是在出错，长途移动照样放慢它自己的调用。
- 为什么放在记录里：守护、模块 2、长途移动本来每轮都读这个文件，不用多读一个文件、多开一个接口（`sightings_port` 可以是 0）；记录在退避期间照样每轮都写；记录自己的新旧就说明采集还在不在跑：过期的记录（`snapshot.is_stale`）什么都不算，采集停了就没有退避，不用另外清理。
- 谁跟着它：长途移动（`longmove/live.py` 的 `backoff_of`、`Live._pace`，见 longmove/README.md"跟着采集器退避"）。守护不读它，它们本来就按每条新记录决策。

## 每轮读什么

- `look`：每个角色每轮一次，取活着的怪、NPC 和玩家（`LOOK_ARGS`：`kinds ["creature", "player", "npc"]`，敌对、中立、友好，最多 40 个，近的在前）。角色自己的位置、血量、能量、战斗状态取自 `look.self`。怪进 `mobs`：creature 要敌对和中立的，NPC 要敌对的、和目标是正在战斗的队员的中立 NPC（2026-12-08 起，见下面"敌对 NPC 也是怪"）；看到的队员用来算每个队员的 `target`（他当前的目标）、`seen_by`（谁的 look 里有他，即谁能看到他）和 `cast`（他自己的读条，2026-12-08，见下面"队员自己的读条"）；`look.area_effects` 里自己站在里面的敌方地面效果写进 `hostile_aoe`。
- `status`：只取 `life`、`attacker_details`、`map`、`zone`、`auras`、`flying`、`transport`、`swimming`、`breath` 九个字段。
- 宽视野 `look`（物件、NPC、尸体）：每轮轮到一个人，只给视野缓存用（见下面"视野缓存"）。默认每 2 秒读一次（即每隔一轮）。下面几种情况不等周期，下一轮就读：上次读失败、角色刚死或刚复活、角色正被一个谁都看不见的怪打（这种怪只有 `status` 里有）。
- `inventory`（包裹）：每人每 `bags_s` 秒一次，一轮最多一个人，排在他的 `look` 后面（见下面"包裹空位"）。每分钟统计的 `calls_per_s` 也算上它。
- 只看 NPC 的 `look`（`QUEST_LOOK_ARGS`：`kinds ["npc"]`，最多 40 个，不限敌对友好）：每轮两个人（等得最久的先来），不在打的人每人最多隔 3 轮一次，只给视野缓存和名录用：每个任务 NPC 对这个人的任务标记，以及敌对 NPC 的预警（见下面"任务 NPC"）。每分钟统计里是 `quest_look`，`calls_per_s` 也算上它。
- `quest_log` / `equipment` / `skills`（2026-12-09，loot+ 第 0 阶段，默认不读）：每人每 `quests_s` / `equip_s` / `skills_s` 秒一次，一轮最多一次（三种里的一种、一个人），排在他的 `look` 和 `status` 后面（见下面"队员物品"）。
- 一个人一轮最多一个额外的读（2026-12-09 起写明，审查 review-lootplus-design-20261209 第 9 条）：宽视野、只看 NPC 的 `look`、包裹、`quest_log` / `equipment` / `skills` 共用一个跳过集合，按这个顺序分：宽视野（轮到谁）→ 只看 NPC 的 `look`（等得最久的两个）→ 包裹 → 三种新读数，后面的跳过前面已经分到的人；只有两三个人、没有剩下的人时，到期的包裹、再是到期的新读数，各占一个只看 NPC 的人的位置（他的只看 NPC 推到下一轮）。所以一个人一轮最多 `look` + `status` + 一个额外读，三个调用。
- 尸体窗口开着时（默认关），每轮的 `look` 去掉 `alive: true`，不多发调用（见下面"loot+ 第 0 阶段：尸体窗口"）。
- 默认负载：每秒 5 次 `look`，加上每 2 秒 5 次 `status`，合计每秒 7.5 次调用。

## 记录格式 `data/snapshot.json`

```json
{
  "schema": 1, "seq": 2, "time": "2026-12-04T06:17:20.82Z", "ts": 1796364240.82, "written_ts": 1796364241.0,
  "poll_s": 1, "status_s": 2, "range_yd": 100, "round_ms": 181, "deadline_s": 2,
  "status_read": ["Owentank", "..."], "waiting": {}, "backoff": null,
  "ok": ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"], "failed": [],
  "members": {
    "Owenheal": {
      "server": "wow_owenzc", "id": "2137", "ok": true, "error": null,
      "level": 21, "map": 0, "zone": "Redridge Mountains",
      "pos": [-9425.59, -2250.41, 69.19],
      "hp": {"cur": 452, "max": 452, "pct": 100},
      "power": {"type": "mana", "cur": 950, "max": 950, "pct": 100},
      "alive": true, "life": "alive", "combat": true,
      "attacked": true,
      "attackers": [
        {"id": "17379390969236957052", "name": "Redridge Mystic", "level": 18,
         "pos": [-9420.1, -2248.3, 69.0], "distance": 5.9, "seen": true}
      ],
      "auras": [{"name": "Renew", "type": "buff", "remaining_sec": 12}],
      "status_age_s": 0.2,
      "flying": false, "transport": false, "swimming": false, "breath": null,
      "target": {"id": "17379390969236957052", "name": "Redridge Mystic"},
      "seen_by": ["Owentank", "Owenfrost"],
      "cast": {"spell_id": 6063, "name": "Heal", "target": {"id": "2137", "name": "Owenheal"}, "target_pos": null,
               "left_ms": 1770, "channel": false, "interruptible": true, "total_ms": 2500,
               "viewer": "Owentank", "read_ts": 1796364240.91},
      "cast_seen": true,
      "cast_idle_ts": null,
      "hostile_aoe": [],
      "read_ts": 1796364240.93
    }
  },
  "mobs": [
    {"id": "17379390969236957052", "name": "Redridge Mystic", "level": 18, "rank": "normal",
     "reaction": "hostile", "pos": [-9420.1, -2248.3, 69.0], "facing": 2.36, "hp_pct": 80,
     "target": {"id": "2137", "name": "Owenheal"}, "attacking": "Owenheal",
     "cast": {"spell_id": 686, "name": "Shadow Bolt", "target": {"id": "2137", "name": "Owenheal"}, "target_pos": null, "left_ms": 1200, "channel": false, "interruptible": true},
     "distance": 5.9, "nearest": "Owenheal", "kind": "creature", "seen_by": {"Owenheal": 5.9, "Owentank": 8.2}},
    {"id": "17379391026601548469", "name": "Deathstalker Adamant", "level": 18, "rank": "normal",
     "reaction": "hostile", "pos": [-215.1, 2149.0, 90.6], "facing": 0.8, "hp_pct": 100,
     "target": {"id": "2137", "name": "Owenheal"}, "attacking": "Owenheal", "cast": null,
     "distance": 3.1, "nearest": "Owenheal", "kind": "npc", "roles": ["gossip"], "seen_by": {"Owenheal": 3.1}}
  ]
}
```

- 坐标一律是 `[x, y, z]`。
- `ts` 是本轮开始发请求的时刻（数据年龄按它算），`written_ts` 是写记录的时刻，`round_ms` 是两者之差；`time` 是 `ts` 的 UTC 文本。`status_read` 是这一轮请求了 `status` 的角色，`waiting` 是调用还没回来的角色（见上面"截止时间"）。`backoff` 是采集的退避状态，没在退避时是 `null`（见上面"共享的退避状态"）。
- 每分钟统计里的轮次耗时（small-11 D，Supervisor msg_93d1da71e80d）：`round_ms_avg` / `round_ms_max` 只到读完为止（`written_ts` 的那个时刻）。2026-12-10 22:09–22:14 采集每分钟只跑 36–42 轮，`round_ms` 却和平时一样，多出来的时间在读完以后，旧的统计看不出来（分析报告 osc22 第 2.4 节）。现在加两项：`gap_ms_max` 是这一分钟里相邻两轮开始时刻（`ts`）之间最长隔了多少毫秒（读数方实际感受到的就是它：快照年龄超过 3 秒、长途移动判成数据不新鲜，就是这个间隔加上写入延迟；跨分钟的那一段算在后一轮的分钟里，这一分钟只有一轮而且之前没有轮时不写）；`post_ms_avg` / `post_ms_max` 是每轮读完以后到等下一轮之前花的时间（建记录、写快照、写物品文件、视野缓存、控制台那一行、每分钟统计），平均和最慢，只在主循环（`run`）里量；写出统计的那一轮自己的这段时间算进下一分钟。正常时间隔约等于 `poll_s`（默认 1000 ms）、读完以后几十毫秒；间隔变长而 `round_ms` 和读完以后都没变，就是睡眠晚醒（整机 CPU 不够），读完以后变长就是收尾处理慢。控制台的统计行在"每轮平均 … ms、最慢 … ms"后面加"，相邻两轮开始最多相隔 N ms，读完以后（写记录、整理、统计）每轮平均 A ms、最慢 B ms"（没有这两项的旧采集器不显示）。
- `power` 是角色的能量条，`type` 为 `mana`（法力）、`rage`（怒气）或 `energy`（能量）。
- `attacked` 表示有没有怪在打这个角色，`attackers` 是攻击者清单，近的在前。
  - `seen: true`：有人看得见这个怪，而且它的目标就是这个角色。
  - `seen: false`：谁都看不见它（比如在墙后），只有这个角色自己的 `status` 列出了它。正在逃回出生点（evading）的怪不算。
  - 有人看得见的怪，只算它当前目标的攻击者。
- `mobs` 是五个人看到的怪的合集，按 id 合并：活着的敌对、中立 creature，加上活着的敌对 NPC 和目标是正在战斗的队员的中立 NPC（之后 10 秒内不管目标是什么都算；2026-12-08 起，见下面"敌对 NPC 也是怪"；其他中立 NPC、友好的 NPC 和尸体都不算），只保留离至少一个人在 `range_yd` 以内的，近的在前。坐标取离它最近的那个人看到的；`seen_by` 记录每个看见它的人到它的距离；`facing` 是它面朝的方向（弧度，盗贼背刺要站它背后）；`kind` 是 look 的种类（`creature` 或 `npc`）；NPC 另有 `roles`（look 的服务角色，比如 `gossip`、`questgiver`、`vendor`，没有时是 `[]`：守卫只有 `gossip` 或者什么都没有），creature 没有这一项。
- 队员的 `target` 是他当前的目标（别的队员的 look 里看到的），没人看到他或他没有目标时是 `null`；`seen_by` 是 look 里能看到他的队员（视线）；`hostile_aoe` 是他自己站在里面的敌方地面效果 `[{name, spell_id, center, radius, left_ms}]`。
- 队员的 `cast` 是他自己正在读的条（别的队员的 look 里看到的，2026-12-08）：怪的 `cast` 那几项，加上 `total_ms`（整条多长）、`viewer`（从谁的 look 里看到的，一个名字；不是队员的 `seen_by` 列表）、`read_ts`（那个人的 look 回复到达的时刻，`left_ms` 从那时算）；没在读条时是 `null`。`cast_seen` 是这一轮有没有别的队员看得到他：`false` 时 `cast` 也是 `null`，意思是不知道，不是没在读条。`cast_idle_ts` 是看到他没在读的那份 look 里最晚的到达时刻（毫秒；没有是 `null`）。规则见下面"队员自己的读条"。
- `ok: false` 的角色（读取失败，或者正在加载世界）只有 `error` 字段，其他字段为 `null`，`attacked` 也是 `null`（表示不知道，而不是没被打）。`bags` 例外：它和这一轮读没读到无关，照样是上次看包裹的结果。`seen_by`、`target`、`cast`、`cast_seen`、`cast_idle_ts` 也例外：它们来自别人的 look，这个人自己没读到时照样有。
- `map`、`zone` 和 `auras`（自己身上的增益和减益）来自最近一次 `status`，`status_age_s` 表示那次 `status` 的时效（秒）。还没读到过 `status` 时 `auras` 是 `null`。
- `swimming`（在水里）和 `breath`（水下呼吸条 `{remaining_sec, max_sec, state}`，`state` 是 `draining` 在掉或 `recovering` 在回；能呼吸时是 `null`）也来自最近一次 `status`，`remaining_sec` 是读到时的值，要按 `status_age_s` 往下扣（2026-12-05，`decide/trees/breath.py` 用它在快溺水时上浮）。
- 队员的 `bags` 是最近一次看包裹的结果 `{free, total, level, age_s, drinks, drink_stacks}`：`free` / `total` 是空格子数和总格子数（不含钥匙链），`level` 是 `low`（`free` ≤ `bags_low_free`）或 `ok`，`age_s` 是距那次读取的秒数。还没读到过时是 `null`。
- 怪的 `cast` 是它正在读条的技能；读条目标是谁、还剩多少毫秒、能不能打断都在里面。不在读条时是 `null`。
- 尸体窗口（默认关；见下面"loot+ 第 0 阶段：尸体窗口"）：`loot_window_s` 大于 0 时每份记录（窗口开着或关着）的每个队员多两项：`corpse_view`（这一轮他的 `look` 去掉了 `alive` 而且读回来了；窗口关着时是 `false`）和 `look_full`（这一轮他每轮的 `look` 回来了 40 个，远处的被截掉了）；窗口开着的轮另有顶层的 `corpses`（尸体清单）和 `loot_window`（窗口状态）。`loot_window_s` 是 0 时这几样都没有，记录和以前逐字节相同。

## 敌对 NPC 也是怪（2026-12-08）

Supervisor（替用户定）："敌对 NPC 进守护的怪物列表：做。每轮 look 加上 npc，只收 reaction=hostile 的；打队员或盯着队员的敌对 NPC，按普通怪处理（坦克锁、骑士救治疗、盗贼保护）。"

**为什么**：2026-12-08 10:51:30–10:53:11 UTC，影牙城堡（地图 33），Deathstalker Adamant（18 级敌对 NPC，有 gossip）追着 Owenheal 打了约 100 秒（血量 76–96 %，约 25 次换安全站位，5 次治疗），没有一个守护打他：Owenlight 一直 assist / idle，Owenblade 没有保护治疗（坦克那时在地图 0，不在副本里）。原因：记录的 `mobs` 只来自每轮的 `look`（当时 `kinds ["creature", "player"]`），`merge_mobs` 也只收 `kind == "creature"`，NPC（`kind npc`）进不了守护的怪物列表，只有 Owenheal 自己的 `status` 攻击者清单里有他（`seen: false`，没有 look 位置；module 2 的撤退日志里他的 `pos` 是 null）。骑士的 `rescue_target`、坦克的锁、盗贼的保护治疗都只看 `ctx.mobs`。Tarren Mill Deathguard（敌对 NPC 守卫，roles [gossip]）也是这样看不见的。

**改了什么**：

- 每轮的 `look`（`LOOK_ARGS`）加上 `npc`：`kinds ["creature", "player", "npc"]`，其他参数不变，不多发调用。look 的过滤（`kinds`、`reaction`）对所有种类一起生效，不能按种类分开，而每轮的 look 必须带回友好的玩家（队员），所以友好、中立的 NPC 也会一起回来。
- 记录（`record.py` 的 `is_mob`）：creature 照旧收敌对和中立的；NPC 收 `reaction` 是 `hostile` 的，以及 look 里 `target` 是队员（包括看的人自己 "you"）、而且这个队员自己的 look 显示在战斗中的中立 NPC；这样的中立 NPC 之后 `NEUTRAL_KEEP_S`（10 秒）内即使没目标（残血逃跑、被晕）也照样算，由 runner 记着（`neutral_kept`、`record.neutral_on_party`，只有真在打战斗中的队员时才续期；审查 neutral 第 1、2 条，Supervisor 同意「被盯的队员要在战斗中才算」，说话时 NPC 面朝玩家不算）（Supervisor 2026-12-08 稍后："正在打队员或者盯着队员的中立 NPC 也收进怪物列表，按普通怪处理；没在打人的中立 NPC 照旧不收"）；友好的 NPC 永远不是怪；尸体（`alive: false`）照旧不收。敌对 NPC 的字段和 creature 一样（`id, name, level, rank, reaction, pos, hp_pct, target, attacking, cast, facing, distance, nearest, seen_by`），另加 `kind: "npc"` 和 `roles`（look 的 roles，没有时是 `[]`；长途移动的危险检查用它分辨守卫和任务 NPC）；creature 也加上 `kind: "creature"`。look 给 NPC 的字段和 creature 一样：桌面上 wow-ev2、wow-ev3、wow-ds、wow\teamfight、wow-archive 里存下的 look 回复中 139 个 NPC 实体（64 个不同的 NPC，全是友好的：存下的回复里没有敌对 NPC，也没有在施法的 NPC）都带 `aggressive, alive, can, difficulty, distance, facing, hp, id, kind, level, name, pos, rank, reaction, roles`，其中正在打 Forest Lurker 的 Mountaineer Stenn（teamfight 的 `team_fight-20261130T155650Z.debug.jsonl`）带着 `target`，和 creature 一样只在有目标时才有；2026-12-08 12:1x UTC 视野缓存里的 48 个 NPC 也都有 `rank`（Deathstalker Lesh `normal`、Moonrage Tailor `elite`）。敌对 NPC 打人时带 `target`、读条时带 `cast` 是由此推断的（服务器对所有单位用同一套字段），没有亲眼见过：重启采集后第一次和敌对 NPC 打，看记录里 `kind: "npc"` 的怪有没有 `attacking` 和 `cast`。没有 `rank` 的 NPC 只来自固定 NPC 名录（名录不存 rank），记录里的不会。中立 NPC 被打还手时也不是怪：它只在被打的人自己的 `status` 攻击者里（`seen: false`，没有 look 位置），守护的锁、救治疗、保护治疗都看不到它，和改之前的敌对 NPC 一样；这一条后来改了（审查 2026-12-08 第 7 条，Supervisor 定）：目标是正在战斗的队员的中立 NPC 也是怪，之后 10 秒内不管目标是什么也算，见上。
- 攻击者清单的规则不变：有人看得见、目标是这个队员的怪算攻击者（`seen: true`，位置取 look 的）。所以有人看得见的敌对 NPC 现在是 `seen: true` 的攻击者，`status` 里的同一条不再单独列出；以前它是 `seen: false`，位置来自 `status`。谁都看不见时和以前一样只有 `status` 里那条。这样的 NPC 不再是"谁都看不见的攻击者"，采集也就不会为它每轮都读这个人的 `status`（`runner.py` 的 `hidden`）。
- `party_sightings`（队员的 `seen_by`、`target`）、`hostile_aoe`、`status` 各字段、只看 NPC 的 `look` 和宽视野都不变；只有友好 NPC 和不在打战斗中队员的中立 NPC 时，look 生成的记录和没有它们时完全一样（测试 `test_record.HostileNpcs`）。
- 视野缓存：每轮的 look 带回的 NPC（各种 reaction）每轮都进缓存和名录，和它带回的 creature 一样。

**下游怎么看它**（逐个查过读记录 `mobs` 的地方）：

- 守护（`decide/`）：规则只读 `ctx.mobs` 的 `target`、`attacking`、`reaction`、`pos`、`hp_pct`、`rank` 等，没有一处看 `kind`。打队员或盯着队员（`target` 是队员）的敌对 NPC 就是普通的怪：坦克锁、骑士救治疗、盗贼保护治疗，法师的变羊和群攻、治疗的 Shadow Word: Pain 也一样。不打人的敌对 NPC 是"没开打的敌对怪"：不会去拉，站位离它 15 码，群攻不放在它旁边，坦克选下一个锁时不选会把它带过来的那只。测试：`decide/tests/test_npc_mobs.py`（同一个实体当 NPC 和当 creature，决策一样）。
- module 2（`common/`）：`indicators` 的 `mobs_hostile` 计数包括它；大撤退按 creature 的方式打分（look 的 rank、等级），朝队伍走过来的也算 `coming`（比如 55 级的 Deathguard 对 29 级的队伍权重约 1.2^26 ≈ 114，在大陆上一只就过线，没仇恨的巡逻守卫走近也会触发撤退，和同级的 creature 一样）。赶路不还手（`travel.py`）：以前打队伍的敌对 NPC 不在 `mobs` 里，算"没人看见、rank 不知道"，不还手马上放开；现在有人看得见时它有 look 的 rank，按普通怪处理，照常不还手，直到有人低于 50 %、怪到 3 只或者有精英；谁都看不见时和以前一样马上放开。
- 长途移动（`longmove/`）：视野里的怪多带 `kind`、`roles`（记录有就带，`live.py`），`danger.py` 按 `kind == "npc"` 用 NPC 那条线（3 级），按 `roles` 认守卫（只有 gossip 或者没有）。走路时记忆里最近 30 秒的 NPC 位置照样全都算，视野里有同名的也一样（按名字或按"视野里那只走得到"去掉，都会把成群同名守卫里被挡住的那只当成视野里那只：审查第 1 条和复审第 1 条），见 `longmove/README.md`。
- 控制台：页头"怪 N 只"包括它，日志里的 id 也能换成它的名字。没有新的日志行。

**代价**（2026-12-08 11:27:45–46 UTC 量的，不重启任何东西）：

- 调用：每人每轮仍是一次 `look`，不多。
- 一次只读 `look`：影牙城堡院子里（队伍没在打，视野里没有 NPC），Owentank 旧参数和新参数各两次：都是 10 个实体（4 个队员、5 个敌对和 1 个中立 creature），回复都是 3673 字符，耗时 29 / 50 / 50 / 48 ms（旧、新、旧、新）。视野里没有 NPC 时什么都不变。
- 城里：友好 NPC 和怪、玩家分最近的 40 个名额。名录里只有带服务角色的固定 NPC（守卫、普通居民不在里面，所以偏少），队伍到过的地方 30 码内最多 12 个、50 码内最多 13 个（铁炉堡）；加上守卫和居民的真实数字现在量不到。一个队员只有在比他更近的单位满 40 个时才会从别人的 look 里掉出去，队员平时站得很近；掉出去时 `seen_by` 少了他，治疗的 `main_seen`（安全站位作废）和法师的后撤点视线（`C3_walk_off_sight`，作废后少退）都按看不见处理。每分钟统计里的 `look_full`（每个人这一分钟有几次每轮 `look` 正好回来 40 个，后面的被截掉了）和 `look_full_npcs_max`（这样的 look 里不是怪的 NPC 最多几个）说明名额是不是被 NPC 占满；重启后在城里看这两项和 `round_ms`（控制台不显示这两项，看 `logs/collector.jsonl`）。
- 采集自己的计算：5 个人各 40 个单位时，`build_record` 加 `sightings.add_round` 一轮不到 1 ms（30 个 NPC 时 0.2 + 1.0 ms，没有 NPC 时 0.3 + 0.9 ms）。

## 队员自己的读条（2026-12-08）

Supervisor（替用户定，msg_93b5c09eaa35）："A：collector 记队友 look 里看到的读条，守护按服务器读条等"。这里只做采集这一半；守护那一半（`busy_until` 跟着服务器的读条走）2026-12-09 做了，见 decide/README.md"读条等待跟着服务器的读条"。

**为什么**：一个角色自己的读条，既不在他自己 look 的 `self` 里，也不在他的 `status` 里，只在队友 look 里他那个实体的 `cast` 里，而且只在他在队友视线里的时候才有（look 只列看得见的单位）。2026-12-08 南海镇实测：Owentank 的 look 里，2.5 码外的 Owenheal 带着 `cast {name: Heal, spell_id 6063, left_ms 2269 → 1770 → 1200 → 707, total_ms 2500, target Owenheal}`（`left_ms` 是读条还剩多久，法术已经在飞时是 0）。守护现在从服务器回 "OK queued" 起按技能的施法时间给自己的读条计时（内存里的 `busy_until`，治疗的 `C0_casting` 这段时间一直等）。被打会推迟读条，读条实际结束得比这晚；而自己读条时、公共冷却过后再发一个施法，会把读条打断。

**规则**（`record.py` 的 `party_sightings`、`_member_cast`）：

- 每个队员多三个字段，只加不改，原有字段的意思不变：
  - `cast`：别的队员的 look 这一轮看到他正在读的条，`{spell_id, name, target, target_pos, left_ms, channel, interruptible, total_ms, viewer, read_ts}`。前七项和怪的 `cast` 一样（`target` 是 `{id, name}` 或 `null`，look 里的 "you" 换成看的那个人；`target_pos` 照抄 look，地面法术才有）。`total_ms` 是整条读条多长。`viewer` 是从谁的 look 里看到的（一个名字；队员的 `seen_by` 是名字列表、怪的 `seen_by` 是 {名字: 码数}，所以这里换了个名字，复审 review-castbar-a-collector 第 2 条）。`read_ts` 是那个人的 look 回复到达的时刻，和他自己那条的 `read_ts` 相同；`left_ms` 从那时算起，读条大约在 `read_ts + left_ms / 1000` 结束。`left_ms` 是 0 表示读条已经读完、法术在飞，照原样记 0。引导法术是 `channel: true`，`left_ms` 是引导还剩多久。没在读条时 `cast` 是 `null`。
  - `cast_seen`：这一轮有没有别的队员的 look 看到他（就是 `seen_by` 不空）。`cast: null` 加 `cast_seen: true` 是没在读条；`cast_seen: false` 是不知道（谁都看不到他），这时 `cast` 也是 `null`。
  - `cast_idle_ts`：这一轮看到他没在读条的那几份 look 里最晚的到达时刻（毫秒，和 `cast.read_ts` 同样精度；没有人看到他没在读，或者那几份 look 都没有到达时刻，就是 `null`）。
- 几个人都看到他在读条时，取最新的那次：`read_ts` 最晚的那个人看到的；`read_ts` 不知道的算最早，一样时按名字排。理由：`left_ms` 是倒计时，被打还会往后推，最新的读数离现在最近；读条是服务器上同一条，和看的人离他多远无关，所以不像怪那样取离得最近的人（怪取最近的人是为了位置准）；不过几个人看到的并不总是一致，见下一条。
- 几个人看到的不一样时，两样都报：`cast` 照旧是看到他在读的那份（最新的），`cast_idle_ts` 是看到他没在读的那份 look 里最晚的到达时刻（毫秒，和 `read_ts` 同样精度；没有就是 `null`）。`cast_idle_ts` 比 `cast.read_ts` 晚，说明读条可能已经读完或被打断，也可能只是那个人这一轮没看到：旧 teamfight 的 look 里，410 对几乎同时的读数有 25 对不一致，其中 12 对"没在读"之后同一条读条照常倒数（8 对在读条刚开始）。怎么判断交给读的人（复审 review-castbar-a-collector 第 1 条和复审跟进第 1–3 条）。
- 他自己的 look 从来不用：look 不列看的人自己（2026-11-30 旧 teamfight 存下的 look 原文 `logs\r11-look-if.json`：Owentank 的 look 列出另外四个队员和一个路人，没有他自己），列了也跳过（和 `seen_by` 同一个循环）。读失败的 look 不算。
- 这个人自己这一轮没读到（`ok: false`）时，`cast`、`cast_seen`、`cast_idle_ts` 照样来自别人的 look，和 `seen_by`、`target` 一样。
- 怪的 `cast` 不变（没有 `total_ms`、`viewer`、`read_ts`）。
- 不多发调用：用的是每轮本来就有的 `look`。

**守护在哪里读**：模块 2 把记录的 `members` 原样放进每个守护文件的 `collected.members`（`common/pipeline.py`），守护的 `Context.me`（`decide/context.py`）就是它自己那一条：自己的读条是 `c.me["cast"]`、`c.me["cast_seen"]`，队友的是 `c.collected[名字]["cast"]`。`c.my` 是模块 2 的指标（`indicators`），里面没有它。2026-12-09 起治疗、法师、骑士的树读它自己的这三项（`decide/trees/shared.py` 的 `follow_cast_bar`）（测试 `common/tests/test_common.py` 的 `Pipeline.test_a_members_cast_bar_reaches_its_guard_as_me_cast`：采集的记录经模块 2 到守护的 `c.me["cast"]`）。

**look 的格式是怎么核对的**：

- 队员实体的 `cast`：上面南海镇的实测；另外桌面上旧 teamfight 的 `logs\mcp-debug.jsonl`（存了 look 原文，2026-12-03 16:55 – 12-08 20:54 UTC）里有 1890 次一个队员在另一个队员的 look 里读条：Owenfrost 的 Fireball、Frostbolt、Polymorph，Owenheal 的 Lesser Heal、Heal、Resurrection，Owenlight 的 Holy Light、Hearthstone 等。字段都是 `channel, interruptible, left_ms, name, spell_id, target {id, name}, total_ms`（实体上另有 `casting`：技能名，记录不用），和 `_cast` 读怪的 `cast` 用的名字一样。例：2026-12-03 16:55:38 Owenheal 的 look 里 Owenfrost 读 Fireball（3140）`left_ms 1799`、`total_ms 3000`、目标 Defias Miner，1.2 秒后 `left_ms 599`。这 1890 次里没有 `left_ms` 为 0 的、没有引导（`channel: true`）、也没有 `target_pos`（那份日志只存回复的前一段），这三种只按工具的字段和南海镇的描述写了测试；也没有一次是看的人自己：看的人的名字从不出现在这些回复（存下的那一段）里。
- 本项目 `logs\`（连 `archive\` 共 31 个文件）里没有 `total_ms`、`left_ms`、`interruptible`：守护和采集的日志不存 look 原文。`r11-look-if.json`（旧 teamfight，2026-11-30）里的玩家实体带 `aggressive, alive, can, difficulty, distance, facing, hp, id, kind, level, name, pos, reaction, roles`，那时没人读条，所以没有 `cast`。
- 2026-12-08 23:50 UTC 的 `data\snapshot.json`（seq 168）里每个队员的字段是 `server, id, ok, error, level, map, zone, pos, hp, power, alive, life, combat, attacked, attackers, auras, status_age_s, target, seen_by, hostile_aoe, read_ts, flying, transport, swimming, breath, transports, bags`，没有 `cast`：以前的采集把它丢掉了。
- 上线后第一次有人读条时核对：记录里他的 `cast` 每轮 `left_ms` 往下走、`total_ms` 不变、`viewer` 是看得见他的人，被打时 `left_ms` 往回跳。

**还不知道**（守护那一半要用）：打的时候一个队员多久会不在任何人的视线里（`cast_seen: false`）。日志里不记 `seen_by`，量不出来；2026-12-08 23:51 UTC 在铁炉堡不打的时候读了 40 份记录，五个人每一份都有人看得见。守护那一半上线后，每个没人看得见的读条在守护日志里有一行 `{"cast_bar": "unseen"}`，可以从那里数。

## 包裹空位（2026-12-07）

用户 2026-12-07："不是删除，是只检查包裹是不是快满了"、"剩4格子"。方案见 `reviews/design-bag-check-20261207.md`。

- **只读**：只调 `inventory`，只留 `slots_free` / `slots_total` 两个数。不卖、不扔、不挪任何东西，也不给谁发消息。
- 多久看一次：每个角色每 `bags_s` 秒（默认 120 秒；2026-12-13 以前 300 秒，wow 指挥官 msg_32e795e65d63 为包裹快满检测改的）一次。一轮最多看一个人，几个人同时到期时轮流来；`inventory` 排在这个人的 `look` 之后。
- 这些时候不看，下一轮再说：
  - 这个人在打或者可能在打：上一份记录里他 `combat` / `attacked`，或者没读到他（`ok: false`）；采集刚启动、还没写出第一份记录时谁都不看。
  - 这个人这一轮要做宽视野 `look`（不让一个人一轮连发四个调用）。
  - 上一轮比截止时间的一半还慢：服务器慢的时候，一次慢的 `inventory` 会让这个人整轮超时，连 `look` 也作废（审查 2026-12-07）。
- 没读到（出错、超时、回复里没有 `slots_free` / `slots_total`）就沿用上次的结果，`bags_s` 秒后再试；每分钟统计的 `bags_failed` 加一。连续失败只在第一次记一行 `{"member", "bags_error", "again_s"}`，之后第一次读到时记一行带 `"recovered": true` 的读数。
- 快满了：空位 ≤ `bags_low_free`（默认 4 格）就是 `low`，否则 `ok`。记录和接口里的 `level` 按现在的阈值算，改了 `bags_low_free` 立刻变；日志里的等级变化要等这个人下次看包裹才记。
- 哪里能看到：
  - 记录里每个队员的 `bags`（见上面"记录格式"）；
  - `GET http://127.0.0.1:8771/api/bags`：`{ok, every_s, low_free, members: {角色: {free, total, level, age_s, drinks, drink_stacks} 或 null}}`；
  - 喝的东西有几瓶（2026-12-08，`collector/drinks.py`）：`drinks` 是那次读到的包里每种水（法师造的 Conjured … Water 各级、商人卖的 Refreshing Spring Water / Ice Cold Milk / Melon Juice / Sweet Nectar / Moonberry Juice / Morning Glory Dew）的瓶数，同名的几叠加起来，没有的不列；回复里没有物品列表时是 `null`。别的物品不记。法师守护用它决定喝哪种水、要不要造水（`decide/trees/mage.py`，Supervisor 2026-12-08 替用户定的"法师回蓝"）；
  - 每种水的物品 id 和每一叠的瓶数（2026-12-08，交水用，`collector/drinks.py` 的 `stacks`）：`drink_stacks` 是 `{水的名字: {"id": 物品 id, "stacks": [每叠几瓶, ...]}}`，按包里的顺序；`id` 取回复里这一项的 `id`（同名的取第一个是正整数的，没有就是 `null`）；回复里没有物品列表时整个是 `null`。法师按这个 id 用 `trade_offer_item` 把水交给牧师、骑士（`decide/trees/mage.py`，默认关），按叠数决定拆叠还是整叠。这个 `id` 是物品模板 id（同名的每一叠一样），依据：2026-11-30 旧 teamfight 的 `inventory` 原文里 Hearthstone 是 6948、Wool Cloth 是 2592（模板 id），旧换装备代码按这个 id `trade_offer_item` 成交过 20 多次；城里人工演练（`docs/trial-water-handoff.md`）再确认一次。
  - `logs/collector.jsonl`：一个人的 `level` 变了才记一行 `{"member", "bags": "low" / "ok", "free", "total", "low_free"}`；第一次读到就是 `ok` 不记。控制台事件栏显示"包裹快满了：只剩 3/50 格"或"包裹又有空位了"，可以按"包裹"筛选。
  - 每分钟统计里的 `bags` 是这一分钟看了几次包裹，`bags_failed` 是其中几次没读到。控制台写成"看包裹 N 次（失败 M）"。
- 2026-12-09 起同一次 `inventory` 回复里的物品清单和装着的包也留下来，写进 `data/party_items.json`（不多调用，记录里仍然只有上面这些；见下面"队员物品"）。

## loot+ 第 0 阶段：尸体窗口（2026-12-09）

设计 `docs/design-loot-plus-20261209.md` 3.6、第 11 节（Supervisor msg_2dcfee364331）和设计审查 `review-lootplus-design-20261209` 第 3、12 条。给 loot+（战后拾取）看尸体，不多发调用：尸体跟着每轮本来就有的 `look` 一起回来。默认关（`loot_window_s` 0）。

**什么时候开**（`runner.py` 的 `window_state`，每轮开始时按上一份记录定）：

- `loot_window_s` 大于 0，**而且全队脱战**：上一份记录里没有人 `combat`、`attacked`（有攻击者），也没有人读不到（`ok: false`，读不到的人可能在打；就是采集器的 `self.fighting` 为空；采集刚启动、还没写出第一份记录时也算不脱战）；
- 并且下面两条至少一条：
  - 最后一份有战斗迹象的记录之后 `loot_window_s` 秒以内（按那一轮的 `ts` 算，含 `loot_window_s` 秒整）。战斗迹象（`record.fight_sign`）：有队员 `combat` 或 `attacked`，或者记录里有怪的目标是队员（`attacking`，包括目标是一个这一轮读不到的队员）。只是读不到不算战斗迹象：不重新计时，只是窗口先关着。采集启动以来没见过战斗迹象就没有这一条；
  - loot+ 按请求开窗：`data/lootplus/corpse_request.json`（只有 loot+ 写，`{"until": epoch 秒, "why": "..."}`），`until` 在将来。每个请求最多管到**文件修改时间** + `REQUEST_MAX_S`（120 秒），`until` 再远也截到那时（设计 3.6；审查 review-lootplus-p0-20261209 第 8 条：战斗中写、脱战后才读到的请求，或者采集重启后再读到的旧文件，都不会重新多给 120 秒）；文件重写一次（修改时间或大小变了）就是一个新请求，从新的修改时间算。文件不存在、不是 JSON 对象、`until` 不是有限的数，都当没有请求；文件正在被替换读不了（PermissionError）时沿用上次读到的，下一轮再读。`loot_window_s` 是 0 时请求也不算。
- **任何人进战斗 / 被打 / 读不到，下一轮的 `look` 立刻恢复 `alive: true`**（保护 a）：那一份记录里有人在打，下一轮的窗口就关了。开战的那一轮本身是按上一份（脱战的）记录定的参数，还是去掉 `alive` 的。

**窗口里每轮的 `look`**：`CORPSE_LOOK_ARGS`，就是 `LOOK_ARGS` 去掉 `alive`（kinds、reaction、limit 40 都不变）。只换每轮的这一个 `look`；宽视野、只看 NPC 的 `look` 不变。

**满 40 个时交替**（保护 b，按每个队员算，我定的规则）：

- 窗口里某个队员去掉 `alive` 的 `look` 回来了 40 个实体（`LOOK_ARGS` 的上限，后面的被截掉了），他下一轮的 `look` 带 `alive: true`；之后他的 `look` 一轮去掉、一轮带上，交替。
- 交替中他某一轮去掉 `alive` 的 `look` 回来不到 40 个，从下一轮起又是每轮都去掉（满了就继续交替）。带 `alive` 的那几轮满不满不算。
- 只管这个队员自己：别人的 `look` 不满 40 就照样每轮去掉 `alive`。
- 窗口一关（有人打、读不到、到时间、`loot_window_s` 改成 0）就忘掉谁在交替；下一个窗口所有人重新从每轮去掉开始。
- `count_full`（每分钟统计的 `look_full`）照常记满 40 的每轮 `look`，窗口里的也算。

**记录里多什么**（`loot_window_s` 是 0 时一样都没有，记录和 loot+ 之前逐字节相同：测试用 1345a3a 的采集器写的记录 `collector/tests/window_off_records.jsonl` 逐行对比）：

- 每个队员 `corpse_view`（`loot_window_s` 大于 0 时**每份记录**都有，审查 review-lootplus-p0-20261209 第 2 条：设计 3.6 按"members 里没有这个键"认旧版本采集器）：这一轮他的 `look` 去掉了 `alive`，而且读回来了（`ok`）。窗口关着的轮、交替中带 `alive` 的那一轮、读不到、超时的人是 `false`。
- 每个队员 `look_full`（同样是 `loot_window_s` 大于 0 时每份记录都有，审查第 7 条）：这一轮他每轮的 `look`（带不带 `alive` 都算）回来了 `LOOK_ARGS` 的上限 40 个，远处的单位被截掉了，这份记录的 `mobs` 可能少了远处的怪（loot+ 3.7 的活怪检查看它）；读不到、超时是 `false`。第一次满 40 的那一轮就是 `true`（`loot_window.alternating` 是这一轮开始前的状态，那时还是空的）。
- `corpses`（只在窗口开着的轮）：所有 `corpse_view` 为 `true` 的人的 `look` 里看到的尸体（`alive: false` 的 creature，和 `alive: false` 的 NPC，敌对的也算：死掉的 NPC 也可能有东西可捡；玩家不算），按 id 合并，离最近的看见者近的在前：

```json
{"id": "17379390963968901123", "entry": 116, "name": "Defias Bandit", "pos": [5.0, 0.0, 0.0], "map": 0,
 "level": 12, "rank": "normal", "loot_owner": "Owentank",
 "can": ["Owenheal"], "looted": ["Owenfrost", "Owentank"], "seen_by": ["Owenfrost", "Owenheal", "Owentank"]}
```

  - `entry` 用 `sightings.entry_of` 从 id 解出（解不出是 `null`）；`name`、`pos`、`level`、`rank`、`loot_owner` 取离它最近的看见者看到的（`loot_owner` 是空字符串时写 `null`：自由拾取下没有主人）；`map` 是那个看见者最近一次 `status` 的地图。
  - `can`：看见者里 `look` 给它 `can` 带 `loot` 的人；`looted`：看到 `looted: true` 的人；`seen_by`：看到它的人（都按名字排）。工具说明："look shows a corpse as lootable (can:['loot']) only while it holds money or an item you can take now"，`can` 是对看的人而言的：第一个人捡完之后还看到 `can` 的人，就是还有自己那份（多份掉落的任务物品）。
  - **没在看的队员不代表尸体没了**：只有 `corpse_view` 为 `true` 的人算数。一个人不在某具尸体的 `seen_by` 里，可能是他这一轮没看（交替、读不到）、被墙挡了（look 按视线过滤）、或者离得太远（40 个名额满了），不是尸体没了，也不是他捡了。交替那一轮所有人都可能是 `false`，`corpses` 是 `[]`。
- `loot_window`（只在窗口开着的轮）：`{"until": 窗口在什么时刻关（epoch 秒；战斗那条和请求那条取晚的）, "by": ["fight"] / ["request"] / ["fight", "request"], "why": 请求的说明或 null, "alternating": [这一轮在交替的队员]}`。

**守护看到的东西不变**：窗口里那一轮记录的其他部分（`mobs`、队员的 `seen_by` / `target` / `cast`、攻击者……）用去掉 `alive: false` 单位之后的 `look` 算（`record.alive_only`），和服务器按 `alive: true` 回的一样；尸体本来也不进 `mobs`（`is_mob` 排除 `alive: false`）。`party_sightings` 也只看到这份去掉了 `alive: false` 的 `look`：死了的队员如果被标成 `alive: false`，窗口里和平时一样看不到他（旧 teamfight `mcp-debug.jsonl` 里 281,213 次队员实体都是 `alive: true`，血量 0 的死人也是）。测试：同一个场景窗口开和关，记录去掉上面四样（`corpses`、`loot_window`、每人的 `corpse_view`、`look_full`）后逐字节相同。视野缓存收到的也是去掉尸体的 `look`（缓存里的尸体仍然只来自宽视野，审查第 12 条：五个人的 `can` 轮流覆盖同一具尸体）。

**代价**：0 次调用。窗口里尸体占 `look` 40 个名额里的几个，远处的活怪可能被挤掉，这就是保护 b 的用处。

**统计**：每分钟统计里有窗口时加 `"loot_window": {"rounds"（窗口开着的轮数）, "corpse_looks"（其中去掉 `alive` 的队员 look 次数）, "full"（其中满 40 的次数）}`。窗口开关不单独记日志行（每场战斗一次太多）。控制台的统计行显示成"尸体窗口开了 N 轮（去掉 alive 的 look M 次，其中满 40 的 K 次）"。

**上线前要在野外实地确认**（离线测试做不了）：带 `reaction` 过滤（`LOOK_ARGS` 里有）的 `look` 会返回尸体（旧日志里的尸体都来自不带 reaction 的 `{"limit": 60}`，实体本身带 `reaction: "hostile"`）；尸体的 `rank` 字段（12-03 的旧日志里尸体还没有 `rank`）。

## 队员物品 `data/party_items.json`（2026-12-09）

设计第 4 节（loot+ 第 0 阶段）和审查第 9 条。每个队员带着什么、任务的收集目标、身上穿的、练过的武器技能，给 loot+ 和 Supervisor 看。

- 只有采集器写，先写临时文件再改名替换（`snapshot.write`，`tries=1`：**只试一次、不睡**），在这一轮读到了新数据或者读失败了时写（不是每轮）。Windows 上目标被别的进程打开着时（例如 `Get-Content -Wait` 盯着它：.NET 打开文件时不带 FileShare.Delete）替换会失败：这时数据留在内存里（`GET /api/party_items` 照样是新的），`ITEMS_HOLD_S`（30 秒）后再试一次，期间不再试（审查 review-lootplus-p0-20261209 第 3 条：以前每轮重试 6 次、睡 0.63 秒，四个开关全关时包裹读数也会这样）；每分钟统计的 `items.write_failed` 记失败的次数。每秒的 `snapshot.json` 不变大。采集重启后从空开始：到期的读数会在头十几轮里读完，在那之前文件里还是重启前的内容，第一次写入后只有已经重新读到的人。
- 交任务计数（2026-12-13，指挥官 msg_b21dfa4eeced）：`quests` 一节多了 `log`（日志里的每个任务：任务号、标题、状态）。每次读到新的任务日志，采集器把它和这个人上一次的读数比：上次是 `complete`、这次不见了，就在 `data/questrate/turnins.jsonl` 记一次交付（`questrate/core.py`，日志行 `questrate`）。统计用 `python3 -m questrate`，见 `questrate/README.md`。
- 格式（`collector/party_items.py`；每一节的 `t` 是读到它的那一轮的 `ts`）：

```json
{"schema": 1, "ts": 1796364240.82, "time": "...", "every_s": {"bags_s": 300, "quests_s": 600, "equip_s": 1800, "skills_s": 21600},
 "members": {"Owentank": {
   "inventory": {"t": 0, "free": 3, "total": 54,
                 "items": [{"id": 6948, "name": "Hearthstone", "count": 1, "quality": 1, "container": "backpack", "slot": 0}],
                 "containers": [{"container": "bag1", "id": 5573, "name": "Green Leather Bag", "size": 8, "free": 1}]},
   "quests": {"t": 0, "collect": [{"quest": 559, "title": "...", "item": 3716, "name": "Murloc Head", "have": 4, "need": 10, "done": false, "status": "incomplete"}],
              "log": [{"quest": 559, "title": "...", "status": "incomplete"}]},
   "equipment": {"t": 0, "slots": {"main_hand": {"id": 2489, "name": "...", "quality": 1, "suffix": null}}},
   "skills": {"t": 0, "weapons": {"Swords": 95}}}}}
```

  - `inventory`：来自包裹读数（`bags_s`，默认每人 300 秒）的同一次 `inventory` 回复，**不多调用**。`items` 是每一叠（`container` 是 backpack / bag1..bag4 / keyring，`slot` 从 0 起；有随机后缀的带 `suffix`，原样照抄）；`containers` 是每个容器（背包和钥匙链没有 `id` / `name`），去掉了容器里重复的物品清单。回复里没有清单时是 `null`。形状按 orca `inv.json`（2026-12-05 真实的 `inventory` 回复）。
  - `quests`：`quest_log` 里每个任务的 `collect` 目标（做满还没交的也在，`done: true`；杀怪、物体、探索目标不留）。
  - `equipment`：`equipment` 的 `slots`，每个栏位 `{id, name, quality, suffix}`（空栏位没有）。
  - `skills`：`skills` 里练过的武器技能（`value` > 0；名字表 `WEAPON_SKILLS` 取自 orca `gear_optimizer.py`：Axes、Two-Handed Axes、Bows、Guns、Maces、Two-Handed Maces、Polearms、Swords、Two-Handed Swords、Staves、Fist Weapons、Daggers、Thrown、Crossbows、Wands）。
  - 还没读到过的人是 `{}`，某一节没读到过就没有那一节。
  - 读失败（设计第 4 节，审查第 4 条）：那一节沿用上次的读数，`t` 不变，另加 `err_t`（失败的那一轮的 `ts`）和 `error`（原因，最多 200 字）；从没读成功过的一节是 `{"t": null, "err_t", "error"}`。下一次读成功时整节换成新读数（没有 `err_t` / `error`）。包裹读数失败时 `inventory` 一节也这样。
- 新读数（`quest_log` / `equipment` / `skills`，`read_one` 的键 `qlog` / `equip` / `skills`，和只看 NPC 的 `quest` 分开）：每人每 `quests_s` / `equip_s` / `skills_s` 秒一次（0 = 不读，默认都是 0），规则照包裹读数（`items_due`）：
  - 一轮最多读一次（三种里的一种、一个人）；几个人同时到期轮流来，三种都到期时也轮流（`qlog` → `equip` → `skills`）；提前半个 `poll_s` 也算到期。
  - 不读：在打或可能在打的人（上一份记录里 `combat` / `attacked` / 读不到；采集刚启动时谁都不读）、上一次读还没回来的人、这一轮已经有别的额外读取的人（宽视野、只看 NPC、包裹；见上面"每轮读什么"：一人一轮最多一个）、上一轮比截止时间的一半还慢之后。
  - 退避时和别的额外读取一起放慢；它们的 "Too many open files" / 502 也开始退避。
  - 排在这个人的 `look` 和 `status` 后面，和它们在同一串调用里（同一个截止时间）。
  - 读失败：
    - 回了错误、回复不是工具给的那个列表、`ok: false`：沿用上次的结果（文件里那一节加 `err_t` / `error`），这个周期（`quests_s` / `equip_s` / `skills_s`）后再试；这一轮的记录和这个人的 `look` 不受影响（他不算读取失败）。
    - 没发出去（这个人前面的调用失败了，例如会话在 `look` 时断了）、超时，或者回的错误说后端喘不过气（`BACKOFF_ERRORS`：Too many open files、502；Supervisor msg_5289e755c625，审查 review-lootplus-p0-followup-20261209 低 2：不是这次读取的问题）：`min(周期, ITEMS_LOST_S)` 秒后再试（`ITEMS_LOST_S` 60 秒；审查第 5 条：`skills_s` 是 6 小时，刚启动那一轮断一次会话就 6 小时没有武器技能），不等满一个周期。**超时的那一轮这个人整轮都算超时**（审查第 6 条）：他的调用都在同一个线程里串着发，新读数慢到超过截止时间时，已经回来的 `look` 也一起作废，记录里他是 `ok: false`（`timeout: …`），下一轮他还在 `waiting`，和任何一个慢调用一样。
    - 连续失败只在第一次记一行 `{"member", "items_error", "read": 工具名, "again_s": 几秒后再试}`，之后第一次读到时记 `{"member", "items": 工具名, "recovered": true}`。控制台显示成"Owenheal 读不了任务日志：…（60 秒后再试，沿用上次的读数）"和"Owenheal 又能读任务日志了"（不是关键事件）。
  - 耗时（审查 review-lootplus-p0-20261209 用旧 teamfight 的 `mcp-debug.jsonl` 量的，2026-12-03 至 12-08 成功的调用，"Too many open files" 那一阵之前；中位 / p99 / 最慢）：`look` 52 / 111 / 1,061 ms（219,799 次），`status` 90 / 159 / 1,105 ms（122,037 次），`quest_log` 56 / 114 / 401 ms（9,204 次），`equipment` 83 / 117 / 172 ms（143 次），`skills` 93 / 148 / 148 ms（87 次），`inventory` 54 / 112 / 116 ms（231 次）。`look` + `status` + 一个新读数一般在 0.3 秒以内，离 2 秒的截止时间很远；这是设计 8.1 要的耗时测量的初值，上线后看每分钟统计的 `round_ms_max` 再确认。
  - 每分钟统计里有这些读数时加 `"items": {"reads", "failed", "write_failed"}`；`calls_per_s` 也算上它们。控制台的统计行显示成"读任务日志 / 装备 / 技能 N 次（失败 M）"，设置行和启动行显示 `loot_window_s` / `quests_s` / `equip_s` / `skills_s`。
- 调用量（设计第 6 节）：`quest_log` 5 人 / 600 秒、`equipment` 5 / 1800 秒、`skills` 5 / 6 小时，约每天 980 次，0.011 次/秒。
- 接口 `GET http://127.0.0.1:8771/api/party_items`（只读，只听本机，和别的接口一样查 Host）：`{ok, schema, every_s, written_ts（文件最后一次写入的时刻，还没写过是 null）, members: {角色: {inventory, quests, equipment, skills}}}`，内容和文件一样（文件写不进去时这里也是新的），每一节另带 `age_s`（从没读成功过的一节是 null）。

## 视野缓存（`sightings.py`、`sightings_http.py`、`sightings.html`）

用户 2026-12-05："每秒扫描一次，把看到的所有怪物，矿石，宝箱等等，记录到一个缓存中，保留最近10分钟看到的，可以通过名称来检索，返回结果带坐标，以及状态"；"直接放在内存中，不放json，不放Redis，但是，要做一个展示界面，能查看，那时间先后倒序查看，要把物品种类聚合成下拉，可以根据下拉选择查看"。

- 10 分钟缓存只在采集进程的内存里，不写文件，也不用 Redis；采集重启就清空。超过 10 分钟没再看到的条目自动删掉，最多保留 20000 条。固定 NPC 另外记一份名录，内存和文件都有（2026-12-05 起，见下面"2026-12-05 加的"）。
- 来源：每个人每轮的 look（活着的怪，敌对、中立、友好都算；2026-12-08 起也有 NPC，敌对、中立、友好都进缓存，记录只把敌对的、和目标是正在战斗的队员的中立 NPC 当怪），加上每轮轮到一个人的宽视野 look（`WIDE_LOOK_ARGS`：物件、NPC、尸体，即草药、矿、宝箱、任务物品等）。5 个人轮流，每人每 5 秒一次，每秒多 1 次调用。宽视野只进缓存，记录里的 `mobs` 和队员数据不受影响，守护看到的东西不变。
- 按 id 合并：每只刷出来的怪、每个物件一条，尸体和活着时是同一个 id。同一轮几个人都看到时，用离得最近的人看到的位置和状态；记下首次和最后看到的时间、谁看到的、离他几码。状态是最后一次看到时的样子：没再看到可能是走开了、被墙挡了，也可能已经被打死或采走。
- 类别（页面第一个下拉）：敌对怪、中立怪、尸体、任务物品（闪光）、草药、矿、宝箱 / 可开启（`go_type` 3 或能拾取）、其他物件、NPC / 友好。名称（第二个下拉）按名字聚合，带个数。同名的不合并：每个个体一行，页面的「个体编号」列是 id 末尾的刷新序号（低 24 位），用来区分同名的不同个体（例如奥伯丁的 9 个 Auberdine Sentinel，种类编号都是 6086）；用户 2026-12-05 选的"不合并，加编号区别"。
- 种类编号 `entry` 从 id 里解出（高 16 位 `F130` 是怪、`F110` 是物件，接下来 24 位就是编号；2026-12-05 用 Mo'grosh Ogre 1178、Raging Reef Crawler 2236、Briarthorn 1621、Terenthis 3693 核对过）。工具说明把 id 写成不透明的，服务器改了就可能解不出来，那时是 `null`。
- 网页和接口：采集启动时在 `127.0.0.1:<sightings_port>`（`config.json`，默认 8771，0 = 整个功能关闭）开一个只读的 HTTP 服务，只监听本机。每个请求的 `Host` 头必须是 `127.0.0.1:<端口>` 或 `localhost:<端口>`，否则回 403 `{"error": "unexpected Host"}`（2026-12-09，审查 review-lootplus-p0-20261209 第 10 条：防 DNS rebinding，别的网页把自己的域名解析到 127.0.0.1 也读不到背包、任务、装备；做法和长途移动的 8772 一样）。控制台的视野缓存窗口（`http://127.0.0.1:<端口>/`，页面里的请求都是相对路径）、长途移动（`http://127.0.0.1:<端口>`）和照下面例子用的 curl 都不受影响；用别的名字（计算机名、192.168.x.x）访问会被拒。控制台的「视野缓存」按钮打开这个页面；Agent 也可以直接调接口：
  - `GET /api/sightings?category=&name=（名称片段，不分大小写）&exact=（完整名称）&alive=1|0&sort=last|first&limit=500&near=<角色名>`：按最后看到（或首次看到）倒序；`near` 给出离那个角色现在多远。
  - `GET /api/names?category=`、`GET /api/categories`、`GET /api/health`。
  - 例：`curl "http://127.0.0.1:8771/api/sightings?name=briar"`。
- 端口被占用时记一条 `sightings_http_error`，采集照常；缓存出错时记 `sightings_error`（第 1、10 次和之后每 60 次），这一轮的记录照常写。

### 2026-12-05 加的（给 orca Supervisor 的子 agent 用；方案见 `reviews/sightings-optimization-proposal-20261205.md`）

用户确认（经 Supervisor 转达）："可以保存到文件，也要在内存中，加速查询，其他的你自行判断"。所有新东西都是加参数、加字段、加接口，不带新参数时旧接口的回答和以前一样（API 冻结：端口不变、只加不改）。

- **精简输出**：`compact=1` 只回 `id, name, entry, category, pos, zone, level, alive, hp_pct, roles, age_s, near_yd, source, marker_hint`（空的不回）；`summary=1` 按名字一行：数量、活着几个、来源计数、`pick`（有 `near` 时是离那个角色最近的一只，否则是最新看到的一只，精简格式）；`fields=a,b` 自己挑字段（顶层或 state 里的都行）。回答的 JSON 不再带多余空格。实测（Deadmines 附近 71 条）：10 条完整 6183 字符，精简 2019；全部完整 42231 字符，`summary` 5495。
- **按种类编号查**：`entry=1178,1621`（`quest_log` 里击杀 / 物体目标给的就是这个号）；`role=questgiver` 按 NPC 角色查。
- **固定 NPC 名录**（`atlas.py`）：有服务角色（除 `gossip` 以外的任何 role）或头上有任务标记的 NPC，除了进 10 分钟缓存，还记进名录：内存里一份给查询用，`data/atlas.json` 一份跨重启保存。同一种类编号、同一张地图、30 码以内算同一个 NPC（会走动的也只记一条）；记最后看到的位置、roles、等级、首次 / 最后看到的时间、几轮看到、各人看到的任务标记。写文件由后台线程做：有新 NPC、挪了 5 码以上、roles 或名字变了、任务标记变了、或者离上次存过 5 分钟又看到时才写，最多 10 秒一次；先写临时文件再替换。文件读不了时改名留作 `atlas.json.bak-<时间>`，名录从空开始。这一条改变了用户原来"只放内存、不放 json"的决定，只对固定 NPC；10 分钟缓存仍只在内存里。
  - 查询：`/api/sightings?...&atlas=1` 在 10 分钟缓存之外再加上名录里现在不在缓存里的 NPC；`atlas=only` 或 `/api/atlas?...` 只查名录。每条都带 `source`（`cache` / `atlas`）和 `age_s`。
- **任务标记只作提示**（用户意见："能不能交，不该由视野缓存来判断"）：新字段 `marker_hint: {角色: {"marker", "seen_t"}}`，每个人看到的标记和时间各记一条，原样照抄 look。缓存不推断 completable / available；能不能交由子 agent 对具体角色用 `interact`（quests_completable）或 `quest_log` 的 complete 状态判断。旧的 `state.quest_status`（最后看到它的那个人的标记）留给页面，精简和汇总输出里不放。
- **地图换算**（`mapcoord.py`，数据是 `data/coords-1.12.1/coords/out/zone_bounds.csv`，1.12.1 客户端的 WorldMapArea 矩形）：`/api/mapcoord?zone=Westfall&x=56.6&y=52.7` → 世界坐标（`zone` 写名字或 area id）；`/api/mappct?map=0&x=..&y=..` 或 `?near=<角色>` → 所在区域和百分比（矩形重叠时 `candidates` 里列出全部：`?near=` 时角色 status 里的区域排第一，没有 near 时可以加 `&zone=<区域>` 指定；否则按面积从小到大。`zone` 是第一个，`zone_by` 说明怎么选的：`status zone` 或 `smallest`。2026-12-06 实测 Tranquil Gardens 落在 Deadwind Pass 更小的矩形里，游戏里是 Duskwood，所以改成先认 status 的区域）。用游戏里核对过百分比的飞行管理员测过：哨兵岭（Thor）、奥伯丁、十字路口，误差都在 15 码以内。
- 参数错（`entry` 不是数字、没有这个区域、缺 x / y、`near` 的角色现在没有位置）回 400 和 `{"error"}`。
- `/api/health` 多了 `atlas`：条数、文件路径、上次写入时间、读写错误。

给子 agent 的用法（越短越好）：
- 找东西：`/api/sightings?name=sven&atlas=1&summary=1&near=Owenheal`
- 按任务目标找：`/api/sightings?entry=1178,1621&summary=1&near=Owenheal`
- 列出附近的任务 NPC：`/api/atlas?role=questgiver&summary=1&near=Owenheal`
- 附近谁有任务可接、对哪几个人可接：`/api/quests/givers?near=Owenheal&max_age_s=900`（见下面"任务 NPC"）
- 地图百分比换坐标：`/api/mapcoord?zone=Duskwood&x=45.2&y=67.8`

2026-12-06 加的（只加不改）：`/api/party` 返回模块 2 最近写给守护的赶路不还手（`travel`）和大撤退（`retreat`，`routes` 只给每人剩几个点）状态，以及 `pause_moves`：为 true 时守护正在带五个人沿来路撤退，子 agent 不要再给他们发 `move_to`。读的是 `data/guards/` 里最新的那个文件（五个文件里这两项相同），`age_s` 是它的年龄；模块 2 没在跑时 `ok` 为 false。

## 任务 NPC（2026-12-08）

Supervisor（替用户定）："今天交任务慢，一个大原因是找任务 NPC 太费时间。南海镇花了 30 多分钟，一个个去问 NPC。……请做：1）采集在每次 look 时，把每个 questgiver 对每个成员的 quest_status 记进视野缓存，带时间戳。2）新加 GET /api/quests/givers?zone=&near=&status=available 接口……只读，不改守护。"

**为什么覆盖率低**（2026-12-08 在线的 8771 和 `data/atlas.json` 上数的）：

- "664 个 NPC 里只有 13 个有 quest_status"数的是 `state.quest_status`：`/api/sightings?atlas=1&category=npc` 是缓存 43 + 名录 621 = 664 条，名录里的条目从来不带 `state.quest_status`（它只是离得最近那个人的标记，名录不存），精简和汇总输出也不放它。按 `marker_hint` 数：名录 454 个任务 NPC 全都有，缓存 13 个任务 NPC 也全都有。
- 真正的缺口是"每个人"和"新不新"：名录里 454 个任务 NPC 只有 391 个五个人的标记都有，20 / 15 / 12 / 16 个只有 1 / 2 / 3 / 4 个人的；标记年龄中位数 5.1 小时，最老 52 小时。缓存里南海镇 13 个任务 NPC 有 9 个只有 Owenlight 一个人的标记（570–600 秒前）；名录里同一批 NPC 别人的标记是 40–70 分钟前的（Chef Jessen：三个人 3 分钟前，两个人 52 分钟前）。
- 原因：NPC（`kind npc`）只有宽视野 `look` 会带回来，而宽视野一轮只轮到一个人（每人每 5 轮一次），40 个名额还要分给物件、怪和尸体；每轮的 `look` 只取 creature / player，没有 NPC（它也不能改，守护的记录靠它；同一天后来还是加上了 NPC，见上面"敌对 NPC 也是怪"）。另外名录只记离得最近那个人的标记：同一轮有两个人看到同一个 NPC 时，远的那个人的标记只进了 10 分钟缓存，没进名录。
- 也没有一个接口能直接问"哪里有对谁可接的任务"：要把 664 条的 `marker_hint` 一条条翻。

**改了什么**：

- 只看 NPC 的 `look`（`runner.py` 的 `QUEST_LOOK_ARGS = {"kinds": ["npc"], "limit": 40}`，不限 reaction，敌对 NPC 也在里面）：每轮给两个人（`QUEST_PER_ROUND`），等的轮数最多的先来：从这个人上一次只看 NPC 的 `look` 算起，他之后因为在打或没读到被跳过的话，从最后一次被跳过算起（2026-12-08 复审：不然刚打完回来的人排最前，一直在走路的人要等 4–5 轮）；等得一样久时，下一轮要做宽视野的人先来（他下一轮发不了），再按队伍顺序；从没看过的排最前。按轮数排，不按秒数排：一轮慢不会打乱顺序。每人两次之间至少隔 `quest_look_s` 秒（默认 2 秒，0 = 不看；提前半个 `poll_s` 也算，所以实际最短 1.5 秒）。5 个人时，不在打的人每人最多隔 3 轮一次（平时 2 或 3 轮），别人刚打完回来时也一样，走路时也一样。40 个名额全给 NPC（商人、训练师、卫兵、任务 NPC、敌对 NPC……），所以这个人周围最近的 40 个 NPC 每两三秒都有一份他自己的标记。
- 跳过：上一份记录里在打（`combat` / `attacked`）或没读到（`ok: false`）的人、采集刚启动还没写出第一份记录时的所有人、上一次读还没回来的人、这一轮做宽视野 `look` 的人（不让一个人一轮连发四个调用）。看包裹的人从其余的人里挑；只有两三个人时没有“其余的人”，包裹到期的那个人这一轮先看包裹，他的只看 NPC 的 `look` 推到下一轮。上一轮很慢时照样发（和宽视野一样；包裹那样慢轮次后不发，预警就会断）。它排在这个人的 `look` 和 `status` 后面：它出错丢掉会话时，这一轮的 `status` 已经读到了。
- 只进视野缓存和名录，和宽视野带回来的一样：每个 NPC 一条，带 `kind`、`reaction`、位置、`last_seen`。记录（`data/snapshot.json`）、`LOOK_ARGS`、守护看到的东西都不变（这次改动本身；敌对 NPC 后来经每轮的 `look` 进了记录，见"敌对 NPC 也是怪"）。`sightings_port` 为 0 时也不看（没人读）。
- **敌对 NPC 的预警**（Supervisor 2026-12-08，10:15 Tarren Mill Deathguard（55 级敌对 NPC）在长途移动的路上打死了坦克和治疗：宽视野 10:14:58 才第一次看到它们，那时队伍已经走进去了；每轮的记录 `look` 里没有 NPC）：这个只看 NPC 的 `look` 也是敌对 NPC 的预警。不在打的人每人至少每 5 秒一次：间隔最多 3 轮，连着三轮加起来不超过 5 秒（平均 1.67 秒一轮）就在 5 秒以内；连着三轮的 `round_ms` 都在 1.37 秒以上，或者一轮超时（2 秒截止加 0.3 秒间隔）再加两轮 1.35 秒以上，才会超过。今天 1 秒以上的轮次很少（每分钟最慢一轮的 p99 是 1.18 秒）。用 `quest_due` 本身模拟 2 万轮（成员随机没读到 0–40%，慢轮次 0–10%）：最长间隔都是 3 轮，最长 3.8 秒（没有慢轮次）、4.5 秒（3%）、5.0 秒（10%）。敌对 NPC 进缓存的 `npc` 类，longmove 的危险检查（`/api/sightings?category=npc&alive=1&atlas=1`）就能读到。
- 名录里每个人的标记都记：远的那个人的标记也写进名录，位置和状态仍用最近那个人看到的。
- 标记的格式不变：`marker_hint: {角色: {"marker", "seen_t"}}`。一个人再看到时（接了任务、交了任务、标记变了）就用新的标记和时间替换他原来那条；`seen_t` 是他最后一次看到的时刻，接口里换算成 `age_s`。会走动的 NPC 两次被看到隔了 30 码以上时，名录里会有两条同 id 的记录（名录本身不改），接口把它们当一个 NPC，每个人取最新的那条标记（见下面）。
- 负载：默认 5 个人、1 秒一轮时每轮多 2 次调用，模拟是每秒多 1.9 次（今天是每秒约 11 次：5 次 `look` + 5 次 `status` + 1 次宽视野 + 包裹，变成约 13 次）；在打的人不算，实际会少一点。一轮里连发三个调用的人从 1 个（宽视野）变成 3 个；一轮要等最慢的人，一个人的只看 NPC 的 `look` 拖过截止时间时，他这一轮的 `look` 和 `status` 也作废。上线后拿每分钟统计和今天比（2026-12-08 00:00–11:07，旧代码，667 分钟）：`round_ms_avg` 中位数 213 ms、p90 247 ms；`round_ms_max` 中位数 311 ms、p90 382 ms、p99 1176 ms、最大 2001 ms；39991 轮里超时 30 次。超时明显变多时，再考虑让 `look` 和 `status` 不等后面的调用就进记录。`quest_look_s` 调大会少看（例如 5：每人约每 5–6 秒一次，预警就不到 5 秒了）。

**接口** `GET http://127.0.0.1:8771/api/quests/givers`（只读，只加不改；不带它时其他接口的回答不变）：

| 参数 | 说明 |
|---|---|
| `status` | 默认 `available`（黄色 !，现在能接）；可以写多个，逗号分开：`available,completable`。可选值 `available`、`completable`（黄色 ?，可以交）、`accepted`（灰色 ?，任务在身上）、`unavailable`（灰色 !，等级不够等）、`none` |
| `member` | 只算这个人的标记（不分大小写；不是队员回 400） |
| `zone` | 区域名，完整名称，不分大小写，例如 `Hillsbrad%20Foothills`（看到它的那个人当时 status 里的区域） |
| `map` | 地图编号（0 东部王国，1 卡利姆多……） |
| `near` | `x,y` 或 `x,y,z`（世界坐标），或者一个角色名（他现在的位置，没给 `map` 时只看他所在的地图）：按平面距离从近到远排，每条带 `near_yd`。给坐标时最好也给 `map`，否则别的大陆上的 NPC 也会按坐标算距离 |
| `radius_yd` | 只要 `near` 这么多码以内的（要和 `near` 一起用） |
| `max_age_s` | 比这更早的标记不算（例如 `900`：只信 15 分钟内看到的） |
| `limit` | 默认 500，最多 5000 |

- 来源是 10 分钟缓存和名录合在一起，一个 NPC 一条：名录里同一张地图上同一个 id 的几条记录（走动的 NPC，例如今天名录里的 Watcher Ladimore、Crier Goodman）先合成一条，位置等字段用最后看到的那条，每个人的标记取最新的；缓存条目和名录记录同一个 id 就是同一个 NPC，id 不同时再按名录自己的规则（同一种类编号、同一张地图、30 码以内：服务器重启后 id 变了的 NPC）。合上的用缓存的字段（`source: "cache"`），每个人的标记取两边更新的那条；缓存里没有的名录记录单独一条（`source: "atlas"`）。离得最近那个人的 `state.quest_status` 有没有都不影响：每个人自己的标记都算。
- 只列出至少一个人的标记符合 `status` 的 NPC。没有 `near` 时按最后看到的时间从新到旧排。
- 每条：`name, entry, id, pos, map, zone, roles, source, age_s`（离任何人最后看到它多少秒）、`members`（标记符合的人，按名字排）、`markers: {角色: {marker, age_s}}`（所有算数的标记，符合不符合都列；`member` 和 `max_age_s` 去掉的不列）、有 `near` 时的 `near_yd`。回答 `{now, status, total, count, items}`。
- 参数错（`status` 不在上面几种里、`map` / `limit` 不是整数、`near` 不是两三个数也不是队员、角色现在没有位置、`radius_yd` / `max_age_s` 不是非负数、只给 `radius_yd` 没给 `near`）回 400 和 `{"error"}`。
- 标记仍然只是提示：`available` 是那个人当时看到的黄色 !，`age_s` 秒前；能不能接、接哪个，仍由子 agent 对具体角色 `interact` 判断。
- 例：`/api/quests/givers?near=Owenheal&max_age_s=900`；`/api/quests/givers?zone=Hillsbrad%20Foothills&status=available,completable`；`/api/quests/givers?member=Owenfrost&near=-850,-540&map=0&radius_yd=150`。

## 怪物目标追踪 `logs/mobtrace.jsonl`（2026-12-11）

Supervisor msg_3430340156c4 D（只加日志，不改行为）：2026-12-11 07:04–07:06 诺莫瑞根，Owenblade 和 Owenlight 每 1–3 秒在"协助坦克"和"打 Owenheal 身上那只怪"之间来回切换，两个人在同一轮切（盗贼 C3_protect_healer：怪的目标是治疗、`attacking` 有值、有位置；骑士 rescue：目标 id 是治疗或 `attacking` 是治疗，有位置）。采集器以前不留每轮的怪物记录，事后看不出是哪个字段在闪。现在（`collector/mobtrace.py`）：

- **只在战斗轮写**（`fight_round`）：有队员在战斗中或被打（`record.fight_sign`），或记录里有怪在打队员，或记录里任何一只怪有目标。每轮一行，写在快照之后。
- 一行的内容（除了下一条说的标记，全部取自这一轮的记录，字段名同记录）：`t`（这一轮的 UTC 时间）、`ts`、`seq`；`mobs`：记录里每只怪的 `id`、`name`、`target`（look 目标的 id，没有是 null）、`target_name`（目标是队员时才有：队员名）、`attacking`（记录里的值：它在打的队员或 null）、`pos`（记录里有没有它的位置：true / false）、`hp_pct`、`seen_by`（这一轮哪些队员的 look 看到它，按名字排序）、`nearest`（记录用的是谁的那份 look：`target` / `attacking` / `pos` 都出自这个人看到的）；`members`：每个队员的 `combat`、`attacked`、`attackers`（记录里攻击者的 id）、`unseen`（其中只有它自己的 status 里有、谁的 look 都看不到的），这一轮读不到它时多一项 `ok: false`。
- **怪身上的标记**（审查 review-spot-trail-cd-20261211 第 4 条）：有守护给它做了标记时，这只怪多一项 `marks`：`{种类: 还剩几秒}`（sheep / gouge / stun / dot / focus，按这一轮的 `ts` 算）。盗贼的 `protect_plan`（`decide/trees/rogue.py`）和骑士的 `rescue_target`（`decide/trees/paladin.py`）都跳过睡着的怪（`S.asleep`：sheep / gouge 标记），而标记不在记录里，追踪里不闪时就看这一项。只读：快照旁边的 `data/marks/<角色>.json`（在线守护写的那个目录，不读演练守护的 `data/marks-dry/`），和守护一样合并（`decide/marks.py` 的 `read_all`：同一种标记几个人都写了取最晚的到期时间，已经过期的不要）。有标记文件用不了时这一行多一项 `marks_error`（哪个文件、为什么，其他文件照用）；整个读取出错时 `marks_error` 是出错原因、这一行没有 `marks`。读标记出错不影响这一行，也不影响这一轮。
- **哪些怪写进这一行**（审查 review-spot-trail-cd-20261211 第 5 条）：记录里是 100 码内所有的怪（城外常有几十只，兔子也算）；追踪只写有目标、在打队员、有标记、或离任何一个队员 50 码以内（`NEAR_YD`；看到它的人报的距离，或队员的位置和它的位置，看不到它的队员也算）的怪，远处闲着的不写，这一行多一项 `far_mobs`（没写的有几只）。是不是战斗轮（`fight_round`）仍按记录里所有的怪判断。
- 量：一只怪约 150–200 字节，一行约 450 字节加每只怪的那份。2026-12-11 08:43–08:47 在湿地被动读了 229 轮 live 快照（只读，其中 64 轮是战斗轮）：记录里平均 10 只怪、最多 18 只；以前的写法（每只都写）战斗轮一行平均 2.5 KB、最长 3.8 KB，每秒一轮时每小时战斗约 8.5 MB；现在平均每行 1.8 只怪、0.86 KB、最长 1.2 KB，约 2.9 MB / 小时。最坏是 38 只怪都在 50 码内或都在打（副本里一大群），和以前一样约 6.2 KB 一行、约 22 MB / 小时。
- 文件超过 50 MB（`MAX_BYTES`，以前 20 MB）就改名为 `mobtrace.1.jsonl`（再早的那个丢掉），接着写新文件：最多留两份（约 100 MB），刚改完名时只剩 50 MB 的那一份。能留多久（战斗时间，不是钟点）：按上面的样本至少约 17 小时、最多约 34 小时；最坏的一大群至少约 2.2 小时、最多约 4.5 小时（以前 20 MB 时：样本约 2.4–4.7 小时，最坏约 0.9–1.8 小时）。改名失败（别的程序正开着文件）下一行再试，这一行照写。
- **写失败不影响这一轮**：`Trace.write` 兜住所有异常，记录、快照、统计照常；每分钟统计里多 `mobtrace: {"lines", "failed", "error"}`（这一分钟写了几行、失败几次、最后一次失败的原因；这一分钟没有战斗轮时没有这一项）。控制台统计行加"，怪物目标追踪 N 行（写入失败 K 次：原因）"。控制台不读这个文件（`heal-guard-app/main.js` 只读各模块自己的日志和 `EXTRA_LOGS`）。
- 读：`python scripts/mobtrace.py --since 2026-12-11T07:04 --until 2026-12-11T07:06 [--mob <id 或名字的一部分>] [--member Owenheal] [--logs <目录>]`：先读 `mobtrace.jsonl` 再读 `mobtrace.1.jsonl`（审查 review-spot-trail-cd-20261211 第 6 条：两次读之间正好改名时，刚读的当前文件就是改名后的 `.1`，不会漏掉；`.1` 在读的过程中变了，两份都重读，最多 3 次，同一轮的行只列一次），每只怪一段、每轮一行：时间、目标（队员写名字）、`attacking`、有没有位置、血量、谁看到、`nearest`、标记（种类和剩余秒数），和上一轮不同的字段后面打 `*`（标记只比种类，秒数每轮都变），中间有一轮这一行里没有它时（记录里没有它，或它在远处闲着、没写）写一行"(not in this round's line)"，每段最后数每个字段变了几次；有 `marks_error` 的轮次在开头数一下；`--member` 另列这个队员每轮的 `combat` / `attacked` / 攻击者，不给 `--mob` 时只列打过或盯过它的怪。

## Orca 会话注册、静止检测和包裹快满（2026-12-13，wow 指挥官 msg_67bb4cbac3b0、msg_de7aeecb0fca、msg_047cc16917c9、msg_23e599596ca3）

采集进程里登记 Orca 会话（`orca.py`），出事时直接发 orca 消息给它们；第一种事件是有人站着不动（`idle.py`）。接口在视野缓存的 HTTP 服务上（只绑 127.0.0.1，`sightings_port`，默认 8771），代码里不预设任何会话。

- **注册**：`POST /api/orca/register {"handle": "term_<uuid>", "role": "commander|navigator|lizard|supervisor", "events": ["idle","grind","longmove","bags","blind"] 或 ["all"]（默认，包括 bags、blind）}`；同一个 handle 再注册是替换（回答 `updated: true`）；最多 16 个。`DELETE /api/orca/register/<handle>` 注销，`GET /api/orca/sessions` 列出（每个会话的 `send`：`fails`、`until`（退避到的时刻）、`dropped`、`last`（上次发送的时间、成功与否、message_id 或错误））。存在 `data/orca_sessions.json`，采集重启后照用。
- **命令行**（走上面的 HTTP，采集要在运行）：`python3 -m collector.orca register <handle> <role> [--events idle,grind,bags]`、`unregister <handle>`、`list`、`notify <event> <text> [--role R] [--subject S]`。
- **发送**：`POST /api/orca/notify {"event", "text", "role"?, "subject"?}` 发给收这个事件（或 all）的会话，role 给了只发这个角色。后台线程排队（最多 64 条），每条 `orca orchestration send --to <handle> --type status --subject … --body-file <临时文件>`：参数列表、不经 shell，正文放文件里（正文里的 `--` 不会被当成参数），主题开头的 `-` 换成全角，最长 80 字；不带 `--from`。失败后这个会话退避 60 秒，每再失败一次翻倍，最多 900 秒；退避期间的消息直接丢掉、计数（`dropped`），不重试。日志：`orca`（register / unregister）、`orca_send`（ok / failed / dropped）、`orca_error`。
- **写接口的来源检查**（review-524fae4 第 1 条，blocker）：所有 POST / DELETE 带 `Origin` 且不是 `http://127.0.0.1:<端口>` / `http://localhost:<端口>` 回 403，POST 的 `Content-Type` 不是 `application/json` 回 415（本机浏览器里的网页不能再跨站发 text/plain 过来）。命令行、grind、控制台主进程都发 JSON、不带 Origin。GET 不变。
- **来源标记**（wow 指挥官 msg_4aadfe710fe6）：采集发的每条消息正文开头固定加「【采集自动通知】」（模拟消息是「【采集自动通知·模拟】」），去不掉。原因：采集从启动控制台的 shell 继承了 `ORCA_TERMINAL_HANDLE`，收件人看到的发件人是那个终端。
- **指定会话**：`/api/orca/notify` 多一个可选的 `handle`：只发给这一个已注册的会话（不管它订阅了哪些事件）；没注册回 404，格式不对回 400。
- **模拟消息**（控制台「会话」栏的「发送模拟消息」/「发给全部订阅者」，wow 指挥官 msg_4aadfe710fe6）：`POST /api/orca/notify {"event", "text", "subject"?, "handle"?, "simulate": true}`：当场依次发送、每个会话一个结果 `{"results": [{handle, ok, message_id?, t, error?}]}`（不进发送队列）。不占静止 / 包裹的共享限频；同一会话 10 秒内只发一条（`SIM_GAP_S`），在退避中的会话不发、写明原因；发送成败照常算进它的退避。日志 `orca_send` 带 `"simulate": true`。
- **发送的细节**（review-524fae4 第 2、3、8、9 条）：轮到发送时再查一次：会话已注销就不发；它在排队之后进了退避（前一条失败）也不发、算丢弃（`{"orca_send": "dropped", "why": "backoff" / "unregistered"}`），一次故障只试一次。发送状态都在锁里改，注销时一起删，再注册从头算。超时杀掉的 orca 进程会回收。采集退出时还在队列里的消息记一行 `{"orca_send": "dropped", "why": "close", "count"}`。`sightings_port` 为 0 时发送线程也照样启动。注册 / 注销写文件失败时内存里也不改（回 `ok: false`）；`data/orca_sessions.json` 里有一条坏记录只跳过那一条；整个文件不是 JSON 时先留一份 `.bad` 再当作空。DELETE 的 handle 格式不对回 400。`subject` 要是字符串。
- **grind**：`--notify-role commander`（可以给多个）停下时经 `/api/orca/notify` 发 `grind` 事件；原来的 `--notify <handle>` 照旧。
- **静止**：一个人 `distance_yd`（默认 3）码内超过 `after_s`（默认 180）秒，算静止。每次站住只报一次，走出 `distance_yd` 码重新计时；几个人同时到点合成一条，两条之间至少隔 `min_gap_s`（默认 60）秒（这期间到点的并进下一条）。飞行、坐船、读不到不算（重新计时）；死亡、战斗中默认也不算（`report_dead`、`report_combat` 默认 false）。消息（主题「角色静止」）写谁、在哪个区域和坐标、多久没动、战斗 / 生死，加上模块 2 的 travel 状态、长途移动的阶段、grind 在不在跑，最后一句「请领航员确认是否卡住，必要时 unstuck 或重新 longmove」。日志一行 `{"idle": "alert", members, state, sent_to, dropped}`，控制台关键事件「静止」（只显示）。
- **静止的设置**：`config.local.json` 的 `"idle": {"enabled", "distance_yd" (1–50), "after_s" (30–3600), "min_gap_s" (10–3600), "report_dead", "report_combat", "members": {"Owenheal": {"distance_yd", "after_s"}}}`；`GET /api/idle/config` 看，`POST /api/idle/config`（同样的键，只改给出的）改，改的存在 `data/idle_config.json`，盖过 `config.local.json`，立即生效（日志 `{"idle": "config"}`）。
- **包裹快满**（`bagwatch.py`，wow 指挥官 msg_23e599596ca3、msg_32e795e65d63）：用上面「包裹空位」的读数（记录里每人的 `bags`），不另外读游戏。空格 ≤ `low_free`（默认 4，可按角色设）算快满，0 格算已满。快满报一次，变成已满再报一次；空格回到 `low_free` + 2 以上才重新算（滞回：在阈值附近来回不重复报）；已满回到 1 格以上、但没到 `low_free` + 2，不报也不重置。几个人合成一条，发给收 `bags` 事件的会话（主题「包裹快满」或「包裹已满」），每人一行：空格 / 总格、区域和坐标；最后一句「请领航员在下一个空档清理灰色杂物和低价值材料，或回城出售；保留任务物品、食物饮料、装备候选。」和静止共用一个"上次发送时间"（`idle.Gate`，间隔是静止的 `min_gap_s`）：两种消息分开发，但两条之间至少隔 `min_gap_s`，限频期间到点的并进下一条、不丢。没读到包裹、读数比 3 × `bags_s` 还旧、回复里没有格数：这个人不判定、不报，状态不变。日志一行 `{"bags_watch": "alert", members, sent_to, dropped}`，控制台关键事件「包裹快满」（只显示）。
- **包裹快满的补充**（review-bagwatch、wow 指挥官 msg_894bf3392719）：启动后一轮只读一个人的包裹，所以先等五人各读到一次（或 2 × `bags_s`）再判定，第一条就是五人合并的一条。限频期间排队的人按最新读数说：已满后又腾出空格就改成「快满」，空格已经超过阈值就不发（状态不变，到阈值 + 2 才重置）。一条消息没发到任何会话（没人订阅、都在退避），不占共享限频。状态只在内存里，采集重启后还快满的人会再报一次。
- **设置接口**：POST `/api/idle/config`、`/api/bags/config` 一次只有一个在写，写文件成功后才生效（失败回 `ok: false`，设置不变）。
- **包裹快满的设置**：`config.local.json` 的 `"bags_watch": {"enabled", "low_free" (0–30 整数), "members": {"Owenheal": {"low_free"}}}`；`GET /api/bags/config` 看，`POST /api/bags/config` 改，存在 `data/bags_config.json`，盖过 `config.local.json`，立即生效（日志 `{"bags_watch": "config"}`）。和 `collector/config.json` 的 `bags_low_free`（控制台「包裹」行用的）互相独立。
- 测试：`collector/tests/test_orca.py`、`collector/tests/test_bagwatch.py`。

## 守护看不到人（`blind.py`，2026-12-14，wow 指挥官 msg_0e06f5859ea9）

2026-12-14 02:42–02:49 服务器 server_busy，采集每分钟有 35–40 秒一个人都读不到，但守护的 stale 一直是 0：记录本身每轮都按时写，只是每个人都标成 `ok: false`。所以当时谁也不知道守护在"发呆"。

- 每轮记录里，每个人多一项 `last_ok_s`（这个人上一次读成功距今几秒；这轮读到是 0；从没读到是 null）。记录上多一项 `blind_s`（五人里最小的 `last_ok_s`，即全队都看不到持续了多久；有人读到就是 0）。module 2 把 `blind_s` 原样放进守护文件的 `collected` 里。
- 一次"看不到人"从最后一次有人读到开始算：满 3 秒（`START_S`）记一行 `{"blind": "begin", "after_s", "causes"}`；满 10 秒（`ORCA_S`）记一行 `"tell"`，并发给订阅 `blind` 事件的会话（主题「守护看不到人」，正文写持续多久、原因、建议领航员停 grind、不开新怪）；有人重新读到时记一行 `"end"`（总时长、原因、是否通知过）。每次各一条，不刷屏。原因按每个人每轮的错误归类：busy、502、not_in_world（掉线）、timeout、other。
- 守护的决策不变：读不到的人照旧不行动。守护每分钟的统计多 `blind`（这一分钟 `blind_s` > 3 秒的轮数）和 `blind_max_s`，只在有这种轮次时才写。
- 控制台：关键事件「守护看不到人」。
- Orca 事件白名单加 `blind`，`all` 包括它。
- 测试 `collector/tests/test_blind.py`、`decide/tests/test_decide.py`（`test_blind_rounds_in_the_summary`）。

## 读取（给其他模块）

```python
from collector import snapshot
rec = snapshot.read()              # 读不到时返回 None；Windows 下文件正被替换时会重试
if not snapshot.is_stale(rec):     # 超过 max(3 秒, 2.5 个周期) 的记录不要用；ts 比现在晚 1 秒以上（时钟回拨）也算过期
    heal = rec["members"]["Owenheal"]
```

## 文件

- `logfile.py`：三个模块的日志都经它写（2026-12-06，用户："日志文件要定期清理"）：`logs\<名字>.jsonl` 到了新的一天（UTC）或超过 20 MB，就整个挪到 `logs\archive\<名字>-<最后写的日期>-<时间>.jsonl`，接着写新文件；`logs\archive\` 里超过 30 天的文件删掉（每个进程每小时最多看一次）。控制台发现文件变小会从头读新文件；离线脚本要看旧日志时用 `--logs logs\archive`。

- `record.py`：根据 `look` / `status` 拼出这条记录。纯函数，不调游戏，规则都在这里。
- `mobtrace.py`：怪物目标追踪，战斗轮每轮一行写 `logs/mobtrace.jsonl`（见上面"怪物目标追踪"）。
- `runner.py`：主循环，包括轮询调度、并行读取、截止时间、写文件和日志；也有进程工具：`--parent-pid` 的父进程检查（Windows 下启动时打开并一直持有父进程句柄，用它判断父进程是否退出，句柄没关时这个 PID 不会被别的进程复用）、`exclusive_with` 检查。
- `mcp.py`：MCP 客户端，只接受 https，不跟随重定向；单次请求超时 2.5 秒；每个会话复用一条 HTTPS 连接（见上面"MCP 客户端：复用连接"）；`discard()` 在后台关闭丢掉的会话。
- `snapshot.py`：记录的原子写入和读取。
- `orca.py` / `idle.py` / `bagwatch.py` / `blind.py`：Orca 会话注册和发送、静止检测、包裹快满、守护看不到人（见上）。
- `party_items.py`：`data/party_items.json` 的格式，把 `inventory` / `quest_log` / `equipment` / `skills` 的回复变成文件里的各节（纯函数，见上面"队员物品"）。
- `config.py` / `config.json`：配置。
- `sightings.py` / `sightings_http.py` / `sightings.html`：视野缓存、它的 HTTP 接口和页面（见上）。
- `atlas.py`：固定 NPC 名录（内存 + `data/atlas.json`）；`mapcoord.py`：地图百分比和世界坐标互换（见上）。
- `wowhead.py`：真实刷怪点。读 Wowhead Classic NPC 页面里的 `g_mapperData`（地图百分比）和等级，用 `mapcoord` 转成世界坐标，再按 `--radius` 找最密的几处，输出可以直接用的 grind `--centers`。用法：`python3 -m collector.wowhead 4396 4397 --radius 90 --k 4 --near=<主力 x,y>`。z 给 0，开跑前每个中心用 path_plan 核对一遍。起因：2026-12-12 Q1204 凭记忆设的中心点附近根本没有 Mudrock。
- `quests.py`：任务数据。从 Wowhead Classic 读区域任务列表、任务页（目标、起止 NPC、前置任务）和起始 NPC 的刷新点，解析结果缓存在 `data/wowhead/`（已 gitignore），每秒最多一个请求；遇到 403/429 等 20/60/120 秒重试，抓不到的页面跳过、不写缓存，下次再抓。用法：`python3 -m collector.quests --zone "Dustwallow Marsh" --zone 45 --min 30 --max 41 [--type kill] [--no-group] [--json] [--refresh]`。每行：星级（按用户批准的接任务规则，精英/组队/副本为 ✗）、任务 id、名称、等级（需要等级）、类型（对话/送信/击杀/收集/探索/护送，按目标原文判断）、起始 NPC 或物体的坐标（物体读 Wowhead 的 object 页；多个刷新点写 xN；在别的区域时写 @区域）、前置任务、目标原文。职业任务默认只保留五人的职业（`--classes all` 全部保留）。赛季服 id（≥10000）默认去掉。
- `questparty.py`：每个角色对每个任务的状态，给 `quests.py` 用（默认开启，`--no-party` 关闭）。每次运行对每人调一次 quest_log（判断是否在日志里），缓存里没有的才调 quest_detail（rewarded 已完成 / available 可接 / unavailable 不可接 + 原因）。缓存在 `data/wowhead/party.json`：已完成永久保留，其他状态 30 分钟后重查。调用一个接一个，间隔 0.15 秒；某人连续失败 3 次就跳过他，显示为 ?。输出每行多一段，例如 "五人可接" 或 "坦完 骑完 牧日志 法可接 贼不可(缺前置)"；五人都已完成的任务默认隐藏，`--show-done` 显示。
- `tests/`：离线测试，在根目录运行 `python -m unittest discover -s collector/tests -t .`（`test_deadline.py` 是 2026-12-04 基础设施审查的回归测试；`test_mcp.py` 拿本地的假 MCP 服务器测客户端，不连游戏，其中 TLS 那组用 openssl 现做一张测试证书，找不到 openssl 就跳过；`test_loot_window.py` / `test_party_items.py` 是 loot+ 第 0 阶段的，用 `loot_world.py` 的假世界，`window_off_records.jsonl` 是 1345a3a 的采集器对同一场景写的记录，窗口关时逐行对比。以后记录格式有意改动时，要重新生成这个文件并在提交里写明；`test_mobtrace.py` 测怪物目标追踪和读它的 `scripts/mobtrace.py`，都写在测试自己的临时目录里）

运行时文件：`data/snapshot.json`；`data/atlas.json`（固定 NPC 名录，跨重启保留）；`data/party_items.json`（队员物品，读到新数据时写）；采集器只读、由 loot+ 写的 `data/lootplus/corpse_request.json`（按请求开尸体窗口）；`logs/collector.jsonl`（启动、停止、配置变更、角色失败或恢复（超时也算，同一种错误只记一次）、死亡或复活、退避的开始和结束（见"后端出错时自动退避"）、每分钟一条汇总（含 `timeouts`：这一分钟里多少人次超时；`gap_ms_max` / `post_ms_avg` / `post_ms_max`：相邻两轮开始最长的间隔、每轮读完以后的耗时，见上面记录字段说明后的"轮次耗时"；`mcp_conn`：这一分钟发了多少个 MCP 请求、新建了多少条连接，见"MCP 客户端：复用连接"；`backoff`：这一分钟在退避里的轮数；`mobtrace`：这一分钟写了几行怪物目标追踪、失败几次），一轮出错时记出错位置（traceback 最后三帧），第 1、10 次和之后每 60 次记一条，不按轮写）；`logs/mobtrace.jsonl` 和 `logs/mobtrace.1.jsonl`（战斗轮每轮一行，见"怪物目标追踪"）；`logs/collector.pid`。

成员记录的 `transports`（2026-12-06 新增，只加不改）：这个成员自己的 look 列出的船、飞艇、地铁车、电梯，每个 {id, name, type, pos, state（docked / moving）, departs_in_sec, distance}；看不到时是空列表，这一轮读不到这个成员时是 null。长途移动（`longmove/`）用它上下车，不再自己调用游戏。
