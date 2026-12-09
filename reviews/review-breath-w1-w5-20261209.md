# 水下淹死修法 W1–W3（守护 A_breath 情况表）和 W5（longmove 等人浮上来）

审查范围：`git diff 2ffe527 3f4d9e6`（1fc9150 改动，3f4d9e6 只改测试说明）。W6a（d2526c9）不在范围内，只在 W5 的探针里拿来对照。行号都按 3f4d9e6（worktree 的 HEAD 是 d2526c9，`longmove/engine.py` 的行号和这里不同）。

A_breath 从一条规则变成七行情况表加一个 prepare：上浮第一步先 stop_follow（W1）；上浮方式在"正上方 / 最后能呼吸的点 / 岸上"之间轮换（W2）；水下 10 秒没动 1 码算卡住，从剩 30 秒起提前上浮，脱战跟随不再重发（W3）。longmove 在有人呼吸条在掉时让主力原地停下等，最多 75 秒，期间不给缺氧的人发 follow（W5）。没人缺氧时守护和 longmove 的行为都和 2ffe527 逐条一致；四套测试、check.js 全过，CRLF 文件保持 CRLF。

Watch for：今天的几何下（主力在 8 码外、正上方 7.4 码），"岸上"总是选主力的位置，自己走进来的岸边点一次都不试，Hillsbrad 测试却把主力放在 33 码外的岸上（confirmed）；浮上来的第一轮守护就重发服务器 follow，可能把人带回原来卡住的地方（likely）；W5 把主力和全队停在水下，要等每个守护的 W3 在剩 30 秒时才浮（confirmed）；W5 的计时会把打架暂停算进去，等掉队的计时会把等水的时间算进去（confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

A_breath 的七行每行都先问 `due()`，而 `due()` 只在 stage 3、或 stage 2 且卡住 / 本次已经开始上浮时成立，所以 stage 1、2 不卡住时这张表一行都不接手；拿 2ffe527 的全部 decide 测试做差分，只有 stage 3 那一轮从 move 变成 stop_follow。新的行为改变在战斗中：站着打的坦克、站着读条的治疗在水下 10 秒不动也算卡住，从剩 30 秒起被拉去上浮（以前 20 秒）。这是 Supervisor 对"卡住"的定义，需要确认战斗中是否也这样。

上浮期间没有谁会把 follow 发回来：表每轮都 HOLD，卡住时 `b_follow` HOLD，longmove 不给缺氧的人发 follow。漏洞在浮上来以后：读到"能呼吸"的那一轮，`b_follow` 在同一次决策里就重发服务器 follow，没有间隔，也不记得刚才卡在哪。今天两人正是跟着主力走进水里、停在主力脚下的。

"岸上"的两种点都是真实点位，跨地图靠 `same_map`，重启时内存清空。问题在顺序：主力只要在 40 码内、不在水里，就永远选主力，自己的岸边点只在主力不合格时才用。今天主力就在他们头顶附近，"岸上"成了第二个"正上方"。

W5 在没人缺氧时逐事件、逐调用和 2ffe527 一样。有人缺氧时主力原地停下；实现者去掉了"离主力 > 5 码"、把主力自己也算进去，于是主力自己一入水就被停在水里，全队要等守护的 W3 在剩 30 秒时才浮上去。W5 的 `water_since` 不扣打架 / 休息的暂停，等掉队的 `far_since` 也不扣等水的时间，两条都会让整趟以错误的原因提前停下。

新测试在 2ffe527 上失败，失败的样子就是今天的现象（follow 每 3 秒重发、五次 `up`、longmove 以 group 停下）。我自己的 31 个变异杀掉 23 个，存活的集中在跨地图、主力死亡、10 分钟遗忘和 `member_view` 的 breath 值，这些失效路径代码是对的但没有测试。控制台的新节点名和日志行都有格式，check.js 91,471 项全过、44,125 条真实日志行没有一条缺格式；`decide/README.md`、`mage.py`、`tank.py`、`决策树/通用-决策流程.md` 仍全是 CRLF，其余仍全是 LF。

<details>
<summary>Issues (9)</summary>

