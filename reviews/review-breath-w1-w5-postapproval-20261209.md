# 水下淹死修法 W1–W5 批准后的修改复审

审查范围：`git diff 7e163c6..2aa120e`（2aa120e 一个提交），对照 `reviews/review-breath-w1-w5-followup-20261209.md` 的低 1、2、3、5。低 4（`water_dives_max`）按 Supervisor msg_3fdcaaee4568 保持 2 到 W6a，不在这次范围里。行号都按 2aa120e。

低 2、低 3、低 5 按要求改好了。低 1 修掉了上一轮探针里的误停：数据断一轮、某人读不到一轮、打一小架以后，主力还是同一次潜水，路能走到。但"恢复后也不再发回到能呼吸点的 move_to"这半句是上一轮审查建议的，考虑不周：如果暂停把主力停在了水里，恢复后 longmove 什么都不发，主力要等自己的守护上浮，等待原因却写着"主力回到最后能呼吸的点"。另外，主力自己的 status 旧了一轮也会造成同样的"第 2 次潜水"误停，这条在 7e163c6 就有，低 1 的修法没覆盖到。没人缺氧时，longmove 的调用和事件、守护的决策都和 7e163c6、2ffe527 逐条一致。四套测试、check.js、实现者的 48 个变异都通过。

Watch for：主力第一次等水时被一场暂停停在水里（主力没被打时 fight 暂停会 `_halt_main`），恢复后 longmove 不再送它回能呼吸的点，等待原因却说在回去（confirmed）；主力自己的 status 超过 10 秒旧一轮（look 照常新鲜），等水就结束、`water_air` 被清掉、主力被送回水里，下一轮记成第 2 次潜水，8 秒停下（confirmed，7e163c6 就有）；`air_walk` 不看后端退避、赶路不还手时骑士 / 盗贼提前上浮，这两处没有测试（confirmed，变异存活）。

**Verdict**: APPROVED

## High-level view

潜水计数现在按"中间有没有一轮没人缺氧"来分：`_resumed()` 只清 `water_since`，`water_air` 在走路的某一轮没人缺氧时才清。真的第 2 次潜水照样停下，因为主力要往前走就得先经过这样一轮；`water_air` 一直留着只会少记潜水，不会多记。新的问题出在恢复以后：主力还缺氧时，既不记潜水，也不再发回到能呼吸点的 move_to。另外，"没人缺氧"把主力 status 太旧、不知道它有没有气的那一轮也算了进去。

"站着打架"（`standing_fight`）的意思是树的战斗判断开着、而且不在赶路不还手里。五棵树里 `T_travel` 都排在战斗规则前面，赶路不还手时没有人站着打。赶路不还手里卡在水下的治疗、法师 10 秒后停发 follow，治疗、法师、骑士、盗贼都从剩 30 秒起上浮。主力自己停下时 module 2 会解除赶路不还手，所以卡在水下的坦克（主力）算站着打架，照旧 20 秒；真实战斗里坦克、治疗、法师也都是 20 秒。

`air_walk` 从某次新鲜的 status 读到他缺氧开始，到 `air_ok` 结束，每趟开始时清空；治疗、法师在 `follow_skip` 里收不到它，骑士、盗贼的守护脱战时不发移动，不会两边同时发。主力在走时约每秒一次 move_to，主力站着时每 2 秒一次；在水面游 40 秒最多落后 15 码，不用停下等他。

变异脚本先跑基线，基线不过就以 2 退出（我用一个改坏的副本验证过）。48 个变异全部被杀。我另写的 10 个里存活 4 个，其中两个是这次改动带出来的测试缺口。

<details>
<summary>Issues (3)</summary>

