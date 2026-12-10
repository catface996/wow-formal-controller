# loot+ small-5 / small-6 第二轮修复复审：主力的任务物品按原始空格、长途移动自己拾取的计数、lootplus 导入失败的退路、重开只看本怪的掉落表

审查范围：分支 `small-5`（worktree `wow-small5`）的 `6a85b6e`、`ed90444`、`39541a3`、`4851aa2`、`b5ac363`（`eab1464..b5ac363`），对照 `reviews/review-small5-small6-20261210.md`（`33eeb04`）、`reviews/review-small5-small6-followup-20261210.md`（`eab1464`，都是 NEEDS_CHANGES）和 Supervisor msg_73237288b14f。这是 small-5/6 允许的最后一轮。

这一轮按 msg_73237288b14f 的四条改：主力因为自己需要任务物品而被派去的拾取都按原始空格算（第一拾取人的 `drops`、他自己那份 `per_person`、包满转交第 1 步选中他），`learn`、`rest` 和第 2 步仍按 free − 4；长途移动自己拾取时一次扫描扣掉已经派出的尸体，每具开始前再按这一段 loot 拿到的物品看一次；lootplus 导入失败时长途移动照样加载、按原来的规则拾取；学习期关闭后只对掉落表里已经出现过那件物品的怪重开。四条都做到了，之前的决定（别处 free − 4、学习期 3 具、A 重开 +3、B 同一挑人规则带等级和品质、D 文字标签、loot 不销毁物品）没有被改动。六个测试套件、check.js（live 日志）、`mutations.py` 143/143、`mutations_run.py` 402/402 都过，545 条 mutation 都只匹配一次并且能编译。剩下的都不阻塞：导入退路的测试只用了 ImportError，第 2 步挂到主力已有任务上的路径没有测试，导入失败的提示在真实情形下是服务启动时那条 `error` 行。

Watch for：导入退路的测试只覆盖 ImportError，`except ImportError` 的变异能活下来（low，confirmed）；第 2 步把剩余物品挂到主力已有任务上时不该带 `for_quest`，这一点没有测试守着（low，confirmed）；lootplus 坏掉时 `lootplus_rules` 那行实际写不出来，提示只在启动时的 `error` 行（nit，confirmed）。

**Verdict**: APPROVED

## High-level view

主力为自己的任务物品去拾时按原始空格，一共三处：`RAW_FREE_RULES` 加了 `per_person`（`plan.py:459`）；`_give_left` 第 1 步的门槛和排名改用原始空格（`runner.py:1930, 1942-1944`），派出的 `rest` 任务带 `for_quest`，挂到他已有的任务上时那个任务也带上（`:1957`、`:1965`）；`_room` 认这个标记（`:1407`）。`learn`、after_looters 的 `rest`（`plan.py:753`）和第 2 步（`runner.py:1931, 1946`）仍按 free − 4。挂到已有任务上不会比"第 1 步选中他"多拿：一具尸体他只 loot 一次，FFA 的 loot 会把他看得到、放得下的都拿走，原来有没有那个任务结果都一样。探针里主力 4 格、那次 loot 拿到 4 种物品，他从 4 格拾到 0 格；只有学习期那份、或者剩下的只有第 2 步的东西时，他的 4 格都留着。这是 5.3 写明的代价。

长途移动自己拾取时，一次扫描按离主力从近到远挑人，每派出一具（归属的也算）就从那个人的空格里扣 `min_free`。每具开始走之前，再用扫描时的读数减去这一段 loot 回复里的物品种数看一次，不够就按同一条规则换人，没人就跳过。和 loot+ 自己的轮相比，这一轮只改了一具已排队的尸体由谁拾，没有多派尸体，也没有新的背包计数交叉。

lootplus 导入失败时（探针：`plan.py` 抛 RuntimeError、`bags.py` 语法错误），长途移动照样起来，按归属的人或最近的人拾取，`lootplus.plan` 从没被加载。代码捕获的是 `Exception`，但唯一的测试走的是 ModuleNotFoundError；walker 自己的 `lootplus_rules` 行在真实情形下写不出来，提示是服务启动时的 `error` 行。

重开现在只看这种怪自己 drops.json 条目里的物品，别的怪的记录不算。按 live 数据，54 种怪、103 个没完成的收集目标（24 种物品）里，只有 2 种怪的掉落表出现过其中的物品（1150 的 4053、4634 的 6067，都是一具一件），所以重开会很少。按 Supervisor 的选择，代价是：一种怪从没记录过的任务物品（常见于只有接了任务的人才看得到的掉落）在被记录一次之前不会让它重开。

