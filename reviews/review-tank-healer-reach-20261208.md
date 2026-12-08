# 坦克只走到离 Owenheal 30 码内的锁定；撤退卡住时改朝 Owenheal 走

审查对象：worktree `wow-tank-reach`，分支 `tank-healer-reach`，`git diff 877da51..e341faa`（一个提交 e341faa）。依据：Supervisor 代用户的 msg_88a56faeb3e7（2026-12-08 17:42 Owentank 在 Hillsbrad 离治疗约 100 码处死亡之后）。

这次提交做了两件事。第一，远处目标决策表 `FAR_LOCK` 在 `on_healer` 和 `other_wait` 之间加了一行 `healer_far`：大陆上锁定的怪离 Owenheal 超过 30 码，坦克原地等、这一轮不发命令，`next_in_fight` 也加了同样的条件；Owenheal 死了、是鬼魂、在别的地图、记录里没有它时不限制，读不到位置时按太远处理。第二，撤退时坦克的某一段来路被 `walk_state` 判为卡住，就不再跳点，这次撤退剩下的时间都朝 Owenheal 站的地方走（`shared.r_walk` 的 `stuck_to`）。17:42 的实战日志证实，那次把坦克带出去的正是 `far_lock/other_wait`（17:42:18 "step out to Torn Fin Oracle 47 yd"），新的 `healer_far` 行管的就是这条路。

Watch for：Owenheal 只要一轮读不到，`stuck_to` 就在这次撤退里永久结束，坦克回到原来卡住的来路（确认，已在内存里模拟）；`stuck_target` 接受任意远的 "away" Owenheal，没有距离上限（确认）；请求 2 要的"具体原因"在提交里没有给出，新的 `stuck_to` 日志行也记不下原因，而 17:42 那次"卡住"在日志里是 5 只怪围着时每秒约 1.4 码的慢爬，不是撞墙（很可能）；另外有一条既有路径：以 `gone` 结束、后来又被重新锁定的怪，会经 `C_fight/attack` 的 chase 分支当轮就 attack，完全不经过 `FAR_LOCK`（确认，不是本次引入）。

**Verdict**: NEEDS_CHANGES

## High-level view

`healer_far` 行满足请求 1。`FAR_LOCK` 里会"上前"的三行中，`next_in_fight` 和 `other_wait` 都被限住，`on_healer` 不受影响；"只在大陆上"由行序保证（`in_instance` 在最前）；被限住的那一轮整轮没有动作。

`FAR_LOCK` 之外，攻击被接受后的追击（每 4 秒再发 attack，服务器带坦克追）不看 Owenheal 的距离，按要求单列为说明。其中一个边角已经算新的上前：锁定以 `gone` / `not_fighting` 结束时 `memory["attacking"]` 不清，这只怪再被锁定时当轮就 attack，绕过 `healer_far` 和 4 秒等待。

Owenheal 的状态处理基本合理，离开 100 码以上（17:42 的情形）会停住。有两处不一致：飞行 / 船上的 Owenheal 在 `healer_far` 里算"在这里"、在 `stuck_target` 里算"不在"；长时间读不到时坦克在大陆上永远不上前，而 Owenheal 死了反而不限制。

`hold_count_wait` 停住期间照样计 4 秒，Owenheal 走近时锁定若已停够就立刻过去，这是设计意图。没找到错误时刻出发的情形；"永远不出发"只在 Owenheal 一直不进 30 码或一直读不到时出现，是请求本身的结果。

`stuck_to` 的跨撤退复位和第二遍都没有问题，问题在两端：任何一轮 `stuck_target` 返回 None（包括只是一轮读不到）都会结束这次撤退的 `stuck_to`；而按距离 "away" 的 Owenheal 多远都接受。坦克是主力，切过去之后模块 2 的 "no more points" 结束条件到不了。

请求 2 的"至少给出具体原因"没有落地。17:42 第 2 段上坦克 7.1 秒走了 9.9 码、5 只怪在打它，更像被减速或卡位；按这次的数据，`stuck_to` 要到坦克 7% 血、Owenheal 约 100 码外时才触发，真正管用的是 `healer_far`。

测试逐条断言了请求 1 的要点和 `stuck_to` 的主要行为，没发现因为错的原因通过的测试；缺鬼魂 / 不在记录 / 飞行 / 100 码外的 `healer_far`，一轮读不到，跨撤退复位，以及开着第二遍的撤退。部署上，Owentank 的守护要重启新规则才生效，控制台要重载才有新标签；其他四个守护的行为不变。

