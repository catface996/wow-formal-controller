# longmove W6a 复审：按水面走的修改轮和 W1–W5 批准后低项（96621d9..e80213f）

审查范围：`git diff 96621d9..e80213f`，worktree `C:\Users\Administrator\Desktop\wow-breath6a`，分支 breath-w6a，从 live main 2d0ffcb 切出（96621d9 只加了原审查文件）。四个提交：ab35c10（W6a d2526c9 的 cherry-pick）、0e52ea6（28bcfcf，W5 停在水面线）、67c428f（W6a 修改轮）、e80213f（W1–W5 批准后低 1–3）。对照 `reviews/review-breath-w6a-20261209.md`（2 中、9 低）和 `reviews/review-breath-w1-w5-postapproval-20261209.md`（3 低），按 Supervisor msg_73b10123f57e、msg_c0385a19d72d、msg_92a96be42322 的决定判断。行号都按 e80213f。

两个中项、九个低项和批准后的三个低项都按 Supervisor 的决定改了，实现者的 93 个变异都被测试杀掉。入水时水面线先取主力最后一次不在游泳时的 z 减 1，游泳开始那一轮再把正在走的那一步按水面线重发：原审查员的 `replay.py` 在新代码上 63 / 64 秒到对岸，每人最多在水下 1 秒（28bcfcf 上是 93 秒，状态不滞后时治疗、法师各在水下 30 秒，滞后一轮时五人各 28–30 秒）。主力不游泳时 longmove 和 2d0ffcb 逐条一样，`main_up` 关掉时守护的决策和 2d0ffcb 的 W3 逐条一样。实现者的 6 处偏离都可以接受，第 5 处（entry 可能比水面高好几码）要先在实地试验 D 里确认服务器怎么走。新发现 3 个低项和一组测试缺口，都不挡批准。

**Watch for:** 没有新鲜样本替换的 entry 水面线在离入水点 150 码后被忘掉，主力还在游泳也不再重取，之后的步进点回到河底；探针里 status 一直旧 2 秒时，1280 那条河 49 秒以"这段路线在水下"误停（confirmed，要连续约 32 秒没有新鲜样本才触发）。第 8 条的"连续两轮"数的是 longmove 的 tick，不是采集记录；同一条记录被读两轮时，滞后一轮的下潜者会被当成水面，探针里水面线有一轮落到呼吸线下 2.1 码（confirmed，影响一轮）。陡岸上 entry 比漂浮 z 高 5–9 码，游泳开始那一轮重发的那一步瞄准水面上方，服务器怎么处理"水平移动、终点在水面上方"的 move_to 没验证过（likely 无害，见探针）。

**Verdict**: APPROVED

## High-level view

入水：`_air_track` 按 status 读到的时间记下主力最后一次"不在游泳"的位置（`main_dry`），游泳从否变是的那一轮用它的 z 减 1 码当水面线（`src: dry`）；没有这一点、它不在同一张地图或水平超过 40 码时，才用主力这一轮的 z（`src: here`）。同一轮，正在走的那一步低于水面线就按水面线重发（`step lift: true`），x、y 不变；采集器退避时等到间隔允许的那一轮。岸上那一步本身不改，第一下仍会走进水下一两秒。

水面样本：只用 status 比位置旧不超过 1.5 秒的人；主力自己是这样的样本时，比它高 3 码以上的不算。比 entry 低的样本要同一个人在差不到 0.5 码的高度连续两轮出现才换掉 entry，高的马上换。这里有两个缺口：两轮是 longmove 的两次 tick，同一条采集记录被读两次也算；entry 一直没被换掉时，150 码后就被忘掉，而主力还在游泳时不会再取 entry，水面线变成没有。

停下：主力的 status 说在游泳、又在水面线下时，所有停下都停到它 x、y 上方的水面线，W5 等待中水面线第一次知道或升高 0.5 码以上再停一次。批准后低 1 让同一次潜水的新一轮等水按主力现在的位置再往上停一次；什么都找不到时它原地停（偏离 6），这一支没有测试。

