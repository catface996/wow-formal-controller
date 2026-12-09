# loot+（战后拾取增强版）

设计：`docs/design-loot-plus-20261209.md`（**照正文写**；第 11 节是 Supervisor 的决定记录，12.4 是纯函数要跟着改的点和还没写的部分）。审查：`reviews/review-lootplus-design-20261209.md`、`reviews/review-lootplus-design-followup-20261209.md`；代码审查 `reviews/review-lootplus-code-20261209.md`、`reviews/review-lootplus-host-20261209.md`（修改轮按 Supervisor msg_50a4f69a2f1f、msg_3dd6f82ec015）。

`config.json` 的 `mode` 是 `off`：loot+ 在 longmove 服务里只写一行 `config` 日志，零调用，longmove 的行为和以前完全一样。

## 文件

| 文件 | 内容 |
|---|---|
| `config.py` | 读 `config.json`、默认值（附录 B）、级别 off < dryrun < live 的合成、铁律上限 |
| `items.py` | 物品属性缓存的纯部分：从 orca `item_info_cache.json` 导入（按 id，去掉 `usable_by_you`）、按 id 查、加一条 item_info 回复 |
| `plan.py` | 尸体筛选（3.6）、不惊动活怪（3.7，含路线检查）、第一拾取人三条规则和之后的人（5.2）、尸体关闭、喝水、陪走、分步点、偏离判断、尸体不见了的计数、看到过 can 的基线和 Y4、交水中不派、汇总行 |
| `bags.py` | 空格、禁止名单 N1–N12、允许名单 A1–A3、按售价分档、清理计划、调用前复查 |
| `gear.py` | 能不能用、打分（照搬 orca `gear_optimizer`）、提升、master loot 分配 |
| `runner.py` | `Looter`：每个 tick 的开始 / 停止 / 让位 / 拾取 / 陪走 / 清理 / 分配、日志、`corpse_request.json`（见下面"运行"） |
| `http.py` | `/api/loot*` 的处理函数（由 `longmove/http.py` 转发） |
| `materials.json` | A3 的材料 id 表（只有 id、名字、种类；不写售价和顺序） |
| `bag_sizes.json` | 包的格数表（表里没有的包当"不知道大小"，永远不删） |
| `tests/` | stdlib unittest；`tests/fixtures/` 是物品缓存（从 orca 缓存抄的一部分 + 手写的几件）和 `stat_profiles.json` 的一份拷贝；`tests/world.py` 是 runner 测试的假世界（假 Live、假 walker、假守护） |
| `tests/mutations.py` | 变异检查（不是测试模块） |

## 开关和铁律上限（`config.py`）

- 某部分的级别 = `mode` 和 `parts.<部分>` 里更低的那个（off < dryrun < live；不认识的值当 off）。
- **铁律 `wow:rule:irreversible-ops-human-approval:v1` 没改之前**（Supervisor msg_3df0b54b540b，设计 11.4）：清理（destroy_item）和蓝色及以上拾取绑定物品的分配（loot_assign / loot_roll）**写死为最高 dryrun**，配置写 `live` 也一样。`config.effective(cfg, "clear")` 和 `config.assign_level(cfg, 分配结果)` 返回 `(级别, 原因)`，被压下来时原因是 `铁律 irreversible-ops-human-approval 未改：只演练`。这个上限是代码常量，不是配置键。绿色及以下的分配和普通拾取不受影响。
- 品质或绑定读不到的物品也按上限处理（`gear.capped_item`）。
- 配置键照附录 B：`cheap_copper`（以前叫 `valuable_copper`）、`quest_fresh_s`（以前叫 `clear_inputs_max_age_s`）、`dryrun_fresh_s` 600、`escort_step_yd` 10、`tick_budget_s` 1.5、`corpse_wait_s` 5。旧名字当"不认识的键"。
- **拾取方式 `loot_method`**（Supervisor msg_bba252347100，设计 12.6）：`{"continent": "free_for_all", "instance": "master"}`（默认值，`config.json` 里也写明）；地图 0 / 1 算 `continent`，其余（或地图读不到）算 `instance`（`config.loot_method(cfg, 地图)` → `(方式, 地方)`）。可用的值：`free_for_all`、`round_robin`、`master`、`group`、`need_before_greed`；不认识的值保留默认并报告。**记录里的 `loot_owner` 不再用来推断拾取方式**（1a 演练：它是"打第一下的人"，FFA 下也有）。
- **master looter `master_looter`**（审查 review-lootplus-1b 第 2 条，Supervisor msg_b3ad6ef05219）：默认 `"Owentank"`（`config.json` 里也写明）；master 下每具尸体的第一拾取人就是他，不是 loot_owner。要写队伍里五人之一，写了别人 master 下的尸体都关闭（"拾取者 X 不在队伍里"）；不是非空字符串保留默认并报告。