<details>
<summary>Issues (11)</summary>

1. **一轮读不到 Owenheal 就永久退出 stuck_to**（中，确认）— `decide/trees/shared.py:678-684`，`stuck_target` 在 639-649。场景：切到 `stuck_to` 后 Owenheal 的一次读取超时（`ok: False`），下一轮已恢复；内存模拟里坦克依次记 `stuck_to`、`stuck_to_end`、`stuck_skip`、`leg`、`leg`，之后一直走 "retreat 2/7"、"retreat 3/7"，回到原来卡住的来路。修法：把"不在了"（死了、鬼魂、别的地图、飞行、船上）和"这轮没读到"（unreadable、没有位置）分开，后者这一轮 HOLD 并保留 `st["to"]`，超过一个宽限（例如 3 秒，参照 `common/lead.py` 的 `hold_s`）再记 `stuck_to_end`；补一条测试。
2. **stuck_target 对 away 的 Owenheal 没有距离上限**（中，代码确认，后果可能）— `decide/trees/shared.py:639-649`。场景：像 `decide/context.py` 模块说明里 2026-12-04 14:30 那样队伍分开约 11 000 码，坦克这边撤退、一段卡住，就对 11 公里外的点发 `move_to`；撤退因脱战结束后坦克树只走 `B_out_of_combat`，没有任何东西取消这次移动。修法：只接受这次撤退 `retreat(c)["routes"]` 里有的成员（模块 2 开撤时认定它在附近），或者加上限（例如 AREA_YD + 50 码）；补一条 300 码外 Owenheal 的测试。
3. **请求 2 的"具体原因"没有给出，日志也记不下原因**（中，很可能）— 提交 e341faa 的说明和文档；日志行在 `decide/trees/shared.py:698-700`（stuck_to）、702-703（stuck_skip）。场景：`logs/decide_Owentank.jsonl` 17:42:25-17:42:32 坦克在第 2 段上 7.1 秒走 9.9 码（约 1.4 码/秒），`hit_by` 5，血 72%→7%，原因可能是 Dazed、被卡位，但光环没记，下次同样查不出。修法：把这段分析和结论写进 AgentIssue 2130361460969177089（我没读到它，若已写明只剩日志部分）；在 `stuck_to` / `stuck_skip` 行里加 `hp`、`hit_by`、坦克身上限制移动的光环名（`c.me["auras"]`）和 `walk_track` 最近几步的位移。
4. **重新锁定的 gone 怪经 chase 分支当轮 attack，绕过 FAR_LOCK**（中，确认，既有路径，不阻塞本次）— `decide/trees/tank.py:281`（end_lock 不清 attacking）、361（首个锁定取 attacking）、263（on_lock）、480-481（chase）。场景：内存模拟里怪 A 在 3 码被攻击，退到 12 码后从视野消失 5 轮、以 `gone` 结束，`attacking` 仍是 "A"；A 回到 40 码外打 Owenfrost（离 Owenheal 约 55 码），同一轮 `Owentank/C_fight/attack` 发 `chase Mob A 40 yd: attack again`。修法：锁定以 `dead` 以外的原因结束时，若 `memory["attacking"]` 等于这只怪就忘掉它（或发一次 `stop_attack`），重新锁定时走 `FAR_LOCK`。
5. **飞行 / 船上的 Owenheal 两处判法相反**（低，确认）— `decide/trees/tank.py:618-630` 对比 `decide/trees/shared.py:643-644`。场景：Owenheal 单独在飞行点上（context 说明里"不跟随、不治疗"），坦克打架时所有远处锁定都停住，而 `stuck_target` 同时把它当作不在。修法：请 Supervisor 定；若按"没有 Owenheal 可靠近就不限制"，在 `healer_far` 里加 `if h.get("flying") or h.get("transport"): return False`；两种都补测试。
6. **长时间读不到 Owenheal 时坦克在大陆上永远不上前**（低，确认）— `decide/trees/tank.py:628-629`。场景：Owenheal 客户端掉线几分钟，法师身上 15 码外的怪一直没人拉；Owenheal 死了却不限制。修法：请 Supervisor 定；可以读不到超过一个宽限后按"不在"处理，或维持现状并在文档写明。
7. **已经离远时，连"走完更靠近 Owenheal"的上前也被拦**（低，确认）— `decide/trees/tank.py:630`。场景：坦克离 Owenheal 60 码，锁定在两人之间、离 Owenheal 35 码，坦克停在 60 码处。实现符合请求字面。修法：请 Supervisor 决定是否放行"锁定离 Owenheal 比坦克现在更近"的上前。
8. **stuck_to 模式下撤退的结束和收尾记录**（低，很可能）— `decide/trees/shared.py:678-681`，`common/retreat.py:289-299`。场景：坦克是主力，切过去后不再走来路，"no more points" 到不了，撤退只会因脱战或坦克在 Owenheal 身边停满 6 秒（记成 `how: "stuck"`）结束；Owenheal 的来路更长时整队多撤一段，坦克也没有 `done` 行。修法：第一次进入 Owenheal 4 码内时记一行（如 `stuck_to_arrived`，带 hp、hit_by、after_s），并在 common/README 说明这个交互。
9. **r_to_member 的说明与行为不符**（低，很可能）— `decide/trees/shared.py:652-660`，相关 889、781。场景：Owenheal 在撤退中每轮走 7 码，坦克被冰霜新星定住时目的地每轮变化超过 4 码，`started` 每次重置，这段永远不会被判卡住，坦克每轮重发一次 move；说明里"这段也卡住就等 STUCK_SKIP_S"只在 Owenheal 不动时成立。修法：改说明；若要在 Owenheal 移动时也判卡住，按坦克自己的位移判断，不依赖 `started`。
10. **日志字段和文档缺口**（低，确认）— `decide/trees/shared.py:682-683`，`heal-guard-app/renderer/renderer.js:217`，`决策树/Owentank-坦克-决策树.md:173`。场景：`stuck_to_end` 没有原因字段，控制台写"死了、换了地图或读不到"，但飞行、船上也会触发；坦克决策树文档的日志表仍只列 `leg` / `stuck_skip` / `done`。修法：`stuck_to_end` 加 `why`（dead / ghost / map / flying / transport / no_pos）并在控制台显示；补文档表。
11. **测试缺口**（低，确认）— `decide/tests/test_tank.py:767-831`，`decide/tests/test_retreat.py:198-289`。场景：`("dead", "ghost")` 去掉 "ghost" 不会有测试失败；记录里没有 Owenheal、飞行 / 船上 / 100 码外的 `healer_far` 没测；`StuckTo` 的 `Party.settings` 为空，而 `decide/config.json` 里 Owentank 开着 `second_action`，第二遍从没跑过。修法：补这些用例，加上一轮读不到、新撤退复位 `to`、300 码外 Owenheal（对应第 1、2 条）。

