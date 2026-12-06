# 模块 2：公共信息（common）

模块 1 每写出一条新记录（`data/snapshot.json`），本模块就按下面的流程跑一遍，然后给 5 个角色的守护进程各写一个文件 `data/guards/<角色名>.json`：

```
采集数据 ─→ ① 基础指标 ─→ ② 主力 ─→ ③ 位置队列记录轨迹 ─→ ④ 赶路不还手 ─→ ⑤ 加工后的数据，分别写给 5 个守护进程
(模块 1)    indicators.py   lead.py    trail.py                travel.py       pipeline.for_guard
```

本模块不调用游戏，也不使用采集周期，采集周期只归模块 1 管。采集停了（记录过期）时，本模块就等着，不写新数据。

## 运行

在项目根目录下，和采集模块一起跑：

    python -m collector
    python -m common                # 另开一个窗口
    python -m common --rounds 3     # 处理 3 条记录就停（试用）

停止：Ctrl+C，或者 `New-Item logs\common.stop`。

## ① 基础指标（`indicators.py`）

只整理采集记录里已有的事实，不加任何规则或阈值。掉血速度需要最近几秒的读数，由流程保存。

- **每个角色**：
  - `state`：`alive` 活着、`dead` 死亡、`ghost` 灵魂、`unreadable` 本轮没读到
  - `id`
  - `hp_pct`：血量百分比
  - `hp_loss_per_s`：掉血速度，即最近 `hp_rate_window_s` 秒（默认 4 秒）内每秒掉多少血量百分比。只算下降，回血不抵消。只有一个读数时为 0，血量未知时为 `null`
  - `power_type`、`power_pct`：能量类型和百分比
  - `combat`：是否在战斗中
  - `attacked`：是否被攻击
  - `attackers`：攻击者个数
  - `pos`、`map`：坐标和地图
- **全队**：
  - `alive`、`dead`、`unreadable`：各状态的角色名单
  - `combat`：是否有人在战斗中或被攻击
  - `attacked`：被攻击的角色名单
  - `attackers`：攻击队伍的怪有几只，同一只怪只算一次
  - `mobs_hostile`、`mobs_neutral`：周围敌对怪和中立怪的数量

## ② 主力（`lead.py`）

规则（用户 2026-12-04 定）：tank 是第一主力；tank 死了，骑士是主力；骑士也死了，盗贼是主力；三个都死了，就没有主力（`main: null`）。

- 判断依据是基础指标里的 `state`。`dead` 和 `ghost` 都算死亡。
- `unreadable`（超时、加载中）不算死亡。最后一次读到它活着之后的 `main_hold_s` 秒内（默认 6 秒），它仍有资格当主力。
- 主力每次变化都会写进 `logs/common.jsonl`，包括换成谁、原来是谁、原因（例如 `Owentank dead`）。

## ③ 位置队列（`trail.py`）

每个角色每张地图一个队列（`MapTrails`，用户 2026-12-06："每个地图一个点位队列也是可以的，这样可以保证跨地图的时候，点位也是连续的"），旧的在前，元素是 `{"t", "pos": [x, y, z], "map"}`，每个队列最多 `max_points`（100）个点。出副本回到野外，野外的队列接着上次的记（上次最后一个点就在副本门口）；副本自己的点留着，下次进去还在。读不到地图的坐标算在上一次的地图上。守护文件里只放角色**当前所在地图**的队列，`party_trails` 也是另外四个人在这张地图上的队列。只有状态为 `alive`、而且不在飞行点上、不在船 / 飞艇 / 电车 / 电梯上的角色坐标才会交给队列（那些不是脚走过的地面，用户 2026-12-04“真实的点位是走过的”）；尸体位置和跑尸路线不记录。队列只做四件事：

| 功能 | 方法 | 说明 |
|---|---|---|
| 记录 | `add(pos, t, map)` | 不是重复点就加到队尾。超过 `max_points` 个时，挤掉最旧的 |
| 判断重复 | `is_repeat(pos, map)` | 和最近一个点的三维距离（x、y、z 一起算）不超过 `same_yd`（默认 10 码）、高度差不超过 `climb_yd`（默认 5 码）、并且在同一张地图上，就算重复。所以新坐标离最近一个点超过 10 码，或者比它高 / 低 5 码以上（平面没动、只上下了一层也算），才记下来。设为 0 时，只有坐标完全相同才算重复 |
| 最近第 n 个坐标 | `nth(n)` | `nth(1)` 是最近一个；队列不够长时返回 `None` |
| 按距离取坐标 | `back(当前坐标, 码数, map)` | 从最近的点往旧的方向找，返回第一个与当前坐标直线距离不小于这个码数的点 |

