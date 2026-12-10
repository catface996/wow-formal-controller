# 小批次 2 修复轮复审：濒危和安全点排在重发前面、重发两次不动就走过去、出发只在第一段和坐车之后慢（50b9144..c195e20）

审查范围：`git diff 50b9144..c195e20`，worktree `C:\Users\Administrator\Desktop\wow-small2`，分支 small-2，五个提交：87407ab（上一轮第 1、6 条）、5fedaf3（第 2 条）、c3e662a（第 3、4 条）、0bec6aa（第 5 条）、c195e20（上一轮关于"拆成两段的步行"的提示，下称第 7 条）。按 Supervisor msg_50bf4533f25a、msg_533b728c48fc 的决定核对。行号都按 c195e20。

上一轮的六条都修好了：重跑上一轮的探针，治疗第 4 轮就放 Desperate Prayer / 去安全点，和 8d24529 一样；实现者的端到端探针复现了"出发等 7 秒、第 17 秒到达"（a090135 等满 40 秒后停下）；lift、测试、变异脚本、决策树文档都按上一轮的建议改了。实现者的三处偏差我都认可，要告诉 Supervisor。修第 1 条带出一个新问题：重发从 C1 搬到 C2 / C4 以后，有人濒危时没人重发，治疗走到他早先站的点上站住，这次行走却一直算"在走"，C2 的"先停下再读 Heal"又被当成行走自己的移动，最多 10 秒读不出 Heal。六套测试、check.js、四个变异脚本都通过，和 lootplus-1b、small-3 合并都没有冲突。

**Watch for:** 濒危的人不是他时，治疗走到他早先站的点就停住，`sight_walk_lost` 把原地停下的移动当成行走自己的，`flags["walking"]` 一直为真；模拟里 15% 的治疗 9 轮里只有一次盾、其余都是原地停下，到 `LOS_FOLLOW_MAX_S` 超时才读 Heal，a090135 是 DP 之后 4 轮（中，likely：模拟里 confirmed，线上要角色正好站在 move_to 的点上）。跟随在哪都走不动时，走 10 秒、站约 6 秒地循环，600 码要 125 秒（跟随正常 86 秒），中间等 6 次掉队（低，likely，可选）。`follow_watch` 的"走 0.5 码就清掉计数"没有测试钉住（低，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

第 1 条：重发移到 `sight_follow` 里"已经在走向他"的分支，跟着 C2_danger / C4_heal 各自的位置，C1 只管结束，濒危救治和安全点因此排在重发前面。代价是有人濒危或治疗被打时没人重发：C4 这时不为任何人走，C2 只在濒危的就是他时才走。治疗走到上次发的点停住，行走要等 C1 的"看到、5 码内、10 秒、他不在了"才结束，这期间 C2 的原地停下和行走的终点是同一个点，行走结束不了。

第 2 条：`refollow` 数重发次数，连续两次重发后还停着，就记跟随被拒、这一轮就走到主力站的位置，之后 10 秒走 `b_follow` 现成的被拒分支。偏差 (1)：重发过、自己没动时，主力站着、离它超过 5 码也算停着，5 码内照旧不发。它只在发现过一次停着、之后一步没动时生效，跟随能用时不触发；比"减少重复跟随"快 1 秒，但只有两次就改成走过去，出发时 a090135 在 43 秒里发 15 次 follow，c195e20 发 3 次就走了，可以接受。偏差 (2)：跟随在哪都不动时，`b_follow` 每 10 秒回到 follow，又要两次重发才再走，成了走 10 秒、站约 6 秒的循环。这是 Supervisor 选的"按跟随被拒处理"本来就有的代价，可以接受，也能缩短。

第 3–6 条按上一轮的改法做了：出发等人那一轮赶上主力开始游泳时照样按水面重发这一步；水下那条测试在默认设置下又能杀掉变异；`UnderTheDefaults` 在 D' 开着时给 W5、W6a、拾取、坐船补了测试；r2 / r8 有了测试；流程图改了。