</details>

<details>
<summary>Details</summary>

## healer_far 行与 FAR_LOCK 之外的上前路径（问题 a）

`FAR_LOCK`（`decide/trees/tank.py:686-696`）现在是：

```
in_instance   -> hold
next_in_fight -> go          （条件里加了 not healer_far，tank.py:658）
coming        -> hold_restart_wait
on_healer     -> go          （不受限）
healer_far    -> hold_count_wait   （新，tank.py:693）
other_wait    -> wait_then_go
```

`healer_far` 返回 HOLD 时，`C_fight` 里排在它前面、能发动作的规则都要求坦克已经打着锁定或锁定在 6 码内，所以整轮没有动作，runner 也不跑第二遍。距离按锁定怪站的位置量，服务器一般把坦克停在怪靠坦克一侧的近战距离上，坦克最后离 Owenheal 通常比 30 码还近，最坏约 35 码。

`FAR_LOCK` 之外，坦克树里能让坦克走远的只有 `attack` 规则（tank.py:472-487）。`on_lock` 成立时，怪在 6 码外就每 4 秒发一次 "chase … attack again"（tank.py:480-481），服务器带坦克追，Owenheal 的距离从头到尾不看。17:41:46 追一只 6% 血逃跑的 Tidehunter、17:42:18 之后对 Oracle 的 `chase` 都是这一类。请求 1 说的是"上前"的行，这一条不在其中，不算本次的缺陷；要不要在追击时也按 30 码停下，需要 Supervisor 另外决定。

