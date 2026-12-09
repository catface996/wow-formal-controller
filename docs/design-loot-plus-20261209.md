# 设计：loot+（战后拾取增强版）——Supervisor 已批准（msg_2dcfee364331，改动见第 11 节）

- 日期：2026-12-09（文中日志时间都是 UTC）
- 来源：Supervisor msg_6874e0192fff；用户 2026-12-09 05:30 UTC 批准（"是不是可以让蜥蜴脑开发一个loot工具的增强版本？" → "那就安排蜥蜴脑来开发一个"）。
- 状态：**设计已批准（2026-12-09 06:05 UTC，msg_2dcfee364331），第 11 节的决定和改动覆盖前文**。分支 `lootplus-design`（从 main 44402d1）。Supervisor 审过才写代码；写完要单元测试 + 变异检查 + 独立审查；上线只在野外或城里、脱战、没有长途移动时。
- 读过的（只读）：工具说明 `loot_tool_help.json`（loot、loot_assign、loot_roll、set_loot_method、destroy_item、item_info、quest_log、quest_detail、inventory、equipment、skills、use_object、move_item、party、look）；`longmove/engine.py` 的战后拾取（`_loot_begin` / `_loot_tick` / `loot_corpses` / `loot_result`）和 `longmove/live.py` 的退避跟随；`collector/runner.py`（包裹读数、退避、每轮 look 的参数）、`collector/record.py`、`collector/sightings.py`；`common/travel.py`、模块 2 的 retreat 输出；`decide/settings.py`、`decide/config.json`；`heal-guard-app` 的日志接入（`main.js` EXTRA_LOGS、`renderer.js` 格式函数）；orca 的 `stat_profiles.json`、`gear_optimizer.py`、`junk_audit.py`、`bagaudit.py`、`item_info_cache.json`、`issue-dm-loot-20261208.json`；wow-formal-control 的 `logs\`（含 archive）和 `data\snapshot.json`、`data\guards\*.json`。

## 0. 摘要（关键决定）

1. **放在哪**：新包 `lootplus/`（自己的代码、测试、配置、日志），**跑在 longmove 服务进程里**（`python -m longmove serve` 的主循环里多一个 `looter.tick()`），和长途移动共用同一个 `Live`：同一套 MCP 连接、同一份每人调用间隔、同一个退避状态。不开第六个进程，不改五个守护。
2. **触发**：三种：战后自动（开关 `auto`，默认关）、长途移动的拾取步骤交给它（开关 `longmove_delegate`，默认关）、按请求（`POST /api/loot/run`，舵手打完怪调一次）。全部脱战 5 秒、没有大撤退、没有赶路不还手、没有长途移动、没有退避时才开始；有人进战斗、撤退、舵手动手就停。
3. **给舵手让位（不读 events）**：一个手动锁 `POST /api/loot/hold`，加上从记录里看出来的三种迹象：主力被别人走动（模块 2 的 travelling）、坦克 / 骑士 / 盗贼脱战时被别人移动、计划好的尸体被别人捡了。让位时 loot+ 一个命令都不发。
4. **尸体从哪来**：采集器加一个"尸体窗口"：战斗结束后 90 秒内，每轮 look 去掉 `alive: true`，尸体随原来的 look 一起来，**不多一次调用**；记录里新增 `corpses`，带"每个队员看到能不能捡（can）"。工具说明写明 can 是对看的人而言的，所以第一个人捡完后谁还看到 can，就是他自己那份任务物品（Q290 的钥匙就是这种）。
5. **任务物品**：不需要事先有"哪个怪掉哪个物品"的表：先由一个人捡走钱和公共物品，再让还看到 can、任务日志里有未完成收集目标的人各捡自己那份（5.2 会从 loot 回复里慢慢学一张掉落表，只用来挑第一拾取人，没有也能用）。任务日志由采集器每人每 600 秒读一次（几个人同时到期就轮流，一轮最多读一个人，和包裹读数一样）。
6. **包满**：捡之前按快照的空格数检查，不够就先删；删只按**允许名单**（灰色、白色的肉 / 皮 / 蛋 / 材料的明确 id 表、不比身上最小的包大的空包），**禁止名单先查**（蓝色及以上、任务物品、食物、水、药水、卷轴、布、宝石、配方、钥匙、任何人任务日志里的物品……）。删之前现读一次背包和五个人的任务日志，按 id + 格子删。默认只"演练"（日志写"会删什么"）。
7. **副本装备**：master loot 下由 Owentank 捡，按训练过的武器技能、护甲类型、属性权重（`stat_profiles.json`）、和身上装备比较的提升来分；拾取绑定的蓝装只给能用且有提升的人；坦克永远不拿双手武器；拿不准就给 Owentank 并报告。
8. **调用量**：估计每天约 6,000 次（约 0.07 次/秒），是采集器今天约 13 次/秒的 0.5 % 左右；单轮最多每人每秒一次。
9. **开关默认全关**：`lootplus/config.json` 的 `mode` 默认 `off`；每个部分（拾取 / 清理 / 装备）可以单独"演练"或"开"。
10. **分阶段**：0 采集器准备 → 1 任务物品 + 汇总（先演练，再按请求，再自动）→ 2 包裹清理（先演练一天，Supervisor 看过名单再开）→ 3 副本装备分配（先在副本里演练对比）。

## 1. 为什么要做（2026-12-07 ~ 12-09 的证据）

| 问题 | 证据 |
|---|---|
| 任务物品一人一份，要各自捡 | Q290 的钥匙：五个人只有 2 个拿到，另外 3 个等 Captain Halyndor 刷新约 10 分钟（任务说明）。工具说明："a normal item that is a quest objective follows this method"；FFA 下多份掉落的任务物品要每人自己 loot。 |
| master loot 没看武器技能 | 2026-12-08 死亡矿井：Emberstone Staff 5201（蓝、法杖、拾取绑定）给了没法杖技能的 Owenlight，Cruel Barb 5191（蓝、单手剑、拾取绑定）给了没剑技能的 Owenblade，两件都废了（AgentIssue wow:issue:deadmines-master-loot-weapon-misassigned，`orca\issue-dm-loot-20261208.json`：13 件里 4 件错、2 件挽回不了；之后试过交易，拾取绑定的东西交易窗口放不进去）。 |
| 包满丢东西 | 采集器 12-08 记了 32 次"包裹低"（≤4 格），Owentank 13 次；12-09 到 05:45 又 12 次；快照里 Owentank 现在 3/54。longmove 12-07 有 25 次 bag_full、12-08 3 次、12-09 7 次；12-08 17:59 Owentank 在 Torn Fin Oracle 上留下了 **Murloc Head（任务物品）** 和 Thick Murloc Scale（bags_full）；12-09 02:43 留下 Moss Agate（宝石）。Owentank 包满时丢了 Dalaran Sharp（任务说明）。 |
| group 拾取的 roll 没人回 | 死亡矿井之前装备在 roll 里过期（现在改成野外 free_for_all / 副本 master）。longmove 日志 12-07 22:59–23:43 的 loot 回复里有 round_robin 剩余物品（Silk Cloth、Healing Potion…归别人），说明那时拾取方式不是 FFA。 |
| 打完手动一具一具捡，慢，漏人 | 12-08 全天：守护对怪的攻击 / 施法按 20 秒间隔分段，共 **551 场战斗、约 1,104 只怪**（平均每场 2.0，中位数 1，最多 11；1 只 316 场、2 只 101、3 只 54、4 只 32、5 只 24、6 只以上 24）。longmove 只在赶路时捡了 **71 具**（12-07 是 281 具），其余全靠舵手 / 大副手动或漏掉。longmove 跳过的尸体里最多的原因是"20 码内有活着的敌人"（12-07 67 次、12-08 20 次）。 |

longmove 的战后拾取（2026-12-07 起）只管赶路中的战斗、只让一个人（loot_owner 或最近的人）捡、包满就跳过、不删东西、不做 master 分配、不管任务物品的份额。

## 2. 放在哪里

### 2.1 几种做法比较

| 做法 | 好处 | 问题 |
|---|---|---|
| A 放进五个守护（`decide/trees`） | 每个角色自己走、自己捡 | 谁先捡、master 分给谁、删什么，都要看五个人的包和任务，守护是一人一棵树；一轮一个动作，多步骤慢；守护的原则是"补位，不让位"（wow-guards-fill-in-never-yield），loot+ 却必须给舵手让位；守护改动要整台控制台重启，副本里不能做。 |
| B 写进 longmove 的 `Walker` | 已有拾取、走位、退避跟随 | Walker 是"一趟移动"的状态机（engine.py 约 2,900 行），赶路以外的战斗也要捡；混在一起难测难审。 |
| C 第六个进程 `python -m lootplus` | 完全独立 | 再开 5 条 MCP 连接；退避跟随要再写一份，每人的调用间隔变成两份各算各的（违背"统一一个退避状态"）；和 longmove 抢主力的移动要跨进程加锁；控制台要多一个按钮和子进程。 |
| **D 新包 `lootplus/`，跑在 longmove 服务进程里（选这个）** | 和 longmove 共用一个 `Live`：同一套 MCP 连接、同一份每人调用间隔（`Live._pace` / `sent_t`），采集器发布的退避只有一个人在跟；"现在谁在动主力"在同一个进程里用内存判断；控制台已经在启动时把 longmove 当子进程起来、退出后 5 秒内重启；新版本写 `logs/longmove.stop` 就上线，不用整台控制台重启 | longmove 服务多一份活：loot+ 的错误不能拖垮 longmove，所以 loot+ 的 tick 单独 try/except，出错只停 loot+ 这一轮，写 error 行。 |

### 2.2 选定做法的细节

- 代码：`lootplus/`：`README.md`、`config.py`（配置和每次 tick 重读）、`plan.py`（纯函数：尸体筛选、谁先捡、谁还要捡）、`bags.py`（纯函数：空格计算、删除计划、允许 / 禁止名单）、`gear.py`（纯函数：能不能用、打分、分给谁）、`items.py`（物品属性缓存）、`runner.py`（`Looter`：`tick(now)`、`start_run(reason, **limits)`、`stop(why)`、`hold(by, s)`、`state()`）、`http.py`（`/api/loot*` 的处理函数）、`tests/`。
- 宿主：`longmove/__main__.py` 在建好 `Walker` 后建 `Looter(live, walker, cfg_path)`；主循环在同一个 `with lock` 里先 `walker.tick()` 再 `looter.tick()`，两个各自 try/except。`longmove/http.py` 把 `/api/loot`、`/api/loot/run`、`/api/loot/hold`、`/api/loot/release` 转给 `lootplus/http.py`。
- 读：采集器的快照记录（通过 `Live`，新加一个 `Live.record()` 取原始记录，不改 `compose`，免得动 longmove 的字段契约测试）、模块 2 的 travel / retreat / main（`Live.view()` 已有）、采集器新写的 `data/party_items.json`（第 4 节）、守护的 `data/decisions/<角色>.json`（只看最后一个动作，判断移动是不是守护自己发的）。**loot+ 自己不轮询**。
- 调用：只有动作和"跟着动作的读取"，全部走 `Live.call`（退避时每人间隔 pace_s 3 秒、忙就隔 pace_s 重发一次）：`move_to`、`loot`、`loot_assign`、`destroy_item`；删除前的 `inventory` / `quest_log`；新物品的 `item_info`；master 分配前过期的 `equipment`；拾取方式不明时的 `party`；开关打开时的 `set_loot_method`、`loot_roll`。**不调 `events`，不调 `look`**。
- 日志：`logs/lootplus.jsonl`，经 `collector/logfile.append` 写（按天 / 20 MB 归档，wow-guard-logs-rotation）。
- 控制台：不加新按钮（longmove 已经是子进程）；`main.js` 的 EXTRA_LOGS 加 lootplus 的几种行（第 7 节）。

## 3. 什么时候捡、什么时候停、怎么给舵手让位

### 3.1 三种开始方式

1. **按请求**：`POST /api/loot/run {"wait_s": 0-120, "why": "..."}`。舵手（或大副、Supervisor）打完怪调一次，"帮我捡"；`wait_s` 大于 0 就等这一轮结束再回汇总（和 longmove start 的 `wait_s` 一样，省轮询）。只要 `mode` 是 `live`，`auto` 关着也能用。**第一阶段的实地试验就用这个**。
2. **长途移动的拾取步骤**（`longmove_delegate: true` 且 loot+ 的拾取部分是 `live`）：`Walker._loot_begin` 不再自己 look，改为 `looter.start_run("longmove", loot_yd=30, enemy_yd=20 或撤退后 40, max_s=loot_max_s)`，walker 进入等待（wait key `loot`，"loot+ 拾取中"）直到这一轮结束，然后照常休息 / 停下 / 继续走。开关关着或 loot+ 不是 `live`：longmove 自己的拾取和现在一模一样（有测试逐个事件比对）。
3. **自动**（`auto: true`）：长途移动之外的每场战斗后，满足 3.2 的条件就开始。

### 3.2 自动开始的条件（全部满足，每个 tick 从记录判断）

1. `mode` 为 `live`、`auto` 为 true、拾取部分为 `live`。
2. 记录新鲜（`now - ts` ≤ 3 秒），模块 2 的输出新鲜（≤ 3 秒）。
3. 平静：没有队员 combat / attacked / 有 attackers，记录里没有以队员为目标的怪，持续 `calm_s` 5 秒（守护的 `FIGHT_CALM_S` 是 3 秒，多等 2 秒让守护先收尾）。
4. 模块 2 的 retreat 是 idle，且上次撤退结束已过 5 秒；travel 是 idle（不是 travelling / hold / released / fight）。
5. 没有长途移动在走（`walker.phase` 不是 `moving`；赶路中的战斗由方式 2 处理）。
6. 没有 hold（3.4 Y1），最近 `yield_s` 30 秒没有让位迹象，记录的 `backoff` 是 null（退避中不开自动轮，按请求的可以，照退避节奏走）。
7. 主力活着、在地上（不在飞行 / 交通工具上）。第一、二阶段只在大陆（地图 0、1）；副本从第三阶段起。
8. 有可捡的尸体（3.6、3.7），至少有一个能捡的人。

每轮有编号；捡过或放弃的尸体 id 记 15 分钟，不会捡第二遍（除非 3.6 里说的"腾出空格再捡一次"）。

### 3.3 停止条件（任何一条，每个 tick 检查）

- 有人进战斗 / 被打 / 有怪以队员为目标；大撤退开始；travel 变成 hold / released / fight。
- 让位迹象（3.4）或 hold。
- 长途移动开始（`Walker.start` 先调 `looter.stop("longmove start")`）；方式 2 下 longmove 自己停了。
- 一轮超过 `run_max_s` 60 秒（方式 2 用 longmove 的 `loot_max_s` 30 秒）。
- 被 loot+ 移动的队员死亡、读不到 3 秒、换了地图。
- 开关被改成 `off` / `dryrun`。
- 记录 5 秒不新鲜；服务退出（stop 文件、控制台退出）。

因为战斗 / 撤退 / 超时 / 退出而停：loot+ 正在移动的队员原地停下（move_to 自己的位置，和 longmove `_loot_end(halt=True)` 一样），战斗交给守护。因为让位而停：**一个命令都不发**（别人正在操作，原地停下也是抢）。

### 3.4 给舵手让位（不读 `events`）

| 迹象 | 怎么看出来（都来自每秒的记录和文件） | 之后 |
|---|---|---|
| Y1 手动锁 | `POST /api/loot/hold {"by", "s" ≤ 900, "why"}`；`POST /api/loot/release {"by"}` 提前结束 | 到期前不发任何调用；`GET /api/loot` 和控制台显示谁锁的、到什么时候 |
| Y2 主力被别人走动 | 模块 2 travel 是 `travelling`（主力脱战时 ≥ 3 码/秒，`common/travel.py` 的说明：脱战时主力的走动来自外面的 move_to），而 loot+ 和 longmove 最近 5 秒都没给主力发过移动 | 让位，主力停下 8 秒后才算结束 |
| Y3 其他人被别人移动 | Owentank、Owenlight、Owenblade 的守护脱战时从不移动：脱战时 3 秒内移动 ≥ 3 码，loot+ / longmove 最近 5 秒没给他发过移动，且他的 `data/decisions/<角色>.json` 最后一个动作不是 move / follow（例如水下上浮）。Owenheal / Owenfrost 跟随主力，只有主力站着、他离主力 ≥ 8 码、守护最后的动作不是 follow / move 时才算 | 让位 `yield_s` 30 秒（从最后一次迹象算） |
| Y4 别人手动捡了 | loot+ 计划给 M 捡的尸体，在 loot+ 没对它调 loot 的情况下，M 看到的 can 消失或 looted 变 true | 停这一轮，`hand_yield_s` 120 秒内不开自动轮 |

- 简报里要加一句（给舵手 / 大副，通过 Supervisor）："打完怪要自己捡或要移动角色，先 `POST /api/loot/hold`；或者直接 `POST /api/loot/run` 让 loot+ 捡"。
- 这四种都不需要 events：记录每秒有每个人的位置、尸体的 can / looted，模块 2 已经判断"主力在被外面走动"。
- 这些迹象只用于 loot+ 自己让位，守护的行为不变（守护照旧补位）。

### 3.5 开关

- 文件 `lootplus/config.json`（单人写：Supervisor / 用户；控制台以后可以加一个选择框），**每个 tick 看文件有没有变，变了就重读**（像 `decide/settings.py`：读不了用上次的好值；不认识的值当 `off`）。
- 默认：

```json
{
  "mode": "off",
  "auto": false,
  "longmove_delegate": false,
  "parts": {"loot": "live", "clear": "dryrun", "gear": "dryrun"},
  "set_loot_method": false,
  "roll_answer": false
}
```

- 某个部分实际的级别 = `mode` 和这个部分里更低的那个（off < dryrun < live）。`mode` 是 `off` 时：除了启动时一行 `config` 日志，什么都不做、不调用。`dryrun`：照样计划、写"会做什么"的日志行（带 `dry_run: true`），**一次游戏调用都没有**。
- 谁能打开：按 wow-guard-switches-off-until-user，开关由用户（经 Supervisor）决定；默认关，测试和实地试验通过后才开。
- 必须有的测试：`off` 时 longmove 的拾取和现在一模一样、loot+ 零调用；`dryrun` 零调用；一轮进行中改成 `off`，下一个 tick 就停。

### 3.6 尸体从哪来

**主要来源：记录里的 `corpses`（采集器改动，第 0 阶段）**

- 采集器配置 `loot_window_s`（默认 0 = 关；loot+ 至少是 dryrun 时设 90）：记录里最后一次战斗迹象（有人 combat / attacked）之后这么多秒内，每轮 look（`collector/runner.py` 第 93 行 `LOOK_ARGS`）去掉 `alive: true`，尸体跟着原来那次 look 一起回来，**不多一次调用**。
- `record.py` 的 `is_mob` 已经把 `alive: false` 排除在 mobs 外（守护看不到尸体，行为不变）；新加 `corpses`：`[{id, entry, name, pos, map, level, rank, loot_owner, can: [看到 can loot 的队员], looted: [看到 looted:true 的队员], seen_by: [队员]}]`，`entry` 用 `collector/sightings.entry_of`。
- **为什么要"每人各自的 can"**：工具说明："look shows a corpse as lootable (can:['loot']) only while it holds money or an item you can take now"。第一个人捡走钱和公共物品之后，还看到 can 的人，就是还有自己那份（多份掉落的任务物品）或者剩余物品。这就是任务物品的信号，不需要掉落表。
- 代价：0 次调用；战后 90 秒里尸体会占 look 40 个名额里的几个（12-08 每场最多 11 只，中位数 1），远处的活怪可能被挤掉；采集器已经统计"满 40 个的 look"（`count_full`），第一阶段演练时盯着这个数。

**后备：视野缓存**（窗口关着、或采集器是旧版本）：`/api/sightings?category=corpse&near=<主力>`。缓存里每具尸体只有最后一个看见者的 can / looted / loot_owner，所以后备时 loot+ 只能像 longmove 那样每具派一个人捡，不派第二个人捡任务物品；日志写 `corpses: "sightings"`。

**筛选**：离主力 ≤ `loot_yd` 30 码；离要去捡的人 ≤ `walk_yd` 30 码；和他的高度差 ≤ `max_dz_yd` 5 码（别的楼层不去，例如死亡矿井的船，wow-deadmines-ship-z-limit）；是队伍的（loot_owner 是队员，或有队员看到 can）；不在"已完成"集合里。

### 3.7 不把队伍带进没拉的怪

沿用 longmove `loot_corpses`（engine.py 第 2742 行）的判断，并加一条"路线"检查：

- 尸体 20 码（`enemy_yd`）内没有活着的、目标不是队员的敌对怪（记录的 mobs，2026-12-08 起含敌对 NPC）；精英 / 稀有精英 / boss 看两倍（40 码）。最近 60 秒内有过大撤退：40 / 80 码。
- **新加**：从捡的人现在的位置到尸体的直线，12 码（`line_yd`）内没有这样的怪（longmove 只看尸体周围）。
- 可选：尸体 40 码内有长途移动危险记忆里最近 30 秒见过的地方（`longmove/danger.py`），不去。
- 走法：直接 move_to 尸体的位置（怪站过的点，是真实点位）；每 `resend_s` 3 秒补发一次；`corpse_s` 12 秒内走不到拾取距离（`reach_yd` 4 码）就放弃这具（记剩余距离）。
- Owenheal / Owenfrost 的守护脱战时会把他们拉回主力 5 码内（`shared.b_follow`）。沿用 longmove 实地验证过的做法：尸体离主力 > 4 码时，主力陪着一起走过去（主力在 5 码内，他们的守护就不拉了）；≤ 4 码时他们自己去。
- 已知副作用（和 longmove 一样）：主力陪走时，模块 2 会把主力的走动判成 `travelling`，这时有人被打会先进"赶路不还手"，最多约 3 秒（主力站住超过 `TRAVEL_STOP_S`）才放开。loot+ 一看到有人被打就停下主力，所以最多多 3 秒；见第 10 节问题 9。

### 3.8 拾取方式（FFA / master / group）

- 不额外调用就能知道：尸体有没有 loot_owner（FFA 下没有 owner 但有 can）；loot 回复里有 `master_loot` → master；有 `rolling` → group / need_before_greed；`remaining` 里有 `round_robin` → round robin 或 group 的阈值以下。只有在拿不准又要紧时（第三阶段，或记录里五个人一起读不到再恢复之后，即可能重登过）调一次 `party` 看 `loot_method`。
- 野外：FFA（现行规则 wow-loot-method-free-for-all）。看到别的方式（12-07 晚上就出现过 round_robin 剩余物品）：写 `method` 警告行和控制台事件；`set_loot_method` 开着时由 Owentank（队长）发 `set_loot_method method=free_for_all`，10 分钟内最多一次。
- 副本：master，Owentank 是 master looter，阈值 2（第三阶段）。`set_loot_method` 开着时：进副本（地图不是 0、1）设 master（`master` 参数是 Owentank 的 id 2136），出副本设回 FFA。默认关：现在由舵手手动设。
- group 是误设时的补救：5.6。

## 4. 数据：有什么、缺什么、怎么拿

| 数据 | 现在 | 缺 | 怎么拿 | 调用 / 天 |
|---|---|---|---|---|
| 尸体（位置、loot_owner、每人 can / looted） | 不在记录里（每轮 look 有 `alive: true`）；视野缓存有，但只有最后一个看见者的 can | 每人的 can | 采集器的尸体窗口（3.6） | 0 |
| 活怪（反应、等级、rank、目标） | 记录 `mobs` | — | 直接用 | 0 |
| 战斗、撤退、赶路状态 | 记录 combat / attacked；模块 2 travel / retreat | — | 直接用 | 0 |
| 空格数 | 记录 `bags {free, total, level, age_s}`，每人每 300 秒 | — | 直接用，减去 loot+ 之后自己新增的格子 | 0 |
| 背包物品（id、数量、品质、容器、格子、suffix）、装着的包的大小 | 采集器每 300 秒读的 `inventory` 回复里有，但只留了空格数和水 | 物品清单 | 采集器把同一次回复多留一点，写进新文件 `data/party_items.json`；**删东西之前 loot+ 现读一次这个人的 inventory**（跟着动作的读取） | 0（+删之前约 40） |
| 任务收集目标 `{quest, title, item, name, have, need, done, status}` | 没有 | 全部 | 采集器每人每 `quests_s` 600 秒读一次 `quest_log`（同时到期的轮流，一轮最多一个人）（像包裹读数一样：不在战斗、不在宽 look 那一轮、慢轮之后不读），写进 `party_items.json`；**删东西之前 loot+ 现读五个人**（120 秒内读过的可以直接用） | 720（+删之前约 200） |
| 身上装备 | 没有（orca `eq.json` 是 12-05 的） | 全部 | 采集器每人每 `equip_s` 1800 秒读一次 `equipment`（轮流）；master 分配时某个候选人的装备超过 10 分钟，loot+ 现读一次（第三阶段） | 240（+约 10） |
| 武器技能 | 没有（gear_optimizer 每次现读） | `skills` 里武器技能 value > 0 | 采集器每人每 `skills_s` 21600 秒（6 小时）读一次（轮流） | 20 |
| 物品属性（class、subclass、slot、品质、bind、属性、护甲、dps、需要等级、stackable、售价） | orca `item_info_cache.json`：1,142 条、230 种物品，键是"别名:id" | 新见到的物品 | 本地缓存 `data/lootplus/items.json`（按 id，只存基础字段；`usable_by_you` 不用，它不查熟练度）；启动时从 orca 缓存导入一次；没见过的 id 由 loot+ 调一次 `item_info`，永久保存 | 约 60 |
| 等级 | 记录 `level` | — | 直接用 | 0 |
| 拾取方式 | 没有 | — | 3.8 推断，必要时 `party` 一次 | 约 5 |
| 包的大小（背包里没装上的空包） | `item_info` 没有包的格数 | 格数 | `lootplus/bag_sizes.json` 表：4496 Small Brown Pouch 6、5573 Green Leather Bag 8、5574 White Leather Bag 8、856 Blue Leather Bag 8、2657 Red Leather Bag 8、857 / 804 / 5576 / 1729 / 3352 为 10；**表里没有的包当成"不知道大小"，永远不删** | 0 |

`data/party_items.json`（只有采集器写，tmp + rename；只在读到新数据时写，不是每轮）：

```json
{"schema": 1, "members": {"Owentank": {
  "inventory": {"t": 0, "free": 3, "items": [{"id": 6948, "count": 1, "quality": 1, "container": "backpack", "slot": 0}], "containers": [{"container": "bag1", "id": 5573, "size": 8}]},
  "quests": {"t": 0, "collect": [{"quest": 559, "title": "...", "item": 3716, "name": "Murloc Head", "have": 4, "need": 10, "done": false, "status": "incomplete"}]},
  "equipment": {"t": 0, "slots": {"main_hand": {"id": 0, "quality": 2, "suffix": null}}},
  "skills": {"t": 0, "weapons": {"Swords": 150}}}}}