第 7 条和偏差 (3)：`_start_due` 只在这次移动的第一段、或者前一段是 fly / boat / link 时给步行开出发阶段。按前一段的种类判断，所以凡是步行接步行都不慢，不只拆成两段的那种。route 的规划（`route/planner.py:44-54`）也会经过中间地点走两段步行，那时队伍同样在一起走；炉石和别的 link 会让 longmove 停下，重新出发是第 0 段，照样有 D'。这个范围就是 Supervisor 定的"出发和坐车之后才慢"，可以接受。

<details>
<summary>Issues (3)</summary>

1. **停在旧点的行走挡住 Heal**（中，likely）：`decide/trees/healer.py:355-357` 的 `sight_walk_lost` 把 C2 的 `stop_here`（588 行）当成行走自己的移动，只因它正好落在 `lf["to"]` 上；prepare（409 行）就一直设 `flags["walking"]`，最多 `LOS_FOLLOW_MAX_S` 10 秒不读 Heal。改法：C1（894-907 行）在治疗离 `lf["to"]` 不到 `ARRIVE_YD`、移动已经到了、他还在 5 码外时以 `"arrived"` 结束行走；或者 `sight_walk_lost` 只把 `why` 以 "walk to him" 结尾的移动算成自己的。补测试：他每轮走 3 码、治疗到了旧点、15%，两轮内放出读条的 Heal。
2. **跟随一直不动时约每 19 秒等一次掉队**（低，likely，可选，请 Supervisor 定）：被拒的 10 秒过后又要两次重发（约 6 秒）才再走过去，600 码 125 秒、等 6 次掉队。可以让同一个主力被拒过以后，下一次第一次停着就直接走过去，或者主力还在走时延长 `FOLLOW_REFUSED_S`（`decide/trees/shared.py:1846-1851`、1931-1932 行）。
3. **清计数的 0.5 码没有测试**（低，confirmed）：`decide/trees/shared.py:1760` 改成要走 5 码才清计数（我的 x5）测试照样通过。补一条：第一次重发后角色走 1 码、停在站着的主力 7 码外，3 秒内不再发 follow。

</details>

<details>
<summary>Details</summary>

### 行走停在他早先站的点上还算"在走"

prepare（`decide/trees/healer.py:403-409`）在 `los_follow` 还在、`sight_walk_lost` 返回 None 时设 `c.flags["walking"] = True`，不看角色还动不动。`sight_walk_lost`（345-358 行）用 `mine = a["do"] == "move" and dist(a["pos"], lf["to"]) <= 0.01` 认出行走自己的移动，是的话不算打断。`danger_heal` 在走、没有瞬发、有读条治疗时返回 `S.stop_here`（588 行），一个到自己脚下（取两位小数）的移动。治疗走到 `lf["to"]` 站住以后，这两个点相同，停下就被当成行走自己的。C1（894-907 行）只在看到他、5 码内、10 秒、他不在了时结束，他还在跑、还在视线外时都不成立。

a090135 里 C1 在前面，他每走出 4 码就重发，`lf["to"]` 跟着他走，治疗很少停在旧点上；8d24529 的服务器跟随跟着人走，任何别的移动都结束它。所以这是 87407ab 带来的。

探针（`%TEMP%\s2fu\probes\probe_arrive.py`，`decide.tests.test_healer.Sim`）：坦克在 20 码外，只有对坦克的施法因视线失败（对自己能放），治疗每轮走 5 码，坦克从第 5 轮起每轮往前走 3 码，治疗第 7 轮起 15%：

```
                         a090135                          c195e20
坦克 z 和治疗相同        r8 DP，r10 盾，r12 Heal           r6 走向他（[20, 6, 0]），r7 DP，r8-r16 除 r9 的盾外都是原地停下
                                                           （到 [20, 6, 0]，等于行走的终点），行走一直开着，r16 超时，r17 Heal
坦克 z 高 0.4            r7 DP，r9 盾，r11 Heal            同 a090135（停下的点和终点差 0.4 码，行走被打断）
```

濒危的是别的队友（在视线内）时也一样，C2 给他的也只有瞬发或原地停下。被打时不受影响：C3 的安全点是另一个点，行走被打断。