## 清理（`bags.py`）

- **先查禁止名单 N1–N12**，再看允许名单；只按 id（加上物品缓存里这个 id 的字段），名字只写日志。
- N8：五个人任务日志里所有收集目标的物品（不管做没做满）加 `keep_ids`；任何一个人的任务日志不在，整次不删。
- N9：只删 inventory 背包内容里列出的格子（backpack、bag1–bag4 带 slot），永不碰装备栏。
- N10：缓存里没有这个物品，或者缓存没有售价（分不了档）。
- 允许的三类（A1 灰色、A2 不比身上最小的包大的空包、A3 `materials.json` 里的材料）统一按缓存售价分档：单价 < 100 铜（`cheap_copper`）的是便宜档，**按单价从低到高**删，同价时整叠总价（单价 × 数量）低的先，再按 id（5.4；按单价排要 Supervisor 最后确认，12.4）；≥ 100 铜的是"可以卖"档，只有 `purpose` 是 `quest` 或 `blue` 且便宜档删完还不够时才删，没删的列进 `sell`。
- `purpose`（5.3）：`other`（以前叫 `loot`，默认）、`quest`、`blue`；`purpose_of` 只把**非拾取绑定**的蓝色及以上算 `blue`（有蓝色拾取绑定的尸体已经关闭）。
- 每人每轮最多 4 叠、每天 30 叠。
- 任何一个人的任务日志或背包超过 120 秒（`quest_fresh_s`）：live 不删；演练照算，计划里 `stale_inputs` 列出过期的输入，`ages` 带每份输入的年龄；演练计划的每份输入都在 600 秒（`dryrun_fresh_s`）以内时 `counted` 为 true（计进给 Supervisor 的 30 条，599 秒计、601 秒不计）。
- 在交水的人不清理。
- 调用：`destroy_args` 永远给 `{item, from, slot}`；`recheck` 要这一轮刚读的背包（`recheck_max_s` 1.5 秒内）和五个人的任务日志，那一格的 id 和数量都要和计划一样；`check_destroy_reply` 核对回复里的 id。
- `freed(计划, 级别)`：只有 live 真删的叠算进空格，演练的不算。

## 拾取（`plan.py`）

- 输入是采集器记录（members、mobs、corpses，corpses 的格式见设计 3.6）、`data/party_items.json`（第 4 节）、学到的掉落表 `{entry: {物品 id: {"per_person": bool}}}`、守护的 `data/trade/<角色>.json`。
- 第一拾取人（按这一轮的拾取方式，`first_looter(..., method, free, max_tier)`）：**free for all 不看 loot_owner**，**只从看到 can 的人里选**（`corpse["can"]` 只来自 corpse_view 为 true 的 look）：某人要的、这种怪只掉一份的任务物品给 have/need 最低的；否则 Owentank / Owenlight / Owenblade 里最近、没在喝水的，然后才是 Owenheal / Owenfrost。**先换人再清理**（5.3）：每条规则都先在"空格够"（读得到、≥ `min_free`）的人里找，再找空格读不到的（也不用清理），最后才是空格不够的（只有这时 `clear` > 0，为他清理）；`max_tier=1` 只要不用清理的人（runner 到尸体前换人用），`free` 给每人现在的空格（runner 的 `_free_now`）。master：尸体归配置的 master looter（`master_looter`，默认 Owentank），他就是第一拾取人（`rule: master`，不看 can），**不是 loot_owner**（loot_owner 在 master 下也是"打第一下的人"）；live 时他自己的 loot 回复里有 `master_loot` 才算核对过（`corpse` 行 `master_checked: true`；别人的回复里有 `master_loot` 写 `false`）。group / round robin：尸体归 loot_owner，他就是第一拾取人（`rule: owner`，不看 can）；**group / round robin 下 loot_owner 是否就是有拾取权的人还没实地验证，列进 1b 试验清单**。谁的尸体由 `corpse_owner(尸体, 方式, cfg)` 给出（FFA 下是 None）。`reply_method`：一份 loot 回复显示的拾取方式（`master_loot` → master，`rolling` → group，remaining 有 `round_robin` → round_robin，都没有 → None）；`method_conflict`：和这一轮的方式不一致（阈值以下的 round_robin 剩余在 group / need_before_greed / master 下、need_before_greed 的 roll 不算不一致）。
- 之后的人（`after_looters`，返回 `{"tasks", "skipped", "manual", "wait", "closed"}`）：还看到 can、需要非空或不知道的人去；需要为空的人只在剩下的东西属于禁止名单类别时由空格最多的一个人去。之后的人的 `purpose` 只有掉落表里这个 entry 掉过他需要的物品、或第一拾取人的 remaining 里有他需要的物品时才是 `quest`，否则 `other`。剩下的东西里有物品还在等 item_info（`pending`）：谁都先不派（`wait`）。**剩下的东西里有已知蓝色及以上拾取绑定（或品质 / 绑定读不到）的：这具尸体对所有人关闭**（包括为任务份额去的人），每件一条 `manual`：建议给谁（`suggest` 回调，runner 按 5.5 算）、放弃的任务份额（`forgone`：看到 can、需要非空的人，和掉落表 / remaining 能对上的物品）。
- 分步陪走（3.7）：`step_point`（从主力朝尸体取 `escort_step_yd` 10 码、z 按两端插值、≤ 10 码时就是尸体）、`steps_of`、`at_point`（≤ 2 码）。
- 偏离（3.4 Y2 (b) / Y3 (b)，`deviation`）：按 loot+ 发给这个人的**这一条 move_to 的目标点**判断：从之后的第二份记录起，连续两份记录各比上一份远 ≥ 2 码（`away`）；或过了预计走到的时间（发出时的距离 ÷ 7 码/秒 + 1 秒）、两份之间移动 < 0.5 码、离目标 > `reach_yd`（`stopped`）。
- 尸体不见了（3.6，`gone_count`）：一份记录里至少有一个 corpse_view 为 true、离尸体 ≤ `loot_yd` 的队员才计数；计数的记录里尸体还在就清零；不计数的记录不清零；连续 3 份算不见了。
- 看到过 can 的基线和 Y4（3.4，`saw_can`、`hand_looted`）：M 在自己 corpse_view 为 true 的记录里看到过这具尸体的 can，之后 loot+ 没让任何人 loot 它，现在 M 的 corpse_view 为 true、看到了尸体、但没有 can 或 looted 为 true，才算别人手动捡了。
- 喝水的人排最后，别人都捡完后最多再等 20 秒，只为任务物品打断。
- Owenheal / Owenfrost 去离主力 > 4 码的尸体时主力陪走，主力的路线也要过 3.7 的检查。
- 汇总行：`plan.summary_text`，任务进度写成 `Murloc Head（Q559 4→5/10）`。

