# loot+ small-5 / small-6 修复轮复审：主力 4 格、学习期重开、长途移动按 loot+ 的规则挑人

审查范围：分支 `small-5`（worktree `wow-small5`）的 `f013b12`、`e9696f1`、`92c2851`、`0df2a43`、`bea88af`（`33eeb04..bea88af`），对照上一份 `reviews/review-small5-small6-20261210.md`（`33eeb04`，NEEDS_CHANGES）和 Supervisor 的 msg_33068adefa11、msg_499b7a04d9e2、msg_9ace4b9c29ff。

这一轮把"主力保留 4 格"从挑第一拾取人时的一道门槛改成了可用空格 `free − 4`（`plan.usable_free`），第一拾取人的门槛和排名、之后的人、`rest`、包满转交、到尸体前的 `_room` 和需要卖店都按这个数算。上一份的第 1–5 条和 A、B 都做了：空格层级跨过 15 码内外两组，学习期在一轮内计数，学习期关闭后有人接了新的收集任务就重开 3 具，loot+ 拒绝时长途移动自己拾取也按 loot+ 的第一拾取人规则挑人，`loot` 行带 why、等级和品质。`NeverDestroy` / `FORBIDDEN_TOOLS` 没动；六个测试套件、check.js（live 日志）、`mutations.py` 143/143、`mutations_run.py` 365/365 都过。剩下的主要问题是"任务物品例外"只做到了第一拾取人的任务规则：主力自己那份按人掉的任务物品，和包满转交里只有他需要的任务物品，都按 `free − 4` 算，主力空格 1–4 时这件东西就留在尸体上，或者给了不需要它的人。

Watch for：主力自己的任务物品不在例外里（medium，confirmed）；长途移动一次扫描把几具尸体派给同一个人，不扣已经派给他的（low，confirmed）；`longmove/engine.py` 顶层直接导入 lootplus，loot+ 的模块坏了长途移动也起不来（low，confirmed）；重开对所有已关闭的怪都生效，并且派所有身上有收集目标的人（low，confirmed，要 Supervisor 知道代价）。

**Verdict**: NEEDS_CHANGES

## High-level view

主力 4 格的例外列在 `RAW_FREE_RULES = ("drops", "master", "owner")`（`plan.py:452`）：第一拾取人的任务物品规则，和本来就归他的尸体；`_room` 按任务的 `rule` 决定用原始空格还是可用空格（`runner.py:1405`）。之后的人的 `per_person` 规则和 `_give_left` 的"任务物品先给需要的人"一步都不在例外里，所以主力只有 1–4 格时拿不到他自己的任务物品。msg_33068adefa11 的"quest items exempt"是对整条规则说的，更贴近的读法是：凡是因为主力自己需要的任务物品而派他的拾取，都按原始空格算。

A 的重开比较的是学习期结束时记下的全队收集目标（`_learn.open`）和现在的目标，不看这种怪会不会掉那件东西。所以接一个新任务，所有已关闭的怪各自重开 3 具，重开期间派的是所有身上有没完成收集目标的人，不只是接了新任务的那个人。按今天 live 的 `party_items.json`，五个人一共 99 个没完成的收集目标（每人 21–23 个），12-10 #13、#14 那种"每具多 3 次空 loot"会在每次接任务以后对每种怪再出现 3 具。

B 只在 loot+ 拒绝时生效（`engine.py:1627`），`loot_pick`（`engine.py:3616`）照搬了 loot+ 的 15 码、可用空格、陪走和空格层级。它和 loot+ 有一处不同：loot+ 到每具尸体前按自己的计数再看一次空格，长途移动只在扫描时挑一次，主力可用 2 格、别人更满时，同一次扫描里的几具尸体都派给他，主力的 4 格可以在一次战后拾取里用光。另外 `engine.py:136-138` 在顶层导入 lootplus，打破了"loot+ 出问题不影响长途移动"（`http.py:69-73`、`__main__.py:73-79` 都还按这条在做）。