发布：和 live main `f297c2b` 重叠的文件跟上一轮一样，最近的一处是 `engine.py`，main 在 951bb00 的 143 行后插入、这里在 131 行后插入，中间隔 11 行没人改。之后合 merge-s34（`8866109`）时，`engine.py` 两边都在 `from longmove import danger as danger_mod`（`f297c2b:141`）后面插入，这里是 8 行的 try 块，那边是 `water_mod`，基本肯定会文本冲突，两边都保留即可；check.js 这里改 `f297c2b:396`，那边改 400 和 402，中间 3 行两边都没动。

<details>
<summary>Issues (3)</summary>

1. **导入退路的测试只覆盖 ImportError（low）**：`engine.py:141` 捕获 `Exception`，这是对的（探针里 RuntimeError、SyntaxError 都退回原来的规则），但 `test_lootplus_host.py:218` 只把 `sys.modules["lootplus"]` 设成 None，抛的是 ModuleNotFoundError，把那行改成 `except ImportError` 后 52 个 loot 测试照样通过。加一个导入时抛非 ImportError 的例子（比如让 `lootplus.plan` 的加载抛 RuntimeError），守住"loot+ 出问题不影响长途移动"。
2. **第 2 步挂到主力已有任务上没有测试（low）**：`runner.py:1965` 在第 2 步（没人需要的剩余物品）挂上去时不改 `for_quest`，这是对的，但把它改成无条件 `True` 后 332 个测试照样通过；万一回退，第 2 步的东西会搭着他的学习期任务用掉保留的 4 格。加一个测试：主力在这具尸体上排着学习期任务，第 2 步把 Linen Cloth 挂上去，到尸体前他可用不足 1 时 `_room` 把东西转给别人，`for_quest` 仍是 None。
3. **导入失败的提示位置（nit）**：lootplus 坏掉时，`lootplus.runner` 也导入不了，`make_looter` 返回 None，walker 不再委托，也就没有"loot+ 不接受"，`lootplus_rules`（`engine.py:1631-1633`）写不出来；唯一的提示是服务启动时的 `{"event": "error", "error": "lootplus: RuntimeError: …"}`。"说一次"由这条满足。建议在 `longmove/README.md:71` 加一句：loot+ 本身没起来时看启动的那条 `error`。

</details>

<details>
<summary>Details</summary>

### 决定逐条

| 决定（msg_73237288b14f） | 结论 | 位置 |
|---|---|---|
| 1：主力因为自己需要任务物品被派去的拾取用原始空格（第一拾取人的 `drops`、他的 `per_person`、`_give_left` 第 1 步选中他）；`learn`、`rest`、第 2 步保持 free − 4 | 满足；挂到已有任务上不多拿（见下一节） | `plan.py:459, 725-727`；`runner.py:1047, 1407, 1930-1931, 1942-1946, 1957, 1965`；`plan.py:753`（`rest`） |
| 2：长途移动自己拾取时记住一次扫描已经派出的，主力的 4 格不会在几具尸体里用光 | 满足；归属的尸体不在开始前再看（非 FFA 下只有归属的人能拾，和原来一样） | `engine.py:3758-3759, 3787-3789, 3802`（扫描），`1765, 1797-1823`（`_loot_room`），`1833, 3813-3818`（`loot_took`） |
| 3：lootplus 导入失败也能启动、能拾取（退回原来的最近规则，说一次） | 满足；测试只覆盖 ImportError（issue 1），提示位置见 issue 3 | `engine.py:136-143, 1631-1633, 1639, 1648, 3807-3810, 3827-3828`；`longmove/__main__.py:73-79`，`longmove/http.py:69-73` |
| 4：只对掉落表里已经出现过那件物品的怪重开 | 满足；只看这一个 entry，别的怪的记录不算 | `plan.py:296-302`，`drop_ids` `plan.py:641-644`，`runner.py:1860` |
| 之前的决定 | 没动：`LEARN_CORPSES = 3`（`plan.py:236`）、`MAIN_KEEP_FREE = 4`（`:451`）、`QUALITY_TAG`（`:899`）、`FORBIDDEN_TOOLS`（`runner.py:87`）、`NeverDestroy`（`:147`）；runner.py 这一轮的第一个 hunk 在 `:1047`，diff 里新加的 `destroy` 只有测试夹具名 `NeverDestroyFollowup.EAR` | |

worker 报的行号都对得上。

### 任务物品例外：第 1 步和挂到已有任务上

