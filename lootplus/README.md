# loot+（战后拾取增强版）

设计：`docs/design-loot-plus-20261209.md`（**照正文写**；第 11 节是 Supervisor 的决定记录，12.4 是纯函数要跟着改的点和还没写的部分）。审查：`reviews/review-lootplus-design-20261209.md`、`reviews/review-lootplus-design-followup-20261209.md`。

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
- 第一拾取人：有 loot_owner 就是他；否则**只从看到 can 的人里选**（`corpse["can"]` 只来自 corpse_view 为 true 的 look）：某人要的、这种怪只掉一份的任务物品给 have/need 最低的；否则 Owentank / Owenlight / Owenblade 里最近、空格够、没在喝水的，然后才是 Owenheal / Owenfrost。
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
- 比较之前提升和"这一栏现在的分数"都取 2 位小数（`r2`）。平局组 = 提升 ≥ 第一名的提升 − |第一名的提升| × 10 % 的全部候选人（三人以上也是一组；第一名正好是 0 时只有 0 的人），组里一个人就给他，否则给这一栏现分数最低的，再按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank（`pick`）。
- 拾取绑定：有人提升 > 0 给提升最大的（`bop_gain`）；能用但都没提升：同样的规则选一个，标 `spare`（`bop_spare`）。随机后缀（master_loot 的名字和缓存底子的名字不同）：能用的人里这个栏位现在分数最低的，再按顺序。
- 非拾取绑定（装备绑定、不绑定）：全部候选人里提升最大的（同样的平局组）；提升 > `min_gain` 0.5 标 upgrade（`gain` / `boe_gain`），否则 `spare`：**`min_gain` 不改变收方**。随机后缀：布 → Owenheal、皮 → Owenblade、锁甲 / 盾 → Owenlight（这个人是候选人时）；对照里没有的类型、或对照给的人不是候选人，都给候选人里这个栏位现分数最低的（不按后缀名猜属性）。
- **没人能用的装备**（任何栏位、任何绑定，双手武器和其他一样）：给空格最多的人拿去卖（`for_sale`，不标 `unsure`；并列按上面的顺序，Owentank 只在空格最多时）。只有判断要的数据读不到（候选人的装备、技能）才给 Owentank，`unsure`。非装备、没人要的任务物品：空格最多的人；有人要的任务物品：have/need 最低的。
- 蓝色及以上拾取绑定（或品质 / 绑定读不到）的结果 `irreversible: True`，受铁律上限管；`manual_entry` 给"待人工分配：物品、尸体、建议给谁"。

## 测试

    $env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s lootplus/tests -t .
    python lootplus/tests/mutations.py      # 变异检查，在临时副本里改，不碰工作目录

orca 的 `item_info_cache.json` 存在时，`test_bags.Sweep.test_every_orca_item` 把里面全部物品扫一遍；不存在时跳过。其余测试只用 `tests/fixtures/`。