1. **岸上总选头顶的主力**（中，confirmed）— `decide/trees/breath.py:289-308`。场景：今天的几何，主力在 8 码外、水平 2.6 码、高 7.4 码，W5 让它一直停在那里；轮换成了 up / shore(主力) 交替，自己走进来的岸边点从不试，头顶被挡时 W2 不起作用。改法：主力的点和自己的岸边点作为两种分别轮换，主力的点没进展就换自己的点，水平太近时跳过主力的点；Hillsbrad 测试（`decide/tests/test_breath.py:657`）的主力改回 (-780, -280, 20)，加一个只有自己的岸边点能走通的用例。
2. **浮上来立刻重发 follow**（中，likely）— `decide/trees/shared.py:1703`、`decide/trees/breath.py:238-248`。场景：第一条"能呼吸"的 status 那一轮就发服务器 follow；今天两人是跟着主力进水、停在主力脚下的，follow 可能把人带回原处，形成卡住、上浮、follow 的循环（骑士、盗贼的 follow 来自 longmove）。改法：上浮结束后给 `b_follow` 冷却（到气满且不在水里，或若干秒），期间用 `go(c, main["pos"])` 走过去；longmove 对刚浮上来的人同样延后 follow。
3. **W5 把全队停在水下**（中，confirmed）— `longmove/engine.py:2055-2100`。场景：主力自己掉气也算、原地停下，全队在水下等到 W3 在剩 30 秒时才浮；Duskwood 探针没有 W6a 时停 21 次、每次约 32 秒、731 秒才到（2ffe527 是 265 秒），有 W6a 时仍有一次 33 秒。改法：主力掉气时停到它最后能呼吸的点或 W6a 的水面高度，或者只在缺氧的人不是主力、或已卡住时才停。
4. **等水计时算进了打架**（低，confirmed）— `longmove/engine.py:1241-1257`、`2098`。场景：等水 5 秒、打 53 秒，打完 18 秒就以"等了 75 秒还没浮上来"停下。改法：`_resumed()` 清 `water_since`，或把暂停时长加回去。
5. **等掉队计时算进了等水**（低，confirmed）— `longmove/engine.py:2107-2115`。场景：先掉队 35 码、再在水下 40 秒，浮上来那一轮就以"等了 40 秒没跟上"停下。改法：等水开始和结束时清 `far_since`。
6. **战斗中站着也算卡住**（低，confirmed）— `decide/trees/breath.py:147-175`。场景：水下原地拉怪的坦克、站着读条的治疗，剩 30 秒就被拉去上浮（以前 20 秒），之后每轮 HOLD 直到能呼吸。改法：请 Supervisor 确认；如果只要脱战，`due()` 的 stuck 分支加不在战斗的条件。
7. **W5 不看 status 新旧**（低，confirmed）— `longmove/engine.py:225-230`、`longmove/live.py:224-226`。场景：某人 status 一直读不到，旧的 "draining" 让整趟等到 75 秒停下（守护不用超过 10 秒的 status）。改法：`member_view` 带 `status_age_s`，太旧的 breath 不算缺氧。
8. **地图未知的岸边点在任何地图都能用**（低，confirmed 的代码路径）— `decide/trees/breath.py:212-225`、`decide/trees/shared.py:96-97`。场景：记点时地图是 None，`same_map(None, x)` 为真，之后换了图仍可能被选。改法：地图未知时不记点。
9. **失效路径没有测试**（低，confirmed）— `decide/tests/test_breath.py` Shore、`longmove/tests/test_http.py:599-613`。场景：31 个变异存活 8 个，主力换图 / 死亡、自己的点换图 / 10 分钟遗忘、`member_view` 的 breath 值被弄丢都不会让测试失败。改法：各补一个用例；`member_view` 用一条带 breath 的样本断言值。

</details>

<details>
<summary>Details</summary>

### A_breath 情况表：什么时候接手决策

```
每轮：prepare（记位置、记岸边点、记最后能呼吸的点、阶段日志、卡住日志）
      flags["breath"]["due"] = due()
        stage 3                 -> "warning"
        stage 2 且本次已在上浮   -> "on"
        stage 2 且卡住          -> "stuck"
        其他（stage 1、不在掉、status 太旧、没有位置） -> None：七行都不成立，树照常
行：unfollow -> surface_first -> surface_refused -> surface_wait -> surface_unjudged -> surface_stalled -> surface_on
```