## 装备（`gear.py`）

- 能用：护甲类型、职业武器类型**并且**武器技能 value > 0；Owentank 不拿双手武器、不拿只能副手的东西（盾除外）；等级。
- 打分照搬 `gear_optimizer.score`（护甲值乘 armor 权重），权重路径是配置 `stat_profiles`（默认 orca 的文件）。
- 比较之前提升和"这一栏现在的分数"都取 2 位小数（`r2`）。平局组 = 提升 ≥ 第一名的提升 − |第一名的提升| × 10 % 的全部候选人（门槛也取 2 位小数，正好在门槛上的算平局；三人以上也是一组；第一名正好是 0 时只有 0 的人），组里一个人就给他，否则给这一栏现分数最低的，再按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank（`pick`）。
- 拾取绑定：有人提升 > 0 给提升最大的（`bop_gain`）；能用但都没提升：同样的规则选一个，标 `spare`（`bop_spare`）。随机后缀（master_loot 的名字和缓存底子的名字不同）：能用的人里这个栏位现在分数最低的，再按顺序。
- 非拾取绑定（装备绑定、不绑定）：全部候选人里提升最大的（同样的平局组）；提升 > `min_gain` 0.5 标 upgrade（`gain` / `boe_gain`），否则 `spare`：**`min_gain` 不改变收方**。随机后缀：布 → Owenheal、皮 → Owenblade、锁甲 / 盾 → Owenlight（这个人是候选人时）；对照里没有的类型、或对照给的人不是候选人，都给候选人里这个栏位现分数最低的（不按后缀名猜属性）。
- **没人能用的装备**（任何栏位、任何绑定，双手武器和其他一样）：给空格最多的人拿去卖（`for_sale`，不标 `unsure`；并列按上面的顺序，Owentank 只在空格最多时）。只有判断要的数据读不到（候选人的装备、技能）才给 Owentank，`unsure`。非装备、没人要的任务物品：空格最多的人；有人要的任务物品：have/need 最低的。
- 蓝色及以上拾取绑定（或品质 / 绑定读不到）的结果 `irreversible: True`，受铁律上限管；`manual_entry` 给"待人工分配：物品、尸体、建议给谁"。

## 运行（`runner.py`，`Looter`；设计 2.2、3.1–3.7、5.1–5.5、7.x）

