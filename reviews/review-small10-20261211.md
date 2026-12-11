# 审查：small-10 Y3 的两个开关和让位后重开自动轮（4470f00..4c21525）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-small10`，分支 small-10，`git diff 4470f00..4c21525`：9b5491f（`y3_end_still` + `y3_regroup`）、a9c6904（`lootplus/tests/mutations_small10.py`）、4c21525（`auto_retry_after_yield`）。基线 4470f00 就是线上 main。依据：Supervisor msg_c784e1577409、msg_05e9d91e37fd（a、b）、msg_0cf42666e8ec（c，方案 A）。本文行号按 4c21525。严重程度分 中 / 低 / 细节；把握程度分 confirmed / likely / possible。

small-10 在 loot+ 的让位上加了三个布尔开关，默认都关。`y3_end_still` 让 Y3 在被移动的人站住 3 秒后结束（`yield_s` 仍是上限）；`y3_regroup` 让战后脱战 10 秒内、结束在主力 10 码内的移动不算 Y3 (a) 迹象；`auto_retry_after_yield` 让被 Y2 / Y3 停下的自动轮在让位结束后 `corpse_s` 内再开，一场战斗最多重试 2 次。实现者列的位置和行为都对得上，三项决定都做到了。开关关着时，基线和新代码在 8 个场景里逐行相同：22:42 回放、一直拉人的 2 次重试场景、Y2、Y4、hold、三个 Y3 (a) 场景，比较的是日志行（去掉 config 行和时间）、调用和每个 tick 的状态。复跑全部通过：test_small10 33、lootplus 365、longmove 700、mutations_small10 58/58（基线先跑）、mutations_run 的让位相关 13/13、check.js 36,501 / 0。问题都出在开关打开以后。

**Watch for:** `_stood` 往回看的 3 秒可以全在让位开始之前。22:42 那种 Y3 (b)"停在目标外"触发时，拾取人通常已经站了 2 秒以上，所以开着 `y3_end_still` 时这次让位只持续一份记录。再开着 `auto_retry_after_yield`，loot+ 让位 1 秒后就把同一个拾取人又派出去（中，confirmed）。探针：大副一直把 Owenblade 拉回 (3, 3)，两个开关都开时三轮在 13 / 18 / 23 秒开始，每次让位 1 秒；只开重试（`yield_s` 5）时是 13 / 22 / 31 秒。Y2 的"站住 8 秒"从让位开始才算（`still_t`，`runner.py:713`），设计 3.4 就拿它作类比。另外，现场 22:42 的 Y3 之后 3 秒又来了一个 Y2（22:42:24.49–22:43:16.55），重试的时间窗要等整串让位结束才开始算，回放里没有这个 Y2（低，confirmed）。其余是几条低和细节：读不到 2–5 秒算作站住，和 README 不符；待开的重试遇到 hold 不取消；没有运行中的一轮时 `_loot_spots` 看不到待重试的尸体；重试等待期间改成 dryrun 会开一轮演练重试。

**Verdict**: APPROVED

## High-level view

a 的 `_stood`（`runner.py:650-662`）要求这份记录里有他，并且往回直到一份至少 3 秒前的记录，他每份记录都在现在位置 1 码内。他死了或读不到时站住不成立，让位按 `yield_s` 结束，这一侧偏保守。问题有两个：这 3 秒可以全在让位开始之前；读不到 2–5 秒的空档也算站住。

b 只放过 Y3 (a)。loot+ 有命令在身的人从来不按 Y3 (a) 判断，Y3 (b) 没变（变异 i1–i3；22:42 回放开着 `y3_regroup` 照样让位）。运行中的一轮的尸体从这一轮的状态里取，记录看不见也算；没有运行中的一轮时，只有记录里看得见的尸体才算，待重试的尸体可能因此漏掉。

c 的 2 次上限按场战斗守住了：次数跟着重试链走（`_retry_after`，`runner.py:936-950`），按请求的轮和长途移动的轮会拿走待开的重试、自己不产生重试，新的一场战斗从 1 重新算。重试的开始条件和自动轮完全相同，所以不会在敌人旁边、战斗中或 walker 带队时开。大副一直在拉拾取人时，最多三轮、三条 move_to，然后停下。时间窗从"没有任何让位"的第一个 tick 算起，紧接着的 Y2 会把它推后。

开关关着时，`self.retry` 照样在每轮结束时算出来，但只有 `_retry_due` 读它，那里先看开关；`_log` 丢掉 None 值，start / summary 行不多出键。唯一看得见的区别是 config 行多了三个开关和 `limits.yield_s`。