差分的做法：把 `decide.runner.decide` 包一层，记下每次决策的 `by`、动作和错误，用 2ffe527 的全部 decide 测试分别跑 2ffe527 和 3f4d9e6。859 个测试、25,323 次决策里，差别只出现在 14 个水下测试，第一处差别都是 stage 3 那一轮（`A_breath` 的 move 变成 `A_breath/unfollow` 的 stop_follow）；旧 `test_three_stages...` 里 stage 1、2 的前 8 轮两边一样。

战斗中（**低**，confirmed）：`stuck()`（`decide/trees/breath.py:147-159`）不看是否在战斗。探针里坦克在水下原地拉一只怪，第一轮 A_breath 出现在剩 30 秒，2ffe527 是 20 秒；一旦开始，`due()` 的 "on"（`breath.py:171-175`）让它一直上浮到能呼吸，中间每轮 HOLD，不打、不治。站着读条的治疗同理。W3 的来由是脱战跟随卡住；如果只要脱战，`due()` 的 "stuck" 分支加一个不在战斗的条件即可。

实现者的几条偏离我认为合理：W1 的 stop_follow 无条件发，因为 longmove 给骑士、盗贼的 follow 不在守护内存里，代价是 stage 3 的第一步晚一轮、坦克会收到一个它不需要的 stop_follow；第二遍决策里 stop_follow 后面的 move 被 `pairing.allowed` 以 two_movements 拒掉、内存还原，下一轮才发 move（有测试）；骑士的 `breath_acting` 改用 `breath.due`（`paladin.py:534-537`），在 prepare 之前用上一轮的轨迹和 episode 计算，和 prepare 之后的判断一致。

### stop_follow 之后谁会再发 follow

上浮期间：表的七行在 `due()` 成立时每轮都给出动作或 HOLD，后面的 `b_follow`、治疗的 `C1_sight_follow`、法师的休息规则都轮不到；卡住时 `b_follow` 直接 HOLD（`shared.py:1683`），stage 1 卡住也一样；longmove 的 `_follow` 跳过 `short_of_air` 的人（`engine.py:2044`）。只有 status 超过 10 秒没读到时树会照常决策，这是 2ffe527 就有的。

浮上来以后（**中**，likely）：prepare 在第一条"不在掉"的 status 上结束 episode、记 ok（`breath.py:238-248`），同一次决策里 `b_follow` 看到 `memory["follow"]` 已空，走到最后一行重发 follow（`shared.py:1703`）。探针确认 "ok" 那一轮的决策就是 `Owenheal/B_out_of_combat/follow_main` 的 follow。今天的日志显示两人是跟着主力走进水里的（12:09:48 "Owentank 11 yd"，12:09:53 "9 yd"，12:09:56 开始憋气，停在离主力 8 码、水平 2.6 码、低 7.4 码的地方），而 W5 让主力停在原处，所以重发的服务器 follow 很可能把人带回同一点。水面上回气快，不一定淹死，但会形成"卡住 10 秒、停跟随、上浮、能呼吸、follow、回到水下"的循环。骑士、盗贼一样，只是 follow 来自 longmove（每 `follow_every_s` 5 秒）。

建议：一次上浮（特别是 `early` 的卡住上浮）结束后给 `b_follow` 一个冷却，例如到呼吸条消失（气满）且 status 说不在水里，或者至少若干秒；冷却期间离主力太远时，用已有的"follow 被拒：走到主力的位置"那条路（`go(c, main["pos"])`，真实点位）代替服务器 follow。longmove 对刚浮上来的人同样延后 follow。

### "岸上"的点：失效和顺序

两种点都是真实点位：主力站的位置，和守护自己 status（不超过 1.5 秒）说不在水里时站的位置。1.5 秒的跑动约 10 码，入水那一刻记的点可能已经在水里几码，实现者在注释里提了，没进展时会换下一种。失效：两种点都过 `same_map`；传送到同一张图后，旧点只有在 40 码内才会被选，而且仍是它真站过的点；`memory` 在进程内，重启时全部清空，"岸上"退回只看主力。一个小漏洞（**低**，confirmed 的代码路径，要地图字段缺失才触发）：`same_map(None, x)` 为真（`shared.py:96-97`），记点时地图是 None 的点之后在任何地图都会被当成候选（`breath.py:212-225`）；建议地图未知时不记点。

