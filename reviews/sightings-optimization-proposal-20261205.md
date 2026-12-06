# 视野缓存优化方案（只讨论，没有改代码）

2026-12-05，回复 orca Supervisor（term_10fe661d）的讨论请求。对象：`collector/sightings.py`、`collector/sightings_http.py`（http://127.0.0.1:8771，本体 AutomationScript 2129144180604141569）。

## 先说结论

| 优先级 | 项 | 改什么 | 风险 |
|---|---|---|---|
| 1 | B 精简输出 | 加参数，默认行为不变 | 低 |
| 1 | C 按目标查（用 entry 号） | 加参数 | 低 |
| 1 | D 地图百分比换算 | 加两个接口，纯计算 | 低 |
| 2 | F 物体漏收 | 先在游戏里核实原因，再决定 | 低 |
| 2 | A 固定 NPC 长期保存 | 要用户先定：落不落盘 | 中（和用户原来的决定冲突） |
| 3 | E 任务标记 | 按角色原样记成提示（marker_hint），不判断能不能交 | 低 |
| 3 | G 外部世界数据 | 离线提取刷新点 | 中（可能和服务器不一致） |

我建议先做 B、C、D：都只是新增参数或接口，不增加对游戏的调用，改动只在 `sightings.py`、`sightings_http.py` 和测试。

## 逐条分析

### 问题 3 / B：返回量太大

实测：`limit=20` 返回 10 623 个字符，平均每条 531 个字符（每条带完整 state、seen_by、first_seen 等）。

建议新增两个参数，默认值不变：
- `compact=1`：每条只留 `name, entry, category, pos, level, alive, hp_pct, age_s, near_yd`，估计每条 100–120 个字符，约为现在的五分之一。
- `summary=1`：按名字聚合，一个名字一行：数量、活着几个、最近看到的那一只的坐标和 `age_s`（有 `near=` 时取离那个人最近的一只）。
- 还可以加 `fields=a,b,c`，自己挑字段。

为什么不改默认 limit：API 已经冻结（本体规则 sightings-api-frozen：端口 8771、只加不改）。页面自己传 `limit=1000`，改默认值伤不到页面，但可能有别的调用方依赖默认的 500。建议子 agent 统一带 `compact=1` 或 `summary=1`。

### C：按任务查

建议做 `entry=1178,1621`（模板号，逗号分隔），可以和 `near=`、`summary=1` 一起用，返回每个 entry 最近的一只。`quest=<任务ID>` 不建议做在缓存里。
- 已经核实过：`quest_log` 里 kill / gameobject 目标给的就是这个 entry 号，和从实体 id 解出来的一样（Mo'grosh Ogre 1178、Briarthorn 1621、Terenthis 3693）。按 entry 查比按名字查准，不会被同名或部分匹配干扰。
- 不做 `quest=` 的原因：采集器不读任务日志。每个角色的任务日志不一样，要读就得每轮多调 `quest_log` / `quest_detail`，而采集器是唯一读游戏的进程，每轮约 190 ms。子 agent 本来就读任务日志，由它把 entry 传进来更简单，缓存继续只读、不加调用。
- 物品掉落类目标（打怪掉物品）：任务日志只给物品，不给哪只怪掉。这一类仍要子 agent 自己知道怪名或 entry。

### 问题 6 / D：地图百分比换算

仓库里已经有现成数据：`data/coords-1.12.1/coords/out/zone_bounds.csv`。它从 1.12.1 客户端 DBC（WorldMapArea）提取，52 个区域，字段是 `y_left, y_right, x_top, x_bottom`，说明见同目录的 README。你们核实的公式和它一致：
- x = x_top − yp/100 × (x_top − x_bottom)
- y = y_left − xp/100 × (y_left − y_right)

建议新增两个接口：
- `/api/mapcoord?zone=Duskwood&x=45&y=60` → 世界坐标；zone 可以是区域名，也可以是 area id。
- `/api/mappct?map=0&x=..&y=..` → 世界坐标所在的区域和百分比。
  - 区域矩形会互相重叠，重叠时返回候选和 `zone_source`，规则沿用那份 README 的约定。

都是纯计算，不碰游戏。

### 问题 1 / A：固定 NPC 过期后查不到

冲突点：用户 12-05 定的是"直接放在内存中，不放json，不放Redis"。有两种做法，要用户选：
- **A1 只在内存里延长**：固定 NPC 保存 24 小时，怪仍是 10 分钟。不违背原来的决定，但采集器一重启就清空，今天光控制台就重启了 5 次。
- **A2 落盘一个只收固定 NPC 的小名录**（例如 `data/atlas.json`）：
  - 用 entry 加取整后的坐标去重，不用实体 id。实体 id 低 24 位是刷新编号，服务器重启后是否不变还没核实。
  - 只在新增或位置变化时写，在后台线程写，文件只有几 KB。
  - 记首次和最后看到的时间、位置、roles。
  - 需要用户同意修改原来"不放 json"的决定。

