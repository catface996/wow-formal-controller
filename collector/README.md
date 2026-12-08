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
| `poll_s` | 1 | 1–60 整秒 | 两轮之间的间隔 |
| `status_s` | 2 | 1–600 整秒 | 同一个角色两次 `status` 之间的间隔；不大于 `poll_s` 时每轮都读 |
| `range_yd` | 100 | 1–500 码 | 离五个人都超过这个距离的怪不记录 |
| `bags_s` | 300 | 0–3600 整秒 | 同一个角色两次看包裹（`inventory`）之间的间隔；0 = 不看（见下面"包裹空位"） |
| `bags_low_free` | 4 | 0–100 格 | 空位不多于这么多格就算"快满了"（用户 2026-12-07："剩4格子"） |
| `members` | 五个角色 | | 角色名 → `{server: MCP 服务名, id: 角色 id}` |
| `mcp_config` | `~/.kiro/settings/mcp.json` | | 从这里读 MCP 服务的地址和请求头（凭据不会写进日志） |
| `exclusive_with` | 旧 teamfight 的 pid 文件和团队锁 | | `teamfight\logs\` 下的 party_poller / heal_guard / tank_guard / paladin_guard / frost_guard / rogue_guard `.pid`，以及 `teamfight\.lock`。这些文件里记的进程在跑时，采集和守护都拒绝启动；守护运行中发现时暂停（见 decide/README.md）。守护也从这里读这份清单，不另存一份 |

`poll_s`、`status_s`、`range_yd`、`bags_s`、`bags_low_free` 每轮重读，改完立刻生效，不用重启；写错的值会被忽略，沿用当前值，超出范围的值按边界截取。`members` 等其他项只在启动时读。

## 截止时间和数据年龄

- 每轮最多等 `max(2 秒, 1.5 × poll_s)`（`runner.py` 的 `DEADLINE_MIN_S`、`DEADLINE_ROUNDS`；默认 1 秒一轮时是 2 秒）。到点还没回来的角色这一轮记为读取失败（`ok: false`，`error` 是 `timeout: no reply within 2 s`），用已经回来的角色照常写记录。一个服务器卡住，不再拖住全队。
- 超时的那次调用在后台跑完，跑完之前不再给这个角色发新调用（一个服务器同时只有一个请求在路上）；它迟到的结果丢掉，下一轮重新读。记录里的 `waiting` 列出这样的角色和它的调用已经发出了几秒。
- 记录的 `ts` 是**本轮开始发请求的时刻**，所有数据都是在它之后读的，所以 `现在 - ts` 是每个角色数据年龄的上限；`snapshot.is_stale` 就按它判断。以前 `ts` 是写记录的时刻，一个角色慢 6 秒时，另外四个人 8.9 秒前的数据还算新鲜（审查第 1 条）。写记录的时刻另存在 `written_ts`。
- 每个读到的角色带 `read_ts`：它的 look 回复到达的时刻。`status_age_s` 从 `ts` 算起：`ts - status_age_s` 就是那次 `status` 的读取时刻。
- MCP 单次请求超时 2.5 秒（`mcp.py` 的 `TIMEOUT_S`，原来 8 秒）。会话出错丢掉时，在后台用 1 秒超时关闭旧会话，不阻塞主循环。

## 每轮读什么

- `look`：每个角色每轮一次，取活着的怪和玩家（敌对、中立、友好，最多 40 个，近的在前）。角色自己的位置、血量、能量、战斗状态取自 `look.self`。怪进 `mobs`（友好的不要）；看到的队员用来算每个队员的 `target`（他当前的目标）和 `seen_by`（谁的 look 里有他，即谁能看到他）；`look.area_effects` 里自己站在里面的敌方地面效果写进 `hostile_aoe`。
- `status`：只取 `life`、`attacker_details`、`map`、`zone`、`auras`、`flying`、`transport`、`swimming`、`breath` 九个字段。
- 宽视野 `look`（物件、NPC、尸体）：每轮轮到一个人，只给视野缓存用（见下面"视野缓存"）。默认每 2 秒读一次（即每隔一轮）。下面几种情况不等周期，下一轮就读：上次读失败、角色刚死或刚复活、角色正被一个谁都看不见的怪打（这种怪只有 `status` 里有）。
- `inventory`（包裹）：每人每 `bags_s` 秒一次，一轮最多一个人，排在他的 `look` 后面（见下面"包裹空位"）。每分钟统计的 `calls_per_s` 也算上它。
- 默认负载：每秒 5 次 `look`，加上每 2 秒 5 次 `status`，合计每秒 7.5 次调用。

## 记录格式 `data/snapshot.json`

```json
{
  "schema": 1, "seq": 2, "time": "2026-12-04T06:17:20.82Z", "ts": 1796364240.82, "written_ts": 1796364241.0,
  "poll_s": 1, "status_s": 2, "range_yd": 100, "round_ms": 181, "deadline_s": 2,
  "status_read": ["Owentank", "..."], "waiting": {},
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
      "hostile_aoe": [],
      "read_ts": 1796364240.93
    }
  },
  "mobs": [
    {"id": "17379390969236957052", "name": "Redridge Mystic", "level": 18, "rank": "normal",
     "reaction": "hostile", "pos": [-9420.1, -2248.3, 69.0], "facing": 2.36, "hp_pct": 80,
     "target": {"id": "2137", "name": "Owenheal"}, "attacking": "Owenheal",
     "cast": {"spell_id": 686, "name": "Shadow Bolt", "target": {"id": "2137", "name": "Owenheal"}, "target_pos": null, "left_ms": 1200, "channel": false, "interruptible": true},
     "distance": 5.9, "nearest": "Owenheal", "seen_by": {"Owenheal": 5.9, "Owentank": 8.2}}
  ]
}
```

- 坐标一律是 `[x, y, z]`。
- `ts` 是本轮开始发请求的时刻（数据年龄按它算），`written_ts` 是写记录的时刻，`round_ms` 是两者之差；`time` 是 `ts` 的 UTC 文本。`status_read` 是这一轮请求了 `status` 的角色，`waiting` 是调用还没回来的角色（见上面"截止时间"）。
- `power` 是角色的能量条，`type` 为 `mana`（法力）、`rage`（怒气）或 `energy`（能量）。
- `attacked` 表示有没有怪在打这个角色，`attackers` 是攻击者清单，近的在前。
  - `seen: true`：有人看得见这个怪，而且它的目标就是这个角色。
  - `seen: false`：谁都看不见它（比如在墙后），只有这个角色自己的 `status` 列出了它。正在逃回出生点（evading）的怪不算。
  - 有人看得见的怪，只算它当前目标的攻击者。
- `mobs` 是五个人看到的怪的合集，按 id 合并，包括敌对怪和中立怪，只保留离至少一个人在 `range_yd` 以内的，近的在前。坐标取离它最近的那个人看到的；seen_by 记录每个看见它的人到它的距离；acing 是它面朝的方向（弧度，盗贼背刺要站它背后）。
- 队员的 	arget 是他当前的目标（别的队员的 look 里看到的），没人看到他或他没有目标时是 
ull；seen_by 是 look 里能看到他的队员（视线）；hostile_aoe 是他自己站在里面的敌方地面效果 [{name, spell_id, center, radius, left_ms}]。
- `ok: false` 的角色（读取失败，或者正在加载世界）只有 `error` 字段，其他字段为 `null`，`attacked` 也是 `null`（表示不知道，而不是没被打）。`bags` 例外：它和这一轮读没读到无关，照样是上次看包裹的结果。
- `map`、`zone` 和 `auras`（自己身上的增益和减益）来自最近一次 `status`，`status_age_s` 表示那次 `status` 的时效（秒）。还没读到过 `status` 时 `auras` 是 `null`。
- `swimming`（在水里）和 `breath`（水下呼吸条 `{remaining_sec, max_sec, state}`，`state` 是 `draining` 在掉或 `recovering` 在回；能呼吸时是 `null`）也来自最近一次 `status`，`remaining_sec` 是读到时的值，要按 `status_age_s` 往下扣（2026-12-05，`decide/trees/breath.py` 用它在快溺水时上浮）。
- 队员的 `bags` 是最近一次看包裹的结果 `{free, total, level, age_s}`：`free` / `total` 是空格子数和总格子数（不含钥匙链），`level` 是 `low`（`free` ≤ `bags_low_free`）或 `ok`，`age_s` 是距那次读取的秒数。还没读到过时是 `null`。
- 怪的 `cast` 是它正在读条的技能；读条目标是谁、还剩多少毫秒、能不能打断都在里面。不在读条时是 `null`。

## 包裹空位（2026-12-07）

用户 2026-12-07："不是删除，是只检查包裹是不是快满了"、"剩4格子"。方案见 `reviews/design-bag-check-20261207.md`。

- **只读**：只调 `inventory`，只留 `slots_free` / `slots_total` 两个数。不卖、不扔、不挪任何东西，也不给谁发消息。
- 多久看一次：每个角色每 `bags_s` 秒（默认 300 秒）一次。一轮最多看一个人，几个人同时到期时轮流来；`inventory` 排在这个人的 `look` 之后。
- 这些时候不看，下一轮再说：
  - 这个人在打或者可能在打：上一份记录里他 `combat` / `attacked`，或者没读到他（`ok: false`）；采集刚启动、还没写出第一份记录时谁都不看。
  - 这个人这一轮要做宽视野 `look`（不让一个人一轮连发四个调用）。
  - 上一轮比截止时间的一半还慢：服务器慢的时候，一次慢的 `inventory` 会让这个人整轮超时，连 `look` 也作废（审查 2026-12-07）。
- 没读到（出错、超时、回复里没有 `slots_free` / `slots_total`）就沿用上次的结果，`bags_s` 秒后再试；每分钟统计的 `bags_failed` 加一。连续失败只在第一次记一行 `{"member", "bags_error", "again_s"}`，之后第一次读到时记一行带 `"recovered": true` 的读数。
- 快满了：空位 ≤ `bags_low_free`（默认 4 格）就是 `low`，否则 `ok`。记录和接口里的 `level` 按现在的阈值算，改了 `bags_low_free` 立刻变；日志里的等级变化要等这个人下次看包裹才记。
- 哪里能看到：
  - 记录里每个队员的 `bags`（见上面"记录格式"）；
  - `GET http://127.0.0.1:8771/api/bags`：`{ok, every_s, low_free, members: {角色: {free, total, level, age_s} 或 null}}`；
  - `logs/collector.jsonl`：一个人的 `level` 变了才记一行 `{"member", "bags": "low" / "ok", "free", "total", "low_free"}`；第一次读到就是 `ok` 不记。控制台事件栏显示"包裹快满了：只剩 3/50 格"或"包裹又有空位了"，可以按"包裹"筛选。
  - 每分钟统计里的 `bags` 是这一分钟看了几次包裹，`bags_failed` 是其中几次没读到。控制台写成"看包裹 N 次（失败 M）"。

