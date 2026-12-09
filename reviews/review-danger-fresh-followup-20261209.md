# W-D 修改轮复审：守卫和精英 / 稀有种子怪见过就一直拦，30 秒内的 NPC 位置不删，POST /plan 预告"出发会被拒"

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-danger diff 9f04fa2..732e08b`，包括 a13f3dc（修改轮）和 732e08b（Supervisor msg_2aa2bbba7b6f 之后的小改：只有精英 / 稀有种子怪一直拦，POST /plan 收 `ignore_danger`），行号按 732e08b。上一轮 `reviews/review-danger-fresh-20261209.md` 的 7 条都改对了，四条 Supervisor 决定也都实现了。线上 `danger.json` 的副本用新代码读进来是 62 条：Mor'Ladim（精英，16 个位置）和 Ursol'lok（稀有）的 `always` 是 `seed`，Tarren Mill Deathguard 是 `guard`；Sky Shadow、Plains Creeper、Highland Strider 带 `seed: true`，但照 120 秒；其余 56 条照 120 秒。longmove 的 408 条测试全过（设了 `PYTHONIOENCODING=utf-8`，见第 5 节）；`mutations_danger.py` 的 97 条变异全部被杀，我另加的 14 条里 5 条存活，其中 2 条是等价变异。本轮新发现 0 高、0 中、5 低，另有 1 条不稳定的测试在 diff 外。

Watch for：重跑种子脚本会让 Boulderfist Mauler 也"一直拦"（低，confirmed）。脚本给它碰到的每个条目都打 `seed`，2026-12-09 10:58 的一次撤退开始里有这只 38 级精英，记忆里已有它 9 个位置。在副本上照脚本模拟重跑，多出来的正好是这一只，和"学到的生物照 120 秒"相冲突。POST /plan 的"出发会被拒"只预告出发检查（低，confirmed）：30 秒前见过的 Samantha、10 分钟前见过的守卫岗位在从主力出发的那段路上时，plan 回答什么都不说，start 成功，第一次 path_plan 后就停下；cc7b8a1 至少还在简报里给守卫岗位写一句。另有 3 条低：README 写的预告位置和代码不一致，三处行为没有测试守着，一条测试的夹具让它前半段什么都没测。

**Verdict**: APPROVED

## High-level view

旧问题的修法都落在上一轮建议的位置（逐条见第 1 节）。新加的 `danger_lock` 只由 HTTP 那边的读者和 tick / start 里的写入方拿，持有它时不会再拿服务的锁。

一直拦的只有两类：带 guard 标记的条目，和带 seed 标记、rank 是精英 / 稀有 / 首领的条目（`danger.py:426`）。它们靠旧位置拒绝出发或让规划的路线停下时，文字多一句"（10 分钟前见过；守卫看到过就一直拦）"。删点对它们照样适用。seed 标记有三个来源：文件里的 `seed: true`，`SEED_NAMES` 里的名字（读文件和每次学习都按名字补，不只对旧文件），以及种子脚本。种子脚本这个来源在重跑时会把撤退日志里所有够线的精英 / 稀有怪都标上。

POST /plan 的预告就是在 plan 上跑一次 `_danger_start`，带请求里的 `ignore_danger`，校验和 start 相同。`_danger_start` 本来就跳过从主力出发的那段步行，留给出发后的 path_plan 检查；简报又不写新鲜位置在拦的怪和一直拦的怪。两边叠起来，第一段路上真会拦的怪在 plan 回答里两头都不出现。

测试补上了上次存活的 R1、R2、R3、R6，两条 STV 测试也换成了线上配置（`look_full` 为 false）。还没守住的有三处：一个人 look 满了以后其他人照样能删点（Supervisor 决定 1 的后半句）、300 秒内的静默删点要写回文件、预告在 warnings 里的位置。

<details>
<summary>Issues (6)</summary>

1. **重跑种子脚本会让学到的精英怪一直拦**（低，confirmed）：`scripts/seed_longmove_danger.py:78` 用 `seed=True` 学所有日志里的撤退开始，`longmove/danger.py:346` 连已有条目一起打标记；照线上数据模拟重跑，Boulderfist Mauler（38 级精英，9 个位置，2026-12-09 10:58 的撤退开始）变成 `always: "seed"`，违背"学到的生物照 120 秒"。改法：脚本只给 `SEED_NAMES` 的名字（或只给本次新建的条目）打 seed，并打印会变成一直拦的怪；`longmove/README.md:103` 写明这次上线不用重跑种子。
2. **"出发会被拒"的预告看不到从主力出发的那段路**（低，confirmed）：预告只是 `_danger_start`（`longmove/engine.py:697`），它跳过从主力出发的步行（`:646`），简报又排除新鲜的和一直拦的怪（`:677-682`、`longmove/danger.py:400`）；30 秒前的 Samantha 或 10 分钟前的守卫岗位在第一段路上时，plan 回答什么都不说，start 成功后第一次 path_plan 就停下（cc7b8a1 还会在简报里写这个守卫）。改法：预告时对第一段按直线再查一次，命中时另写一句"出发后第 1 段路线可能会停"；或者在 README 写明预告不含第一段。
3. **预告在 warnings 里的位置和 README 不一致**（低，confirmed）：`longmove/README.md:90` 写"在 warnings 最前面"，`longmove/engine.py:707` 放在路线自己的提示之后；按 `warnings[0]` 读的人在路线有提示时会漏掉。改法：放到最前面，或者改 README。
4. **三处行为没有测试守着**（低，confirmed）：变异 Z4（一个人 look 满 40 就谁都不删，`longmove/engine.py:519`）、Z3（300 秒内的静默删点不标脏，`:530`）、Z7（预告挪到简报之后，`:707`）都存活。改法：补"Owenblade 满了、Owenheal 没满且在 60 码内照删"、"静默删点后 flush 的文件里没有这个位置"、"路线有提示时预告的位置"三条断言。
5. **ignore_danger 引擎测试的前半段什么都没测**（低，confirmed）：`longmove/tests/test_engine.py:2172-2175` 两条 `sam_entry` 同键，30 秒前在终点的那个位置被覆盖，不带 `ignore_danger` 也没有预告。改法：两个位置放进同一个 `sam_entry`，先断言不带 `ignore_danger` 时有 `would_refuse`。
6. **不稳定的测试（diff 外，不计入结论）**：`longmove/tests/test_http.py:505`、`:510` 的 `Live.test_bounded_run_passes_the_body_file_and_stops_at_the_limit_even_with_a_grandchild`，不设 `PYTHONIOENCODING=utf-8` 时必挂（cp1252），几份测试并行或 `%TEMP%` 里有别的 `longmove-notify-*` 文件时会挂。改法：只检查自己建的正文文件，或给它单独的临时目录。

</details>

<details>
<summary>Details</summary>

## 1. 七条旧问题逐条核对

第 1 条（删点吃掉走路时的 30 秒 NPC 记忆）：`danger.py:482` 让 NPC 在 `keep_npc_since` 以后见过的位置留下，`engine.py:525` 传的是 `_recent_since(now)`。`_seen_now` 给 `recent()` 用的是同一个函数（`engine.py:534-539`），所以删点保留的窗口和走路时当成视野的窗口不会错开；`danger_fresh_s` 比 30 秒短时两边一起变短。上一轮的探针现在是 `test_an_npc_seen_2_s_ago_behind_a_rock_still_stops_the_walk`，设了 `look_ok` / `look_full`。

第 2 条（守卫按 120 秒放开）：Supervisor 定了守卫一直拦，之后又把种子限到精英 / 稀有。实现在 `danger.py:399-403`（`always` 的怪 since 时保留全部位置，before 时整只跳过）和 `danger.py:421-426`；`state` 的 `fresh_places` 也按它算（`danger.py:535`）。

第 3 条（`danger_fresh_s` 设 0 不是完整回退）：`engine.py:491` 在 `danger_seen_yd` 为 0 时用 `gone=False` 学视野缓存；README 的"回滚"一条写明两项都设 0；`test_both_settings_0_are_the_way_before_w_d` 覆盖四种组合。记录本身的 mobs 仍按 `gone=True` 学，但它们没有 `t`，时间取 now，不会早于任何墓碑，不影响回滚。

第 4 条（只有 NPC-only look 看得到的 NPC 反复记回再删）：两层都做了。30 秒保留让 NPC-only look 一直看得到的她不再被删。偶尔才被看到一次的，`danger.py:497-506` 返回上次删点时间，`engine.py:530-532` 在 300 秒内不再记 `danger_dropped`，照样删、照样标脏。

第 5 条（`make_plan` 多读一次 view，且在锁外读记忆）：`engine.py:973-974` 只读一次 view，`danger_lock` 用在 `engine.py:458`、`:488`、`:526`、`:794`、`:981`，视野缓存的两次 GET 在锁外（`engine.py:487`）。写入方（tick、start）都在服务的锁里；持有 `danger_lock` 的代码不拿服务的锁，`Walker.log` 也不拿锁，所以没有新的死锁路径。

第 6 条（几条新规则没有测试守着）：R1、R2、R3、R6 各有一条测试，`mutations_danger.py` 里这四条都被杀。STV 测试设了 `look_ok` / `look_full`，13:19:08 那条还断言了 tick 时删掉的三个 13:17 位置。变异脚本"新测试跑旧代码"取 27d8975，"修改轮测试跑 W-D"取 cc7b8a1。

第 7 条（简报的"最近一次位置"不按拦路规则挑）：`danger.py:437-438` 的 `hit(cand)` 只在规则认可的候选里挑，守卫的 80 码、主城分组、"已经在它范围里"时只看终点，都有测试（`test_the_brief_names_only_a_place_the_rules_take`）。

## 2. 重跑种子脚本会扩大"一直拦"的范围

```python
# scripts/seed_longmove_danger.py:78   每一条撤退开始里够线的怪
mem.learn(mobs, e["map"], lv, levels, t, seed=True)
# longmove/danger.py:346                 已有的条目也打上
if (seed or seeded(e["name"])) and e.get("seed") is not True:
    e["seed"], changed = True, True