有一个边角超出了"追一个已接受的攻击"（确认）。`memory["attacking"]` 只在 `stop_attack` 被接受或战斗结束时清掉（shared.py:854），`end_lock`（tank.py:281）在 `gone`、`not_fighting` 时都不清。`update_lock` 没有旧锁定时，把 `attacking` 记着的那只怪当首个锁定（tank.py:361），`on_lock` 随即成立，`attack()` 看到 `attack_t` 早已超过 4 秒，当轮就发 attack。我在内存里用测试的 `Sim` 跑了一遍：怪 A 在 3 码被攻击，退到 12 码，从所有人视野里消失 5 轮，以 `gone` 结束，`attacking` 仍是 "A"；A 回到 40 码外打 Owenfrost（离 Owenheal 约 55 码），同一轮 `Owentank/C_fight/attack` 发出 `chase Mob A 40 yd: attack again`。这是一次新的上前，`healer_far`、`coming`、4 秒等待都没有经过。这条路径在基线里就有，但它正是请求 1 想堵住的那种行为。

## Owenheal 的各种状态下 healer_far 怎么判（问题 b）

`healer_far`（tank.py:618-630）的顺序是：不在记录里、死了、鬼魂 → 不限制；不在同一张地图 → 不限制；没有位置 → 算太远；否则比 30 码。Owenheal 读不到时 `common/indicators.py` 给 `state: unreadable`、`pos: None`，走"算太远"。

`decide/context.py` 把离坦克 100 码以上、飞行、船上的成员都标成 away，位置还在。100 码以上按位置算、坦克停住，17:42 的情形（Owenheal 在 (-993.5, -415.7)，坦克在 (-1059.5, -338.3)，约 101 码）会被管住。飞行 / 船上同样按位置算、停住（确认）；而 `stuck_target`（shared.py:643-644）把飞行和船上当作"不能走过去"，context 的说明也写着飞行中"不跟随、不治疗"。按 `healer_far` 自己的原则"没有 Owenheal 可以靠近就不限制"，这两种应该归到不限制；现在更保守，但两处相反，也没有测试。

读不到算太远，对一两轮的读取失败是对的。如果 Owenheal 客户端掉线、读不到持续几分钟（确认），坦克在大陆上只打走进 6 码的怪和打 Owenheal 的怪，法师身上 15 码外的怪一直没人拉；而 Owenheal 死了反而不限制。`common/lead.py` 对读不到的主力有 `hold_s` 宽限，可以照这个思路，或者由 Supervisor 明确维持现状。

坦克自己地图未知时 `in_instance` 先停住，`healer_far` 里对坦克地图为 None 的判断（tank.py:626）走不到。`stuck_target` 里坦克地图未知会跳过地图比较；撤退只在主力地图已知且是大陆时开始，所以只有撤退中途丢了地图读数才会碰到。

按字面执行还有一个情形（确认）：坦克已经离 Owenheal 60 码（比如追击之后），锁定在两人之间、离 Owenheal 35 码，坦克停在 60 码处，虽然走过去反而近 25 码。请求写的是"上前后的位置离 Owenheal 不超过 30 码"，实现符合字面；要不要放行这种上前，是 Supervisor 的决定。

## hold_count_wait 的 4 秒计时（问题 c）

`hold_count_wait`（tank.py:670-672）用 `setdefault` 打一次时间戳，`coming()` 每轮清掉不再打队伍的怪的条目（tank.py:380），`hold_restart_wait` 在怪重新走过来时清掉它，所以 `healer_far` 和 `other_wait` 来回切换共用同一个"停下来的时刻"。

结果是锁定在 30 码外站了很久之后，Owenheal 只要有一轮让它进了 30 码，坦克当轮就走。Owenheal 在战斗里移动多半是往后撤（锁定变远，不触发）或被打时朝坦克跑；后一种会让坦克离开正在靠过来的治疗，但基线的 `other_wait` 本来就这样，这次没有让它更糟。

## 撤退卡住改朝 Owenheal：跨轮、跨撤退、第二遍和定身（问题 d）

`r_walk`（shared.py:663-721）的新状态：

```
走来路第 i 段 ──go() 返回 None 且 flags["stuck"]──> stuck_target(Owenheal)?
   │                                                  │有位置          │None
   │                                                  v                v
   │                                     st["to"]="Owenheal"     stuck_skip，下一段
   │                                     记 stuck_to，r_to_member
   │
之后每轮：st["to"] 有值 ──stuck_target 有位置──> r_to_member（4 码内 None → HOLD）
                       └─stuck_target 为 None──> 记 stuck_to_end，st["to"]=None，从站的地方接着走来路
```