线上会不会正好相同：`stop_here` 和 `walk_point` 都把坐标取两位小数，快照里 x、y 本来就是两位小数（如 `-1074.12, -782.53`），角色站在 move_to 的点上时三个数相同，距离 ≤ 0.01。现有的 25 个 `decide_Owen*.jsonl`（`logs/archive` 和今天的）里 1,678 条 `spot: arrived` 有 282 条 `gap_yd` 是 0.0，服务器常常把角色放在点上。没查到"停下的点等于上一个终点"的直接记录（11 条原地停下里一条也没有，样本太少），所以定为 likely。另外还要他在那个点上看不到、又离开了 5 码以上，柱子、门口这种挡视线的地方正是会走过去的场合。

`HeKeepsMoving.test_itself_in_danger_desperate_prayer_on_the_4th_round`（`decide/tests/test_sight_walk.py:252`）对所有目标都封了 Heal，测不到这一点。

### 两次重发不动就走过去：偏差 (1) 和 (2)

`_stall_goes_on`（`decide/trees/shared.py:1813-1830`）要求 `memory["follow_stall"]` 在这个主力上（`refollow` 发过一次）、窗口起点在这次重发之后、2 秒里自己走了不到 0.5 码、离主力超过 5 码。`follow_watch`（1760 行）在跟随结束或者角色离第一次重发时站的地方 0.5 码以上时清掉计数。

跟随能用时不触发：12-04 两段记录（`rounds-1312`、`-1525` 的副本）重放，c195e20 和 a090135 都是治疗 14 / 7 次、法师 12 / 6 次 follow，没有一次 `follow_stalled`。闭环探针（`%TEMP%\s2fu\probes\probe_cycle.py`：longmove 的 Walker、D' 默认，600 码开阔地，治疗由它的树驱动）里跟随晚 0、1、2、3 秒起步（重发不重新计时），新旧逐项相同：0 和 1 秒没有 `follow_stalled`，2、3 秒各一次，没有一次走过去，86–88 秒到达。

和"减少重复跟随"（5 码内站着不发；5–10 码站满 3 秒再发；10 码外每 3 秒）比：发现过停着以后，站着的主力在 5–10 码时 2 秒就重发，10 码外每 2 秒，各最多两次，然后改成走过去；5 码内不变。B 在主力走动时本来就是 2 秒，Supervisor 批过，这里延到"主力站住以后"，是为 D' 第一步 15 码就站住的情况，否则旧规则每 3 秒发一次、发满 40 秒。

偏差 (2) 的代价，同一个探针、跟随在哪都不动：c195e20 125 秒到达，7 次走过去、14 次 `follow_stalled`、12 次 follow，longmove 在第 21、38、57、76、95、114 秒各等一次 Owenheal（离主力 35 码），每次 4–6 秒；a090135 在第 43 秒停下（"Owenheal 掉队 15 码，等了 40 秒没跟上"）。循环是：被拒的 10 秒里走，到时 `b_follow` 再发 follow，2 秒后第一次停着、再 2 秒第二次、再 2 秒才走，这 6 秒主力走出约 40 码。12-10 的现场是"在同一个地方"三次不动，离开那里跟随可能就好了，所以缩短它是可选的。

### 变异

四个脚本都在 wow-small2 里运行（只读，改动在 `%TEMP%\s2fu\tmp` 的副本里，副本里 0 个 `__pycache__`），基线都通过：`mutations_small2.py` 82 / 82；`mutations_small1.py` 46 / 46；`mutations_breath.py` 120 / 120（机器负载高，整跑超过 30 分钟，分成两半各 60 个，每半先跑基线）；`mutations_danger.py` 基线 156 个测试，108 / 108，S5 / S6 能应用了，都被 `test_engine.DangerFresh` 杀掉。

我写的 10 个（`%TEMP%\s2fu\probes\mine2.py`，`mutations_breath.py` 的 harness）杀掉 6 个：x1 被拒那一轮只记不走、x2 走向他的重发改成 6 秒、x3 出发等待里的 lift 不带 `again`、x4 第二段总是慢、x6 计数起点记成主力的位置、x7 法师去掉 B 行。存活的 x8（`_stall_goes_on` 不看计数属于哪个主力）、x9（不看窗口起点的主力）、x10（不看窗口里自己走了多少）实际等价：`follow_stalled` 已经要求跟随在当前主力上，`follow_watch` 在跟随换人、角色离计数起点 0.5 码时先清掉计数。x5（清计数要走 5 码而不是 0.5 码）是缺口：`test_a_follow_that_moves_it_after_the_first_resend_no_walk`（`decide/tests/test_follow_stalled.py:341`）里角色一下走出很远。变异后，重发后挪了 1–4 码又停在站着的主力 5–10 码外时，会 2 秒后重发、再走过去，而不是 3 秒后重发。

