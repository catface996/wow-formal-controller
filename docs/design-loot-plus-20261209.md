# 设计：loot+（战后拾取增强版）——Supervisor 已批准（msg_2dcfee364331），按审查修改，待复审

- 日期：2026-12-09（文中日志时间都是 UTC）
- 来源：Supervisor msg_6874e0192fff；用户 2026-12-09 05:30 UTC 批准（"是不是可以让蜥蜴脑开发一个loot工具的增强版本？" → "那就安排蜥蜴脑来开发一个"）。
- 状态：**设计已批准，按审查 review-lootplus-design-20261209 修改（第 12 节），待复审**。批准：Supervisor msg_2dcfee364331（2026-12-09 06:05 UTC）；铁律上限：msg_3df0b54b540b（11.4）；审查后的决定：msg_87c366e22745（11.5）。第 11 节的决定已经并进正文，**写代码只照正文**，第 11 节是决定记录。分支 `lootplus-design`（从 main 44402d1）。写完要单元测试 + 变异检查 + 独立审查；上线只在野外或城里、脱战、没有长途移动时。
- 读过的（只读）：工具说明 `loot_tool_help.json`（loot、loot_assign、loot_roll、set_loot_method、destroy_item、item_info、quest_log、quest_detail、inventory、equipment、skills、use_object、move_item、party、look）；`longmove/engine.py` 的战后拾取（`_loot_begin` / `_loot_tick` / `_loot_end` / `loot_corpses` / `loot_result`）、`_held`（退避时把调用推到下一个 tick）和 `longmove/live.py` 的退避跟随（`pace_wait`、`_pace`、`call`、`call_now`、`call_patient`、`compose`）；`collector/runner.py`（包裹读数、`EXTRA_READS`、`read_one`、`backoff_hits`、`bags_due` / `quest_due` 的跳过集合、`self.fighting`、退避、每轮 look 的参数）、`collector/record.py`、`collector/sightings.py`；`common/travel.py`、模块 2 的 retreat 输出；`decide/settings.py`、`decide/config.json`、`decide/trade.py`（交水的状态文件）、`decide/trees/shared.py` / `tank.py` / `rogue.py`；`heal-guard-app` 的日志接入（`main.js` EXTRA_LOGS、`renderer.js` 的 `format`、`test/check.js`）；orca 的 `stat_profiles.json`、`gear_optimizer.py`、`junk_audit.py`、`bagaudit.py`、`item_info_cache.json`、`issue-dm-loot-20261208.json`；wow-formal-control 的 `logs\`（含 archive）和 `data\snapshot.json`、`data\guards\*.json`、`data\decisions\*.json`；审查 `reviews/review-lootplus-design-20261209.md`。

## 0. 摘要（关键决定）

1. **放在哪**：新包 `lootplus/`（自己的代码、测试、配置、日志），**跑在 longmove 服务进程里**（`python -m longmove serve` 的主循环里多一个 `looter.tick()`），和长途移动共用同一个 `Live`：同一套 MCP 连接、同一份每人调用间隔、同一个退避状态。不开第六个进程，不改五个守护。loot+ 的 tick 单独 try/except，**连续出错 3 次自己变 off**（只在内存里；服务重启或 `mode` 键改变才恢复）。**loot+ 从不在调用里等**：发之前 `Live.pace_wait(m) > 0` 就留到下一个 tick，一个 tick 里发调用不超过约 1.5 秒，不用 `call_patient`，停人用 `call_now`（2.2）。
2. **触发**：三种：战后自动（开关 `auto`，默认关）、长途移动的拾取步骤交给它（开关 `longmove_delegate`，默认关；`start_run` 会回答接不接，不接 walker 照旧自己捡）、按请求（`POST /api/loot/run`，舵手打完怪调一次）。全部脱战 5 秒、没有大撤退、travel 是 idle、没有长途移动才开始（自动轮还要没有退避）。**有人进战斗 / 被打 / 被怪盯上、大撤退、travel 变成 hold / released / fight / error 时立刻停，一个调用都不发**（和让位一样，交给守护和模块 2）；只有超时、开关关掉 / 自动变 off、服务退出时，才把 loot+ 正在派去走的非主力停在原地（3.3）。
3. **给舵手让位（不读 events）**：一个手动锁 `POST /api/loot/hold`，加上从记录里看出来的迹象：主力被别人走动、坦克 / 骑士 / 盗贼脱战时被别人移动、loot+ 正在带的人偏离 loot+ 给他的目标点、计划好的尸体被别人捡了。让位时 loot+ 一个调用都不发（包括 `item_info`）。
4. **尸体从哪来**：采集器加一个"尸体窗口"：**全队脱战时**，战斗结束后 90 秒内（或者 loot+ 写了 `data/lootplus/corpse_request.json` 请求时，最多 120 秒），每轮 look 去掉 `alive: true`，尸体随原来的 look 一起来，**不多一次调用**；有人开打，下一轮恢复；某个队员的 look 满 40 个后，他的 look 一轮去掉、一轮带上交替。记录里按队员标 `corpse_view`（这一轮他的 look 有没有去掉 alive），`corpses` 的 can / looted / seen_by 只从这些 look 算；没有窗口数据的轮次计划冻结，**不当成尸体没了**。工具说明写明 can 是对看的人而言的，所以第一个人捡完后谁还看到 can，就是他自己那份任务物品（Q290 的钥匙就是这种）。
5. **任务物品**：不需要事先有"哪个怪掉哪个物品"的表：先由一个人捡走钱和公共物品，再让还看到 can、任务日志里有未完成收集目标的人各捡自己那份（5.2 会从 loot 回复里慢慢学一张掉落表，只用来挑第一拾取人，没有也能用）。任务日志由采集器每人每 600 秒读一次（读数键 `qlog`；和宽 look、NPC look、背包、`equip`、`skills` 共用一个跳过集合，**一人一轮最多一个额外读取**；退避时跟着放慢）。
6. **包满**：捡之前按快照的空格数检查，不够就先删。**禁止名单先查**（蓝色及以上、任务物品、食物、水、药水、卷轴、布、宝石、配方、钥匙、任何人任务日志里的物品……）；允许名单（灰色、不比身上最小的包大的空包、材料 id 表）**全部按物品缓存的售价分档**：售价 < 100 铜的按售价从低到高删；≥ 100 铜的是"可以卖"档，只在为任务物品或蓝色及以上物品腾格子、便宜档删完还不够时才删；售价读不到不删。删除永远带 inventory 给的 from / slot，destroy 之前同一个 tick 现读一次背包核对那一格；五个人里有一份任务日志不是 120 秒内成功读到的，整次不删；正在交水的人不清理。**铁律改之前 destroy 写死只演练**（11.4）。
7. **副本装备**：master loot 下由 Owentank 捡，按训练过的武器技能、护甲类型、属性权重（`stat_profiles.json`，护甲值也乘 armor 权重）打分、和身上那一栏比较提升来分。拾取绑定（任何品质）：给能用的人里提升最大的；提升都 ≤ 0 就给提升最大的人当备用；两人提升在 10 % 以内（以较大的提升为基数）给这一栏现在分数低的，再平按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank；没人能用的装备（双手武器和其他装备一样）给空格最多的人拿去卖（`for_sale`），非装备也给空格最多的人；判断要的数据读不到才给 Owentank 并报告（`unsure`）；坦克不装备双手武器。不加"主护甲类型优先"。**蓝色及以上的拾取绑定、品质或绑定读不到的物品，铁律改之前只演练，写"待人工分配"**。
8. **调用量**：估计每天约 6,100 次（约 0.07 次/秒），是采集器今天约 13 次/秒的 0.5 % 左右；每人每个 tick 最多一个动作（加上紧跟着它的读取）。
9. **开关默认全关**：`lootplus/config.json` 的 `mode` 默认 `off`；拾取、清理、装备三个部分可以单独"演练"或"开"，**但 destroy 和蓝色及以上拾取绑定的分配写死最高演练**（11.4 铁律，配置写 live 也一样，日志写原因）。
10. **分阶段**：0 采集器准备 → 1 任务物品 + 汇总（演练满 50 场战斗或 3 小时，再按请求，再自动）→ 2 包裹清理（演练攒到 30 条不过期的"会删"记录给 Supervisor 看；开 live 要等铁律改过）→ 3 副本装备分配（先在副本里演练对比；蓝色拾取绑定开 live 要等铁律改过）。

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
| **D 新包 `lootplus/`，跑在 longmove 服务进程里（选这个）** | 和 longmove 共用一个 `Live`：同一套 MCP 连接、同一份每人调用间隔（`Live._pace` / `sent_t`），采集器发布的退避只有一个人在跟；"现在谁在动主力"在同一个进程里用内存判断；控制台已经在启动时把 longmove 当子进程起来、退出后 5 秒内重启；新版本写 `logs/longmove.stop` 就上线，不用整台控制台重启 | longmove 服务多一份活：loot+ 的错误不能拖垮 longmove，所以 loot+ 的 tick 单独 try/except，出错只停 loot+ 这一轮，写 error 行；**连续出错 3 次 loot+ 自己变 off**（3.5）。loot+ 也不能拖慢 longmove 的主循环：它从不在调用里等（2.2）。 |

### 2.2 选定做法的细节

- 代码：`lootplus/`：`README.md`、`config.py`（配置和每次 tick 重读）、`plan.py`（纯函数：尸体筛选、谁先捡、谁还要捡）、`bags.py`（纯函数：空格计算、删除计划 `plan_clear(..., purpose)`、允许 / 禁止名单、售价分档）、`gear.py`（纯函数：能不能用、打分、分给谁）、`items.py`（物品属性缓存）、`runner.py`（`Looter`：`tick(now)`、`start_run(reason, **limits) -> {"accepted", "why", "run"}`、`run_done(run)`（还在捡是 None，结束了是 `{"how", "summary"}`）、`stop(why, halt=False)`、`hold(by, s)`、`release(by)`、`state()`）、`http.py`（`/api/loot*` 的处理函数）、`tests/`。
- 宿主：`longmove/__main__.py` 在建好 `Walker` 后建 `Looter(live, walker, cfg_path)`；主循环在同一个 `with lock` 里先 `walker.tick()` 再 `looter.tick()`，两个各自 try/except；退出时 `looter.stop("exit", halt=True)`。`longmove/http.py` 把 `/api/loot`、`/api/loot/run`、`/api/loot/hold`、`/api/loot/release` 转给 `lootplus/http.py`；处理函数只改 `Looter` 的状态、不调游戏，`wait_s` 的等待不占着锁；所有游戏调用都在 `looter.tick()` 里发。
- 读：采集器的快照记录（通过 `Live`，新加一个 `Live.record()` 取原始记录，不改 `compose`，免得动 longmove 的字段契约测试）、模块 2 的 travel / retreat / main（`Live.view()` 已有）、采集器新写的 `data/party_items.json`（第 4 节）、守护的 `data/decisions/<角色>.json`（每 tick 读一次，按 `seq` 记最近 5 秒的非空动作，3.4）、交水的 `data/trade/<角色>.json`（`decide/trade.py`，谁在交水，3.3 / 5.2）、`collector/config.json` 的 `loot_window_s`（3.6，文件变了才重读）。这些都是本地文件，不是游戏调用；**loot+ 自己不轮询游戏**。
- 调用：只有动作和"跟着动作的读取"：`move_to`、`loot`、`loot_assign`、`destroy_item`；删除前的 `quest_log` / `inventory`；新物品的 `item_info`；master 分配前过期的 `equipment`；拾取方式不明时的 `party`；开关打开时的 `set_loot_method`、`loot_roll`。**不调 `events`，不调 `look`**。怎么发：
  - **不在调用里等**（照 `longmove/engine.py` 的 `_held`）：给 M 发任何调用之前，`Live.pace_wait(M) > 0`（采集器在退避、离 M 上一次调用不到 pace_s）就不发，留到下一个 tick 按新的记录重新判断；**不用 `call_patient`**（服务器回"忙"也不在 tick 里重发，下一个 tick 重新判断）。
  - **一个 tick 的时间预算**：每个调用之前看这个 tick 开始以来过了多久，超过 `tick_budget_s` 1.5 秒就把剩下的全留到下一个 tick（下一个 tick 先用新记录重新查 3.3 / 3.4）。唯一的例外：destroy 和它前面那次核对用的 inventory 算一组（5.4），发 inventory 之前查预算，核对通过后紧接着发 destroy。
  - 普通调用走 `Live.call`（发一次；回答丢了重发一次是 Live 自己的 `RETRY_TOOLS`）；**停人（3.3 B 类）走 `Live.call_now`**，不受退避的 pace 限制。
  - 每人每个 tick 最多一个动作（move_to / loot / loot_assign / destroy_item / set_loot_method / loot_roll），加上紧跟着它的读取。
- 日志：`logs/lootplus.jsonl`，经 `collector/logfile.append` 写（按天 / 20 MB 归档，wow-guard-logs-rotation）。
- 控制台：不加新按钮（longmove 已经是子进程）；`main.js` 的 EXTRA_LOGS 加 lootplus 的几种行，`renderer.js` 的 `format` 加 lootplus 分支，`test/check.js` 把 `lootplus.jsonl` 加进真实日志的检查（7.2）。

## 3. 什么时候捡、什么时候停、怎么给舵手让位

### 3.1 三种开始方式

1. **按请求**：`POST /api/loot/run {"wait_s": 0-120, "why": "...", "by": "..."}`。舵手（或大副、Supervisor）打完怪调一次，"帮我捡"。只要 `mode` 和 `parts.loot` 实际是 `live`、没有自动变 off，`auto` 关着也能用。**第一阶段的实地试验就用这个**。
   - 开始条件：3.2 的第 2、3、4、5、7 条；第 8 条在写了尸体请求、等到尸体数据之后再判断（3.6），没有尸体就以"没有尸体"结束这一轮。退避不挡（照退避节奏走，2.2）。
   - **这次请求清掉 Y2–Y4 的让位**（舵手自己叫 loot+ 捡；之后新出现的迹象照样让位）。**不清别人的 Y1**：有 hold 时拒绝，回 hold 的 by / until；请求的 `by` 和 hold 的 `by` 相同时，同时解除这个 hold。
   - 回复 `{"accepted", "why", "run"}`；拒绝原因：`off`（mode 或 parts.loot 不是 live）、`auto_off`、`held`、`fighting` / `retreat` / `travel`（3.2 第 3、4 条）、`longmove`（长途移动在走）、`running`（已经在一轮里）、`stale`（记录或模块 2 的输出不新鲜）。
   - `wait_s` 大于 0 就等这一轮结束再回（和 longmove start 的 `wait_s` 一样，省轮询），**回复里带这一轮的汇总文本**（7.1 那一行，舵手直接读任务进度，例如 `Owenheal Murloc Head（Q559 4→5/10）`）。
2. **长途移动的拾取步骤**（`longmove_delegate: true` 且 loot+ 的拾取部分实际是 `live`）：`Walker._loot_begin` 不再自己 look，改为 `r = looter.start_run("longmove", loot_yd=30, enemy_yd=20 或撤退后 40, max_s=loot_max_s)`：
   - **不接受**（`r["accepted"]` 为 false，`why` 是 `held` / `yielding`（让位中）/ `backoff`（退避中）/ `off`（含自动变 off）/ `running` / `stale` 之一）：walker **照旧自己捡**，和现在一模一样；walker 的 `loot_scan` 日志行带 `lootplus_refused: <原因>`。每种拒绝一条测试。
   - **接受**：walker 进入等待（wait key `loot`，"loot+ 拾取中"），每个 tick 看 `looter.run_done(run)`；这一轮结束（包括 loot+ 因为变 off 或出错结束这一轮，`how` 是 `off` / `error`），或者 walker 自己计时等满 `loot_max_s` + 5 秒（loot+ 卡住也能出来），就照常休息 / 停下 / 继续走。walker 结束等待时 loot+ 这一轮按 3.3 A 类结束（不发调用）。
   - 开关关着或 loot+ 不是 `live`：longmove 自己的拾取和现在一模一样（有测试逐个事件比对）。
3. **自动**（`auto: true`）：长途移动之外的每场战斗后，满足 3.2 的条件就开始。

### 3.2 自动开始的条件（全部满足，每个 tick 从记录判断）

1. `mode` 为 `live`、`auto` 为 true、拾取部分实际为 `live`、没有自动变 off（3.5）。
2. 记录新鲜（`now - ts` ≤ 3 秒）；模块 2 的输出能从 `Live.view()` 拿到（`compose` 按 `snapshot_max_age_s` 5 秒过滤，**接受 5 秒**，不另加接口）。
3. 平静：没有队员 combat / attacked / 有 attackers，记录里没有以队员为目标的怪，持续 `calm_s` 5 秒（守护的 `FIGHT_CALM_S` 是 3 秒，多等 2 秒让守护先收尾）。
4. 模块 2 的 retreat 是 idle，且上次撤退结束已过 5 秒；travel **等于 `idle`**（travelling / hold / released / fight / error 都不行）。"上次撤退结束"和"最近 60 秒有过大撤退"只在内存里：**服务启动时按"刚撤退过"算**（头 5 秒不开自动轮，头 60 秒用撤退后的距离 40 / 80 码，3.7）。
5. 没有长途移动在走（`walker.phase` 不是 `moving`；赶路中的战斗由方式 2 处理）。
6. 没有 hold（3.4 Y1），最近 `yield_s` 30 秒没有让位迹象，记录的 `backoff` 是 null（退避中不开自动轮；按请求的可以，照退避节奏走）。
7. 主力活着、在地上（不在飞行 / 交通工具上）。第一、二阶段只在大陆（地图 0、1）；副本从第三阶段起。
8. 有可捡的尸体（3.6、3.7），至少有一个能捡的人（活着、在附近、没在交水）。

每轮有编号；捡过或放弃的尸体 id 记 15 分钟，不会捡第二遍（除非 5.3 里说的"腾出空格再捡一次"）。

### 3.3 停止条件（每个 tick 检查，A 类先查）

**A 类：立刻停，一个调用都不发**（正在走的人交给守护、模块 2、舵手或 longmove）

- 有人进战斗 / 被打 / 有怪以队员为目标；大撤退开始；travel 变成 hold / released / fight / error。
- 让位迹象（3.4 Y2–Y4）或 hold（Y1）。
- 长途移动开始：`Walker.start` 先调 `looter.stop("longmove start")`，**不停人**，交给 longmove；方式 2 下 walker 自己结束了等待。
- 被 loot+ 移动的队员死亡、读不到 3 秒、换了地图（停他的队列；整轮读不到就停这一轮）。
- 记录 5 秒不新鲜。

**B 类：停，并把 loot+ 正在派去走的人停在原地**

- 一轮超过 `run_max_s` 60 秒（方式 2 用 longmove 的 `loot_max_s` 30 秒）。
- 开关关掉：`mode` 或 `parts.loot` 改得低于 `live`；连续出错 3 次自动变 off（3.5）。
- 服务退出（stop 文件、控制台退出）。

停人**只停非主力**、**只停 loot+ 正在派去走**（已经发了 move_to、还没到、还没捡）的人，走 `Live.call_now(m, "move_to", 他自己的位置)`（位置取 `Live.view()`，拿不到就不发），不受退避的 pace 限制，也不看 1.5 秒预算。主力陪走到一半时不停主力（陪走的 move_to 每条最多 `escort_step_yd` 10 码，3.7，他最多再走完这一步）。A 类和 B 类同时成立按 A 类（零调用）。

为什么战斗、撤退时不停人：战斗一开始，守护按同一份记录下命令（坦克守护靠 attack 让服务器带他过去，`decide/trees/tank.py`；move_to 会顶掉 attack，`rogue.py` 的说明）；大撤退时采集器的 `/api/party` 给 `pause_moves: true`（"the guards walk the party back now, agents should not move_to them"）。loot+ 这时发 move_to 自己的位置会把人钉住。longmove 在战斗打断拾取时也不停人（`_loot_tick` 的 attacked 分支），只在移动结束时停非主力的拾取人。

### 3.4 给舵手让位（不读 `events`）

loot+ 每个 tick 记下两样东西：给每个人发的最后一个移动和它的**目标点**（尸体的位置；陪走时主力的目标也是尸体的位置）；每个守护**最近 5 秒的非空动作**（读 `data/decisions/<角色>.json`，按文件的 `seq` 记，同一个 seq 只记一次，`action` 为 null 的轮次不记；服务器的 follow 一次管很多轮，只看"最后一个动作"会误判）。

| 迹象 | 怎么看出来（都来自每秒的记录和文件） | 之后 |
|---|---|---|
| Y1 手动锁 | `POST /api/loot/hold {"by", "s" ≤ 900, "why"}`；`POST /api/loot/release {"by"}` 提前结束 | 到期前不发任何调用；`GET /api/loot` 和控制台显示谁锁的、到什么时候 |
| Y2 主力被别人走动 | (a) 模块 2 travel 是 `travelling`（主力脱战时 ≥ 3 码/秒，`common/travel.py` 的说明：脱战时主力的走动来自外面的 move_to），而 loot+ 和 longmove 最近 5 秒都没给主力发过移动；(b) loot+ 正在带主力陪走，从这次 move_to 之后的第二份记录起，连续两份记录里主力离 loot+ 给的目标点越来越远（比上一份远 ≥ 2 码），或者停在目标外（两份之间移动 < 0.5 码、离目标 > `reach_yd` 4 码），而 loot+ 没让他停 | 让位，主力停下 8 秒后才算结束 |
| Y3 其他人被别人移动 | (a) Owentank、Owenlight、Owenblade 的守护脱战时从不移动：脱战时 3 秒内移动 ≥ 3 码，loot+ / longmove 最近 5 秒没给他发过移动，且他的守护最近 5 秒的动作历史里没有 move / follow（例如水下上浮）。Owenheal / Owenfrost 跟随主力，只有主力站着、他离主力 ≥ 8 码、守护最近 5 秒没有 follow / move 时才算；(b) loot+ 正在派他去尸体，和 Y2 (b) 一样偏离 loot+ 给的目标点，且他的守护最近 5 秒没有 move / follow | 让位 `yield_s` 30 秒（从最后一次迹象算） |
| Y4 别人手动捡了 | loot+ 计划给 M 捡的尸体，在 loot+ 没让 M 对它调 loot 的情况下：**M 这一轮 `corpse_view` 为 true、看到了这具尸体，且他看到的没有 can 或 looted 为 true**。M 这一轮没有 corpse_view（交替轮、窗口过期、读不到）或者没看到这具尸体（视线挡住）都不算 | 停这一轮（A 类），`hand_yield_s` 120 秒内不开自动轮 |

- 让位期间**什么都不发**，包括排着队的 `item_info`、任务日志和背包的读取。
- `POST /api/loot/run` 清掉 Y2–Y4 的让位，不清别人的 Y1（3.1）。
- 简报里要加一句（给舵手 / 大副，通过 Supervisor，到 1b 阶段由 Supervisor 改）："打完怪调 `POST /api/loot/run` 让 loot+ 捡；要自己捡或要移动角色，先 `POST /api/loot/hold`"。
- 这些都不需要 events：记录每秒有每个人的位置、尸体的 can / looted 和每人的 corpse_view，模块 2 已经判断"主力在被外面走动"。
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

- 某个部分实际的级别 = `mode` 和这个部分里更低的那个（off < dryrun < live），再加两条硬上限：
  - **11.4 铁律上限**（铁律 `wow:rule:irreversible-ops-human-approval:v1` 改之前写死在代码里）：`destroy_item`（`parts.clear`）最高 `dryrun`；把**蓝色及以上的拾取绑定**物品分配给某人（`loot_assign` / `loot_roll`，`parts.gear`）最高 `dryrun`；**品质或绑定读不到的物品按蓝色拾取绑定算**。配置写 `live` 也一样，`config` 行和每一条受影响的行写 `capped: "铁律 irreversible-ops-human-approval 未改：只演练"`。绿色及以下的分配、普通拾取不受影响（FFA 下第一拾取人 loot 时顺带拿到的东西是正常拾取，铁律把"战后拾取"列为普通操作，5.2）。去掉上限是单独一次改动、单独审查（11.4）。
  - **自动变 off**：tick 连续出错 3 次，loot+ 在内存里把自己降成 off（不改配置文件），写 `auto_off` 行；变 off 之前按 3.3 B 类结束当前轮（停 loot+ 正在派去走的非主力，`call_now`；方式 2 下告诉 walker，`run_done` 的 `how` 是 `error`）。之后**只有服务重启，或配置里 `mode` 键本身的值改变**才恢复；改别的键（auto、parts……）重读配置也不恢复。
- `mode` 是 `off` 时：除了启动时一行 `config` 日志，什么都不做、不调用。`dryrun`：照样计划、写"会做什么"的日志行（带 `dry_run: true`），**一次游戏调用都没有**。
- 谁能打开：按 wow-guard-switches-off-until-user，开关由用户（经 Supervisor）决定；默认关，测试和实地试验通过后才开。
- 必须有的测试：`off` 时 longmove 的拾取和现在一模一样、loot+ 零调用；`dryrun` 零调用；一轮进行中改成 `off`，下一个 tick 就停（B 类）；`parts.clear` / `parts.gear` 配置 `live` 时 destroy 和蓝色拾取绑定的分配仍是 `dryrun`、原因在日志里，绿色分配和普通拾取照常；连续出错 3 次变 off，改别的键不恢复，改 `mode` 或重启才恢复。

### 3.6 尸体从哪来

**主要来源：记录里的 `corpses`（采集器改动，第 0 阶段）**

- **窗口什么时候开**（采集器配置 `loot_window_s`，默认 0 = 关；loot+ 至少是 dryrun 时设 90）：记录里最后一次战斗迹象（有人 combat / attacked）之后 `loot_window_s` 秒内，或者 loot+ 请求了（见下）；**并且全队脱战**：采集器自己的 `self.fighting` 为空（在打、被打、读不到的人都算在打；不用 `self.combat`，它不算读不到的人）。任何人进战斗 / 被打 / 读不到，**下一轮 look 立刻恢复 `alive: true`**。
- **窗口里怎么 look**：每轮 look（`collector/runner.py` 的 `LOOK_ARGS`）去掉 `alive: true`，其他参数（kinds、reaction、limit 40）不变，尸体跟着原来那次 look 一起回来，**不多一次调用**。交替按每个队员算：窗口里某个队员的 look 满 40 个（`count_full` 照记），他下一轮带 `alive: true`，之后他的 look 一轮去掉、一轮带上，交替到这个窗口结束；新窗口开始时重置。
- **记录**：`record.py` 的 `is_mob` 已经把 `alive: false` 排除在 mobs 外（守护看不到尸体，行为不变）。新加：
  - `members[m].corpse_view`：这一轮 m 的 look 去掉了 alive 并且成功回来就是 true，否则 false（旧版本采集器没有这个键）。
  - `corpses`：`[{id, entry, name, pos, map, level, rank, loot_owner, can: [看到 can loot 的队员], looted: [看到 looted:true 的队员], seen_by: [队员]}]`，**只从 corpse_view 为 true 的 look 算**，`entry` 用 `collector/sightings.entry_of`。
  - `party_sightings`（`record.py`）跳过 `alive: false` 的 player：窗口开着时，死去的队员会出现在别人的 look 里，跳过后 seen_by / cast_seen 和现在一样（第 0 阶段实现如果选择不跳过，必须在 record.py 的说明里写明差别）。
  - 死掉的敌对 NPC（kind `npc`，2026-12-08 起敌对 NPC 也算 mobs）进不进 `corpses`：由第 0 阶段实现决定，写进 record.py 的说明，并补进本节。
- **按请求打开窗口**：`data/lootplus/corpse_request.json`（单写者 loot+，tmp + rename）：`{"until": epoch 秒, "why": "...", "run": 轮号}`。采集器每轮读一次（本地文件，不是游戏调用）：`until` 在未来、`loot_window_s` > 0、全队脱战时，这一轮等同窗口打开（上面的交替规则照用）；`until` 最多算到文件修改时间 + 120 秒。文件没有、读不了、格式不对都当没有请求。loot+ 在实际级别是 live 的每一轮开始时写（`until` = 现在 + 这一轮的最长时间，最多 120 秒），这一轮结束时写 `until` = 现在。窗口外开始的一轮（例如舵手在战斗结束 90 秒后调 run）：先写文件，等记录里出现 corpse_view 为 true 的记录（一两轮）再计划；`corpse_wait_s` 5 秒还没有，就结束这一轮，汇总写"采集器没有给尸体数据"。
- **"这一轮没看"不等于"没有了"**：某个队员这一轮 corpse_view 为 false（交替轮、窗口过期、他读不到）时，他那部分计划冻结：不派新的、不判断 Y4、不算"尸体不见了"，等他下一份 corpse_view 为 true 的记录。视线挡住看不到某具尸体，也只算"没看到"。尸体不见了 = 连续 3 份记录里，所有 corpse_view 为 true、离这具尸体 ≤ `loot_yd` 的队员都没看到它（7.4）。
- **为什么要"每人各自的 can"**：工具说明："look shows a corpse as lootable (can:['loot']) only while it holds money or an item you can take now"。第一个人捡走钱和公共物品之后，还看到 can 的人，就是还有自己那份（多份掉落的任务物品）或者剩余物品。这就是任务物品的信号，不需要掉落表。
- 代价：0 次调用；战后窗口里尸体会占 look 40 个名额里的几个（12-08 每场最多 11 只，中位数 1），远处的活怪可能被挤掉。12-09 00–06 UTC 的采集器汇总里，满 40 的 look 只出现在 00、04、05 点（那几个小时非怪 NPC 最多 16 个，像在城里），所以全队脱战 + 满 40 后交替这两条保护够用；第一阶段演练时盯着 `count_full`。

**后备：视野缓存**：只在**采集器是旧版本**（记录的 members 里没有 `corpse_view` 键）或者 **`loot_window_s` 为 0** 时用：`/api/sightings?category=corpse&near=<主力>`。缓存里每具尸体只有最后一个看见者的 can / looted / loot_owner，所以后备时 loot+ 只能像 longmove 那样每具派一个人捡，不派第二个人捡任务物品；`start` 行和汇总写明 `corpses: "sightings"`（"尸体来自视野缓存"）。窗口开着时每轮的 look 也喂视野缓存（`sightings.py`），五个人的 can 会轮流覆盖同一具尸体，所以有窗口数据时不用缓存。

**筛选**：离主力 ≤ `loot_yd` 30 码；离要去捡的人 ≤ `walk_yd` 30 码；和他的高度差 ≤ `max_dz_yd` 5 码（别的楼层不去，例如死亡矿井的船，wow-deadmines-ship-z-limit）；是队伍的（loot_owner 是队员，或有队员看到 can）；不在"已完成"集合里。

**第 0 阶段要实地确认**（8.1 试验清单）：带 `reaction` 过滤、去掉 alive 的 look 会不会返回尸体（尸体还带不带 reaction 没人验证过；longmove 的拾取 look 只用 `kinds: ["creature"]`）；死掉的敌对 NPC 在 look 里是什么样子。

### 3.7 不把队伍带进没拉的怪

沿用 longmove `loot_corpses`（engine.py 第 2742 行）的判断，并加一条"路线"检查：

- 尸体 20 码（`enemy_yd`）内没有活着的、目标不是队员的敌对怪（记录的 mobs，2026-12-08 起含敌对 NPC）；精英 / 稀有精英 / boss 看两倍（40 码）。最近 60 秒内有过大撤退（服务启动后的头 60 秒也算，3.2 第 4 条）：40 / 80 码。
- **新加**：从捡的人现在的位置到尸体的直线，12 码（`line_yd`）内没有这样的怪（longmove 只看尸体周围）。
- 可选：尸体 40 码内有长途移动危险记忆里最近 30 秒见过的地方（`longmove/danger.py`），不去。
- 走法：直接 move_to 尸体的位置（怪站过的点，是真实点位）；**陪走的主力除外**：每条 move_to 最多 `escort_step_yd` 10 码（从主力现在的位置沿直线朝尸体取点，z 按两端插值；尸体在 10 码内就直接用尸体的位置），3 秒补发时取下一步（Supervisor msg_14ef9eec177f 第 2 点，见下面的副作用）；拾取的人自己仍直接走到尸体；每 `resend_s` 3 秒补发一次（每次都先过 2.2 的 pace 和预算检查）；`corpse_s` 12 秒内走不到拾取距离（`reach_yd` 4 码）就放弃这具（记剩余距离）。
- Owenheal / Owenfrost 的守护脱战时会把他们拉回主力 5 码内（`shared.b_follow`）。沿用 longmove 实地验证过的做法：尸体离主力 > 4 码时，主力陪着一起走过去（主力在 5 码内，他们的守护就不拉了）；≤ 4 码时他们自己去。主力在交水时不陪走（这时 Owenheal / Owenfrost 离主力 > 4 码的尸体跳过）。
- 已知副作用（和 longmove 一样）：主力陪走时，模块 2 会把主力的走动判成 `travelling`，这时有人被打会先进"赶路不还手"，直到主力站住超过 `TRAVEL_STOP_S`（约 3 秒）才放开。3.3 规定战斗时 loot+ 一个调用都不发，不再停主力：主力会把这一步走完或被他自己守护的命令顶掉。陪走每步最多 10 码（约 1.4 秒），所以最多晚约 3 秒放开（主力站住后的 `TRAVEL_STOP_S`），不接受走完 30 码的约 7 秒（Supervisor msg_14ef9eec177f 第 2 点）。分步的点是直线上取的，不一定是走过的真实点位：服务器走不到时按 partial 走近（8.1 的试验看这种情况多不多）。演练和 1b 时统计（11.1 第 9 条：汇总和 stats 行记"陪走中有人被打"的次数和延迟，`escort_hit`）；见 12.2 第 2 条。

### 3.8 拾取方式（FFA / master / group）

- 不额外调用就能知道：尸体有没有 loot_owner（FFA 下没有 owner 但有 can）；loot 回复里有 `master_loot` → master；有 `rolling` → group / need_before_greed；`remaining` 里有 `round_robin` → round robin 或 group 的阈值以下。只有在拿不准又要紧时（第三阶段，或记录里五个人一起读不到再恢复之后，即可能重登过）调一次 `party` 看 `loot_method`。
- 野外：FFA（现行规则 wow-loot-method-free-for-all）。看到别的方式（12-07 晚上就出现过 round_robin 剩余物品）：写 `method` 警告行和控制台事件；`set_loot_method` 开着时由 Owentank（队长）发 `set_loot_method method=free_for_all`，10 分钟内最多一次。
- 副本：master，Owentank 是 master looter，阈值 2（第三阶段）。`set_loot_method` 开着时：进副本（地图不是 0、1）设 master（`master` 参数是 Owentank 的 id 2136），出副本设回 FFA。默认关：现在由舵手手动设。
- group 是误设时的补救：5.6。

## 4. 数据：有什么、缺什么、怎么拿

| 数据 | 现在 | 缺 | 怎么拿 | 调用 / 天 |
|---|---|---|---|---|
| 尸体（位置、loot_owner、每人 can / looted） | 不在记录里（每轮 look 有 `alive: true`）；视野缓存有，但只有最后一个看见者的 can | 每人的 can；这一轮谁的 look 带了尸体 | 采集器的尸体窗口、`members[m].corpse_view`、按请求打开窗口（3.6） | 0 |
| 活怪（反应、等级、rank、目标） | 记录 `mobs` | — | 直接用 | 0 |
| 战斗、撤退、赶路状态 | 记录 combat / attacked；模块 2 travel / retreat | — | 直接用（模块 2 的输出接受 5 秒，3.2） | 0 |
| 空格数 | 记录 `bags {free, total, level, age_s}`，每人每 300 秒 | — | 直接用，减去 loot+ 之后自己新增的格子，加上真删掉的叠（5.3） | 0 |
| 背包物品（id、数量、品质、容器、格子、suffix）、装着的包的大小 | 采集器每 300 秒读的 `inventory` 回复里有，但只留了空格数和水 | 物品清单 | 采集器把同一次回复多留一点，写进新文件 `data/party_items.json`；**删东西时 loot+ 现读这个人的 inventory**：算计划 1 次 + 每叠 destroy 之前同一个 tick 核对 1 次（5.4） | 0（+删之前约 140） |
| 任务收集目标 `{quest, title, item, name, have, need, done, status}` | 没有 | 全部 | 采集器每人每 `quests_s` 600 秒读一次 `quest_log`（读数键 `qlog`，不和现有的 `quest`——只看 NPC 的 look——混；同时到期的轮流，一轮最多一个人；规则见下），写进 `party_items.json`；**删东西之前 loot+ 现读 120 秒内没有成功读数的人**（5.4） | 720（+删之前约 200） |
| 身上装备 | 没有（orca `eq.json` 是 12-05 的） | 全部 | 采集器每人每 `equip_s` 1800 秒读一次 `equipment`（读数键 `equip`，轮流）；master 分配时某个候选人的装备超过 10 分钟，loot+ 现读一次（第三阶段） | 240（+约 10） |
| 武器技能 | 没有（gear_optimizer 每次现读） | `skills` 里武器技能 value > 0 | 采集器每人每 `skills_s` 21600 秒（6 小时）读一次（读数键 `skills`，轮流） | 20 |
| 物品属性（class、subclass、slot、品质、bind、属性、护甲、dps、需要等级、stackable、售价） | orca `item_info_cache.json`：1,142 条、230 种物品，键是"别名:id" | 新见到的物品 | 本地缓存 `data/lootplus/items.json`（按 id，只存基础字段）；启动时从 orca 缓存导入一次；没见过的 id 由 loot+ 调一次 `item_info`，永久保存。`usable_by_you` 不用（工具说明写它会查熟练度，gear_optimizer 的注释说不查，没验证过；能不能用由 5.5 自己判断）。注意 `class` 是字符串，`subclass_id` / `quality_id` 是整数 | 约 60 |
| 等级 | 记录 `level` | — | 直接用 | 0 |
| 拾取方式 | 没有 | — | 3.8 推断，必要时 `party` 一次 | 约 5 |
| 包的大小（背包里没装上的空包） | `item_info` 没有包的格数 | 格数 | `lootplus/bag_sizes.json` 表：4496 Small Brown Pouch 6、5573 Green Leather Bag 8、5574 White Leather Bag 8、856 Blue Leather Bag 8、2657 Red Leather Bag 8、857 / 804 / 5576 / 1729 / 3352 为 10；**表里没有的包当成"不知道大小"，永远不删**。装着的包的格数：inventory 的 `containers` 形状没验证（第 0 阶段确认，8.1），不对就用 equipment 回复里的 `bags` | 0 |
| 谁在交水 | `data/trade/<角色>.json`（`decide/trade.py`） | — | 每个 tick 读文件：给的人状态 opening / offered / accepted、收的人状态 seen / opened / accepted 时算"在交水" | 0 |

**采集器的新读数（第 0 阶段，`collector/runner.py`）**

- 三种新读数用新的键 `qlog`（quest_log）、`equip`（equipment）、`skills`（skills），像 `bags` 一样接进所有地方：`EXTRA_READS`（退避时跟着放慢）、`read_one` 的参数和结果、`backoff_hits` 看的键表（`qlog` 回 "Too many open files" 也开始退避）、超时占位（读不完时结果里这三个键是 None）。
- 一轮里额外读取的先后：宽 look（轮到的那一个人）→ NPC look（最多 `QUEST_PER_ROUND` 2 人）→ 背包（最多 1 人）→ `qlog`（最多 1 人）→ `equip`（最多 1 人）→ `skills`（最多 1 人）。前面选中的人放进**同一个跳过集合**，后面的跳过他；所以**除了每轮的 look 和 status，一个人一轮最多一个额外读取**（不会出现 look + status + inventory + quest_log 四次调用超过 2 秒 deadline、整轮 look 都算超时的情况）。和 `bags_due` 一样：不在战斗的人才读（`self.fighting`）、读数还在跑的人不读、慢轮（超过 deadline 一半）之后不读。
- 第 0 阶段量一次三种调用的耗时（每种五个人各一次），写进第 0 阶段的审查材料（8.1）。

`data/party_items.json`（只有采集器写，tmp + rename；只在读到新数据时写，不是每轮；`t` 是最后一次**成功**读到的时间，读失败不改 `t`，另记 `err_t` 和 `error`）：

```json
{"schema": 1, "members": {"Owentank": {
  "inventory": {"t": 0, "free": 3, "items": [{"id": 6948, "count": 1, "quality": 1, "container": "backpack", "slot": 0}], "containers": [{"container": "bag1", "id": 5573, "size": 8}]},
  "quests": {"t": 0, "collect": [{"quest": 559, "title": "...", "item": 3716, "name": "Murloc Head", "have": 4, "need": 10, "done": false, "status": "incomplete"}]},
  "equipment": {"t": 0, "slots": {"main_hand": {"id": 0, "quality": 2, "suffix": null}}},
  "skills": {"t": 0, "weapons": {"Swords": 150}}}}}
