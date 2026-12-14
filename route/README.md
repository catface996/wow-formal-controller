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

JSON 顶层还有两个字段：`verify_errors`（验证时 `path_plan` 调用失败的段数，大于 0 说明游戏服务有问题，这些段没验证）和 `end_unconfirmed`（终点从队员所在区域走不到，最后一段步行又没验证：终点在岛上时路线可能是对的，否则要核对终点坐标）。

坐标：x、y 超出 ±17067，或不在该大陆任何区域地图里，直接报错。从地图百分比换算的点 z 往往不准：path_plan 停在终点正上方或正下方 60 码以内、水平 5 码以内，就算到达，`move_to` 用 path_plan 给出的地面点。

## 验证怎么做

`path_plan` 只能从角色当前位置出发，所以：

1. 某个角色站在这段的起点（5 码内，或起点就是 `char:` 那个角色）：直接 `path_plan` 终点。
2. 否则找同地图离起点最近的角色，分别 `path_plan` 起点和终点。两个都到 = 连通；一个到、另一个确定到不了 = 不可达；其他情况 = 未能验证。
3. 码头点在水上，不在导航网格里：先按原坐标试，不行再把 z 抬高 6 码（船甲板的高度）试一次。停在 40 码内算到达；停在 500 码外说明根本没到港口，算到不了；中间的情况记为未能验证。量到的栈桥点可以写进配置 `dock_points`，之后按普通点验证。
4. 终点（或起点）本身不在可行走的地面上（path_plan 回答 no_path，比如点在空中、山体里）：直接报错，让你换坐标。只有 no_path 的 `actual_end` 离点超过容差（path_plan 把 z 挪到了别处的地面上）或者没有 `actual_end` 时才这样算；`actual_end` 就在点上（容差以内）时，no_path 只是一条从角色到这个点的直线，说明不了是哪头的问题，记为未能验证。缓存里以前记下的"点不在地面上"结论，`actual_end` 离点 2 码以内的也不再算数（2026-12-11：铁炉堡飞行点因为一条停在 0.5 码处的 no_path 被当成不在地面上，从哪里都规划不过去）。

每次 `path_plan` 的结果都会记下来，组成"哪些点属于同一片可行走区域"的知识：已知在同一片的两点不再调用 path_plan；已知分属两片的，任何一串步行都连不过去（站在一起、相距 10 码内的角色也算同一片）。飞行点、码头和连接（电梯、地铁、传送门）的两端（双方阵营的，以及离它们在各自容差以内的点）不管缓存里怎么记，都不会被当成"不在可行走的地面上"（2026-12-11：铁炉堡矿道地铁入口被同一批误判记成死点，从铁炉堡出发的规划用不上地铁）；0 码的步行（从 `node:X` 出发走到 X 本身这类）不会被任何结论挡住。规划时还有两条规则：走到码头就必须上船，不能把码头当中转点继续步行；同一条船在一条路线里最多坐一次。

角色位置优先读采集模块的 `data/snapshot.json`（10 秒内的才用），不额外调用 `status`；只有采集模块没在运行时才读 `status`（五个角色同时读）。

`path_plan` 并行调用：一轮规划里所有待验证的步行段同时验证，同一段起点和终点的两次 `path_plan` 也同时发出。每个角色最多同时开 `sessions_per_member` 个会话（默认 4，用到才开，常驻时保留复用），所以同一个角色也能并行。实测 4 次调用并行约 60–110 ms，一次接一次约 240–290 ms。代价是不再"发现一段走不通就停"：同一轮里的其他段也会验证完，调用次数可能略多，但结果都进缓存，下一轮直接用。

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
| `parallel` | 8 | 同时验证的步行段数上限 |
| `sessions_per_member` | 4 | 每个角色最多同时开几个 MCP 会话给 `path_plan` 用 |
| `known_nodes` | `{}` | 每个角色已发现的飞行节点 id，例如 `{"Owenlight": [2, 4, 6, 26]}`。没配时按全部飞行点规划并提示 |
| `dock_points` | Auberdine 去鲁瑟兰的栈桥 | `"<航线id>:<途经点序号>": [x, y, z]`，码头在栈桥上的真实点 |
| `transports` | 8 条船和飞艇 | 船的中文名和阵营，航线 id 见 `coords.json` |
| `boat_penalty_s` | `{"295:7": 800}` | 船段只在规划里多算的秒数（显示的时间不变）：`"<航线id>"` 整条船，`"<航线id>:<停靠点序号>"` 只算到这一站下船的船段。295:7 是 Menethil 的 Auberdine 船码头，下船会落在船底下的水里（指挥官 msg_83ec6073f7f4） |
| `members_from` | `collector/config.json` | 五个角色和各自的 MCP 服务器 |

`route/links.json` 用来补客户端数据里没有的连接（电梯、矿道地铁、传送门），格式写在文件里，目前为空。只添加有人实际站过的点。

## 已知限制

- 飞行和坐船的时间是估算：速度没实测，等船按平均值算，没有读 `departs_in_sec`。
- 游戏没有接口能在不站到飞行管理员旁边的情况下查已发现的飞行点，所以要么配置 `known_nodes`，要么接受"可能飞不了"的提示。
- 没有电梯、地铁、副本入口和城内传送门的数据（需要服务器数据库的 `areatrigger_teleport` 和游戏对象表）。同地图的传送门 `path_plan` 会自己提示。
- 起点或终点在副本里时只给提示，不规划进出副本。
- 只有队员所在的地图能验证；别的大陆上的步行段标为未能验证，走到时再 `path_plan`。
- 结论以 `path_plan` 为准，它和真人能走的路不一定一样。实测（2026-12-05）：从洛克莫丹 `path_plan` 去铁炉堡飞行点停在 (-5132, -2017, 440)，所以本工具不会规划从洛克莫丹步行去铁炉堡。
- 不可达结论会传递：一条错误的不可达结论会挡住整片区域。结果可疑时用 `--fresh`，或 `cache --clear` 清掉。

## 测试

    python -m unittest discover -s route/tests -t .
