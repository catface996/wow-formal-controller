# 水下淹死修法 W1–W3 / W5 修改轮复审

审查范围：`git diff 1412b7a 27f8c11`（27f8c11 一个提交），对照上一轮 `reviews/review-breath-w1-w5-20261209.md`（0 高、3 中、6 低）和 W6a 审查转来的低项 (a)。行号都按 27f8c11。

这一轮把上一轮的 3 中、6 低和 (a) 都改了：上浮方式里"主力的位置"和"自己的岸边点"分成两种轮换；守护和 longmove 在一次上浮之后、出水且呼吸条没了之前不发服务器 follow，改为走到主力站的位置；主力自己缺氧时 longmove 让它回到最后能呼吸的点，同一处第 2 次潜水就停下交回；等水时谁都不发 follow。没人缺氧时，守护决策和 longmove 的调用、事件仍和 2ffe527 逐条一致；四套测试、check.js、实现者的变异脚本（35 个全杀）在 `%TEMP%` 副本里重跑都通过。新发现只有低项，都是这一轮修法的副作用。

Watch for：主力第一次等水期间只要数据断一轮、某人读不到一轮或打一小架，longmove 恢复时就把同一次潜水再算一次，以"主力第 2 次……这段路线在水下"停下交回，而同一条路不断数据时能走到（confirmed）；W3 的"不在战斗"条件放进了 `stuck()`，赶路不还手时卡在水下的治疗 / 法师又每 3 秒重发 follow，到剩 20 秒才上浮（confirmed）；longmove 给刚浮上来的骑士、盗贼每 5 秒发一次 move_to，在水面游时会落后到 35 码、触发等掉队（confirmed）；`water_dives_max` 让任何一段要潜水的路线都在第 2 次潜水时停下，这是要 Supervisor 拍板的取舍（confirmed）。

**Verdict**: APPROVED

## High-level view

没人缺氧时行为不变：守护决策只在呼吸条开始掉之后才和 2ffe527 不同，longmove 的调用和事件完全一样，快照带不带 `status_age_s` 都一样。

守护的跟随等待只在 A_breath 接手过（发了 stop_follow）时开始，到自己的新 status 说不在水里、呼吸条没了或满了才结束；期间离主力 5 码以上就走到主力站的位置（真实点位），主力自己在掉气时不走。在水面一直游时等待不结束，但人一直跟着走，探针里最多落后 6 码。longmove 那一半按 `follow_every_s`（5 秒）发 move_to，在水面游的人会落后到 35 码、让主力停下等他。

主力缺氧时回到最后能呼吸的点（status 读到那一刻主力的位置，同一张图、2–40 码），同一处（20 码内）第 2 次潜水就停下交回。浅水里有 swimming 但没有呼吸条，不算缺氧，正常过浅水不会触发。误触发来自计时修法：`_resumed()` 在打架、休息、数据断了以后把 `water_air` 和 `water_since` 一起清掉，主力还缺氧时下一轮就把同一次潜水记成第 2 次。

"战斗中不算卡住"按 Supervisor 的决定生效：水下原地拉怪的坦克、站着读条的治疗到剩 20 秒才上浮。做法是 `stuck()` 本身在战斗中返回 None，而 b_follow 也靠 `stuck()` 决定卡住时不重发 follow；赶路不还手时 b_follow 在战斗里照样跑，于是 W3 的"卡住不重发 follow"在这种情况下没了。

变异脚本能在副本里重跑（副本要是 git 工作树），35 个变异每个都被对应的测试杀掉，结果可信；脚本不先跑不改的基线，基线坏了会全部显示 killed。我另写的变异有 4 个存活，其中"恢复时不清 `water_air`"正是上面误触发的修法，现有测试分不出来。

<details>
<summary>Issues (5)</summary>