上线：先只开 `auto_retry_after_yield`；`y3_regroup` 可以单独开；`y3_end_still` 等 Supervisor 定了第 1 条再开，不要和重试一起开。方法是改线上 `lootplus/config.json` 的布尔键，loot+ 下一个 tick 就读，不用重启（代码合并后要重启一次 longmove 服务）。

<details>
<summary>Issues (7)</summary>

1. **`y3_end_still` 的 3 秒从让位之前就开始算**（中，confirmed）— `_stood`（`runner.py:650-662`）往回看 hist，不管让位什么时候开始，所以 Y3 (b)"停在目标外"的让位一份记录就结束，和重试一起开时每次 1 秒后就重派。请 Supervisor 决定：如果要像 Y2 那样从让位开始算，就让 `_stood` 只看 `yield_["since"]` 以后的记录，并把 `test_end_still_on_ends_once_he_stood_3s`（`test_small10.py:116`）的 17→18 秒改成至少 3 秒。定下来之前不要同时开 `y3_end_still` 和 `auto_retry_after_yield`。
2. **重试时间窗要等整串让位结束，22:42 回放少了后面的 Y2**（低，confirmed）— `_retry_end`（`runner.py:952-958`）等 `yielding()` 为空；现场 Y3 之后 22:42:24.49 又来 Y2，到 22:43:16.55 才结束，重试最早那时才能开，还要 travel idle、尸体在主力 30 码内。当时是否满足没查到，但主力已经被走了 52 秒，所以 likely 不会开。在 README / 设计 3.4 写明连着的让位会推后时间窗、`after_yield` 写的是停下那一轮的让位种类；加一个 Y3 后接 Y2 的测试（探针 E3：Y3 17 秒、Y2 19–28 秒，重试在 28 秒，`after_yield: "Y3"`）；告诉 Supervisor，单靠这个开关，22:42 那一次很可能还是捡不回来。
3. **读不到 2–5 秒算作站住**（低，confirmed）— hist 只在读到时追加、按 6 秒裁剪（`runner.py:595`），`_stood` 不看记录之间的空档。探针 E1：站 2 秒、读不到 2 / 3 / 4 / 5 秒、回到原地，回来的第一份记录就结束让位；读不到 7 秒时才按 README 说的"从回来那份记录起再算 3 秒"。README 第 81 行"他读不到的那几份记录不算站住"不对。改代码（相邻两份 hist 记录相隔超过约 1.5 秒就从空档后重算），或者改 README；`test_unread_and_back` 只测了 7 秒。
4. **待开的重试遇到 hold 不取消**（低，confirmed）— 被 hold 结束的轮不重试（`how` 是 `held`），但让位期间或让位后才下的 hold 只挡住开始（`runner.py:922`）；hold 在让位结束后 `corpse_s` 内到期，重试马上开（`test_small10.py:445` 断言 34 秒开始）。请 Supervisor 选：要么 `hold()`（`runner.py:2345-2352`）清掉 `self.retry`，要么在 README 第 85 行和设计第 154 行（3.4）的"不重试"一条写明 hold 只是开始条件。
5. **没有运行中的一轮时，`_loot_spots` 看不到待重试的尸体**（低，confirmed，影响窄）— `_loot_spots`（`runner.py:692-700`）只取 `self.run` 的尸体和这份记录的 `filter_corpses`；`self.retry["corpses"]` 只存 id（`runner.py:946-947`）。让位结束了运行中的一轮、还在脱战 10 秒内、记录又看不见那具尸体时，有人被走到尸体旁就算归队；10 秒后 `since` 把窗口里的移动丢掉，这次手动走过去不会再变成迹象。在 `_retry_after` 里同时存尸体位置，`_loot_spots` 把它们加上，加一个测试。
6. **重试等待期间改成 dryrun 会开一轮演练重试**（细节，confirmed）— `_auto_ok` 在 dryrun 下不看 `auto`，`_retry_due` 也不看级别；探针 E4 写出"拾取 #2（演练，自动重试 1/2，#1 让位 Y3 之后…）"。零调用，没有害处，但和"演练不重试"的说法不一致。让 `_retry_due` 要求 `self.level("loot") == "live"`，或者在文档里写明。
7. **`corpse_s` 一个键两个意思**（细节，confirmed）— 它本来是走到尸体的时限（`runner.py:1388`、`:1466`、`:1664`、`:1674`），现在又是重试的时间窗，调大它让走路更宽容时重试窗口也跟着变宽。在附录 B 的 `corpse_s` 一行写明，或者给重试单独一个键。