顺序（**中**，confirmed）：`shore()` 只要主力合格就返回主力的位置，自己的点只在主力不合格时才看（`breath.py:289-308`）。今天主力在 (-780, -280, 20)，离 SPOT 8 码，其中水平 2.6 码、高 7.4 码（日志 "Owentank 8 yd" 持续 45 秒，longmove 12:10:36 的出发点，坦克没有任何呼吸日志）。W5 生效后主力会一直停在那里（`longmove/tests/test_engine.py:867` 断言的正是"主力没走开"）。按这个几何跑的探针：主力在 (-780, -280, 20)、不在水里，治疗沿岸边走进来留下 3 个自己的点（10–23 码），在 SPOT 卡住、哪种方式都没进展：

```
up(first) -> shore(main) -> up -> shore(main) -> up -> shore(main) -> ...   own_dry 一次都没用
```

主力的点和"正上方"几乎是同一个方向。如果 0 码上升的原因是服务器 follow，W1 能解决；如果是头顶有东西（主力站的岸沿、栈桥），W2 这个后备不起作用，真正的出路（自己走进来的岸边）不会被试到。`decide/tests/test_breath.py:657` 的 Hillsbrad 测试把主力放在 33 码外的 (-764, -311, 16)，那是 2ffe527 的 longmove 在 12:10:45 走到的位置，和 W5 之后的世界不一致，所以没有复现今天的几何。

建议：把"主力的位置"和"自己的岸边点"当成轮换里的两种（例如 `up -> air -> shore_main -> shore_own -> up`），或者主力的点没进展后下一次 shore 换自己的点；主力的点和自己水平距离很近时直接跳过，它不带来新方向。Hillsbrad 测试的主力改回 (-780, -280, 20)，再加一个"头顶被挡、只有自己的岸边点能走通"的用例。

### W5：没人缺氧时一样，有人缺氧时停在水下

没人缺氧时一样（confirmed）：把 2ffe527 的 `longmove/tests/test_engine.py` 当成固定场景，给 `World.call` 和 `World.log` 包一层记录，分别跑在 2ffe527 和 3f4d9e6 的引擎上；219 个有调用的测试、21,082 条调用和事件，去掉每次运行随机的通知 id 后完全一样。`member_view` 多出的 `breath` 不进 `state()` 和简报。

停在水下（**中**，confirmed）：`_under_water` 把主力也算进去、不看距离（`engine.py:2055-2067`），`_walk` 一发现有人在掉气就让主力停在当前位置（`engine.py:2090-2100`）。主力自己入水那一刻就会被停在水里；坦克树脱战什么都不做，其他人跟着停下，所有人都要等 10 秒不动、剩 30 秒时守护的 W3 才上浮。用测试里的 Duskwood 河道模型跑探针，守护的上浮用一个替身代替（剩 30 秒时浮到水面）：

```
                     到达用时   有人缺氧的秒数   W5 停下次数（每次约 32 秒）
2ffe527                265 s        122 s            0
3f4d9e6（W5）           731 s        671 s           21
d2526c9（W5 + W6a）      82 s         33 s            1
```

有 W6a 时只剩"从岸上走进深水"那一次，那一次全队仍在水下停 33 秒，W6a 自己的 README 也说没有覆盖"W5 的停在水下"。没有 W6a 时，W5 把一段河道变成每 10 码潜一次、停 32 秒的循环，`water_max_s` 每次恢复都从头算，不会停下。

建议：主力自己在掉气时不停在原地，改为停到主力最后一个能呼吸的点（longmove 记一个，真实点位）或 W6a 的水面高度；或者只在缺氧的人不是主力、或者已经卡住时才停。

计时串了（**低**，confirmed，两条）：`water_since` 记在 `self.w` 上，打架 / 休息暂停结束时 `_resumed()`（`engine.py:1241-1257`）只清 `far_since`，不清它。探针里等水 5 秒后打了 53 秒，打完继续等水，在第 76 秒以"等了 75 秒还没浮上来"停下，实际等水约 23 秒。反过来，等掉队的 `far_since` 在等水期间不暂停（`engine.py:2107-2115`）：探针里 Owenlight 先掉队 35 码（第 3 秒开始等），第 8 秒起在水下掉气 40 秒，浮上来的那一轮就以"掉队 35 码，等了 40 秒没跟上"停下。README 写的是"暂停的时间不算进等人、集合的计时"。后果都是整趟停下交回、原因写错。建议 `_resumed()` 同样清 `water_since`（或把暂停时长加回去），等水开始和结束时清 `far_since`。