## 视野缓存（`sightings.py`、`sightings_http.py`、`sightings.html`）

用户 2026-12-05："每秒扫描一次，把看到的所有怪物，矿石，宝箱等等，记录到一个缓存中，保留最近10分钟看到的，可以通过名称来检索，返回结果带坐标，以及状态"；"直接放在内存中，不放json，不放Redis，但是，要做一个展示界面，能查看，那时间先后倒序查看，要把物品种类聚合成下拉，可以根据下拉选择查看"。

- 10 分钟缓存只在采集进程的内存里，不写文件，也不用 Redis；采集重启就清空。超过 10 分钟没再看到的条目自动删掉，最多保留 20000 条。固定 NPC 另外记一份名录，内存和文件都有（2026-12-05 起，见下面"2026-12-05 加的"）。
- 来源：每个人每轮的 look（活着的怪，敌对、中立、友好都算），加上每轮轮到一个人的宽视野 look（`WIDE_LOOK_ARGS`：物件、NPC、尸体，即草药、矿、宝箱、任务物品等）。5 个人轮流，每人每 5 秒一次，每秒多 1 次调用。宽视野只进缓存，记录里的 `mobs` 和队员数据不受影响，守护看到的东西不变。
- 按 id 合并：每只刷出来的怪、每个物件一条，尸体和活着时是同一个 id。同一轮几个人都看到时，用离得最近的人看到的位置和状态；记下首次和最后看到的时间、谁看到的、离他几码。状态是最后一次看到时的样子：没再看到可能是走开了、被墙挡了，也可能已经被打死或采走。
- 类别（页面第一个下拉）：敌对怪、中立怪、尸体、任务物品（闪光）、草药、矿、宝箱 / 可开启（`go_type` 3 或能拾取）、其他物件、NPC / 友好。名称（第二个下拉）按名字聚合，带个数。同名的不合并：每个个体一行，页面的「个体编号」列是 id 末尾的刷新序号（低 24 位），用来区分同名的不同个体（例如奥伯丁的 9 个 Auberdine Sentinel，种类编号都是 6086）；用户 2026-12-05 选的"不合并，加编号区别"。
- 种类编号 `entry` 从 id 里解出（高 16 位 `F130` 是怪、`F110` 是物件，接下来 24 位就是编号；2026-12-05 用 Mo'grosh Ogre 1178、Raging Reef Crawler 2236、Briarthorn 1621、Terenthis 3693 核对过）。工具说明把 id 写成不透明的，服务器改了就可能解不出来，那时是 `null`。
- 网页和接口：采集启动时在 `127.0.0.1:<sightings_port>`（`config.json`，默认 8771，0 = 整个功能关闭）开一个只读的 HTTP 服务，只监听本机。控制台的「视野缓存」按钮打开这个页面；Agent 也可以直接调接口：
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
- 地图百分比换坐标：`/api/mapcoord?zone=Duskwood&x=45.2&y=67.8`