```

（`containers` 的形状是假设，第 0 阶段按实地结果改。）另外在 8771 上加 `GET /api/party_items`（只读，给 Supervisor 看）。每秒写的快照 `snapshot.json` 不变大（只多 `corpses` 和每人一个 `corpse_view`）。

## 5. 规则

### 5.1 一轮拾取（野外 FFA）

```
开始（实际级别 live）:
  写 data/lootplus/corpse_request.json（3.6）；记录里还没有 corpse_view 的数据就等（最多 corpse_wait_s 5 秒）
计划（plan.py plan_run，纯函数）:
  尸体 = 3.6 / 3.7 筛过的，离主力近的先
  每具尸体: 第一拾取人 = first_looter(尸体)            # 5.2
            之后的人   = 看到 can、需要自己那份的队员     # 5.2，在第一个人捡完之后，只看 corpse_view 为 true 的记录
  正在交水的人不派；每个队员一个队列；不同队员同时干；同一具尸体的"之后的人"等第一个人捡完
每个 tick（runner.py Looter.tick）:
  先查 3.3（A 类零调用、B 类停人）和 3.4（让位零调用）
  每个队员最多一个动作（加上紧跟着它的读取），发之前:
    pace_wait(他) > 0 → 留到下一个 tick；这个 tick 已过 tick_budget_s 1.5 秒 → 剩下的都留到下一个 tick
    他这一轮 corpse_view 为 false → 他的计划冻结
    在喝水 / 吃东西 / 读条 / 死了 / 太远 / 在交水 → 等（喝水最多 drink_wait_s 20 秒）或跳过
    空格不够 → 先清理（5.3、5.4；铁律改之前只演练，等于空格不够就跳过）
    走过去（Owenheal / Owenfrost 离主力 > 4 码时主力陪走）→ 到 4 码内 loot
    loot 回复 → 记下 items、gold；remaining 里 bags_full → 5.3；
                 unique → 记下；master_loot → 5.5；rolling → 5.6
  队列都空了，或者停了 → 一行汇总；corpse_request 的 until 写成现在