守护 `main_up`：卡住 10 秒、主力（另一个人）在它上面至少 1 码的水里能呼吸时，第 1 段（剩 30 秒以上）就上浮。Supervisor 要加的 `breath_main_above` 开关默认关，关着时和 2d0ffcb 的 W3 逐条一样。打开时它只在不是"站着打架"时生效，真实战斗里不会触发；赶路不还手里会触发（符合 msg_c0385a19d72d），这一点和主力的几个条件（距离、地图、活着、status 年龄）没有测试。

验证：e80213f 上 decide 1,194、longmove 468、collector 280、common 160、lootplus 272、route 16 个测试全部通过，check.js 121,717 项通过、0 失败。我另写的 27 个变异杀掉 9 个，存活的 18 个里 15 个是真实的测试缺口。

<details>
<summary>Issues (4)</summary>

1. **entry 水面线 150 码后被忘掉，游泳中不再重取**（低，confirmed）— `longmove/engine.py:2719-2723`、`2725-2737`、`2750-2751`：entry 只在被 seen 换掉或上岸时结束，不按 150 码忘；或者让"有人在水面线下 0.5 码以内能呼吸"的确认对 entry 也生效，确认用 W5 的 `_air(m) == "ok"`（status 10 秒内），不用 1.5 秒的样本条件（确认不改变水面线的高低）。游泳中水面线从有变成没有时清掉 `w["sent"]`，免得主力在已到的水面点上站 6 秒被记卡住。补一个"status 一直旧 2 秒、河长超过 150 码"的用例（我的变异 x26 存活）。
2. **"连续两轮"按 tick 算，不按采集记录**（低，confirmed）— `longmove/engine.py:2743-2749`、`2756`：`seen_low` 同时记下这一轮 view 的 `ts`，只有更新的记录里同一个人还在同一高度才换掉 entry；补一个"同一条记录读两轮"的用例。
3. **entry 可能比水面高 5–9 码**（低，likely 无害，等实地确认）— `longmove/engine.py:2446-2451`、`2728-2733`、`2774`：实地试验 D 在 C 之前做。D 不通过时再加上限：主力自己是新鲜的能呼吸样本时，entry 比它高 3 码以上就立刻按它算，不等两轮。
4. **修改轮和 main_up 条件的存活变异**（低，confirmed）— 我的存活变异：x1（"连续两轮"变成"两次"）、x2（走的那一步本来就高于水面线时不该重发）、x4（swimming 不知道时不算不在游泳）、x5（entry 的 40 码限制）、x6（终点在水下的停下只在走到路线最后一点时）、x8（等待中再停一次的 0.5 码门槛）、x11 / x12（拾取、休息暂停里不输出 `swim`）、x25（偏离 6：什么都找不到时原地停）、x26（第 1 条）、d1–d4（`main_above` 的距离、地图、活着、status 年龄）、d6（赶路不还手里的 `main_up`）。加开关时再补"开关关着时 MainAbove 的场景照 W3 在剩 30 秒上浮"的用例。

</details>

## 实地试验清单（给 Supervisor，替换原审查的清单）

地点：一条浅、静的河或湖，最深处在水面下 4–8 码（比呼吸线深，旧行为会潜下去，守护上浮一次只要 1–2 秒），横渡 40–80 码，沿路线在水里的那段不超过 150 码；两岸坡缓、能走，至少一边有一段 20–30 码的缓坡通到水里（试验 C 用）；40 码内没有桥、悬崖、水下洞、瀑布或第二层水面；60 码内没有敌对怪；不在副本。

