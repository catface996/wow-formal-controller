# 设计：loot+（战后拾取增强版）——Supervisor 已批准（msg_2dcfee364331），审查和复审意见已并入

- 日期：2026-12-09（文中日志时间都是 UTC）
- 来源：Supervisor msg_6874e0192fff；用户 2026-12-09 05:30 UTC 批准（"是不是可以让蜥蜴脑开发一个loot工具的增强版本？" → "那就安排蜥蜴脑来开发一个"）。
- 状态：**设计已批准；复审 review-lootplus-design-followup-20261209 的意见已按 Supervisor msg_d9cb4599082c 并入正文（12.3），不再做设计审查，代码审查时逐条核对**。批准：Supervisor msg_2dcfee364331（2026-12-09 06:05 UTC）；铁律上限：msg_3df0b54b540b（11.4）；审查后的决定：msg_87c366e22745（11.5）；复审前的决定：msg_14ef9eec177f（11.6）；复审后的决定：msg_d9cb4599082c（11.7）。第 11 节的决定已经并进正文，**写代码只照正文**，第 11 节是决定记录；已写好的纯函数（分支 `lootplus-core`，d8563f2）和正文不一致的地方以正文为准，要改的点列在 12.4。分支 `lootplus-design`（从 main 44402d1）。写完要单元测试 + 变异检查 + 独立审查；上线只在野外或城里、脱战、没有长途移动时。
- 读过的（只读）：工具说明 `loot_tool_help.json`（loot、loot_assign、loot_roll、set_loot_method、destroy_item、item_info、quest_log、quest_detail、inventory、equipment、skills、use_object、move_item、party、look）；`longmove/engine.py` 的战后拾取（`_loot_begin` / `_loot_tick` / `_loot_end` / `loot_corpses` / `loot_result`）、`_held`（退避时把调用推到下一个 tick）和 `longmove/live.py` 的退避跟随（`pace_wait`、`_pace`、`call`、`call_now`、`call_patient`、`compose`）；`collector/runner.py`（包裹读数、`EXTRA_READS`、`read_one`、`backoff_hits`、`bags_due` / `quest_due` 的跳过集合、`self.fighting`、退避、每轮 look 的参数）、`collector/record.py`、`collector/sightings.py`；`common/travel.py`、模块 2 的 retreat 输出；`decide/settings.py`、`decide/config.json`、`decide/trade.py`（交水的状态文件）、`decide/trees/shared.py` / `tank.py` / `rogue.py`；`heal-guard-app` 的日志接入（`main.js` EXTRA_LOGS、`renderer.js` 的 `format`、`test/check.js`）；orca 的 `stat_profiles.json`、`gear_optimizer.py`、`junk_audit.py`、`bagaudit.py`、`item_info_cache.json`、`issue-dm-loot-20261208.json`；wow-formal-control 的 `logs\`（含 archive、`decide_<角色>.jsonl`）和 `data\snapshot.json`、`data\guards\*.json`、`data\decisions\*.json`；审查 `reviews/review-lootplus-design-20261209.md`、复审 `reviews/review-lootplus-design-followup-20261209.md`；复审轮另读了 `longmove/live.py` 的 `_send`（重发、`RETRY_TOOLS`、客户端超时 5 秒）、lows-1b 分支（f025a44）的 `_pace_unlocked` 和 `reviews/review-lows1-followup-20261209.md`、`longmove/engine.py` 的暂停分支（第 1105–1130 行）、`longmove/__main__.py` 的退出顺序、`common/travel.py` 的 hold / 放开、`decide/trees/shared.py` 的 `b_follow`，以及纯函数分支 `lootplus-core`（d8563f2）。

## 设计变化（2026-12-10）：loot 永远不销毁物品

> 用户的决定（Supervisor msg_6391c15f140f；本体规则 `wow:team:owen-five:rule:loot-never-destroy:v1`）。本节取代本文其余各处关于清理、destroy、腾格子的 `purpose`、给 Supervisor 看的"30 条"演练记录、铁律上限里 destroy 那一项的说法。那些节在标题上标了"（已删除）"，原文收在折叠块里只作记录；第 10–12 节是当时的决定和审查记录，其中清理部分同样作废。

- **删了什么**：清理功能整个删掉，不是只靠 dryrun 开关挡着，任何模式下 loot+ 都不调 `destroy_item`。删掉的有：`lootplus/bags.py` 的清理计划（允许名单 A1–A3、按售价分档、每人每轮 / 每天的上限、destroy 之前的核对、destroy 的参数和回复检查）和两张表 `materials.json`、`bag_sizes.json`；`runner.py` 的清理状态、清理前专门给这个人读背包和五份任务日志的步骤（连同"服务器忙"按人和调用计的重发次数）、`destroy` 行和 `plan_diff` 行、`dry_counted` 和"30 条"的计数、`stats` 行的 `dry_reads`；`config.py` 的 `parts.clear` 和清理用的键（`destroy_max_run`、`destroy_max_day`、`cheap_copper`、`quest_fresh_s`、`dryrun_fresh_s`、`recheck_max_s`、`keep_ids`），以及铁律上限里 destroy 那一项（上限现在只管蓝色及以上拾取绑定的分配）。旧配置文件里还有这些键时照常读，每个键写一条配置问题"已删除：loot 永远不销毁物品（msg_6391c15f140f），忽略"，什么都不做。
- **保留的**：gear（master 分配、roll）不是销毁，照旧。原来禁止名单的类别还在，改成 `bags.kept_kind`，只用来判断尸体上剩下的东西值不值得派第二个人去捡（5.2 的剩余物品、5.3 的 bags_full）。采集器读任务日志（`data/party_items.json`，5.2 的"需要"）和背包空格（记录的 `bags.free`，5.3）照旧：这是拾取本身要用的；`collector/party_items.py` 的 `inventory` / `quests` 解析函数还在采集器里用。
- **硬保证**：loot+ 发的每个调用都经过 `runner.NeverDestroy`（就是 `Looter.live`），收到 `destroy_item` 直接拒绝：抛 `GameError`，什么都不发、不算调用数，写一行 `error`（`refused`），`stats` 行的 `refused` 计数；`call_once`、`call_now`、`call_now_once` 都一样。测试扫 `lootplus/*.py` 和 `longmove/*.py`：这个工具名只出现在 `FORBIDDEN_TOOLS` 那一行。这一层是"只开放用到的"（审查 review-lootplus-1b-neverdestroy-20261210 低 1）：工具名不管按位置还是 `tool=` 传、大小写、前后空格、服务器前缀都查，工具不是字符串也拒绝；读取只开放 `record`、`view`、`pace_wait`、`mono`、`sent_t` 和 `_get("/api/sightings")`；Live 的其他发送路径（`call`、`call_patient`、`_send`、`clients`、`client_factory`……）按名字都拿不到（`AttributeError`）。这只是按名字拿不到：用 Python 的自省仍然拿得到被包着的 Live（放行的读取是 Live 的绑定方法，`record.__self__` 就是它；改名后的属性 `_NeverDestroy__live`；`Looter.walker` 是长距离移动的 `Walker`，它的 `deps` 就是原始的 Live）。loot+ 的代码从不走这几条路（它只读 `walker.phase` 和 `walker.recent_loots`），源码扫描测试守着的是工具名（审查 review-lootplus-1b-postapproval2-20261210 低 4）。
- **背包满时改派**（5.3）：空格读得到、又不够这次拾取的人不派（第一拾取人要 `min_free` 2 格，自己那份 1 格，手上有一叠没满的同种物品时 0 格）。第一拾取人换成看得到 can、空格够（或读不到）的人（`skip`"包满：换成 X"）；没有这样的人，这具尸体放弃（"包满：没有空格够的人能捡"）；尸体归某人的拾取方式（master / group / round robin）下也放弃（"包满：尸体归 X"）。自己那份跳过（"包满：跳过他这份（loot 不销毁物品）"），别人那份照旧。loot 回复里因为包满留下的东西（bags_full）：回包满的人不再捡；值得捡的（`kept_kind`，任务物品也算）给看得到 can、空格最多的人；没人就留在尸体上（"包满：留在尸体上的东西没有空格够的人能捡"）；灰色和普通材料不派人。
- **都满时提示卖店**：因为空格放弃一次拾取时，如果五个人的空格全都读得到、又都不够这次拾取，写一行 `need_vendor`（要几格、每人几格、文本"需要卖店：五个人的空格都不够这次拾取（要 2 格；Owentank 0、…）"），`GET /api/loot` 的状态里 `need_vendor` 给出同样的提示，这一轮的汇总最后也加这句。提示一直留着，直到某份新记录里有人的空格够了，再写一行 `need_vendor`（`end: true`，"不再需要卖店：…"）；loot+ 变 off 或自动变 off 时（不再读记录，提示没法结束）当场撤掉（`end: true`、`why`，审查 review-lootplus-1b-neverdestroy-20261210 低 2）。控制台把它显示成"需要卖店"（包裹事件），结束行是普通事件；旧日志里的 `destroy` / `plan_diff` 行照样显示。

## 0. 摘要（关键决定）

1. **放在哪**：新包 `lootplus/`（自己的代码、测试、配置、日志），**跑在 longmove 服务进程里**（`python -m longmove serve` 的主循环里多一个 `looter.tick()`），和长途移动共用同一个 `Live`：同一套 MCP 连接、同一份每人调用间隔、同一个退避状态。不开第六个进程，不改五个守护。loot+ 的 tick 单独 try/except，**连续出错 3 次自己变 off**（只在内存里；服务重启或 `mode` 键改变才恢复）。**loot+ 从不在调用里等**：普通调用走新加的 `Live.call_once`（不重发、不等间隔：pace 没到就抛 `live.Deferred`，不 sleep；回答丢了不重发，下一个 tick 按新记录重新判断），发之前 `Live.pace_wait(m) > 0` 就留到下一个 tick；1.5 秒预算在每个调用之前查，所以一个 tick 最长是 1.5 秒加一次调用（一次调用最长约 5 秒客户端超时）；不用 `call_patient`，停人用 `call_now`。
2. **触发**：三种：战后自动（开关 `auto`，默认关）、长途移动的拾取步骤交给它（开关 `longmove_delegate`，默认关；`start_run` 会回答接不接，不接 walker 照旧自己捡）、按请求（`POST /api/loot/run`，舵手打完怪调一次）。全部脱战 5 秒、没有大撤退、travel 是 idle、没有长途移动才开始（自动轮还要没有退避；长途移动交给它的，脱战、撤退和 travel 以 walker 自己的判断为准，walker 脱战 3 秒，3.1 第 2 条）。**有人进战斗 / 被打 / 被怪盯上、大撤退、travel 变成 hold / released / fight / error 时立刻停，一个调用都不发**（和让位一样，交给守护和模块 2）；只有超时、开关关掉 / 自动变 off、服务退出时，才把 loot+ 正在派去走的非主力停在原地（3.3）。
3. **给舵手让位（不读 events）**：一个手动锁 `POST /api/loot/hold`，加上从记录里看出来的迹象：主力被别人走动、坦克 / 骑士 / 盗贼脱战时被别人移动、loot+ 正在带的人偏离 loot+ 发给他的**这一条 move_to 的目标点**（陪走时是这一步的分步点）、某人**看到过** can 的尸体被别人捡了。让位时 loot+ 一个调用都不发（包括 `item_info`）。
4. **尸体从哪来**：采集器加一个"尸体窗口"：**全队脱战时**，战斗结束后 90 秒内（或者 loot+ 写了 `data/lootplus/corpse_request.json` 请求时，最多 120 秒），每轮 look 去掉 `alive: true`，尸体随原来的 look 一起来，**不多一次调用**；有人开打，下一轮恢复；某个队员的 look 满 40 个后，他的 look 一轮去掉、一轮带上交替。记录里按队员标 `corpse_view`（这一轮他的 look 有没有去掉 alive），`corpses` 的 can / looted / seen_by 只从这些 look 算；没有窗口数据的轮次计划冻结，**不当成尸体没了**。工具说明写明 can 是对看的人而言的，所以第一个人捡完后谁还看到 can，就是他自己那份任务物品（Q290 的钥匙就是这种）。
5. **任务物品**：不需要事先有"哪个怪掉哪个物品"的表：先由一个**看到 can 的**人捡走钱和公共物品，再让还看到 can、任务日志里有未完成收集目标的人各捡自己那份（5.2 会从 loot 回复里慢慢学一张掉落表，只用来挑第一拾取人，没有也能用）。**剩余物品里有已知蓝色及以上拾取绑定、或品质 / 绑定读不到的物品时，这具尸体对所有人关闭**（包括为任务份额派的人），写 `manual`"待人工分配"（5.2）。任务日志由采集器每人每 600 秒读一次（读数键 `qlog`；和宽 look、NPC look、背包、`equip`、`skills` 共用一个跳过集合，**一人一轮最多一个额外读取**；退避时跟着放慢）。
6. **包满**：loot 永远不销毁物品（本文开头的设计变化，msg_6391c15f140f）：空格不够的人不派，他的那份改派给有空格的人；五个人都没空格时写 `need_vendor`、状态里提示"需要卖店"（5.3）。原来的清理规则已删除（5.4）。
7. **副本装备**：master loot 下由 Owentank 捡，按训练过的武器技能、护甲类型、属性权重（`stat_profiles.json`，护甲值也乘 armor 权重）打分、和身上那一栏比较提升来分。拾取绑定（任何品质）：给能用的人里提升最大的；提升都 ≤ 0 就给提升最大的人当备用；提升（取 2 位小数）和最大提升相差在它的 10 % 以内的人都算平局（三人以上也是一组），给这一栏现在分数低的，再平按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank；没人能用的装备（双手武器和其他装备一样）给空格最多的人拿去卖（`for_sale`），非装备也给空格最多的人；判断要的数据读不到才给 Owentank 并报告（`unsure`）；坦克不装备双手武器。不加"主护甲类型优先"。**蓝色及以上的拾取绑定、品质或绑定读不到的物品，铁律改之前只演练，写"待人工分配"**。
8. **调用量**：估计每天约 6,650 次（约 0.08 次/秒），是采集器今天约 13 次/秒的 0.6 % 左右（含分步陪走：每步主力和被陪的人各一条 move_to）；每人每个 tick 最多一个动作（加上紧跟着它的读取）。
9. **开关默认全关**：`lootplus/config.json` 的 `mode` 默认 `off`；拾取、装备两个部分可以单独"演练"或"开"，**蓝色及以上拾取绑定的分配写死最高演练**（11.4 铁律，配置写 live 也一样，日志写原因）；清理部分已删除。
10. **分阶段**：0 采集器准备 → 1 任务物品 + 汇总（演练满 50 场战斗或 3 小时，再按请求，再自动）→ ~~2 包裹清理~~（已删除，msg_6391c15f140f）→ 3 副本装备分配（先在副本里演练对比；蓝色拾取绑定开 live 要等铁律改过）。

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

- 代码：`lootplus/`：`README.md`、`config.py`（配置和每次 tick 重读）、`plan.py`（纯函数：尸体筛选、谁先捡、谁还要捡）、`bags.py`（纯函数：空格计算、值得第二个人捡的类别 `kept_kind`；原来的删除计划、允许 / 禁止名单、售价分档已删除）、`gear.py`（纯函数：能不能用、打分、分给谁）、`items.py`（物品属性缓存）、`runner.py`（`Looter`：`tick(now)`、`start_run(reason, **limits) -> {"accepted", "why", "run"}`、`run_done(run)`（还在捡是 None，结束了是 `{"how", "summary"}`）、`stop(why, halt=False)`、`hold(by, s)`、`release(by)`、`state()`）、`http.py`（`/api/loot*` 的处理函数）、`tests/`。
- 宿主：`longmove/__main__.py` 在建好 `Walker` 后建 `Looter(live, walker, cfg_path)`；主循环在同一个 `with lock` 里先 `walker.tick()` 再 `looter.tick()`，两个各自 try/except；退出时（`main` 的 `finally` 调 `shutdown`）先 `looter.stop("exit", halt=True)`，再 `stop_or_abort(walker, …)`，最后 `walker.flush_danger()` / `walker.flush_notify()`（Supervisor msg_50a4f69a2f1f：服务退出按 B 类；放在 flush 之后进程可能已经被杀）。loot+ 这一步每人只发一次 `Live.call_now_once`（不重发、不开新会话），一共 1 秒，位置和模块 2 的状态用上一个 tick 的 view（msg_da4ee6e50882），所以主力的停下最多推迟约 1 秒；它是尽力而为：控制台写 stop 文件后约 3 秒就杀进程（`heal-guard-app/main.js` 的 before-quit）。**控制台退出、一键停止全部、结束全部**时，控制台先发 `POST /api/longmove/stop {"exit": true}`，walker 下一个 tick 先 `looter.stop("exit", halt=True)`、再停自己，顺序和 `shutdown` 一样（12.6，Supervisor msg_bba252347100）。`longmove/http.py` 把 `/api/loot`、`/api/loot/run`、`/api/loot/hold`、`/api/loot/release` 转给 `lootplus/http.py`；处理函数只改 `Looter` 的状态、不调游戏，`wait_s` 的等待不占着锁；所有游戏调用都在 `looter.tick()` 里发。
- 读：采集器的快照记录（通过 `Live`，新加一个 `Live.record()` 取原始记录，不改 `compose`，免得动 longmove 的字段契约测试）、模块 2 的 travel / retreat / main（`Live.view()` 已有）、采集器新写的 `data/party_items.json`（第 4 节）、守护的动作日志 `logs/decide_<角色>.jsonl`（每 tick 从上次读到的字节位置往后读新行，记最近 5 秒的动作，3.4；不用 `data/decisions/<角色>.json`：它只有最新一轮、约 1 秒重写一次，tick 抖动时会漏掉守护发 follow 的那一轮）、交水的 `data/trade/<角色>.json`（`decide/trade.py`，谁在交水，3.3 / 5.2）、`collector/config.json` 的 `loot_window_s`（3.6，文件变了才重读）。这些都是本地文件，不是游戏调用；**loot+ 自己不轮询游戏**。
- 调用：只有动作和"跟着动作的读取"：`move_to`、`loot`、`loot_assign`（**从不 `destroy_item`**：`NeverDestroy` 拒绝它，见开头）；新物品的 `item_info`；master 分配前过期的 `equipment`；拾取方式不明时的 `party`；开关打开时的 `set_loot_method`、`loot_roll`。**不调 `events`，不调 `look`**。怎么发：
  - **不在调用里等**（照 `longmove/engine.py` 的 `_held`）：给 M 发任何调用之前，`Live.pace_wait(M) > 0`（采集器在退避、离 M 上一次调用不到 pace_s）就不发，留到下一个 tick 按新的记录重新判断；**不用 `call_patient`**（服务器回"忙"也不在 tick 里重发，下一个 tick 重新判断）。
  - **普通调用走 `Live.call_once(m, tool, **args)`**（新加，`longmove/live.py`）：
    - 不等间隔：拿 M 的锁不等（`acquire(blocking=False)`，拿不到就当"推迟"）；锁里 `pace_wait(M) > 0` 就抛 `live.Deferred`（带 `wait_s`，不是 `GameError` 的子类），不 sleep、不发、不记 `sent_t`；
    - 能发：记 `sent_t[M]`（下一个调用照旧从它算间隔），发一次；回答丢了（`McpError` / `OSError` / `ValueError` / `HTTPException`）**不重发**，丢掉这个会话，抛 `GameError`（带 `lost: True`：服务器可能已经执行了，也可能没有）；回"忙"或错误回答照旧抛 `GameError`，不重发；
    - loot+ 收到 `Deferred`：这个调用留到下一个 tick；收到 `lost`：算这次失败，下一个 tick 按新记录重新判断（例如 move_to 丢了：下一个 tick 看人有没有在走，再决定补发还是放弃），**从不按旧 view 再发一次**。
    - 不能用 `Live.call`：它对 `RETRY_TOOLS`（含 move_to、look、status）在回答丢了以后重发一次，重发前的 `_pace` 在退避中会在锁里睡约 pace_s，再按 tick 开始时的 view 发出去（复审第 1 条）。
  - **一个 tick 的时间预算**：每个调用之前看这个 tick 开始以来过了多久，超过 `tick_budget_s` 1.5 秒就把剩下的全留到下一个 tick（下一个 tick 先用新记录重新查 3.3 / 3.4）。预算管不到正在进行的那一次调用，所以**一个 tick 最长是 1.5 秒加一次调用**（`call_once` 不重发，一次最长约 5 秒客户端超时）。分步陪走时主力和被陪的人的那一对 move_to 算一组（3.7），组里第一个调用之前查预算，之后紧接着发（原来 destroy 和它的核对那一组随清理删除）。
  - ~~退避中不清理~~（已删除：没有清理了）。
  - **停人（3.3 B 类）走 `Live.call_now`**，不受退避的 pace 限制。
  - 每人每个 tick 最多一个动作（move_to / loot / loot_assign / set_loot_method / loot_roll），加上紧跟着它的读取。
- 日志：`logs/lootplus.jsonl`，经 `collector/logfile.append` 写（按天 / 20 MB 归档，wow-guard-logs-rotation）。
- 控制台：不加新按钮（longmove 已经是子进程）；`main.js` 的 EXTRA_LOGS 加 lootplus 的几种行，`renderer.js` 的 `format` 加 lootplus 分支，`test/check.js` 把 `lootplus.jsonl` 加进真实日志的检查（7.2）。

## 3. 什么时候捡、什么时候停、怎么给舵手让位

### 3.1 三种开始方式

1. **按请求**：`POST /api/loot/run {"wait_s": 0-120, "why": "...", "by": "..."}`。舵手（或大副、Supervisor）打完怪调一次，"帮我捡"。只要 `mode` 和 `parts.loot` 实际是 `live`、没有自动变 off，`auto` 关着也能用。**第一阶段的实地试验就用这个**。
   - 开始条件：3.2 的第 2、3、4、5、7 条；第 8 条在写了尸体请求、等到尸体数据之后再判断（3.6），没有尸体就以"没有尸体"结束这一轮。退避不挡（照退避节奏走，2.2）。
   - **这次请求清掉 Y2–Y4 的让位**（舵手自己叫 loot+ 捡；之后新出现的迹象照样让位）。**不清别人的 Y1**：有 hold 时拒绝，回 hold 的 by / until；请求的 `by` 和 hold 的 `by` 相同时，同时解除这个 hold。
   - 回复 `{"accepted", "why", "run"}`；拒绝原因：`off`（mode 或 parts.loot 不是 live）、`auto_off`、`held`、`fighting` / `retreat` / `travel`（3.2 第 3、4 条）、`longmove`（长途移动在走）、`main`（3.2 第 7 条：主力死了、在飞行 / 交通工具上、不在第一二阶段的地图）、`running`（已经在一轮里）、`stale`（记录或模块 2 的输出不新鲜）。
   - `wait_s` 大于 0 就等这一轮结束再回（和 longmove start 的 `wait_s` 一样，省轮询），**回复里带这一轮的汇总文本**（7.1 那一行，舵手直接读任务进度，例如 `Owenheal Murloc Head（Q559 4→5/10）`）。
2. **长途移动的拾取步骤**（`longmove_delegate: true` 且 loot+ 的拾取部分实际是 `live`）：`Walker._loot_begin` 不再自己 look，改为 `r = looter.start_run("longmove", loot_yd=30, enemy_yd=20 或撤退后 40, max_s=loot_max_s)`：
   - **开始条件：只看 3.2 的第 1、2、6、7 条，calm、撤退和 travel 以 walker 的判断为准**。walker 是在它自己的 `calm_s` 3 秒（`longmove/config.py`）和战后休息之后才调 `_loot_begin` 的，所以方式 2 **按 walker 的 3 秒，不再等 loot+ 的 5 秒**（3.2 第 3 条不查）；第 4 条（撤退、travel）由 walker 的暂停原因管（`_pause_reason`：大撤退、travel released / fight、有人被打都会让 walker 暂停），不查；第 5 条（没有长途移动）在方式 2 下本来就不成立，不查。第 1 条换成"`mode` 和 `parts.loot` 实际是 live、`longmove_delegate` 为 true、没有自动变 off"（不要求 `auto`），不满足回 `off`；第 2 条不满足回 `stale`；第 6 条：hold 回 `held`、让位中回 `yielding`、退避中回 `backoff`；第 7 条不满足回 `main`。3.3 A 类在调用时已经成立（有人在打、大撤退、travel 是 hold / released / fight / error）回 `fighting` / `retreat` / `travel`。第 8 条（有没有尸体）接受以后才判断：没有可捡的尸体，这一轮马上以 `done`（"没有尸体"）结束，walker 下一个 tick 看到就继续走。
   - **不接受**（`r["accepted"]` 为 false，`why` 是上面的 `off`（含自动变 off）/ `stale` / `held` / `yielding`（让位中）/ `backoff`（退避中）/ `main` / `fighting` / `retreat` / `travel`，或 `running`（已经在一轮里）之一）：walker **照旧自己捡**；walker 的 `loot_scan` 日志行带 `lootplus_refused: <原因>`。每种拒绝一条测试。Supervisor msg_32f5906e5ee8 B（msg_499b7a04d9e2 定的：是）之后，这时 walker 自己捡也按 loot+ 的第一拾取人规则挑人（`longmove/engine.py` `loot_pick`：free for all 下 loot_owner 不算归属；15 码内、不用陪走的人里可用空格最多，主力 = 空格 − 4；没有才选最近的；一次扫描里已经派给某人的尸体每具按 `min_free` 格从他的空格里扣掉，每具开始走之前再按扫描时的读数减去这一段拾取已经拿到的物品看一次，不够就换人或跳过，审查 review-small5-small6-followup-20261210 低 2），walker 原来的安全规则（距离、活着的敌人、精英加倍、吃喝、包满跳过、不删东西）不变，`loot` 行带 `why`、尸体 `level` 和物品 `quality`；没交给 loot+（开关关着、loot+ 没开）时和以前一模一样。
   - **接受**：walker 进入等待（wait key `loot`，"loot+ 拾取中"），每个 tick 看 `looter.run_done(run)`；这一轮结束（包括 loot+ 因为变 off 或出错结束这一轮，`how` 是 `off` / `error`），或者 walker 自己计时等满 `loot_max_s` + 5 秒（loot+ 卡住也能出来），就照常休息 / 停下 / 继续走。walker 结束等待时 loot+ 这一轮按 3.3 A 类结束（不发调用）。
   - **walker 等 loot+ 时的暂停、停止和 abort**：walker 自己的暂停分支照旧每个 tick 先跑（`engine.py:1105-1130`）。判成 fight / retreat / transport 时，walker 结束等待并调 `looter.stop("longmove pause: <原因>")`，loot+ 按 3.3 A 类结束（零调用）；walker 照旧在 travel 不是 released / fight、主力没被打时用 `call_now` 停主力（`_halt_main`，这是 walker 的调用，不算 loot+ 的），不停拾取人。walker 被停止 / abort（`stop`、`abort`、出错时的 `stop_or_abort`）时，先 `looter.stop("longmove stop")`，loot+ 按 A 类结束；walker 自己的停止照旧停主力。
   - 开关关着或 loot+ 不是 `live`：longmove 自己的拾取和现在一模一样（有测试逐个事件比对）。
3. **自动**（`auto: true`）：长途移动之外的每场战斗后，满足 3.2 的条件就开始。一场战斗一次；small-10 第 3 项的开关 `auto_retry_after_yield` 开着时，被 Y2 / Y3 让位停下的自动轮在让位结束后再开，一场战斗最多 2 次（3.4）。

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

一场战斗只开一次自动轮（runner 的 `auto_seq`；任何一轮开始都算用掉）。被让位停下的那一轮要等下一场战斗、长途移动的交接或 `POST /api/loot/run` 才会再捡；small-10 第 3 项 `auto_retry_after_yield` 开着时例外：被 Y2 / Y3 停下的自动轮在让位结束后 `corpse_s` 秒内再开，上面 8 条照样都要满足，一场战斗最多重试 2 次（3.4）。

### 3.3 停止条件（每个 tick 检查，A 类先查）

**A 类：立刻停，一个调用都不发**（正在走的人交给守护、模块 2、舵手或 longmove）

- 有人进战斗 / 被打 / 有怪以队员为目标；大撤退开始；travel 变成 hold / released / fight / error。
- 让位迹象（3.4 Y2–Y4）或 hold（Y1）。
- 长途移动开始：`Walker.start` 先调 `looter.stop("longmove start")`，**不停人**，交给 longmove；方式 2 下 walker 自己结束了等待。
- 方式 2 下 walker 暂停（fight / retreat / transport）、停止或 abort：walker 调 `looter.stop("longmove pause: …" / "longmove stop")`（3.1 第 2 条）；walker 自己的停主力照旧，不算 loot+ 的调用。
- 被 loot+ 移动的队员死亡、读不到 3 秒、换了地图（停他的队列；整轮读不到就停这一轮）。
- 记录 5 秒不新鲜。

**B 类：停，并把 loot+ 正在派去走的人停在原地**

- 一轮超过 `run_max_s` 60 秒（方式 2 用 longmove 的 `loot_max_s` 30 秒）。
- 开关关掉：`mode` 或 `parts.loot` 改得低于 `live`；连续出错 3 次自动变 off（3.5）。
- 服务退出（stop 文件、控制台退出；控制台退出 / 一键停止全部 / 结束全部时由 walker 先停 loot+ 的人，见 12.6）。

停人**只停非主力**、**只停 loot+ 正在派去走**（已经发了 move_to、还没到、还没捡）的人，走 `Live.call_now(m, "move_to", 他自己的位置)`（位置取 `Live.view()`，拿不到就不发），不受退避的 pace 限制，也不看 1.5 秒预算。主力陪走到一半时不停主力（陪走的 move_to 每条最多 `escort_step_yd` 10 码，3.7，他最多再走完这一步）；被陪的人不是主力，照常停在原地。A 类和 B 类同时成立按 A 类（零调用）。

为什么战斗、撤退时不停人：战斗一开始，守护按同一份记录下命令（坦克守护靠 attack 让服务器带他过去，`decide/trees/tank.py`；move_to 会顶掉 attack，`rogue.py` 的说明）；大撤退时采集器的 `/api/party` 给 `pause_moves: true`（"the guards walk the party back now, agents should not move_to them"）。loot+ 这时发 move_to 自己的位置会把人钉住。longmove 在拾取中开打时的实际做法（`longmove/engine.py`）：walker 的暂停分支（第 1105–1130 行）判成 fight（travel 是 released / fight，或有人被打、travel 不是 hold、过了 `hold_grace_s`）时结束拾取（`_loot_end`，不带 halt，**不停拾取人**），并在 travel 不是 released / fight、主力没被打时用 `call_now` **停主力**（`_halt_main`）；travel 是 hold 时暂停分支不触发，由 `_loot_tick` 的 attacked 分支结束拾取，谁都不停；只有移动结束（`_loot_end(halt=True)`）时才停非主力的拾取人。loot+ 自己在战斗时连主力也不停（3.7 写了这样做的代价）。

### 3.4 给舵手让位（不读 `events`）

loot+ 每个 tick 记下三样东西：

- 给每个人发的**最后一条 move_to**：目标点 T、发出时刻、发出时他离 T 的距离。不用陪走的拾取人 T 是尸体的位置；分步陪走时主力和被陪的人的 T 都是这一步的分步点（最后一步是尸体，3.7）。每发一条新的 move_to，T 和 Y2 (b) / Y3 (b) 的计数都从这一条重新算。
- 每个守护**最近 5 秒的动作**：读 `logs/decide_<角色>.jsonl`（本地文件，不是游戏调用），每个 tick 从上次读到的字节位置往后读完整的新行（最后不完整的半行留到下一次），有 `action` 的行记 `(t, action.do)`，`hold` / `observe` / `summary` 行不记；文件比上次的位置短（按天 / 20 MB 归档换了文件）就从新文件开头读；服务启动时从文件末尾开始。服务器的 follow 一次管很多轮，只看"最后一个动作"会误判；只读 `data/decisions/<角色>.json`（只有最新一轮）会漏掉两次 tick 之间的轮次（复审第 15 条）。
- 每人每具尸体**看到过 can** 的基线：某个队员在一份自己 corpse_view 为 true 的记录里看到这具尸体的 can，就记下（尸体 id、队员、记录时间）；loot+ 让任何人对这具尸体调 loot 时，也记下时间。第一拾取人（5.2）和 Y4 都用它。

| 迹象 | 怎么看出来（都来自每秒的记录和文件） | 之后 |
|---|---|---|
| Y1 手动锁 | `POST /api/loot/hold {"by", "s" ≤ 900, "why"}`；`POST /api/loot/release {"by"}` 提前结束 | 到期前不发任何调用；`GET /api/loot` 和控制台显示谁锁的、到什么时候 |
| Y2 主力被别人走动 | (a) 模块 2 travel 是 `travelling`（主力脱战时 ≥ 3 码/秒，`common/travel.py` 的说明：脱战时主力的走动来自外面的 move_to），而 loot+ 和 longmove 最近 5 秒都没给主力发过移动；(b) loot+ 正在带主力陪走，**按 loot+ 发给主力的这一条 move_to 的目标点 T（这一步的分步点）判断**，不按尸体：从这条 move_to 之后的第二份记录起，连续两份记录里主力离 T 越来越远（比上一份远 ≥ 2 码）；或者停在目标外：预计走到的时间（发出时离 T 的距离 ÷ 7 码/秒 + 1 秒）已经过了、两份之间移动 < 0.5 码、离 T > `reach_yd` 4 码；而 loot+ 没让他停。主力先到分步点、站着等被陪的人时离 T ≤ 2 码（3.7），不算 | 让位，主力停下 8 秒后才算结束 |
| Y3 其他人被别人移动 | (a) Owentank、Owenlight、Owenblade 的守护脱战时从不移动：脱战时 3 秒内移动 ≥ 3 码，loot+ / longmove 最近 5 秒没给他发过移动，且他的守护最近 5 秒的动作历史里没有 move / follow（例如水下上浮）。Owenheal / Owenfrost 跟随主力，只有主力站着、他离主力 ≥ 8 码、守护最近 5 秒没有 follow / move 时才算；(b) loot+ 正在派他走：和 Y2 (b) 一样**按 loot+ 发给他的这一条 move_to 的目标点 T** 判断偏离（不陪走时 T 是尸体；被陪走时 T 是这一步的分步点，最后一步是尸体），且他的守护最近 5 秒没有 move / follow | 让位 `yield_s` 30 秒（从最后一次迹象算） |
| Y4 别人手动捡了 | loot+ 计划给 M 捡的尸体：**M 之前在自己 corpse_view 为 true 的记录里看到过它的 can**（上面的基线），从那以后 loot+ 没让任何人对它调 loot，而 M 现在一份 corpse_view 为 true 的记录里看到了这具尸体、他看到的没有 can 或 looted 为 true。**M 从没看到过这具尸体的 can 不算**；M 这一轮没有 corpse_view（交替轮、窗口过期、读不到）或者没看到这具尸体（视线挡住）也不算 | 停这一轮（A 类），`hand_yield_s` 120 秒内不开自动轮 |

- 让位期间**什么都不发**，包括排着队的 `item_info`、任务日志和背包的读取。
- `POST /api/loot/run` 清掉 Y2–Y4 的让位，不清别人的 Y1（3.1）。
- 简报里要加一句（给舵手 / 大副，通过 Supervisor，到 1b 阶段由 Supervisor 改）："打完怪调 `POST /api/loot/run` 让 loot+ 捡；要自己捡或要移动角色，先 `POST /api/loot/hold`"。
- 这些都不需要 events：记录每秒有每个人的位置、尸体的 can / looted 和每人的 corpse_view，模块 2 已经判断"主力在被外面走动"。
- 这些迹象只用于 loot+ 自己让位，守护的行为不变（守护照旧补位）。
- **small-10 的两个开关**（Supervisor msg_c784e1577409 / msg_05e9d91e37fd，`lootplus/config.json` 的布尔键，默认都关；关着时上表照旧）。起因：2026-12-10 22:42:17 自动轮 #1 派 Owenblade 去 6.5 码外的尸体，大副每 2 秒一条 move_to 把他带走，4 秒后 Y3 (b)"偏离 loot+ 的目标点（停在目标外）"，这一轮没捡到东西，`yield_s` 当时是 5。
  - `y3_end_still`：Y3 在被移动的人**站住 3 秒**后结束（像 Y2 的"主力停下 8 秒"）：这份记录里有他，往前到一份至少 3 秒前的记录，他每份记录的位置离现在都 < 1 码。**3 秒从让位开始的那份记录算起**，和 Y2 一样只算让位期间，让位之前站了多久不算（审查 review-small10-20261211 中 1，Supervisor msg_0a2247774d4f：Y3 (b)"停在目标外"触发时他往往已经站了好几秒，否则让位一份记录就结束，和 `auto_retry_after_yield` 一起开时 1 秒后又派同一个人）。这 3 秒要有读得到他的记录覆盖（低 3）：他读不到的记录（一份也算）和它之前的记录不算，从他回来的第一份记录起再算；他相邻两份记录隔了超过 2.5 秒（中间没看到记录）也从后一份起再算，只漏看一份（隔 2 秒）不算断。结束写一行 `yield`（`end: true`、`still_s: 3`）。`yield_s` 仍是上限（从最后一次迹象算）。
  - `y3_regroup`：一场战斗后脱战 **10 秒内**（runner 的脱战时刻 `calm_t`，这个服务见过这场战斗开始），Y3 (a) 的移动**结束在离主力 10 码内**算归队，不算迹象；结束在 10 码外，或结束在 loot+ 计划的尸体旁（`reach_yd` 内：正在跑的一轮计划了、没关闭的尸体，加上这份记录里下一次自动轮会计划的尸体）照旧让位。"结束"按记录算：他最新一份记录的位置；他还在走（最后两份记录相距 ≥ 1 码）又比 3 秒窗口开头离主力近了 ≥ 1 码时算还没走完，下一份记录再判断；站住后 3 秒窗口里还有这次移动，所以站住的地方一定会被判断。10 秒以后只算 10 秒那一刻以后的移动。
  - 两个开关都不改 Y3 (b)：loot+ 有命令在身（或 5 秒内给他发过调用）的人 Y3 (a) 从不判断，只看他偏离 loot+ 的目标点没有。22:42 的 #1 是 Y3 (b)，开了 `y3_regroup` 也照样让位；开了 `y3_end_still` 让位早一点结束，但一场战斗只开一次自动轮（3.2），这一轮已经用掉了（开了下面的 `auto_retry_after_yield` 就在让位结束时再开）。
- **small-10 第 3 项 `auto_retry_after_yield`**（Supervisor msg_0cf42666e8ec，方案 A；`lootplus/config.json` 的布尔键，默认关；关着时一场战斗只开一次自动轮，和以前完全一样）。起因同上：22:42 的 #1 让位以后这场战斗再没有自动轮。
  - 一场战斗的自动轮（或者它的重试）因为 **Y2 或 Y3**（(a)、(b) 都算）让位停下，**让位结束以后 `corpse_s` 秒内**（Y3：`yield_s` 到了，或开了 `y3_end_still` 时他从让位开始站住 3 秒；Y2：主力站住 8 秒；结束的时刻是第一个没有让位的 tick），这一轮计划了、还没捡完的尸体（派了人、第一拾取人没捡、没关闭）还有一具是自动轮现在会计划的（3.2 第 8 条、3.6、3.7 同一个判法），就再开一次自动轮。3.2 的其他条件照样都要满足；`corpse_s` 里一直不满足就不再重试。**一场战斗最多重试 2 次**，第 2 次重试再让位就不开了。
  - 日志：`start` 行 `why: auto_retry`、`retry: {"n": 第几次, "max": 2, "after_run": 跟在哪一轮后面, "after_yield": "Y2" / "Y3"}`；`summary` 行带同样的 `retry`，汇总句"拾取 #2（自动重试 1/2，#1 让位 Y3 之后，1 具，3.0 秒）：…"。
  - **Y4 之后不重试**：Y4 说明舵手在手动捡这场战斗的尸体，`hand_yield_s` 120 秒里本来就不开自动轮；到期时早已过了 `corpse_s`（12 秒），也就不是"让位一结束接着捡"了，这场战斗交给舵手，剩下的等下一场战斗的自动轮或请求。同理，让位期间这一轮留下的尸体被人手动捡了（每份新记录按 Y4 的 `plan.hand_looted` 看一次），也不重试。
  - 也不重试：按请求的轮、长途移动交给 loot+ 的轮、演练、Y1 hold 结束的轮（hold 不是让位）、还没计划就让位的轮（在等尸体数据）、`mode` 变 off 或自动变 off 时（这期间不看让位什么时候结束）。新的一场战斗开始以后开的是那场战斗自己的自动轮（和以前一样），重试次数从它重新算；请求或长途移动的交接开的轮拿走这次重试。
  - **hold 拿掉待开的重试**（审查 review-small10-20261211 低 4，Supervisor msg_0a2247774d4f）：让位期间或让位结束以后、重试开始之前下的 hold 不只是挡住开始（3.2 的开始条件），hold 到期以后这次重试也不再开：舵手下 hold 就是要自己捡或移动角色。开关开着、这次重试还可能开（让位还没结束，或结束不到 `corpse_s`）时，`hold` 行写 `retry_dropped`（`n`、`after_run`、`after_yield`）；开关关着时 `hold` 行和以前一样。
  - 开关在要开重试的那一刻读：让位时关着、让位结束后 `corpse_s` 内打开也会重试；让位结束的时刻不管开关都记下，打开得晚了不重试。

### 3.5 开关

- 文件 `lootplus/config.json`（单人写：Supervisor / 用户；控制台以后可以加一个选择框），**每个 tick 看文件有没有变，变了就重读**（像 `decide/settings.py`：读不了用上次的好值；不认识的值当 `off`）。
- 默认：

```json
{
  "mode": "off",
  "auto": false,
  "longmove_delegate": false,
  "parts": {"loot": "live", "gear": "dryrun"},
  "set_loot_method": false,
  "roll_answer": false
}
```

- 某个部分实际的级别 = `mode` 和这个部分里更低的那个（off < dryrun < live），再加两条硬上限：
  - **11.4 铁律上限**（铁律 `wow:rule:irreversible-ops-human-approval:v1` 改之前写死在代码里）：把**蓝色及以上的拾取绑定**物品分配给某人（`loot_assign` / `loot_roll`，`parts.gear`）最高 `dryrun`；**品质或绑定读不到的物品按蓝色拾取绑定算**。配置写 `live` 也一样，`config` 行和每一条受影响的行写 `capped: "铁律 irreversible-ops-human-approval 未改：只演练"`（原来还有 `destroy_item`（`parts.clear`）一项，随清理删除；旧配置的 `parts.clear` 只写一条配置问题）。绿色及以下的分配、普通拾取不受影响（FFA 下第一拾取人 loot 时顺带拿到的东西是正常拾取，铁律把"战后拾取"列为普通操作，5.2）。去掉上限是单独一次改动、单独审查（11.4）。
  - **自动变 off**：tick 连续出错 3 次，loot+ 在内存里把自己降成 off（不改配置文件），写 `auto_off` 行；变 off 之前按 3.3 B 类结束当前轮（停 loot+ 正在派去走的非主力，`call_now`；方式 2 下告诉 walker，`run_done` 的 `how` 是 `error`）。之后**只有服务重启，或配置里 `mode` 键本身的值改变**才恢复；改别的键（auto、parts……）重读配置也不恢复。
- `mode` 是 `off` 时：除了启动时一行 `config` 日志，什么都不做、不调用。`dryrun`：照样计划、写"会做什么"的日志行（带 `dry_run: true`），**一次游戏调用都没有**。
- 谁能打开：按 wow-guard-switches-off-until-user，开关由用户（经 Supervisor）决定；默认关，测试和实地试验通过后才开。
- 必须有的测试：`off` 时 longmove 的拾取和现在一模一样、loot+ 零调用；`dryrun` 零调用；一轮进行中改成 `off`，下一个 tick 就停（B 类）；`parts.gear` 配置 `live` 时蓝色拾取绑定的分配仍是 `dryrun`、原因在日志里，绿色分配和普通拾取照常；旧配置的 `parts.clear` 不改变任何事；任何模式下零 `destroy_item`；连续出错 3 次变 off，改别的键不恢复，改 `mode` 或重启才恢复。

### 3.6 尸体从哪来

> 第 0 阶段实现后的记录契约见 12.5（交替规则、死 NPC、`corpse_view` / `look_full` 在每份记录里、请求上限），和本节不一致时以 12.5 为准。

**主要来源：记录里的 `corpses`（采集器改动，第 0 阶段）**

- **窗口什么时候开**（采集器配置 `loot_window_s`，默认 0 = 关；loot+ 至少是 dryrun 时设 90）：记录里最后一次战斗迹象（有人 combat / attacked）之后 `loot_window_s` 秒内，或者 loot+ 请求了（见下）；**并且全队脱战**：采集器自己的 `self.fighting` 为空（在打、被打、读不到的人都算在打；不用 `self.combat`，它不算读不到的人）。任何人进战斗 / 被打 / 读不到，**下一轮 look 立刻恢复 `alive: true`**。
- **窗口里怎么 look**：每轮 look（`collector/runner.py` 的 `LOOK_ARGS`）去掉 `alive: true`，其他参数（kinds、reaction、limit 40）不变，尸体跟着原来那次 look 一起回来，**不多一次调用**。交替按每个队员算：窗口里某个队员的 look 满 40 个（`count_full` 照记），他下一轮带 `alive: true`，之后他的 look 一轮去掉、一轮带上，交替到这个窗口结束；新窗口开始时重置。
- **记录**：`record.py` 的 `is_mob` 已经把 `alive: false` 排除在 mobs 外（守护看不到尸体，行为不变）。新加：
  - `members[m].corpse_view`：这一轮 m 的 look 去掉了 alive 并且成功回来就是 true，否则 false（旧版本采集器没有这个键）。
  - `corpses`：`[{id, entry, name, pos, map, level, rank, loot_owner, can: [看到 can loot 的队员], looted: [看到 looted:true 的队员], seen_by: [队员]}]`，**只从 corpse_view 为 true 的 look 算**，`entry` 用 `collector/sightings.entry_of`。
  - `party_sightings`（`record.py`）跳过 `alive: false` 的 player：窗口开着时，死去的队员会出现在别人的 look 里，跳过后 seen_by / cast_seen 和现在一样（第 0 阶段实现如果选择不跳过，必须在 record.py 的说明里写明差别）。
  - 死掉的敌对 NPC（kind `npc`，2026-12-08 起敌对 NPC 也算 mobs）进不进 `corpses`：由第 0 阶段实现决定，写进 record.py 的说明，并补进本节。
- **按请求打开窗口**：`data/lootplus/corpse_request.json`（单写者 loot+，tmp + rename）：`{"until": epoch 秒, "why": "...", "run": 轮号}`。采集器每轮读一次（本地文件，不是游戏调用）：`until` 在未来、`loot_window_s` > 0、全队脱战时，这一轮等同窗口打开（上面的交替规则照用）；`until` 最多算到文件修改时间 + 120 秒。文件没有、读不了、格式不对都当没有请求。loot+ 在实际级别是 live 的每一轮开始时写（`until` = 现在 + 这一轮的最长时间，最多 120 秒），这一轮结束时写 `until` = 现在。窗口外开始的一轮（例如舵手在战斗结束 90 秒后调 run）：先写文件，等记录里出现 corpse_view 为 true 的记录（一两轮）再计划；`corpse_wait_s` 5 秒还没有，就结束这一轮，汇总写"采集器没有给尸体数据"。
- **"这一轮没看"不等于"没有了"**：某个队员这一轮 corpse_view 为 false（交替轮、窗口过期、他读不到）时，他那部分计划冻结：不派新的、不判断 Y4、不算"尸体不见了"，等他下一份 corpse_view 为 true 的记录。视线挡住看不到某具尸体，也只算"没看到"。尸体不见了 = 连续 3 份**计数的**记录里，所有 corpse_view 为 true、离这具尸体 ≤ `loot_yd` 的队员都没看到它。一份记录只有在**至少有一个**离这具尸体 ≤ `loot_yd`、corpse_view 为 true 的队员时才计数；没有这样的队员的记录（交替撞在一起、人都走远了）不计数，也不把计数清零；计数的记录里有人看到它就清零（7.4）。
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
- 走法（不用陪走的拾取人）：直接 move_to 尸体的位置（怪站过的点，是真实点位）；每 `resend_s` 3 秒补发一次（每次都先过 2.2 的 pace 和预算检查）；`corpse_s` 12 秒内走不到拾取距离（`reach_yd` 4 码）就放弃这具（记剩余距离）。
- Owenheal / Owenfrost 的守护脱战时会把他们拉回主力 5 码内（`shared.b_follow`）。沿用 longmove 实地验证过的做法：尸体离主力 > `escort_yd` 4 码时，主力陪着一起走过去（两人在一起，他们的守护就不拉了）；≤ 4 码时他们自己去。主力在交水时不陪走（这时 Owenheal / Owenfrost 离主力 > 4 码的尸体跳过）。
- **分步陪走**（Supervisor msg_14ef9eec177f 第 2 点、msg_d9cb4599082c）：主力每条 move_to 最多 `escort_step_yd` 10 码，**被陪的人（Owenheal / Owenfrost）走和主力同样的分步点、和主力同步**，到最后一步才都走到尸体：
  1. **分步点** P_k：从主力现在的位置沿直线朝尸体取 10 码处的点，z 按两端插值；尸体离主力 ≤ 10 码时 P_k 就是尸体的位置（最后一步）。步数约等于 ⌈主力离尸体的距离 ÷ 10 码⌉。
  2. **同一个点**：两人这一步的目标都是 P_k（就用同一个点，不另算旁边的点：旁边的点不一定走得到）。"到点" = 离 P_k ≤ 2 码。
  3. **一起发**：同一个 tick，先发主力、紧接着发被陪的人。两人的 `pace_wait` 都是 0 才发，有一个 > 0 就两条都留到下一个 tick；1.5 秒预算在第一条之前查，两条算一组（2.2）。主力那条被 `Deferred` 或失败（含回答丢了）就不发被陪的人那条，下一个 tick 按新记录重新判断；主力那条发出去了、被陪的人那条被 `Deferred` 或失败，下一个 tick 只给被陪的人补发同一个 P_k。
  4. **谁先到谁等**：一份记录里两人都到点了，这个 tick 才从主力现在的位置算下一步 P_{k+1}，再一起发；先到的人站在点上等，loot+ 不给他发任何东西。发出 `resend_s` 3 秒后还有人没到点：只给没到的人补发同一个 P_k（不取下一步）。
  5. **最后一步**：两人都 move_to 尸体；被陪的人离尸体 ≤ `reach_yd` 4 码就 loot（不用等主力到）。
  6. 开始陪走时被陪的人离主力 > 10 码（守护的 `FOLLOW_RESEND_YD`）：先不发，等他的守护把他带回主力附近（算在 `corpse_s` 里）。
  7. 整具尸体从第一步发出算 `corpse_s` 12 秒，到时被陪的人还没到拾取距离就放弃这具（两人都不停，之后守护照常 follow）。退避中每人每步至少隔 pace_s 3 秒，30 码要 3 步约 9 秒，加上 loot 前的间隔接近 12 秒，退避中远的陪走可能超时放弃，接受（退避中不开自动轮，只有按请求的会碰上）。
  - **为什么守护的 follow 不会被触发**：`b_follow` 在 follow 记忆还开着时，离主力 ≤ 5 码（`FOLLOW_MAX_YD`）不动；> 5 码但 ≤ 10 码（`FOLLOW_RESEND_YD`）、他在走动或站着不到 3 秒（`REFOLLOW_S`）也不重发（`decide/trees/shared.py:53`、`:58`、`:1659`；loot+ 的 move_to 打断了服务器的 follow，守护的记忆只在它自己发 move 时清掉，`:1298`）。两人同时出发去同一个点、速度一样（约 7 码/秒），两人的距离一路只减不增（不超过出发时的距离，第 6 条保证 ≤ 10 码）；先到的人在点上等，后到的人约 1 秒内也到，到点后两人相距 ≤ 4 码。所以守护不会把人拉回主力，也不会和 loot+ 来回拉扯（复审第 5 条）。
- 已知副作用（和 longmove 一样）：主力陪走时，模块 2 会把主力的走动判成 `travelling`，这时有人被打会先进"赶路不还手"（hold）。3.3 规定战斗时 loot+ 一个调用都不发，不再停主力：主力会把这一步走完或被他自己守护的命令顶掉。按 `common/travel.py` 算：刚发出一步时被打，主力还要走约 1.4 秒（≤ 10 码），站住后 2 秒速度窗口（`TRAVEL_WINDOW_S`）约 1 秒才降到 1.5 码/秒以下（`:194-195` 在这之前一直刷新 `moving_t`），再站满 `TRAVEL_STOP_S` 3 秒才放开（`:232`），**最坏约 5 秒**；站在分步点上（等另一个人）时被打，`step_v` < 1.5，直接 fight（`:177`），0 秒。两人都到点就发下一步，主力在点上站的时间比以前（站到 3 秒补发）短，所以落在 0 秒这一头的次数会少一些。Supervisor 接受约 5 秒（msg_d9cb4599082c），不接受一条 move_to 走完 30 码（msg_14ef9eec177f 第 2 点说的"约 7 秒"，按同样的算法约 8 秒）。分步的点是直线上取的，不一定是走过的真实点位：服务器走不到时按 partial 走近（1b 的试验看这种情况多不多，8.1）。演练和 1b 时统计（11.1 第 9 条：汇总和 stats 行记"陪走中有人被打"的次数和延迟，`escort_hit`）；每一步写一行 `{"loot": "escort"}`（7.1）。

### 3.8 拾取方式（FFA / master / group）

> 1a 演练后改了（12.6，Supervisor msg_bba252347100）：拾取方式取 `lootplus/config.json` 的 `loot_method`（按主力所在地图），live 时用 loot 回复核对；**loot_owner 不再用来推断拾取方式**。下面第一条和 12.6 不一致时以 12.6 为准。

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
| 空格数 | 记录 `bags {free, total, level, age_s}`，每人每 300 秒 | — | 直接用，减去 loot+ 之后自己新增的格子（5.3） | 0 |
| 背包物品（id、数量、品质、容器、格子、suffix）、装着的包的大小 | 采集器每 300 秒读的 `inventory` 回复里有，但只留了空格数和水 | 物品清单 | 采集器把同一次回复多留一点，写进新文件 `data/party_items.json`（loot+ 用它看手上有没有一叠没满的同种物品，5.3）；原来删东西之前的现读随清理删除（msg_6391c15f140f） | 0 |
| 任务收集目标 `{quest, title, item, name, have, need, done, status}` | 没有 | 全部 | 采集器每人每 `quests_s` 600 秒读一次 `quest_log`（读数键 `qlog`，不和现有的 `quest`——只看 NPC 的 look——混；同时到期的轮流，一轮最多一个人；规则见下），写进 `party_items.json`（5.2 的"需要"、`kept_kind` 的 N8）；原来删东西之前的现读随清理删除（msg_6391c15f140f） | 720 |
| 身上装备 | 没有（orca `eq.json` 是 12-05 的） | 全部 | 采集器每人每 `equip_s` 1800 秒读一次 `equipment`（读数键 `equip`，轮流）；master 分配时某个候选人的装备超过 10 分钟，loot+ 现读一次（第三阶段） | 240（+约 10） |
| 武器技能 | 没有（gear_optimizer 每次现读） | `skills` 里武器技能 value > 0 | 采集器每人每 `skills_s` 21600 秒（6 小时）读一次（读数键 `skills`，轮流） | 20 |
| 物品属性（class、subclass、slot、品质、bind、属性、护甲、dps、需要等级、stackable、售价） | orca `item_info_cache.json`：1,142 条、230 种物品，键是"别名:id" | 新见到的物品 | 本地缓存 `data/lootplus/items.json`（按 id，只存基础字段）；启动时从 orca 缓存导入一次；没见过的 id 由 loot+ 调一次 `item_info`，永久保存。`usable_by_you` 不用（工具说明写它会查熟练度，gear_optimizer 的注释说不查，没验证过；能不能用由 5.5 自己判断）。注意 `class` 是字符串，`subclass_id` / `quality_id` 是整数 | 约 60 |
| 等级 | 记录 `level` | — | 直接用 | 0 |
| 拾取方式 | 没有 | — | 3.8 推断，必要时 `party` 一次 | 约 5 |
| 包的大小（背包里没装上的空包） | `item_info` 没有包的格数 | 格数 | ~~`lootplus/bag_sizes.json`~~ 随清理删除（msg_6391c15f140f；它只用来判断空包能不能删）。装着的包的格数：inventory 的 `containers` 形状没验证（第 0 阶段确认，8.1），不对就用 equipment 回复里的 `bags` | 0 |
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
  每具尸体: 第一拾取人 = first_looter(尸体)            # 5.2，只从看到 can 的人里选（有 loot_owner 时就是他）
            之后的人   = 看到 can、需要自己那份的队员     # 5.2，在第一个人捡完之后，只看 corpse_view 为 true 的记录
  正在交水的人不派；每个队员一个队列；不同队员同时干；同一具尸体的"之后的人"等第一个人捡完
每个 tick（runner.py Looter.tick）:
  先查 3.3（A 类零调用、B 类停人）和 3.4（让位零调用）
  每个队员最多一个动作（加上紧跟着它的读取），发之前:
    pace_wait(他) > 0 或 call_once 抛 Deferred → 留到下一个 tick；这个 tick 已过 tick_budget_s 1.5 秒 → 剩下的都留到下一个 tick
    他这一轮 corpse_view 为 false → 他的计划冻结
    在喝水 / 吃东西 / 读条 / 死了 / 太远 / 在交水 → 等（喝水最多 drink_wait_s 20 秒）或跳过
    空格不够 → 不派他：第一拾取人换有空格的人，没人就放弃这具；自己那份跳过；五个人都不够 → need_vendor（5.3）
    走过去（Owenheal / Owenfrost 离主力 > 4 码时分步陪走：主力和他走同样的分步点、同一个 tick 发，3.7）→ 到 4 码内 loot
    loot 回复 → 记下 items、gold；remaining 里 bags_full → 5.3；
                 unique → 记下；master_loot → 5.5；rolling → 5.6
  队列都空了，或者停了 → 一行汇总；corpse_request 的 until 写成现在
```

### 5.2 任务物品

> 1a 演练后改了（12.6）：FFA 下第一拾取人不看 loot_owner；每条规则都先在空格够的人里选，空格不够的人不选（5.3）。和 12.6 不一致时以 12.6 为准。loot 回答"没东西可拾"只对回答的人结束这具尸体（见下面"之后的人"那条，审查 review-lootplus-1b-postapproval 第 1 条）。

- 某人的"需要" = 他任务日志里 `done: false` 的收集目标 `{物品 id: (任务, have, need)}`（来自 `party_items.json`，600 秒内的；超过 20 分钟没更新就当"不知道"，只按 can 判断）。
- **第一拾取人**（拿走钱和公共物品的人）。没有 loot_owner 时**只从看到 can 的人里选**：这具尸体在他自己最近一份 corpse_view 为 true 的记录里有 can（3.4 的基线）。看不到 can 的人在这具尸体上本来就没有能拿的东西（工具说明："can:['loot'] only while it holds money or an item you can take now"），选了他只会让 Y4 在第一个 tick 误判（复审第 3 条）。
  1. 尸体有 loot_owner（group / round robin / master）：就是他（master → 5.5），这一条不看 can。
  2. FFA：看到 can 的人里，某个人还没完成的收集物品，按已学到的掉落表（`data/lootplus/drops.json`：怪的 entry → 在 loot 回复里见过的物品 id，从每次 loot 回复学）会从这种怪掉，且这个物品不是"每人一份"的（同一具尸体上只出现过一份），就让他先捡；几个人都要时，have/need 最低的先（五个人要一起交，第 10 节问题 5）。
  3. 否则：看到 can 的人里，Owentank、Owenlight、Owenblade 里最近的、空格够、没在喝水、没在交水的（他们的守护脱战不动，不用陪走），然后才是 Owenheal / Owenfrost。看到 can 的人都不能捡：这具这一轮跳过（"没有能拾取的人"）。
  - **Supervisor msg_06691eefe720 之后（small-6，只改挑人，第 2 条不变、排在最前面）**：第 3 条改成：看到 can、空格够、没在喝水的人里，**离尸体 15 码以内（`plan.NEAR_YD`）、去这具尸体用不着陪走**（Owenheal / Owenfrost 只在尸体离主力 ≤ `escort_yd` 4 码时）的，**挑空格最多的**（rule `near_free`；空格并列时按原来的第 3 条：Owentank / Owenlight / Owenblade 先、再最近）；空格读不到的人排在所有读得到的人后面（和 5.3 "空格够的先、读不到的后"一样，这一档跨过第 2、3 条的几种挑法：15 码内不用陪走的人空格都读不到时，15 码外或要陪走、空格读得到的人按原来的第 3 条先选，`why`"选 Owenblade：15 码内不用陪走的人空格都读不到，选空格读得到的里最近的（26 码）"；审查 review-small5-small6-20261210 低 2）。15 码以内没有这样的人，才照原来的第 3 条挑（rule `nearest`，需要时陪走）。**主力保留 4 格**（`plan.MAIN_KEEP_FREE`；Supervisor msg_33068adefa11 之后）：这一轮的主力（现在是 Owentank）的**可用空格 = 空格 − 4**（`plan.usable_free`，最少 0），第 3 条的两种都用它：门槛（≥ `min_free`）和"空格最多"的排名（主力 6 格、Owenblade 5 格时选 Owenblade，主力可用 2）；可用空格不够时他不当第一拾取人，只有第 2 条（为任务物品）照旧按空格本身算，`why` 写明"（Owentank 空格 4，可用 0，任务物品不留 4 格）"（之后的人和 bags_full 改派里为他自己需要的任务物品派他的也按空格本身算，范围见 5.3）；看到 can 的只有他时这具放弃，原因"Owentank 空格 5，可用 1 < 2，主力不拾"，算包满（runner 看要不要提示卖店）。每个第一拾取人带一句**为什么选他**（`why`）：`选 Owenheal：空格 22 最多（15 码内）`、`选 Owenlight：任务物品 Q1387 3/15 最低`、`选 Owenblade：15 码内没有不用陪走的人能拾，选最近的（22 码）`、主力的空格读得到时，第 2 条以外的每个 `why` 后面都加他的空格和可用空格（`；Owentank 空格 6，可用 2`，不够时 `；Owentank 空格 5，可用 1 < 2，主力不拾`），他自己按空格最多被选时写 `选 Owentank：空格 10，可用 6 最多（15 码内）`，写在 `start` 行的 `tasks[].why` 和汇总里他那一段的后面。master / group / round robin（第 1 条）不变（尸体归谁就是谁，`why`"选 Owentank：尸体归他（master）"）。换第一拾取人（5.3 / 7.4）用同一套规则。
- **第一拾取人 loot 时拿到的一切都是正常拾取**：FFA 下他顺带拿到的蓝色拾取绑定也是（铁律把"战后拾取"列为普通操作），不算 11.4 的分配。
- **之后的人**：第一个人捡完之后，看每个队员**下一份 corpse_view 为 true 的记录**：还看到这具尸体 can、并且"需要"非空（或不知道）的人去捡：可能是他自己那份（Q290 的钥匙这种）或剩余物品，也可能什么都没有（不假定每人一份，见下面"单掉的任务物品"）。某个队员一直没有 corpse_view 为 true 的记录，他这部分就冻结到这一轮结束（3.6）。第一拾取人的 loot 回答"没东西可拾"（note 或错误文字里有 `nothing to loot` / `already looted` / `been looted`，回复里没有钱、物品、剩余）时也一样：按空回复办，算他捡完，不换第一拾取人，不算错误，之后的人照这一条去捡。1.12 的任务物品只给接了任务的人看，所以一个人的拾取窗口空了说明不了别人的：例如 FFA 下五人都看得到 can，第一拾取人 Owenlight 回"没东西可拾"，只有 Owenheal 接了要 Murloc Fin 的任务、之后也只有他还看得到 can，他照样去捡。之后的人回答"没东西可拾"，只结束他自己那份，别人照旧（审查 review-lootplus-1b-postapproval 第 1 条；代价：五人都空的尸体，比如 Cursed 那种，还看得到 can、"需要"非空或不知道的人会多一次 loot）。"需要"为空的人不去捡剩余物品（只拿自己那份），除非剩余物品属于 5.4 禁止名单里的类别（蓝色及以上的非拾取绑定、任务物品、布、宝石、药水、食物、绿色装备等），那就派空格最多的人去（空格并列按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank），免得丢掉。之后的人这份算不算"任务物品"（任务的 `quest`，只用来决定打不打断喝水）：只有掉落表里这个 entry 掉过他"需要"里的物品、或者第一拾取人的 remaining 里有他"需要"里的物品时才算；其余（只是看到 can、"需要"不知道）都不算。（原来这里是腾格子的 `purpose`，随清理删除。）
  - **Supervisor msg_adabd22f49ee 之后（small-6 (b)，和上面不一致时以这一条为准）**：只看到 can、"需要"非空或不知道**不再派**。还看到 can 的人里只派：① 掉落表记着这种怪**按人掉**（同一具尸体上两个人各拿到一个，`per_person: true`），掉的东西他"需要"而且 have < need；② 这种怪还在**学习期**：entry 读得到，掉落表里还没有它按人掉的东西，而且学习期派去的人连续试过的尸体还不到 3 具都没人拿到按人掉的东西（`drops.json` 里这个 entry 的 `"_learn": {"misses": n}`，每轮结束时记；有人拿到就回到 0；一轮里已经派过学习期之后的人的同种尸体也算进这 3 具，审查 review-small5-small6-20261210 低 4：一轮 5 具同种新怪最多派 3 具，第 4 具起"不派：学习期的 3 具这一轮已派满（……）"；学习期因为连续 3 具没人拾到而结束后，有人接了新的收集任务就重开，再试 3 具，Supervisor msg_32f5906e5ee8 A / msg_499b7a04d9e2：结束时记下全队没完成的收集目标"人:任务 id:物品 id"（`_learn` 的 `open`），之后出现不在里面的（新接的任务、任务的新物品、别人的任务他也接了）就是"新的"，**而且只算这种怪的掉落表里已经出现过的物品**（Supervisor msg_73237288b14f，审查 review-small5-small6-followup-20261210 低 4：掉落表里没有这件物品记录的怪不重开，别的怪掉过也不算），`_learn` 变成 `{"misses": 0, "reopened": [...]}`，当场写进 `drops.json`；没有记下集合的、已经学到按人掉的东西的不重开），他身上有没完成的收集目标（have < need）。其余都不派："需要"不知道、没有没完成的收集目标、按人掉的东西他都不需要、学习期已过、尸体没有 entry。派和不派的理由每具尸体写一行 `after`（7.1）。剩余物品属于禁止名单类别时派空格最多的人（上面那条）照旧，只是从"不派的人"里挑；主力按可用空格（空格 − 4）比（Supervisor msg_33068adefa11），派给主力的（他自己那份或剩余物品）`why` 后面加"；Owentank 空格 6，可用 2"；他自己那份按人掉的任务物品（①）按空格本身算（5.3），`why` 后面是"；Owentank 空格 4，可用 0，任务物品不留 4 格"。12-10 #13、#14 那种（每具多 3 次空 loot）：同一种怪第 4 具起不再出现；头 3 具是学习期，有没完成的收集目标的人照样去（那时五人身上都有 Stranglethorn 等地的收集任务）。第一拾取人的任务规则（第 2 条）也只看 have < need 的人：任务满了（have ≥ need，done 还没变）或不需要这件物品的人不会因为这条被选上。
- **FFA 下做不到的**（Supervisor msg_adabd22f49ee (c)）：用户的第 1 条"拾取绑定的只给能用的人"和第 2 条"装备只给能用的人"在 free for all 下做不到：一次 loot 会拿走尸体上所有放得下的东西（工具说明："takes its money and all items that fit into your bags"），拾之前又看不到尸体里有什么（look 只给 `can`，不给物品表），谁去拾，装备就进谁的包。要等 small-7（master loot：物品留在尸体上，master looter 用 `loot_assign` 分，5.5）。FFA 下 loot+ 能做的只有挑人（第 2、3 条和之后的人）。
  - **单掉的任务物品**（Supervisor msg_59bd0d12fb76、msg_d99ac460c2b6）：Q1387 的 Centaur Ear 每具尸体只掉一个，只给第一个拾取的人；Kolkar 半人马掉它的概率约 1/4。所以之后的人不假定每人有自己那份：还看得到 can 的人照旧派去（审查 review-lootplus-1b-fixround 的中 1，Supervisor 选了 b，先不改），他可能什么都捡不到；can 在物品拿走之后还亮不亮、一具单掉尸体多花几次走路和 loot，1b 先量（8.1）。一轮里单掉物品都按同一份 have/need 快照给人（同一份审查的低 2）也先不改，放进以后"任务物品给进度最慢的人"的设计。同一份审查的低 1（背包满的之后的人为一件已被拿走的单掉物品做演练清理）随清理一起删除（msg_6391c15f140f）。
- **剩余物品里有已知蓝色及以上拾取绑定、或品质 / 绑定读不到的物品时，这具尸体对所有人关闭**（Supervisor msg_7de0ed53b6b9，复审第 4 条）：谁 loot 都会把尸体上放得下的东西一起拿走（工具说明：loot "takes its money and all items that fit into your bags"），这时 loot+ 已经从 remaining 知道那件在尸体上，再派人去就是有意把它绑给这个人，等于 11.4 的分配。所以：**不派之后的人（包括为自己那份任务物品去的人）**，不为其他剩余物品派人，回 bags_full 的那个人也不腾格子再捡（5.3）；写 `manual` 行"待人工分配：物品、尸体、建议给谁（按 5.5 的规则算）、放弃的任务份额"，进控制台（7.2）。放弃的任务份额 = 看到 can、"需要"非空的人，加上掉落表里这个 entry 掉过的、在他"需要"里的物品（不知道就只写人）。剩余物品的品质和绑定查物品缓存，没有就 `item_info` 一次（让位期间不发；回答回来之前这具尸体的之后的人先不派），还读不到就按这一条处理。
  - **代价**：这具尸体上别人的任务份额拿不到（例如尸体上留着一枚蓝色拾取绑定戒指时，Owenheal / Owenfrost 自己那份 Murloc Head 也不捡），只能等人工分配时一起处理，或者放弃。野外的蓝色多是装备绑定，这种尸体很少；汇总和 `manual` 行写明放弃了谁的哪份。
  - 第一拾取人第一次 loot 时谁都不知道尸体里有什么，他顺带拿到的是正常拾取（上面那条），不受这一条影响。
- 正在交水的人（3.3、第 4 节）不派去捡，他自己那份等交水结束（这一轮还没结束的话）。
- 日志里对上任务：捡到的物品 id 在他的"需要"里 → 写"Q559 Murloc Head 4→5/10"。
- 每人每具尸体只 loot 一次；bags_full 之后他也不再捡（loot+ 不腾格子，5.3）。
- 喝水的人（法师打完经常喝水）：排在最后；其他人都捡完了他还在喝，最多再等 20 秒；只有任务物品才打断喝水（走动会打断喝水，他的守护之后会再喝），只有钱就不打断（第 10 节问题 6）。

### 5.3 空格

> 2026-12-10 重写（Supervisor msg_6391c15f140f，规则 `wow:team:owen-five:rule:loot-never-destroy:v1`）：loot 永远不销毁物品，不再"先换人再清理"，原来的清理步骤和 `purpose` 都删除了（原文在本节末尾的折叠块里）。

- 某人现在的空格 = 快照 `bags.free`（300 秒内读的）− loot+ 之后让他新占的格子（他原来没有的物品 id 算一格）；新的背包读数到了就清零重算。读不到（没有读数或超过 300 秒）算"不知道"。
- 捡之前要的空格：第一拾取人 ≥ `min_free` 2；捡自己那份的人 ≥ 1（他已经有一叠没满的同种物品时 0，叠数看物品缓存的 `stackable`）；副本里 Owentank 当 master ≥ 2；loot_assign 的收方 ≥ 1。
- **主力保留 4 格**（Supervisor msg_33068adefa11）：loot+ 派给这一轮主力的拾取按他的**可用空格 = 空格 − 4**（最少 0）算：第一拾取人的门槛和排名（5.2）、之后的人里他学习期那份（rule `learn`）、`rest`、下面 bags_full 第 2 条的改派（按空格最多给的那一步）、到尸体前的再看一次（`_room`）和需要卖店。**例外：凡是因为主力自己需要一件任务物品而派他的拾取，都按空格本身算**（"quest items exempt"，审查 review-small5-small6-followup-20261210 medium 1 的读法，Supervisor 定的），一共三处：为任务物品的第一拾取人（5.2 第 2 条，rule `drops`）；之后的人里他自己那份按人掉的任务物品（rule `per_person`，`why`"……他需要（Q1 1/5）；Owentank 空格 4，可用 0，任务物品不留 4 格"）；bags_full 第 1 条改派时选中的是需要这件任务物品的他本人（第 1 条的排名也用他的空格本身；派出的任务 rule 是 `rest`，带 `for_quest: true`，`_room` 看到它也按空格本身算；他已经排着这具尸体的任务时剩下的东西挂到那个任务上，那个任务也带上 `for_quest`）。另外尸体本来就归他的（master looter / loot_owner，别人捡不了）也按空格本身算。`plan.RAW_FREE_RULES` = `drops`、`per_person`、`master`、`owner`，再加任务上的 `for_quest`；`learn`、`rest` 和第 2 条照旧按可用空格。代价：FFA 的 loot 会把放得下的都拿走，`per_person` 时尸体上通常只剩按人掉的东西，第 1 条改派时他拿的是第一拾取人放不下的全部剩余物品，可能占几格。只是保留的格子不够时，`skip` 行写明："包满：换成 Owenheal（Owentank 空格 5，可用 1 < 2，主力不拾）"、"包满：跳过他这份（Owentank 空格 4，可用 0 < 1，主力不拾）"。FFA 的一次 loot 会拿走尸体上放得下的所有东西，所以这 4 格是"不当作有空格"，不是"loot 不会用到"。
- **空格读得到又不够的人不派**，他的那份改派给有空格的人（计划时就按这个选，到尸体前再看一次）：
  1. 第一拾取人（FFA）：换成看得到 can、空格够的人，再到空格读不到的人（5.2 的规则依次在这两档里找），`skip`"包满：换成 X"；都没有，这具尸体放弃（"包满：没有空格够的人能捡"，计划时就没人的也写这一行）。
  2. 尸体归某人（master 的 master looter、group / round robin 的 loot_owner）：他空格不够就放弃这具（"包满：尸体归 X"），别人捡不了。
  3. 自己那份：跳过他这份（"包满：跳过他这份（loot 不销毁物品）"）。别人的那份是别人自己的任务，已经各自派了。改派给他的剩下的东西（下面 bags_full 第 2 条的 `rule: rest`，或 5.2 里给"需要"为空、空格最多的之后的人的剩余物品）不算自己那份：按第 2 条的同一条规则再换一个人（"包满：剩下的东西换成 X"），没人就留在尸体上（"包满：留在尸体上的东西没有空格够的人能捡"）（审查 review-lootplus-1b-neverdestroy-20261210 低 3）。bags_full 第 2 条选中的人已经排着这具尸体（自己那份）时，剩下的东西挂到他那个任务上（`left`）：他到尸体前空格不够，也按这条再换一个人，不按自己那份跳过（审查 review-lootplus-1b-postapproval2-20261210 低 1）；他自己那份同时跳过，这一行写"包满：跳过他这份，剩下的东西换成 X"，没人能接时写"包满：跳过他这份，留在尸体上的东西没有空格够的人能捡"（审查 review-lootplus-1b-postapproval3-20261210 第 1 条）。
- 捡完回复里 remaining 有 `bags_full`（"他"是回 bags_full 的那个人）：他不再捡（不腾格子）。
  1. 已知蓝色及以上拾取绑定、或品质 / 绑定读不到的：这具尸体对所有人关闭（5.2），写 `manual`（待人工分配）。
  2. 值得捡的（`bags.kept_kind`：任务物品、蓝色及以上的非拾取绑定、绿色装备、布、宝石、药水、食物、水、卷轴、配方、任何人任务日志里的物品……）：派一个人去（`runner._give_left`），只在看得到这具尸体 can、能去、空格够、这一轮还没捡完这具尸体的人里选（2026-12-10 审查 review-lootplus-1b-neverdestroy-20261210 低 3）。"能去"和第一拾取人、之后的人是同一个判法（`plan._looter_reason`，用带交水状态的记录）：活着、位置读得到、不在飞 / 船上、不在交水，距离和高度差在范围内，他走向尸体的直线路上 `line_yd`（12 码，精英加倍，刚撤退过再加倍）内没有活着的敌人，主力陪走时主力的路也一样（审查 review-lootplus-1b-postapproval2-20261210 低 2）：
     - 里面有某人"需要"（5.2）的任务物品：先给需要它的人，have/need 最低的先，再按空格多、5.5 的顺序；他手上有一叠没满的同种物品时不用空格。
     - 没有这样的物品，或者需要它的人都没空格：空格最多的人（并列按 5.5 的顺序），不看他需要什么；一具尸体只掉一个的任务物品（Centaur Ear 这种）别人接了任务也能捡。1.12 的任务物品只给接了任务的人看，所以派去的人可能什么都捡不到，这一趟白走（物品不会因此丢掉）。
     - 被选中的人如果还没按"之后的人"判过，就不再判一次（一人一具尸体只捡一次）；已经有这具尸体任务的（排着队或正在走），不加第二个任务，剩下的东西挂到那个任务上（`left`；里面有他需要的任务物品时，这个任务也算任务物品，可以打断喝水），见上面第 3 条（低 1）。
     - 没人：留在尸体上（"包满：留在尸体上的东西没有空格够的人能捡"）。
  3. 剩下的是灰色或普通材料：不派人（"没拾取：包满，价值低"）。
- **需要卖店**：因为空格放弃一次拾取（上面任何一种）时，如果五个人的空格都读得到、又都不够这次拾取（第一拾取人按 `min_free`，其余按 1 格；主力按可用空格，所以别人都满、只剩主力保留的那几格时也提示），写一行 `need_vendor`（`need`、每人的 `free`、主力的 `usable`（和 `free` 不同时）、`text`"需要卖店：五个人的空格都不够这次拾取（要 2 格；Owentank 4（可用 0）、Owenlight 1、…）"），`GET /api/loot` 的 `need_vendor` 给同样的提示（`since`、`need`、`free`、`text`），这一轮的汇总最后加这句。提示还在时不再写第二行；之后哪份记录里有人的空格够了（主力同样按可用空格），写一行 `need_vendor`（`end: true`、`after_s`、"不再需要卖店：Owenheal 6 格空"，主力是"不再需要卖店：Owentank 6 格空（Owentank 可用 2）"），提示清掉。有人的空格读不到时不提示（他可能有空格）。loot+ 变 off 或自动变 off 时不再读记录，提示没法再结束：当场撤掉，写一行 `need_vendor`（`end: true`、`why` 是 `off` / `auto_off`、`after_s`、"需要卖店的提示撤掉：loot+ 关了（off），不再看背包"），状态里不留旧的提示；回到 live 后再有一次因为空格放弃、五个人都不够，重新提示（审查 review-lootplus-1b-neverdestroy-20261210 低 2）。整轮演练（1a）也一样，零调用。
- loot+ 不读背包内容、不读任务日志来"腾格子"；进城卖东西是舵手 / Supervisor 的事。

<details><summary>原来的 5.3（已删除，只作记录，不再适用）</summary>

> 1a 演练后改了（12.6）：先换人再清理，"不够"一条和 bags_full 第 3 条按 12.6 的顺序。

- 某人现在的空格 = 快照 `bags.free`（300 秒内读的）− loot+ 之后让他新占的格子（他原来没有的物品 id 算一格）+ **真删掉的**整叠。**清理是演练时（包括 11.4 上限造成的演练）不加演练里"删"的叠**，不然 loot+ 以为有格子，去捡、回 bags_full、再"腾空格再捡"，绕到 `corpse_s` 才放弃。
- 捡之前要的空格：第一拾取人 ≥ `min_free` 2；捡自己那份的人 ≥ 1（他已经有一叠没满的同种物品时 0，叠数看物品缓存的 `stackable`）；副本里 Owentank 当 master ≥ 2；loot_assign 的收方 ≥ 1。
- 不够：按 5.4 删 `要的 − 现有` 叠，再捡；删不出来（或清理只演练）：第一拾取人换人；捡自己那份的人跳过并报告（"没拾取：包满，能删的都删了" / "没拾取：包满，清理只演练"）。
- **腾格子的目的**（`purpose`，传给 5.4 的计划函数）：`quest`：知道要捡的是他的任务物品：回 bags_full 的 remaining 里有任务物品；或者之后的人去捡自己那份，并且掉落表里这个 entry 掉过他"需要"里的物品（单掉、不在 remaining 里的不算，5.2）、或第一拾取人的 remaining 里有他"需要"里的物品（5.2）。`blue`：remaining 里蓝色及以上的**非拾取绑定**物品（有蓝色拾取绑定的尸体已经关闭，5.2）。`other`：其余情况，包括之后的人只是看到 can、"需要"不知道（can 也可能来自第一拾取人留下的剩余，按 `quest` 算会为一具只剩灰色物品的尸体删掉 Raptor Hide 这类可以卖档的东西），和捡之前还不知道尸体上有什么时（look 不列尸体里的物品）。只有 `quest` / `blue` 能动"可以卖"档（售价 ≥ 100 铜，5.4）。
- 捡完回复里 remaining 有 `bags_full`（下面说的"他"都是**回 bags_full 的那个人**，第一拾取人或之后的人）：
  1. 任务物品（每人一份）：只能给他本人腾格子（purpose `quest`）再捡一次。例如 12-08 17:59 的 Murloc Head 就值得删一个灰色物品去换。
  2. 已知蓝色及以上拾取绑定、或品质 / 绑定读不到的：这具尸体对所有人关闭（5.2），**回 bags_full 的那个人也不腾格子再捡**，写 `manual`（待人工分配）；同一份 remaining 里的任务物品（第 1 条）和其他物品（第 3 条）也不再捡，放弃的份额写进 `manual` 行。
  3. 其他属于禁止名单类别的（蓝色及以上的非拾取绑定、绿色装备、布、宝石、药水、食物、水、卷轴、配方）：先按 5.2 派空格够的人去捡；没人能捡，再给回 bags_full 的那个人腾格子（蓝色 → `blue`，其余 → `other`，只能删便宜档）。
  4. 剩下的是灰色或材料：不删别的东西去换（记"没拾取：包满，价值低"）。
- 清理只为了捡东西，目标是刚好够（2 格），不追求 Supervisor 进城整理时的"留 6 格"。
- 铁律改之前（11.4）destroy 只演练：live 里这一节一个都不删，汇总写"清理只演练"和"会删什么"。

</details>

### 5.4 清理（已删除）

> 2026-12-10 删除（用户的决定，Supervisor msg_6391c15f140f；规则 `wow:team:owen-five:rule:loot-never-destroy:v1`）：loot 永远不销毁物品，任何模式下都不调 `destroy_item`。禁止名单的类别留在 `bags.kept_kind`，只判断尸体上剩下的东西值不值得派第二个人去捡（5.2、5.3）。

<details><summary>原来的内容（已删除，只作记录，不再适用）</summary>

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
| 便宜档 | 售价 < 100 铜 | 按**单价**（每件售价）从低到高删；同价时整叠总价（单价 × 数量）低的先，再按 id 小的先（按单价排要 Supervisor 最后确认，12.4） |
| 可以卖档 | 售价 ≥ 100 铜 | 只有腾格子的目的（`purpose`）是 `quest` 或 `blue`、便宜档删完还不够时才删，排序和便宜档一样；汇总里列成"可以卖" |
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

1. 这个人正在交水（`data/trade/<m>.json`，第 4 节）→ 不清理（skip `trading`）；记录的 `backoff` 不是 null → 不清理（skip `backoff`，2.2）。
2. 五个人的任务日志：120 秒内成功读到的直接用，其余现读 `quest_log`；**任何一个人没有 120 秒内成功的读数**（读失败、超时、断线），**整次清理放弃**（fail closed，skip `quests_unread`，写是谁）。
3. 现读这个人的 `inventory`（1 次）→ 算计划：`plan_clear(member, need, purpose, inventory, quests, items, ...)`（纯函数，禁止名单 → 允许名单 → 售价分档）。
4. 每一叠：**同一个 tick 里**先现读一次这个人的 `inventory`，核对计划里那一格（from / slot）的 id 和数量没变，再发 `destroy_item {item: 计划的 id, from, slot}`（不带 count，整叠删）；核对不一致就不删这叠，这次清理结束（skip `slot_changed`）。第一叠和第 3 步的读取在同一个 tick 时，第 3 步的读取就是核对。发 inventory 之前查 1.5 秒预算，核对通过后紧接着发 destroy（2.2）；这一组里任何一个调用被 `Deferred`（退避开始了），这次清理结束（skip `backoff`），下一次从第 1 步重新开始。
5. 先读任务日志再读背包；从第 2 步到最后一次 destroy，loot+ 不给这个人发别的调用（不插 move_to / loot）。
6. 回复里的 `item` 必须等于计划的 id，不等就停止清理、写 error 行，这个物品 24 小时不再动。

- 上限：每人每轮最多删 4 叠，每人每天最多 30 叠；超过就停并报告。
- 只删需要的叠数。

**演练**（`clear: dryrun`，包括 11.4 上限造成的演练）：零调用。用 `party_items.json` 里的背包和任务日志算计划，`destroy` 行写"会删什么、用的哪条规则、哪一档、purpose"，并带每份输入的年龄（`ages_s`：这个人的背包、五个人的任务日志）；任何一份超过 120 秒的标 `stale_inputs: true`（照记年龄）；**每份输入都在 `dryrun_fresh_s` 600 秒以内的就计进给 Supervisor 的 30 条**，有一份超过 600 秒的不计（7.5、第 8 节；Supervisor msg_14ef9eec177f 第 1 点）。live 照旧要 120 秒内现读（`quest_fresh_s`），否则不删。某人的任务日志在 `party_items.json` 里根本没有成功读数时，和 live 一样整次放弃。live 时按现读的数据重算，和用缓存数据算的计划不同就写一行 `plan_diff`（两份计划都写）。

</details>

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
   提升 = 新物品在这个栏位的分数 − 这个栏位现在的分数。**比较之前把提升和"这个栏位现在的分数"都取到 2 位小数**（`round(x, 2)`），下面的"最大""相等""10 % 以内"都按取过的数比（浮点上"完全相等"不稳定）。
4. **拾取绑定（任何品质）**：
   - 有候选人提升 > 0 → 给提升最大的人（标 `upgrade`）；
   - 有候选人但提升都 ≤ 0 → 给候选人里提升最大的当备用（标 `spare`）；
   - 平局（三人以上也一样）：参与比较的候选人按提升从高到低排，提升 ≥ 第一名的提升 − |第一名的提升| × 10 % 的都算**平局组**（第一名的提升正好是 0 时，只有提升也是 0 的人在组里）；组里只有一个人就给他；否则给组里这个栏位现在分数最低的人；再平 → Owenheal > Owenfrost > Owenlight > Owenblade > Owentank；
   - 没有候选人（没人能用）→ 第 6 条（给空格最多的人拿去卖，`for_sale`）；判断要的数据读不到（候选人的装备、技能）→ Owentank，写 `unsure`。
   拾取绑定不看 `min_gain`（`min_gain_bop` 已删掉）。
5. **非拾取绑定（装备绑定、不绑定）**：收方 = 全部候选人里提升最大的人（平局规则同第 4 条，同样取 2 位小数、10 %）；他的提升 > `min_gain` 0.5 标 `upgrade`，否则标 `spare`（以后还能交易，gear_optimizer 会重新分配）。**`min_gain` 只决定标 `upgrade` 还是 `spare`，不改变收方**（12.2 第 10 条，复审确认）。没有候选人（没人能用）→ 第 6 条。
6. **没人能用的装备**（双手武器和其他装备一样；Supervisor msg_87c366e22745 第 4 点、msg_14ef9eec177f 第 3 点）：不留在尸体上，给空格最多的人拿去卖（标 `for_sale`；空格并列按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank）。"坦克不拿双手"是不装备、不作为他的装备分配；卖钱兜底时 Owentank 只有在空格最多时才拿。
7. **随机后缀**：master_loot 给的名字和物品缓存里底子的名字**不同**才算后缀（底子名字本身带 "of the" 的，例如 1729 Gunnysack of the Night Watch，不算）。后缀的属性在 master_loot 里看不到，不算提升：
   - 拾取绑定：给候选人里**这个栏位现在分数更低的**，再平按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank（蓝色及以上：第 0 条，只演练）；
   - 装备绑定：按类型给能用的人：布 → Owenheal、皮 → Owenblade、锁甲 / 盾 → Owenlight（wow-loot-method-free-for-all 里的对照）；这张对照没有的类型（杂项：项链、戒指、披风、饰品；武器）按上一行拾取绑定后缀的规则（12.2 第 4 条；不按后缀名猜属性）。**对照给的人不是候选人**（不能用、没空格、等级不够、不在附近……）时，给候选人里这个栏位现在分数最低的，再按优先顺序（也就是上一行的规则）。
   - master_loot 的 `name` 带不带后缀**没验证过**（工具说明里 master_loot 是 `{slot, id, name, count}`，只有 `items` 里的物品带 `suffix`）：放进 8.1 第三阶段的试验；验证之前照这一条写，试验对不上就改成用回复里的后缀 id（有的话），或者把这件当后缀处理，再审。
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
| 第一拾取人，不用陪走（约 90 %）：move_to（4 码内 0 次，平均约 1.2 次）+ loot 1 次 | 940 × 0.9 × 2.2 | 约 1,860 |
| 第一拾取人要分步陪走（Owenheal / Owenfrost 当第一拾取人、尸体离主力 > 4 码，约 10 %）：步数 = ⌈主力离尸体的距离 ÷ 10 码⌉（4–30 码均匀时平均约 2.15，加上偶尔的 3 秒补发按 2.2 算），每步主力和被陪的人各一条 move_to，+ loot 1 次 | 94 × (2.2 × 2 + 1) | 约 510 |
| 自己那份任务物品：假设 30 % 的尸体有、平均 3 个人要捡（约 846 人次/天）；其中 Owenheal / Owenfrost 离主力 > 4 码要分步陪走的约 270 人次（3 人里约 1.2 个是他们，约 80 % 在 4 码外），每人次 move_to 2.2 × 2 + loot 1；其余 576 人次 move_to 1.2 + loot 1 | 576 × 2.2 + 270 × 5.4 | 约 2,730（0 ~ 3,600，看当天任务） |
| 停人（只在超时、关开关 / 自动变 off、服务退出时；战斗、撤退时不发） | 少 | 约 5 |
| ~~清理~~（已删除，msg_6391c15f140f：loot 永远不销毁物品） | — | 0 |
| 按请求打开尸体窗口 | 写本地文件，采集器每轮读文件；尸体跟着原来的 look 来 | 0（一轮最多多等 1 ~ 2 秒） |
| 新物品 item_info | orca 缓存几天里攒了 230 种；启动时导入，之后只查新的 | 约 60 |
| 副本 master 分配：每天 1 ~ 2 个副本，约 25 件绿色以上，loot_assign + 过期装备读取（蓝色拾取绑定在 11.4 下只演练，实际更少） | | 约 60 |
| 拾取方式检查 / 设置 | | 约 10 |
| 采集器新增读取：quest_log 5/600 秒、equipment 5/1800 秒、skills 5/6 小时 | 720 + 240 + 20 | 约 980 |
| **合计** | | **约 6,210 次/天 ≈ 0.07 次/秒** |

- 2026-12-10：清理删除（msg_6391c15f140f），去掉它的约 440 次，合计约 6,210；下面两条是删除之前的记录。

- 和上一版（约 6,095）比的变化：**分步陪走 +约 555**（以前陪走只算主力的 0.2 / 0.5 条；现在每具要陪走的尸体按距离 ÷ 10 码算步数，每步主力和被陪的人各一条 move_to：拾取三行合计约 5,095，上一版 4,540）；`call_once` 不重发，回答丢了的那次重发不再有（次数很少，不改估算）。合计约 6,650；铁律改之前 live 实际约 6,200（去掉清理的 440 和一部分 master 分配）。
- 再上一版（约 6,010）到上一版的变化：清理 +100（destroy 之前同一个 tick 现读 inventory，每叠多 1 次：40 × 2.5）；停人 −15（战斗、撤退时不再停人，原来约 20）；按请求的窗口 0；退避中推到下一个 tick、不用 `call_patient`，调用数不增加（忙时不在 tick 里重发，反而少几次重发）；"一人一轮最多一个额外读取"只把采集器的读数往后挪，总数不变。
- 和采集器今天的约 13 次/秒（约 110 万/天）比，多 **0.6 % 左右**。
- 峰值：每人每个 tick（1 秒）最多一个动作（加上紧跟着它的读取），一个 tick 里发调用最长 1.5 秒加一次调用（2.2），所以一轮里最多约 5 次/秒，持续 5 ~ 15 秒；退避中每人间隔 pace_s 3 秒，被挡住的调用推到后面的 tick，不在 tick 里等；自动轮不在退避中开。
- 它替掉的：舵手手动拾取的 move_to、loot 和查看（舵手常常一圈五个宽 look），我们这边没有日志，估计不比这个少。
- 计数：`logs/lootplus.jsonl` 每小时一行 `{"loot": "stats"}`（按工具、按人统计调用），`GET /api/loot` 有当天合计，每天可以报给用户。

## 7. 日志、控制台、出错、安全

### 7.1 日志 `logs/lootplus.jsonl`

每行都是 `{"loot": "<种类>", ...}`，**判别键统一是 `loot`**；不用 `started`、`stopped`、`exit`、`interrupted`、`round_error`、`summary` 做字段名（控制台 `format` 的通用分支会认这些键），汇总文本放在 `text` 字段。

| 种类 | 内容 |
|---|---|
| `config` | 启动和开关变化：mode、auto、parts、每个部分的实际级别（含 `capped` 铁律原因、`auto_off`）、阈值 |
| `start` | 轮号、原因（auto / longmove / api；small-10 第 3 项的重试是 auto_retry，带 `retry`：第几次、最多几次、跟在哪一轮的哪种让位后面，3.4）、各部分实际级别、尸体来源 `corpses: "record" / "sightings"`、写没写 corpse_request、尸体表（名字、id、entry、距离、owner、谁看到 can）、每人空格、拾取方式（`method` 配置的方式、`method_from`、`method_place`，12.6）、任务（`tasks`：尸体、谁、`rule`、陪走、`why` 为什么选他，Supervisor msg_06691eefe720） |
| `refuse` | `start_run` / `run` 请求被拒：原因（held、yielding、backoff、off、auto_off、running、stale、main、fighting、retreat、travel、longmove）、谁请求的 |
| `corpse` | 一个人捡一具：谁（`who`）、尸体（`corpse` 怪名、`id`、`level` 等级：记录读得到时才有）、ok、gold、items（每件 id、name、count，对上的任务（Q、have→/need），loot 那一刻物品缓存里有的再加 `quality` 数字 0–6 和 `class`；Supervisor msg_beb3531da368）、remaining（原因）、错误 |
| `after` | 第一拾取人捡完、判断之后的人时每具尸体一行（Supervisor msg_adabd22f49ee (b)）：尸体（`corpse`、`id`、`level`、`entry`）、派了谁（`sent`：`who`、`rule` per_person / learn / rest、`why`）、不派谁（`not_sent`：`who`、`why`）、学习期时 `learning: {"misses", "of", "sent"}`（`sent`：这一轮已经派过学习期之后的人的同种尸体，0 不写）；学习期在这一具重开时 `reopened`（新的收集目标，"人:任务 id:物品 id"）。不进控制台的 `only` 列表，不进汇总 |
| `escort` | 分步陪走的每一步（1b 的试验用，8.1）：轮号、尸体、第几步 / 共几步、分步点 P_k、主力和被陪的人各自的发出时刻（被 `Deferred` 推迟的写推迟了几个 tick）、发出时两人离 P_k 的距离、之后两份记录里两人的位置、离 P_k 的距离和两人的距离、两人各自到点的时刻（3 秒没到写补发）、这一步里守护有没有发 follow（3.4 的动作历史）、有没有触发 Y2 (b) / Y3 (b)、服务器回的 partial / path 情况。不进控制台的 `only` 列表 |
| `skip` | 没捡什么、为什么（远、别的楼层、有活怪、包满（"包满：换成 X"、"包满：没有空格够的人能捡"、"包满：尸体归 X"、"包满：跳过他这份（loot 不销毁物品）"、"包满：剩下的东西换成 X"、"包满：留在尸体上的东西没有空格够的人能捡"、"包满：跳过他这份，剩下的东西换成 X"、"包满：跳过他这份，留在尸体上的东西没有空格够的人能捡"、"没拾取：包满，价值低"，5.3）、在喝水、在交水 `trading`、读不到、尸体不见了、没有 corpse_view、采集器没有给尸体数据、尸体关闭（剩余有蓝色拾取绑定）…） |
| `need_vendor` | 五个人的空格都不够这次拾取（5.3，主力按可用空格）：`need`、每人的 `free`、主力的 `usable`（和 `free` 不同时）、`text`"需要卖店：…"；提示结束时一行 `end: true`、`after_s`、`text`"不再需要卖店：…"；loot+ 变 off / 自动变 off 时撤掉提示也是一行 `end: true`，多一个 `why`（`off` / `auto_off`），`text`"需要卖店的提示撤掉：…" |
| ~~`destroy`~~ | 已删除（msg_6391c15f140f），不再写；旧日志里的控制台照样显示。原来：谁、id、名字、数量、from / slot、规则（A1 / A2 / A3）、档、售价、purpose、`dry_run`、`capped`、`ages_s`、`stale_inputs`、`counted` |
| ~~`plan_diff`~~ | 已删除（msg_6391c15f140f），不再写；旧日志照样显示 |
| `assign` / `unsure` | 物品、给谁、规则（upgrade / spare / for_sale / suffix / 非装备 / 任务物品）、候选人表（提升、现分数）、`dry_run` |
| `manual` | 待人工分配：物品、尸体、建议给谁、原因（11.4 上限 / 品质或绑定读不到 / FFA 剩余的蓝色拾取绑定（这具尸体已对所有人关闭）/ loot_assign 两次失败）、放弃的任务份额（谁、哪个物品，5.2） |
| `roll` / `method` | 回 roll；拾取方式警告（loot 回复的方式和这一轮的不一致：`why`、`method`、`config`、`place`，12.6）/ 设置 |
| `yield` / `hold` / `stop` | 让位（Y1 ~ Y4、哪种、谁、到什么时候）、停（原因、A 类零调用还是 B 类停人、停了谁）；`hold` 拿掉待开的重试时带 `retry_dropped`（3.4） |
| `auto_off` | 连续出错 3 次自己变 off：最后的错误、结束的轮、停了谁 |
| `summary` | 每轮一行：`text`（下面这句）、任务进度、`need_vendor`（需要卖店的提示，没有是 null；原来的 `for_sale`（可以卖）随清理删除）、`manual`（待人工分配）、`escort_hit`（陪走中有人被打的次数和最长延迟秒） |
| `stats` | 每小时一行：按工具、按人的调用数；推到下一个 tick 的次数（退避 `held`、预算 `over_budget`、`call_once` 的 `deferred`）；回答丢了没重发的次数（`lost`）；陪走中有人被打的次数和延迟；陪走的步数、补发数和偏离数（8.1 的判据）；`NeverDestroy` 拒绝的次数 `refused`（正常没有） |
| `error` | tick 出错（截短的 traceback）、连续第几次；`NeverDestroy` 拒绝的调用（`refused`：工具名、规则 id，正常不会有） |

汇总行（日志字段 + 中文文本，控制台、终端和 `wait_s` > 0 的 `/api/loot/run` 回复都显示这句；任务进度用"谁 名字（Qxxx have→/need）"）。Supervisor msg_beb3531da368（只改文字）之后**每拾一具尸体一段**："谁 拾 怪名 (L等级)：钱、物品 x数量"，装备（`class` 是 armor / weapon）名字前写品质 `[灰]` / `[白]` / `[绿]` / `[蓝]` / `[紫]`，几段之间用"；"；没拾取的照旧写原因，尸体带等级；等级、品质读不到就不写（没有 `(L?)`、`[?]`）。等级取记录的 `corpses[].level`，品质取 loot 回复（工具说明里没有这个字段）或物品缓存（orca 导入 + loot+ 原来就为新物品发的那一次 `item_info`），不为文字多发调用（`lootplus/README.md` 的"汇总行"）。Supervisor msg_06691eefe720 之后，第一拾取人那一段的最后加上为什么选他（5.2 的 `why`），例如 `Owenheal 拾 Worg (L10)：Stringy Wolf Meat（选 Owenheal：空格 23 最多（15 码内））`：

```
拾取 #12（自动，3 具，8.4 秒）：Owentank 拾 Murloc (L10)：37 铜、Murloc Eye x2；Owenheal 拾 Murloc (L10)：Murloc Head（Q559 4→5/10）；
Owenfrost 拾 Murloc (L10)：Murloc Head（Q559 6→7/10）；没拾取：Bluegill Forager (L9)（Owenblade：20 码内有活着的敌人）
拾取 #2（长途移动，1 具，1.9 秒）：Owenlight 拾 Ravenclaw Servant (L14)：16 铜、Linen Cloth、[白] Soldier's Cloak
拾取 #13（自动，2 具，0.9 秒）：没拾取：Murloc (L10)（包满：没有空格够的人能捡）；需要卖店：五个人的空格都不够这次拾取
（要 2 格；Owentank 0、Owenlight 1、Owenheal 0、Owenfrost 0、Owenblade 0）
```

### 7.2 控制台

- `main.js` 的 `EXTRA_LOGS` 加 `{src: 'lootplus', base: 'lootplus', only: (rec) => !!rec && ['summary', 'yield', 'stop', 'unsure', 'manual', 'destroy', 'method', 'auto_off', 'error', 'need_vendor'].includes(rec.loot)}`（`destroy` 只剩旧日志；`need_vendor` 是 2026-12-10 加的）。
- `renderer.js`：`format` 加 `line.daemon === 'lootplus' ? formatLoot(r, t)` 分支（不加的话 lootplus 行会落到 `formatGuard`）；`SRC_LABEL` 加 `lootplus: '拾取'`；`KEY_LABEL` 加 `loot: '拾取'`（`styles.css` 加 `kb-loot` / `kc-loot` 颜色）；`manual` 行显示"待人工分配"；包满的 `skip` 行和 `need_vendor`（"需要卖店"）用已有的 `bags`（包裹）事件，`need_vendor` 的结束行是普通事件；旧日志的 `destroy` / `plan_diff` 行照样显示；`config` 行没有清理部分时不显示它。
- `test/check.js`：每种 lootplus 行都有格式的手写用例；读真实日志的文件表（`check.js` 第 152 行）加 `['lootplus', 'lootplus.jsonl']`，并用和 main.js 一样的 `only` 过滤（像第 160 行对 longmove 只放 backoff 行那样），所以真实日志里的每种 lootplus 行也必须有格式、不落到"其他"。
- 改控制台要整台重启（只在野外 / 城里、不在副本里，wow-no-full-restart-in-instance）；可以等第一阶段演练有了数据再一起上。

### 7.3 `GET /api/loot`

mode、auto、parts、每个部分的实际级别（含 `capped`、`auto_off`）、状态（idle / waiting / running / yielded / held / off）、当前一轮、最近 20 行汇总、待人工分配的列表（最近的 `manual` 行）、最近一次拒绝、hold（谁、到什么时候）、当天调用数、需要卖店的提示 `need_vendor`（`since`、`need`、`free`、`text`；没有是 null，5.3）。原来的 `dry_counted` 随清理删除。

### 7.4 出错情况

| 情况 | 处理 |
|---|---|
| 有人进战斗 / 被打 / 被怪盯上、大撤退、travel 变 hold / released / fight / error | 停这一轮，一个调用都不发（3.3 A 类） |
| 包满（空格读得到又不够） | 不派他、不删东西：第一拾取人换人，没人就放弃这具；尸体归他的放弃；自己那份跳过；控制台"包裹"事件（5.3） |
| 五个人都包满 | `need_vendor` 行、状态里 "需要卖店"、汇总最后一句；有人空格够了再写一行结束（5.3） |
| 队员死亡 / 鬼魂 | 跳过他的；他是第一拾取人就换人 |
| 队员远（> walk_yd）、在别的地图、在飞、在船上 | 跳过，记原因 |
| 队员在交水 | 不派（`trading`） |
| 队员读不到 > 3 秒 | 停他的队列；整轮读不到就停（A 类） |
| 队员这一轮没有 corpse_view | 他的计划冻结，不算尸体消失、不判断 Y4 |
| 尸体连续 3 份记录没人看到 / loot 回"不存在" | 只算 corpse_view 为 true、离尸体 ≤ loot_yd 的队员；一个这样的队员都没有的记录不计数、也不清零（3.6）；放弃，记"尸体不见了" |
| 窗口外按请求，`corpse_wait_s` 内没有 corpse_view | 这一轮结束，汇总写"采集器没有给尸体数据" |
| loot 被拒"不在旁边" | 再走一次（最多一次） |
| loot 回没东西 / 不能捡 | 当作完成 |
| remaining `unique` / `round_robin` | 记下；round_robin 时写拾取方式警告 |
| 12 秒走不到 | 放弃，记剩余距离 |
| 服务器忙、Too many open files、502 | 不在调用里等：采集器退避时按 `pace_wait` 推到下一个 tick，`call_once` 抛 `Deferred` 也一样；服务器回忙不在 tick 里重发，下一个 tick 按新记录重新判断；退避中不开新的自动轮、不接长途移动的委托 |
| 回答丢了（断线、超时） | `call_once` 不重发，算这次失败（`lost`）；下一个 tick 按新记录重新判断（例如 move_to：看人有没有在走），从不按旧 view 再发 |
| 一个 tick 发调用超过 1.5 秒 | 剩下的留到下一个 tick（陪走的一对 move_to 算一组，2.2）；预算管不到正在进行的那一次，一个 tick 最长 1.5 秒加一次调用 |
| tick 出错 | 这一轮停，error 行；连续 3 次自动变 off（3.5） |
| loot+ 要发 `destroy_item`（不应该发生） | `NeverDestroy` 拒绝：不发、不算调用，写 `error` 行（`refused`），`stats` 计数（开头的设计变化） |
| loot_assign 失败 | 换下一个人一次，再失败给 Owentank，`unsure`（`for_sale` / 非装备见 5.5 第 8 条） |
| 物品品质或绑定读不到 | 按蓝色拾取绑定算：不分配、不给 Owentank；FFA 剩余里有它时这具尸体对所有人关闭（5.2）；写 `manual` |
| 长途移动开始 | 停这一轮，不停人，交给 longmove |
| 方式 2 下 walker 暂停 / 停止 / abort | loot+ 按 A 类结束（零调用）；walker 照旧自己停主力（3.1 第 2 条） |
| 服务重启 / 退出 | 退出时按 B 类停人（只停非主力，每人一次 `call_now_once`，一共 1 秒），排在 walker 的 `stop_or_abort` 之前、flush 之前，尽力而为（2.2）；控制台退出 / 一键停止全部 / 结束全部时，walker 处理带 `exit` 的停止请求，同样先停 loot+ 派去走的人、再停主力（12.6）；这一轮丢掉（"已完成"集合在内存，重启后最多再试一次已捡过的尸体，loot 会回没东西）；重启后头 60 秒按"刚撤退过"（3.2 第 4 条）；自动变 off 被重启清掉 |
| 舵手同时在操作 | 3.4 |

### 7.5 安全（删错东西）（已删除，改成"永远不删"）

- loot 永远不销毁物品（Supervisor msg_6391c15f140f，规则 `wow:team:owen-five:rule:loot-never-destroy:v1`）：没有清理代码；发调用的那层 `NeverDestroy` 拒绝 `destroy_item`（`call_once`、`call_now`、`call_now_once` 都一样），有测试；测试扫 `lootplus/*.py`、`longmove/*.py`，工具名只出现在 `FORBIDDEN_TOOLS` 那一行；`off`、`dryrun`、`live` 三种模式下包满、旧配置写着 `parts.clear: live` 也零 `destroy_item`。
- `/api/loot*` 经 longmove 的 HTTP 服务转发，沿用它只听 127.0.0.1、查 Host 和 Origin 的做法（`longmove/http.py`），别的网页不能触发拾取。

<details><summary>原来的 7.5（已删除，只作记录，不再适用）</summary>

- 四道关：铁律上限（destroy 写死最高 `dryrun`，11.4）；`parts.clear` 要是 `live`；禁止名单在算计划时查一遍，**每次调用前再用刚读的背包和任务日志查一遍**，destroy 之前同一个 tick 核对那一格的 id 和数量；每轮 / 每天的数量上限。
- 任务日志 fail closed：五个人里有一份不是 120 秒内成功读到的，整次不删。
- 演练：`clear: dryrun` 时写"会删什么 + 用的哪条规则 + 哪一档 + 输入的年龄"；攒到 **30 条输入都在 600 秒以内的"会删"记录**（每条带输入的年龄）就把名单发 Supervisor，不等一天（11.2；msg_14ef9eec177f 第 1 点）；开 live 还要等铁律改过（11.4）。
- 测试：禁止名单每一条一个测试（包里只有这一类东西时，计划永远是空的）；用 orca 缓存里全部 230 种物品扫一遍：蓝色以上、任务、消耗品、布、宝石、配方一个都不会进计划；12-08 的错误（1080 / 1081 / 2296 在 Q92 的日志里）一定不删；做满但没交的目标也保护；售价分档（4461 Raptor Hide、3182、5785、所有已知的包都在可以卖档，`purpose` 为 `other` 时永远不删它们）。
- 只按 id + from / slot：计划和调用只用 id 和刚读到的格子，从不只传 id；名字只写日志。
- `/api/loot*` 经 longmove 的 HTTP 服务转发，沿用它只听 127.0.0.1、查 Host 和 Origin 的做法（`longmove/http.py`），别的网页不能触发拾取或删除。

</details>

## 8. 分阶段

| 阶段 | 内容 | 上线条件 |
|---|---|---|
| 0 采集器准备 | 尸体窗口（`loot_window_s`，默认 0；全队脱战才生效、有人开打下一轮恢复、满 40 后按队员交替）、`members[m].corpse_view`、`corpses` 只从 corpse_view 的 look 算、`corpse_request.json` 的读取、`party_sightings` 跳过 alive:false；`data/party_items.json`（`qlog` / `equip` / `skills` 读数，`quests_s` / `equip_s` / `skills_s` 默认 0，接进 EXTRA_READS / read_one / backoff_hits / 超时占位和同一个跳过集合）、`GET /api/party_items`；守护行为不变 | 测试（窗口关 = 记录和现在一模一样；尸体不进 mobs）、变异、独立审查；8.1 里第 0 阶段的实地确认；整台控制台重启要在野外 / 城里、脱战、没有长途移动，先通知 Supervisor 等它同意；之后把读数打开（改配置不用重启） |
| 1a 演练 | `lootplus/` 上线，`mode: dryrun`：每场战斗后算计划、写汇总，**零调用**；**满 50 场战斗或 3 小时（先到哪个算哪个）**，计划和实际情况（记录里 looted 的变化、longmove 的 loot 事件）对得上就把数据发 Supervisor，批了进 1b；盯 look 满 40 的次数 | longmove-only 重启（写 `logs/longmove.stop`） |
| 1b 按请求 | `mode: live`、`auto: false`：Supervisor 安排舵手在一个有五人共享收集任务的野外点，打完怪调 `POST /api/loot/run`，约 20 场；统计陪走中有人被打的延迟；分步陪走的试验（8.1，`escort` 行） | 1a 的数据 Supervisor 看过 |
| 1c 自动 | `auto: true`、`longmove_delegate: true` | 1b 通过 |
| ~~2 清理~~ | 已删除（用户的决定，Supervisor msg_6391c15f140f：loot 永远不销毁物品）；包满时改派、都满时提示卖店，在 1b 里一起试（8.1） | — |
| 3 副本装备 | 一次副本里 `gear: dryrun`，"会分给谁"和实际分配对比；然后绿色及以下可以 `live`；蓝色及以上的拾取绑定在铁律改之前只演练（`manual` 待人工分配）；`set_loot_method`、`roll_answer` 各自试验（8.1） | 对比没有错分；蓝色及以上拾取绑定开 live 还要**铁律已改** |

每个阶段：写代码前设计已批；代码有单元测试 + 变异检查 + 独立审查（`reviews/review-lootplus-*.md`），审查轮数按 wow-review-rounds-limit；上线只在野外 / 城里、脱战、没有长途移动。

### 8.1 试验清单

| 阶段 | 试验 | 怎么做 / 结果怎么用 |
|---|---|---|
| 0 | 带 `reaction` 过滤、去掉 alive 的 look 会不会返回尸体 | 打一只怪后看窗口里的记录有没有 `corpses`；不返回就停下来报 Supervisor，改第 0 阶段的 look 参数要再审 |
| 0 | 死掉的敌对 NPC（kind `npc`）在 look 里的样子 | 定下进不进 `corpses`，写进 record.py 说明和 3.6 |
| 0 | `inventory.containers` 的形状 | 对上 `party_items.json` 的 `{container, id, size}`；对不上就改用 equipment 回复里的 `bags` |
| 0 | `quest_log`、`equipment`、`skills` 三种调用的耗时 | 每种五个人各量一次，写进第 0 阶段的审查材料；超过 deadline 一半的照慢轮规则处理 |
| 1b | 分步陪走（3.7）：直线上取的分步点会不会被服务器当成走不到的点；两人同步走时守护会不会发 follow；会不会误触发 Y2 (b) / Y3 (b)。**1a 是零调用，一步都走不出去，所以只在 1b 做**（约 20 场） | 每一步写一行 `{"loot": "escort"}`（7.1：分步点、两人的发出时刻、之后两份记录里两人的位置、离点的距离和两人的距离、到点时刻、守护有没有发 follow、有没有触发 Y2 / Y3、partial）；`stats` 行汇总步数、补发数、偏离数。判据（1b 结束时按全部 escort 行算）：(a) **偏离**：一步发出 3 秒后（或发下一步时，取早的）主力离分步点 > 3 码算一次偏离；偏离超过全部步数的 20 %，就改用主力轨迹上的点（或 `path_plan` 的路径点）当分步点，改之前再审；(b) **分开**：一步里两人相距 > 5 码的记录超过这些记录的 10 %，或者陪走中守护发过 follow，就查 3.7 的同步规则，改之前再审；(c) **误判**：陪走触发过一次 Y2 (b) / Y3 (b)（而那时舵手没有动人）就查判断条件，改之前再审。三条都没超，分步陪走照现在的写法进 1c；`escort_hit` 的次数和延迟一起报 Supervisor |
| 1b / 3 | 5.6 的 roll id 是否五人通用 | 拾取方式误设成 group 时（或者 Supervisor 安排一次）看五个人的 roll；验证前 `roll_answer` 保持关 |
| 1b | group / round robin 下 look 的 `loot_owner` 是不是有拾取权的人（12.6：这两种方式下第一拾取人现在取 loot_owner；1a 证明 FFA 下它是"打第一下的人"）；master 下有拾取权的是不是配置的 `master_looter` | 队伍的方式是 group / round robin 时（Supervisor 安排一次，或回复核对出来）看 `corpse` 行：loot_owner 的 loot 被拒、别人能捡，就不再按 loot_owner 选，改之前再审；master 下看 `corpse` 行的 `master_checked`（他的回复有 `master_loot` 是 true，别人的回复有是 false） |
| 1b | 单掉的任务物品被第一拾取人拿走之后，别人的 can 还亮不亮；一具单掉尸体多花几次走路、几次 loot（5.2"单掉的任务物品"：Q1387 的 Centaur Ear 每具尸体一个、只给第一拾取人，Kolkar 半人马约 1/4 掉；之后的人现在只凭 can 派，审查 review-lootplus-1b-fixround 中 1 先不改） | 在 Kolkar 半人马那里打（五人都接了 Q1387）：每具尸体分"第一拾取人拿到 Ear"和"没掉 Ear"两种，看第一拾取人捡完之后另外四人的 can 还亮不亮（之后的人只在他自己的下一份记录里还看得到 can 时才派，所以他在这具尸体上有 `corpse` 行、或包满跳过的 `skip` 行"包满：他要的单掉物品已被第一拾取人拿走，不为它清理"，就说明他的 can 还亮着）；按尸体 id 数之后的人的 `corpse` 行（每次 loot 一行：ok 空、"没东西可拾"、拿到别的；离尸体不在 `reach_yd` 内的人每次 loot 之前都要走过去一次）和 `escort` 行（陪走的步数），`stats` 行按工具、按人的 move_to / loot 调用数作总量对照；结果报 Supervisor，再定之后的人怎么派（例如按 entry 记之后的人的结果，连着几具都是空的就收紧），改之前再审 |
| 3 | master_loot 的 `name` 带不带随机后缀（5.5 第 7 条） | 副本里第一件带后缀的掉落：比 master_loot 回复的 `name`、`item_info` 的底子名字和拾取后 inventory 里的 `suffix`；名字带后缀就照 5.5 第 7 条；不带就改成用回复里的后缀 id（有的话）或把这件当后缀处理，改之前再审。`gear: dryrun` 阶段就能看（不用分配） |
| 1b | 背包满时改派（5.3）：空格不够的第一拾取人换成看得到 can、空格够的人，没人就放弃这具；尸体归他的放弃；自己那份跳过；bags_full 留下的值得捡的东西给看得到 can、空格最多的人 | 1b 里碰到有人包满时（Owentank 常常只剩几格）看 `skip` 行（"包满：换成 X" / "包满：没有空格够的人能捡" / "包满：尸体归 X" / "包满：跳过他这份（loot 不销毁物品）" / "包满：留在尸体上的东西没有空格够的人能捡"）和之后的 `corpse` 行：换去的人真的捡到了，没有空格不够的人被派去，回复里没有新的 bags_full；`stats` 行的 `calls` 里没有 `destroy_item`、没有 `refused`；包满丢掉的任务物品（`corpse` 行 remaining 的 bags_full）有多少，报 Supervisor |
| 1b | 都满时提示卖店（5.3）：五个人的空格都不够时写 `need_vendor`，`GET /api/loot` 的 `need_vendor` 有提示，汇总最后有"需要卖店"；有人卖了东西、新记录里空格够了，提示结束 | 五人都快满时（或者 Supervisor 安排一次）看控制台的"需要卖店"和 `GET /api/loot`；进城卖完之后看 `need_vendor` 的 `end` 行；提示的时机（太早、太晚、空格读不到时没提示）和舵手的感觉对不上就报 Supervisor，改之前再审 |

## 9. 测试计划

- `plan.py`：第一拾取人的三条规则（第 2、3 条只从看到 can 的人里选：尸体上只有别人的任务物品、坦克看到的没有 can 时，他不当第一拾取人，复审第 3 条的场景）；之后的人只在看到 can 且有需要时，只看 corpse_view 为 true 的记录；之后的人的 `quest`（掉落表或 remaining 能证明才是 true，"需要"不知道是 false）；没有 corpse_view 的轮次计划冻结、不算消失；"尸体不见了"的计数（没有离尸体 ≤ loot_yd、corpse_view 为 true 的队员的记录不计数、不清零）；尸体筛选（距离、高度差、已完成集合）；3.7 的尸体周围 / 路线检查（含精英两倍、撤退后加倍、敌对 NPC、重启后头 60 秒）；分步陪走的分步点（每步 ≤ 10 码、z 插值、≤ 10 码时就是尸体、步数）；喝水的人排后面；在交水的人不派；剩余里有已知蓝色拾取绑定 / 品质或绑定读不到的：之后的人（包括为任务份额去的）、为剩余派的人、回 bags_full 的人都不派，`manual` 列出放弃的任务份额；第一拾取人第一次 loot 顺带拿到蓝色是正常拾取。
- `bags.py`：空格计算、`need_free`（手上有一叠没满的同种物品时 0 格）；`kept_kind` 每个类别一个测试；用 orca 缓存里全部物品扫一遍：蓝色以上、任务、消耗品、布、宝石、配方都算值得捡；清理的函数、常量和两张表都不在了（msg_6391c15f140f；原来的清理测试随清理删除）。
- `gear.py`：5.5 的死亡矿井验证表（带夹具）；护甲测试（只差护甲值的两件，对坦克护甲多的分数高）；双手武器的现分数 = 主手 + 副手；戒指 / 饰品比差的那个；Owenblade 单手主副手都比；拾取绑定提升都 ≤ 0 → `spare`；平局组（三人以上：五个人都能穿的布甲，三个人在第一名的 10 % 以内 → 三人里现分数最低的；以第一名的提升为基数）→ 现分数低的 → 优先顺序；提升和现分数取 2 位小数后再比（1.231 和 1.234 都取成 1.23，算相等）；`min_gain` 只管非拾取绑定的 `upgrade` / `spare` 标记、不改变收方（没有 `min_gain_bop`）；没练的武器排除；双手武器永远不作为坦克的装备分配；没人能用的装备（双手和非双手、任何绑定）→ 空格最多的人 `for_sale`（Owentank 只在空格最多时）；非装备 → 空格最多的人；空格并列的优先顺序；等级不够；后缀按名字不同判断（1729 不算后缀）；后缀拾取绑定给现分数低的；装备绑定后缀按类型对照，对照给的人不是候选人时给候选人里现分数最低的、再按优先顺序；对照里没有的类型不按后缀名猜属性；11.4：蓝色拾取绑定和品质 / 绑定读不到的 → `manual`，不给 Owentank。
- `runner.py`：3.2 每个条件拿掉一个就不开始；3.3 A 类每一条零调用（**"战斗开始那个 tick loot+ 零调用"**、大撤退、travel hold / released / fight / error、让位、longmove start 不停人）；B 类每一条只停 loot+ 正在派去走的非主力、走 `call_now`；A、B 同时成立按 A；Y1 ~ Y4 各一个；**"陪走中舵手反向移动主力"→ Y2 让位、不再补发**；Y3 用 `logs/decide_<m>.jsonl` 的动作历史（`action` 为 null 的轮次不打断 follow；守护发 follow 的那一轮落在两次 tick 之间也记得到；日志换文件后从新文件开头读）；让位时零调用（包括 item_info）；`run` 清掉 Y2–Y4、不清别人的 Y1（同一个 by 解除）；**假 Live 退避时 looter.tick 不阻塞**（tick 用时约 0，没有 sleep）、**不按旧 view 发命令**（被 pace 挡住的调用下一个 tick 按新记录重新判断，期间开打就零调用）；1.5 秒预算；**退避开着、第一次 move_to 抛 OSError：tick 不 sleep、不重发**，下一个 tick 按新记录重新判断；`call_once` 抛 `Deferred` 的调用留到下一个 tick；**分步陪走**：一对 move_to 同一个 tick 发、有一个人的 pace 没到就两条都不发、主力那条失败就不发另一条、被陪的人那条推迟时下一个 tick 只补他；先到的人等、两人都到点才发下一步；3 秒只给没到的人补发同一个点；假世界里两人一路相距 ≤ 5 码、假守护不发 follow；**"30 码陪走三步不触发 Y2"**；Y2 (b) / Y3 (b) 按这一条 move_to 的目标点和预计走到的时间判断；Y4：从没看到过 can 的不算、看到过 can 之后被别人捡了才算、loot+ 让别人 loot 过之后不算；方式 2 的开始条件（只看 3.2 第 1、2、6、7 条，walker 的 3 秒 calm 一到就能开始）和拒绝原因 `main` / `fighting` / `retreat` / `travel`；方式 2 下 walker 判成 fight：loot+ 零调用（只数 loot+ 的调用），walker 的 halt 另在 longmove 的测试里断言正好一条；walker 停止 / abort 时 loot+ 按 A 类结束；退出顺序（`looter.stop("exit", halt=True)` → walker 的 `stop_or_abort` → flush；控制台退出按真实顺序：带 `exit` 的 `request_stop` → 一个 tick → `shutdown`，loot+ 派出去的人被停下，12.6）；`start_run` 每种拒绝原因一条测试（walker 照旧自己捡）；walker 等满 `loot_max_s` + 5 秒自己结束；loot+ 变 off / 出错时结束当前轮、walker 看到 `how`；连续出错 3 次变 off、改别的键不恢复、改 `mode` 或重启恢复；11.4：配置 `live` 时蓝色拾取绑定的分配仍是 `dryrun`、原因在日志里，绿色分配和普通拾取不受影响；包满不派、换人、跳过、都满时 `need_vendor` 和它的结束；`NeverDestroy` 拒绝 `destroy_item`（三种发法），源码里只有 `FORBIDDEN_TOOLS` 那一行有这个工具名，三种模式下包满也零 `destroy_item`（msg_6391c15f140f）；`off` 零调用且 longmove 拾取事件逐个不变；`dryrun` 零调用；中途关开关；mode 变化重读；模块 2 输出接受 5 秒；corpse_request.json 开始时写、结束时 until 改成现在。
- `longmove/live.py`：`call_once`：退避中 pace 没到就抛 `Deferred`，不 sleep、不发、不记 `sent_t`；M 的锁被别的线程占着时也是 `Deferred`；能发时记 `sent_t`、只发一次；回答丢了（`OSError`、`McpError` 各一条）不重发、丢掉会话、抛带 `lost` 的 `GameError`；回"忙"不重发。`_send` 的重发：第一次回答丢了、重发等间隔时，另一个线程的 `call_now` 立刻发出（review-lows1-followup-20261209 第 1 条要的测试）；重发前在锁外等，进锁后 `pace_wait > 0` 就放开锁回去再等；不退避时一次都不等；longmove 原有的测试全过。
- 采集器：窗口关时记录逐字节不变（除了时间）；窗口开时尸体不进 mobs、每人的 can / looted 正确、只从 corpse_view 的 look 算；`corpse_view` 标记；窗口只在 `self.fighting` 为空时生效（读不到的人算在打），开打下一轮恢复 alive；满 40 后按队员交替、新窗口重置；corpse_request.json（until 在未来才算、`loot_window_s` 为 0 不算、坏文件当没有、最多文件修改时间 + 120 秒）；`party_sightings` 跳过 alive:false；`qlog` / `equip` / `skills` 在 EXTRA_READS / read_one / backoff_hits / 超时占位里（`qlog` 回 "Too many open files" 开始退避）；一人一轮最多一个额外读取和先后；`party_items.json` 只在有新读数时写、单人写、`t` 只记成功。
- 假世界：在 longmove 测试的 World 上加尸体（每人的 can、corpse_view）、loot 回复（remaining 的 bags_full / unique / round_robin、master_loot、rolling）、loot_assign、交水文件、守护的 decisions 文件和 `decide_<m>.jsonl`、一个按 `shared.b_follow` 的距离规则发 follow 的假守护（陪走测试用）。
- 变异检查：每条规则（`kept_kind` 的 N1 ~ N12、空格不够不派、换人、都满时 `need_vendor` 和它的结束、`NeverDestroy` 拒绝 `destroy_item`、每个停止条件、A / B 分类、每个让位迹象、pace 推迟、`call_once` 不重发、预算、分步陪走的同步、看到过 can 的基线、尸体关闭、11.4 上限、自动变 off、窗口的两条保护、5.5 第 0 ~ 8 条）改掉一行，必须有测试失败（用 longmove 那种按字节读写、finally 还原的脚本）。
- 控制台：`check.js` 每种行有格式，真实日志循环里有 `lootplus.jsonl`。
- 回放：1a 演练的计划和实际对比。
- 实地：1b 的试验（含分步陪走，8.1 的判据）和 8.1 的试验清单。

## 10. 问题和最后的决定（Supervisor msg_2dcfee364331 的 11.1、msg_87c366e22745 的 11.5）

> 2026-12-10：本节里关于清理、destroy、售价分档、`purpose`、"30 条"演练记录的决定和对照，已被开头的"设计变化"取代（Supervisor msg_6391c15f140f：loot 永远不销毁物品），只作记录。

1. 宿主放在 longmove 服务进程里，可以吗？**决定**：可以。loot+ 的 tick 单独 try/except，连续出错 3 次自己变 off（3.5）；loot+ 不在调用里等（2.2）。
2. 尸体来源：采集器战后窗口去掉 `alive: true`（0 次调用，但尸体占 look 名额），还是每轮拾取让五个人各 look 一次（约每天 2,750 次）？**决定**：采集器窗口，只在全队脱战时生效、有人开打下一轮恢复、满 40 后按队员交替；记录按队员标 `corpse_view`；窗口外由 loot+ 写 `corpse_request.json` 打开（3.6）。
3. 舵手的简报是否改成"打完怪调 `/api/loot/run`，要手动先 hold"？**决定**：是；到 1b 阶段由 Supervisor 改简报，现在不改。
4. 拾取绑定的装备拿不准时怎么办？**决定**：不按"给 Owentank"、也不"留在尸体上 60 秒等回答"：拾取绑定（任何品质）有人能用就给提升最大的，提升都 ≤ 0 给提升最大的当备用，10 % 以内给这一栏现分数低的，再按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank；没人能用的给空格最多的人拿去卖（`for_sale`），只有判断要的数据读不到才给 Owentank 写 `unsure`。蓝色及以上的拾取绑定和品质 / 绑定读不到的，铁律改之前只演练，写"待人工分配"（5.5）。
5. FFA 下只掉一份的任务材料（如 Lean Wolf Flank）先给谁？**决定**：have/need 最低的先（五个人一起交）；本体规则 wow:rule:loot 的同一条由 lizard-brain 改成同样说法，改完把规则 id 告诉 Supervisor 核对。
6. 法师 / 牧师在喝水时，为了任务物品，等 20 秒后打断喝水去捡，可以吗？**决定**：可以，只为任务物品。
7. Spider's Silk、Thick Murloc Scale 这类值钱的材料能删吗？**决定**：允许名单全部按物品缓存的售价分档：< 100 铜的按售价从低到高删；≥ 100 铜的是"可以卖"档，只在为任务物品或蓝色及以上腾格子、便宜档删完还不够时才删，汇总列"可以卖"；售价读不到不删（5.4）。
8. 让 loot+ 自己改拾取方式（重登后改回 FFA、进副本设 master、出副本改回 FFA）吗？**决定**：第三阶段开，默认关。
9. 主力陪走时模块 2 会判成"赶路"，被打时晚放开；接受，还是让模块 2 认 loot+ 的走动？**决定**：接受，演练和 1b 统计次数和延迟（`escort_hit`）。战斗时 loot+ 不再停主力（3.3）；陪走的 move_to 每条最多 10 码，被陪的人走同样的分步点、和主力同步（3.7）；按 `common/travel.py` 算最坏约 5 秒、站在分步点上被打 0 秒（Supervisor msg_14ef9eec177f 第 2 点不接受约 7 秒；msg_d9cb4599082c 接受约 5 秒，演练和 1b 统计 `escort_hit`）。
10. 白色 / 绿色的非升级装备 loot+ 不删、只报告；已完成任务剩下的任务物品也不删、交给 Supervisor 手动处理。可以吗？**决定**：可以。
11. 控制台要不要加一个"拾取：关 / 演练 / 开"的选择框，还是只改配置文件？**决定**：先只改配置文件。
12. 宝箱（`use_object`）、开蚌壳腾格子要不要也做？**决定**：不在这次范围。

## 附录 A：改动一览（写代码时）

| 文件 | 改动 |
|---|---|
| `lootplus/*`（新） | 见 2.2 |
| `lootplus/config.json`（新） | 开关和阈值（含 `loot_method`，12.6）；原来的 `materials.json`、`bag_sizes.json` 随清理删除（msg_6391c15f140f） |
| `data/lootplus/items.json`、`drops.json`、`corpse_request.json`（运行时生成） | 物品属性缓存；怪 → 掉落物品（每种怪还有 `_learn`：学习期的 `misses`、结束时的 `open`、重开时的 `reopened`，5.2）；尸体窗口请求（单写者 loot+） |
| `longmove/__main__.py` | 建 `Looter`，主循环里 `looter.tick()`；退出时（`finally` 调 `shutdown`）先 `looter.stop("exit", halt=True)`，再 `stop_or_abort(walker, …)`，再 `flush_danger` / `flush_notify`（2.2） |
| `longmove/engine.py` | `Walker._loot_begin`：`longmove_delegate` 开着时调 `looter.start_run`，不接受就照旧自己捡（`loot_scan` 带 `lootplus_refused`）；接受就等待，每个 tick 看 `looter.run_done`，自己按 `loot_max_s` + 5 秒结束等待；`Walker.start` 先 `looter.stop("longmove start")`（不停人）；等 loot+ 时暂停分支判成 fight / retreat / transport 就 `looter.stop("longmove pause: …")` 并结束等待（walker 自己的 `_halt_main` 照旧），停止 / abort 时 `looter.stop("longmove stop")`（3.1 第 2 条）；`request_stop(exit=True)`（控制台退出 / 一键停止全部 / 结束全部）：`_stop` 先 `looter.stop("exit", halt=True)` 再停主力，walker 没在走时下一个 tick 也这样停 loot+ 自己的一轮（12.6） |
| `longmove/http.py` | 转发 `/api/loot*`；`POST /api/longmove/stop` 收 `exit`（布尔，12.6） |
| `longmove/live.py` | `Live.record()`：原始快照记录；**`Live.call_once(m, tool, **args)` 和异常 `live.Deferred`**（不重发、不等间隔：锁拿不到或 pace 没到就抛 `Deferred`，不 sleep；回答丢了不重发，抛带 `lost` 的 `GameError`；2.2）；**`Live._send` 的重发改成在锁外等间隔**：每次发送（包括回答丢了以后的重发）都先在角色锁外等（`_pace_unlocked`），进锁后 `pace_wait > 0` 就放开锁回去再等，会话照旧只在锁里用；修掉 review-lows1-followup-20261209 的第 1 条低项（`_pace_unlocked` 来自 lows-1b 分支 f025a44，loot+ 的改动做在合并了它的版本上），补"第一次回答丢失、重发等间隔时，另一个线程的 `call_now` 立刻发出"的测试，`live.py:13`、`call_now` 的说明和 `longmove/README.md` 里"等间隔时从不拿锁"那句就成立了 |
| `collector/runner.py` | 尸体窗口（`self.fighting` 为空才生效、开打下一轮恢复、满 40 后按队员交替、新窗口重置；`LOOK_ARGS` 在窗口内去掉 `alive`）；每轮读 `data/lootplus/corpse_request.json`；`qlog` / `equip` / `skills` 读数：`EXTRA_READS`、`read_one`、`backoff_hits`、超时占位、和宽 look / NPC look / 背包共用一个跳过集合（一人一轮最多一个额外读取）；`data/party_items.json` 的写入；`collector/config.py` TUNABLES 加 `loot_window_s`、`quests_s`、`equip_s`、`skills_s`（默认 0） |
| `collector/record.py` | `members[m].corpse_view`；`corpses`（`build_record` 里，只从 corpse_view 的 look 按 viewer 记 can / looted / seen_by）；`party_sightings` 跳过 alive:false |
| `collector/sightings_http.py` | `GET /api/party_items` |
| `heal-guard-app/main.js` | `EXTRA_LOGS` 加 lootplus（7.2 的 `only`）；退出、一键停止全部、结束全部时 `longmoveStop(true)` 发 `{"exit": true}`（12.6） |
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
| `parts.loot` / `parts.gear` | live / dryrun | 各部分的上限级别；蓝色及以上拾取绑定的分配另有 11.4 的硬上限（最高 dryrun，不是配置项）。`parts.clear` 已删除（msg_6391c15f140f）：旧配置里有就写一条配置问题、忽略 |
| `set_loot_method` / `roll_answer` | false / false | 3.8、5.6（`roll_answer` 在 roll id 验证前保持关） |
| `loot_method` | `{"continent": "free_for_all", "instance": "master"}` | 队伍的拾取方式：地图 0 / 1 算 `continent`，其余算 `instance`；live 时用 loot 回复核对（12.6）。值：`free_for_all` / `round_robin` / `master` / `group` / `need_before_greed` |
| `master_looter` | `"Owentank"` | master 下的第一拾取人（尸体归他，不归 loot_owner）；live 时他的 loot 回复里有 `master_loot` 才算核对过（12.6）。写队伍里五人之一 |
| `calm_s` | 5 | 脱战多久才开始 |
| `loot_yd` / `walk_yd` / `max_dz_yd` | 30 / 30 / 5 | 尸体离主力 / 离拾取人 / 高度差 |
| `enemy_yd` / `enemy_retreat_yd` / `line_yd` | 20 / 40 / 12 | 不惊动活怪（精英两倍） |
| `reach_yd` / `resend_s` / `corpse_s` / `run_max_s` | 4 / 3 / 12 / 60 | 走位和时间 |
| `escort_yd` | 4 | Owenheal / Owenfrost 去离主力这么远以外的尸体时分步陪走（3.7） |
| `escort_step_yd` | 10 | 分步陪走每一步多远（主力和被陪的人走同一个分步点，3.7；战斗时晚放开最坏约 5 秒） |
| `tick_budget_s` | 1.5 | 一个 tick 里发调用的时间预算（每个调用之前查，一个 tick 最长 1.5 秒加一次调用；2.2） |
| `corpse_wait_s` | 5 | 按请求打开窗口后等尸体数据的最长时间（3.6） |
| `min_free` | 2 | 第一拾取人要的空格 |
| `drink_wait_s` | 20 | 等喝水的人 |
| `yield_s` / `hand_yield_s` / `hold_max_s` | 30 / 120 / 900 | 让位 |
| `y3_end_still` / `y3_regroup` | false / false | small-10（3.4）：Y3 在被移动的人从让位开始站住 3 秒后结束（读得到他的记录覆盖这 3 秒；`yield_s` 是上限）/ 战后脱战 10 秒内结束在主力 10 码内的移动算归队，不算 Y3 (a) |
| `auto_retry_after_yield` | false | small-10 第 3 项（3.2、3.4）：被 Y2 / Y3 停下的自动轮在让位结束后 `corpse_s` 秒内再开，一场战斗最多 2 次；Y4 之后不重试，hold 拿掉待开的重试 |
| ~~`quest_fresh_s`、`dryrun_fresh_s`、`destroy_max_run` / `destroy_max_day`、`cheap_copper`、`recheck_max_s`、`keep_ids`~~ | — | 已删除（清理删除，msg_6391c15f140f）；旧配置里有就写一条配置问题、忽略 |
| `min_gain` | 0.5 | 非拾取绑定的 `upgrade` / `spare` 分界（5.5 第 5 条，不改变收方）；拾取绑定不看它，`min_gain_bop` 已删掉 |
| `tie_pct` | 10 | 装备分配的平局组：提升和第一名相差在第一名提升的这么多 % 以内（5.5 第 4 条） |
| `quests_max_age_s` / `bags_max_age_s` | 1200 / 300 | 任务日志超过这么久当"需要不知道"（5.2）；空格读数超过这么久当"不知道"（5.3） |

`collector/config.json` 新加的（TUNABLES，默认 0 = 关）：`loot_window_s`（loot+ 至少是 dryrun 时设 90）、`quests_s`（600）、`equip_s`（1800）、`skills_s`（21600）。

## 11. Supervisor 的决定和改动（msg_2dcfee364331，2026-12-09 06:05 UTC）

> 2026-12-10：本节里关于清理、destroy、售价分档、`purpose`、"30 条"演练记录的决定和对照，已被开头的"设计变化"取代（Supervisor msg_6391c15f140f：loot 永远不销毁物品），只作记录。

> 本节是决定记录，**已并入正文**（0 节、2 ~ 10 节、附录 A / B；对照见第 12 节）；写代码只照正文。审查之后的决定（11.5 ~ 11.7、第 12 节）在个别地方比本节更细，正文已经按它们写：例如 11.1 第 4 条"读不到数据给 Owentank"对品质 / 绑定读不到的物品改成按 11.4 上限处理（不给 Owentank，写"待人工分配"），"随机后缀的拾取绑定按类型对照"改成"给这一栏现在分数低的人"（5.5 第 7 条）。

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
- 第 2 点：陪走的主力每条 move_to 最多 10 码（`escort_step_yd`）、3 秒补发，战斗时晚放开最坏约 3 秒，不接受约 7 秒（3.3、3.7）。复审后：被陪的人和主力同步走分步点，晚放开按 `common/travel.py` 写实为最坏约 5 秒（11.7）。
- 第 3 点：没人能用的非双手装备也给空格最多的人拿去卖，标 `for_sale`（5.5 第 4–6 条）。
- 第 4 点：destroy_item 的实地试验先不做；Supervisor 找用户改铁律时一起请他同意用两个灰色物品试（8.1）。
- 第 5 点：铁律改之前，蓝色及以上的拾取绑定只报"待人工分配"，代价由 Supervisor 向用户说明（5.5 第 0 条）。
- worker 按最小解释定的细节（12.2 第 4–7、10、11 条）交复审确认。

### 11.7 复审后的决定（Supervisor msg_d9cb4599082c，已并入正文）

- 复审 review-lootplus-design-followup-20261209（NEEDS_CHANGES：0 高、4 中、11 低）：**不再做第三次设计审查**；4 条中按下面的改法直接改进正文，11 条低也改；改完就写代码，代码审查时按 12.3 逐条核对。
- 中 1（`Live.call` 的重发在退避中睡）：loot+ 用新加的 `Live.call_once`（不重发、不等间隔，pace 没到抛 `live.Deferred`，不 sleep；回答丢了交给下一个 tick 按新记录决定），自己用 `pace_wait` 推到下一个 tick；退避中不清理。`Live._send` 的重发改成在锁外等间隔，同时修掉 review-lows1-followup-20261209 的第 1 条低项（2.2、附录 A）。
- 中 2（分步陪走触发 Y2 (b) / Y3 (b)）：让位迹象按 loot+ 这一条 move_to 的目标点判断（陪走时是分步点，不陪走的拾取人是尸体），不按尸体（3.4）。
- 中 3（缺"看到过 can"的基线）：第一拾取人只从看到 can 的人里选；Y4 只认"看到过 can、现在没有了（或 looted:true）"，从没看到过的不算（3.4、5.2）。
- 中 4（蓝色拾取绑定经"之后的人"漏过 11.4）：剩余里有已知蓝色及以上拾取绑定、或品质 / 绑定读不到的物品时，这具尸体对所有人关闭（包括为任务份额派的人），写 `manual`"待人工分配"；这是 Supervisor 已接受的决定（msg_7de0ed53b6b9），代价（这具尸体上别人的任务份额拿不到）写进正文（5.2）。
- 低项里的决定：陪走战斗时晚放开按 `common/travel.py` 写实为最坏约 5 秒，接受，演练时统计 `escort_hit`（3.7）；被陪的人（Owenheal / Owenfrost）走和主力同样的分步点、同一个 tick 发，到最后一步才都走到尸体，守护的 follow 不会被触发（3.7）；分步点试验改到 1b 做，写日志行和判据（7.1、8.1）；便宜档按单价（每件售价）从低到高、同价按整叠总价低的先、再按 id，**需要 Supervisor 最后确认**（不因此停下，12.4）；12.2 第 4、5、11 条的三处小空按 5.5 第 3、4、7 条补上（三人以上平局组、取 2 位小数、后缀对照的人不是候选人时的去向）；其余低项按复审的修法改（12.3）。

## 12. 审查修改对照（review-lootplus-design-20261209；复审 review-lootplus-design-followup-20261209 见 12.3、12.4）

> 2026-12-10：本节里关于清理、destroy、售价分档、`purpose`、"30 条"演练记录的决定和对照，已被开头的"设计变化"取代（Supervisor msg_6391c15f140f：loot 永远不销毁物品），只作记录。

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
2. **战斗时不停人以后，陪走的"晚放开"上限变长**（**已定**，第 2 点：陪走 move_to 每条最多 10 码、3 秒补发，最坏约 3 秒，不接受 7 秒；3.7）：11.1 第 9 条接受的是"最多晚 3 秒"，那是按 loot+ 一看到有人被打就停主力估的；按第 1 条（战斗零调用）主力会把这次 move_to 走完（最多 30 码，约 4 秒）或被自己守护的命令顶掉，最多约 7 秒。文档照第 1 条写，演练统计 `escort_hit`（3.7）。复审后按 `common/travel.py` 写实为最坏约 5 秒、被陪的人和主力同步走分步点（11.7、12.3 第 5、7 条）。
3. **非双手的"没人能用"装备仍给 Owentank**（**已定**，第 3 点：也给空格最多的人拿去卖，标 `for_sale`；5.5 第 6 条）：决定只把双手武器和非装备改成给空格最多的人；拾取绑定没人能用（11.1 第 4 条）和装备绑定没人能用（原 5.5 第 6 条）还是给 Owentank，而他是包最满的人（审查第 18 条的另一半）。
4. **装备绑定的随机后缀**（我按最小解释写的）：决定只改了拾取绑定的后缀；装备绑定沿用原来的类型对照（布 / 皮 / 锁甲 / 盾），对照里没有的类型（项链、戒指、披风、饰品、武器）暂按拾取绑定后缀的规则给。审查建议的"后缀名 → 属性表打分"没有采用。（**复审确认，已补**：对照给的人不是候选人时，给候选人里该栏位现分数最低的、再按优先顺序；5.5 第 7 条。）
5. **提升都 ≤ 0 时的 10 % 平局**（我按最小解释写的）：基数取"两人中较大的提升"的绝对值；较大的提升正好是 0 时只有完全相等才算平。（**复审确认，已补**：三人以上按提升从高到低排，和第一名在 10 % 以内的都算平局组，组内按现分数低的、再按优先顺序；比较前取 2 位小数；5.5 第 3、4 条。）
6. **"开关关掉"包括改成 dryrun**（我按最小解释写的）：`mode` 或 `parts.loot` 改得低于 live 都按 B 类停人（这一下是 live 那一轮的收尾，之后 dryrun 零调用）。（复审确认。）
7. **`run` 和自己的 hold**（我按最小解释写的）："不清别人的 Y1"写成：请求的 `by` 和 hold 的 `by` 相同时同时解除，不同或没写 `by` 时拒绝。（复审确认。）
8. **destroy 的实地试验本身就是 destroy_item**（**已定**，第 4 点：先不做，Supervisor 找用户改铁律时一起请他同意用两个灰色物品试；8.1）：按铁律，这次试验也要用户明确同意后才做；文档写成用两个灰色物品，什么结果都不会删掉灰色以外的东西。
9. **铁律之下蓝色拾取绑定留在尸体上**（**已定**，第 5 点：铁律改之前只报"待人工分配"，代价由 Supervisor 向用户说明）：第 3 阶段 master loot 下"待人工分配"的物品要有人及时在游戏里分；队伍走开或尸体消失就没了。文档只能做到马上报告（`manual` 进控制台和 `GET /api/loot`）。
10. **非拾取绑定提升都不过 `min_gain` 时**（我按最小解释写的）：沿用原 5.5 第 6 条"提升很小也给"，给候选人里提升最大的、标 `spare`，`min_gain` 只决定标 `upgrade` 还是 `spare`。（复审确认；5.5 第 5 条已直接写明"不改变收方"。）
11. **几个新数**（我定的参数，可改）：`corpse_wait_s` 5 秒；Y2 (b) / Y3 (b) 的"停在目标外"用两份记录之间移动 < 0.5 码；corpse_request 的 until 最多算到文件修改时间 + 120 秒；便宜档同价时整叠总价低的先、再按 id。（复审确认；"停在目标外"改成对这一条 move_to 的目标点、并且过了预计走到的时间才算，3.4；便宜档按单价排，要 Supervisor 最后确认，12.4。）

### 12.3 复审修改对照（review-lootplus-design-followup-20261209，Supervisor msg_d9cb4599082c）

| # | 复审意见 | 改在哪 | 怎么改的 |
|---|---|---|---|
| 1 中 | `Live.call` 的重发在退避中睡 | 0 节第 1、6 条；2.2；5.1；5.4 步骤 1、4；6（峰值）；7.1 `skip` / `stats`；7.4；9（runner、`longmove/live.py`）；11.7；附录 A `longmove/live.py`；附录 B `tick_budget_s` | 普通调用改走新加的 `Live.call_once`：锁拿不到或 pace 没到就抛 `live.Deferred`，不 sleep、不发、不记 `sent_t`；回答丢了不重发，抛带 `lost` 的 `GameError`，下一个 tick 按新记录决定；loot+ 发之前自己先看 `pace_wait`；"一个 tick 不超过约 1.5 秒"改成"1.5 秒加最多一次调用"；退避中不清理（skip `backoff`），核对之后 destroy 被 `Deferred` 就结束这次清理；`Live._send` 的重发改成在锁外等间隔（同时修掉 review-lows1-followup-20261209 第 1 条）；测试：退避开着、第一次 move_to 抛 OSError，tick 不 sleep、不重发 |
| 2 中 | 分步陪走触发 Y2 (b)，loot+ 对自己让位 | 0 节第 3 条；3.4（记下的东西、Y2 (b)、Y3 (b)）；3.7；9 | Y2 (b) / Y3 (b) 按 loot+ 发给这个人的**这一条 move_to 的目标点** T 判断（陪走时是分步点；最后一步和不用陪走的拾取人是尸体），每发一条新的就重新算；"停在目标外"要过了预计走到的时间（距离 ÷ 7 码/秒 + 1 秒）才算；先到分步点等人的主力离 T ≤ 2 码，不算；测试"30 码陪走三步不触发 Y2" |
| 3 中 | Y4 和第一拾取人缺"看到过 can"的基线 | 0 节第 3、5 条；3.4（基线、Y4）；5.1；5.2 第一拾取人；9 | loot+ 记每人每具尸体"看到过 can"（他自己 corpse_view 为 true 的记录里）和 loot+ 让人调 loot 的时间；没有 loot_owner 时第一拾取人只从看到 can 的人里选；Y4 只认"看到过 can、之后 loot+ 没让任何人 loot 它、现在 corpse_view 为 true 的记录里没有 can 或 looted:true"，从没看到过 can 的不算；测试用复审的野兽场景 |
| 4 中 | 蓝色拾取绑定经"之后的人"漏过 11.4 | 0 节第 5 条；5.2；5.3 bags_full 第 2 条；7.1 `manual` / `skip`；7.4；9；11.7 | 剩余里有已知蓝色及以上拾取绑定、或品质 / 绑定读不到的物品：**这具尸体对所有人关闭**（之后的人包括为任务份额去的、为剩余派的人、回 bags_full 的人都不派），写 `manual` 并列出放弃的任务份额；剩余物品的 item_info 回来之前先不派；代价（别人的任务份额拿不到）写进 5.2；Supervisor msg_7de0ed53b6b9 已接受 |
| 5 低 | 陪走时拾取人和主力分开，守护的 follow 把人拉回去 | 2.2（一对 move_to 算一组）；3.7 分步陪走第 1–7 条和"为什么守护的 follow 不会被触发"；5.1；9 | 被陪的人走和主力同一个分步点 P_k；同一个 tick 先主力后被陪的人发，pace 和预算一起判断，主力那条失败就不发另一条，被陪的人那条推迟就下一个 tick 只补他；两人都到点（≤ 2 码）才发下一步，先到的人等，3 秒只给没到的人补发同一个点；最后一步两人都去尸体；开始时被陪的人离主力 > 10 码先不发；按 `shared.py` 的 follow 规则写明为什么守护不会发 follow |
| 6 低 | 8.1 的分步点试验不够 | 7.1 `escort` 行、`stats`；8（1b 行）；8.1；9 | 试验只在 1b 做（1a 零调用）；每一步一行 `escort`（分步点、发出时刻、之后两份记录里两人的位置和距离、到点时刻、守护有没有发 follow、有没有触发 Y2 / Y3、partial）；判据：发出 3 秒后主力离点 > 3 码的步数超过 20 % 就改用轨迹 / `path_plan` 上的点；一步里两人相距 > 5 码的记录超过 10 %、或守护发过 follow 就查同步规则；陪走触发过一次 Y2 / Y3 就查判断条件；改之前都再审 |
| 7 低 | "最坏约 3 秒"偏乐观 | 3.7 已知副作用；10 第 9 条；附录 B `escort_step_yd`；11.7；12.2 第 2 条 | 按 `common/travel.py` 写实：刚发出一步时被打最坏约 5 秒，站在分步点上被打 0 秒；Supervisor 接受（msg_d9cb4599082c），`escort_hit` 照统计 |
| 8 低 | 第 6 节没算分步陪走 | 0 节第 8 条；6 | 拾取三行按"步数 = ⌈主力离尸体的距离 ÷ 10 码⌉（平均约 2.2），每步主力和被陪的人各一条 move_to"重算：合计约 6,095 → 约 6,650 次/天（0.6 %），变化说明补了一句 |
| 9 低 | 方式 2 的开始条件和 walker 的暂停分支 | 3.1 第 2 条；3.3（A 类、"为什么战斗、撤退时不停人"）；7.1 `refuse`；7.4；9；附录 A `longmove/engine.py` | 方式 2 只看 3.2 第 1、2、6、7 条（第 8 条接受以后判断），calm、撤退、travel 以 walker 为准（按 walker 的 3 秒）；拒绝原因加 `main` / `fighting` / `retreat` / `travel`；walker 暂停 / 停止 / abort 时 loot+ 按 A 类结束；3.3 那句按 `engine.py` 改准（暂停分支只停主力、不停拾取人；travel 是 hold 时由 `_loot_tick` 的 attacked 分支结束，谁都不停）；"战斗开始那个 tick 零调用"只数 loot+ 的调用，walker 的 halt 另测 |
| 10 低 | "尸体不见了"在没人有 corpse_view 的轮次空成立 | 3.6；7.4；9 | 一份记录要至少有一个离尸体 ≤ `loot_yd`、corpse_view 为 true 的队员才计数；没有的不计数、也不清零 |
| 11 低 | purpose、bags_full 第 2 条的主语、便宜档的排序 | 0 节第 6 条；5.2（之后的人的 purpose）；5.3（purpose、bags_full 第 2、3 条）；5.4 分档表；9；附录 B `cheap_copper`；12.4 | `quest` 只在掉落表或 remaining 能证明时用，其余 `other`；bags_full 的主语改成"回 bags_full 的那个人"（第 2 条同时按中 4 关闭尸体，他也不再捡）；便宜档按单价从低到高、同价整叠总价低的先、再按 id，要 Supervisor 最后确认 |
| 12 低 | 5.5 的三处小空 | 0 节第 7 条；5.5 第 3、4、5、7 条；9；12.2 第 4、5 条 | 平局组 = 按提升从高到低排、和第一名相差在第一名提升的 10 % 以内的全部候选人，组内现分数最低、再按优先顺序；比较前提升和现分数取 2 位小数；装备绑定后缀的对照给的人不是候选人时，给候选人里该栏位现分数最低的、再按优先顺序；非拾取绑定也用同样的平局规则 |
| 13 低 | master_loot 的名字带不带后缀没验证 | 5.5 第 7 条；8.1（第三阶段） | 写明是没验证的假设；8.1 加第三阶段试验（比 master_loot 的 `name`、item_info 的底子名字、拾取后的 `suffix`），对不上就改用后缀 id 或当后缀处理，再审 |
| 14 低 | 退出时的停人顺序 | 2.2 宿主；7.4；9；附录 A `longmove/__main__.py` | 放在 `stop_or_abort` 之后、flush 之前；写明是尽力而为（一次 `call_now` 最长约 5 秒，控制台约 3 秒后杀进程） |
| 15 低 | Y3 的动作历史会漏轮 | 2.2 读；3.4（记下的东西）；9 | 改读 `logs/decide_<m>.jsonl`：每个 tick 从上次的字节位置读新行，记有 `action` 的行；换文件从头读，启动时从文件尾开始；不再用 decisions 文件 |

另外按复审对 12.2 的确认：5.5 第 5 条直接写明 `min_gain` 不改变收方；12.2 第 4–7、10、11 条标了复审的结论。

### 12.4 代码要跟着改的点

**纯函数分支 `lootplus-core`（d8563f2，照的是 11 节批准时的旧正文）**

| 文件 / 函数 | 现在的代码 | 照正文改成 |
|---|---|---|
| `gear.py` 的 `FOR_SALE_SLOTS`、`assign` 里没有候选人的分支 | 只有双手武器（`FOR_SALE_SLOTS = ("two_hand",)`）给空格最多的人 `for_sale`；其他没人能用的装备留给 Owentank（`bop_nobody` / `nobody`，拾取绑定还标 `unsure`） | 没人能用的装备（任何栏位、任何绑定）都给空格最多的人，标 `for_sale`、不标 `unsure`；只有判断要的数据读不到才给 Owentank 写 `unsure`（5.5 第 4、6 条；msg_14ef9eec177f 第 3 点） |
| `gear.pick` | 平局组用 `gain ≥ top − abs(top) × tie_pct / 100 − 1e-9`，现分数按原值比 | 提升和现分数先取 2 位小数（`round(x, 2)`）再比，去掉 `1e-9`；组的定义不变（以第一名的提升为基数，三人以上同一组），组内现分数最低、再按 `ORDER`（5.5 第 3、4 条） |
| `gear.assign` 的装备绑定 / 不绑定 | 装备绑定用 `gain > 0` 分 upgrade / spare、平局用 0 %；不绑定的没人超过 `min_gain` 就 `for_sale` 给空格最多的人 | 两种一样：收方 = 全部候选人里提升最大的（平局用 `tie_pct` 10 %），提升 > `min_gain` 标 `upgrade`、否则 `spare`；`min_gain` 不改变收方（5.5 第 5 条） |
| `gear.suffix_owner` 和 `assign` 的装备绑定后缀 | 对照外的类型按后缀名猜主属性（`SUFFIX_STAT` / `STAT_OWNER`）；对照给的人不是候选人时落到按提升选 | 不按后缀名猜属性；对照外的类型、对照给的人不是候选人，都用 `lower_slot`（候选人里该栏位现分数最低，再按 `ORDER`；5.5 第 7 条） |
| `plan.first_looter` | 规则 2、3 只排除"看到尸体但没有 can"的人（`_sees_nothing`），没看到这具尸体的人也会被选上 | 没有 loot_owner 时只从 `corpse["can"]` 里的人选（`can` 只来自 corpse_view 为 true 的 look，3.6）；规则 1 不变（5.2） |
| `plan.after_looters` | 尸体关闭已经做了（`capped_left`），但 `manual` 的 `suggest` 是 None、不列放弃的份额；之后的人 `quest=bool(需要)` | 关闭时 `manual` 带建议给谁（按 5.5 算）和放弃的任务份额（看到 can、"需要"非空的人，加上掉落表能对上的物品）；剩余物品的品质 / 绑定还在等 item_info 时返回"等"、先不派；之后的人的 purpose：掉落表里这个 entry 掉过他需要的物品、或第一拾取人的 remaining 里有他需要的物品才是 `quest`，否则 `other`（5.2、5.3） |
| `bags.PURPOSES`、`purpose_of`、`clear_plan` 的默认值 | `("loot", "quest", "blue")`，默认 `"loot"` | `"loot"` 改名 `"other"`（正文的叫法）；`blue` 只给非拾取绑定的蓝色（有蓝色拾取绑定的尸体已经关闭） |
| `bags._key` | `(单价, id, 容器, 格子)` | `(单价, 单价 × 数量, id, 容器, 格子)`（5.4） |
| `config.py` | 没有 `dryrun_fresh_s`；键名是 `valuable_copper`、`clear_inputs_max_age_s`；没有 `escort_step_yd`、`tick_budget_s`、`corpse_wait_s` | 加 `dryrun_fresh_s` 600：演练的 destroy 记录带"计不计进 30 条"，每份输入都 ≤ 600 秒才计（`bags.clear_plan` 的输出跟着加一个字段）；键名照附录 B 改成 `cheap_copper`、`quest_fresh_s`；加 `escort_step_yd` 10、`tick_budget_s` 1.5、`corpse_wait_s` 5 |
| `plan.py`（新加的纯函数） | 没有 | 分步点 P_k（从主力位置朝尸体取 ≤ 10 码、z 插值、≤ 10 码时就是尸体）和"到点"（≤ 2 码）；Y2 (b) / Y3 (b) 的偏离判断（目标点 T、预计走到的时间、两份记录）；"尸体不见了"的计数（3.4、3.6、3.7）；都带测试和变异 |
| `README.md`、`tests/`、`tests/mutations.py` | 照旧正文写的（例如"装备绑定：提升最大的（没有提升也给）""没人能用给 Owentank"） | 跟着上面几条改；补第 9 节新加的用例和变异 |

**还没写的部分（照正文写）**

- `longmove/live.py`：`Live.call_once` 和 `live.Deferred`；`_send` 的重发改成在锁外等间隔，并补"第一次回答丢失、重发等间隔时，另一个线程的 `call_now` 立刻发出"的测试（附录 A；做在合并了 lows-1b `_pace_unlocked` 的版本上）。
- `lootplus/runner.py`：普通调用只用 `call_once`，先看 `pace_wait`，`Deferred` 留到下一个 tick，`lost` 不重发；预算每个调用之前查，两组例外（destroy 和它的核对、陪走的一对 move_to）；退避中不清理；分步陪走的同步（3.7 第 1–7 条）、`escort` 行和 `stats` 的陪走计数；每人最后一条 move_to 的目标点 T，Y2 (b) / Y3 (b) 按 T；Y3 的动作历史读 `logs/decide_<m>.jsonl`；"看到过 can"的基线和 Y4；"尸体不见了"的计数；尸体关闭（之后的人、为剩余派的人、回 bags_full 的人都不派，写 `manual`）；方式 2 的 `start_run` 开始条件和拒绝原因（`main` / `fighting` / `retreat` / `travel`）；`stop("longmove pause: …")` / `stop("longmove stop")` 按 A 类。
- `lootplus/http.py`：没有新接口；`/api/loot/run` 的拒绝原因多了 `main`。
- `longmove/engine.py`：委托等待中，暂停分支、停止和 abort 都调 `looter.stop(…)`（walker 自己的 `_halt_main` 照旧），见附录 A。
- `longmove/__main__.py`：退出顺序（`stop_or_abort` → `looter.stop("exit", halt=True)` → flush）。
- `heal-guard-app`：`escort` 行不进 `only`；`formatLoot` 和 `check.js` 的手写用例加 `escort` 行，`manual` 行显示放弃的任务份额。
- **要 Supervisor 最后确认的一点**：便宜档按单价（每件售价）从低到高排，同价按整叠总价低的先、再按 id（复审第 11 条：一叠 20 个 Light Leather 会排在一个 Fist-sized Spinneret 前面，和"金币紧"的理由相反）。代码先照单价写，不因为这一点停下；Supervisor 改成按整叠总价，只改 `bags._key` 和对应测试。

### 12.5 第 0 阶段实现后的记录契约（lootplus-p0 b64ff10，review-lootplus-p0-20261209 修改轮；3.6、第 4 节以本节为准）

1. **交替**（3.6）：按每个队员算。某人去掉 alive 的 look 满 40，他下一轮带 alive，之后一轮去掉、一轮带上；交替中某一轮去掉 alive 回来不满 40，就恢复每轮去掉；窗口一关就重置，下一个窗口所有人从每轮去掉开始。
2. **死掉的 NPC**（3.6）：任何 reaction 的死 NPC（敌对的也算）都进 `corpses`，玩家不进。
3. **记录契约**（3.6、第 4 节）：
   - `loot_window_s` > 0 时**每份记录**的每个队员都有 `corpse_view`（窗口外是 false）和 `look_full`（这一轮他的 look 回来满 40 个，带不带 alive 都算；读不到或超时是 false）；窗口开着的轮另有 `corpses`（可能是 `[]`）和 `loot_window`（`{until, by, why, alternating}`，`by` 是 `["fight"]`、`["request"]` 或两者）。
   - `loot_window_s` 为 0 时这些键都没有，记录和以前逐字节相同。**没有 `corpse_view` 键只表示旧版本采集器或 `loot_window_s` 为 0**（这时 loot+ 走后备）；有键但全是 false 表示窗口没开，按请求的轮先写 `corpse_request.json` 等窗口开。
   - 3.7 的活怪检查：这份记录里有人 `look_full` 为 true 时，`mobs` 可能缺远处的怪，检查按"周围可能有怪"保守处理，等下一份。
   - 第 4 节"snapshot.json 只多 corpses 和每人一个 corpse_view"改成：只在 `loot_window_s` > 0 时多 `corpse_view`、`look_full`、`corpses`、`loot_window`。
4. **按请求开窗**：until 截到文件修改时间 + 120 秒；文件重写（修改时间变了）就是新请求；采集器重启不重新计时；读时碰上替换（PermissionError）沿用上次的请求，下一轮再读。
5. **`data/party_items.json`**（第 4 节）：
   - 读到新数据**或读失败**时写；一轮只试一次、不睡，被占着时 30 秒后再试，期间数据留在内存（`/api/party_items` 照样是新的）。
   - 读失败时那一节沿用上次的读数和 `t`，另加 `err_t` / `error`；从没读成功过的一节是 `{t: null, err_t, error}`；包裹读数失败也记在 `inventory` 一节。
   - 比第 4 节的 schema 多的字段：顶层 `ts` / `time` / `every_s`，物品的 `name`，inventory 的 `total`，容器的 `free` / `name`。
6. **新读数的重试**（第 4 节）：回了错误或回复不能用，等一个周期；没发出去（这个人前面的调用失败了）或超时，`min(周期, 60)` 秒后再试。真超时时这个人整轮算超时，look 也作废（记录里 `ok: false`），不只是这次额外读取。
7. **耗时初值**（8.1）：审查从旧 teamfight 日志量到 `quest_log` 最慢 401 ms、`equipment` 172 ms、`skills` 148 ms，写在 `collector/README.md`，作为第 0 阶段实地测量的对照。
8. **8771 查 Host**（第 4 节、7.2、附录 A）：8771 上所有接口只接受 Host `127.0.0.1:<port>` / `localhost:<port>`，其余 403（用计算机名或局域网 IP 访问会被拒）。控制台里采集器自己的行（`items_error` / `recovered`、统计行的 `items` / `loot_window`、设置行和启动行的四个新开关）在第 0 阶段已经做了；lootplus 自己的行在 runner 那一批做。
9. **3.6 代价段**：演练时看统计行的 `loot_window.full` 和记录里的 `look_full`，代替 `count_full`。

### 12.6 1a 演练后的修改（Supervisor msg_2aae0b91473f、msg_ab00ff1adf06、msg_bba252347100；复审 review-lootplus-code-followup-20261209）

1a 演练（`mode: dryrun`，主工作树 `logs/lootplus.jsonl`，2026-12-09 13:07 起，Stranglethorn）里每一具尸体都有 `loot_owner`，可队伍用的是 FFA：look 里的 `loot_owner` 是"打第一下的人"，FFA 下也有。到 14:28 一共 16 轮：16 次 `start` 行的 `method` 都是 `not_free_for_all`，19 次 `corpse` 行都是 `rule: owner`（13 次是包满的 Owentank）；25 条演练 `destroy` 行（Owentank 22、Owenfrost 3）都是为 loot_owner 腾格子，而 Owenlight / Owenheal / Owenblade 有空格。下表的改动已经写进代码，本节和 3.3、3.8、5.2、5.3 不一致时以本节为准。12.3 第 14 条和 12.4 里的退出顺序是当时的记录，以 2.2 和本节为准。

| 改了哪节 | 原来 | 现在 |
|---|---|---|
| 3.8 拾取方式 | 从记录推断：有我们的 loot_owner 就算"不是 FFA" | 取 `lootplus/config.json` 的 `loot_method`（默认 `{"continent": "free_for_all", "instance": "master"}`，附录 B），按主力所在的地图：0 / 1 算 `continent`，其余（或读不到）算 `instance`。`start` 行写 `method`（配置的方式）、`method_from: "config"`、`method_place`。live 时用每份 loot 回复核对：有 `master_loot` → master，有 `rolling` → group，`remaining` 有 `round_robin` → round robin。和这一轮的方式不一致就写 `method` 警告行（`why`、`method` 回复的方式、`config` 配置的方式、`place`），这一轮之后按回复的方式办（来源记为 `reply`）：还没出发的第一拾取人按新方式重选，已经在走的照旧（loot 被拒就照常换人）。**loot_owner 不再用来推断拾取方式** |
| 5.2 第一拾取人 | 有 loot_owner 就是他，不看 can | **FFA 下不看 loot_owner**：只从看到 can 的人里选，再按 5.2 的规则（任务物品的掉落表 → 最近的，Owentank / Owenlight / Owenblade 优先），每条规则都先看空格（下一行）。group / round robin / master 下 loot_owner 才是第一拾取人（尸体是他的）；换第一拾取人（7.4）时 loot_owner 已经试过，这具尸体就关闭（别人捡不了） |
| 5.3 空格不够 | 第一拾取人空格不够：先清理（铁律下只演练，不腾出格子），再换人；规则 2（任务物品）不看空格 | **先换人再清理**。FFA 下选第一拾取人时，每条规则依次在三档里找：空格够（读得到、≥ `min_free`）的人，空格读不到的人（也不用清理，和原来一样直接去），空格不够的人；只有前两档都没人（没有看得到 can、不用清理的人）时才选空格不够的人，为他清理这具尸体（purpose 照旧）。到尸体前他的空格不够了（loot+ 之前让他拿了东西），也先换一个看得到 can、不用清理的人（`skip` 行"包满：换成 X（先换人再清理）"），没有才清理。清理只演练时这具尸体放弃（`skip`"包满，清理只演练：没有空格够的人能捡"），不再挨个换空格不够的人、每人演练一次。尸体真的归某人（非 FFA 的 loot_owner）时只为他本人清理（"…：尸体归 X"）。bags_full 第 3 条同样：先派**看得到这具尸体 can**、空格够的人，没有才给回 bags_full 的那个人腾格子 |
| 3.3 B 类（2.2、7.4、附录 A、第 9 节） | 控制台退出先 `POST /api/longmove/stop`，walker 在下一个 tick 自己停，委托轮按 A 类结束（"longmove stop"）；等 `shutdown` 调 `looter.stop("exit", halt=True)` 时已经没有在跑的一轮，方式 2 下派出去的人不停 | 控制台退出、一键停止全部、结束全部发 `POST /api/longmove/stop {"exit": true}`（`main.js` 的 `longmoveStop(true)`）；`longmove/http.py` 收这个字段（不是 true / false 回 400），`Walker.request_stop(exit=True)` 记下；walker 处理这个停止时**先** `looter.stop("exit", halt=True)`（B 类：每个 loot+ 派去走、还没到的非主力一次 `call_now_once`，不重发，一共 ≤ 1 秒，用上一个 tick 的 view），**再**停自己（停主力）。walker 没在走时，下一个 tick 也这样先停 loot+ 自己的一轮（按请求 / 自动的轮；一键停止全部不结束 longmove 服务，不会走到 `shutdown`）。没有这个标记的普通停止照旧，对 loot+ 是 A 类。2.2、7.4、附录 A 和第 9 节里"loot+ 排在 walker 之后"的旧说法已改成 loot+ → walker → flush |

复审 review-lootplus-code-followup-20261209 的 3 条低也改了：等 item_info 时这一轮结束（A 类、B 类、超时），还没查到的剩余物品（连同同一份里已知受限、没有 id 的）每件写一条 `manual`（"物品未知，可能是蓝色拾取绑定（这一轮在等 item_info 时结束了）"），尸体关闭，零调用；复审列的 5 条测试缺口（E1 没有 id 的剩余物品按受限、E11"再走一次"的 move_to 被推迟时 `again` 不清、E18 / E19 / E20 等着的 summary 在退出 / mode off / 第二次陪走被打时先写出）各补了测试，95f5663 的"退出改回现读 view"进了 `lootplus/tests/mutations_run.py`；`lootplus/README.md`、`longmove/README.md` 的退出最坏耗时写上了重连（每次 socket 操作各不超过剩下的时间，闲了 4 秒以上的连接要先重连，最坏约为剩下时间的 3–4 倍）。

审查 review-lootplus-1b-20261209（APPROVED，4 条低）之后又改了几处（Supervisor msg_b3ad6ef05219），和本节别处（含下面第 3 条"结束全部也带 `exit`"）不一致时以这一段为准：一键停止全部、结束全部时 longmove 服务不退出，loot+ 照旧按退出式停人（B 类，每人一次 `call_now_once`，一共 1 秒，上一个 tick 的 view），但 `stop` 行的 `how` 写 `stop_all` / `kill_all`（请求体 `{"exit": true, "how": "stop_all" / "kill_all"}`），只有控制台退出和 `shutdown`（服务真的退出）写 `exit`，等着模块 2 放开的 summary 也只在 `exit` 时立刻写；`Walker.start()` 开头先处理残留的退出请求（先按它停 loot+ 的那一轮，再清掉），下一个 tick 之前来的开始新行程不会把它顶成 A 类，这趟移动之后的停止也不会多停一次；**master 下第一拾取人是 master looter**，从 `lootplus/config.json` 的 `master_looter` 取（默认 `"Owentank"`，附录 B），不是 look 的 loot_owner（那是"打第一下的人"），live 时他自己的 loot 回复里有 `master_loot` 才算核对过（`corpse` 行 `master_checked: true`，别人的回复里有 `master_loot` 写 `false`），回复显示 master 之后的重选（`_repick`）也给他；group / round robin 下照旧用 loot_owner，**group / round robin 下 loot_owner 是否就是有拾取权的人还没实地验证，列进 1b 试验清单**（8.1）；`start` 行的 `free` 写计划实际用的空格（`_free_all`），不是记录的读数；审查的变异 X3（FFA 下换人时也按 loot_owner 关尸体）、X8（换人用记录的空格）补了测试，进了 `lootplus/tests/mutations_run.py`。

Supervisor msg_37f4bd51eda8 又加了三条（和本节别处、5.2–5.4 不一致时以这一段为准）：（1）loot 回答是"没东西可拾"时这具尸体算完成：游戏的 loot 工具对拾空的尸体回普通回复 `note: "nothing to loot"`（longmove 日志里的 walker 拾取、orca 的 Cursed 尸体报告），回复的 note 或错误文字里有 `nothing to loot` / `already looted` / `been looted`、又没有钱和物品时，这具尸体只对回答的人结束（审查 review-lootplus-1b-postapproval 第 1 条改的，原来是对所有人关闭）：第一拾取人的这种回答按空回复办，之后照 5.2 派还看得到 can、有任务需要的人；算拾取过，`corpse` 行 `nothing: true`，不算错误，不换第一拾取人，不计入连续 3 次出错的自动关；（2）walker 每次 loot 记下尸体 id 和时间，loot+ 计划时（演练也一样）排除 10 秒内拾取过的（`start` 行 `longmove_looted`），自动轮开始之前也排除（审查同一份第 2 条：这场战斗唯一的自动轮不会用在空计划上，10 秒后照常开），1a 第 1 轮 13:25:23.06 计划了 walker 13:25:22.23 刚拾取的 17379390973454065426，这种情况现在不会再出现；（3）清理前先给那个人现读一次背包，再读五人的任务日志，`quest_fresh_s` 内读过的（采集器的、loot+ 自己的）不重读，用新数据做清理计划；读取照 tick 不等待（`call_once`、`Deferred` 留到下一个 tick），服务器回忙在之后的 tick 再发（每一份读取，谁的、哪种调用，各自最多 3 次：审查同一份第 3 条），别的失败整次不做（fail closed；背包回复里没有格子数也算，不退回 `party_items.json` 的旧背包：审查同一份第 4 条），退避中不读；铁律上限下的演练清理也读（读不是不可逆操作），读数在 `stats` 行 `dry_reads` 单独计；整轮演练（`mode: dryrun`，1a）照旧零调用。

我按最小解释定的细节（请 Supervisor 确认）：

1. 空格读不到的人排在空格够的人之后、空格不够的人之前：读不到时 `_room` 本来就不清理、直接去，所以选他也算"不用清理"。
2. 清理只演练时，第一拾取人的这具尸体直接放弃，不再换下一个空格不够的人各演练一次：一具尸体最多一份"会删"计划，30 条演练记录不会因为同一具尸体被多算。
3. "结束全部"（强制结束）也带 `exit`：它和一键停止全部一样会停掉采集器，委托轮剩下的人没人看着。walker 没在走时也先停 loot+ 自己的一轮，这是为一键停止全部（它不写 longmove 的 stop 文件，服务不退出，`shutdown` 不会跑）。
4. 回复核对的"一致"：round robin 的剩余物品在 group / need_before_greed / master 下（阈值以下）、need_before_greed 的 roll 不算不一致，免得第三阶段的副本里误报。现在第一、二阶段只在大陆，只有 FFA 会碰到。
5. bags_full 之后看的 can 是这次 loot 所在 tick 的那份记录（loot 之前）：当时看得到 can 的人。剩余物品要等 item_info 时，用 item_info 回来那个 tick 的记录。
6. 拾取方式在一轮里变了时，已经在走或已经开始陪走的第一拾取人不收回：他的 loot 被拒（不是他的尸体）就按 7.4 照常换人。