```

### 5.2 任务物品

- 某人的"需要" = 他任务日志里 `done: false` 的收集目标 `{物品 id: (任务, have, need)}`（来自 `party_items.json`，600 秒内的；超过 20 分钟没更新就当"不知道"，只按 can 判断）。
- **第一拾取人**（拿走钱和公共物品的人）：
  1. 尸体有 loot_owner（group / round robin / master）：就是他（master → 5.5）。
  2. FFA：某个人还没完成的收集物品，按已学到的掉落表（`data/lootplus/drops.json`：怪的 entry → 在 loot 回复里见过的物品 id，从每次 loot 回复学）会从这种怪掉，且这个物品不是"每人一份"的（同一具尸体上只出现过一份），就让他先捡；几个人都要时，have/need 最低的先（五个人要一起交，第 10 节问题 5）。
  3. 否则：Owentank、Owenlight、Owenblade 里最近的、空格够、没在喝水、没在交水的（他们的守护脱战不动，不用陪走），然后才是 Owenheal / Owenfrost。
- **第一拾取人 loot 时拿到的一切都是正常拾取**：FFA 下他顺带拿到的蓝色拾取绑定也是（铁律把"战后拾取"列为普通操作），不算 11.4 的分配。
- **之后的人**：第一个人捡完之后，看每个队员**下一份 corpse_view 为 true 的记录**：还看到这具尸体 can、并且"需要"非空（或不知道）的人去捡：这就是他自己那份（Q290 的钥匙这种）或剩余物品。某个队员一直没有 corpse_view 为 true 的记录，他这部分就冻结到这一轮结束（3.6）。"需要"为空的人不去捡剩余物品（只拿自己那份），除非剩余物品属于 5.4 禁止名单里的类别（蓝色及以上的非拾取绑定、任务物品、布、宝石、药水、食物、绿色装备等），那就派空格最多的人去（空格并列按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank），免得丢掉。
- **已知是蓝色及以上拾取绑定、或者品质 / 绑定读不到的剩余物品，不派第二个人去捡**（他一 loot 就绑在他身上，等于 11.4 的分配），只报告：写 `manual` 行"待人工分配：物品、尸体、建议给谁（按 5.5 的规则算）"，进控制台（7.2）。剩余物品的品质和绑定查物品缓存，没有就 `item_info` 一次（让位期间不发），还读不到就按这一条处理。
- 正在交水的人（3.3、第 4 节）不派去捡，他自己那份等交水结束（这一轮还没结束的话）。
- 日志里对上任务：捡到的物品 id 在他的"需要"里 → 写"Q559 Murloc Head 4→5/10"。
- 每人每具尸体只 loot 一次；只有 bags_full 且腾出了空格才再捡一次。
- 喝水的人（法师打完经常喝水）：排在最后；其他人都捡完了他还在喝，最多再等 20 秒；只有任务物品才打断喝水（走动会打断喝水，他的守护之后会再喝），只有钱就不打断（第 10 节问题 6）。

### 5.3 空格

- 某人现在的空格 = 快照 `bags.free`（300 秒内读的）− loot+ 之后让他新占的格子（他原来没有的物品 id 算一格）+ **真删掉的**整叠。**清理是演练时（包括 11.4 上限造成的演练）不加演练里"删"的叠**，不然 loot+ 以为有格子，去捡、回 bags_full、再"腾空格再捡"，绕到 `corpse_s` 才放弃。
- 捡之前要的空格：第一拾取人 ≥ `min_free` 2；捡自己那份的人 ≥ 1（他已经有一叠没满的同种物品时 0，叠数看物品缓存的 `stackable`）；副本里 Owentank 当 master ≥ 2；loot_assign 的收方 ≥ 1。
- 不够：按 5.4 删 `要的 − 现有` 叠，再捡；删不出来（或清理只演练）：第一拾取人换人；捡自己那份的人跳过并报告（"没拾取：包满，能删的都删了" / "没拾取：包满，清理只演练"）。
- **腾格子的目的**（`purpose`，传给 5.4 的计划函数）：`quest`（他自己那份任务物品，或 remaining 里的任务物品）、`blue`（remaining 里蓝色及以上的物品）、`other`（其余情况，包括捡之前还不知道尸体上有什么时：look 不列尸体里的物品）。只有 `quest` / `blue` 能动"可以卖"档（售价 ≥ 100 铜，5.4）。
- 捡完回复里 remaining 有 `bags_full`：
  1. 任务物品（每人一份）：只能给他本人腾格子（purpose `quest`）再捡一次。例如 12-08 17:59 的 Murloc Head 就值得删一个灰色物品去换。
  2. 已知蓝色及以上拾取绑定、或品质 / 绑定读不到的：不派别人（5.2），只让第一拾取人自己腾格子再捡一次（purpose `blue`；清理只演练时腾不出来），没捡到就写 `manual`（待人工分配）。
  3. 其他属于禁止名单类别的（蓝色及以上的非拾取绑定、绿色装备、布、宝石、药水、食物、水、卷轴、配方）：先按 5.2 派空格够的人去捡；没人能捡，再给第一拾取人腾格子（蓝色 → `blue`，其余 → `other`，只能删便宜档）。
  4. 剩下的是灰色或材料：不删别的东西去换（记"没拾取：包满，价值低"）。
- 清理只为了捡东西，目标是刚好够（2 格），不追求 Supervisor 进城整理时的"留 6 格"。
- 铁律改之前（11.4）destroy 只演练：live 里这一节一个都不删，汇总写"清理只演练"和"会删什么"。

### 5.4 清理：先查禁止名单，再看允许名单，按售价分档

只在 `parts.clear` 实际为 `live` 时真删；**铁律改之前实际级别最高 `dryrun`**（3.5、11.4）；`dryrun` 写"会删什么"。**按 id 判断，名字只用来写日志，从不按名字子串匹配**。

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
| N9 | **只删 inventory 回复里列出的背包格子**（container 是 backpack / bag1–bag4；keyring 不删），**永不碰装备栏和装着的包**。计划和调用**永远带 inventory 给的 from / slot，从不只传 id**（destroy_item 的说明写着脱战时装着的东西也能删，所以只能靠 from / slot 把它限定在背包里） |
| N10 | 物品缓存里没有、item_info 也读不到的；**售价读不到的** |
| N11 | 白色 / 绿色的武器和护甲：loot+ 不删（用户的规则是这些到商人处卖），只在汇总里列出 |
| N12 | 包：格数不知道的；比身上最小的装着的包大的（应该换上，报告"可以换包"）；这个人还有空的包栏时任何包都不删（应该装上，报告"可以装包"） |

**允许名单（只有这三种能进计划）**

| # | 候选 |
|---|---|
| A1 | 灰色（品质 0），不在禁止名单里的（例：878 Fist-sized Spinneret，售价 56 铜） |
| A2 | 背包里没装上的空包，格数 ≤ 身上最小的装着的包（格数表见第 4 节） |
| A3 | 材料 id 表（trade_goods / misc 品质 1，人工审过的表 `lootplus/materials.json`；表里只放 id，售价运行时读物品缓存，下表的售价只是审表用） |

**按售价分档**（物品缓存的 `sell_price`，单价，铜；A1、A2、A3 一视同仁，不再按 A1 → A2 → A3 的顺序）

| 档 | 条件 | 怎么删 |
|---|---|---|
| 便宜档 | 售价 < 100 铜 | 按售价从低到高删（同价时整叠总价低的先，再按 id 小的先） |
| 可以卖档 | 售价 ≥ 100 铜 | 只有腾格子的目的（`purpose`）是 `quest` 或 `blue`、便宜档删完还不够时才删，也是售价低的先；汇总里列成"可以卖" |
| 读不到售价 | — | 按 N10 不删 |

A3 材料表（售价取自 orca `item_info_cache.json`）：

| id | 名字 | 售价（铜） | 档 |
|---|---|---|---|
| 1015 | Lean Wolf Flank | 24 | 便宜 |
| 1080 | Tough Condor Meat | 78 | 便宜 |
| 1081 | Crisp Spider Meat | 50 | 便宜 |
| 2296 | Great Goretusk Snout | 50 | 便宜 |
| 3667 | Tender Crocolisk Meat | 25 | 便宜 |
| 3730 | Big Bear Meat | 45 | 便宜 |
| 12184 | Raptor Flesh | 87 | 便宜 |
| 12202 | Tiger Meat | 87 | 便宜 |
| 5503 | Clam Meat | 16 | 便宜 |
| 5504 | Tangy Clam Meat | 22 | 便宜 |
| 4461 | Raptor Hide | 208 | 可以卖 |
| 2318 | Light Leather | 15 | 便宜 |
| 3685 | Raptor Egg | 71 | 便宜 |
| 6889 | Small Egg | 4 | 便宜 |
| 730 | Murloc Eye | 16 | 便宜 |
| 1468 | Murloc Fin | 28 | 便宜 |
| 1475 | Small Venom Sac | 82 | 便宜 |
| 2251 | Gooey Spider Leg | 12 | 便宜 |
| 3174 | Spider Ichor | 16 | 便宜 |
| 5635 | Sharp Claw | 45 | 便宜 |
| 5637 | Large Fang | 75 | 便宜 |
| 5784 | Slimy Murloc Scale | 75 | 便宜 |
| 17056 | Light Feather | 7 | 便宜 |
| 17057 | Shiny Fish Scales | 7 | 便宜 |
| 17058 | Fish Oil | 7 | 便宜 |
| 3182 | Spider's Silk | 387 | 可以卖 |
| 5785 | Thick Murloc Scale | 500 | 可以卖 |

A2 的包（售价同样取自 orca 缓存）：5573 Green Leather Bag、5574 White Leather Bag、856 Blue Leather Bag、2657 Red Leather Bag 都是 875 铜，804 Large Blue Sack、5576 Large Brown Sack 2,500 铜，1729 Gunnysack of the Night Watch 500 铜：全在可以卖档。4496 Small Brown Pouch、857、3352 不在 orca 缓存里，item_info 读到售价后再分档，读到之前按 N10 不删。

- 表里很多是任务材料（Lean Wolf Flank Q90、Gooey Spider Leg Q93、Q92 的肉），N8 先查，有人的任务需要就不删。
- 工程零件（4359、4361、4363、4364、4371、4382）、Coarse Stone 2836、草药（Bruiseweed 2453）不在任何允许表里，所以不删。

**步骤（live；铁律改了以后才会真的走到 destroy）**

1. 这个人正在交水（`data/trade/<m>.json`，第 4 节）→ 不清理（skip `trading`）。
2. 五个人的任务日志：120 秒内成功读到的直接用，其余现读 `quest_log`；**任何一个人没有 120 秒内成功的读数**（读失败、超时、断线），**整次清理放弃**（fail closed，skip `quests_unread`，写是谁）。
3. 现读这个人的 `inventory`（1 次）→ 算计划：`plan_clear(member, need, purpose, inventory, quests, items, ...)`（纯函数，禁止名单 → 允许名单 → 售价分档）。
4. 每一叠：**同一个 tick 里**先现读一次这个人的 `inventory`，核对计划里那一格（from / slot）的 id 和数量没变，再发 `destroy_item {item: 计划的 id, from, slot}`（不带 count，整叠删）；核对不一致就不删这叠，这次清理结束（skip `slot_changed`）。第一叠和第 3 步的读取在同一个 tick 时，第 3 步的读取就是核对。发 inventory 之前查 1.5 秒预算，核对通过后紧接着发 destroy（2.2）。
5. 先读任务日志再读背包；从第 2 步到最后一次 destroy，loot+ 不给这个人发别的调用（不插 move_to / loot）。
6. 回复里的 `item` 必须等于计划的 id，不等就停止清理、写 error 行，这个物品 24 小时不再动。

- 上限：每人每轮最多删 4 叠，每人每天最多 30 叠；超过就停并报告。
- 只删需要的叠数。

**演练**（`clear: dryrun`，包括 11.4 上限造成的演练）：零调用。用 `party_items.json` 里的背包和任务日志算计划，`destroy` 行写"会删什么、用的哪条规则、哪一档、purpose"，并带每份输入的年龄（`ages_s`：这个人的背包、五个人的任务日志）；任何一份超过 120 秒的标 `stale_inputs: true`（照记年龄）；**每份输入都在 `dryrun_fresh_s` 600 秒以内的就计进给 Supervisor 的 30 条**，有一份超过 600 秒的不计（7.5、第 8 节；Supervisor msg_14ef9eec177f 第 1 点）。live 照旧要 120 秒内现读（`quest_fresh_s`），否则不删。某人的任务日志在 `party_items.json` 里根本没有成功读数时，和 live 一样整次放弃。live 时按现读的数据重算，和用缓存数据算的计划不同就写一行 `plan_diff`（两份计划都写）。

### 5.5 副本装备（第三阶段，master loot）

Owentank 捡尸体，回复的 `master_loot` 列出留给 master 分的物品 `{slot, id, name, count}`。每件先按下面第 1–7 条选出收方，再按第 0 条看能不能真分。

0. **11.4 上限**：蓝色及以上的拾取绑定，以及品质或绑定读不到的物品：只演练，不 `loot_assign`，**也不给 Owentank**；写 `manual` 行"待人工分配：物品、尸体、建议给谁（下面规则的结果）、原因"，进控制台的 only 列表（7.2）。其余（绿色及以下、非拾取绑定）按 `parts.gear` 的实际级别。
1. 查物品缓存（没有就 `item_info` 一次；读不到 → 第 0 条）。**不是装备**（宝石、配方、包、箱子之类）→ 给空格最多的人（空格并列按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank），写进汇总。**任务物品** → 有这个收集目标的人（have/need 最低的先），没人要就按非装备处理。
2. 候选人：活着、在队伍、在附近（loot_assign 要"eligible"）、有 1 格空、等级 ≥ 物品需要的等级，且能用：
   - 护甲：subclass 在这个人能穿的里面（布 1：五个人都能；皮 2：Owentank、Owenlight、Owenblade；锁甲 3：Owentank、Owenlight；板甲 4：40 级以后的战士 / 骑士，现在没人；盾 6：Owentank、Owenlight；杂项 0：项链、戒指、披风、饰品）。表照搬 `gear_optimizer.py` 的 `PROF`。
   - 武器：subclass 在职业允许的里面（`PROF`），**并且**这个人的 `skills` 里对应的武器技能 value > 0（`SKILL_SUBCLASS` 表照搬）。**Owentank 不装备双手武器（slot `two_hand`）、不装备只能副手的武器（要留盾）**：分配装备时他不是这类武器的候选人（卖钱兜底见第 6 条）。
3. **打分**：`score(人, 物品, 栏位)` 照搬 `gear_optimizer.score`：属性点 × `stat_profiles.json` 的权重，**护甲值也乘 `armor` 权重**（Owentank 0.08、Owenlight 0.03、Owenblade 0.02、Owenheal / Owenfrost 0），武器 dps × 这个栏位的 dps 权重。**不加"主护甲类型优先"**，只按分数。"这个栏位现在的分数"：
   - 普通栏位：身上那件的分数，空着是 0；
   - 双手武器：现在主手 + 副手的分数之和；
   - 单手武器：Owenblade 主手、副手都比（副手 dps 权重 1.5），取提升大的那个栏位；其他人只比主手（副手 dps 权重 0）；
   - 戒指、饰品：两个里分数低的那个。
   提升 = 新物品在这个栏位的分数 − 这个栏位现在的分数。
4. **拾取绑定（任何品质）**：
   - 有候选人提升 > 0 → 给提升最大的人（标 `upgrade`）；
   - 有候选人但提升都 ≤ 0 → 给候选人里提升最大的当备用（标 `spare`）；
   - 平局：两人的提升之差 ≤ 两人中较大的提升（取绝对值）× 10 % → 给这个栏位现在分数更低的人；再平 → Owenheal > Owenfrost > Owenlight > Owenblade > Owentank；
   - 没有候选人（没人能用）→ 第 6 条（给空格最多的人拿去卖，`for_sale`）；判断要的数据读不到（候选人的装备、技能）→ Owentank，写 `unsure`。
   拾取绑定不看 `min_gain`（`min_gain_bop` 已删掉）。
5. **非拾取绑定（装备绑定、不绑定）**：提升 > `min_gain` 0.5 的人里提升最大的（`upgrade`）；没人超过 0.5 但有候选人 → 候选人里提升最大的（`spare`；以后还能交易，gear_optimizer 会重新分配）；平局规则同第 4 条；没有候选人（没人能用）→ 第 6 条。
6. **没人能用的装备**（双手武器和其他装备一样；Supervisor msg_87c366e22745 第 4 点、msg_14ef9eec177f 第 3 点）：不留在尸体上，给空格最多的人拿去卖（标 `for_sale`；空格并列按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank）。"坦克不拿双手"是不装备、不作为他的装备分配；卖钱兜底时 Owentank 只有在空格最多时才拿。
7. **随机后缀**：master_loot 给的名字和物品缓存里底子的名字**不同**才算后缀（底子名字本身带 "of the" 的，例如 1729 Gunnysack of the Night Watch，不算）。后缀的属性在 master_loot 里看不到，不算提升：
   - 拾取绑定：给候选人里**这个栏位现在分数更低的**，再平按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank（蓝色及以上：第 0 条，只演练）；
   - 装备绑定：按类型给能用的人：布 → Owenheal、皮 → Owenblade、锁甲 / 盾 → Owenlight（wow-loot-method-free-for-all 里的对照）；这张对照没有的类型（杂项：项链、戒指、披风、饰品；武器）按上一行拾取绑定后缀的规则（12.2 第 4 条）。
8. `loot_assign` 失败（收方包满 / 不 eligible）→ 按同样的排序换下一个人一次；再失败给 Owentank 并写 `unsure`。`for_sale`（没人能用的装备）和非装备例外：按空格从多到少换人，不因为失败转给 Owentank（他只有空格最多时才拿），两次都失败就留在尸体上写 `manual`。
9. loot+ 不帮人穿装备（穿不穿还是 Supervisor 的事，gear_optimizer 照旧）。

用 2026-12-08 死亡矿井的物品验证，**写成带固定装备夹具的测试**（属性取 orca 缓存；缓存里没有的，测试自带第一次实地见到时 item_info 回复的属性）：

| 物品 | 夹具（现装备） | 规则给的结果 | 11.4 |
|---|---|---|---|
| Emberstone Staff 5201（蓝、法杖 10、拾取绑定；orca 缓存里没有） | (a) Owenheal / Owenfrost 的提升差 > 10 %；(b) 在 10 % 以内、两人现主手 + 副手分数不同；(c) 再平 | 候选只有 Owenheal、Owenfrost（Owenlight 没有法杖技能，排除）；(a) 提升大的；(b) 现分数低的；(c) Owenheal | 只演练，`manual` |
| Cruel Barb 5191（蓝、单手剑 7、拾取绑定；orca 缓存里没有） | (a) Owentank 现主手的分数高于 Cruel Barb 对他的分数；(b) 低于 | 只有 Owentank 练了剑（Owenblade / Owenlight / Owenfrost 职业上能用剑但没练，排除）：(a) Owentank `spare`；(b) Owentank `upgrade` | 只演练，`manual` |
| Smite's Mighty Hammer 7230（蓝、双手锤 5、拾取绑定，+11 力量 +4 敏捷，dps 19.71） | Owenlight 现主手 + 副手分数 < 72.14 | Owenlight（11 × 1.0 + 4 × 0.5 + 19.71 × 3.0 = 72.14）；Owentank 不是双手武器的候选人 | 只演练，`manual` |
| Blackwater Cutlass 1951（绿、单手剑、装备绑定，+2 敏捷，dps 9.47） | Owentank 主手空着 | Owentank（只有他练了剑；2 × 0.6 + 9.47 × 2.0 = 20.15 > 0.5，`upgrade`） | 不受限 |
| Gold-flecked Gloves 5195（绿、布手套、拾取绑定，+4 力量 +3 智力，22 护甲） | 五个人手套栏都空着 | **Owenlight 5.86**（4 × 1.0 + 3 × 0.4 + 22 × 0.03）；Owentank 4.16、Owenheal 3.0、Owenfrost 3.0、Owenblade 2.64。（issue 文件里"给 Owenheal 或 Owenfrost"是人的判断，按打分是 Owenlight） | 不受限 |

另加一条护甲测试：两件只差护甲值的物品，对 Owentank 护甲多的那件分数高（差 = 0.08 × 护甲差）。

### 5.6 group roll 的补救（第三阶段，`roll_answer` 开关，默认关）

拾取方式被误设成 group / need_before_greed 时，loot 回复的 `rolling[]` 直接给出每件的 roll id（格式 `<lootId>:<slot>`），不用读 events。loot+ 对五个人各调一次 `loot_roll`：5.5 选出的收方（或需要这个任务物品的人）need，其他人 pass；同时按 3.8 把方式改回来。蓝色及以上拾取绑定（含品质 / 绑定读不到的）的 need 等于 11.4 的分配，铁律改之前只演练（写 `manual`）。**未验证**：一个人回复里的 roll id 是否对五个人都通用（格式看起来是），放进 1b / 第三阶段的试验清单（8.1）；**验证前 `roll_answer` 保持关**。每件 5 次调用。

## 6. 调用量

基础数据：12-08 是完整一天：551 场战斗、约 1,104 只怪（平均每场 2.0）；longmove 赶路时捡了 71 具；采集器 12-08 平均 11.78 次/秒，12-09 平均 12.81 次/秒（约 110 万次/天）。"能捡的尸体"按交战怪的 85 % 估，约 940 具/天（第一阶段演练时实测）。

| 项目 | 估算 | 次/天 |
|---|---|---|
| 第一拾取人：move_to（4 码内 0 次，平均约 1.2 次）+ loot 1 次 + 偶尔主力陪走 0.2 | 940 × 2.4 | 约 2,260 |
| 自己那份任务物品：假设 30 % 的尸体有、平均 3 个人要捡，每人 move_to 1.2 + loot 1 + 陪走约 0.5 | 940 × 0.3 × 3 × 2.7 | 约 2,280（0 ~ 3,000，看当天任务） |
| 停人（只在超时、关开关 / 自动变 off、服务退出时；战斗、撤退时不发） | 少 | 约 5 |
| 清理：每天约 40 次缺格，每次 quest_log 最多 5 + inventory 1（算计划）+ 每叠 inventory 1 + destroy 1（约 2.5 叠） | 40 × 11 | 约 440（**铁律改之前 destroy 只演练，实际 0**） |
| 按请求打开尸体窗口 | 写本地文件，采集器每轮读文件；尸体跟着原来的 look 来 | 0（一轮最多多等 1 ~ 2 秒） |
| 新物品 item_info | orca 缓存几天里攒了 230 种；启动时导入，之后只查新的 | 约 60 |
| 副本 master 分配：每天 1 ~ 2 个副本，约 25 件绿色以上，loot_assign + 过期装备读取（蓝色拾取绑定在 11.4 下只演练，实际更少） | | 约 60 |
| 拾取方式检查 / 设置 | | 约 10 |
| 采集器新增读取：quest_log 5/600 秒、equipment 5/1800 秒、skills 5/6 小时 | 720 + 240 + 20 | 约 980 |
| **合计** | | **约 6,100 次/天 ≈ 0.07 次/秒** |

- 和上一版（约 6,010）比的变化：清理 +100（destroy 之前同一个 tick 现读 inventory，每叠多 1 次：40 × 2.5）；停人 −15（战斗、撤退时不再停人，原来约 20）；按请求的窗口 0；退避中推到下一个 tick、不用 `call_patient`，调用数不增加（忙时不在 tick 里重发，反而少几次重发）；"一人一轮最多一个额外读取"只把采集器的读数往后挪，总数不变。合计约 6,095，按约 6,100 计；铁律改之前 live 实际约 5,650（去掉清理的 440 和一部分 master 分配）。
- 和采集器今天的约 13 次/秒（约 110 万/天）比，多 **0.5 % 左右**。
- 峰值：每人每个 tick（1 秒）最多一个动作（加上紧跟着它的读取：destroy 前的 inventory），一个 tick 里发调用不超过约 1.5 秒，所以一轮里最多约 5 次/秒，持续 5 ~ 15 秒；退避中每人间隔 pace_s 3 秒，被挡住的调用推到后面的 tick，不在 tick 里等；自动轮不在退避中开。
- 它替掉的：舵手手动拾取的 move_to、loot 和查看（舵手常常一圈五个宽 look），我们这边没有日志，估计不比这个少。
- 计数：`logs/lootplus.jsonl` 每小时一行 `{"loot": "stats"}`（按工具、按人统计调用），`GET /api/loot` 有当天合计，每天可以报给用户。

## 7. 日志、控制台、出错、安全

### 7.1 日志 `logs/lootplus.jsonl`

每行都是 `{"loot": "<种类>", ...}`，**判别键统一是 `loot`**；不用 `started`、`stopped`、`exit`、`interrupted`、`round_error`、`summary` 做字段名（控制台 `format` 的通用分支会认这些键），汇总文本放在 `text` 字段。

| 种类 | 内容 |
|---|---|
| `config` | 启动和开关变化：mode、auto、parts、每个部分的实际级别（含 `capped` 铁律原因、`auto_off`）、阈值 |
| `start` | 轮号、原因（auto / longmove / api）、各部分实际级别、尸体来源 `corpses: "record" / "sightings"`、写没写 corpse_request、尸体表（名字、id、entry、距离、owner、谁看到 can）、每人空格、推断的拾取方式 |
| `refuse` | `start_run` / `run` 请求被拒：原因（held、yielding、backoff、off、auto_off、running、stale、fighting…）、谁请求的 |
| `corpse` | 一个人捡一具：谁、尸体、ok、gold、items、对上的任务（Q、have→/need）、remaining（原因）、错误 |
| `skip` | 没捡 / 没删什么、为什么（远、别的楼层、有活怪、包满且删不了、清理只演练、在喝水、在交水 `trading`、读不到、尸体不见了、没有 corpse_view、采集器没有给尸体数据、任务日志读不全 `quests_unread`、格子变了 `slot_changed`…） |
| `destroy` | 谁、id、名字、数量、from / slot、规则（A1 / A2 / A3）、档（便宜 / 可以卖）、售价、purpose、`dry_run`、`capped`、`ages_s`、`stale_inputs` |
| `plan_diff` | live 现读后重算的清理计划和演练计划不同：两份计划 |
| `assign` / `unsure` | 物品、给谁、规则（upgrade / spare / for_sale / suffix / 非装备 / 任务物品）、候选人表（提升、现分数）、`dry_run` |
| `manual` | 待人工分配：物品、尸体、建议给谁、原因（11.4 上限 / 品质或绑定读不到 / FFA 剩余的蓝色拾取绑定 / loot_assign 两次失败） |
| `roll` / `method` | 回 roll；拾取方式警告 / 设置 |
| `yield` / `hold` / `stop` | 让位（Y1 ~ Y4、哪种、谁、到什么时候）、停（原因、A 类零调用还是 B 类停人、停了谁） |
| `auto_off` | 连续出错 3 次自己变 off：最后的错误、结束的轮、停了谁 |
| `summary` | 每轮一行：`text`（下面这句）、任务进度、`for_sale`（可以卖）、`manual`（待人工分配）、`escort_hit`（陪走中有人被打的次数和最长延迟秒） |
| `stats` | 每小时一行：按工具、按人的调用数；推到下一个 tick 的次数（退避 `held`、预算 `over_budget`）；陪走中有人被打的次数和延迟 |
| `error` | tick 出错（截短的 traceback）、连续第几次 |

汇总行（日志字段 + 中文文本，控制台、终端和 `wait_s` > 0 的 `/api/loot/run` 回复都显示这句；任务进度用"谁 名字（Qxxx have→/need）"）：

```
拾取 #12（自动，3 具，8.4 秒）：Owentank 37 铜、Murloc Eye x2；Owenheal Murloc Head（Q559 4→5/10）；
Owenfrost Murloc Head（Q559 6→7/10）；清理 Owentank（只演练：铁律未改）：会删 Small Egg x3（4 铜）；
可以卖：Owentank Thick Murloc Scale x4（5 银）；没拾取：Bluegill Forager（Owenblade：20 码内有活着的敌人）
```

### 7.2 控制台

- `main.js` 的 `EXTRA_LOGS` 加 `{src: 'lootplus', base: 'lootplus', only: (rec) => !!rec && ['summary', 'yield', 'stop', 'unsure', 'manual', 'destroy', 'method', 'auto_off', 'error'].includes(rec.loot)}`。
- `renderer.js`：`format` 加 `line.daemon === 'lootplus' ? formatLoot(r, t)` 分支（不加的话 lootplus 行会落到 `formatGuard`）；`SRC_LABEL` 加 `lootplus: '拾取'`；`KEY_LABEL` 加 `loot: '拾取'`（`styles.css` 加 `kb-loot` / `kc-loot` 颜色）；`manual` 行显示"待人工分配"；包满且删不了的用已有的 `bags`（包裹）事件。
- `test/check.js`：每种 lootplus 行都有格式的手写用例；读真实日志的文件表（`check.js` 第 152 行）加 `['lootplus', 'lootplus.jsonl']`，并用和 main.js 一样的 `only` 过滤（像第 160 行对 longmove 只放 backoff 行那样），所以真实日志里的每种 lootplus 行也必须有格式、不落到"其他"。
- 改控制台要整台重启（只在野外 / 城里、不在副本里，wow-no-full-restart-in-instance）；可以等第一阶段演练有了数据再一起上。

### 7.3 `GET /api/loot`

mode、auto、parts、每个部分的实际级别（含 `capped`、`auto_off`）、状态（idle / waiting / running / yielded / held / off）、当前一轮、最近 20 行汇总、待人工分配的列表（最近的 `manual` 行）、最近一次拒绝、hold（谁、到什么时候）、当天调用数。

### 7.4 出错情况

| 情况 | 处理 |
|---|---|
| 有人进战斗 / 被打 / 被怪盯上、大撤退、travel 变 hold / released / fight / error | 停这一轮，一个调用都不发（3.3 A 类） |
| 删完还是满 | 不删第二次；这个人这具放弃，记"包满，能删的都删了"，控制台"包裹"事件 |
| 清理只演练时包满 | 不删；记"包满，清理只演练"；空格不加演练里删的叠 |
| 队员死亡 / 鬼魂 | 跳过他的；他是第一拾取人就换人 |
| 队员远（> walk_yd）、在别的地图、在飞、在船上 | 跳过，记原因 |
| 队员在交水 | 不派、不清理（`trading`） |
| 队员读不到 > 3 秒 | 停他的队列；整轮读不到就停（A 类） |
| 队员这一轮没有 corpse_view | 他的计划冻结，不算尸体消失、不判断 Y4 |
| 尸体连续 3 份记录没人看到 / loot 回"不存在" | 只算 corpse_view 为 true、离尸体 ≤ loot_yd 的队员；放弃，记"尸体不见了" |
| 窗口外按请求，`corpse_wait_s` 内没有 corpse_view | 这一轮结束，汇总写"采集器没有给尸体数据" |
| loot 被拒"不在旁边" | 再走一次（最多一次） |
| loot 回没东西 / 不能捡 | 当作完成 |
| remaining `unique` / `round_robin` | 记下；round_robin 时写拾取方式警告 |
| 12 秒走不到 | 放弃，记剩余距离 |
| 服务器忙、Too many open files、502 | 不在调用里等：采集器退避时按 `pace_wait` 推到下一个 tick；服务器回忙不在 tick 里重发，下一个 tick 按新记录重新判断；退避中不开新的自动轮、不接长途移动的委托 |
| 一个 tick 发调用超过 1.5 秒 | 剩下的留到下一个 tick（destroy 和它的核对算一组，5.4） |
| tick 出错 | 这一轮停，error 行；连续 3 次自动变 off（3.5） |
| 任务日志有一份不是 120 秒内成功读到的 | 整次清理放弃（`quests_unread`） |
| destroy 前核对那一格不一致 | 不删，这次清理结束（`slot_changed`） |
| destroy_item 失败、回复的 item 不对 | 停止这次清理，error 行，这个物品 24 小时不再动 |
| loot_assign 失败 | 换下一个人一次，再失败给 Owentank，`unsure`（`for_sale` / 非装备见 5.5 第 8 条） |
| 物品品质或绑定读不到 | 按蓝色拾取绑定算：不分配、不派第二个人捡、不给 Owentank，写 `manual` |
| 长途移动开始 | 停这一轮，不停人，交给 longmove |
| 服务重启 / 退出 | 退出时按 B 类停人（只停非主力，`call_now`）；这一轮丢掉（"已完成"集合在内存，重启后最多再试一次已捡过的尸体，loot 会回没东西）；重启后头 60 秒按"刚撤退过"（3.2 第 4 条）；自动变 off 被重启清掉 |
| 舵手同时在操作 | 3.4 |

### 7.5 安全（删错东西）

- 四道关：铁律上限（destroy 写死最高 `dryrun`，11.4）；`parts.clear` 要是 `live`；禁止名单在算计划时查一遍，**每次调用前再用刚读的背包和任务日志查一遍**，destroy 之前同一个 tick 核对那一格的 id 和数量；每轮 / 每天的数量上限。
- 任务日志 fail closed：五个人里有一份不是 120 秒内成功读到的，整次不删。
- 演练：`clear: dryrun` 时写"会删什么 + 用的哪条规则 + 哪一档 + 输入的年龄"；攒到 **30 条输入都在 600 秒以内的"会删"记录**（每条带输入的年龄）就把名单发 Supervisor，不等一天（11.2；msg_14ef9eec177f 第 1 点）；开 live 还要等铁律改过（11.4）。
- 测试：禁止名单每一条一个测试（包里只有这一类东西时，计划永远是空的）；用 orca 缓存里全部 230 种物品扫一遍：蓝色以上、任务、消耗品、布、宝石、配方一个都不会进计划；12-08 的错误（1080 / 1081 / 2296 在 Q92 的日志里）一定不删；做满但没交的目标也保护；售价分档（4461 Raptor Hide、3182、5785、所有已知的包都在可以卖档，`purpose` 为 `other` 时永远不删它们）。
- 只按 id + from / slot：计划和调用只用 id 和刚读到的格子，从不只传 id；名字只写日志。
- `/api/loot*` 经 longmove 的 HTTP 服务转发，沿用它只听 127.0.0.1、查 Host 和 Origin 的做法（`longmove/http.py`），别的网页不能触发拾取或删除。

## 8. 分阶段

| 阶段 | 内容 | 上线条件 |
|---|---|---|
| 0 采集器准备 | 尸体窗口（`loot_window_s`，默认 0；全队脱战才生效、有人开打下一轮恢复、满 40 后按队员交替）、`members[m].corpse_view`、`corpses` 只从 corpse_view 的 look 算、`corpse_request.json` 的读取、`party_sightings` 跳过 alive:false；`data/party_items.json`（`qlog` / `equip` / `skills` 读数，`quests_s` / `equip_s` / `skills_s` 默认 0，接进 EXTRA_READS / read_one / backoff_hits / 超时占位和同一个跳过集合）、`GET /api/party_items`；守护行为不变 | 测试（窗口关 = 记录和现在一模一样；尸体不进 mobs）、变异、独立审查；8.1 里第 0 阶段的实地确认；整台控制台重启要在野外 / 城里、脱战、没有长途移动，先通知 Supervisor 等它同意；之后把读数打开（改配置不用重启） |
| 1a 演练 | `lootplus/` 上线，`mode: dryrun`：每场战斗后算计划、写汇总，**零调用**；**满 50 场战斗或 3 小时（先到哪个算哪个）**，计划和实际情况（记录里 looted 的变化、longmove 的 loot 事件）对得上就把数据发 Supervisor，批了进 1b；盯 look 满 40 的次数 | longmove-only 重启（写 `logs/longmove.stop`） |
| 1b 按请求 | `mode: live`、`auto: false`：Supervisor 安排舵手在一个有五人共享收集任务的野外点，打完怪调 `POST /api/loot/run`，约 20 场；统计陪走中有人被打的延迟 | 1a 的数据 Supervisor 看过 |
| 1c 自动 | `auto: true`、`longmove_delegate: true` | 1b 通过 |
| 2 清理 | `clear: dryrun`（铁律改之前写死就是这样）：攒到 **30 条输入都在 600 秒以内的"会删"记录**就把名单发 Supervisor 逐条看；live 之前做 8.1 的 destroy 试验 | 名单没有错；**铁律已改**（Supervisor 拿演练名单找用户明确同意并改了铁律；去掉代码里的上限是单独一次改动、单独审查） |
| 3 副本装备 | 一次副本里 `gear: dryrun`，"会分给谁"和实际分配对比；然后绿色及以下可以 `live`；蓝色及以上的拾取绑定在铁律改之前只演练（`manual` 待人工分配）；`set_loot_method`、`roll_answer` 各自试验（8.1） | 对比没有错分；蓝色及以上拾取绑定开 live 还要**铁律已改** |

每个阶段：写代码前设计已批；代码有单元测试 + 变异检查 + 独立审查（`reviews/review-lootplus-*.md`），审查轮数按 wow-review-rounds-limit；上线只在野外 / 城里、脱战、没有长途移动。

### 8.1 试验清单

| 阶段 | 试验 | 怎么做 / 结果怎么用 |
|---|---|---|
| 0 | 带 `reaction` 过滤、去掉 alive 的 look 会不会返回尸体 | 打一只怪后看窗口里的记录有没有 `corpses`；不返回就停下来报 Supervisor，改第 0 阶段的 look 参数要再审 |
| 0 | 死掉的敌对 NPC（kind `npc`）在 look 里的样子 | 定下进不进 `corpses`，写进 record.py 说明和 3.6 |
| 0 | `inventory.containers` 的形状 | 对上 `party_items.json` 的 `{container, id, size}`；对不上就改用 equipment 回复里的 `bags` |
| 0 | `quest_log`、`equipment`、`skills` 三种调用的耗时 | 每种五个人各量一次，写进第 0 阶段的审查材料；超过 deadline 一半的照慢轮规则处理 |
| 1a / 1b | 陪走的分步点（直线上取的，3.7）会不会被服务器当成走不到的点 | 1a 的演练记下每个分步点的 path 情况（日志里的点和随后的位置），1b 看主力有没有走偏；偏了多就改用主力轨迹上的点，再审 |
| 1b / 3 | 5.6 的 roll id 是否五人通用 | 拾取方式误设成 group 时（或者 Supervisor 安排一次）看五个人的 roll；验证前 `roll_answer` 保持关 |
| 2（live 之前） | destroy_item 的 from / slot 指向别的物品、item 填计划的 id，会不会被拒 | 在城里用两个灰色物品：from / slot 指向灰色 B，item 填灰色 A 的 id。**这次试验本身就是 destroy_item，按铁律要用户明确同意后才做**：先不做，Supervisor 找用户改铁律时一起请他同意用两个灰色物品试（msg_14ef9eec177f 第 4 点）。不管拒不拒，destroy 之前同一个 tick 核对那一格照做；结果写进第 2 阶段的上线材料 |

## 9. 测试计划

- `plan.py`：第一拾取人的三条规则；之后的人只在看到 can 且有需要时，只看 corpse_view 为 true 的记录；没有 corpse_view 的轮次计划冻结、不算消失；尸体筛选（距离、高度差、已完成集合）；3.7 的尸体周围 / 路线检查（含精英两倍、撤退后加倍、敌对 NPC、重启后头 60 秒）；Owenheal / Owenfrost 的陪走；喝水的人排后面；在交水的人不派；已知蓝色拾取绑定 / 品质读不到的剩余物品不派第二个人、写 `manual`；第一拾取人顺带拿到蓝色是正常拾取。
- `bags.py`：空格计算（演练里删的叠不加回）；禁止名单每条一个测试（N9：计划里每一项都带 from / slot，没有 keyring、装备栏）；允许名单每条；**售价分档**：便宜档按售价从低到高、不按 A1 → A2 → A3；可以卖档只在 `purpose` 为 `quest` / `blue` 且便宜档删完时；售价读不到不删；A3 表每个 id 的档（4461 在可以卖档）；上限；230 种物品扫描；N8 的 12-08 场景；做满未交的目标；任务日志缺一份或超过 120 秒 → 计划为空（fail closed）；演练的 `ages_s` / `stale_inputs`；`plan_diff`。
- `gear.py`：5.5 的死亡矿井验证表（带夹具）；护甲测试（只差护甲值的两件，对坦克护甲多的分数高）；双手武器的现分数 = 主手 + 副手；戒指 / 饰品比差的那个；Owenblade 单手主副手都比；拾取绑定提升都 ≤ 0 → `spare`；10 % 平局（以较大的提升为基数）→ 现分数低的 → 优先顺序；`min_gain` 只管非拾取绑定（没有 `min_gain_bop`）；没练的武器排除；双手武器永远不作为坦克的装备分配；没人能用的装备（双手和非双手）→ 空格最多的人 `for_sale`（Owentank 只在空格最多时）；非装备 → 空格最多的人；空格并列的优先顺序；等级不够；后缀按名字不同判断（1729 不算后缀）；后缀拾取绑定给现分数低的；11.4：蓝色拾取绑定和品质 / 绑定读不到的 → `manual`，不给 Owentank。
- `runner.py`：3.2 每个条件拿掉一个就不开始；3.3 A 类每一条零调用（**"战斗开始那个 tick loot+ 零调用"**、大撤退、travel hold / released / fight / error、让位、longmove start 不停人）；B 类每一条只停 loot+ 正在派去走的非主力、走 `call_now`；A、B 同时成立按 A；Y1 ~ Y4 各一个；**"陪走中舵手反向移动主力"→ Y2 让位、不再补发**；Y3 用动作历史（`action` 为 null 的轮次不打断 follow）；让位时零调用（包括 item_info）；`run` 清掉 Y2–Y4、不清别人的 Y1（同一个 by 解除）；**假 Live 退避时 looter.tick 不阻塞**（tick 用时约 0，没有 sleep）、**不按旧 view 发命令**（被 pace 挡住的调用下一个 tick 按新记录重新判断，期间开打就零调用）；1.5 秒预算；`start_run` 每种拒绝原因一条测试（walker 照旧自己捡）；walker 等满 `loot_max_s` + 5 秒自己结束；loot+ 变 off / 出错时结束当前轮、walker 看到 `how`；连续出错 3 次变 off、改别的键不恢复、改 `mode` 或重启恢复；11.4：配置 `live` 时 destroy 和蓝色拾取绑定的分配仍是 `dryrun`、原因在日志里，绿色分配和普通拾取不受影响；`off` 零调用且 longmove 拾取事件逐个不变；`dryrun` 零调用；中途关开关；mode 变化重读；模块 2 输出接受 5 秒；corpse_request.json 开始时写、结束时 until 改成现在。
- 采集器：窗口关时记录逐字节不变（除了时间）；窗口开时尸体不进 mobs、每人的 can / looted 正确、只从 corpse_view 的 look 算；`corpse_view` 标记；窗口只在 `self.fighting` 为空时生效（读不到的人算在打），开打下一轮恢复 alive；满 40 后按队员交替、新窗口重置；corpse_request.json（until 在未来才算、`loot_window_s` 为 0 不算、坏文件当没有、最多文件修改时间 + 120 秒）；`party_sightings` 跳过 alive:false；`qlog` / `equip` / `skills` 在 EXTRA_READS / read_one / backoff_hits / 超时占位里（`qlog` 回 "Too many open files" 开始退避）；一人一轮最多一个额外读取和先后；`party_items.json` 只在有新读数时写、单人写、`t` 只记成功。
- 假世界：在 longmove 测试的 World 上加尸体（每人的 can、corpse_view）、loot 回复（remaining 的 bags_full / unique / round_robin、master_loot、rolling）、destroy_item、loot_assign、交水文件、守护的 decisions 文件。
- 变异检查：每条规则（N1 ~ N12、A1 ~ A3、售价分档、purpose、每个停止条件、A / B 分类、每个让位迹象、pace 推迟、预算、11.4 上限、自动变 off、窗口的两条保护、5.5 第 0 ~ 8 条）改掉一行，必须有测试失败（用 longmove 那种按字节读写、finally 还原的脚本）。
- 控制台：`check.js` 每种行有格式，真实日志循环里有 `lootplus.jsonl`。
- 回放：1a 演练的计划和实际对比。
- 实地：1b 的试验和 8.1 的试验清单。

## 10. 问题和最后的决定（Supervisor msg_2dcfee364331 的 11.1、msg_87c366e22745 的 11.5）

1. 宿主放在 longmove 服务进程里，可以吗？**决定**：可以。loot+ 的 tick 单独 try/except，连续出错 3 次自己变 off（3.5）；loot+ 不在调用里等（2.2）。
2. 尸体来源：采集器战后窗口去掉 `alive: true`（0 次调用，但尸体占 look 名额），还是每轮拾取让五个人各 look 一次（约每天 2,750 次）？**决定**：采集器窗口，只在全队脱战时生效、有人开打下一轮恢复、满 40 后按队员交替；记录按队员标 `corpse_view`；窗口外由 loot+ 写 `corpse_request.json` 打开（3.6）。
3. 舵手的简报是否改成"打完怪调 `/api/loot/run`，要手动先 hold"？**决定**：是；到 1b 阶段由 Supervisor 改简报，现在不改。
4. 拾取绑定的装备拿不准时怎么办？**决定**：不按"给 Owentank"、也不"留在尸体上 60 秒等回答"：拾取绑定（任何品质）有人能用就给提升最大的，提升都 ≤ 0 给提升最大的当备用，10 % 以内给这一栏现分数低的，再按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank；没人能用的给空格最多的人拿去卖（`for_sale`），只有判断要的数据读不到才给 Owentank 写 `unsure`。蓝色及以上的拾取绑定和品质 / 绑定读不到的，铁律改之前只演练，写"待人工分配"（5.5）。
5. FFA 下只掉一份的任务材料（如 Lean Wolf Flank）先给谁？**决定**：have/need 最低的先（五个人一起交）；本体规则 wow:rule:loot 的同一条由 lizard-brain 改成同样说法，改完把规则 id 告诉 Supervisor 核对。
6. 法师 / 牧师在喝水时，为了任务物品，等 20 秒后打断喝水去捡，可以吗？**决定**：可以，只为任务物品。
7. Spider's Silk、Thick Murloc Scale 这类值钱的材料能删吗？**决定**：允许名单全部按物品缓存的售价分档：< 100 铜的按售价从低到高删；≥ 100 铜的是"可以卖"档，只在为任务物品或蓝色及以上腾格子、便宜档删完还不够时才删，汇总列"可以卖"；售价读不到不删（5.4）。
8. 让 loot+ 自己改拾取方式（重登后改回 FFA、进副本设 master、出副本改回 FFA）吗？**决定**：第三阶段开，默认关。
9. 主力陪走时模块 2 会判成"赶路"，被打时晚放开；接受，还是让模块 2 认 loot+ 的走动？**决定**：接受，演练和 1b 统计次数和延迟（`escort_hit`）。战斗时 loot+ 不再停主力（3.3）；陪走的 move_to 每条最多 10 码，最坏仍约 3 秒（3.7；Supervisor msg_14ef9eec177f 第 2 点：不接受约 7 秒）。
10. 白色 / 绿色的非升级装备 loot+ 不删、只报告；已完成任务剩下的任务物品也不删、交给 Supervisor 手动处理。可以吗？**决定**：可以。
11. 控制台要不要加一个"拾取：关 / 演练 / 开"的选择框，还是只改配置文件？**决定**：先只改配置文件。
12. 宝箱（`use_object`）、开蚌壳腾格子要不要也做？**决定**：不在这次范围。

## 附录 A：改动一览（写代码时）

| 文件 | 改动 |
|---|---|
| `lootplus/*`（新） | 见 2.2 |
| `lootplus/config.json`、`materials.json`、`bag_sizes.json`（新） | 开关和阈值；A3 材料 id 表（只放 id）；包的格数表 |
| `data/lootplus/items.json`、`drops.json`、`corpse_request.json`（运行时生成） | 物品属性缓存；怪 → 掉落物品；尸体窗口请求（单写者 loot+） |
| `longmove/__main__.py` | 建 `Looter`，主循环里 `looter.tick()`，退出时 `looter.stop("exit", halt=True)` |
| `longmove/engine.py` | `Walker._loot_begin`：`longmove_delegate` 开着时调 `looter.start_run`，不接受就照旧自己捡（`loot_scan` 带 `lootplus_refused`）；接受就等待，每个 tick 看 `looter.run_done`，自己按 `loot_max_s` + 5 秒结束等待；`Walker.start` 先 `looter.stop("longmove start")`（不停人） |
| `longmove/http.py` | 转发 `/api/loot*` |
| `longmove/live.py` | `Live.record()`：原始快照记录 |
| `collector/runner.py` | 尸体窗口（`self.fighting` 为空才生效、开打下一轮恢复、满 40 后按队员交替、新窗口重置；`LOOK_ARGS` 在窗口内去掉 `alive`）；每轮读 `data/lootplus/corpse_request.json`；`qlog` / `equip` / `skills` 读数：`EXTRA_READS`、`read_one`、`backoff_hits`、超时占位、和宽 look / NPC look / 背包共用一个跳过集合（一人一轮最多一个额外读取）；`data/party_items.json` 的写入；`collector/config.py` TUNABLES 加 `loot_window_s`、`quests_s`、`equip_s`、`skills_s`（默认 0） |
| `collector/record.py` | `members[m].corpse_view`；`corpses`（`build_record` 里，只从 corpse_view 的 look 按 viewer 记 can / looted / seen_by）；`party_sightings` 跳过 alive:false |
| `collector/sightings_http.py` | `GET /api/party_items` |
| `heal-guard-app/main.js` | `EXTRA_LOGS` 加 lootplus（7.2 的 `only`） |
| `heal-guard-app/renderer/renderer.js`、`renderer/styles.css` | `format` 的 lootplus 分支、`formatLoot`、`SRC_LABEL` / `KEY_LABEL`、颜色 |
| `heal-guard-app/test/check.js` | lootplus 每种行的用例；真实日志循环加 `lootplus.jsonl` 和同样的 `only` |
| `decide/`、`common/` | **不改** |

## 附录 B：配置项

`lootplus/config.json`（默认值）：

| 键 | 默认 | 说明 |
|---|---|---|
| `mode` | `off` | off / dryrun / live |
| `auto` | false | 战后自己开始 |
| `longmove_delegate` | false | 长途移动的拾取步骤交给 loot+ |
| `parts.loot` / `parts.clear` / `parts.gear` | live / dryrun / dryrun | 各部分的上限级别；destroy 和蓝色及以上拾取绑定的分配另有 11.4 的硬上限（最高 dryrun，不是配置项） |
| `set_loot_method` / `roll_answer` | false / false | 3.8、5.6（`roll_answer` 在 roll id 验证前保持关） |
| `calm_s` | 5 | 脱战多久才开始 |
| `loot_yd` / `walk_yd` / `max_dz_yd` | 30 / 30 / 5 | 尸体离主力 / 离拾取人 / 高度差 |
| `enemy_yd` / `enemy_retreat_yd` / `line_yd` | 20 / 40 / 12 | 不惊动活怪（精英两倍） |
| `reach_yd` / `resend_s` / `corpse_s` / `run_max_s` | 4 / 3 / 12 / 60 | 走位和时间 |
| `escort_step_yd` | 10 | 陪走的主力每条 move_to 最多多远（3.7；战斗时晚放开最多约 3 秒） |
| `tick_budget_s` | 1.5 | 一个 tick 里发调用的时间预算（2.2） |
| `corpse_wait_s` | 5 | 按请求打开窗口后等尸体数据的最长时间（3.6） |
| `min_free` | 2 | 第一拾取人要的空格 |
| `drink_wait_s` | 20 | 等喝水的人 |
| `yield_s` / `hand_yield_s` / `hold_max_s` | 30 / 120 / 900 | 让位 |
| `quest_fresh_s` | 120 | 清理用的任务日志最多多旧（5.4，fail closed；演练里超过就标 stale_inputs） |
| `dryrun_fresh_s` | 600 | 演练的"会删"记录计进 30 条时，每份输入最多多旧（5.4、7.5） |
| `destroy_max_run` / `destroy_max_day` | 4 / 30 | 每人删除上限 |
| `cheap_copper` | 100 | 便宜档 / 可以卖档的分界（售价，铜） |
| `keep_ids` | [] | Supervisor 额外保护的物品 id |
| `min_gain` | 0.5 | 非拾取绑定的升级门槛（5.5 第 5 条）；拾取绑定不看它，`min_gain_bop` 已删掉 |

`collector/config.json` 新加的（TUNABLES，默认 0 = 关）：`loot_window_s`（loot+ 至少是 dryrun 时设 90）、`quests_s`（600）、`equip_s`（1800）、`skills_s`（21600）。

## 11. Supervisor 的决定和改动（msg_2dcfee364331，2026-12-09 06:05 UTC）

> 本节是决定记录，**已并入正文**（0 节、2 ~ 10 节、附录 A / B；对照见第 12 节）；写代码只照正文。审查之后的决定（11.5、第 12 节）在个别地方比本节更细，正文已经按它们写：例如 11.1 第 4 条"读不到数据给 Owentank"对品质 / 绑定读不到的物品改成按 11.4 上限处理（不给 Owentank，写"待人工分配"），"随机后缀的拾取绑定按类型对照"改成"给这一栏现在分数低的人"（5.5 第 7 条）。

Supervisor 审过，批准，按下面写代码。第 10 节的 12 个问题由 Supervisor 决定（用户规则："你自己选，不要我选"）。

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

### 11.5 审查后的决定（Supervisor msg_87c366e22745，已并入正文）

- 审查 review-lootplus-design-20261209（NEEDS_CHANGES：2 高、9 中、9 低）：两条高的按审查的改法改，中等的全部改，低的按审查的修法改；具体修法和正在写代码的两个 worker 拿到的一致，逐条见第 12 节。
- 第 1 点：允许名单（灰色、空包、材料）**全部按物品缓存的售价分档**：< 100 铜的按售价从低到高删（不再按 A1 → A2 → A3 的顺序）；≥ 100 铜的进"可以卖"档，只在腾格子的目的是任务物品或蓝色及以上、便宜档删完还不够时才删；售价读不到按 N10 不删。清理计划函数有 `purpose` 参数；汇总列"可以卖"；A3 表列出每个 id 的售价（5.4）。
- 第 2、3 点：拾取绑定（任何品质）统一按 11.1 第 4 条；"有人能用但提升都 ≤ 0"给能用的人里提升最大的当备用（`spare`），同样的 10 % 平局规则和优先顺序；删掉 `min_gain_bop`，`min_gain` 只管非拾取绑定；"10 % 以内"以两人中较大的提升为基数；写清双手武器（主手 + 副手）、戒指 / 饰品（两个里差的那个）的"这个栏位现在的分数"。**不加主护甲类型优先**，按分数给；`stat_profiles.json` 的 armor 权重乘护甲值。验证表按打分写：Gold-flecked Gloves 5195 → Owenlight，Cruel Barb → Owentank（备用），三件蓝色拾取绑定在 11.4 下只演练（5.5）。
- 第 4 点：没人能用的双手武器**不留在尸体上**，给空格最多的人拿去卖（`for_sale`；"坦克不拿双手"是不装备、不作为他的装备分配，卖钱兜底时 Owentank 只有在空格最多时才拿）；非装备物品（宝石、配方、箱子……）也给空格最多的人；空格并列按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank（5.5）。

### 11.6 复审前的决定（Supervisor msg_14ef9eec177f，2026-12-09 06:52 UTC，已并入正文）

- 第 1 点：清理演练的"会删"记录，每份输入在 600 秒（`dryrun_fresh_s`）以内就计进 30 条，照记年龄；live 照旧要 120 秒内现读（5.4、7.5、第 8 节）。
- 第 2 点：陪走的主力每条 move_to 最多 10 码（`escort_step_yd`）、3 秒补发，战斗时晚放开最坏约 3 秒，不接受约 7 秒（3.3、3.7）。
- 第 3 点：没人能用的非双手装备也给空格最多的人拿去卖，标 `for_sale`（5.5 第 4–6 条）。
- 第 4 点：destroy_item 的实地试验先不做；Supervisor 找用户改铁律时一起请他同意用两个灰色物品试（8.1）。
- 第 5 点：铁律改之前，蓝色及以上的拾取绑定只报"待人工分配"，代价由 Supervisor 向用户说明（5.5 第 0 条）。
- worker 按最小解释定的细节（12.2 第 4–7、10、11 条）交复审确认。

## 12. 审查修改对照（review-lootplus-design-20261209）

### 12.1 逐条对照

| # | 审查意见 | 改在哪 | 怎么改的 |
|---|---|---|---|
| 1 高 | 战斗 / 撤退时"原地停下"抢守护和模块 2 的移动 | 0 节第 2 条；3.3；3.5；7.1 `stop`；7.4；9；附录 A | 停止分成 A / B 两类：战斗、被打、有怪以队员为目标、大撤退、travel 变 hold / released / fight / error、让位、longmove start（交给 longmove）时**一个调用都不发**；只有超时、开关关掉 / 自动变 off、服务退出时停人，只停非主力、只停 loot+ 正在派去走的人，走 `Live.call_now`（move_to 自己的位置）；删掉"和 `_loot_end(halt=True)` 一样"的错误说法；测试"战斗开始那个 tick loot+ 零调用" |
| 2 高 | looter.tick 在锁里串行发调用，退避时在调用里睡 | 0 节第 1 条；2.2；3.7；5.1；6；7.4；9；附录 B `tick_budget_s` | 发之前 `Live.pace_wait(m) > 0` 就留到下一个 tick（照 `engine.py` 的 `_held`），不用 `call_patient`；每个调用之前看这个 tick 是否超过 1.5 秒，超过剩下的留到下一个 tick；停人用 `call_now`；HTTP 处理函数不调游戏；测试：假 Live 退避时 tick 不阻塞、不按旧 view 发命令 |
| 3 中 | 记录里"这一轮没看尸体"和"尸体没有 can 了"分不开 | 0 节第 4 条；3.4 Y4；3.6；4；5.1；5.2；7.4；8；9；附录 A / B | 采集器按队员标 `members[m].corpse_view`，`corpses` 的 can / looted / seen_by 只从 corpse_view 为 true 的 look 算；Y4 只认"M 这一轮 corpse_view 为 true、看到这具尸体、且没有 can 或 looted:true"；没有窗口数据的轮次计划冻结、不算消失；按请求打开窗口：loot+ 写 `data/lootplus/corpse_request.json`（`{"until", "why"}`），采集器每轮读，until 在未来、`loot_window_s` > 0、全队脱战时等同窗口打开（最多 120 秒），先写文件、等一两轮有 corpse_view 的记录再计划（`corpse_wait_s`），文件没有或坏了当没有；后备（视野缓存）只在采集器是旧版本或 `loot_window_s` 为 0 时用，汇总写明 |
| 4 中 | 11.1 第 7 条的售价分档没落到 A1 / A2 / A3 | 0 节第 6 条；5.3（purpose）；5.4（分档表、A3 售价表、A2 售价）；7.1 `summary` / `destroy`；7.5；9；10 第 7 条；附录 B `cheap_copper` | 允许名单全部按物品缓存售价分档：< 100 铜按售价从低到高删，不再按 A1 → A2 → A3；≥ 100 铜进"可以卖"档，只在 purpose 是 `quest` / `blue` 且便宜档删完时才删；售价读不到按 N10 不删；`plan_clear` 有 `purpose` 参数；汇总列"可以卖"；A3 表列出每个 id 的售价（4461 Raptor Hide 208 铜、3182 387 铜、5785 500 铜在可以卖档），已知的包都在可以卖档 |
| 5 中 | 按格子删除时格子可能已经换了东西 | 0 节第 6 条；4（背包、交水行）；5.4 N9、步骤 1–6；6；7.4；8；8.1；9 | 计划和调用永远带 inventory 给的 from / slot，从不只传 id；同一个 tick 里 destroy 之前现读一次这个人的 inventory 核对那一格的 id 和数量（每叠多 1 次调用，算进第 6 节）；先读任务日志再读背包，两者和 destroy 之间不给这个人插别的调用；N9 改成"只删 inventory 背包内容里列出的格子，永不碰装备栏"；第 2 阶段 live 前在城里实测"from / slot 指向别的物品、item 填计划 id"会不会被拒（8.1）；正在交水的人不清理、不派去捡 |
| 6 中 | 五份任务日志读不全时没有规定，演练走的不是 live 的读取路径 | 5.4 步骤 2、演练段；7.1 `destroy` / `plan_diff` / `skip`；7.4；7.5；8；9；附录 B `quest_fresh_s` | 任何一个人没有 120 秒内成功读到的任务日志，整次清理放弃（fail closed，`quests_unread`），写测试；演练记录带每份输入的年龄 `ages_s`，超过 120 秒的标 `stale_inputs`；输入都在 600 秒以内的计进 30 条（msg_14ef9eec177f 第 1 点）；演练仍然零调用；live 现读后重算，和演练不同写 `plan_diff` |
| 7 中 | 11.4 之后，被锁住的分配和删除没有收尾 | 0 节第 6、7、9 条；3.5；5.2；5.3；5.5 第 0 条；5.6；7.1 `manual`；7.2 `only`；7.3；7.4；8；9 | 清理是演练（含 11.4 上限）时空格不加演练里"删"的叠；品质或绑定读不到的一律按 11.4 上限处理（不分配、不给 Owentank，写"待人工分配"）；已知蓝色及以上拾取绑定的剩余物品不派第二个人去捡，只报告；被锁住的蓝色拾取绑定写 `manual` 行"待人工分配：物品、尸体、建议给谁"并进控制台的 only 列表；FFA 下第一拾取人 loot 时顺带拿到的是正常拾取；非任务物品的 bags_full 剩余先派有空格的人捡；第 2、3 阶段上线条件加"铁律已改" |
| 8 中 | 装备分配规则有空档，验证表和规则对不上 | 0 节第 7 条；5.5 第 3–7 条、验证表、护甲测试；9；10 第 4 条；11.5；附录 B | 拾取绑定（任何品质）统一按 11.1 第 4 条；提升都 ≤ 0 → 给提升最大的人当备用（`spare`），同样的 10 % 平局和优先顺序；删掉 `min_gain_bop`，`min_gain` 只管非拾取绑定；10 % 以两人中较大的提升为基数；写清双手（主手 + 副手）、戒指 / 饰品（差的那个）、Owenblade 单手的现分数；不加主护甲类型优先，护甲值乘 armor 权重（加护甲测试）；验证表按打分改写成带夹具的测试：Gold-flecked Gloves → Owenlight（5.86 对 3.0），Cruel Barb → Owentank（备用），三件蓝色拾取绑定只演练 |
| 9 中 | 采集器新读数没接进退避和"每人每轮一个额外读取" | 0 节第 5 条；4（新读数段、表里的键名）；8；8.1；9；附录 A | 新读数用键 `qlog`、`equip`、`skills`，加进 `EXTRA_READS`、`read_one`、`backoff_hits`、超时占位；宽 look、NPC look、背包和三种新读数共用一个跳过集合，一人一轮最多一个额外读取，先后写明；退避里跟着放慢；第 0 阶段量一次三种调用的耗时 |
| 10 中 | loot+ 正在带的人被舵手拉走时看不出来 | 3.4（目标点、Y2 (b)、Y3 (b)）；9 | loot+ 记下给每个人的目标点；这个人连续两份记录在远离目标（距离增加 ≥ 2 码）或停在目标外而 loot+ 没让他停，就算让位迹象；补"陪走中舵手反向移动主力"的测试 |
| 11 中 | 长途移动交给 loot+ 的握手没写失败情况 | 2.2；3.1 第 2 条；7.1 `refuse`；9；附录 A | `start_run` 返回接受与否和拒绝原因（hold、让位中、退避、off（含自动变 off）、正在一轮里、记录不新鲜）；不接受时 walker 照旧自己捡；walker 自己按 `loot_max_s` + 5 秒结束等待；loot+ 变 off 或出错时结束当前轮，`run_done` 的 `how` 告诉 walker；每种拒绝一条测试 |
| 12 低 | 第 0 阶段记录的几处细节没定 | 3.6；8；8.1；9；附录 A | "全队脱战"用采集器的 `self.fighting` 为空（读不到的人算在打）；交替按每个队员算、每个新窗口重置、持续到窗口结束；`party_sightings` 跳过 alive:false（不跳过就写明）；死掉的敌对 NPC 进不进 corpses 由第 0 阶段实现决定并写明；实地确认带 reaction 过滤的 look 会返回尸体、`inventory.containers` 的形状（试验清单） |
| 13 低 | "守护最后一个动作"从文件里读不到 | 3.4 开头、Y3 | loot+ 每个 tick 记下每个守护最近 5 秒的非空动作（按 `seq`），Y3 用这段历史判断 |
| 14 低 | 模块 2 输出的新鲜度和 travel 的 error 状态 | 3.2 第 2、4 条；3.3 A 类；3.7；7.4 | 模块 2 的新鲜度接受 5 秒（`compose` 的过滤）；travel 只认 `idle`，error 也停；服务重启后头 60 秒按"刚撤退过"处理 |
| 15 低 | 自动变 off 的语义没写 | 3.5；3.3 B 类；7.1 `auto_off`；7.4；9 | 自动变 off 只有服务重启或 `mode` 键本身改变才恢复；变 off 前按第 1 条收尾（只停非主力、只停正在派去走的人、`call_now`），告诉 walker |
| 16 低 | 让位期间零调用的边角 | 3.1 第 1 条；3.3 A 类；3.4 | 让位期间什么都不发，包括 item_info；`run` 请求清掉 Y2–Y4、不清别人的 Y1；longmove start 引起的停止不停人，交给 longmove |
| 17 低 | 随机后缀靠名字里的 "of the" 判断 | 5.5 第 7 条；9 | master_loot 给的名字和缓存里底子的名字不同才算后缀；后缀拾取绑定按"能用的人里该栏位现在分数更低的，再按优先顺序"给 |
| 18 低 | 非装备一律给 Owentank，兜底和"坦克不拿双手武器"冲突 | 5.5 第 1、2、6、8 条；9；11.5 | 没人能用的双手武器不留在尸体上，给空格最多的人拿去卖（`for_sale`），Owentank 只在空格最多时才拿；非装备物品也给空格最多的人；空格并列按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank |
| 19 低 | 日志行和控制台的缺口 | 7.1；7.2；7.3；9；附录 A | 7.1 补 `refuse` / `plan_diff` / `manual` / `auto_off` 行和"可以卖"、`escort_hit`、`capped`、`ages_s` / `stale_inputs` 字段；renderer `format` 加 lootplus 分支；check.js 把 `lootplus.jsonl` 和同样的 `only` 加进真实日志循环；lootplus 行统一用 `loot` 作判别键，避开 started / stopped / exit / interrupted / round_error / summary |
| 20 低 | 交水和拾取撞在一起 | 3.2 第 8 条；3.7；4（交水行）；5.1；5.2；5.4 步骤 1；7.4；9 | `data/trade/<m>.json` 状态是 opening / offered / accepted / seen / opened 的人不派去捡、不清理；主力在交水时不陪走 |
| 必改 1 | 0 节第 6 条和 A3 表"值钱放最后"、5.3 的"值得"清单 | 0 节第 6 条；5.3；5.4 | 按售价分档写进 0 节和 5.4，A3 表改成售价表；5.3 的 bags_full 处理按 purpose 分，"可以卖"档只为 `quest` / `blue` 动用；写明铁律之下 live 里这一段不删 |
| 必改 2 | 0 节第 7 条"拿不准给 Owentank"、5.5 第 4 / 5 / 7 / 8 条、`min_gain_bop`、Cruel Barb 一行、三件蓝色只演练 | 0 节第 7 条；5.5；附录 B | 5.5 按 11.1 第 4 条和 11.5 重写（`upgrade` / `spare` / 平局 / `unsure`）；删 `min_gain_bop`；Cruel Barb 按新规则是 Owentank（备用或升级）；三件蓝色拾取绑定标"只演练，manual" |
| 必改 3 | 3.5 的实际级别加 11.4 硬上限；0 节第 9 条 | 0 节第 9 条；3.5 | 实际级别 = mode 和部分里更低的，再加 11.4 上限（destroy、蓝色及以上拾取绑定的分配、品质 / 绑定读不到的最高 dryrun）和自动变 off |
| 必改 4 | 3.6 的窗口说明加两条保护 | 3.6 | 只在全队脱战时生效、有人开打下一轮恢复；满 40 后一轮去掉、一轮带上（按队员） |
| 必改 5 | 2.1 / 2.2 加连续出错 3 次变 off | 2.1；2.2；3.5 | 写进 2.1 的表、2.2 的宿主和 3.5 的语义 |
| 必改 6 | 第 8 节 1a"跑一天"、第 2 阶段"一天"、7.5"一天的名单"、铁律 | 8；7.5 | 1a 满 50 场战斗或 3 小时；第 2 阶段攒到 30 条输入都在 600 秒以内的记录；第 2、3 阶段 live 加"铁律已改" |
| 必改 7 | 7.1 汇总带任务进度、`wait_s` 回复带汇总文本、陪走中被打的统计、"可以卖" | 3.1 第 1 条；7.1 | 汇总例子改成"谁 名字（Qxxx have→/need）"；`wait_s` > 0 的回复带这行文本；`summary` / `stats` 记 `escort_hit`；`summary` 列 `for_sale` |
| 必改 8 | 5.6 roll id 放进试验清单，验证前 `roll_answer` 关 | 5.6；8.1；附录 B | 写进 5.6、8.1 和附录 B 的说明 |
| 必改 9 | 第 10 节第 4、7 条括号里的默认已被否掉 | 10 | 第 10 节每个问题后写最后的决定，去掉括号里的默认 |
| 必改 10 | 第 9 节加 11.4 上限、自动变 off、窗口保护、售价分档的测试 | 9 | 都加进第 9 节（runner、采集器、bags 三段） |
| 审查正文 | 工具说明对照：`usable_by_you` "不查熟练度"的说法 | 4（物品属性行） | 改成"工具说明写会查、gear_optimizer 的注释说不查，没验证过，不用它"；补 `class` 是字符串、`subclass_id` / `quality_id` 是整数 |

### 12.2 按已定的决定处理不了、或者我按最小解释写的地方（请复审 / Supervisor 定）

1. **演练的 `stale_inputs` 和读数周期对不上**（**已定**，msg_14ef9eec177f 第 1 点：演练输入在 600 秒内就计数并记年龄，live 照旧 120 秒现读）：演练零调用，只能用 `party_items.json`；任务日志每人 600 秒读一次、背包 300 秒，五份任务日志同时在 120 秒以内的时候很少，按"超过 120 秒标 stale_inputs、不计进 30 条"，30 条可能很久攒不到。可选：演练用更宽的年龄门槛、演练期间把 `quests_s` 调小、或者允许 loot+ 请采集器提前读（像 corpse_request 那样）。文档现在照决定写，没改门槛。
2. **战斗时不停人以后，陪走的"晚放开"上限变长**（**已定**，第 2 点：陪走 move_to 每条最多 10 码、3 秒补发，最坏约 3 秒，不接受 7 秒；3.7）：11.1 第 9 条接受的是"最多晚 3 秒"，那是按 loot+ 一看到有人被打就停主力估的；按第 1 条（战斗零调用）主力会把这次 move_to 走完（最多 30 码，约 4 秒）或被自己守护的命令顶掉，最多约 7 秒。文档照第 1 条写，演练统计 `escort_hit`（3.7）。
3. **非双手的"没人能用"装备仍给 Owentank**（**已定**，第 3 点：也给空格最多的人拿去卖，标 `for_sale`；5.5 第 6 条）：决定只把双手武器和非装备改成给空格最多的人；拾取绑定没人能用（11.1 第 4 条）和装备绑定没人能用（原 5.5 第 6 条）还是给 Owentank，而他是包最满的人（审查第 18 条的另一半）。
4. **装备绑定的随机后缀**（我按最小解释写的）：决定只改了拾取绑定的后缀；装备绑定沿用原来的类型对照（布 / 皮 / 锁甲 / 盾），对照里没有的类型（项链、戒指、披风、饰品、武器）暂按拾取绑定后缀的规则给。审查建议的"后缀名 → 属性表打分"没有采用。
5. **提升都 ≤ 0 时的 10 % 平局**（我按最小解释写的）：基数取"两人中较大的提升"的绝对值；较大的提升正好是 0 时只有完全相等才算平。
6. **"开关关掉"包括改成 dryrun**（我按最小解释写的）：`mode` 或 `parts.loot` 改得低于 live 都按 B 类停人（这一下是 live 那一轮的收尾，之后 dryrun 零调用）。
7. **`run` 和自己的 hold**（我按最小解释写的）："不清别人的 Y1"写成：请求的 `by` 和 hold 的 `by` 相同时同时解除，不同或没写 `by` 时拒绝。
8. **destroy 的实地试验本身就是 destroy_item**（**已定**，第 4 点：先不做，Supervisor 找用户改铁律时一起请他同意用两个灰色物品试；8.1）：按铁律，这次试验也要用户明确同意后才做；文档写成用两个灰色物品，什么结果都不会删掉灰色以外的东西。
9. **铁律之下蓝色拾取绑定留在尸体上**（**已定**，第 5 点：铁律改之前只报"待人工分配"，代价由 Supervisor 向用户说明）：第 3 阶段 master loot 下"待人工分配"的物品要有人及时在游戏里分；队伍走开或尸体消失就没了。文档只能做到马上报告（`manual` 进控制台和 `GET /api/loot`）。
10. **非拾取绑定提升都不过 `min_gain` 时**（我按最小解释写的）：沿用原 5.5 第 6 条"提升很小也给"，给候选人里提升最大的、标 `spare`，`min_gain` 只决定标 `upgrade` 还是 `spare`。
11. **几个新数**（我定的参数，可改）：`corpse_wait_s` 5 秒；Y2 (b) / Y3 (b) 的"停在目标外"用两份记录之间移动 < 0.5 码；corpse_request 的 until 最多算到文件修改时间 + 120 秒；便宜档同价时整叠总价低的先、再按 id。