1. **恢复时多算一次潜水**（低，confirmed）— `longmove/engine.py:1294`、`2192-2205`：主力第一次等水时数据断一轮、某人读不到一轮或打一小架，恢复后同一次潜水记成第 2 次，整趟以"这段路线在水下"停下（探针：本来 62 秒走到，变成 8 秒停下）。改法：`_resumed()` 只清 `water_since`、保留 `water_air`；补一个"主力第一次等水时 stale 一轮"的用例。
2. **赶路不还手时卡在水下照样重发 follow**（低，confirmed）— `decide/trees/breath.py:184`、`decide/trees/shared.py:1677-1678`、`1688-1689`，调用处 `decide/trees/healer.py:1429`、`decide/trees/mage.py:2130`：T_travel 里的 b_follow 在 `flags["fight"]` 为真时跑，`stuck()` 返回 None，治疗卡在水下时 follow 每 3 秒重发到剩 20 秒（1412b7a：10 秒后停发、剩 30 秒上浮）。改法：把"不在战斗"从 `stuck()` 挪到 `due()` 的 stuck 分支，b_follow 继续用不看战斗的 `stuck()`，战斗中仍不写 stuck 行；改正 b_follow 说明；补一个赶路不还手的用例。
3. **longmove 给刚浮上来的人 move_to 间隔 5 秒**（低，confirmed）— `longmove/engine.py:2093-2100`、`2131-2132`：在水面游时落后到 35 码，超过 `group_yd`（30 码），40 秒里等掉队 4 次；开始条件是任何一次读到缺氧，比守护宽。改法：`air_walk` 不受 `follow_every_s` 限制，主力走出 4 码或过了 1.5–2 秒就重发；`longmove/README.md:142` 改成"结束条件和守护相同，开始条件更宽"。
4. **水下路段一律走不过去**（低，confirmed，需 Supervisor 定）— `longmove/engine.py:2192-2205`、`longmove/config.py:39-41`：只要 path_plan 的检查点让主力潜水，第 2 次潜水就停下交回（Duskwood 测试 11 秒），2ffe527 能走过的河道现在要执行者处理。改法：Supervisor 确认接受；W6a 合入后再看这个上限。
5. **变异脚本没有基线，另有测试缺口**（低，confirmed）— `decide/tests/mutations_breath.py:118-160`：不先跑不改的基线，基线坏了每个变异都显示 killed；我另写的变异存活 4 个（恢复时不清 `water_air`、主力 status 不新鲜时也发 `air_walk`、离能呼吸的点 0–2 码也算一个点、status 变旧的人出列 `surfaced`）。改法：脚本先跑基线、不过就退出；为第 1–3 条各补用例。

</details>

<details>
<summary>Details</summary>

### 上一轮各条的核对

中 1 已改：`WAYS` 是 `up → air → shore_main → shore_own`（`decide/trees/breath.py:112`），两种岸上由 `shore_main()`、`shore_own()` 分别给点（`breath.py:344-379`）；Hillsbrad 测试的主力放回 (-780, -280, 20)（`decide/tests/test_breath.py:893`），新增"头顶被挡、只有自己走进来的路能走通"的用例（`test_breath.py:708`）。上一轮建议的"主力的点水平太近时跳过"没做，代价是多一个 3 秒的窗口，从剩 20 秒算仍有约 13 秒留给 `shore_own`。

中 2：守护 `breath.py:294-312` 记等待、`decide/trees/shared.py:1695-1703` 执行；longmove `longmove/engine.py:2093-2100`（`air_walk`）、`2111-2134`（`surfaced`、`air_ok`）。中 3：`engine.py:2136-2143` 选点、`2192-2209` 回到那个点。低 4、5、7、8 在 `engine.py:1294`、`2187`、`240-248`、`longmove/live.py:229`、`breath.py:271`、`371`；低 6 按 Supervisor 的决定改在 `breath.py:169-190`；低 9 上一轮存活的 8 个变异现在都被杀掉，`test_http` 改成断言 `member_view` 的值；(a) 把 `_follow` 挪到等水判断之后（`engine.py:2221`）。低 4 和低 6 的改法各带出一个新问题。

### 没人缺氧时与 2ffe527 的逐次比对

decide：把 `decide.runner.decide` 包一层，记下每次决策的节点、动作、错误和那一轮自己的呼吸条是否在掉，用 2ffe527 的 1,142 个 decide 测试分别跑 2ffe527、1412b7a、27f8c11。859 个有决策的测试里，27f8c11 和 2ffe527 有 14 个不同，第一处差别都在呼吸条在掉的那一轮（A_breath 的 move 变成 `A_breath/unfollow` 的 stop_follow），没有一个测试在呼吸条掉之前就不同。27f8c11 和 1412b7a 只差 1 个：`Stages.test_breathing_again_ends_the_episode_and_the_tree_decides` 浮上来后那一轮的 follow 变成不动，是中 2 要的改变。