发布：按 Supervisor 的计划单独放在 live main `f297c2b` 上，冲突风险最低。main 从 `951bb00` 以来改过的文件和这个分支在 `longmove/engine.py`、`test_engine.py`、renderer.js、check.js、`longmove/README.md` 重叠，但改动的位置都不挨着；lootplus 下的文件没有别的分支在改（small-7 只有一份设计文档）。之后合 small-2/3（integrate `9a2e548`）时，唯一要留意的是 check.js 里只隔 3 行的两处改动；合 small-4 时两边都在 `from longmove import danger as danger_mod` 后面加导入，基本肯定是文本冲突，两边都留。先合 small-2/3/4 再合这个分支，冲突点不变，还要等 small-4 批准。

<details>
<summary>Issues (4)</summary>

1. **主力自己的任务物品不在例外里（medium）**：`per_person` 派主力去拿他自己那份按人掉的任务物品时，`_room` 按可用空格判（`runner.py:1405`，`per_person` 不在 `plan.py:452` 的 `RAW_FREE_RULES` 里），主力 4 格时跳过（"包满：跳过他这份（Owentank 空格 4，可用 0 < 1，主力不拾）"），这一份别人拿不了；`_give_left` 第 1 步（`runner.py:1923-1936`）同样排除需要这件任务物品的主力，东西转给不需要它的人。按"quest items exempt"，`per_person` 和第 1 步里选中主力本人的情况应按原始空格算（第 1 步派出的任务 `rule` 是 `rest`，`runner.py:1947`，`_room` 那边也要认出来）；如果 Supervisor 确认只例外第一拾取人，就把这个范围写进设计 5.3。
2. **长途移动一次扫描不扣已派的（low）**：`loot_corpses` 在扫描时给每具尸体挑一次人（`engine.py:1626`、`3711`），用记录里的背包读数，不扣前面已经派给他的尸体，到尸体前也不再看；探针里主力 6 格（可用 2）、别人 1 格，3 具全派给主力。建议按 loot 回复里新拿到的物品记每人的计数，到每具尸体前用 `loot_pick` 再挑一次（像 loot+ 的 `_room`）。
3. **长途移动硬依赖 lootplus（low）**：`engine.py:136-138` 在顶层导入 `lootplus.bags` / `config` / `plan`（`plan` 又导入 `gear`、`items`），其中任何一个导入失败，`longmove.engine` 就加载不了，长途移动起不来。建议改成 try/except，失败时 `pick` 用 None（回到最近的人）、不写 `quality`。
4. **重开的范围（low，要 Supervisor 知道）**：任何一个新的收集目标都会让所有已关闭的怪各自重开 3 具（`plan.py:287-299`），重开期间派所有有没完成收集目标的人（`plan.py:709`、`718`）。代价太大的话，可以只派有新目标的人，或者只对可能掉那件物品的怪重开。

</details>

<details>
<summary>Details</summary>

### 决定逐条