1. **恢复后不再把主力送回能呼吸的点**（低，confirmed）— `longmove/engine.py:2208-2216`、`2217`、`1182-1183`，`longmove/README.md:143`：主力第一次等水时来了一场暂停，暂停把主力停在水里或者带走了，恢复后主力还缺氧时 longmove 什么都不发，等守护上浮（探针：模拟里没有守护，等满 75 秒停下）；等待原因仍写"主力回到最后能呼吸的点"。改法：新的一次等水开始、主力缺氧而 `water_air` 已经是一个点时，按 `_main_air_point(mm, mp)` 再发一次回到能呼吸的点，不记潜水；README 那半句跟着改。补一个"travel idle、别人被打、暂停把主力停在水里"的用例（现有用例用的是 travel `fight`，不会 halt：`longmove/tests/test_engine.py:1181`）。
2. **主力的 status 旧一轮也算第 2 次潜水**（低，confirmed，7e163c6 就有）— `longmove/engine.py:2248`、`2168-2181`、`244-253`：主力的 status 年龄加快照年龄超过 10 秒的那一轮，`_under_water` 不把它算缺氧，等水结束、`water_air` 被清掉，接着发下一步，主力走回水里；下一轮 status 新鲜了，就记成第 2 次潜水，8 秒停下。改法：只在 `self._air(mm) == "ok"` 时清 `water_air`；和第 1 条一起改，探针里能走到。也可以考虑：等水中谁的气变成"不知道"就不结束等水。
3. **这次改动的测试缺口**（低，confirmed）— `longmove/engine.py:2112`、`decide/trees/breath.py:186`、`decide/tests/test_breath.py:553`、`longmove/engine.py:2106`：`air_walk` 去掉 `_held` 的变异存活，现在约每秒一次 move_to，后端退避时的节流没人测；赶路不还手只对治疗 / 法师算卡住的变异存活，骑士、盗贼这次从 20 秒改成 30 秒没有用例；普通 follow 不按 `follow_every_s` 的变异存活（7e163c6 上也存活，这次改动挪了这一行）。改法：补一个退避中的 `air_walk` 用例，赶路不还手的用例加上 Owenlight、Owenblade，补一个 `follow_every_s` 间隔的断言。

</details>

<details>
<summary>Details</summary>

### 低 1：潜水计数和回到能呼吸的点

真的第 2 次潜水照样停下：`WaterDuskwood` 两个用例通过，我写的"走路时永远不清 `water_air`"变异被这两个用例杀掉。`water_air` 只在 `_walk` 里清（`engine.py:2248`），主力要往前走一步就得先过一轮没人缺氧的 `_walk`，所以两次潜水之间一定会清一次。`water_air` 和 `dive` 都在 `self.w` 里，换段（含 link 换地图）、新的一趟（`start`，`engine.py:1043-1046`）、停下重来都会清掉，所以没有一条路能让它一直留着、之后再造成误停。

（**低**，confirmed）问题在恢复之后。恢复后主力还缺氧时，`water_since` 从头算，但 `water_air` 已经有值，`engine.py:2217` 的分支不进去，于是不记潜水，也不发 move_to。stale / unread 等待期间 longmove 什么都没发，之前那条回能呼吸点的 move_to 还在走。fight 暂停不一样：主力没被打、travel 不是 `released` / `fight` 时，暂停一开始就 `_halt_main(mp)`（`engine.py:1182-1183`），主力停在原地；真正打起来时，守护也可能把主力带走或者让它站住。探针：LONG 平地，主力第 6 轮踩进一个坑（缺氧，还能动），回到 longmove 送它去的点 1 码内才重新有气，之后整条路是旱地，没有守护替它上浮。Owenheal 在第 7–10 轮被打，travel 是 idle：

```
              7e163c6                                         2aa120e
control       到达 61 s，dive 1 次                             到达 61 s，dive 1 次
4 秒打架      14 s 停下："主力第 2 次……回到最后能呼吸的点       7 s 停在 [35]（水里）；14 s 恢复，等待原因
              [28.0, 0.0, 0.0] 停下"（主力被送回有气的点）       "……；主力回到最后能呼吸的点 [28.0, 0.0, 0.0]"，
                                                              之后不再发 move_to；90 s "等了 75 秒还没浮上来"
```

游戏里主力的守护会接手：脱战后站 10 秒算卡住，从剩 30 秒起上浮，所以不会淹死。但主力要在水下多待二十来秒，全队跟着等，日志里说的也和实际不符。上一轮说"恢复后不再发第二个回到能呼吸点的 move_to"，是只想到 stale / unread 的情况。改法：等水开始（`water_since is None`）时，如果主力在 `wet` 里、`water_air` 已经是一个点，就按 `_main_air_point(mm, mp)` 重新取点、更新 `water_air`、`_halt_main(to, air_from=mp)`，不记潜水。我在副本里这样改了：这个探针 68 s 到达，longmove 361 个测试全过。

