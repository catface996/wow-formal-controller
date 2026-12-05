# 寻路工具（route）

给出起点和终点，在飞行航线、船和步行组成的交通图上求最快路线，输出多段计划。每段步行用游戏的 `path_plan` 验证（只读，不会移动角色）；验证出走不通的步行会被排除，然后重新规划。

数据来自 `data/coords-1.12.1/coords/out/coords.json`（1.12.1 客户端 DBC，说明见那里的 README）。启动时整份加载进内存，单次规划（不含验证）在 5 ms 以内。

## 用法

在项目根目录（`wow-formal-control`）运行：

    python -m route plan --from char:Owenlight --to "node:Sentinel Hill"
    python -m route plan --from "1:6200,580,1.8" --to "0:-8840.6,489.7,109.6" --detail
    python -m route plan --from @Owenlight --to node:Ironforge --hearth
    python -m route plan --from node:Auberdine --to node:Darkshire --no-verify --json
    python -m route serve                      # 常驻：数据、游戏会话、验证缓存都留在内存里
    python -m route plan --server --from char:Owenlight --to node:Astranaar   # 问常驻进程
    python -m route nodes Menethil             # 查飞行点、码头的名字和坐标
    python -m route nodes --map kalimdor
    python -m route cache                      # 看验证缓存；--clear 清空

起点和终点支持三种写法：

| 写法 | 含义 |
|---|---|
| `<地图>:x,y,z` | 世界坐标，地图写 `0` / `1` / `ek` / `kalimdor` 或地图名 |
| `node:<名字片段>` | 飞行点、码头或连接的名字（英文，不分大小写），例如 `node:Auberdine` |
| `char:<角色>` 或 `@<角色>` | 这个角色现在站的位置 |

`plan` 的选项：

| 选项 | 作用 |
|---|---|
| `--char NAME` | 按谁的已发现飞行点和炉石来规划；默认取 `--from` 里的角色 |
| `--no-verify` | 只按图规划，不调用 `path_plan` |
| `--hearth` | 允许用炉石：读这个角色的 `status.home`，起点可以直接传到炉石点。不检查冷却 |
| `--known 2,4,26` | 已发现的飞行节点 id，覆盖配置里的 `known_nodes` |
| `--faction alliance/horde` | 阵营，默认读配置 |
| `--max-walk YD` | 规划时单段步行的直线上限（默认 3000 码，0 = 不限）。没有路线时会自动放开一次，并给出提示 |
| `--fresh` | 不用缓存里的验证结论 |
| `--json` | 输出完整 JSON（脚本和其他 agent 用这个） |
| `--detail` | 文字输出里再加上每段步行的验证经过和路点 |
| `--server [URL]` | 交给常驻的 `serve` 进程算，默认 `http://127.0.0.1:8770` |

退出码：0 = 有路线，1 = 没有路线或请求有错，2 = 连不上常驻进程。

## 输出

每段包含：类型（步行 / 飞行 / 坐船 / 连接 / 炉石）、起止地点和坐标、预计秒数、距离、花费，以及"做法"一栏（该调用哪些 MCP 工具）。步行段还带验证结论：

| 结论 | 含义 |
|---|---|
| 已验证 | 有角色就站在这段的起点，`path_plan` 到终点 complete（或停在终点容差以内）。距离换成实测值 |
| 可达(连通) | 起点没有角色，但同地图最近的角色到起点、到终点都走得通，说明两点在同一片导航网格上。距离仍是估算，上限是两条路线长度之和 |
| 需穿传送门 | `path_plan` 给出了 portal：先走到传送门，落地后再 path_plan |
| 大概率可达 | 路线长过一次 path_plan 能算的范围（truncated），已算出的部分是真实路线 |
| 未能验证 | 这张地图上没有能用的角色（死亡、在飞、在船上不算），或两点都超出范围 |
| 不可达 | 只会出现在中间过程里：最终路线一定不含已判定不可达的步行 |