```

另外在 8771 上加 `GET /api/party_items`（只读，给 Supervisor 看）。每秒写的快照 `snapshot.json` 不变大。

## 5. 规则

### 5.1 一轮拾取（野外 FFA）

```
计划（plan.py plan_run，纯函数）:
  尸体 = 3.6 / 3.7 筛过的，离主力近的先
  每具尸体: 第一拾取人 = first_looter(尸体)            # 5.2
            之后的人   = 看到 can、需要自己那份的队员     # 5.2，在第一个人捡完之后
  每个队员一个队列；不同队员同时干；同一具尸体的"之后的人"等第一个人捡完
每个 tick（runner.py Looter.tick）:
  每个队员最多一个命令:
    在喝水 / 吃东西 / 读条 / 死了 / 太远 → 等（喝水最多 drink_wait_s 20 秒）或跳过
    空格不够 → 先清理（5.3、5.4）
    走过去（Owenheal / Owenfrost 离主力 > 4 码时主力陪走）→ 到 4 码内 loot
    loot 回复 → 记下 items、gold；remaining 里 bags_full → 5.3 腾空格后再捡一次；
                 unique → 记下；master_loot → 5.5；rolling → 5.6
  队列都空了，或者停了 → 一行汇总
```

### 5.2 任务物品

- 某人的"需要" = 他任务日志里 `done: false` 的收集目标 `{物品 id: (任务, have, need)}`（来自 `party_items.json`，600 秒内的；超过 20 分钟没更新就当"不知道"，只按 can 判断）。
- **第一拾取人**（拿走钱和公共物品的人）：
  1. 尸体有 loot_owner（group / round robin / master）：就是他（master → 5.5）。
  2. FFA：某个人还没完成的收集物品，按已学到的掉落表（`data/lootplus/drops.json`：怪的 entry → 在 loot 回复里见过的物品 id，从每次 loot 回复学）会从这种怪掉，且这个物品不是"每人一份"的（同一具尸体上只出现过一份），就让他先捡；几个人都要时，have/need 最低的先（五个人要一起交，第 10 节问题 5）。
  3. 否则：Owentank、Owenlight、Owenblade 里最近的、空格够、没在喝水的（他们的守护脱战不动，不用陪走），然后才是 Owenheal / Owenfrost。
- **之后的人**：第一个人捡完后的下一份记录里（≤ 2 秒），还看到这具尸体 can、并且"需要"非空（或不知道）的人去捡：这就是他自己那份（Q290 的钥匙这种）或剩余物品。"需要"为空的人不去捡剩余物品（只拿自己那份），除非剩余物品属于 5.4 禁止名单里的类别（蓝色及以上、任务物品、布、药水、食物等），那就派空格最多的人去，免得丢掉。
- 日志里对上任务：捡到的物品 id 在他的"需要"里 → 写"Q559 Murloc Head 4→5/10"。
- 每人每具尸体只 loot 一次；只有 bags_full 且腾出了空格才再捡一次。
- 喝水的人（法师打完经常喝水）：排在最后；其他人都捡完了他还在喝，最多再等 20 秒；只有任务物品才打断喝水（走动会打断喝水，他的守护之后会再喝），只有钱就不打断（第 10 节问题 6）。

### 5.3 空格

- 某人现在的空格 = 快照 `bags.free`（300 秒内读的）− loot+ 之后让他新占的格子（他原来没有的物品 id 算一格）+ 删掉的整叠。
- 捡之前要的空格：第一拾取人 ≥ `min_free` 2；捡自己那份的人 ≥ 1（他已经有一叠没满的同种物品时 0，叠数看物品缓存的 `stackable`）；副本里 Owentank 当 master ≥ 2；loot_assign 的收方 ≥ 1。
- 不够：按 5.4 删 `要的 − 现有` 叠，再捡；删不出来：第一拾取人换人；捡自己那份的人跳过并报告（"没拾取：包满，能删的都删了"）。
- 捡完回复里 remaining 有 `bags_full`：只有剩下的东西值得（任务物品、蓝色及以上、绿色装备、布、宝石、药水、食物、水、卷轴、配方）才腾空格再捡一次；剩下的是灰色或材料就不删别的东西去换（记"没拾取：包满，价值低"）。例如 12-08 17:59 的 Murloc Head 就值得删一个灰色物品去换。
- 清理只为了捡东西，目标是刚好够（2 格），不追求 Supervisor 进城整理时的"留 6 格"。

### 5.4 清理：先查禁止名单，再看允许名单

只在 `parts.clear` 为 `live` 时真删；`dryrun` 写"会删什么"。**按 id 判断，名字只用来写日志，从不按名字子串匹配**。

**禁止（任何一条命中就永远不删，先查）**

| # | 规则 |
|---|---|
| N1 | 品质 ≥ 3（蓝色、紫色），不管什么类别 |
| N2 | class `quest`（任务物品、开任务的物品、已完成任务剩下的都算；剩下的由 Supervisor 手动处理） |
| N3 | class `consumable`：食物、水（subclass 0，含鱼饵、生鱼、Flash Bundle 1127）、药水（subclass 3，含 Thistle Tea 7676）、卷轴（subclass 4）、绷带 |
| N4 | 布：2589 Linen Cloth、2592 Wool Cloth、4306 Silk Cloth、4338 Mageweave Cloth、14047 Runecloth、14256 Felcloth |
| N5 | 宝石 / 珍珠：class trade_goods 且品质 ≥ 2（缓存里 774 Malachite、1206 Moss Agate、1210 Shadowgem、1705 Lesser Moonstone、5498 Small Lustrous Pearl、7909 Aquamarine 都是品质 2），另加 id 表 818 Tigerseye、1529 Jade、3864 Citrine、5500 Iridescent Pearl、7971 Black Pearl |
| N6 | class `recipe`（配方、图纸、公式） |
| N7 | class `key`；6948 Hearthstone；misc 里 bind 为 on_pickup / on_use 的（8492 Parrot Cage）；锁着的箱子（4633 Heavy Bronze Lockbox 等，盗贼能开）；5060 Thieves' Tools |
| N8 | 五个人任何一个任务日志里任何收集目标的物品 id（**不管 done 没有**：做满了没交，删了进度就没了；12-08 删过 1080 / 1081 / 2296，Q92 进度归零），加上配置里的 `keep_ids`（Supervisor 为之后要接的任务留的） |
| N9 | 身上的装备、装着的包（destroy_item 只对背包里的东西，计划里也绝不放装备栏） |
| N10 | 物品缓存里没有、item_info 也读不到的 |
| N11 | 白色 / 绿色的武器和护甲：loot+ 不删（用户的规则是这些到商人处卖），只在汇总里列出 |
| N12 | 包：格数不知道的；比身上最小的装着的包大的（应该换上，报告"可以换包"）；这个人还有空的包栏时任何包都不删（应该装上，报告"可以装包"） |

**允许（只有这些，按这个顺序删）**

| # | 规则 | 顺序 |
|---|---|---|
| A1 | 灰色（品质 0），不在禁止名单里的（例：878 Fist-sized Spinneret） | 售价低的先 |
| A2 | 背包里没装上的空包，格数 ≤ 身上最小的装着的包（例：都装 8 / 10 格时的 4496 Small Brown Pouch 6 格、5573 / 5574 / 856 / 2657 8 格） | 小的先 |
| A3 | 材料 id 表（trade_goods / misc 品质 1，人工审过的表，`lootplus/materials.json`）：肉 1015 Lean Wolf Flank、1080 Tough Condor Meat、1081 Crisp Spider Meat、2296 Great Goretusk Snout、3667 Tender Crocolisk Meat、3730 Big Bear Meat、12184 Raptor Flesh、12202 Tiger Meat、5503 Clam Meat、5504 Tangy Clam Meat；皮 4461 Raptor Hide、2318 Light Leather；蛋 3685 Raptor Egg、6889 Small Egg；其他 730 Murloc Eye、1468 Murloc Fin、1475 Small Venom Sac、2251 Gooey Spider Leg、3174 Spider Ichor、5635 Sharp Claw、5637 Large Fang、5784 Slimy Murloc Scale、17056 Light Feather、17057 Shiny Fish Scales、17058 Fish Oil；值钱的 3182 Spider's Silk（3.87 银）、5785 Thick Murloc Scale（5 银）放最后（第 10 节问题 7） | 售价低的先 |

- 表里很多是任务材料（Lean Wolf Flank Q90、Gooey Spider Leg Q93、Q92 的肉），N8 先查，有人的任务需要就不删。
- 工程零件（4359、4361、4363、4364、4371、4382）、Coarse Stone 2836、草药（Bruiseweed 2453）不在任何允许表里，所以不删。
- 步骤：现读这个人的 `inventory`（1 次）+ 五个人的 `quest_log`（120 秒内读过的不重读）→ 按上表算计划 → 每叠一次 `destroy_item {item: id, from, slot}`（from / slot 来自刚读的 inventory，整叠删）→ 回复里的 `item` 必须等于计划的 id，不等就停止清理、写 error 行。
- 上限：每人每轮最多删 4 叠，每人每天最多 30 叠；超过就停并报告。
- 只删需要的叠数。

### 5.5 副本装备（第三阶段，master loot）

Owentank 捡尸体，回复的 `master_loot` 列出留给 master 分的物品 `{slot, id, name, count}`，每件：

1. 查物品缓存（没有就 `item_info` 一次）。不是装备（配方、包、箱子、宝石之类）→ 给 Owentank，写进汇总。任务物品 → 有这个收集目标的人（have/need 最低的先），没人要给 Owentank。
2. 候选人：活着、在队伍、在附近（loot_assign 要"eligible"）、有 1 格空、等级 ≥ 物品需要的等级，且能用：
   - 护甲：subclass 在这个人能穿的里面（布 1：五个人都能；皮 2：Owentank、Owenlight、Owenblade；锁甲 3：Owentank、Owenlight；板甲 4：40 级以后的战士 / 骑士，现在没人；盾 6：Owentank、Owenlight；杂项 0：项链、戒指、披风、饰品）。表照搬 `gear_optimizer.py` 的 `PROF`。
   - 武器：subclass 在职业允许的里面（`PROF`），**并且**这个人的 `skills` 里对应的武器技能 value > 0（`SKILL_SUBCLASS` 表照搬）；**Owentank 永远不要双手武器（slot `two_hand`）、不要只能副手的武器（要留盾）**。
3. 每个候选人算提升：`score(新, 栏位) − score(现在那一栏)`（打分函数照搬 `gear_optimizer.score`，权重读 `stat_profiles.json`）；双手武器要减去主手 + 副手；单手武器对 Owenblade 比较主手和副手（他的副手 dps 权重 1.5）；戒指 / 饰品和两个里差的那个比。
4. 提升最大且 > 0.5（和 gear_optimizer 一样）的人拿。
5. **拾取绑定（bind on_pickup）的蓝色及以上**：只有最好的候选人能用、提升 ≥ 1.0、而且第二名的提升不在他的 10 % 以内时才分；否则"拿不准"。
6. 装备绑定（on_equip）：给提升最大的人，提升很小也给（以后还能交易，gear_optimizer 会重新分配）；没人能用 → Owentank。
7. 随机后缀（名字里有 "of the ..."）：master_loot 不给后缀，item_info 只有底子。拾取绑定的 → "拿不准"，除非只有一个候选人能用这种护甲 / 武器；装备绑定的 → 按类型给（布 / 智力 → Owenheal，皮 / 敏捷 → Owenblade，锁甲 / 盾 / 力量 → Owenlight，防御 → Owentank，wow-loot-method-free-for-all 里的对照）。
8. **拿不准** = 上面没人通过、拾取绑定的两个人分不出、后缀未知、装备数据超过 30 分钟又读不到、item_info 没有 → `loot_assign` 给 Owentank，写 `unsure` 行（物品、原因、候选人表），汇总和控制台都报告。注意：拾取绑定的东西给了 Owentank 就绑在他身上，之后只能卖（第 10 节问题 4）。
9. `loot_assign` 失败（收方包满 / 不 eligible）→ 换下一个候选人一次；再失败给 Owentank 并报告。
10. loot+ 不帮人穿装备（穿不穿还是 Supervisor 的事，gear_optimizer 照旧）。

用 2026-12-08 死亡矿井的物品验证（写成测试）：

| 物品 | 规则给的结果 |
|---|---|
| Emberstone Staff 5201（蓝、法杖 10、拾取绑定） | 只有 Owenheal（法杖、权重智力 / 精神）、Owenfrost（法杖）能用，选提升大的；Owenlight 没有法杖技能，排除 |
| Cruel Barb 5191（蓝、单手剑 7、拾取绑定） | 只有 Owentank 训练过剑；Owenblade / Owenlight / Owenfrost 职业上能用剑但没练，排除；对 Owentank 有提升就给他，否则"拿不准" → 也是 Owentank + 报告 |
| Smite's Mighty Hammer 7230（蓝、双手锤 5、拾取绑定） | Owenlight（双手锤）；Owentank 因为双手排除 |
| Blackwater Cutlass 1951（绿、单手剑、装备绑定） | Owentank |
| Gold-flecked Gloves 5195（绿、布手套、拾取绑定） | Owenheal 或 Owenfrost，按提升 |

### 5.6 group roll 的补救（第三阶段，`roll_answer` 开关，默认关）

拾取方式被误设成 group / need_before_greed 时，loot 回复的 `rolling[]` 直接给出每件的 roll id（格式 `<lootId>:<slot>`），不用读 events。loot+ 对五个人各调一次 `loot_roll`：5.5 选出的收方（或需要这个任务物品的人）need，其他人 pass；同时按 3.8 把方式改回来。**未验证**：一个人回复里的 roll id 是否对五个人都通用（格式看起来是），要在试验里先确认。每件 5 次调用。

## 6. 调用量

基础数据：12-08 是完整一天：551 场战斗、约 1,104 只怪（平均每场 2.0）；longmove 赶路时捡了 71 具；采集器 12-08 平均 11.78 次/秒，12-09 平均 12.81 次/秒（约 110 万次/天）。"能捡的尸体"按交战怪的 85 % 估，约 940 具/天（第一阶段演练时实测）。

| 项目 | 估算 | 次/天 |
|---|---|---|
| 第一拾取人：move_to（4 码内 0 次，平均约 1.2 次）+ loot 1 次 + 偶尔主力陪走 0.2 | 940 × 2.4 | 约 2,260 |
| 自己那份任务物品：假设 30 % 的尸体有、平均 3 个人要捡，每人 move_to 1.2 + loot 1 + 陪走约 0.5 | 940 × 0.3 × 3 × 2.7 | 约 2,280（0 ~ 3,000，看当天任务） |
| 中途停下（原地 move_to） | 少 | 约 20 |
| 清理：每天约 40 次缺格，每次 inventory 1 + quest_log 最多 5 + destroy 约 2.5 | 40 × 8.5 | 约 340 |
| 新物品 item_info | orca 缓存几天里攒了 230 种；启动时导入，之后只查新的 | 约 60 |
| 副本 master 分配：每天 1 ~ 2 个副本，约 25 件绿色以上，loot_assign + 过期装备读取 | | 约 60 |
| 拾取方式检查 / 设置 | | 约 10 |
| 采集器新增读取：quest_log 5/600 秒、equipment 5/1800 秒、skills 5/6 小时 | 720 + 240 + 20 | 约 980 |
| **合计** | | **约 6,000 次/天 ≈ 0.07 次/秒** |

- 和采集器今天的约 13 次/秒（约 110 万/天）比，多 **0.5 % 左右**。
- 峰值：每人每个 tick（1 秒）最多一个命令，所以一轮里最多 5 次/秒，持续 5 ~ 15 秒；退避中不开自动轮，按请求的轮每人间隔 3 秒。
- 它替掉的：舵手手动拾取的 move_to、loot 和查看（舵手常常一圈五个宽 look），我们这边没有日志，估计不比这个少。
- 计数：`logs/lootplus.jsonl` 每小时一行 `{"loot": "stats"}`（按工具、按人统计调用），`GET /api/loot` 有当天合计，每天可以报给用户。

## 7. 日志、控制台、出错、安全

### 7.1 日志 `logs/lootplus.jsonl`

| 行 | 内容 |
|---|---|
| `config` | 启动和开关变化：mode、auto、parts、阈值 |
| `start` | 轮号、原因（auto / longmove / api）、各部分级别、尸体表（名字、id、entry、距离、owner、谁看到 can）、每人空格、推断的拾取方式 |
| `corpse` | 一个人捡一具：谁、尸体、ok、gold、items、对上的任务（Q、have→/need）、remaining（原因）、错误 |
| `skip` | 没捡什么、为什么（远、别的楼层、有活怪、包满且删不了、在喝水、读不到、尸体不见了…） |
| `destroy` | 谁、id、名字、数量、规则（A1 / A2 / A3）、`dry_run` |
| `assign` / `unsure` | 物品、给谁、规则、候选人表（提升）、`dry_run` |
| `roll` / `method` | 回 roll；拾取方式警告 / 设置 |
| `yield` / `hold` / `stop` | 让位（Y1 ~ Y4、谁、到什么时候）、停（原因） |
| `summary` | 每轮一行，见下 |
| `stats` | 每小时一行调用计数 |
| `error` | tick 出错（截短的 traceback） |

汇总行（日志字段 + 中文文本，控制台和终端都显示这句）：

```
拾取 #12（自动，3 具，8.4 秒）：Owentank 37 铜、Murloc Eye x2；Owenheal Murloc Head（Q559 4→5/10）；
Owenfrost Murloc Head（Q559 6→7/10）；清理 Owentank：Fist-sized Spinneret x3（灰）；
没拾取：Bluegill Forager（Owenblade：20 码内有活着的敌人）
```

### 7.2 控制台

- `main.js` 的 `EXTRA_LOGS` 加 `{src: 'lootplus', base: 'lootplus', only: summary / yield / stop / unsure / destroy / method / error 行}`。
- `renderer.js`：`formatLoot`；`SRC_LABEL` 加 `lootplus: '拾取'`；`KEY_LABEL` 加 `loot: '拾取'`（`styles.css` 加 `kb-loot` / `kc-loot` 颜色）；包满且删不了的用已有的 `bags`（包裹）事件。
- `test/check.js`：每种 lootplus 行都有格式。字段名不和已有的冲突（不能用 `started`）。
- 改控制台要整台重启（只在野外 / 城里、不在副本里，wow-no-full-restart-in-instance）；可以等第一阶段演练有了数据再一起上。

### 7.3 `GET /api/loot`

mode、auto、parts、状态（idle / waiting / running / yielded / held）、当前一轮、最近 20 行汇总、hold（谁、到什么时候）、当天调用数。

### 7.4 出错情况

| 情况 | 处理 |
|---|---|
| 删完还是满 | 不删第二次；这个人这具放弃，记"包满，能删的都删了"，控制台"包裹"事件 |
| 队员死亡 / 鬼魂 | 跳过他的；他是第一拾取人就换人 |
| 队员远（> walk_yd）、在别的地图、在飞、在船上 | 跳过，记原因 |
| 队员读不到 > 3 秒 | 停他的队列；整轮读不到就停 |
| 尸体连续 3 轮没人看到 / loot 回"不存在" | 放弃，记"尸体不见了" |
| loot 被拒"不在旁边" | 再走一次（最多一次） |
| loot 回没东西 / 不能捡 | 当作完成 |
| remaining `unique` / `round_robin` | 记下；round_robin 时写拾取方式警告 |
| 12 秒走不到 | 放弃，记剩余距离 |
| 服务器忙、Too many open files、502 | 走 `Live` 的退避：隔 pace_s 重发一次；退避中不开新的自动轮 |
| destroy_item 失败、回复的 item 不对 | 停止这次清理，error 行，这个物品 24 小时不再动 |
| loot_assign 失败 | 换下一个候选人一次，再失败给 Owentank，`unsure` |
| 服务重启 / 退出 | 正在走的人原地停下；这一轮丢掉（"已完成"集合在内存，重启后最多再试一次已捡过的尸体，loot 会回没东西） |
| 舵手同时在操作 | 3.4 |

### 7.5 安全（删错东西）

- 三道关：`parts.clear` 要是 `live`；禁止名单在算计划时查一遍，**每次调用前再用刚读的背包和任务日志查一遍**；每轮 / 每天的数量上限。
- 演练：`clear: dryrun` 时写"会删什么 + 用的哪条规则"，Supervisor 看过一天的名单再打开。
- 测试：禁止名单每一条一个测试（包里只有这一类东西时，计划永远是空的）；用 orca 缓存里全部 230 种物品扫一遍：蓝色以上、任务、消耗品、布、宝石、配方一个都不会进计划；12-08 的错误（1080 / 1081 / 2296 在 Q92 的日志里）一定不删；做满但没交的目标也保护。
- 只按 id：计划和调用只用 id（+ 刚读到的格子），名字只写日志。
- `/api/loot*` 经 longmove 的 HTTP 服务转发，沿用它只听 127.0.0.1、查 Host 和 Origin 的做法（`longmove/http.py`），别的网页不能触发拾取或删除。

## 8. 分阶段

| 阶段 | 内容 | 上线条件 |
|---|---|---|
| 0 采集器准备 | 尸体窗口（`loot_window_s`，默认 0）、`data/party_items.json`（`quests_s` / `equip_s` / `skills_s`，默认 0）、`GET /api/party_items`；守护行为不变 | 测试（窗口关 = 记录和现在一模一样；尸体不进 mobs）、变异、独立审查；整台控制台重启要在野外 / 城里、脱战、没有长途移动，先通知 Supervisor 等它同意；之后把读数打开（改配置不用重启） |
| 1a 演练 | `lootplus/` 上线，`mode: dryrun`：每场战斗后算计划、写汇总，**零调用**；跑一天，和实际情况（记录里 looted 的变化、longmove 的 loot 事件）对比；盯 look 满 40 的次数 | longmove-only 重启（写 `logs/longmove.stop`） |
| 1b 按请求 | `mode: live`、`auto: false`：Supervisor 安排舵手在一个有五人共享收集任务的野外点，打完怪调 `POST /api/loot/run`，约 20 场 | 1a 的数据 Supervisor 看过 |
| 1c 自动 | `auto: true`、`longmove_delegate: true` | 1b 通过 |
| 2 清理 | 先 `clear: dryrun` 一天，Supervisor 逐条看"会删"的名单，再 `live` | 名单没有错 |
| 3 副本装备 | 一次副本里 `gear: dryrun`，"会分给谁"和实际分配对比；然后 `live`；`set_loot_method`、`roll_answer` 各自试验 | 对比没有错分 |

每个阶段：写代码前设计已批；代码有单元测试 + 变异检查 + 独立审查（`reviews/review-lootplus-*.md`），审查轮数按 wow-review-rounds-limit；上线只在野外 / 城里、脱战、没有长途移动。

## 9. 测试计划

- `plan.py`：第一拾取人的三条规则；之后的人只在看到 can 且有需要时；尸体筛选（距离、高度差、已完成集合）；3.7 的尸体周围 / 路线检查（含精英两倍、撤退后加倍、敌对 NPC）；Owenheal / Owenfrost 的陪走；喝水的人排后面。
- `bags.py`：空格计算；禁止名单每条一个测试；允许名单每条和顺序；上限；230 种物品扫描；N8 的 12-08 场景；做满未交的目标。
- `gear.py`：5.5 的死亡矿井表；双手武器永远不给坦克；没练的武器排除；拾取绑定无提升 → 拿不准；等级不够；后缀。
- `runner.py`：3.2 每个条件拿掉一个就不开始；3.3 每个停止条件；Y1 ~ Y4 各一个；让位时零调用、停止时原地停；`off` 零调用且 longmove 拾取事件逐个不变；`dryrun` 零调用；中途关开关；退避时每人间隔 pace_s；mode 变化重读。
- 采集器：窗口关时记录逐字节不变（除了时间）；窗口开时尸体不进 mobs、每人的 can / looted 正确；`party_items.json` 只在有新读数时写、单人写；`quests_s` 等的轮流规则（不在战斗、不在宽 look 那一轮）。
- 假世界：在 longmove 测试的 World 上加尸体（每人的 can）、loot 回复（remaining 的 bags_full / unique / round_robin、master_loot、rolling）、destroy_item、loot_assign。
- 变异检查：每条规则（N1 ~ N12、A1 ~ A3、每个停止条件、每个让位迹象）改掉一行，必须有测试失败（用 longmove 那种按字节读写、finally 还原的脚本）。
- 控制台：`check.js` 每种行有格式。
- 回放：1a 演练的计划和实际对比。
- 实地：1b 的试验。

## 10. 待定问题（给 Supervisor / 用户；括号里是我的默认）

1. 宿主放在 longmove 服务进程里，可以吗？（可以：一个退避状态、一套连接、不用整台重启就能上线）
2. 尸体来源：采集器战后 90 秒去掉 `alive: true`（0 次调用，但尸体占 look 名额），还是每轮拾取让五个人各 look 一次（约每天 2,750 次）？（前者）
3. 先"按请求"再"自动"：舵手的简报是否改成"打完怪调 `/api/loot/run`，要手动先 hold"？（是）
4. 拾取绑定的装备拿不准时，按任务要求给 Owentank，但这样就绑在他身上，只能卖。要不要改成"先留在尸体上 60 秒，报告 Supervisor，没有回答再给 Owentank"？（照任务要求给 Owentank）
5. FFA 下只掉一份的任务材料（如 Lean Wolf Flank）先给谁：have/need 最低的（五个人一起交），还是本体规则 wow:rule:loot 写的"最接近完成的"？（最低的）
6. 法师 / 牧师在喝水时，为了任务物品，等 20 秒后打断喝水去捡，可以吗？（可以，只为任务物品）
7. Spider's Silk（3.87 银）、Thick Murloc Scale（5 银）这类值钱的材料能删吗？还是售价 ≥ 1 银的材料一律不删？（放最后删）
8. 让 loot+ 自己改拾取方式（重登后改回 FFA、进副本设 master、出副本改回 FFA）吗？（第三阶段开，默认关）
9. 主力陪走时模块 2 会判成"赶路"，被打时最多晚 3 秒放开；接受（和 longmove 一样），还是让模块 2 认 loot+ 的走动？（先接受，演练时统计）
10. 白色 / 绿色的非升级装备 loot+ 不删、只报告；已完成任务剩下的任务物品也不删、交给 Supervisor 手动处理。可以吗？（可以）
11. 控制台要不要加一个"拾取：关 / 演练 / 开"的选择框，还是只改配置文件？（先只改文件）
12. 宝箱（`use_object`）、开蚌壳腾格子要不要也做？（不在这次范围，以后再说）

## 附录 A：改动一览（写代码时）

| 文件 | 改动 |
|---|---|
| `lootplus/*`（新） | 见 2.2 |
| `lootplus/config.json`、`materials.json`、`bag_sizes.json`（新） | 开关和阈值；A3 材料 id 表；包的格数表 |
| `data/lootplus/items.json`、`drops.json`（运行时生成） | 物品属性缓存；怪 → 掉落物品 |
| `longmove/__main__.py` | 建 `Looter`，主循环里 `looter.tick()`，退出时 `looter.stop("exit")` |
| `longmove/engine.py` | `Walker._loot_begin` / `_loot_tick`：`longmove_delegate` 开着时交给 loot+ 并等待；`Walker.start` 先 `looter.stop` |
| `longmove/http.py` | 转发 `/api/loot*` |
| `longmove/live.py` | `Live.record()`：原始快照记录 |
| `collector/runner.py` | 尸体窗口（`LOOK_ARGS` 在窗口内去掉 `alive`）；`quests_s` / `equip_s` / `skills_s` 的轮流读取；`data/party_items.json` 的写入；`collector/config.py` TUNABLES 加 `loot_window_s`、`quests_s`、`equip_s`、`skills_s`（默认 0） |
| `collector/record.py` | `corpses`（`build_record` 里，按 viewer 记 can / looted） |
| `collector/sightings_http.py` | `GET /api/party_items` |
| `heal-guard-app/main.js`、`renderer/renderer.js`、`renderer/styles.css`、`test/check.js` | 7.2 |
| `decide/`、`common/` | **不改** |

## 附录 B：loot+ 配置项（`lootplus/config.json`，默认值）

| 键 | 默认 | 说明 |
|---|---|---|
| `mode` | `off` | off / dryrun / live |
| `auto` | false | 战后自己开始 |
| `longmove_delegate` | false | 长途移动的拾取步骤交给 loot+ |
| `parts.loot` / `parts.clear` / `parts.gear` | live / dryrun / dryrun | 各部分的上限级别 |
| `set_loot_method` / `roll_answer` | false / false | 3.8、5.6 |
| `calm_s` | 5 | 脱战多久才开始 |
| `loot_yd` / `walk_yd` / `max_dz_yd` | 30 / 30 / 5 | 尸体离主力 / 离拾取人 / 高度差 |
| `enemy_yd` / `enemy_retreat_yd` / `line_yd` | 20 / 40 / 12 | 不惊动活怪（精英两倍） |
| `reach_yd` / `resend_s` / `corpse_s` / `run_max_s` | 4 / 3 / 12 / 60 | 走位和时间 |
| `min_free` | 2 | 第一拾取人要的空格 |
| `drink_wait_s` | 20 | 等喝水的人 |
| `yield_s` / `hand_yield_s` / `hold_max_s` | 30 / 120 / 900 | 让位 |
| `destroy_max_run` / `destroy_max_day` | 4 / 30 | 每人删除上限 |
| `keep_ids` | [] | Supervisor 额外保护的物品 id |
| `min_gain` / `min_gain_bop` | 0.5 / 1.0 | 装备提升门槛 |

## 11. Supervisor 的决定和改动（msg_2dcfee364331，2026-12-09 06:05 UTC，覆盖前文）

Supervisor 审过，批准，按下面写代码。第 10 节的 12 个问题由 Supervisor 决定（用户规则："你自己选，不要我选"）。前文和这一节不一致的地方，以这一节为准。

### 11.1 第 10 节 12 个问题的决定

1. **放在 longmove 进程里**：同意。loot+ 的 tick 必须单独 try/except；**连续出错 3 次就自己变成 off**（内存里的级别，不改配置文件）并写 error 行，不能拖垮 longmove。（改 2.1 / 2.2。）
2. **尸体来源**：用采集器窗口，加两条保护（守护看怪靠这个 look，不能被尸体挤掉）：
   - a) 窗口只在**全队脱战**时生效；任何人进战斗 / 被打，**下一轮 look 立刻恢复 `alive: true`**。
   - b) 窗口里某轮 look 满 40 个，下一轮恢复 `alive: true`，之后**隔一轮用一次窗口**（一轮去掉 alive、一轮带 alive，交替）。`count_full` 照记。
   （改 3.6。）
3. **舵手简报**改成"打完怪调 `/api/loot/run`，要手动先 hold"：是。到 1b 阶段由 Supervisor 改简报，现在不改。
4. **拾取绑定装备"拿不准"**：前文两种做法都不要，改成（覆盖 5.5 第 5、7、8 条）：
   - 有人能用（武器技能 / 护甲类型通过）且提升 > 0 → 给提升最大的人；两人的提升在 10 % 以内时，给**这个栏位现在装备分数更低的人**；再平，按 **Owenheal > Owenfrost > Owenlight > Owenblade > Owentank**。
   - 随机后缀的拾取绑定：按 5.5 第 7 条的类型对照给能用的人，**不算拿不准**。
   - 只有**没人能用 / 读不到数据**时才给 Owentank 并写 `unsure`。
   - 理由（Supervisor）：拾取绑定给了坦克就只能卖，给一个能用的人至少是升级或备用；Supervisor 5 分钟才看一次消息，留在尸体上 60 秒等回答不现实。
5. **只掉一份的任务材料**：have/need 最低的先（5.2 不变）。本体规则 wow:rule:loot 的同一条改成同样说法（由 lizard-brain 改，改完把规则 id 告诉 Supervisor 核对）。
6. **喝水打断**：可以，只为任务物品（5.2 不变）。
7. **值钱材料**：售价 **≥ 1 银（100 铜）** 的材料（Spider's Silk 3182、Thick Murloc Scale 5785 等）**不进普通允许名单**。只有同时满足这两条才删：为了捡**任务物品或蓝色及以上物品**腾格子；灰色和便宜材料（A1、A2、A3 里售价 < 1 银的）都删完了还不够。汇总里列成"可以卖"。理由：金币现在很紧（训练费）。（改 5.3 / 5.4 的 A3：售价按物品缓存的售价判断，不按名字。）
8. **自动改拾取方式**：第三阶段，默认关。同意。
9. **陪走时晚 3 秒放开**：接受；演练时统计次数（汇总 / stats 行里记"陪走中有人被打"的次数和延迟）。
10. **白 / 绿非升级装备、已完成任务的剩余任务物品**：不删，只报告。同意。
11. **控制台选择框**：先只改配置文件。
12. **宝箱 / 蚌壳**：不在这次范围。

### 11.2 其他改动

- **1a 演练不跑满一天**：满 **50 场战斗或 3 小时**（先到哪个算哪个），计划和实际对得上就把数据发 Supervisor，批了进 1b。练级效率优先。（改第 8 节。）
- **2 清理演练同理**：攒到 **30 条"会删"记录**就把名单发 Supervisor，不等一天。（改第 8 节、7.5。）
- **5.6 roll id 是否五人通用**：放进 1b / 第三阶段的试验清单；没验证前 `roll_answer` 保持关。
- **汇总行的任务进度**用"谁 Qxxx 名字 have→/need"格式（7.1 的例子：`Owenheal Murloc Head（Q559 4→5/10）`），舵手直接从 `/api/loot/run` 的回复里读，所以 `wait_s` > 0 时回复里要带这一行汇总文本。

### 11.3 审查和顺序

- 设计审查：现在派 semantic_reviewer 审这份设计（连同本节），审查意见在上线前并进代码。
- 同时开始写**第 0 阶段（采集器）**和 lootplus 的**纯函数（plan / bags / gear）和测试**。runner、http、longmove 宿主等审查意见回来后再写。
- 上线规矩不变：第 0 阶段要整台重启，先发消息给 Supervisor 等同意；只在野外 / 城里、脱战、没有长途移动、不在副本时。

### 11.4 铁律上限（Supervisor msg_3df0b54b540b，2026-12-09 06:09 UTC）

- 铁律 · 高危不可逆操作执行前须人授权（`wow:rule:irreversible-ops-human-approval:v1`，用户 2026-12-03，mandatory）把**摧毁物品（destroy_item）**和**把蓝色及以上的拾取绑定物品分配给某人（loot_assign / loot_roll）**列为高危，执行前要人明确授权。
- 这条铁律改之前，代码里把这两类**写死为只演练**：`parts.clear` 或 `parts.gear` 配置写 `live` 也不执行，实际级别最高 `dryrun`，日志写原因（"铁律 irreversible-ops-human-approval 未改：只演练"）。要有测试：配置 `live` 时这两类仍是 `dryrun`、原因在日志里；绿色及以下的分配和普通拾取不受影响。
- 第 2、3 阶段开 `live` 之前，Supervisor 拿演练名单去找用户要明确同意并改铁律；改了以后再去掉这个上限（单独一次改动、单独审查）。现在不动这条铁律。