| 决定 | 结论 | 位置 |
|---|---|---|
| msg_33068adefa11：主力可用空格 = free − 4，第一拾取人门槛和排名 | 满足；可用 2 = `min_free` 时可以当，主力 6、Owenblade 5 时选 Owenblade | `plan.py:455-469, 521-551` |
| 同上：之后的人 | `rest` 按可用空格排（`plan.py:742-743`），用 runner 的计数（`free=self._free_all(rec)`，`runner.py:1134`）；主力自己那份由 `_room` 按可用空格判，`per_person` 也在内（issue 1） | `plan.py:653-747`，`runner.py:1387-1443` |
| 同上：包满转交 | 两步都按可用空格（`runner.py:1923`）；第 1 步里主力需要的任务物品见 issue 1 | `runner.py:1895-1957` |
| 同上：need_vendor | 满足：只剩主力保留的格子时提示，`free` 保持原始数、另加 `usable`，`_vendor_end` 也按可用空格结束 | `runner.py:1445-1490` |
| 同上：任务物品例外 | 部分满足：只有第一拾取人的 `drops` 规则和归他的尸体（master / owner）（issue 1） | `plan.py:449-452`，`runner.py:1405` |
| msg_499b7a04d9e2 第 2 条：空格层级跨两组 | 满足：`best = min(picks + late)`，`drops` 规则空格读不到时也排在读得到的后面 | `plan.py:556-564` |
| 第 3 条：一轮内计数 | 满足：按种类分开，同一具分两份记录判只算一次，`after` 行带 `learning.sent` | `plan.py:256-262`，`runner.py:1127-1129, 1152-1153` |
| 第 4 条：只剩主力的保留格时 need_vendor | 满足：只有主力能拾、可用不够时 `first_looter` 返回 `full: True` | `plan.py:552-555`，`runner.py:1453-1456` |
| A：接了新的收集任务时重开 3 具 | 满足（重开范围见 issue 4） | `plan.py:279-306`，`runner.py:1124, 1832-1868` |
| B：loot+ 拒绝时长途移动按主力 free − 4 / 可用空格最多挑人，日志带等级和品质 | 满足（一次扫描不扣已派的，issue 2；硬导入，issue 3） | `engine.py:1626-1627, 1641-1658, 3616-3665, 3696-3697, 3727-3739`，`live.py:247-249` |
| D：只给装备加文字标签，传说不加 | 没改 | `plan.py:888` `QUALITY_TAG` |
| C：大陆 master | 不在这一轮 | |
| msg_9ace4b9c29ff：学习期 3 具；loot 不销毁物品 | 满足：`LEARN_CORPSES = 3`；这一轮 runner.py 的改动从 `:1121` 开始，`FORBIDDEN_TOOLS`（`:87`）和 `NeverDestroy`（`:147`）没动，diff 里没有新的 `destroy_item` | |

### 任务物品例外的范围

```python
RAW_FREE_RULES = ("drops", "master", "owner")                                    # plan.py:452
free = raw if t.get("rule") in plan.RAW_FREE_RULES else plan.usable_free(n, main, raw)   # runner.py:1405
free = {k: plan.usable_free(k, run["main"], self._free_now(k, members.get(k))) for k in MEMBERS}  # runner.py:1923
```

两个探针（worktree 的测试夹具，世界根目录在私有临时目录）。第一个：主力 4 格、他的任务要 Murloc Fin，掉落表记着这种怪按人掉，Owenblade 当第一拾取人。`after` 行派了主力（"派 Owentank：掉落表记着这种怪按人掉 Murloc Fin，他需要（Q1 1/5）；Owentank 空格 4，可用 0"），到尸体前 `_room` 跳过他（"包满：跳过他这份（Owentank 空格 4，可用 0 < 1，主力不拾）"）；别人有空格，所以也不提示卖店。按人掉的那一份只有主力自己能拿，跳过以后这件东西就没了。第二个：Owenblade 的 loot 剩下一件只有主力需要的任务物品（4875），`_give_left("Owenblade", …)` 返回 Owenheal：第 1 步因为主力可用 0 跳过了他，第 2 步按空格最多给了 Owenheal。worker 的测试 `test_the_main_s_own_share_and_the_hand_over_by_his_usable_slots`（`test_runner.py:3183`）把第一种行为写成了预期。