</details>

<details>
<summary>Details</summary>

## y3_end_still：3 秒从让位之前就开始算

`_yield_signs` 每份新记录先查到期（`runner.py:717-718`），再查 `y3_end_still`（`:719-722`）。`_stood` 从 hist 的末尾往回走，碰到离现在 ≥ 1 码的记录就返回 False，碰到至少 3 秒前的记录就返回 True，没有看 `yield_["since"]`。

Y2 的做法不同：`still_t` 在让位开始以后第一份主力不动的记录才设（`runner.py:709-716`），站住的 8 秒都在让位期间。设计 3.4 写的是"像 Y2 的'主力停下 8 秒'"，实际行为却不一样。Y3 (b) 的 `stopped`（`plan.deviation`，`plan.py:362-381`）要等预计到达时间（`d0/7 + 1` 秒）过了、最后两份记录不动才触发，这时拾取人往往已经停了好几秒，所以让位在下一份记录就结束。实现者的测试把这当作预期（`test_small10.py:116`："the yield (17 s) ends at 18 s"）。

探针 E2 用 22:42 回放，大副每秒把 Owenblade 拉回 (3, 3)：

```
只开重试（yield_s 5）    轮 13s / 22s / 31s   让位 17→22, 26→31, 35→
重试 + y3_end_still      轮 13s / 18s / 23s   让位 17→18, 22→23, 27→28
只开 y3_end_still        轮 13s               让位 17→18（这场的自动轮已经用掉）
```

两种开法都是三轮、三条 move_to 然后停下，区别在于大副每次只得到 1 秒，而不是 `yield_s`。Supervisor 的决定 a 字面上是"站住 3 秒后结束"，这样实现不算违背；但如果用意是"他被移动之后安顿下来"，就应该从让位开始算。

hist 只在 `life == "alive"` 并且有位置时追加（`runner.py:594-595`），只按 6 秒裁剪，相邻记录之间的空档不检查。探针 E1：站 2 秒、读不到 2–5 秒、回到原地，回来的第一份记录就结束让位；读不到 7 秒时，从回来起再算 3 秒（这是 `test_unread_and_back` 测的情形）。README 第 81 行说读不到的记录不算站住，对 2–5 秒的空档不成立。

## y3_regroup：归队的判断和看不见的尸体

窗口里，Y3 (a) 的候选人先照旧过所有原来的检查（战斗、`_since`、守护、`_ordered`、主力不动、3 码、跟随者 8 码），最后才问 `_regrouping`（`runner.py:745`），所以这个开关只会少判迹象，不会多判。`_regrouping`（`:673-690`）在主力读不到或他只有一份记录时返回 False，也就是照旧判成迹象。窗口过了以后，`_moved` 的 `since`（`:642-648`）从窗口结束前的最后一份记录算起，窗口外的新移动最多晚一份记录被发现。

`_loot_spots`（`:692-700`）里的"计划的尸体"是：运行中的一轮里派了人、没关闭的尸体（位置来自计划，记录看不见也算，`test_small10.py:279` 测了），加上这份记录里下一次自动轮会计划的尸体。没有运行中的一轮时，被让位停下那一轮留下的尸体（也就是待重试的尸体）只在记录看得见时才算，因为 `self.retry` 只存 id。能碰上的时间很窄：自动轮最早在脱战 5 秒（`calm_s`）开始，要在 10 秒窗口里被让位停下，记录还要恰好看不见那具尸体（`loot_window_s` 90 时每轮都有尸体视野，只有 look 满 40 的人隔轮交替）。一旦碰上，就会漏掉一次手动拾取的迹象。

## auto_retry_after_yield：次数、时间窗和开始条件

```
_end(how) ──► _retry_after(run, how)       how == "yield"、why ∈ {auto, auto_retry}、不是演练、
   │            n = run.retry.n + 1          run.yield ∈ {Y2, Y3}、n ≤ 2、还有没捡、没关闭的计划尸体
   ▼
self.retry {run, kind, n, corpses, end_t=None}
   │  每份新记录：_retry_watch   计划的人看到过 can、现在没 can / looted ──► 清掉（和 Y4 同一个判法）
   │  每个空闲 tick：_retry_end  没有任何让位 ──► end_t = now（只设一次）
   ▼
_auto_ok：fight_seq ≤ auto_seq ──► _retry_due（开关现在开着、now - end_t ≤ corpse_s）
          自动轮的全部开始条件 ──► found 里有一具是 retry.corpses ──► "auto_retry"
   ▼
_begin("auto_retry")：auto_seq = fight_seq，self.retry = None，run.retry = {n, max 2, after_run, after_yield}
```