状态以模块 2 的 `since` 为键，新撤退重建并带 `"to": None`。第二遍（`decide/runner.py:311-347`）在原内存上重跑，决策没发出就恢复内存、丢掉日志：第一遍发了 move，第二遍的 `go()` 看到同一目的地返回 None；第一遍是 `stop_attack`，第二遍算出的 move 被 `pairing.allowed` 以 `two_movements` 拒绝。所以不会重复切换或重复记日志。这条结论来自读代码，`StuckTo` 的 `Party.settings` 为空，第二遍从没跑过。

结束条件太灵敏（确认）。shared.py:678-684 只要 `stuck_target` 一轮返回 None，就记 `stuck_to_end` 并永久清掉 `st["to"]`，而 `stuck_target` 对读不到和死了一视同仁。我在内存里用 `test_retreat` 的 `Back` 跑了一遍：切到 `stuck_to` 后让 Owenheal 一轮 `ok: False`，下一轮恢复；坦克的日志依次是 `stuck_to`、`stuck_to_end`、`stuck_skip`、`leg`、`leg`，动作变成 "retreat 2/7"、"retreat 3/7"，`st["to"]` 一直是 None。一次读取失败就让坦克回到原来卡住的来路，请求 2 的行为没了。`common/lead.py` 的 `hold_s` 正是因为读取失败常见才加的。

没有距离上限（代码确认，后果可能）。`stuck_target` 接受 away 的 Owenheal，只排除飞行、船上和别的地图，剩下的就是"离坦克 100 码以上"，多远都算。`decide/context.py` 的说明记着 2026-12-04 14:30 队伍分开约 11 000 码、治疗朝 11 公里外走进 Defias Workers 死掉的事，AREA_YD 就是为此加的。同样的分队下，坦克撤退时卡住一段，就会对 11 公里外的点发 `move_to`；撤退因脱战结束后坦克树走 `B_out_of_combat` 什么都不发，`walk_state` 在 `WALK_MAX_S`（12 秒）后只丢掉自己的记录，服务器是否继续走取决于它的 move_to 行为。17:42 那次 Owenheal 约 101 码，在模块 2 的撤退名单里，所以按名单限制不会挡住这次要的行为。

定身（冰霜新星）时（很可能）：来路那段 2 轮没前进，判卡住，切到 `stuck_to`。Owenheal 在撤退，每轮走 7 码左右，目的地每轮变化超过 `MOVE_SAME_YD`（4 码），`learn_common` 每次把 `started` 重置（shared.py:889），而卡住判断要求 `track[1][0] > mv["started"]`（shared.py:781），所以这段永远不会被判卡住，坦克被定住期间每轮发一次 move，和 `r_to_member` 说明里"这段也卡住就等 STUCK_SKIP_S"不符。坦克是主力，模块 2 在主力 6 秒内移动不到 2 码时结束整个撤退（common/retreat.py:294-299），冰霜新星 8 秒，通常是撤退先结束。若定身先解除，坦克剩下的时间都朝 Owenheal 走，哪怕自己的来路畅通，这符合请求字面。

和模块 2 的结束条件（很可能）。"no more points" 看的是主力到没到自己来路的最后一点（common/retreat.py:289-293）。切到 `stuck_to` 后这个条件基本到不了，撤退只会因脱战结束，或坦克在 Owenheal 身边 4 码内停满 6 秒、被记成 `how: "stuck"`。Owenheal 的来路比坦克长时整队会多撤一段，"stuck" 也会误导以后调阈值；坦克在这个模式下也不写 `done` 行，收尾时的血量、被几只怪打没有记录。

日志（确认）。`stuck_to` 行没有 `leg` 行都有的 hp 和 hit_by；`stuck_to_end` 行没有原因，控制台文案（renderer.js:217）写"死了、换了地图或读不到"，飞行和船上也会触发它；`决策树/Owentank-坦克-决策树.md:173` 的日志表还只列 `leg` / `stuck_skip` / `done`。

## 17:42 的"卡住"到底是什么（请求 2 的原因）

请求 2 原话是"撤退时坦克卡住就改为朝治疗方向走，至少给出具体原因"。提交说明和文档只描述了新行为，没有说第 2 段为什么走不过去。我没有读 AgentIssue 2130361460969177089（不调 MCP），如果原因写在那里，下面只剩日志字段的部分。