longmove：给 2ffe527 `longmove/tests/test_engine.py` 里各个 World 的 `call`、`log` 包一层记录，分别跑 2ffe527 和 27f8c11 的引擎。219 个有调用的测试、21,082 条调用和事件，去掉随机的通知 id 后完全一样。2ffe527 的 World 不带 `status_age_s`，新引擎会把这种人当成"不知道有没有气"，所以又给每一轮快照的每个人补上 `status_age_s: 0.5`、`breath: None` 重跑，仍然一样：`_air_track`、`_follow` 挪位置、`_resumed` 多清的两个键在没人缺氧时都不改变任何调用或事件。

### dive 计数：数据断一轮或打一小架就算第 2 次

（**低**，confirmed）`_resumed()` 在打架 / 休息结束、以及 stale / unread 等待之后都会跑，这一轮新加的一行把 `water_since` 和 `water_air` 一起清掉（`engine.py:1294`）。`water_air` 同时是"这一次等水已经记过潜水"的标记（`engine.py:2192-2194`），清掉以后，只要主力还在缺氧，下一轮就重新做一次 dive 判断；主力这时在回最后能呼吸的点的路上，通常还在上一次 `dive.at` 的 20 码内，`n` 变成 2，整趟停下（`engine.py:2198-2205`）。

探针：LONG 平地，主力第 6 轮踩进一个小水坑（缺氧、还能动），回到能呼吸的点后整条路都是旱地。

```
不断数据                     arrived  62 s   dives [(1, 42)]
等水中 stale 一轮             stopped   8 s   dives [(1, 42), (2, 28)]
等水中 Owenblade 读不到一轮    stopped   8 s   同上
等水中打 4 秒（恢复时仍缺氧）   stopped  14 s   同上
停下原因：主力第 2 次在 [28.0, 0.0, 0.0] 附近潜到水下没气（这段路线在水下，长途移动走不过去），原地停下，交回执行者
```

`longmove/README.md:135` 自己写了"采集某一轮读不到某人（look 偶尔超时）"，而主力第一次等水要持续到它回到能呼吸的点、status 翻成不在掉，通常几秒。后果是整趟以错误的原因停下交回，没人因此留在水下。建议 `_resumed()` 只清 `water_since`、保留 `water_air`：新的等水照样从头计时，不再多记一次潜水，也不再发第二个回到能呼吸点的 move_to。我把这一行改成只清 `water_since` 跑了 longmove 全部测试，全部通过，所以还要补一个"主力第一次等水时 stale 一轮"的用例。

### water_dives_max：停下交回是否安全

停下时主力被 `_stop(..., halt_at=to)` 送回最后能呼吸的点（`engine.py:2203-2205`），没缺氧的人的服务器 follow 把他们带回去，缺氧的人由各自守护处理，没有人被留在水下。正常过浅水不会触发：浅水里 swimming 为 true 但没有呼吸条，`short_of_air` 不成立。同一处 20 码内的两次真潜水其实在第一次之后就注定：主力回到能呼吸的点后接着发同一个步进点（`w["sent"] = None`），路线不变，必然在同一处再潜下去。

（**低**，confirmed，需要 Supervisor 定）代价是能力：只要 path_plan 的检查点让主力潜到水下，不论那段多短，这一趟都在第 2 次潜水时停下（Duskwood 测试 11 秒）。2ffe527 能走过去的路（有人缺氧 122 秒，265 秒到）现在走不过去；W6a（按水面高度走）合进来之前，这类路线都要执行者自己处理。实现者的理由成立：只按中 3 做、不加上限，这条河道 900 秒里来回 179 次。我认为可以接受，但 Supervisor 要明确知道"W5 加中 3 等于不走水下路段"。

### 浮上来以后的跟随等待

守护：等待只在 A_breath 接手过时开始（`breath.py:305`），只到第 1 阶段（剩 30 秒以上）就浮上来的不会触发；期间 5 码内 HOLD，5 码外 `go(c, main["pos"])`，最多每 1.5 秒（`FOLLOW_MOVE_S`）一次，和"follow 被拒：走到主力的位置"是同一条路，目标是主力自己的位置；主力自己的 status 说在掉气时不走（`shared.py:1697`）。撤退（R_retreat）和战斗规则排在 b_follow 前面，不受影响；赶路不还手里的 follow_main 也是 b_follow，等待同样生效；"拉回 5 码"就是 `FOLLOW_MAX_YD`，阈值一致。在水面一直游（swimming 为 true、没有呼吸条）时等待不结束，探针里治疗浮上来后主力在岸上每轮走 3 码、治疗每轮游 4.7 码，40 轮里 0 次 follow、26 次 move、14 轮不动，最多落后 6 码。