（**低**，confirmed，7e163c6 就有）低 1 修的是"数据断一轮"，但还有另一种：主力自己的 status 太旧。采集器的 `life` 看每轮的 look（`collector/record.py:343-349`），status 读失败时，记录里留着上一次成功的 status，`status_age_s` 一直涨，所以主力不会被当成读不到，只是 `_air()` 返回 None，`_under_water` 不把它算进去（`engine.py:2168-2181`）。只要有一轮年龄超过 `water_status_max_s`（10 秒，status 每 2 秒读一次，大约连着失败 4–5 次），等水就结束，`water_air` 被清掉，接着发下一步（主力走回坑里）。下一轮 status 新鲜了，就记成第 2 次潜水：

```
              7e163c6 / 2aa120e（一样）                         两条都改（副本）
旧 1 轮       8 s 停下，dive 2 次 @[42]，第 7 秒发了 x=43 的步进   到达 63 s，dive 1 次
旧 3 轮       10 s 停下，dive 2 次 @[56]                         到达 67 s，dive 1 次
```

不是回归，但停下的原因和低 1 一样是错的（"这段路线在水下"），而且就出在 2aa120e 新加的那一行（`engine.py:2248`）。改法：只在 `self._air(mm) == "ok"` 时清 `water_air`。主力的 status 一直不新鲜时，`water_air` 会一直留着，但那时本来也读不到它缺氧，不影响计数。只改这一行，主力在 status 不新鲜的那几轮里还是会被送回水里，回到能呼吸的点要靠上面第 1 条的重发。想彻底些，可以在等水中有人的气变成"不知道"时不结束等水，最多等到 `water_max_s`。

### 低 2：赶路不还手算不算站着打架

`standing_fight(c) = fighting(c) and not travel_hold(c)`（`breath.py:180-186`）。`travel_hold` 是 module 2 给五个人的同一个判断（`shared.py:586-587`），五棵树的 `T_travel` 都是 `when=travel_hold`，而且都排在战斗规则前面（`healer.py:1427`、`mage.py:2129`、`paladin.py:804`、`rogue.py:480`、`tank.py:1035`），排在它前面的只有 `breath.RULE` 和骑士的瞬发保命。赶路不还手时能站着的只有 `T_travel` 里的 `casting`，也就是赶路不还手开始前已经在读的条，不超过 3 秒，远小于 `STUCK_S` 的 10 秒。站着拉怪的坦克、读条的治疗都是在赶路不还手解除以后，所以不会出现"在还手的人被当成赶路不还手"的情况。

探针：坦克被追、全队每轮走 2 码，一个人卡在水下一处不动；另一组是站着打的真实战斗。

```
                    7e163c6                               2aa120e
赶路不还手 Owenheal   follow 13 次到剩 22 s，20 s 上浮        follow 剩 58/55/52/49 s，30 s 上浮，1 条 stuck
赶路不还手 Owenfrost  同上                                   同上
赶路不还手 Owenlight  20 s，无 stuck                          30 s，1 条 stuck
赶路不还手 Owenblade  20 s，无 stuck                          30 s，1 条 stuck
赶路不还手 Owentank   20 s（主力停下，module 2 解除）           20 s，无 stuck（同左）
站着打 坦克/治疗/法师  20 s，无 stuck                          20 s，无 stuck
```

stuck 行（`breath.py:348`）和 `due()` 的卡住分支（`breath.py:219`）都看 `standing_fight`，写 stuck 行的情况和提前上浮的情况一致。渲染文字"剩 30 秒内就提前上浮（脱战或赶路不还手时）"、KEY_TIP、check.js 的断言（新字样在、"只在脱战时"不在）、五棵树的 [A0] 和 `决策树/*.md` 与上表一致。