worker 的读法是：例外只对应原来 small-6 的"主力 ≤ 4 不当第一拾取人（任务物品除外）"。但 msg_33068adefa11 把"之后的人、包满转交"列进了要用 `free − 4` 的地方，又在整条规则后面写"quest items exempt"；`per_person` 派出的那一份按定义就是他任务需要的物品（`open_need`，任务的 `quest` 是 True）。所以更贴近决定的读法是：第一拾取人的 `drops`、`per_person`，以及 `_give_left` 第 1 步选中主力本人时，都按原始空格算；学习期（`learn`）、`rest`、第 2 步继续用可用空格。代价和第一拾取人的例外同类：FFA 的 loot 会把放得下的都拿走。`per_person` 时尸体上通常只剩按人掉的东西，占得少；`_give_left` 第 1 步拿的是第一拾取人放不下的全部剩余物品，可能占几格。

### 长途移动自己拾取（B）

`_lp_pick`（`engine.py:1641`）从托管的 Looter 的配置里取主力所在地的拾取方式、`min_free`、`escort_yd`、`bags_max_age_s`，只在 loot+ 拒绝时传给 `loot_corpses`。长途移动原来的安全规则（30 码、活着的敌人 20 / 40 码、精英加倍、吃喝、这一趟回过包满的人跳过、不删东西）没变。行为上变了两处：FFA 下尸体的 `loot_owner` 在队伍里时不再算归属（`engine.py:3696-3697`，和 loot+ 的 `corpse_owner` 一样；原来是打第一下的人去拾，常是坦克）；所有人的空格都读得到又不够时，这具以"包满：没有空格够的人能捡"或"Owentank 空格 4，可用 0 < 2，主力不拾"跳过，原来是让最近的人去 loot、回 `bag_full`。`level` 和 `quality` 在所有情况下都写进 `loot` 行，`why` 只在 `loot_pick` 挑人时写。

```
look → loot_corpses（一次）→ [c0: Owentank, c1: Owentank, c2: Owentank] → _loot_tick 逐具 loot
                                      ↑ 记录的背包读数，不扣前面已派的
```

探针：主力 6 格、其他四人各 1 格，3 具尸体都在 15 码内，`loot_corpses(..., pick=FFA)` 三具都给 Owentank（"选 Owentank：空格 6，可用 2 最多（15 码内）"）。FFA 的每次 loot 都拿走所有放得下的东西，主力拾完第一具可能就只剩 4 格以内；`_loot_tick` 只在 loot 回复说 `bag_full` 时才跳过这个人后面的尸体，所以保留的格子会在后两具里用掉。loot+ 那边同样的问题在上一轮靠 runner 的计数和 `_room` 解决了（X8），长途移动缺的就是这一步。只在 loot+ 拒绝、并且全队快满时才会碰到（12-10 拒绝了 2 次，都是 `yielding`）。

`engine.py:136-138` 的三行导入在模块顶层。`longmove/http.py:67` 和 `longmove/__main__.py:20` 都从 `longmove.engine` 导入，所以 `lootplus/plan.py`、`bags.py`、`config.py`、`gear.py`、`items.py` 任何一个导入时出错，长途移动的服务就起不来。`make_looter`（`__main__.py:73-79`）和 `http.py:69-73` 一直按"loot+ 出问题不影响长途移动"（host 审查第 7 条）在做，README 也这样写。B 用到的都是纯函数，包一层 try/except、失败时退回原来的挑法，就能保住这条。

和 small-3 / small-4 的关系：small-3（已在 integrate `9a2e548`）在 `engine.py` 的改动集中在船和甲板（按 `f297c2b` 的行号是 39、194、308、2397–3638），small-4 在水下记忆和上浮（按 `8d24529` 的行号是 44、58、105、131、160、362、505、1045–1280、2453–2975），都没碰 `_loot_begin`、`_loot_one`、`_loot_log`、`loot_corpses` 和 `member_view`。`test_member_view_has_every_member_field_the_walker_reads` 会检查合并后 walker 读的字段都在 `member_view` 里，这一轮加了 `bags`，合并后要在合并的树上重跑 longmove 测试。

### 学习期的重开和 drops.json（A）