```python
raw = {k: self._free_now(k, members.get(k)) for k in MEMBERS}                  # runner.py:1930
free = {k: plan.usable_free(k, run["main"], raw[k]) for k in MEMBERS}           # :1931，第 2 步用
if (raw[k] or 0) >= bags.need_free("own", self.cfg, partial):                   # :1942，第 1 步
o["for_quest"] = True if quest else o.get("for_quest")                          # :1965，挂到已有任务
free = raw if t.get("rule") in plan.RAW_FREE_RULES or t.get("for_quest") else plan.usable_free(n, main, raw)  # :1407
```

探针用 worktree 的测试夹具（世界根目录在私有临时目录）：主力 Owentank 4 格、Owenblade 9 格当第一拾取人、Owenheal 3 格。Owenblade 的 loot 剩下 4875（只有主力的任务要）和 Linen Cloth（`bags_full`），主力那次 loot 的回复是 4875、2589、730、1015 四种。

- 这种怪还在学习期、主力本来会被派学习期那份时：实际顺序里 `_leftover_check` → `_bags_full` 先于这具尸体的 after_looters 判断，第 1 步给他新建了带 `for_quest` 的 `rest`，after_looters 就不再判他。loot 顺序是 Owenblade、Owentank、Owenheal，主力的 runner 计数从 4 格到 0 格，没有 skip，也没有 need_vendor。
- 这种怪已学完、他本来没有任务时：结果完全一样，4 → 0。
- 剩下的只有 Linen Cloth 时：第 2 步给了 Owenheal，主力的学习期那份以"包满：跳过他这份（Owentank 空格 4，可用 0 < 1，主力不拾）"跳过，他保留 4 格。
- 只有学习期、没有剩余物品时：同样跳过，保留 4 格。

真正走到挂上去这条路，要他在这具尸体上已经排着一个还没开始的任务（比如排在另一具后面），之后别人的 loot 才放不下；那时 `_room` 用原始空格。如果他的任务已经开始，`_room` 早就看过，标记不起作用，他照样去拾。无论哪种，他对这具尸体只 loot 一次，拿到的东西和新建任务时相同，所以挂上去不会超出决定允许的"第 1 步选中他"。单元测试 `test_runner.py:3256`（挂上去带标记）和 `:3288`（`_room` 认标记）覆盖了这两步。

探针里 Owenheal 也按 after_looters 的 `rest` 去了同一具。这是 after_looters 和 `_give_left` 各派一人，`eab1464` 上第 1 步选中别的需要者时也一样（同一探针，Owenlight 需要 4875：两个版本都是 Owenblade、Owenlight、Owenheal），最坏是多一次空 loot。

### 长途移动的计数，以及和 loot+ 自己的轮

扫描只在有 `pick` 时按离主力的距离排序，和 `out.sort(key=yd)` 的度量相同，所以扣减的顺序就是拾取的顺序。`_loot_room` 对每具只看一次（从队列取出时），用 `free0 − took`，主力按可用空格；不够时用同一份计数、同一套规则对所有人重挑（`bag_full` 的人和在吃喝的人排除，要陪走的人只在 15 码内没人能拾时才轮到）。原来那个人自己的计数已经不够，所以不会被重新选中。跳过的尸体不进 `looted_ids`，之后的扫描还能再挑。

只有 loot+ 不接受（`yielding`、`running`、`held` 等）时 walker 才自己拾。`running` 时两边可能同时在拾：这在托管那一轮就存在，loot+ 的计划会排除 walker 最近 loot 过的尸体（`runner.py:996`），自己计划的尸体被别人拾了就按 Y4 让位。两边都不写对方的背包计数：walker 的 `took` 只来自自己的 loot 回复，loot+ 的 `gained` 只来自它自己的。同时在拾时，两边都会把对方拿走的格子算成空的；walker 按设计不用更新的读数，所以也看不到。这一轮之前 walker 一点都不扣，现在至少扣自己的。重挑只改了一具已经排进队列的尸体由谁拾，没有加尸体，不会造成重复拾取。

### lootplus 导入失败：两种坏法

在私有临时目录用 `git archive HEAD` 解出两份，一份在 `lootplus/plan.py` 第一行加 `raise RuntimeError`，一份在 `lootplus/bags.py` 第一行写一个语法错误，跑同一个探针：