loot+ 跑在 longmove 服务进程里（`longmove/__main__.py`：同一把锁里先 `walker.tick()` 再 `looter.tick()`，各自 try/except；退出时 `shutdown` 先 `looter.stop("exit", halt=True)`，再 walker 的 `stop_or_abort`，再 flush，Supervisor msg_50a4f69a2f1f）。和长途移动共用一个 `Live`：同一套 MCP 会话、同一份每人调用间隔、同一个退避。

- **从不在调用里等**：普通调用只走 `Live.call_once`（拿不到锁或 pace 没到抛 `Deferred`、不 sleep；回答丢了不重发，`GameError(lost=True)`）；发之前 `pace_wait(m) > 0` 就留到下一个 tick；每个调用之前查这个 tick 的 1.5 秒预算（`tick_budget_s`），两组例外紧接着发：陪走的一对 move_to、清理的核对读数和 destroy。停人只用 `call_now`（服务退出时用 `call_now_once`，见"停止"）。一个 tick 最长 1.5 秒加一次调用。
- **开关**（3.5）：每个 tick 看 `config.json` 变没变。`off`：除了启动时一行 `config`，什么都不做（不读记录、不调用，items 缓存也不读）。`dryrun`：每场战斗后一次"只计划"（`start` / `corpse` / `destroy` / `summary` 行都带 `dry_run`），零调用、不写 `corpse_request.json`。**文件读不了**（写了一半、JSON 打错、不是对象；`config.read` 回 None）：用上次的好值，写一行带 `kept: true` 和 `problems` 的 `config`，不算 mode 改变（不解开自动 off、不停正在跑的一轮）；文件不存在照旧按默认值（mode off）。tick 出错写 `error` 行并结束当前轮（停 loot+ 正在派去走的非主力）；**连续 3 次自己变 off**（只在内存；改 `mode` 键或重启才恢复），`auto_off` 行写这几次出错结束的轮（`runs`）和停了谁（`halted`）。
- **开始**（3.1、3.2）：`start_run("api")`（`POST /api/loot/run`）、`start_run("longmove")`（walker 的拾取步骤，方式 2）、自动（live 要 `auto`；dryrun 每场战斗后都算一次）。拒绝原因：`off`、`auto_off`、`held`、`yielding`、`backoff`、`fighting`、`retreat`、`travel`、`longmove`、`main`、`running`、`stale`。服务启动按"刚撤退过"算（头 5 秒不开始，头 60 秒怪的距离加倍）。
- **尸体来源**（3.6）：记录里没有 `corpse_view` 键（旧采集器 / `loot_window_s` 为 0）→ 视野缓存（每具只派一个人；只用 `age_s` ≤ 10 秒的条目，没有 `age_s` 的不用）；有键但全是 false → 窗口没开：live 的轮写 `data/lootplus/corpse_request.json`（`until` = 现在 + 这一轮最长时间，最多 120 秒；轮结束写 until = 现在），等最多 `corpse_wait_s` 5 秒，没有就以 `nodata` 结束。某个队员的 `look_full` 为 true 的记录不计划、不开新任务、不自动开始（可能漏了尸体旁边的怪，等下一份）。
- **停止**（3.3）：A 类零调用（有人在打 / 被打 / 被怪盯上、大撤退、travel 不是 idle / travelling、让位、hold、记录不新鲜、整轮读不到、主力换人、主力读不到 3 秒、`stop("longmove …")`）；B 类（超时 `run_max_s` / 方式 2 用 `loot_max_s`、开关改低、出错 / 自动变 off、服务退出）只停 loot+ 正在派去走、还没到的非主力（`call_now(m, "move_to", 他自己的位置)`），主力不停；A、B 同时成立按 A。**服务退出**（Supervisor msg_50a4f69a2f1f）：排在 walker 停止之前，每人只发一次 `Live.call_now_once`（不受间隔限制、丢了回答也不重发；等这个人的锁和会话超时都不超过剩下的时间；没有会话就不开新的），一共 1 秒（`EXIT_HALT_S`），超了剩下的人放弃。位置和模块 2 的状态用**上一个 tick 的 view**，退出时不再读 view（Supervisor msg_da4ee6e50882：读 `/api/party` 最多要 1.5 秒）；记录（本机文件）照样现读，上一个 tick 之后才开打的也按 A 类不停人；`stop` 行写 `halted`（停了谁）、`halt_failed`（发了没成）、`halt_late`（超时放弃）。会话超时按每次 socket 操作算：每次 socket 操作各不超过剩下的时间，保持的连接闲了 4 秒以上（`collector/mcp.py` 的 `IDLE_REOPEN_S`）时第一个人要先重连，connect 和 TLS 握手也各算一次，所以最坏约为剩下时间的 3–4 倍（实测卡住的服务器每人约 `limit_s` 就放弃）。**控制台退出、一键停止全部、结束全部**（Supervisor msg_bba252347100）：控制台的 `POST /api/longmove/stop` 带 `{"exit": true}`，walker 下一个 tick 先 `looter.stop(how, halt=True)`（上面的 B 类停人），再停自己（停主力），所以方式 2 的委托轮在控制台退出时也按 B 类停人；walker 没在走时，下一个 tick 照样先这样停 loot+ 自己的一轮；下一个 tick 之前先来了开始新行程（`Walker.start`），开始时先这样停（审查 review-lootplus-1b 第 1 条），这趟移动之后的停止不再多停一次。`how`（Supervisor msg_b3ad6ef05219）：只有控制台退出（服务真的退出）写 `exit`；一键停止全部写 `stop_all`、结束全部写 `kill_all`（请求体 `{"exit": true, "how": "stop_all" / "kill_all"}`，longmove 服务没退出），停人的做法和 `exit` 一样（每人一次 `call_now_once`、一共 1 秒、上一个 tick 的 view），`stop` 行 / `run_done` 的 `how` 写它；等着模块 2 放开的 summary 只在 `exit` 时立刻写。服务的 `shutdown` 照旧 `exit`。walker 自己的停止（不带 `exit` 的请求停止、abort、开始新行程、暂停）照旧 A 类。
- **读不到**（3.3，审查第 2 条）：被移动的人读不到满 3 秒才停他的队列；**主力**这一份读不到时这个 tick 什么都不发、不丢任何任务，满 3 秒按 A 类结束这一轮；"换了地图"只在两个人的地图都读得到又不同时才算；之后的人一份读不到也照等，满 3 秒才不等他。
- **让位**（3.4）：Y1 hold；Y2 (a) travel 是 travelling、主力两份记录之间走了 ≥ 1 码、5 秒内 loot+ / longmove 没给他发过调用（`Live.sent_t`）；Y2 (b) / Y3 (b) 按 loot+ 发给这个人的**这一条 move_to 的目标点**（`plan.deviation`）；Y3 (a) Owentank / Owenlight / Owenblade 脱战 3 秒内移动 ≥ 3 码、5 秒内没有我们的调用、他的守护 5 秒内没有 move / follow（读 `logs/decide_<m>.jsonl`，从上次的字节位置读整行，文件变短从头读，启动时从文件尾开始），Owenheal / Owenfrost 还要离主力 ≥ 8 码；Y4 看到过 can 之后被别人捡了（`plan.hand_looted`），`hand_yield_s` 120 秒内不开自动轮。让位期间一个调用都不发（包括 item_info）。长途移动自己在走（不是方式 2）时不判断 Y2 / Y3。
- **分步陪走**（3.7）：Owenheal / Owenfrost 去离主力 > 4 码的尸体：两人走同一个分步点（每步 ≤ 10 码），同一个 tick 先主力后他；有一个人的 pace 没到两条都不发；主力那条失败不发他的；他的那条推迟，下一个 tick 只补他；两人都到点（≤ 2 码）才发下一步，先到的人等；3 秒只给没到的人补发同一个点；他开始时离主力 > 10 码先等守护带回来；每一步一行 `escort`。
- **拾取和之后的人**（5.1、5.2）：第一拾取人捡完后，下一份记录里有自己 corpse_view、看到这具尸体的人才判断（没有的冻结；3 份 corpse_view 记录都看不到它、或者死了 / 太远 / 读不到满 3 秒的不等）；剩余里有蓝色拾取绑定 / 读不到的 → 关闭尸体写 `manual`；剩余物品没见过的先 `item_info` 一次（回来之前不派之后的人）。掉落表 `data/lootplus/drops.json` 从 loot 回复学（同一具尸体两个人都拿到 → 每人一份）。
- **一次 loot 留下的东西**（审查第 1 条，Supervisor msg_50a4f69a2f1f）：任何人的 loot 回复里 `remaining` 的**全部**物品（`bags_full`、`unique`、`round_robin` 等任何原因）都先按铁律上限查（`plan.capped_left`），然后才派别人去：缓存里没有的先等 `item_info`（这期间谁都不 loot 这具尸体；item_info 只在运行中的一轮里发，让位时这一轮已经结束，所以让位期间不发），item_info 失败或没有 id 的按上限算；有受限物品时这具尸体对所有人关闭，每件一条 `manual`（带 `reason` 和放弃的任务份额）。都不受限时再按 5.3 处理放不下的（`bags_full`）。**这一轮在等 item_info 时就结束了**（A 类、B 类、超时；复审 followup 第 2 条）：还没查到的物品（和同一份里已知受限的、没有 id 的）照样每件写一条 `manual`，原因"物品未知，可能是蓝色拾取绑定（这一轮在等 item_info 时结束了）"，尸体关闭；只写本机日志，不发调用。
- **换第一拾取人**（5.3 / 7.4，审查第 7 条）：从一份看得到这具尸体的记录里选（free for all 只从看到 can、还没试过的人里；别的拾取方式下尸体有主人（`plan.corpse_owner`：master 下是配置的 master looter，group / round robin 下是 loot_owner），他试过了就没人能捡，关闭）；这份记录里没有它（交替轮、窗口刚关、附近的人读不到）就先不关，等下一份有它的记录，`corpse_s` 12 秒都没有才关（"换第一拾取人：12 秒没在记录里看到这具尸体"），尸体不见了的计数和 `run_max_s` 照旧兜底。
- **"不在旁边"**（7.4，审查第 8 条）：第一次被拒先补一条到尸体的 move_to，再 loot；再拒就放弃这具。
- **"没东西可拾"**（Supervisor msg_37f4bd51eda8 第 1 条）：游戏的 loot 工具对已经拾空的尸体回一份普通回复，只有 `note: "nothing to loot"`（`logs/longmove.jsonl` 2026-12-07 / 12-09 的 walker 拾取；orca 报告里 Cursed 尸体五人 loot 都回它）。回复的 note、或者错误文字里有 `nothing to loot` / `already looted` / `been looted`（`NOTHING_RE`，回复是一段纯文字也按 note 看），而且回复里没有钱、物品、剩余、master_loot、roll：**这具尸体只对回答的人结束**（审查 review-lootplus-1b-postapproval 第 1 条：1.12 的任务物品只给接了任务的人看，一个人的拾取窗口空了说明不了别人的）。第一拾取人这样回答，按空回复办：算他捡完（`first_done`），不换第一拾取人；之后照 5.2，下一份 corpse_view 记录里还看得到 can、“需要”非空（或不知道）的人去捡自己那份（例如 FFA 下五人都看得到 can，第一拾取人 Owenlight 回“没东西可拾”，只有 Owenheal 接了任务，他照样去捡 Murloc Fin）。之后的人这样回答，只结束他自己那份，别人照旧。`run_done` 的 `looted` 有它；`corpse` 行 `ok: true`、`nothing: true`（错误形式再加 `as_error: true`）；不是错误，不写 `error` 行，tick 不出错，所以不计入连续 3 次出错的自动关。没有这类 note 的空回复也一样（之后的人按 can 去捡自己那份）。
- **longmove 刚拾取过的尸体**（Supervisor msg_37f4bd51eda8 第 2 条）：walker 每发一次 loot 记下尸体 id 和时间（`Walker.recent_loots(秒)` → `{id: 几秒前}`，按 walker 自己的时钟，保留 60 秒）；loot+ 计划时（`_plan`，演练也一样）把 10 秒内（`LONGMOVE_LOOT_S`）的排除，`start` 行 `longmove_looted` 写记录里被排除的 id。1a 第 1 轮 13:25:23.06 计划了 walker 13:25:22.23 刚拾取的 17379390973454065426，就是这个情况。自动轮（和 mode dryrun 每场战斗后的演练）开始之前也这样排除（`_auto_ok`，审查 review-lootplus-1b-postapproval 第 2 条）：脱战后只剩这种尸体时自动轮先不开，这场战斗唯一的自动轮不会用在空计划上。10 秒后的新一轮照常计划，自动轮也是（walker 包满留下的东西 loot+ 可以派别人捡）。没有 walker（或它出错）就不排除。
- **怪重生**（审查第 3 条，Supervisor msg_3dd6f82ec015 定论）：尸体的 id 就是怪的 id，重生的怪 id 不变。记录的 `mobs` 里出现活着的同一个 id，就忘掉 loot+ 按这个 id 记的东西（`Looter._respawned`，一处）：已完成集合 `done_ids`、"看到过 can"的基线 `can_seen`、loot+ 的拾取时刻 `loot_t`；之后同一个 id 的尸体按新尸体算（会再捡、Y4 照常判断）。15 分钟只防同一具尸体被捡两遍。这一轮里重生的，轮结束时也不进已完成集合。`can_seen` / `loot_t` 和 `done_ids` 一样只留 15 分钟。
- **空格和清理**（5.3、5.4）：空格 = 记录的 `bags.free` − loot+ 之后让他新拿的物品种类 + 真删掉的叠（新的背包读数到了就清零重算）；计划和换人都用这个数（`_free_all`）。**先换人再清理**（Supervisor msg_bba252347100）：free for all 下第一拾取人到尸体前空格不够时，先换一个看得到 can、不用清理（空格够或读不到）的人（`skip` 行"包满：换成 X（先换人再清理）"）；没有这样的人才为这具尸体清理（purpose 照旧）；别的拾取方式下尸体有主人（master looter / loot_owner），只为他本人清理。铁律上限下清理最高 dryrun，写 `destroy` 行（`dry_run`、`capped`、`ages_s`、`stale_inputs`、`counted`），不加空格，第一拾取人的这具尸体放弃（"包满，清理只演练：没有空格够的人能捡" / "…：尸体归 X"），自己那份跳过。bags_full 之后（5.3 第 3 条）也先派**看得到 can**、空格够的人，没有才给他本人腾格子。**清理前先读**（Supervisor msg_37f4bd51eda8 第 3 条，演练也读：读不是不可逆操作）：先给那个人现读一次背包（`inventory`），再读五人的任务日志，`quest_fresh_s`（120 秒）内读过的不重读（采集器 `party_items.json` 的、loot+ 自己之前读的都算）；读完用这些新数据做清理计划（演练的 `destroy` 行 `read: true`，`ages_s` 是新读数的年龄）。读取照 tick 不等待：走 `call_once`，`Deferred`、pace 没到、超了 tick 预算就留到下一个 tick；服务器回忙（`server busy` / `Too many open files`）在之后的 tick 再发，每一份读取（谁的、哪种调用）各自最多 3 次（`CLEAR_BUSY_TRIES`；审查 review-lootplus-1b-postapproval 第 3 条：同一个 tick 里几个人一起回忙，不会把别人的重发次数一起用掉），别的失败（回答丢了、读不出；背包回复里没有格子数也算，审查同一份第 4 条，不退回 `party_items.json` 的旧背包）整次不做（`inv_unread` / `quests_unread`）；退避中不读、不清理（`key: backoff`）；同一时间只有一个人在清理，演练的下一个人等前一个做完再读；他的任务没了（尸体关了、人掉了）清理就停。演练的读数在 `stats` 行单独计（`dry_reads`：按调用种类）。整轮演练（`mode` / `parts.loot` 是 dryrun，1a）照旧零调用，清理计划用 `party_items.json`（`read` 为空）。上限去掉以后（单独一次改动）的 live 清理也写好了、有测试（测试里临时改 `config.IRREVERSIBLE_CAP`）：同样先读背包、再读 120 秒内没读过的任务日志（任何一份读不到整次不删）、用新读数算计划、每叠同一个 tick 先核对再 destroy、退避中不清理 / 进了退避就结束、核对不一致 `slot_changed`、回复的 id 不对写 error 并 24 小时不再动。
- **master loot**（5.5）：Owentank 的 loot 回复里的 `master_loot` 每个 tick 处理一件：蓝色及以上拾取绑定 / 读不到的写 `manual`（不分配、不给 Owentank，`suggest` 是规则的结果）；gear 不是 live 写 `assign` / `unsure` 行（`dry_run`）；live 时 `loot_assign`（`item` 传物品 id，不传 slot；回复的 `item` / `to` 和计划不一致就写 `error`（`key: assign_reply`）和 `manual`，不再试），失败换下一个人一次，再失败给 Owentank（`unsure`），`for_sale` / 非装备两次失败写 `manual`；候选人的装备超过 10 分钟先现读 `equipment`。
- **清理**：每次 destroy_item 之前（核对读数之后）再看一次 `config.effective(cfg, "clear")`，不是 live 就结束这次清理（`key: level`）。
- **没做**（开关保持关）：`set_loot_method`（3.8）、`roll_answer`（5.6）。
- **拾取方式**（3.8 / 12.6，Supervisor msg_bba252347100）：一轮开始时按主力所在的地图从 `config.json` 的 `loot_method` 取（`run["method"]`，来源 `config`）。live 时每份 loot 回复都核对（`plan.reply_method`）：和这一轮的方式不一致就写 `method` 警告行（`why` 是 `master_loot` / `rolling` / `round_robin`，`method` 回复的方式，`config` 配置的方式，`place`），这一轮之后按回复的方式办（来源 `reply`）：还没出发的第一拾取人按新方式重选（`_repick`：master 下给配置的 master looter，不给 loot_owner），已经在走的照旧（loot 被拒就照常换人）。回复显示 master 时 `method` 行还写 `master_looter`。
- **日志** `logs/lootplus.jsonl`（`collector/logfile.append`，按天 / 20 MB 归档）：每行 `{"loot": "<种类>"}`：`config`、`start`、`refuse`、`corpse`、`escort`、`skip`、`destroy`、`plan_diff`、`assign`、`unsure`、`manual`、`method`、`yield`、`hold`、`stop`、`auto_off`、`summary`（`text` 是 7.1 的汇总句）、`stats`（每小时）、`error`。不用 `started` / `stopped` / `exit` / `interrupted` / `round_error` / `summary` 当字段名。`start` 行的 `method` 是配置的拾取方式，`method_from` 是 `config`，`method_place` 是 `continent` / `instance`（1a 的 `not_free_for_all` 是从 loot_owner 推断的，已经不用），方式是 master 时 `master_looter` 写配置的 master looter；`free` 是计划实际用的空格（runner 的 `_free_all`：记录的读数减去 loot+ 之后让他新拿的，审查 review-lootplus-1b 第 3 条），不是记录的读数；`longmove_looted` 是因为 walker 10 秒内拾取过而没计划的尸体。`stats` 行的 `dry_reads` 是演练清理的读数（`{"inventory": n, "quest_log": n}`）。陪走中有人被打（`escort_hit`）的那一轮，`summary` 行等模块 2 放开（最多 15 秒）再写，`escort_hit` 带 `n` 和最长延迟 `max_s`（等不到是 null；服务退出时立刻写）；`run_done` 的结果立刻就有。
- **`run_done`**：`{"how", "summary", "looted": [这一轮 loot 成功过的尸体 id]}`（方式 2 下 walker 把它们算进这趟移动的 `looted`）。
- **`GET /api/loot`** 在服务的锁里读状态。