学习期因为连续 3 具没人拾到而结束时，`_learn_end` 把全队没完成的收集目标（`open_set`，`plan.py:279`，"人:任务 id:物品 id"）整份写进这个 entry 的 `_learn.open`；重开时换成 `{"misses": 0, "reopened": [...]}`，再结束时重新记，所以每个 entry 只存一份。今天 live 的 99 个目标是 2,149 字节；`drops.json` 现在 36 种怪、2,672 字节，还没有 `_learn`（small-6 没部署）。同一份集合在每个关闭的 entry 里各存一份，36 种都关闭以后大约 80 KB，种类越多越大，每轮结束时整份重写。写入：每轮结束时如果有学习期拾过的尸体写一次（原来就有），每次重开当场写一次；带 pid 的临时文件加 `os.replace`（`runner.py:273-282`）。写者只有 Looter：lootplus 下没有 `__main__.py`，loot+ 由长途移动的服务托管，`tick` 和 HTTP 都在服务的锁里，服务有单实例锁，walker 不写这个文件，所以没有并发写坏文件的路径。写失败只返回 False；重开即使没写进去，下一具尸体还会判出同样的新目标。

重开以后，`after_looters` 的学习期分支派所有 `open_needs` 非空、还看到 can 的人（`plan.py:709-724`）。当时任务日志读不到的人不进集合，之后他的目标都算新的，worker 写明了这一点；任务日志 1200 秒（`quests_max_age_s`）内都算读得到，今天 live 的读数大约 290 秒。

### 改过的旧测试

默认夹具（`world.py:41-43`、`test_plan.py:24`）把 Owentank 改成 14 格：可用 10，和别人的 10 一样，原来靠"空格并列、坦克一侧先"选主力的测试结果不变。显式写主力空格的测试都加了 4（5 → 9、13 → 17、14 → 18 等），断言没有少：X3、X8 仍然检查换人用 runner 的计数（skip 行多了"可用 1 < 2"），"nobody"、X1 仍然检查 need_vendor，还多查了 `usable` 和结束提示。`test_the_main_keeps_4_slots_nobody_else_sees_can`（`test_runner.py:3125`）从"不算包满、不提示卖店"改成"算包满，别人也满时提示"，是第 4 条要的新语义。没有发现放松的测试。

### 复跑结果

都在 worktree 里跑，`PYTHONDONTWRITEBYTECODE=1`，TEMP / TMP 指向私有临时目录：lootplus 329 OK，longmove 501 OK，collector 282 OK，common 179 OK，decide 1232 OK，route 16 OK，和 worker 报的一致。check.js 在私有拷贝上跑（worktree 的 heal-guard-app 和 `collector/config.json`，live `logs/*.jsonl` 9 个文件 85,779 行）：193,559 通过、0 失败、0 行没有格式（worker 的 175,635 用的是更早的日志）。`mutations.py` 分 3 份并行、各用自己的临时拷贝，基线都 OK，143 条全部被杀。`mutations_run.py` 的 `lp` 分 6 份、其余四个 target 一份，五个 target 的基线都 OK，365 条全部被杀（`_send: the wait outside the lock` 是超时，脚本按被杀计，和上一轮一样）。worker 的 replay（今天 60 具 FFA 尸体，第一拾取人变了 7 具，Owentank 25 → 18）要用采集器记录重放，这次没有复现：live 的 `start` 行只有尸体离主力的距离，没有队员位置。

live 树状态和预期一致：11 个修改（route/ 下 9 个、`lootplus/config.json`、`common/config.json`），15 个未跟踪（5 个 `decide/skills/*.json.bak`、`r1.json`–`r10.json`）。这次没有在 live 树里建任何文件。

### 发布方式和冲突点