（**低**，测试缺口）新用例只测了治疗和法师（`test_breath.py:553`）。"只有治疗 / 法师在赶路不还手里算卡住"的变异存活，所以骑士、盗贼从 20 秒改成 30 秒这一点没有用例。把 Owenlight、Owenblade 加进那个循环就能杀掉这个变异（骑士、盗贼没有 `b_follow`，只断言上浮从剩 30 秒开始、有 1 条 stuck）。

### 低 3：air_walk 的间隔、起止和会不会两边同时发移动

探针（全队在水面游 40 秒，Owenblade 缺过一次气）：7e163c6 最多落后 35 码，等掉队 4 次，62 s 到达；2aa120e 最多落后 15 码，0 次等掉队，58 s 到达。期间 41 次 `air_walk`、1 次 follow；`air_ok` 以后 0 次，`surfaced` 和 `air_walk_t` 都清空了。主力在走时每轮都超过 4 码，所以约每秒一次；主力停下等别人时每 2 秒一次，发的是同一个点。

只有新鲜的 status 读到过缺氧的人才进 `surfaced`（`engine.py:2154`），主力自己和 `follow_skip` 里的人在 `_follow` 里跳过，缺氧的那几轮先进等水分支、走不到 `_follow`，所以没缺过氧的人收不到 `air_walk`。`air_ok` 时 `surfaced` 和 `air_walk_t` 一起出列（`engine.py:2155-2157`），每一趟开始时两个都清空（`engine.py:1043`）。status 一直不新鲜的人会留在 `surfaced` 里到这一趟结束，README 写明了。

治疗、法师在 `follow_skip` 里（`longmove/config.py:149`），守护的 `b_follow` / `go()` 不会和 `air_walk` 发给同一个人。骑士、盗贼的树脱战时不发移动（盗贼的 `go()` 只在 C_fight 里，骑士没有 `go()`）。`A_breath` 只在呼吸条在掉时发移动，`air_walk` 只在不缺氧时发，两边读同一份记录，最多因为读取时间不同重叠一轮。longmove 拾取时 `_loot_tick` 先返回，走不到 `_walk`（`engine.py:1237-1239`）；loot+ 第 0 阶段只是采集器的数据，不发移动。

（**低**，测试缺口）`air_walk` 去掉 `not self._held(n)` 的变异存活（`engine.py:2112`）。以前每 5 秒一次，现在约每秒一次，后端退避（pace_s 3 秒）时能不能压住这个频率，全靠这个条件，却没有用例。普通 follow 对应的 `_held` 有用例（`Backoff.test_a_follow_due_while_held_goes_on_a_later_tick`，我的变异 y4 被它杀掉），`air_walk` 照着补一个就行。

### 低 5：变异脚本

`python decide/tests/mutations_breath.py` 在 wow-breath15 里跑（脚本只读工作树，复制到 `%TEMP%\2\mut-breath-*`，跑完删掉）：基线（decide 6 个模块、`longmove.tests.test_engine`、`test_http`）通过，48 个全部 killed，每个的第一条失败都是对应修法的用例（例如 `low1 a resume clears water_air again` 由 `WaterFollowup.test_a_data_gap_or_a_short_fight_in_the_first_water_wait_is_the_same_dive` 杀掉），副本里 0 个 `__pycache__`，副本已删除。基线失败时的退出码：我在 `%TEMP%` 里放了一个 `git init` 过、`AIR_WALK_S` 改成 3.0 的副本，跑 `low3 air_walk every round`，输出 "baseline FAILED … the unmutated copy fails its tests"，退出码 2，副本照样删除。

我另写了 10 个变异（`%TEMP%\2\rev-bpa\tools\mutate_extra.py`，在副本里跑，基线先过），6 个被杀，4 个存活：