间隔的依据（用户 2026-12-06："每次加入队列新的坐标的时候，要计算下，是否超过10 ... 不仅要考虑平面，还要考虑垂直"）：原来 2 码一个点时实测 100 个点只覆盖约 630 码（每秒读一次，跑步时相邻点中位数 5.6 码，打架时来回挪也会记），同一段路按 10 码只留约 45 个点，所以现在 100 个点大约能覆盖 1400 码来路。高度单独算是因为死亡矿井的楼层上下只隔约 6 码（`decide/trees/realspots.py` 的 `LEVEL_YD`），沿坡道每层都要有点。点变稀以后，守护选站位点（治疗安全点、法师后撤、治疗走近）的候选会少一些；上线后用 `scripts/spot_report.py` 看"找不到点"是不是变多，变多就把 `trail_same_yd` 调小。

`back` 的返回值是 `{"t", "pos", "map", "n", "distance_yd", "enough"}`，其中 `n` 表示这是最近第几个点。

- 没有足够远的点时，返回队列里离当前坐标最远的那个，同时 `enough: false`。
- 往回找时，遇到路径断开就停：相邻两点相距超过 `jump_yd`（默认 60 码，比如传送、炉石），或者相邻两点不在同一张地图。
- 以下情况返回 `None`：当前坐标离最近一个点超过 `jump_yd`；当前坐标与最近一个点不在同一张地图；码数小于等于 0；队列为空。

## ④ 赶路不还手（`travel.py`）

用户 2026-12-06：“如果是在做任务，需要跑到目的地，但是经常会被怪物打断，是否可以设置受到攻击的血量上限的检查，比如50%，只要没有低于50%且在运动中，就不发起攻击，这个是可以做统一判断的”，并同意了下面的细化（“可以，按照这个来优化”）。本模块统一判断一次，5 个守护照着做（各自决策树里的 `T_travel` 一组，见 decide/README.md）。

- **算赶路**：脱战时主力在走（一条读数的速度至少 3 码/秒就算，跑步约 7 码/秒；速度按最近 2 秒、至少两个采集周期的读数算，采集周期调长也算得出来）。脱战时坦克、骑士、盗贼的守护不会移动，治疗和法师只跟随主力，所以这时主力在走只能是外面（子 agent 的 `move_to`）让它走的。坐飞行点、坐船时的移动不算。
- **开始不还手**：赶路中开始的战斗，开打这一轮还要满足：
  - 主力这一步还在走（最近两条读数之间至少 1.5 码/秒）：停下 1 秒以后才被打，算到了，照常打；
  - 主力自己的目标不是打队伍的怪：子 agent 让坦克走过去接怪、或者给坦克下了 `attack`，是开打，不是赶路（审查 review-travel-hold-20261206 第 1 条）；
  - 不在副本里，地图读不到也按副本算（`travel_hold_in_instances` 默认 0）：cmangos 在副本里关掉了脱战判断（`CombatManager::Update` 里写着 disabled in instances），跑多远怪都会一直追，不还手只会把怪带进下一群。地图 0、1（东部王国、卡利姆多）以外都算副本。
- **不还手期间**，下面任一条出现就恢复开打：
  - 有**被打的**队员血量低于 `travel_hold_hp_pct`（默认 50%），或者血量读不到；没被打的人血量低不算；
  - 开始不还手时活着的人有人死了，或者读不到超过 3 秒（一轮读不到不算）；
  - 打队伍的怪达到 `travel_max_attackers` 只（默认 3）；
  - 其中有精英、稀有精英、首领，或者有怪只在 status 里、谁的 look 都看不见（不知道是不是精英）；
  - 主力自己打起了其中一只；
  - 主力的位置 6 秒读不到；
  - 主力停下超过 3 秒（采集周期长时按两个周期算），两次 `move_to` 之间的短暂停顿不算；被“眩晕”减速到一半也算在走（至少 1.5 码/秒）；
  - 没有主力。
- **恢复开打**以后，这场战斗打完之前不再回到不还手，免得来回切换。战斗结束 = 3 秒内没人在战斗中、没人被打。- **状态** `state`：`idle`（没打、主力没走）/ `travelling`（没打、主力在走）/ `hold`（不还手）/ `released`（这场恢复开打）/ `fight`（站着时开始的战斗，照常打）。
- **日志**（`logs/common.jsonl`，控制台关键事件「赶路不还手」，每行都带 `main`）：`{"travel": "hold", "why", "main", "speed_yd_s", "attackers", "mobs"}` 开始不还手；`{"travel": "release", "why", "main", "held_s", "attackers", "mobs", "low"}` 恢复开打和原因，当轮就放开时只写这一行、`held_s` 为 0、`hold_why` 是本来要不还手的原因；`{"travel": "end", "main", "how": "outran" | "fought", "fight_s", "held_s", "released"}` 这场战斗结束：甩掉了 / 打完了（`held_s` 算到最后一次被打，不含 3 秒平静期；`released` 是开打原因）。还没定的两件事（审查第 7、11 条）：不还手要不要设时长上限；被打的人自己没在走要不要单独放开。
- 野外怪什么时候放弃（上游 cmangos-classic 的默认值，这台服务器是它的分支，没有实测）：怪追击计时默认 15 秒，任一方的直接伤害都会重新计时；计时到了、而它的目标离它最后一次重新计时的位置超过 `LeashRadius`（默认 30 码），它就脱战回去。所以一直追得上、打得到人的怪不会放弃。
## ⑤ 给 5 个守护进程的数据 `data/guards/<角色名>.json`