准备：服务跑的是合并了 W6a 的代码（试验 E 要等开关那个提交），Supervisor 重启后看 `GET /api/longmove` 的 service pid 是新的。采集器不在退避（status_s 1，状态里没有 `busy_retries`，采集器日志里没有 backoff），`data/snapshot.json` 里五人的 `status_age_s` 都不超过 1。五人满血满蓝、不在战斗，五个守护都开着；`decide/config.json` 的 `breath_main_above` 在 0、A、B、C、D 里保持关。舵手在旁，随时可以 `POST /api/longmove/stop`，也可以对任何人 move_to 他自己的 x、y、z+30。出发前用 `POST /api/longmove/plan` 从 C 的起点规划到对岸：walk 段在水里的检查点要比岸边低 4 码以上，从起点算 40 码的那一点要落在水里，否则挪起点。

建议顺序 0 → D → A → B → C（→ E）：D 回答服务器怎么处理瞄准水面上方的点，C 里重发的那一步就是这种点。

0. 量呼吸线、漂浮 z 和岸边。五人浮在水面，记下漂浮 z。舵手对盗贼 move_to 他自己的 x、y、z−1、z−2、z−3，每次停 3 秒，看 `decide_Owenblade.jsonl` 在哪一步出现 `breath: notice`，那就是呼吸线，然后 z+30 浮回。再让主力在 C 的路线上走到水边、刚好还不在游泳的地方站一下，记下它的 z（"岸边 z"，C 里 entry 的 z 应该接近它）。
1. 试验 D（第 5 处偏离）：longmove 不在跑，五人浮在水面不动。舵手对盗贼依次 move_to (x+8, y, 漂浮 z+3)、(x+8, y, 漂浮 z+6)、(x, y, 漂浮 z+6)，每次 3 秒后记位置和回复；再在离岸 5 码处朝岸、朝河心各发一次 (±8, 漂浮 z+3)。
2. 试验 A（W6a 本身，从水里出发）：五人都浮在水面、没有呼吸条（或在回）时，`start` 到对岸（`brief: true`）。
3. 试验 B（W5 停在水面线、第 3 条再停）：A 走到水中间时，舵手对主力 move_to 它自己的 x、y、z−6，把它压到呼吸线以下。
4. 试验 C（第 1 条 a、b，现在算通过与否）：五人在岸上离水 20–30 码，`start` 到对岸，第一步 40 码直接走进水里。做两次，第二次换一个方向或换一边岸。
5. 试验 E（可选，开关提交以后）：`breath_main_above` 打开，longmove 不在跑，主力浮在水面。舵手把治疗 move_to 到主力 x+2、主力 y、呼吸线 −3，然后不再管它。

通过标准：