（**低**，confirmed）longmove 这一半间隔太长。刚浮上来的骑士、盗贼离主力超过 `follow_yd`（8 码）时，每 `follow_every_s`（5 秒）发一次 move_to 到主力当时的位置（`engine.py:2093-2100`），中间主力又走出约 35 码，超过 `group_yd`（30 码）就让主力停下等他。探针：全队在水面游 40 秒，Owenblade 的服务器 follow 已被他的守护停掉。

```
从没缺氧（follow 照常）   最多落后 22 码   等掉队 0 次   到达 57 s
刚浮上来（air_walk）      最多落后 35 码   等掉队 4 次（"等 Owenblade（离主力 35 码）"，第 11/21/31/41 秒）   到达 62 s
```

不会停掉整趟，但走走停停。另外 longmove 的等待从任何一次读到缺氧开始（`engine.py:2131-2132`），比守护宽（守护要 A_breath 接手过），README 却写"和守护 `breath.surfaced_lately` 同一个条件"（`longmove/README.md:142`），实际只有结束条件相同。建议 `air_walk` 不受 `follow_every_s` 限制，主力走出 4 码以上或过了 1.5–2 秒就重发（和守护的 `go()` 一样）；README 改成"结束条件相同，开始条件更宽"。

### 战斗中不算卡住，以及赶路不还手

`stuck()` 在 `fighting(c)`（各棵树 prepare 里 `fight_clock` 设的 `flags["fight"]`）为真时返回 None（`breath.py:169-190`）：水下原地拉怪的坦克、站着读条的治疗到剩 20 秒才上浮、不写 stuck 行（`test_breath.py:513`），骑士的 `breath_acting` 跟着 `due()` 变，救治疗照旧。脱战时已经开始的提前上浮，进了战斗也继续到能呼吸。

（**低**，confirmed）副作用在赶路不还手。T_travel 组里治疗、法师的 follow_main 就是 b_follow（`decide/trees/healer.py:1429`、`decide/trees/mage.py:2130`），这时 `flags["fight"]` 为真，`stuck()` 返回 None，b_follow 第一行的"卡住就 HOLD"（`shared.py:1688-1689`）不再起作用。探针：坦克被追着、全队每轮走 2 码，治疗卡在水下一处不动：

```
1412b7a   follow 在剩 58、55、52、49 秒，之后 HOLD；剩 30 秒 A_breath/unfollow；1 条 stuck
27f8c11   follow 在剩 58、55 …… 22 秒，共 13 次；剩 20 秒 A_breath/unfollow；没有 stuck 行
```

这是 12-09 的样子（follow 每 3 秒重发把人按在水下），只是发生在赶路不还手里。评为低的原因：W1 在剩 20 秒时停跟随，四种上浮方式从那时起仍有时间；longmove 带路时有人缺氧就让主力停下，module 2 会因为主力停下解除赶路不还手，只有执行者自己带路时才会持续。b_follow 的说明"b_follow runs out of a fight only, where stuck applies"（`shared.py:1677-1678`）不对。Supervisor 定的是"卡住提前只在脱战时生效"，没有说卡住时要重发 follow。建议把"不在战斗"从 `stuck()` 挪到 `due()` 的 stuck 分支（骑士的 `breath_acting` 走 `due()`，跟着变），b_follow 继续用不看战斗的 `stuck()`；stuck 日志行在战斗中仍不写，现在的测试断言不用改。

### 实现者的六条偏离

第 1 条（`water_dives_max` 2）：作为安全停下可以接受，误触发和能力代价见上面两节，需要 Supervisor 定。第 2 条（能呼吸的点取那条 status 读到时主力的位置）：同意；位置按快照时间记、status 按快照时间减年龄比，取到的位置只会更早，偏保守，有测试（`longmove/tests/test_engine.py:1011`）。第 3 条（等水计时打架后从头算）：同意，和等掉队一致，但不该同时清 `water_air`。第 4 条（给刚浮上来的骑士、盗贼发 move_to）：同意，只延后 follow 的话他们会停在水面不动；要缩短间隔。第 5 条（冷却只在 b_follow 里）：可以接受；治疗的 `C1_sight_follow` 只在 C_fight 里、看不见要治的人时才发 follow，A_breath 剩 20 秒照样接手。第 6 条（主力 5 码内被跟随按住的治疗 / 法师提前上浮）：同意先不做；W3 的卡住判断不看离主力多远，脱战时被按住 10 秒不动就从剩 30 秒起上浮，12-09 的几何已经覆盖，要做成开关就默认关。