- `longmove.engine` 加载，`LP_RULES_ERROR` 分别是 "RuntimeError: probe: lootplus.plan broken" 和 "SyntaxError: invalid syntax (bags.py, line 1)"；`longmove.http` 加载（`LOOT_HTTP_ERROR` 是 None，`lootplus/http.py` 不在顶层导入 plan）。
- `make_looter` 返回 None，写一条 "lootplus: RuntimeError: …" / "lootplus: SyntaxError: …"。之后一次战斗的 3 具尸体都按原来的规则拾到，`loot_scan` 行没有 `lootplus_*`，`loot` 行没有 why、level、quality，walker 走到终点。
- 托管一个会以 `yielding` 拒绝的假 loot+ 时：同样拾到 3 具，第一行 `loot_scan` 带一次 `lootplus_rules`。
- 两份里 `lootplus.plan` 都没进 `sys.modules`。没有 `pick` 时，`loot_corpses` 不调 `loot_pick` / `loot_free`，`_loot_room` 直接放行，`loot_level`、`loot_quality` 在 `lp_plan is None` 时提前返回，所以退路不会碰到 loot+ 的代码。

把 `engine.py:141` 改成 `except ImportError` 以后，`loot` 目标的 52 个测试照样通过（issue 1）。那样的话，`plan.py` 里任何运行时错误或语法错误都会让 `longmove.engine` 加载失败，长途移动起不来，正是这条决定要防的情形。

### 重开只看本怪的掉落表

`learn_new` 先算出新的目标（不在关闭时记下的 `open` 里），再只留物品 id 在 `drop_ids(drops, entry)` 里的；`drop_ids` 只读 `drops[str(entry)]`，跳过 `_learn` 键。测试覆盖了"别的怪掉过不算""本怪记录以后才算"和按物品而不是按任务 id 判断（变异 D1-D3 都被杀）。

按 live 数据（只读 `data/lootplus/drops.json` 和 `data/party_items.json`）：drops.json 有 54 种怪，都还没有 `_learn`（small-6 没部署），1 种已经学到按人掉的物品；全队 103 个没完成的收集目标，涉及 24 种物品；本怪掉落表出现过其中物品的只有 2 种，entry 1150（4053）和 4634（6067），都记为一具一件。上一份审查说的"每次接任务以后每种关闭的怪各多 3 具"，按今天的数据最多只有这 2 种怪会重开。因为 `per_person: true` 的记录意味着这种怪已经学完，能触发重开的只有记为一具一件的物品。

### 复跑结果

都在 worktree 里跑，`PYTHONDONTWRITEBYTECODE=1`，TEMP / TMP 指向私有临时目录：lootplus 332 OK，longmove 505 OK，collector 282 OK，common 179 OK，decide 1232 OK，route 16 OK，和 worker 报的一致。第一次六个套件并行跑时，collector 的 4 个、longmove 的 2 个、decide 的 4 个测试失败，都是看锁文件、pid 和父进程的测试（`test_deadline.Legacy`、`test_runner.Loop.test_running_pid`、`Parent.test_real_parent_is_alive`、`test_engine.Service` 的 outbox 锁、`test_infra.LegacyPause`）；单独重跑时全部通过。

check.js 在私有拷贝上跑（worktree 的 heal-guard-app 和 `collector/config.json`，live `logs/*.jsonl` 9 个文件 95,312 行）：211,087 通过、0 失败、0 行没有格式（worker 的 206,963 用的是更早的日志）。

mutation：先对 545 条（`mutations.py` 143、`mutations_run.py` 402）逐条检查，每条的原文都只出现一次，替换后的文件都能编译，`b5ac363` 修的 W2、W7 也在内。`mutations.py` 分 3 份、`mutations_run.py` 的 `lp` 分 5 份、`loot`、`host`、`live`、`api` 各 1 份，每份用自己的临时拷贝，所有基线都 OK：143/143、402/402 被杀。被杀的每次运行都跑完了目标的全部测试（332、52、33、23、28 个），没有靠导入错误被杀的；`_send: the wait outside the lock` 是超时，脚本按被杀计，和前两轮一样。另外加了 5 条自己的变异：X8（`_room` 看任务的 `quest` 而不是 `for_quest`）、X11（第 1 步新建的任务一律 `for_quest`）、X12（`_loot_room` 用扫描的估算代替 loot 的实际物品）被杀；X1（`except ImportError`）和 X7（第 2 步挂上去也标 `for_quest`）活下来，就是 issue 1、2。

这些 mutation 在 UTC 21:47 到 22:18 之间以 BelowNormal 优先级并行跑了 9 到 10 份。协调方后来通知，live 的长途移动服务在 22:11 左右因为机器负载卡住，这段并行运行是负载的一部分。收到通知时所有运行都已结束，之后没有再启动测试，没有哪一部分需要跳过。