`logs/decide_Owentank.jsonl`（主 worktree `wow-formal-control`）里，撤退 17:42:22 开始；第 2 段 17:42:25.20 从 (-1052.5, -343.7) 出发，目标 17 码外，17:42:28 和 17:42:31 两次重发都被接受；17:42:32.32 判卡住时坦克在 (-1049.5, -353.1)。7.1 秒走了 9.9 码，约 1.4 码/秒，正常跑速约 7 码/秒；同期 `hit_by` 是 5，血从 72% 掉到 7%，17:42:34 死亡。这不像撞墙，更像围攻下的减速（背后挨打的 Dazed 是常见原因）或被怪的身体挡住（很可能）；光环没有记进日志，无法确认。Owenheal 当时约 100 码外，17:42:21 它的日志是 "Owentank 87%: out of range"。换成新代码，`stuck_to` 要到 17:42:32、坦克 7% 血时才触发，朝 100 码外走，救不了这次；能救的是 `healer_far`，它会拦住 17:42:18 那次走向 47 码外 Oracle 的 `other_wait`（前提是那只 Oracle 离 Owenheal 超过 30 码，按两人位置看几乎肯定）。

下次再出现时，新日志也给不出原因：`stuck_to` 和 `stuck_skip` 行都不带坦克自己的光环、血量、被几只怪打、最近几轮每轮走了多少。

## 测试是否逐条断言（问题 e）

请求 1 的每个要点都有断言，包括每轮 `s.sent == []`、`next_in_fight` 受限、`on_healer` 不受限、死亡 / 别的地图 / 读不到各一例。`test_the_reach_is_measured_from_the_lock` 让坦克离 Owenheal 15 码、锁定分别离它 30 和 31 码，按坦克量、按"锁定减 6 码"量、把 `>` 改成 `>=` 都会失败。副本那条靠行序通过，能抓住把 `healer_far` 挪到 `in_instance` 前面的改动。旧用例改成 Owenheal 站在锁定附近（`FarLock.sim()`，test_tank.py:607-617），没有改变它们原来断言的东西。

`StuckTo`（test_retreat.py:198-289）断言了切换只记一次、不再跳点、目的地就是当轮 Owenheal 的位置且随它移动重发、圣骑士照旧跳点、Owenheal 死亡 / 飞行 / 船上 / 换地图时照旧跳点、中途死亡回到来路、到身边停住。`test_next_to_owenheal_it_stays` 看起来可能靠"Owenheal 这轮没动、go() 因同一目的地返回 None"巧合通过；我在内存里去掉 `r_to_member` 的 4 码判断后它失败，所以它测的是对的东西。

没测到的：Owenheal 是鬼魂、记录里没有、在飞行 / 船上、在 100 码外时的 `healer_far`（test_tank.py 里没有任何 ghost 用例，去掉 "ghost" 不会有测试失败）；`stuck_to` 中一轮读不到；新撤退复位 `to`；开着 `second_action` 的撤退；没有距离上限的 away Owenheal。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py`：`HEALER_REACH_YD`、`healer_far`、`hold_count_wait`，`FAR_LOCK` 新行，`next_in_fight` 加条件，树里 `retreat_group(stuck_to=HEALER)`，模块说明（CRLF 保持一致）。
- `decide/trees/shared.py`：`stuck_target`、`r_to_member`，`r_walk(stuck_to)` 的切换和结束，`retreat_group(stuck_to=)`。
- `decide/tests/test_tank.py`：`Sim.maps`，`FarLock.sim()`，6 个 heal-reach 用例，表顺序。
- `decide/tests/test_retreat.py`：`StuckTo` 5 个用例。
- `heal-guard-app/renderer/renderer.js`：`healer_far` 节点名，`stuck_to` / `stuck_to_end` 文案，`stuck_to` 记为事件。
- `heal-guard-app/test/check.js`：上面三处文案的检查。
- `decide/README.md`、`决策树/Owentank-坦克-决策树.md`、`决策树/通用-决策流程.md`：新行和撤退行为的说明。

完整 diff：`git diff 877da51..e341faa`（在 `C:\Users\Administrator\Desktop\wow-tank-reach`）。

</details>

**Verdict**: NEEDS_CHANGES