单独放在 live main `f297c2b` 上（Supervisor 的计划）。按 `951bb00` 的行号，main 和这个分支都改过的文件：`engine.py` main 改了 11、44、143、1545、2391–3029，这个分支改 70–75、131、1619–1812、3585–3727，最近的一对是 main 在 143 后面加 6 行、这里在 131 后面加 3 行，隔 12 行；`test_engine.py` main 在 5492，这里在 5349 后面插入；renderer.js main 32–571，这里 817–856；check.js main 637 以后，这里 309–439；`longmove/README.md` main 155、230，这里 71。都不挨着；上一轮对 `b917000` 跑 merge-tree 没有冲突，这一轮新加的改动也在这几个区域里。lootplus 下的文件和设计文档 main 都没改。

之后再合 integrate（small-2 的最新版 + small-3）：`engine.py` 不重叠（integrate 最后一处改动在 `f297c2b:3638`，`loot_corpses` 在 3710，`_loot_begin` 一段没动）；check.js 这里改 `951bb00:396`（`bare` 那一行加 `after`），integrate 改 `f297c2b:400`（longmove.jsonl 那段的注释），中间 3 行两边都没改，大概率能自动合，但这是最近的一处；`test_engine.py` 一个在 `Loot` 类、一个在 `Riding` 类后面；README 不重叠。合 small-4：`engine.py` 两边都在 `from longmove import danger as danger_mod` 后面加导入（small-4 加 `water_mod`，这里加三行 lootplus），基本肯定冲突，两边都留；其余（docstring 44 / 58 对 70–75、`live.py` 的 `Live` 类对 `member_view`、check.js 1126 以后、renderer 的 breath 部分）不重叠。

反过来先合 small-2/3/4 再合这个分支，冲突点还是这两处（check.js 相邻的改动、small-4 的导入行），这个分支还得等 small-4 批准。建议按 Supervisor 的计划：issue 1 处理完以后单独上 `f297c2b`，合完在合并后的树上跑 lootplus、longmove 和 check.js；small-4 合进来时手动解决导入那一行。small-7 现在只有 `docs/design-loot-plus-master0-20261210.md`，不冲突。

### 需要 Supervisor 决定的问题

1. "quest items exempt"包不包括主力自己的按人掉任务物品（`per_person`），以及包满转交时只有他需要的任务物品（`_give_left` 第 1 步）？本审查认为应该包括。
2. A 的重开要不要收窄：只派有新目标的人，或者只对可能掉那件物品的怪重开？

</details>

<details>
<summary>File map</summary>

- `lootplus/plan.py`：`usable_free`、`main_free_text`、`RAW_FREE_RULES`；`first_looter` 的门槛、排名、`best = min(picks + late)`、主力空格写进 why、只剩主力时 `full`；`learning(..., sent)`、`open_set`、`learn_new`、`learn_reopened`；`after_looters` 的 `free=`、`learn_sent=`、`rest` 按可用空格。
- `lootplus/runner.py`：之后的人的 `sent` 计数和 `_learn_reopen`；`_room` 按 `RAW_FREE_RULES` 选空格；`_vendor` / `_vendor_end` 的 `usable`；`_learn_end` 记 `open`；`_give_left` 按可用空格。
- `longmove/engine.py`：顶层导入 lootplus；`_lp_pick`、`_lp_items`；`loot_pick`；`loot_corpses` 的 `main`、`pick`、FFA 下的归属、`why` / `level`；`loot_quality`；`_loot_log` 带 `level` / `why`。
- `longmove/live.py`：`member_view` 带 `bags`。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`after` 行的 `learning.sent`（"这一轮已派 N 具"）。
- `docs/design-loot-plus-20261209.md`、`lootplus/README.md`、`longmove/README.md`：5.2、5.3、7.1、方式 2 的说明。
- `lootplus/tests/*`、`longmove/tests/*`：新测试、夹具（Owentank 14 格）、mutation K1–K27、U1、W1–W9、A1–A15、B1–B20，新 target `loot`。

完整 diff：`git diff 33eeb04 bea88af`。

</details>

VERDICT: NEEDS_CHANGES