live 树状态和预期一致：11 个修改（route/ 下 9 个、`lootplus/config.json`、`common/config.json`），15 个未跟踪（5 个 `decide/skills/*.json.bak`、`r1.json`–`r10.json`）。这次没有在 live 树里建任何文件，只读了它的 `logs/*.jsonl` 和 `data/`。

### 发布方式和冲突点

单独放在 live main `f297c2b` 上。main 从 `951bb00` 以来改过、这个分支也改的文件有 5 个（按 951bb00 的行号，`git diff -U0` 的 hunk 对比）：

- `longmove/engine.py`：main 改 11、44、143、1545、2391–3029，这里改 70–72、131、342–343、1596–1782、3585–3630。最近的一对是 main 在 143 后插入 6 行、这里在 131 后插入 8 行，中间 11 行没人改。这一轮新加的 try 块、`_loot_room`、`loot_corpses` 的计数都在这几个区域里。
- `longmove/tests/test_engine.py`：main 最近的是 5492，这里在 5349 后插入，隔 143 行。
- `heal-guard-app/renderer/renderer.js`：main 32–571，这里 817–849，隔 246 行。
- `heal-guard-app/test/check.js`：main 637，这里 309–396，隔 241 行。
- `longmove/README.md`：main 155、230，这里 71，隔 84 行。

没有改到同一行或相邻的行。lootplus 下的文件和设计文档 main 都没改。

之后合 merge-s34（`8866109`，基于 `f297c2b`，含 small-2/3/4）。按 `f297c2b` 的行号，两边都改的文件有 6 个：

- `longmove/engine.py`：两边都在 141 行 `from longmove import danger as danger_mod` 后插入（这里是 8 行 try 块，那边是 `from longmove import water as water_mod`），基本肯定是文本冲突，两边都保留。模块 docstring 这里改 80、82，那边改 68，隔 12 行。其余 hunk 都隔 15 行以上，merge-s34 也没改任何拾取函数（`_loot_*`、`loot_corpses`、`loot_pick`、`member_view`）。
- `heal-guard-app/test/check.js`：这里改 396（loot+ 行类型的列表加 `after`），那边改 400、402（longmove.jsonl 那段的注释和测试数据），中间 3 行两边都没动，git 一般能自动合并，这是最近的一处。
- `heal-guard-app/renderer/renderer.js` 隔 197 行，`longmove/README.md` 隔 29 行，`longmove/live.py` 隔 155 行，`longmove/tests/test_engine.py` 隔 446 行。

合完要在合并后的树上跑 lootplus、longmove 和 check.js，特别是 `test_member_view_has_every_member_field_the_walker_reads`：这里给 `member_view` 加了 `bags`，merge-s34 也改了 `live.py` 和 walker，这个测试会查合并后 walker 读的字段都在 `member_view` 里。

</details>

<details>
<summary>File map</summary>

- `lootplus/plan.py`：`RAW_FREE_RULES` 加 `per_person`；他那份按人掉任务物品的 why 加"任务物品不留 4 格"；`learn_new` 只留本怪掉落表里出现过的物品；docstring。
- `lootplus/runner.py`：`_task` 带 `for_quest`；`_room` 认 `for_quest`；`_give_left` 第 1 步按原始空格定门槛和排名，派出的 / 挂上的任务带 `for_quest`；docstring。
- `longmove/engine.py`：lootplus 导入放进 try（`LP_RULES_ERROR`）、`lootplus_rules` 说一次；`loot_corpses` 按离主力从近到远、一次扫描的计数；`Walker._loot_room`、`loot_took`、`loot_free`、`loot_pick_cfg`、`loot_level`；`loot_pick(..., free=, held=)`；`loot_quality` 在没有 lootplus 时返回 []。
- `docs/design-loot-plus-20261209.md`、`lootplus/README.md`、`longmove/README.md`：5.2、5.3 的例外范围和代价，长途移动的计数和导入退路，重开的新条件。
- `lootplus/tests/test_plan.py`、`test_runner.py`：主力的按人掉份额、第 1 步、挂上去、`_room` 的新测试，重开按掉落表；`longmove/tests/test_engine.py`、`test_lootplus_host.py`：扫描计数、`loot_took`、每具前再看、没有 lootplus 时的拾取。
- `lootplus/tests/mutations_run.py`：Q1–Q10、C1–C17、I1–I7、D1–D3，11 条旧的改了目标文本；W2、W7 的替换文本以 `#` 结尾，能编译。

完整 diff：`git diff eab1464 b5ac363`。

</details>

VERDICT: APPROVED