### 和设计不完全一样的地方（交 Supervisor 定）

- **Y3 (a) 多一个条件**：主力这 3 秒里没走动（< 1 码）才算。长途移动结束时不发 `stop_follow`，Owenlight / Owenblade 可能还挂着服务器的 follow；loot+ 陪走时主力一走他们就被带着走，不加这一条 loot+ 会给自己让位。代价：主力也在走的那几秒里，舵手动别人看不出来（Y3 (b) 照旧能看出 loot+ 正在派的人被带走）。
- **Y2 (a) 多一个条件**：主力两份记录之间真的走了 ≥ 1 码。陪走最后一步之后模块 2 的 travel 还会多报约 5 秒 travelling（`TRAVEL_STOP_S` 加速度窗口），正好卡在"5 秒内没有我们的调用"的边上。
- **每次 tick 出错都按 B 类结束当前轮**（停 loot+ 派去走的人），不只是第 3 次（设计只写"这一轮停"）。
- **之后的人等多久**：有自己 corpse_view 的记录里连续 3 份都看不到这具尸体、或者他死了 / 太远，就不等他（设计写"冻结到这一轮结束"，那样一轮会一直等到 `run_max_s`）。
- **dryrun 不看 `auto`**：设计 3.2 第 1 条写 `mode` 为 live，第 8 节 1a 要 dryrun 每场战斗后算计划；代码按第 8 节：dryrun 每场战斗后都算一次（零调用），`auto` 只管 live 的自动轮。
- 只为任务物品打断喝水：之后的人只有 `purpose` 是 `quest`（掉落表或 remaining 能证明）才算任务物品。