同一场战斗里能开轮的只有 `auto_retry`、按请求的轮和长途移动的轮；后两种拿走待开的重试，自己的 `why` 不在 `AUTO_WHYS` 里，所以次数没法在一场战斗里清零。新的一场战斗让 `fight_seq > auto_seq`，`_auto_ok` 走原来的分支开 `auto`，`_begin` 清掉旧的重试。`mode` 变 off 或自动变 off 时也清掉（`runner.py:516`）。被 Y4 停下（`_yield` 先把 `run["yield"]` 设成 Y4，`:769-770`）、被 hold 停下（`how` 是 `held`）、演练、还没计划就让位的轮，都不给重试。`run["yield"]` 每次让位都会被覆盖，而结束一轮的让位一定先经过 `_yield`，所以记下的总是最后那次。

危险情形：附近有敌人的尸体被 `filter_corpses` 去掉（`test_small10.py:462`）；新的一次开打让 `fighting` 为真，算新的一场战斗；大副一直拉拾取人时最多三轮（上一节的 E2）。只开重试、`yield_s` 5 时，每次让位至少 5 秒。长途移动交给 loot+ 的轮（`why: longmove`）不重试；walker 的 `start_run("longmove")` 在让位期间被拒，让位结束后要是它先到，就拿走待开的重试；walker 在走（`phase == "moving"`）时 `_auto_ok` 不开轮，`_yield_signs` 也不判 Y2 / Y3。

时间窗：`_retry_end` 等"没有任何让位"，不只是停下那一轮的让位结束。重叠的让位会把起点推后；窗口开始以后再来的让位不推后它，只挡住开始。探针 E3：Y3 在 17 秒，Y2 在 19–28 秒，重试在 28 秒开始，`after_yield` 仍写 Y3。现场 22:42（`logs/archive/lootplus-20261210-000023.jsonl`）就是这样：Y3 在 22:42:21.51，到期 22:42:26.50；Y2 从 22:42:24.49 到 22:43:16.55；22:43:26.56 又一个 Y2。开着开关，重试最早 22:43:16.55 才能开，还要在 22:43:28.55 之前 travel 回到 idle、主力在尸体 30 码内。测试的回放（`replay_2242`）里没有这个 Y2，按回放估计现场效果会偏乐观。

hold：被 hold 结束的轮不重试，但 hold 对待开的重试只是开始条件。`test_small10.py:445` 断言 20 秒下的 14 秒 hold 在 34 秒到期，重试当场开始。舵手下 hold 的意思是"我要自己捡或移动角色"；只有 hold 在让位结束后 12 秒内到期，这两种做法才有区别。

`DONE_KEEP_S`：被让位停下的轮留下的尸体不进完成集合，`_end` 只把 `first_done` 或 `closed` 的放进去（`runner.py:2328-2330`），所以 15 分钟的记忆挡不住重试；捡过或关闭的尸体在 `_retry_after` 和 `filter_corpses` 两边都被排除。

开关在要开重试的那个 tick 读（`_retry_due`，`:960-966`）。`end_t` 不管开关都记，所以让位时关着、结束后 12 秒内打开，也会重试（`test_switched_mid_way`）。探针 E4：重试等待期间把 `mode` 改成 dryrun，会开一轮零调用的演练重试。

## 开关关着时和今天一样

把 4470f00 的 `lootplus`、`longmove`、`collector`、`common`、`route` 用 `git archive` 取到临时目录，同一个探针脚本分别在基线和 4c21525 上跑 8 个场景：22:42 回放 40 秒；大副每秒拉人 45 秒、再 20 秒、再下一场战斗；Owenlight 被走 8 码以后 33 秒；b 的五次走动 40 秒；Y2；Y4 加下一场战斗；让位中下 hold；运行中被走到 5 码再到 12 码。所有场景的配置都不写这三个键。比较日志行（去掉 config 行和 `t`）、`live.calls` 和每个 tick 的 `state()` 状态 / 让位种类：8 个场景逐字节相同。

## 测试和变异