- D：前两次游到 x+8 附近（±2 码）、仍在水面，第三次停在水面不动，算通过。回 ERR、不动、往岸上走或往别的方向走，算不通过：报 Supervisor，第 3 条的上限要加上，再做 C。
- A：第一条 `swim_surface set` 是 `how: seen`（走路开始时主力已经在游泳，没有 entry），z 和漂浮 z 相差不超过 0.5，`floor_z` 至少比呼吸线高 0.5。主力游泳期间每条 step 的 `to.z` ≥ `floor_z`，抬高的都带 `swim_z` 和 `path_z`，`to` 的 x、y 离 /plan 检查点连线不到 1 码，`step.at.z` 在 `swim_z` −0.5 到 +1.5 之间。`set` 之后到上岸前，五人的 decide 日志里没有 `breath notice`。没有 `stuck`、`wait water`、`wait group`，以 `end` 到达；上岸时有一条 `swim_surface end`（`why: ashore`），之后的 step 不带 `swim_z`。`GET /api/longmove?brief=1` 和页面在水里时有"按水面 z … 游（… 能呼吸）"。
- B：出现 W5 `wait key water`，主力自己缺氧时有 `dive`（`floor: true`）；`halt` 带 `floor: true`，`at.z` 等于当时 step 的 `swim_z`（±0.2），x、y 离主力当时的位置不到 1 码；等待原因写"主力上浮到水面 z X"。主力 2 秒内回到水面线，`decide_Owentank` 出现 `breath ok`，`resume key water` 的 `after_s` ≤ 5，主力掉气不超过 5 秒；之后的 step 继续带 `swim_z`；没有"主力第 2 次 … 这段路线在水下"的停下。
- C：第一条 step 的 `to` 在河底、不带 `swim_z`（预期，不改）。主力第一次读到在游泳的那一轮有 `swim_surface set`，`how: entry`、`src: dry`，z 接近第 0 步的岸边 z，`floor_z` = z − 1；出现 `src: here` 要记下（没找到岸上的点）。同一轮要么有 `step`（`lift: true`、`again: true`，x、y 和第一条 step 一样，`to.z` = `floor_z`），要么主力已经缺氧，有 `dive`（`floor: true`）和 `halt`（`floor: true`）。2–3 秒内有 `swim_surface set how: seen`，z 和漂浮 z 相差不超过 0.5，之后的 step 不低于它的 `floor_z`。主力、骑士、盗贼每人最长 `no_air_s` 不超过 5 秒，W5 等水合计不超过 5 秒，入水没有引起任何守护上浮（`breath surface`），以 `end` 到达。治疗、法师在主力 5 码内的水下时，开关关着可能要等到剩 30 秒才上浮（原审查第 4 条，开关默认关）：记下他们的 `no_air_s`，超过 5 秒算这个已知缺口，不算 W6a 不通过。
- E：10–12 秒内治疗有 `breath stuck`、`unfollow`（`early: true`、`main_up: true`）、`surface`（`how: up`、`main_up: true`），然后 `ok`（`main_up: true`），整个过程剩气都在 30 秒以上。

要看的字段：`logs/longmove.jsonl` 的 `swim_surface`（state set / end，how entry / seen，src dry / here，who，z，floor_z，at，why ashore / far）、`step`（to、at、swim_z、path_z、again、lift）、`halt`（at、floor 或 air、frm、yd）、`dive`（at、n、air、floor）、`wait` / `resume`（key water，why 里的"主力上浮到水面 z X"或"主力回到最后能呼吸的点"，after_s）、`stuck`（at 现在是主力真实位置）、`path`（at）、`end` / `stop`（why，包括"终点 … 在水面下 N 码"）、`air_walk`、`air_ok`；`GET /api/longmove?brief=1` 的 `swim`、`wait_key`、`wait`；五人 `logs/decide_<名字>.jsonl` 的 `breath` 行：notice / important / warning（left_s、no_air_s、age_s、at）、stuck、unfollow（early、main_up）、surface（how、why、early、main_up）、ok（no_air_s、low_s、early、main_up）、dry；`data/snapshot.json` 每人的 `status_age_s`（超过 1.5 的人不算水面样本）；采集器日志有没有 backoff。

停止规则：任何人出现 `breath important`（剩气 ≤ 30 秒），舵手 `POST /api/longmove/stop`，对还在掉气的人 move_to 他自己的 x、y、z+30，确认出现 `ok` 行；C 里如果是主力 5 码内的治疗或法师、开关关着，记成第 4 条的已知缺口。W5 `wait water` 超过 20 秒，停。出现 `swim_surface set how: seen` 以后任何一条 step 的 `to.z` 低于第 0 步量到的呼吸线，立刻停，这说明 W6a 失效。过河途中出现 `swim_surface end why: far`（40–80 码的河里不该有），停，记下前后的 `swim_surface` 行（本文第 1 条）。主力离开路线（离 /plan 检查点连线超过 10 码）或朝两岸以外的方向走，停。第一次出现 `stuck` 就停，记下事件里的 at 和主力真实位置。出现"主力第 2 次 … 这段路线在水下"的停下，记成误停。开打、采集器开始退避，或者有人的 `status_age_s` 连续 5 秒超过 1.5，停，这一轮不算。D 里盗贼往岸上走或离起点超过 10 码，停，把他送回水面。