status 的新旧（**低**，confirmed）：`short_of_air` 只看快照里的 `breath`，不看 status 有多旧（`engine.py:225-230`、`live.py:224-226`），而守护不用超过 10 秒的 status。某人 status 一直读不到时，最后一次的 "draining" 会让 W5 一直等到 75 秒停下。建议 `member_view` 带上 `status_age_s`，太旧的 breath 不算。

### 测试和变异

新测试在 2ffe527 上的失败是有意义的：`FollowWhileStuck.test_no_follow_while_stuck` 在旧代码上得到和日志一样的 "Owentank 8 yd, not moving 3 s"，每 3 秒一次；`test_w2_the_ways_keep_turning...` 得到 `['up', 'up', 'up', 'up', 'up']`，和日志里十次 `up no_progress` 一样；longmove 的 Hillsbrad 测试在旧代码上以 `group` 停下，和 12:10:45 的"等 Owenheal（离主力 33 码）"一样。W1、W3 的几个 Hillsbrad 测试在旧代码上是 StopIteration，原因是旧节点名没有 `/case`；对应的行为差别（20 秒才动、move 前没有 stop_follow）在差分里看得到。

实现者写的"36 of 36 killed"无法核对：变异脚本不在仓库里，看不到子进程是否设了 `PYTHONDONTWRITEBYTECODE=1`。我的 31 个变异在 `%TEMP%` 副本里逐个改、子进程设了 `PYTHONDONTWRITEBYTECODE=1`、跑完恢复，结束时副本里 0 个 `__pycache__`；杀掉 23 个。存活的 8 个（**低**，测试缺口）：主力在另一张图仍被选、死了的主力仍被选、自己的点不看地图、自己的点永不遗忘、`stuck()` 不看 swimming false、第二遍决策多记一个轨迹点、`short_of_air` 不看 swimming、`member_view` 的 breath 恒为 None。最后一条值得补：W5 在线上只通过 `live.member_view` 拿到 breath，测试的 World 绕过了它，`test_http` 只检查键存在，值丢了所有测试照样通过。

没有测试的：浮上来以后重发 follow 被带回原处；主力在头顶时的"岸上"；W5 停在水下以及后续的循环；W5 和打架暂停、等掉队计时的叠加。

</details>

<details>
<summary>File map</summary>

- `decide/trees/breath.py`：A_breath 改成 prepare + 七行情况表；`stuck()`、`due()`、`shore()`、岸边点记录、三种方式轮换。
- `decide/trees/shared.py`：`b_follow` 卡住时 HOLD。
- `decide/trees/paladin.py`：`breath_acting` 改用 `breath.due`。
- `decide/trees/healer.py`、`mage.py`、`rogue.py`、`tank.py`：模块说明的 [A0] 一行。
- `decide/tests/test_breath.py`：情况表逐行测试、Stuck、Shore、FollowWhileStuck、Hillsbrad 复现；旧测试适配 stop_follow。
- `decide/tests/test_paladin.py`：卡住时 25 秒不让位给救人。
- `longmove/engine.py`：`short_of_air`、`_under_water`、`_walk` 的等水分支、`_follow` 跳过缺氧的人。
- `longmove/live.py`：`member_view` 带 `breath`。
- `longmove/config.py`：`water_max_s` 75。
- `longmove/tests/test_engine.py`：Water（Hillsbrad 12:10:36）、WaterDuskwood。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：新节点名和日志行的格式与检查（check.js 用两个指向主工作树的 junction 在副本里跑，跑完已删除）。
- `decide/README.md`、`longmove/README.md`、`决策树/*.md`：文档。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-breath diff 2ffe527 3f4d9e6`。审查用的脚本和副本在 `%TEMP%\2\rev-breath-w\`（`dc_trace.py`、`lm_trace.py`、`mutate.py`、`scen_breath.py`、`scen_w5.py`）。

</details>

VERDICT: NEEDS_CHANGES