复跑（一次一个进程，Idle 优先级，TEMP 指到私有目录，每次跑完删掉留下的文件）：`test_small10` 33 OK；lootplus 365 OK；longmove 700 OK；`mutations_small10.py` 基线 OK，58 个变异全被杀，副本里 0 个 `__pycache__`；`mutations_run.py` 的 Y1 ×2、Y2 (a)、Y2 (b)、Y3 (a) ×2、Y3 (b)、Y4 ×2、yield、run clears、P2 auto、V3 summary 13/13（改过匹配文本的 Y3 (a)、P2、V3 都只匹配一次，都被杀）。check.js 在 worktree 里是 686 / 3，失败的三条都是"真实日志"检查，因为 worktree 没有 `logs/`；拷到临时目录、配上线上今天的 9 个日志后是 36,501 / 0（15,496 行真实日志，0 行没格式）。实现者报的 35,834 和这个数不同，likely 是日志快照不同。

没有测到的：重叠的让位推后时间窗（E3）；读不到 2–5 秒的空档（E1）；`y3_end_still` 和重试一起开、大副一直拉人（E2）；待开的重试期间改 dryrun（E4）；没有运行中的一轮、记录看不见待重试尸体时的归队判断。

## 上线说明

合并：small-10 改的文件和线上 tree 的 11 个已修改文件（9 个 `route/`、`lootplus/config.json`、`common/config.json`）不重叠，线上 `lootplus/config.json` 不会被碰到。线上 tree 现在是 main 4470f00，11 个已修改、15 个未跟踪（5 个 `decide/skills/*.json.bak`、`r1.json`–`r10.json`），和预期一致。代码跑在 longmove 服务进程里，合并后要重启一次 longmove 服务；控制台（heal-guard-app）要重新加载，开始行才会显示"自动重试 1/2，#1 让位 Y3 之后"（汇总句来自 Python，不受影响）。

开关：改线上 `C:\Users\Administrator\Desktop\wow-formal-control\lootplus\config.json`，加布尔键。loot+ 每个 tick 比较这个文件的 mtime / 大小（`_reload`，`runner.py:350-370`），变了就重读并写一行 `config`（带三个开关和 `limits.yield_s`），不用重启。值不是布尔就保留默认（关）并在 `problems` 里报告；文件写了一半就沿用上次的好值。关掉：改成 `false` 或删掉这个键。

建议的顺序：

1. 先单独开 `"auto_retry_after_yield": true`。线上 `yield_s` 是 5，每次 Y3 至少持续 5 秒（从最后一次迹象算），一场战斗最多三轮。看 `start` 行的 `why: auto_retry` / `retry` 和汇总句；注意第 2 条：后面紧跟 Y2 时它会等。
2. `"y3_regroup": true` 可以单独开。它只少判战后 10 秒内、loot+ 没给命令的人的 Y3 (a)，不碰 Y3 (b)，所以对 22:42 那种情形没有帮助，帮的是大副战后整队。
3. `"y3_end_still": true` 等 Supervisor 对第 1 条做了决定再开。线上 `yield_s` 只有 5，它能省的时间本来就只有几秒，和重试一起开会让 Y3 (b) 的让位缩到 1 秒。

</details>

<details>
<summary>File map</summary>

- `lootplus/runner.py`：Y3 常量和重试常量（69-73）；`_moved` 的 `since`、`_stood`、`_regroup_window`、`_regrouping`、`_loot_spots`（642-700）；`_yield_signs` 里的站住结束和归队（719-722、732、745）；`_yield` 记下 `run["yield"]`（769-770）；`_auto_ok` 回 `auto_retry`（901-934）；`_retry_after` / `_retry_end` / `_retry_due` / `_retry_watch`（936-975）；`_begin` 拿走重试、`run["retry"]`（1038-1059）；start / summary 行带 `retry`（1158、2308、2318）；`_end` 算下一次重试（2331）；off 时清掉（516）；config 行（344-348）
- `lootplus/config.py`：三个布尔默认值和说明（75-84），`corpse_s` / `yield_s` 的注释
- `lootplus/plan.py`：`WHY_LABEL` 的 `auto_retry`、`summary_text` 的重试头（58、978-981）
- `heal-guard-app/renderer/renderer.js`：`LOOT_WHY` 和开始行的重试说明
- `heal-guard-app/test/check.js`：开始行和汇总句各一条
- `lootplus/tests/test_small10.py`：33 个测试（22:42 回放、a、b、c、配置）
- `lootplus/tests/mutations_small10.py`：58 个变异
- `lootplus/tests/mutations_run.py`：三条变异的匹配文本跟着代码改
- `lootplus/README.md`、`docs/design-loot-plus-20261209.md`：3.1、3.2、3.4、7.1、附录 B

完整 diff：`git diff 4470f00..4c21525`

</details>

VERDICT: APPROVED
