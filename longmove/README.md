# 长途移动（longmove）v1

用户 2026-12-06："能提供 plan，就能提供长途 move"，"先实现一个版本试下效果"。

输入目的地，用寻路模块（`route/`）规划路线，然后带五个人一起走过去。v1 做步行和飞行；坐船、电梯 / 地铁 / 传送门、炉石会停下，交回给执行者。

## 怎么用

- 控制台（WOW-蜥蜴脑）顶栏点「长途移动」：第一次点会在后台启动 `python -m longmove serve`（控制台的子进程，控制台退出它也退出），然后打开它的页面。
- 页面：填目的地，点「规划」只看路线，点「出发」规划并开始走，「停止」随时停（主力停在原地）。
- 目的地写法和 `route` 一样：`0:-3793,-782,9`（地图:x,y,z，0 东部王国、1 卡利姆多），或 `node:Menethil`（飞行点、码头的名字片段）。起点总是主力（module 2 的 main，一般是 Owentank）现在的位置。
- 命令行：`python -m longmove plan --to node:Menethil` 只打印路线（JSON），什么都不动。

## 接口（127.0.0.1:8772，端口见 `longmove/config.json`）

| 请求 | 作用 |
|---|---|
| `GET /` | 页面 |
| `GET /api/longmove` | 状态：phase（idle 空闲 / moving 移动中 / arrived 已到达 / stopped 已停止）、wait（在等什么）、why（停下或到达的原因）、当前段、各段、最近 20 条事件、规划的提示 |
| `POST /api/longmove/plan` `{"to": ...}` | 只规划，返回 route 的完整计划 |
| `POST /api/longmove/start` `{"to": ...}` | 规划并出发；正在移动时拒绝 |
| `POST /api/longmove/stop` | 停止，主力停在原地 |

POST 必须是 `Content-Type: application/json`，而且只能来自没有 Origin 的程序（执行者、脚本）或这个服务自己的页面：浏览器里别的网页不能让角色动。

## 怎么走

```mermaid
flowchart TD
    S["出发：route 规划（从主力到目的地）"] --> G{"下一段是什么"}
    G -- 步行 --> P["主力 path_plan 到这一段终点"]
    P --> Q{"path_plan 结果"}
    Q -- "complete / truncated" --> M["主力 move_to 沿路点往前 40 码（游泳时 8 码）\n其余四人跟随主力"]
    Q -- "partial（到不了终点）/ portal / no_path / too_long" --> H["走到能到的地方，停下交回给执行者"]
    M --> C{"每秒检查"}
    C -- "队伍在打（travel 是 released / fight，或有人在战斗而不是 hold）" --> F["主力停在原地，等打完\n打完 3 秒后休息：有人血 < 60% 或治疗蓝 < 40%，最多 120 秒"]
    F --> P
    C -- "有人离主力 > 30 码" --> W["主力等他；等 40 秒还不来就停下"]
    W --> C
    C -- "6 秒走不到 2 码" --> K["卡住：重新 path_plan；第 3 次停下"]
    K --> P
    C -- "到了这一段终点" --> G
    C -- "继续" --> M
    G -- 飞行 --> A["视野里找主力 40 码内的飞行管理员\n五人走到它旁边"]
    A --> B{"五人的 flight_map 里都有目的地航点吗"}
    B -- 有 --> Y["五人各自 fly，等全部起飞、全部落地"] --> G
    B -- "有人没有" --> N["谁都不飞，停下说明是谁"]
    G -- "坐船 / 连接 / 炉石" --> X["停下，给出这一段的做法，交回给执行者"]
    G -- 没有了 --> E["到达"]
```

要点：

- **赶路不还手照旧**：路上被打，module 2 判成 hold（血都在 50% 以上、怪少、没有精英）时继续走，这就是 hold 的用途；判成 released / fight 时才停下让守护打。被打的第一秒 module 2 可能还没判（它晚一轮），给它 2 秒（`hold_grace_s`）。
- **一次只给主力一个 move_to**，最多 40 码远：打起来时主力不会一口气跑出 150 码（服务器 move_to 一次最多走约 150 码）。
- **跟随**：其余四人离主力超过 8 码就发一次 follow（每人最多 5 秒一次）。治疗和法师的守护本来也会跟随主力，两边发的是同一个命令。
- **大撤退、有人在飞行 / 交通工具上**：暂停。**有人死了、主力换了人**：停止。
- 打完以后从主力当时的位置重新 `path_plan`。

## 谁在控制角色

长途移动进行中，主力的移动归长途移动；守护只在战斗时接管（它们照常决策）；执行者不要同时给这五个人发移动命令，要改目的地就先 `stop` 再 `start`，状态看 `GET /api/longmove`。

## 配置 `longmove/config.json`（都可以不写，默认值在 `longmove/config.py`）

| 键 | 默认 | 说明 |
|---|---|---|
| `port` | 8772 | 只监听 127.0.0.1 |
| `step_yd` / `swim_step_yd` | 40 / 8 | 主力一步走多远；游泳时短一点（岸边有导航网格的洞） |
| `reach_yd` / `resend_s` | 6 / 2 | 离这一步终点 6 码就发下一步；停下 2 秒没到就重发 |
| `stuck_yd` / `stuck_s` / `max_strikes` | 2 / 6 / 3 | 卡住的判断和次数 |
| `follow_yd` / `follow_every_s` | 8 / 5 | 跟随 |
| `group_yd` / `straggle_max_s` | 30 / 40 | 等掉队的人 |
| `calm_s` / `hold_grace_s` | 3 / 2 | 战斗结束的判断；等 module 2 判 hold |
| `rest_hp_pct` / `rest_mana_pct` / `rest_max_s` | 60 / 40 / 120 | 打完以后的休息 |
| `fm_near_yd` / `fm_gather_yd` / `gather_max_s` | 40 / 5 / 30 | 飞行管理员 |
| `takeoff_max_s` / `flight_max_s` | 10 / 600 | 起飞和落地的超时 |

## 日志

`logs/longmove.jsonl`，一行一个事件：serve / start（路线各段）/ segment / path（path_plan 的结果）/ step（每个 move_to）/ pause / calm / resume / wait / stuck / halt / fly_master / fly / landed / segment_done / end（到达）/ stop（原因）/ call_failed / exit。和其他模块日志一样按天、按大小归档。

## 已知限制（v1）

- 不坐船、不走电梯和传送门、不用炉石；副本里不能用。
- 规划不知道每个人开过哪些航点（`route/config.json` 的 `known_nodes` 是空的），飞不了要到飞行管理员旁边 `flight_map` 时才知道。
- 看不到的怪躲不了：视野外没有数据，路上靠赶路不还手和守护。
- 没有吃喝：休息只是等自然恢复，最多 2 分钟。
- path_plan 能走的路，实际不一定能走（水里、陡坡）：卡住 3 次就停下交回。

## 测试

    python -m unittest discover -s longmove/tests -t .