## 接口（`http.py`，经 longmove 的 8772 转发）

`GET /api/loot`（状态，7.3；在服务的锁里读）；`POST /api/loot/run {"wait_s"?: 0-120, "why"?, "by"?}`（`wait_s` > 0 时等这一轮结束再回，带 `summary`）；`POST /api/loot/hold {"by", "s"?: 0-900, "why"?}`；`POST /api/loot/release {"by"}`。处理函数只改 `Looter` 的状态、不调游戏，等待不占锁；沿用 longmove 只听 127.0.0.1、查 Host / Origin、只收 JSON 的做法。`lootplus/http.py` 导入不了时 longmove 照常运行，`/api/loot*` 回 503。

## 测试

    $env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s lootplus/tests -t .
    python lootplus/tests/mutations.py      # 纯函数的变异检查，在临时副本里改，不碰工作目录
    python lootplus/tests/mutations_run.py  # runner / longmove 宿主 / Live.call_once 和锁外等待的变异检查（同样在临时副本里）

runner 的测试（`test_runner.py`）用 `tests/world.py` 的假世界：五个人按 7 码/秒走向自己最后一条 move_to，尸体带每个人的 can，假 Live 的 `call_once` 在 pace 没到时抛 `Deferred`（从不 sleep），假守护按 `shared.b_follow` 的距离发 follow 并写 `logs/decide_<m>.jsonl`。

orca 的 `item_info_cache.json` 存在时，`test_bags.Sweep.test_every_orca_item` 把里面全部物品扫一遍；不存在时跳过。其余测试只用 `tests/fixtures/`。