### 验证与合并

c195e20 的副本（`git archive`，`%TEMP%\s2fu\new`），`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`、TMP / TEMP 指向 `%TEMP%\s2fu\tmp`，依次前台运行：decide 1,273、longmove 526、collector 282、common 179、lootplus 272、route 16 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（22,063 行）：49,690 项通过、0 项失败、0 行缺格式。

探针重跑（8d24529 / a090135 / c195e20）：`probe_c1.py` 坦克每轮 3、6 码时，c195e20 濒危第 4 轮 Desperate Prayer、被打第 4 轮去安全点，和 8d24529 一样（a090135 是 C1 重发占到第 9 轮）；坦克站着时 c195e20 和 a090135 相同。`probe_c1b.py`（开 `second_action`）第 4 轮 DP + 停下、安全点 + Renew。`probe_lift.py`：D' 开、一个同伴在 10 码外时，a090135 4 种时机都没有 lift，c195e20 4 种都有。`probe_lag.py` 和 a090135 相同（单段步行，400 码多 4–7 秒）。实现者的 `probe_e2e.py`：c195e20 出发等 7 秒、第 17 秒到达，a090135 等 40 秒后停下。

合并：`git merge-tree --write-tree small-2 lootplus-1b` 退出码 0（树 26e2298），没有冲突；从 merge-base b14080a 算两边都改了 `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/engine.py`、`longmove/http.py`、`longmove/tests/test_http.py`。合并后的树：decide 1,273、longmove 535、collector 282、common 179、lootplus 274、route 16 个测试通过，check.js 49,715 项通过、0 项失败。`git merge-tree --write-tree small-2 small-3` 退出码 0（树 cc62602），没有冲突；从 merge-base 8d24529 算两边都改了 `decide/README.md`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/engine.py`、`longmove/tests/test_engine.py`、`决策树/通用-决策流程.md`。engine.py 里 small-3 的改动（船的等待点、`_track_dry`、`_ship_wait_cut`、上船）挨着 `_begin_segment` 和 `_walk`，不碰出发阶段，合并后坐船之后那段步行照样有 D'。合并后的树：decide 1,275、longmove 549、collector 282、common 179、lootplus 272、route 16 个测试通过，check.js 49,701 项通过、0 项失败。

</details>

<details>
<summary>文件</summary>

- `decide/trees/healer.py`：第 1 条，`sight_follow` 在"已经在走向他"时重发（或 HOLD），C1 只管结束。
- `decide/trees/shared.py`：第 2 条，`FOLLOW_STALL_TRIES`、`follow_watch` 清计数、`_stall_goes_on`、`refollow` 计数和被拒、`walk_to_main`（`b_follow` 被拒分支共用）。
- `longmove/engine.py`、`longmove/config.py`：第 3 条，出发等待里的 lift；第 7 条，`START_AFTER`、`_start_due`。
- 测试：`decide/tests/test_sight_walk.py`（`HeKeepsMoving`、r2）、`test_follow_stalled.py`（`TheFollowNeverMovesIt`、`AtLongmovesStart`、法师）、`test_healer.py`（重发的节点）、`longmove/tests/test_start.py`（`OnlyAtTheStartOfAMove`、`TheLiftAtTheStart`、`UnderTheDefaults`、r8）、`test_engine.py`（水下测试）；变异 `decide/tests/mutations_small2.py`（a19-a21、b23-b31、d23-d30）、`longmove/tests/mutations_danger.py`（S5 / S6 片段）。
- 文档：`decide/README.md`、`longmove/README.md`、`决策树/` 三个文件。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small2 diff 50b9144..c195e20`。探针和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\s2fu\probes\` 和 `s2fu\` 下的 `mut-*.txt`、`suite-*.txt`。

</details>

VERDICT: NEEDS_CHANGES