<details>
<summary>Details</summary>

### 修改轮逐条核对

改动位置（都有用例，实现者对应的变异都被杀）：第 1 条 a) `engine.py:2446-2451`、`2725-2737`，b) `2676-2688`、`2886-2887`，用例 `WaterBankEntry`（`tests/test_engine.py:1262`），README `169`；第 2 条 `2765-2782`；第 3 条 `2483-2496`；第 5 条 `1828-1849`；第 6 条 `2799-2808`；第 7 条 `2793-2797`；第 8 条 `2743-2749`；第 9 条 README `170`（Supervisor 决定 3）；第 10 条 `2822-2838`、`page.js:41`；第 11 条 M10、M13、M16、M21；批准后低 1 `2553-2564`、低 2 `2605-2606`、低 3 的 y2、y5、y7。`water_dives_max` 仍是 2。原审查员的 `deep.py` 在新代码上：终点 z 2 时 32 秒以"在水面下 18 码"停下（以前约 54 秒以"卡住了"停下），z 4.4 停、4.6 到达，边界正好在水面线下 15 码。

### 实现者的六处偏离

1. 守护 `main_up` 不在开关后面（开关按 msg_92a96be42322 评完再加，这里只判断开关两边）：关着和 2d0ffcb 的 W3 一样，见下面"守护 main_up：开关两边"。打开也安全：它只在 `stuck(c, r) and not standing_fight(c)` 的分支里（`decide/trees/breath.py:229-233`），真实战斗里不会触发（`test_not_in_a_standing_fight`，fix6 两个变异被杀）。它让守护在第 1 段就停跟随、往上 30 码、一直做到能呼吸，期间树的其他规则和骑士的救人组不跑（`paladin.breath_acting`），都只在不是站着打架的时候。
2. 第 8 条更严（同一个人、差不到 0.5 码、连续两轮）：安全，代价只是 entry 偏高时多留一两轮。缺口是"两轮"按 tick 算，见第 2 条。
3. 只看 `status_age_s`、不加快照年龄：安全。`status_age_s` 是这一轮的开始时间减去 status 读到那一轮的开始时间（`collector/runner.py:790`），正是 status 和位置之间的差；快照本身旧了，所有人的位置和 status 一起旧，主力的位置也来自同一条记录，彼此还是一致的，而超过 `snapshot_max_age_s` 的快照根本不走路。
4. 重发的是正在走的那一步，只抬 z：安全。这一步服务器已经在走，重发不会新增一段穿过岸边的路；剩下的距离是 40 码减去已经在岸上走的那段，主力走到它 6 码内后照常换成 8 码一步。变异 x3（改成按新的 8 码点重发）被 `test_seq_1331_the_step_is_sent_again_at_the_floor` 杀掉。
5. entry 可以偏高、3 码上限只管样本：可以接受，但要实地确认，见第 3 条。
6. 批准后低 1 不管 `water_air` 是点还是 "here" 都生效：安全。`_main_up` 这时找得到水面线或能呼吸的点就往上停，比 2aa120e 什么都不发好；什么都找不到时原地停，这和 W5 第一轮等水的"否则原地"一样。原地停可能顶掉主力守护正在发的上浮，最多 3 秒（守护每 3 秒重发，上升算进展）。这一支没有用例（x25 存活）。

### entry 水面线在 150 码后被忘掉（低，confirmed）

`_swim_floor` 每轮先检查"离记下水面的地方超过 150 码就忘掉"（`engine.py:2719-2723`），这对 entry 也生效。entry 的"记下水面的地方"只在被 seen 换掉时更新：确认条件只在 `seen` 分支里（`2750-2751`），比 entry 低的样本如果没满足两轮条件，什么都不改。entry 只在游泳从否变是的那一轮取（`2725`），所以主力一直在游泳时，忘掉之后水面线就是"没有"，直到出现一个新鲜样本。