JSON 里步行段的 `how` 用 `actual_end`（path_plan 实际能到的点）作为 move_to 目标；码头是船停的位置，在水面上，所以走到码头一般会停在栈桥上 10–40 码处，这时 `board_transport` 已经够得着。

## 验证怎么做

`path_plan` 只能从角色当前位置出发，所以：

1. 某个角色站在这段的起点（5 码内，或起点就是 `char:` 那个角色）：直接 `path_plan` 终点。
2. 否则找同地图离起点最近的角色，分别 `path_plan` 起点和终点。两个都到 = 连通；一个到、另一个确定到不了 = 不可达；其他情况 = 未能验证。
3. 码头点在水上，不在导航网格里：没到不能说明走不通，只记为未能验证；先按原坐标试，不行再把 z 抬高 6 码（船甲板的高度）试一次。量到的栈桥点可以写进配置 `dock_points`，之后按普通点验证。

角色位置优先读采集模块的 `data/snapshot.json`（10 秒内的才用），不额外调用 `status`；只有采集模块没在运行时才逐个读 `status`。一次规划通常调用 `path_plan` 1–10 次，每次约 50–150 ms。

结论（已验证 / 连通 / 需穿传送门 / 不可达）写进 `data/route/verify_cache.json`，导航网格不会变，所以下次直接用。怀疑结论有误时用 `--fresh` 或 `cache --clear`。

## 配置 `route/config.json`

| 键 | 默认 | 说明 |
|---|---|---|
| `faction` | `alliance` | 只用本阵营（和双方共用）的飞行点和船 |
| `speeds.run_yd_s` | 7.0 | 跑步速度（码/秒）。有坐骑时调大 |
| `speeds.walk_detour` | 1.3 | 估算步行距离 = 直线距离 × 这个系数 |
| `speeds.flight_yd_s` / `flight_overhead_s` | 30 / 15 | 飞行速度和每次上下飞行的额外秒数。**未实测** |
| `speeds.boat_yd_s` / `boat_overhead_s` / `boat_wait_s` | 30 / 10 / null | 船速、上下船额外秒数、平均等船时间（null = 按航线长度推算一圈的一半）。**未实测** |
| `speeds.map_change_s` / `hearth_s` | 10 / 30 | 跨地图读图时间，炉石读条加读图 |
| `tolerance_yd` | point 5，flight 10，dock 40，link 8 | 步行停在离目标多近算到达 |
| `dock_max_dz` | 15 | 码头的高度容差（board_transport 允许上下 15 码） |
| `max_walk_yd` | 3000 | 见 `--max-walk` |
| `max_rounds` | 12 | 最多"规划—验证—排除"几轮 |
| `known_nodes` | `{}` | 每个角色已发现的飞行节点 id，例如 `{"Owenlight": [2, 4, 6, 26]}`。没配时按全部飞行点规划并提示 |
| `dock_points` | Auberdine 去鲁瑟兰的栈桥 | `"<航线id>:<途经点序号>": [x, y, z]`，码头在栈桥上的真实点 |
| `transports` | 8 条船和飞艇 | 船的中文名和阵营，航线 id 见 `coords.json` |
| `members_from` | `collector/config.json` | 五个角色和各自的 MCP 服务器 |

`route/links.json` 用来补客户端数据里没有的连接（电梯、矿道地铁、传送门），格式写在文件里，目前为空。只添加有人实际站过的点。

## 已知限制

- 飞行和坐船的时间是估算：速度没实测，等船按平均值算，没有读 `departs_in_sec`。
- 游戏没有接口能在不站到飞行管理员旁边的情况下查已发现的飞行点，所以要么配置 `known_nodes`，要么接受"可能飞不了"的提示。
- 没有电梯、地铁、副本入口和城内传送门的数据（需要服务器数据库的 `areatrigger_teleport` 和游戏对象表）。同地图的传送门 `path_plan` 会自己提示。
- 起点或终点在副本里时只给提示，不规划进出副本。
- 只有队员所在的地图能验证；别的大陆上的步行段标为未能验证，走到时再 `path_plan`。

## 测试

    python -m unittest discover -s route/tests -t .
