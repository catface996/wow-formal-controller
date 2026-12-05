# 模块 2：公共信息（common）

模块 1 每写出一条新记录（`data/snapshot.json`），本模块就按下面的流程跑一遍，然后给 5 个角色的守护进程各写一个文件 `data/guards/<角色名>.json`：

```
采集数据 ─→ ① 基础指标 ─→ ② 主力 ─→ ③ 位置队列记录轨迹 ─→ ④ 加工后的数据，分别写给 5 个守护进程
(模块 1)    indicators.py   lead.py    trail.py                pipeline.for_guard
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

每个角色一个队列，旧的在前，元素是 `{"t", "pos": [x, y, z], "map"}`。只有状态为 `alive`、而且不在飞行点上、不在船 / 飞艇 / 电车 / 电梯上的角色坐标才会交给队列（那些不是脚走过的地面，用户 2026-12-04“真实的点位是走过的”）；尸体位置和跑尸路线不记录。队列只做四件事：

| 功能 | 方法 | 说明 |
|---|---|---|
| 记录 | `add(pos, t, map)` | 不是重复点就加到队尾。超过 `max_points` 个时，挤掉最旧的 |
| 判断重复 | `is_repeat(pos, map)` | 和最近一个点距离不超过 `same_yd`（默认 2 码）、并且在同一张地图上，就算重复。设为 0 时，只有坐标完全相同才算重复 |
| 最近第 n 个坐标 | `nth(n)` | `nth(1)` 是最近一个；队列不够长时返回 `None` |
| 按距离取坐标 | `back(当前坐标, 码数, map)` | 从最近的点往旧的方向找，返回第一个与当前坐标直线距离不小于这个码数的点 |

`back` 的返回值是 `{"t", "pos", "map", "n", "distance_yd", "enough"}`，其中 `n` 表示这是最近第几个点。

- 没有足够远的点时，返回队列里离当前坐标最远的那个，同时 `enough: false`。
- 往回找时，遇到路径断开就停：相邻两点相距超过 `jump_yd`（默认 60 码，比如传送、炉石），或者相邻两点不在同一张地图。
- 以下情况返回 `None`：当前坐标离最近一个点超过 `jump_yd`；当前坐标与最近一个点不在同一张地图；码数小于等于 0；队列为空。

## ④ 给 5 个守护进程的数据 `data/guards/<角色名>.json`

每个守护进程只读自己的那个文件。文件里包含这一轮的全部数据，守护进程不需要再去读模块 1 的文件，所以不会出现两个文件分别来自不同轮次的情况。五个文件内容相同，只有 `self`、`trail`（自己的轨迹）和 `party_trails`（另外四个人的轨迹，守护选走位点用的真实点位，`decide/trees/realspots.py`）各不相同。

```json
{
  "schema": 1, "seq": 4, "time": "2026-12-04T08:28:48.74Z", "ts": 1796372928.74,
  "source": {"seq": 4, "ts": 1796372928.53, "time": "2026-12-04T08:28:48.53Z", "pid": 47040, "poll_s": 1, "failed": []},
  "main": {"name": "Owentank", "id": "2136", "pos": [-9435.0, -2236.0, 69.11], "since": 1796372928.71},
  "lead": [{"name": "Owentank", "state": "alive", "eligible": true}, "..."],
  "indicators": {"members": {"Owenheal": {"state": "alive", "hp_pct": 100, "...": "..."}}, "party": {"combat": false, "...": "..."}},
  "trail_settings": {"same_yd": 2.0, "max_points": 100, "jump_yd": 60.0},
  "collected": {"members": {"...": "模块 1 的原始数据"}, "mobs": ["..."]},
  "self": "Owenheal",
  "trail": {"points": [{"t": 1796372928.71, "pos": [-9435.0, -2236.0, 69.11], "map": 0}, "..."]}
}
```

- `main` 在没有主力时为 `null`。
- `ts` 是本模块写这个文件的时刻；`source` 是它所依据的那条采集记录：`source.ts` 是采集**发出这一轮读取请求的时刻**（数据真实的年龄按它算），`poll_s` 是采集周期，`failed` 是这一轮没读到的角色。守护判断数据是否过期时两个时间都看（见 decide/README.md）。
- `collected` 是模块 1 记录里的 `members` 和 `mobs`，原样保留，里面有攻击者清单、周围怪物的坐标等。
- `trail` 只放这个角色自己的位置队列。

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
| `trail_same_yd` | 2 | 0–50 码 |
| `trail_max_points` | 100 | 2–10000 个 |
| `trail_jump_yd` | 60 | 5–5000 码 |

每条记录处理前都会检查配置文件，改动立即生效。写错的值会被忽略，沿用当前值。

## 文件

- `indicators.py`：① 基础指标，纯函数。
- `lead.py`：② 主力，纯函数。
- `trail.py`：③ 位置队列，不依赖其他任何模块。
- `pipeline.py`：把 ①–④ 按顺序串起来，保存跨轮次的状态（最后一次活着的时间、当前主力、5 个队列）。
- `runner.py`：主循环，等新记录、跑流程、写 5 个文件、记日志（一条记录出错时记出错位置，即 traceback 最后三帧，第 1、10 次和之后每 60 次记一条）。过期的采集记录（按采集的 `ts`，也包括比现在晚 1 秒以上的）不处理。
- `config.py` / `config.json`：配置。
- `tests/`：离线测试，在根目录运行 `python -m unittest discover -s common/tests -t .`