怎么判定"固定 NPC"：look 的 `roles` 里有 questgiver、vendor、trainer、flightmaster、banker、innkeeper 之类，或者 `kind` 是 npc 且友好。会巡逻的记最后一次看到的位置。查询时把这些和 10 分钟缓存合在一起，标明来源和 age。

我倾向 A2，由用户定。

### 问题 5 / F：不可交互的物体没收进来

缓存不挑物体：`category()` 对所有 `kind=object` 都收。所以漏掉有两种可能：
1. 服务器的 look 说明里写的是返回"可交互的物体"。如果这个物体 look 本身就不给，缓存无从收起。
2. 宽视野一次最多 40 个，最近的优先，object、npc、creature 三种混在一起。怪多的地方，物体被挤掉。

建议先核实：在 Q95 Mound of Dirt、Q983 Buzzbox 827 旁边，分别调 `look kinds=["object"]` 和现在宽视野的参数（`kinds=["object","npc","creature"], limit=40`），对比结果。
- 如果是第 2 种：宽视野改成按种类轮换（object、npc、creature 各一轮，各 40 个），游戏调用次数不变。
- 如果 `kinds=["object"]` 也没有：说明服务器不给，缓存这边做不了。

### 问题 4 / E：quest_status 不准（按用户意见：能不能交不由缓存判断）

用户的意见（Supervisor msg_faac23be6a4c 转述）：能不能交，不该由视野缓存来判断。

现状：缓存本来也没推断，只是照抄 look 里 NPC 头上的任务标记（`quest_status`）。问题出在两处：
- 字段名像结论。
- 五个人合并后，只留了"最近一次、离得最近的那个角色"看到的标记，分不清是谁的。

改法：
- 新增 `marker_hint: {角色: {"marker": 原样的标记, "seen_t": 看到的时间}}`，每个角色各记一条。API 冻结规则是只加不改，所以这是新增字段。
  - 说明里写明：这是服务器给那个角色的提示，不是结论。Darkmoon 奖券这类可重复任务，有标记也不代表真的能交。
- 原来的 `quest_status` 因为 API 冻结不能删。说明里改成"最近看到它的那个角色的标记，仅作提示，请看 marker_hint"。`compact=1` / `summary=1` 里不放它，只放 `marker_hint`。
- 缓存不推断 completable / available，也不做例外名单。
- 能不能交由子 agent 对具体角色判断：用 `interact` 回的 quests_completable，或 `quest_log` 里任务的 complete 状态。

### 问题 2 / G：只有走过去才会有

这是缓存的本质：只记看到的。看不到的东西只能靠两条路：
- **a. 探路**：你们的方案，见下一节。前哨看到的东西会自动进缓存。
- **b. 外部世界数据库**：cmangos classic-db 的 creature / gameobject 刷新点（coords 的 README 里提到过）。离线提取成"entry → 刷新点"表，缓存里没有时返回"数据库里的刷新点（未核实）"。
  - 代价：下载并提取一次，还要和服务器核对，例如拿 10 个已经看到过的 entry 和坐标比一比。服务器可能改过数据，结果必须标"未核实"。
  - 要用户决定做不做。

### 配合探路方案（本体规则 2129421582811004930）

- 现在每轮的 look 和宽视野已经收下所有成员看到的东西，前哨的也一样，这一点不用改。
- 可以改：宽视野现在每轮轮到一个人，每人 5 秒一次。前哨在前方 60–80 码时，可以让离队伍中心最远的人每隔一轮看一次，其余人轮换，总调用次数不变。
- 可选：加 `/api/coverage?zone=`，汇总最近 N 分钟各成员 look 时站的位置，按 50 码一格列出"看过的格子"，让探路的 agent 知道哪里还没看过。

## 风险

- 采集器是唯一读游戏的进程，每轮约 190 ms（1 秒一轮）。上面的改动都在 HTTP 线程或内存里完成，不加游戏调用。F 的按种类轮换只是换参数，不加次数。A2 的落盘放在后台线程、只在变化时写。
- API 冻结：上面全是新增参数、字段和接口，默认行为不变，页面不受影响。
- G 的外部数据可能和服务器不一致，必须标"未核实"。

## 测试方法

- 单元测试：`collector/tests/test_sightings.py`，HTTP 用 0 端口，不占 8771。每个新参数都有回归测试，改之前的代码上要失败。
- `mapcoord`：用你们核实过的三个点（Dustwallow 的 Fiora、Westfall 的 Thor、Ashenvale 的 Raene Wolfrunner）断言误差小于 15 码。
- 实测：
  - 精简输出前后的字符数对比，Duskwood 野外 `limit=10` 现在约 6000 字符。
  - F：在那两个任务物体旁核实。
  - A：重启采集器后再查 Sven Yorgen。
- 改完要重启控制台才生效。采集器启动时读一次端口，其他改动都在代码里。

## 需要用户定的

1. A：只在内存里延长（A1），还是落盘（A2，等于修改原来"不放 json"的决定）？
2. G：要不要用外部世界数据（可能不准）？
3. 顺序：我建议 B、C、D 先一起做，再在游戏里核实 F，再做 A；E 和 G 放后面。