### 变异脚本和测试

`python decide/tests/mutations_breath.py` 能重跑，条件是从一个 git 工作树运行：脚本用 `git -C ROOT ls-files` 列文件，复制到 `%TEMP%\mut-breath-*`，逐个改一行、子进程设 `PYTHONDONTWRITEBYTECODE=1` 跑指定测试、改回，最后删掉副本。我在 `git archive` 出来的副本上 `git init`、`git add -A -f`（291 个文件，和 worktree 一样）后运行：35 个全部 killed，每个的第一条失败都是对应那条修法的测试（例如 `fix3 dives never stop` 由 `WaterDuskwood.test_the_second_dive_stops_the_move_where_it_breathes` 杀掉），副本里 0 个 `__pycache__`，结束后副本已删除。（**低**）脚本不先跑不改的基线（`mutations_breath.py:118-160`），基线失败时每个变异都会显示 killed；我单独跑了同样的模块列表（decide 187 个、longmove 318 个）都通过。

我另写了 8 个变异（`%TEMP%\2\rev-breath15\tools\mutate_extra.py`），存活 4 个（**低**，测试缺口）：恢复时不清 `water_air`；主力 status 不新鲜时也给刚浮上来的人发 `air_walk`；离能呼吸的点 0–2 码也算一个点；`surfaced` 里的人 status 变旧后也能出列。"浮上来后 5 码内也走"、"任何一次缺氧都开始等待"、"主力缺氧时等水一开始也原地停一次"被杀掉。没有测试的：主力第一次等水时数据断一轮；赶路不还手时卡在水下；longmove 刚浮上来的人在水面游时的落后距离。

decide 1,186、longmove 354、collector 279、common 160 个测试在副本里全过；check.js 在副本里用两个指向主工作树的 junction 跑，104,990 项通过、0 失败，49,815 条真实日志行没有一条缺格式，跑完 junction 已删除；改动的 26 个文件行尾都没变（`decide/README.md`、`mage.py`、`tank.py`、`决策树/通用-决策流程.md` 仍是 CRLF，其余 LF）。

</details>

<details>
<summary>File map</summary>

- `decide/trees/breath.py`：`shore_main` / `shore_own` 两种方式；`fighting()`，`stuck()` 战斗中不算；浮上来后的等待（`breath_after`、`surfaced_lately`、`_dry_again`、`dry` 行）；地图未知不记岸边点。
- `decide/trees/shared.py`：`b_follow` 浮上来后不发 follow、远了走到主力的位置。
- `decide/trees/healer.py`、`mage.py`、`paladin.py`、`rogue.py`、`tank.py`：模块说明的 [A0] 一行。
- `longmove/engine.py`：`air_of`、`dry_again`；`_air_track`（主力最后能呼吸的点、`surfaced`）；`_main_air_point`；等水分支回到能呼吸的点、dive 计数和停下；`_follow` 挪到等水之后、`air_walk`；`_resumed` 清等水计时；`_halt_main` / `_stop` 带回到能呼吸的点。
- `longmove/config.py`：`water_air_yd`、`water_status_max_s`、`water_dives_max`。
- `longmove/live.py`：`member_view` 带 `status_age_s`。
- `decide/tests/test_breath.py`、`test_paladin.py`、`longmove/tests/test_engine.py`、`test_http.py`：各条修法的用例。
- `decide/tests/mutations_breath.py`：35 个变异的脚本。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：新方式名、`dry` 行和格式检查。
- `decide/README.md`、`longmove/README.md`、`决策树/*.md`：文档。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-breath15 diff 1412b7a 27f8c11`。审查用的副本和脚本在 `%TEMP%\2\rev-breath15\`（`tools\dc_trace.py`、`lm_trace.py`、`cmp.py`、`scen_lm.py`、`scen_guard.py`、`mutate_extra.py`、`eol.py`）。

</details>

VERDICT: APPROVED