只要有新鲜样本，主力自己浮在水面呼吸两轮就会换掉 entry，问题不会出现；探针里退避时 status 的年龄按 0、1、2 秒轮转也没问题。触发条件是连续约 32 秒（游 150 码）没有一个 status 不超过 1.5 秒的样本，例如 status 一直读失败。探针（BankWorld，seq 1280 那条约 290 码的河，path_plan 从成员现在的位置规划，status 每轮都旧 2 秒）：

```
  6 s  swim_surface set entry dry z 22.2 floor 21.2；lift
  7 s  dive n 1 floor；halt floor 21.2；3 秒后 resume
 10-30 s 每一步都在 z 21.2，正常游
 31 s  swim_surface end why far（离入水点 150 码），主力还在游泳，没有新的 entry
 32-37 s 主力在水面点上站着：w["sent"] 是路线高度的点（z 13.4），主力在 z 21.2，离它 7.8 码，不算到点也不算重发
 38 s  stuck still，重新规划；之后的步进点在河底（z 16.0、14.2、13.2）
 41 s  dive n 1，回到最后能呼吸的点；46 s resume
 49 s  dive n 2 → stop "主力第 2 次在 [-11122.5, 396.8, 14.2] 附近潜到水下没气（这段路线在水下……）"
```

一条能过的河被当成"路线在水下"交回执行者，期间每人在水下 5–9 秒。W5 的缺氧判断用的是 10 秒的 status 上限，所以 W5 照常工作，水面线却因为 1.5 秒的上限一直没被确认。改法见 Issues 第 1 条：entry 不按距离忘，或者确认改用 W5 的 `_air(m) == "ok"`（只移动"记下水面的地方"，不改高低，用旧一些的 status 没有风险）；游泳中水面线消失时清掉 `w["sent"]`。`test_forgotten_ashore_or_150_yd_on` 只测了 seen 的情况，"entry 不按距离忘"的变异 x26 存活。实地试验的河不超过 150 码，看不到这一条。

### 同一条采集记录读两轮（低，confirmed）

longmove 每秒 tick 一次，每次都重新读 `data/snapshot.json`（`live.py:587-596`），不看这条记录上一轮是不是已经读过；采集器也是每秒一轮（日志里的 summary：60 秒 60 轮），两个循环不同步，同一条记录被连续读两次是常有的事。第 8 条的规则把 `(名字, z)` 记在 `w["seen_low"]`，下一次 tick 同一个人同一高度就换掉 entry（`engine.py:2747-2749`）。同一条记录读两次时，这个"下一轮"其实是同一份数据，滞后一轮的下潜者就被确认了。

探针（seq 1331，status 比位置旧 1 秒，每条记录读两轮）：4 秒 entry dry z 30.6（floor 29.6，W5 halt 到那里），5 秒 seen Owenblade z 16.8，水面线 15.8，比呼吸线 17.9 低 2.1 码；6 秒主力自己在 z 20.3 呼吸，水面线升到 19.3。影响只有一轮，每人在水下最多 2 秒，因为更高的样本马上替换。改法：`seen_low` 同时记下 view 的 `ts`，只有更新的记录才算第二轮。

### entry 的高度和服务器（低，likely 无害）

entry 取的是主力最后一次"不在游泳"时的 z，那是岸上或浅滩上的一点，离水最远一轮的路（约 7 码）。坡缓时它比漂浮 z 高 0.5–2 码（seq 1280：22.2 或 24.5 对 21.7）；坡陡时高很多（seq 1331：26.6 对 20.3；World 的 `status_age_s` 是 0.2 时，"读到时的位置"取到上一轮，30.6 对 20.3）。W5 的停下是竖直方向的，和 A_breath 的 z+30 一样，杜斯伍德的日志里服务器都把人停在水面。没验证过的是游泳开始那一轮重发的那一步：水平走十几码、终点在水面上方 5–9 码。