2026-12-06 加的（只加不改）：`/api/party` 返回模块 2 最近写给守护的赶路不还手（`travel`）和大撤退（`retreat`，`routes` 只给每人剩几个点）状态，以及 `pause_moves`：为 true 时守护正在带五个人沿来路撤退，子 agent 不要再给他们发 `move_to`。读的是 `data/guards/` 里最新的那个文件（五个文件里这两项相同），`age_s` 是它的年龄；模块 2 没在跑时 `ok` 为 false。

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
- `runner.py`：主循环，包括轮询调度、并行读取、截止时间、写文件和日志；也有进程工具：`--parent-pid` 的父进程检查（Windows 下启动时打开并一直持有父进程句柄，用它判断父进程是否退出，句柄没关时这个 PID 不会被别的进程复用）、`exclusive_with` 检查。
- `mcp.py`：MCP 客户端，只接受 https，不跟随重定向；单次请求超时 2.5 秒；`discard()` 在后台关闭丢掉的会话。
- `snapshot.py`：记录的原子写入和读取。
- `config.py` / `config.json`：配置。
- `sightings.py` / `sightings_http.py` / `sightings.html`：视野缓存、它的 HTTP 接口和页面（见上）。
- `atlas.py`：固定 NPC 名录（内存 + `data/atlas.json`）；`mapcoord.py`：地图百分比和世界坐标互换（见上）。
- `tests/`：离线测试，在根目录运行 `python -m unittest discover -s collector/tests -t .`（`test_deadline.py` 是 2026-12-04 基础设施审查的回归测试）

运行时文件：`data/snapshot.json`；`data/atlas.json`（固定 NPC 名录，跨重启保留）；`logs/collector.jsonl`（启动、停止、配置变更、角色失败或恢复（超时也算，同一种错误只记一次）、死亡或复活、每分钟一条汇总（含 `timeouts`：这一分钟里多少人次超时），一轮出错时记出错位置（traceback 最后三帧），第 1、10 次和之后每 60 次记一条，不按轮写）；`logs/collector.pid`。

成员记录的 `transports`（2026-12-06 新增，只加不改）：这个成员自己的 look 列出的船、飞艇、地铁车、电梯，每个 {id, name, type, pos, state（docked / moving）, departs_in_sec, distance}；看不到时是空列表，这一轮读不到这个成员时是 null。长途移动（`longmove/`）用它上下车，不再自己调用游戏。