每个守护进程只读自己的那个文件。文件里包含这一轮的全部数据，守护进程不需要再去读模块 1 的文件，所以不会出现两个文件分别来自不同轮次的情况。五个文件内容相同，只有 `self`、`trail`（自己的轨迹）和 `party_trails`（另外四个人的轨迹，守护选走位点用的真实点位，`decide/trees/realspots.py`）各不相同。

```json
{
  "schema": 1, "seq": 4, "time": "2026-12-04T08:28:48.74Z", "ts": 1796372928.74,
  "source": {"seq": 4, "ts": 1796372928.53, "time": "2026-12-04T08:28:48.53Z", "pid": 47040, "poll_s": 1, "failed": []},
  "main": {"name": "Owentank", "id": "2136", "pos": [-9435.0, -2236.0, 69.11], "since": 1796372928.71},
  "lead": [{"name": "Owentank", "state": "alive", "eligible": true}, "..."],
  "travel": {"hold": false, "state": "travelling", "since": 1796372920.5, "why": null, "main": "Owentank", "main_speed_yd_s": 6.9, "attackers": 0, "hp_pct": 50, "max_attackers": 3},
  "indicators": {"members": {"Owenheal": {"state": "alive", "hp_pct": 100, "...": "..."}}, "party": {"combat": false, "...": "..."}},
  "trail_settings": {"same_yd": 10.0, "max_points": 100, "jump_yd": 60.0, "climb_yd": 5.0},
  "collected": {"members": {"...": "模块 1 的原始数据"}, "mobs": ["..."]},
  "self": "Owenheal",
  "trail": {"points": [{"t": 1796372928.71, "pos": [-9435.0, -2236.0, 69.11], "map": 0}, "..."]}
}
```

- `main` 在没有主力时为 `null`。
- `ts` 是本模块写这个文件的时刻；`source` 是它所依据的那条采集记录：`source.ts` 是采集**发出这一轮读取请求的时刻**（数据真实的年龄按它算），`poll_s` 是采集周期，`failed` 是这一轮没读到的角色。守护判断数据是否过期时两个时间都看（见 decide/README.md）。
- `collected` 是模块 1 记录里的 `members` 和 `mobs`，原样保留，里面有攻击者清单、周围怪物的坐标等。
- `trail` 只放这个角色自己在当前地图上的位置队列；`party_trails` 是另外四个人在这张地图上的队列（没走过这张地图的人是空的）。

守护进程这样读：

```python
from collector import snapshot
from common import trail
from common.runner import guard_file

info = snapshot.read(guard_file("Owenheal"))
if info and not snapshot.is_stale(info) and not snapshot.is_stale(info["source"]):   # 文件和它依据的采集轮次都不能过期
    main = info["main"]
    q = trail.of(info)                       # 自己的位置队列
    spot = q.back(here, 30)
```

## 配置 `common/config.json`

| 键 | 默认 | 范围 |
|---|---|---|
| `lead_order` | `["Owentank", "Owenlight", "Owenblade"]` | 角色名列表，不能重复 |
| `main_hold_s` | 6 | 0–600 秒 |
| `hp_rate_window_s` | 4 | 1–60 秒 |
| `trail_same_yd` | 10 | 0–50 码：新坐标离最近一个点超过它（三维）才记 |
| `trail_climb_yd` | 5 | 0.5–50 码：比最近一个点高 / 低超过它也记 |
| `trail_max_points` | 100 | 2–10000 个，每张地图一个队列各自的上限 |
| `trail_jump_yd` | 60 | 5–5000 码 |
| `travel_hold_hp_pct` | 50 | 0–100%：被打的人低于它就开打 |
| `travel_max_attackers` | 3 | 1–40 只：打队伍的怪到这么多就开打；1 = 有怪就打，等于关掉不还手 |
| `travel_hold_in_instances` | 0 | 0 / 1：1 = 副本里也不还手 |

每条记录处理前都会检查配置文件，改动立即生效。写错的值会被忽略，沿用当前值。

## 文件

- `indicators.py`：① 基础指标，纯函数。
- `lead.py`：② 主力，纯函数。
- `trail.py`：③ 位置队列（`Trail` 一个队列，`MapTrails` 一个角色每张地图一个），不依赖其他任何模块。
- `travel.py`：④ 赶路不还手，自己记主力最近几秒的位置和状态。
- `pipeline.py`：把 ①–⑤ 按顺序串起来，保存跨轮次的状态（最后一次活着的时间、当前主力、每人每张地图的队列、赶路状态）。
- `runner.py`：主循环，等新记录、跑流程、写 5 个文件、记日志（一条记录出错时记出错位置，即 traceback 最后三帧，第 1、10 次和之后每 60 次记一条）。过期的采集记录（按采集的 `ts`，也包括比现在晚 1 秒以上的）不处理。
- `config.py` / `config.json`：配置。
- `tests/`：离线测试，在根目录运行 `python -m unittest discover -s common/tests -t .`