我在 BankWorld 上做了一个更坏的服务器：水平距离超过 1 码、终点高于水面 2 码以上的 move_to 不执行（竖直的照常）。结果（两处入水，每人最长在水下秒数 / 到达用时）：

```
                                   1280            1331
原测试（status 旧 1 秒）             1 s / 64 s      1 s / 18 s
同上，坏服务器                       1 s / 64 s      2 s / 22 s
陡岸（entry 比漂浮 z 高 8 码）        1 s / 65 s      1 s / 18 s
陡岸，坏服务器                       2 s / 68 s      2 s / 22 s
退避（status 年龄 0、1、2 轮转）       3 s / 66 s      0 s / 17 s
status 不滞后                        0 s / 63 s      0 s / 17 s
```

主力自己浮在水面呼吸两轮就换掉 entry，之后的重发按新的水面线，所以坏服务器也只慢几秒。剩下的未知是服务器会不会把这种点当成"网格外的点"往岸上走；试验 D 回答这个问题。D 不通过时再给 entry 加上限：主力自己是新鲜的能呼吸样本时，entry 比它高 3 码以上就立刻按它算。

### 守护 main_up：开关两边

关着：我在副本里把 `due()` 的 `main_up` 分支关掉（`breath.py:232` 改成 `if False and main_above(c)`），用 2d0ffcb 的 1,187 个守护测试记录每次决策（节点、动作、错误、这一轮呼吸条是否在掉）：902 个有决策的测试、26,957 次决策，在 2d0ffcb、e80213f、关掉 `main_up` 的 e80213f 上完全一样。e80213f 自己的守护测试在关掉的副本上只有 MainAbove 的 3 个失败，都是要求 `main_up` 发生的；不触发的 3 个照常通过。2d0ffcb 的测试里没有"卡在一个能呼吸的主力下面"的场景，所以开着的 e80213f 和 2d0ffcb 也一样。

打开：主力的条件是活着、同一张地图、它自己的 status 不超过 10 秒、说在游泳、呼吸条没在掉、40 码内、至少高 1 码（`breath.py:237-255`）。其中距离、地图、活着、status 年龄四个条件去掉都没有测试失败（d1–d4），赶路不还手里改成不触发也没有（d6）。开关提交里还要一起改的文字：渲染的 stuck 行和 KEY_TIP（`heal-guard-app/renderer/renderer.js:588`、`602`）、五棵树的 [A0]、`决策树/*.md`、`decide/README.md:54` 和 `longmove/README.md:175` 现在都写成"主力在上面的水面能呼吸时不等 30 秒"，开关默认关以后要写成"只在 `breath_main_above` 打开时"。

### 主力不游泳时、loot+ 和危险检查

用 2d0ffcb 的 `longmove/tests/test_engine.py`（286 个测试，266 个有调用），给各个 World 的 `call`、`log` 包一层记录，分别跑 2d0ffcb 和 e80213f 的引擎：256 个逐条一样（notify 的随机 id 除外），不同的 10 个第一处差别都是一条 `swim_surface`，都是主力在游泳的测试。给每一轮每个人补上 `status_age_s: 0.5`、`breath: None` 再跑，还是这 10 个。原审查员的 `trace.py` / `cmp2.py` 得到同样的 10 个。其中 3 个 `WaterDuskwood` 在新引擎上失败，是预期的：它们断言 W5 在河底路线上第二次潜水就停下，开着 W6a 时同一条河 50 秒到达，有人缺氧 1 秒，没人要守护上浮；新分支跑这几个测试时把 W6a 关掉。

loot+ 和拾取：暂停里 `_walk` 不跑，水面线不更新，`swim` 不输出（`self.lt`、`self.lp`、`SWIM_QUIET`，x11 / x12 存活：没有用例）；`_air_track` 在暂停里照常跑，暂停中主力下了水，恢复后的第一轮仍按最后的岸上点取 entry。危险检查（`_danger_ahead`、`_danger_path`）拿到的是路线高度的主力位置，比真实位置低一个水深（几码），门槛是 40 / 100 码。