```
killed    y1  走路时永远不清 water_air                        WaterDuskwood（两个）
SURVIVED  y2  air_walk 不看 _held                             —— 第 3 条
SURVIVED  y3  air_ok 后不清 air_walk_t                        不影响行为：下一次缺氧时早过了 2 秒，照样马上发；不用补
killed    y4  普通 follow 不看 _held                          Backoff.test_a_follow_due_while_held_goes_on_a_later_tick
SURVIVED  y5  普通 follow 每轮都发（不更新 follow_t）           7e163c6 上也存活；这次改动挪了这一行
killed    y6  due() 用 fighting 而不是 standing_fight         Stuck.test_in_a_travel_hold_a_stand_under_water_is_stuck
SURVIVED  y7  赶路不还手只对治疗 / 法师算卡住                   —— 第 3 条
killed    y8  standing_fight 不看 fighting                    Hillsbrad20261209（多个）
killed    y9  air_walk 记成发给自己的位置                       WaterFollowup.test_the_walk_to_the_main_goes_again_after_4_yd_or_2_s
killed    y10 air_walk 只按 4 码重发、不按 2 秒                 同上
```

### 没人缺氧时与 2ffe527 / 7e163c6 的比对

longmove：用 2ffe527 的 `longmove/tests/test_engine.py`，给各个 World 的 `call`、`log` 包一层记录，分别跑 2ffe527、7e163c6、2aa120e 的引擎：219 个有调用的测试、21,082 条调用和事件，三个版本完全一样；给每一轮快照的每个人补上 `status_age_s: 0.5`、`breath: None` 重跑，仍然一样。decide：用 2ffe527 的 1,142 个测试记下每次决策（节点、动作、错误、这一轮呼吸条是否在掉）：2aa120e 和 7e163c6 在 859 个有决策的测试、25,311 次决策上完全一样（这些旧测试里没有"赶路不还手时在水下"）；和 2ffe527 比有 14 个测试不同，第一处差别都在呼吸条开始掉之后，和上一轮的结果相同。

### 测试和其他核对

在 `%TEMP%\2\rev-bpa\2aa120e`（`git archive` 出来的副本）里前台运行，`PYTHONDONTWRITEBYTECODE=1`：decide 1,187、longmove 361、collector 279、common 160 个测试全部通过。第一次是后台启动的，有 10 个和父进程 / 锁有关的测试失败（`LegacyPause`、`Parent`、`Service` 的 outbox 锁），原因是启动它们的 shell 已经退出，前台重跑全部通过。check.js 在副本里跑，`logs` 用一个指向主工作树 `logs` 的 junction：110,712 项通过、0 失败，52,276 条真实日志行没有一条缺格式；跑完 junction 已删除，主工作树的 `logs` 还在。改动的 22 个文件行尾都没变（`decide/README.md`、`mage.py`、`tank.py`、`决策树/通用-决策流程.md` 仍是 CRLF，其余 LF）。主工作树 `git status --short` 是 route/ 下 9 个修改、15 个未跟踪文件（5 个 `decide/skills/*.json.bak`、`r1.json`…`r10.json`），和预期一致，我没有动它。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`_resumed` 只清 `water_since`；等水开始时保留 `water_air`；走路时没人缺氧就清 `water_air`；`AIR_WALK_S` / `AIR_WALK_YD`、`air_walk_t`、`_air_walk_due`；`_follow` 拆成普通 follow 和 `air_walk` 两支。
- `longmove/README.md`：低 1 的计时说明、低 3 的开始 / 结束条件和间隔。
- `longmove/tests/test_engine.py`：`WaterFollowup`（低 1 的数据断 / 打架、低 3 的跟上和间隔、低 5 的三个存活变异）。
- `decide/trees/breath.py`：`standing_fight`；`stuck()` 不再看战斗，`due()` 和 stuck 行改看 `standing_fight`。
- `decide/trees/shared.py`：`b_follow` 说明。
- `decide/trees/healer.py`、`mage.py`、`paladin.py`、`rogue.py`、`tank.py`：[A0] 一行。
- `decide/tests/test_breath.py`：赶路不还手卡在水下的用例。
- `decide/tests/mutations_breath.py`：基线、退出码 2、13 个新变异。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：stuck 行和 KEY_TIP 的文字及断言。
- `decide/README.md`、`决策树/*.md`：文档。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-breath15 diff 7e163c6..2aa120e`。审查用的副本和脚本在 `%TEMP%\2\rev-bpa\`（`tools\scen_lm.py`、`scen_guard.py`、`mutate_extra.py`、`lm_trace.py`、`dc_trace.py`、`cmp.py`）。

</details>

VERDICT: APPROVED
