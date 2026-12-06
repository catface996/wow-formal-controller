# 视野缓存：给子 agent 的用法（2026-12-06 起，提交 928216c）

地址：`http://127.0.0.1:8771`（只能本机访问）。curl 时整个 URL 加引号。

## 最常用的 5 条

```
找东西（含 10 分钟前见过的固定 NPC）:  /api/sightings?name=sven&atlas=1&summary=1&near=Owenheal
按任务目标找（quest_log 的目标编号）:   /api/sightings?entry=1178,1621&summary=1&near=Owenheal
附近的任务 NPC:                          /api/atlas?role=questgiver&summary=1&near=Owenheal
地图百分比 -> 世界坐标:                  /api/mapcoord?zone=Duskwood&x=77.6&y=44.4
只要几个字段:                            /api/sightings?name=ghoul&fields=id,pos,alive,age_s&limit=5
```

- `summary=1`：一个名字一行，`pick` 是离 near 那个人最近的一只（不给 near 时是最新看到的一只），里面有 `id`、`pos`、`age_s`、`source`。
- `compact=1`：每条只回 id、name、entry、category、pos、zone、level、alive、hp_pct、roles、age_s、near_yd、source、marker_hint。
- `source`：`cache` 是 10 分钟内看到的；`atlas` 是固定 NPC 名录（重启也在），`age_s` 可能很大，位置是最后看到的。
- `marker_hint`：每个角色看到的 NPC 头上的任务标记和时间，只是提示。能不能交，要对具体角色用 `interact`（quests_completable）或 `quest_log` 的 complete 状态判断。
- 参数写错会回 400 和 `{"error": "..."}`。

## 地图换算

- `/api/mapcoord?zone=<区域名或 area id>&x=<百分比>&y=<百分比>` → `{"x", "y", "map_id", ...}`，可以直接给 move_to（z 用角色自己的或 path_plan 的）。
- `/api/mappct?map=0&x=..&y=..` → 所在区域和百分比。区域矩形会重叠，`candidates` 里列出全部。用 `?near=<角色>` 时 `zone` 取角色 status 里的区域；只给 map/x/y 时可以加 `&zone=<区域>` 指定，不给就取最小的矩形（可能不是游戏里的区域，实测 Tranquil Gardens 会显示成 Deadwind Pass，游戏里是 Duskwood）。返回的 `zone_by` 说明是怎么选的：`status zone` 或 `smallest`。

## 名录（atlas）

- 收：有服务角色（任务、商人、训练师、飞行管理员、银行、旅店……）或头上有任务标记的 NPC。
- 存：`data/atlas.json`，内存里一份给查询用。重启后还在。
- 现在是空的：上线（04:45 UTC）后还没人看到这类 NPC。进镇子后就会有。

## 实测结果（2026-12-06 04:45 重启后，Tranquil Gardens）

| 查询 | 字符数 |
|---|---|
| `limit=10`（旧的完整格式） | 5826 |
| `limit=10&compact=1` | 2084 |
| `summary=1&near=Owenheal`（全部 26 条，4 个名字） | 1075 |

- `/api/mapcoord?zone=Duskwood&x=77.6&y=44.4` → (-10515.9, -1261.9)。Darkshire 飞行点的真实坐标是 (-10515.5, -1261.7)，误差 0.5 码。
- `entry=abc` → 400。

## 测试

- 采集模块 87 个测试全部通过（视野缓存的测试从 14 个增加到 31 个）。新加的在改之前的代码上都会失败。
- 决策模块 388、共享模块 33、控制台检查全部通过。
- 地图换算用三个在游戏里核对过百分比的飞行点测过（哨兵岭 Thor、奥伯丁、十字路口），误差都小于 15 码。