### 测试、变异和原审查员的工具

在 `%TEMP%\2\w6a-fu\e80213f`（`git archive` 出来的副本）里前台运行，`PYTHONDONTWRITEBYTECODE=1`；2d0ffcb 上同样的六套是 decide 1,187、longmove 432、collector 280、common 160、lootplus 272、route 16。check.js 的 `logs` 是主工作树 `logs/*.jsonl` 的复制品，没有建 junction，57,035 条真实日志行没有一条缺格式。

`python decide/tests/mutations_breath.py` 在 wow-breath6a 里跑（脚本只读工作树，复制到 `%TEMP%\2\mut-breath-*`）：基线（decide 6 个模块、`longmove.tests.test_engine`、`test_http`）通过，93 个全部被杀，副本里 0 个 `__pycache__`，副本已删除。

我另写的 27 个（`%TEMP%\2\w6a-fu\tools\mutate_fu.py`，结果在 `mut_fu.json`），9 个被杀。存活的 18 个里，x7（终点在水下的停下也看半路的规划）、x19（新的一趟不清 `main_dry`）、x20（`_main_up` 不看游泳标志：缺氧本身就要求在游泳）基本等价，不用补；其余 15 个列在 Issues 第 4 条。

原审查员的工具（`%TEMP%\2\w6a-review\`，复制到 `%TEMP%\2\w6a-fu\tools\` 后跑）：`replay.py` 不滞后时 2d0ffcb 10 秒以第二次潜水停下，e80213f 63 秒到达、没人缺氧；滞后一轮时 2d0ffcb 11 秒停下，e80213f 64 秒到达，三人各缺氧 1 秒。`deep.py` 和 `trace.py` 的结果见上两节。我的探针在 `tools\bank_probe.py`（结果 `bank_probe.out`）和 `tools\dbg_lag2.py`（`lag2_1280.out`）。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`_swim_floor`（entry 的 dry / here、`swim_start`、两轮换 entry、确认）、`_surface_sample`（1.5 秒、3 码上限）、`_air_track` 记 `main_dry`、`_walk` 里的 lift 和 `_deep_end`、`_halt_main` 对所有停下套 `_at_floor`、`_main_up` / `_up_text` / `_water_raise`（W5 停在水面线和再停一次）、`_real`、`_swim_text`；批准后低 1（同一次潜水的新等水再往上停）、低 2（`_air(mm) == "ok"` 才清 `water_air`）。
- `longmove/config.py`：`surface_margin_yd` 1、`surface_near_yd` 40、`surface_forget_yd` 150。
- `longmove/page.js`：页面显示"游泳：…"。
- `longmove/README.md`：W6a 一节（入水、样本、遗忘、停下、终点在水下、日志、守护）、配置表、流程图、批准后低 1 / 低 2 的计时说明。
- `longmove/tests/test_engine.py`：`SwimSurface`、`WaterBankEntry`（`BankWorld`、`BANKS`）、`SwimFixRound`、`WaterPostApproval`；`WaterDuskwood` 改为关掉 W6a 跑。
- `decide/trees/breath.py`：`main_above`、`due()` 的 `main_up`、第 1 段不结束 `main_up` 的上浮、`EARLY`、日志的 `main_up`。
- `decide/trees/healer.py`、`mage.py`、`paladin.py`、`rogue.py`、`tank.py`，`决策树/*.md`，`decide/README.md`：[A0] 和说明文字。
- `decide/tests/test_breath.py`：`MainAbove`，赶路不还手里骑士、盗贼的用例。
- `decide/tests/mutations_breath.py`：w6a 和 bpa 两组变异（共 93 个）。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`main_up` 的文字和断言。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-breath6a diff 96621d9..e80213f`。审查用的副本、脚本和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\w6a-fu\`。

</details>

VERDICT: APPROVED