```

脚本读 `logs/archive/common-*.jsonl` 和 `logs/common.jsonl`（`:58`），不分日期，碰到的条目不管是新建的还是走路时学到的都打 `seed`。Supervisor 说的"种子"是 2026-12-08 那次的输出，今天一直拦的只有 Mor'Ladim 和 Ursol'lok。我在 `%TEMP%` 里用线上 `danger.json` 的副本和线上日志（只读）照脚本的循环跑了一遍：读到 44 次撤退开始（12-06 1 次、12-07 13 次、12-08 26 次、12-09 4 次），唯一的变化是 `0|Boulderfist Mauler`，seed 从无到 True，`always` 从 None 到 `seed`。它是 38 级精英，记忆里 9 个位置都是走路时学到的，打上标记的那一行是 `2026-12-09T10:58:39.99Z`（party_level 30，map 0）。

重跑以后，这 9 个位置不论多旧都拒绝出发、让规划的路线停下。Boulderfist 营地里常年有同名的怪，有人看得到却看不到它的情况很少，删点也很难替它清掉。这和 Supervisor 接受的"学到的生物照 120 秒"相冲突，也是 STV 那 30 分钟的同一种卡法。`README.md:103` 的初始数据一条仍写着"合入 → 趁旧版还在跑时跑种子 → 只重启 longmove"，照着做就会触发。

改法：脚本只给 `SEED_NAMES` 里的名字打 seed（名单就是 Supervisor 定的那份），或者只给这次运行新建的条目打；脚本把会变成一直拦的怪打印出来。README 的初始数据一条写明这次上线不用重跑种子。

## 3. "出发会被拒"的预告看不到从主力出发的那段路

`_with_danger_brief` 的预告就是 `_danger_start`（`engine.py:697`），而 `_danger_places` 跳过离主力 15 码内开始的步行（`engine.py:646`），那段留给出发后的 path_plan 检查。简报一侧又排除了新鲜位置在拦的怪（`engine.py:677-682`）和一直拦的怪（`danger.py:400`）。所以第一段路上真会拦的怪，在 POST /plan 的回答里既没有预告也没有简报。

探针用 `World(LONG)`：从主力出发一段走到 (400, 0, 0)。Samantha 30 秒前在 (200, 10)：plan 的 `warnings` 为 []，没有 `would_refuse`；start 成功；第一次 path_plan 后停下（"规划的路线上有高等级怪：Samantha Swifthoof"），唯一的 move_to 是主力原地停下。守卫岗位 10 分钟前在 (200, 20)：结果一样，停下的文字带"（10 分钟前见过；守卫看到过就一直拦）"。同一个守卫在 cc7b8a1 上，plan 有一句"第 1 段步行路线上：10 分钟前在这附近见过 Tarren Mill Deathguard（55 级），现在不挡路"，然后走路继续。

队伍不会因此走进怪里，它停在第一步之前，停下的文字也给了 `ignore_danger` 的写法。代价是执行者看 plan 没有 `would_refuse` 就出发，多一个来回。单段步行是最常见的情况，这时预告只管终点。STV 那天的三次里，13:13:43 和 13:17:22 都是这种"规划的路线上"停下，只有 13:19:08 是出发被拒。

改法：预告时对从主力出发的那段也按直线查一次（简报已经这样做：`_danger_places(..., from_main=True)`），命中时另写一句"按现在的危险记忆，出发后第 1 段路线可能会停（按直线判断，出发后按 path_plan 路线再判断）"，放进 `would_refuse` 或单独的键。不改的话，README 写明预告不含第一段。

预告的位置也和 README 不一致。`README.md:90` 写"会被拒时在 `warnings` 最前面加一句"，代码（`engine.py:707`）把它放在路线自己的提示之后、简报之前。HTTP 测试按 `warnings[0]` 取它，只因为测试里的路线没有提示。读 `would_refuse` 不受影响。改法：要么把它放到最前面，要么把 README 改成"路线提示之后、旧见闻之前"。

## 4. Supervisor 决定逐条核对

决定 1（msg_fdda1f22866f）：守卫按 guard 标记一直拦（`danger.py:426`），不看 `danger_guards_all`，和已接受的一致。look 满 40 的人不作证、其他人照算：`engine.py:519` 按人跳过，代码对，但测试只测了"他满了就不删"，没测"别人照删"（第 5 节 Z4）。POST /plan 的 `would_refuse` 和文字都有，缺口见第 3 节。墓碑挡固定 NPC 名录：cc7b8a1 起就有，`test_the_atlas_does_not_bring_a_dropped_place_back` 守着。

决定 2（msg_6a79c9cf5c7f、msg_2aa2bbba7b6f）：只有 seed 且 rank 在 `BIG_RANKS` 的才一直拦，普通种子照 120 秒、进简报，走路时实时的 look 照样为它们停下。线上副本的结果见开头。和字面有一处不同：`SEED_NAMES` 不只在读旧文件时补，`learn` 每次也按名字补（`danger.py:346`），而且不分地图。README:103 写明了；今天这五个名字各只在一张地图上，没有实际差别。

决定 3（msg_2aa2bbba7b6f）在 `http.py:319`（校验和 start 相同）和 `engine.py:980-982`（名单同时传给预告和简报）。决定 4 在 `danger.py:402-403` 和 `engine.py:677-682`；`_note_old_path` 只追加文字。

已接受的三项和代码一致，只有两处要说明。"学到的生物照 120 秒"会被第 2 节的种子重跑打破。`danger_dropped` 的 300 秒从上一次删点算起，静默的那次也算，所以一个每 60 秒循环一次的位置整段只记一行，而不是每 300 秒一行（`test_a_place_dropped_again_soon_after_logs_no_second_line` 正是这样断言的）。

## 5. 测试、变异和不稳定的那条测试

`python -m unittest discover -s longmove/tests -t .` 在 worktree 里跑 408 条。设 `PYTHONIOENCODING=utf-8` 连跑 3 次全过。不设时 `test_http.Live.test_bounded_run_passes_the_body_file_and_stops_at_the_limit_even_with_a_grandchild` 每次都挂：子进程的 stdout 是 cp1252，打印"第一行"时 UnicodeEncodeError。三份 `%TEMP%` 副本并行跑时，同一条在其中一份里又挂了一次，原因不同：它列出 `tempfile.gettempdir()` 里所有 `longmove-notify-*` 文件，看到了另一份正在跑的 notify 正文文件（`test_http.py:510`，"the body file is removed"）。这条测试来自 d4f887b，不在这次 diff 里。任务说明里那次负载下的失败可能就是它（possible：同一用户 `%TEMP%` 里任何别的 longmove 测试或服务写的正文文件都会让它挂；要确认得看那次的报错是不是 "the body file is removed"）。改法：测试只检查 `bounded_run` 自己建的那个文件，或者给它单独的临时目录。

`python longmove/tests/mutations_danger.py C:\Users\Administrator\AppData\Local\Temp\2\wdfu-mut`：基线 149 条全过；新测试跑 27d8975 是 44 条挂 41 条，修改轮测试跑 cc7b8a1 是 24 条挂 21 条，不挂的三条正是 R1、R2、R3（cc7b8a1 的行为本来就对，只是没测）；97 条变异全部被杀，没有靠导入错误被杀的。

我另加的 14 条在 `%TEMP%\wdfu_review_mutate.py`（副本 `%TEMP%\wdfu-mine`），9 条被杀。存活的 5 条里有 2 条不算空白：Z2（"已经在范围里"的终点规则去掉 `d <= radius`）是等价变异，因为 `d_here <= radius` 加上 `d < d_here - 5` 已经推出 `d < radius`；Z13（`/plan` 也读 `ignore_danger_in_view`）只改了校验，plan 不用这个值。另外 3 条是真空白。Z4：只要有一个人 look 满 40，所有人都不删点，没被杀，说明决定 1"其他人照算"那半句没有测试。Z3：300 秒内的静默删点不再标脏，没被杀，没有测试检查那次删点会写回文件；这里回归时，重启会把守卫岗位从文件里带回来，而守卫又一直拦。Z7：预告挪到简报文字之后，没被杀，`README.md:90` 写的位置没人守着。

`test_a_plan_with_ignore_danger_says_no_refusal_for_them`（`test_engine.py:2172-2175`）前半段的夹具无效。两条 `sam_entry` 的键都是 `0|Samantha Swifthoof`，`Memory` 读到第二条时把第一条（30 秒前在终点）覆盖了，只剩 1000 秒前的那个位置。探针：不带 `ignore_danger` 时这个 plan 本来也没有 `would_refuse`，所以"ignored: no note"这一半什么都没测。预告不理 `ignore_danger` 的变异（Z5）是靠 `test_http.DangerPlan` 才被杀的。改法：两个位置放进同一个 `sam_entry`，并先断言不带 `ignore_danger` 时有 `would_refuse`。

</details>

<details>
<summary>File map</summary>

- `longmove/danger.py`：`SEED_NAMES`、`seeded`、`big_rank`、`describe_kept`、`Memory.always`；读文件时补 seed；`learn` 的 `gone` / `seed` 参数；`hits` 的 always 和 latest；`_hit` 在候选里挑；`forget_unseen` 的 `keep_npc_since` 和 `again_s`；`_bury` 返回上次删点时间；`state` 的 `seed` / `always`。
- `longmove/engine.py`：`DANGER_DROP_QUIET_S`、`danger_lock`、`_recent_since`；`_forget_unseen` 的保留和静默；`_learn_sightings` 的 `gone`；`_danger_text` 的"一直拦"；`_with_danger_brief` 的预告和 `would_refuse`；`make_plan` 只读一次 view，收 `refuse_note`、`ignore_danger`；`_make_plan(v, ...)`；`danger_state` 拿锁。
- `longmove/http.py`：`/plan` 收并校验 `ignore_danger`，传 `refuse_note=True`。
- `longmove/config.py`：只改注释。
- `longmove/README.md`：W-D 一节的守卫 / 种子例外、预告、30 秒保留、静默删点、回滚，接口表和设置表。
- `scripts/seed_longmove_danger.py`：`learn(..., seed=True)`。
- `longmove/tests/test_danger.py`：`FreshFix`、`SeedScript`。
- `longmove/tests/test_engine.py`：`DangerFreshFix`，STV 测试设 `look_ok` / `look_full`。
- `longmove/tests/test_http.py`：`DangerPlan`，plan 调用多了 `refuse_note`。
- `longmove/tests/mutations_danger.py`：变异检查（97 条）。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-danger diff 9f04fa2..732e08b`。

</details>

VERDICT: APPROVED
