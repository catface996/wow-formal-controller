# 小批次 2 第二轮修复复审：走到旧点就结束行走、x5 有了测试、被拒过的地方直接走过去（0c1bd0e..6104c14）

审查范围：`git diff 0c1bd0e..6104c14`，worktree `C:\Users\Administrator\Desktop\wow-small2`，分支 small-2，三个提交：e15f813（上一轮第 1 条，中）、83e7157（x5 的测试，上一轮第 3 条）、6104c14（被拒过的地方直接走，上一轮第 2 条）。按 Supervisor msg_19a5fe3bbf60 核对。Supervisor msg_7336a6783da6 的两条决定，(1) 被拒一次以后这段脱战里再没带动就直接走、不限地方，(2) "走向他"加总上限，会在这次评审之后各做一个小提交，这里只写怎么改最稳妥、加在哪里、测什么，不算这次 diff 的问题。行号都按 6104c14。

上一轮的中等问题两边都修好了：C1 在离这次行走最后发的点 3 码内、他还在 5 码外时以 `arrived` 结束（`decide/trees/healer.py:918-919`），`sight_walk_lost` 只把 why 以 "walk to him" 结尾的移动算成行走自己的（361-362 行）。重跑上一轮的探针，15% 的治疗第 7 轮 Desperate Prayer、第 11 轮 Heal，隔 4 轮，和 a090135 一样；他一直走时，濒危和安全点照样在第 4 轮。x5 被 83e7157 的测试单独杀掉。20 码规则按说明工作，但 600 码探针里一次也用不上（七次被拒的地方相隔 71–91 码），仍是 125 秒；不限地方是 101 秒。实现者说的"arrived 以后 C4 当轮再走"我量了：他和治疗走得一样快时，治疗连续 59 秒都在"走向他"，0c1bd0e 是 10 秒超时后停 8 秒，这正是 Supervisor (2) 要补的上限。六套测试、check.js、四个变异脚本都通过；和 lootplus-1b、small-3、small-4 的当前头合并都没有冲突，合并树的测试和 check.js 都通过。

**Watch for:** Supervisor (1) 的"跟随又把人带动了就忘掉"，如果按"跟随发出以后走了 0.5 码"来判断，会把上一段 move_to 还没走完的路算成跟随带动的，600 码探针退回 125 秒；要从"在这次跟随下站住过的地方"算起，我在副本里试过，101 秒，跟随正常时 86–88 秒不变（中，confirmed；下一个提交要避开的坑，不是这次 diff 的问题）。Supervisor (2) 的上限要排在 C1 的 `timeout` 和 `arrived` 前面，起点只在 `arrived` 接上的下一次行走里沿用；`timeout` 和 `arrived` 谁先现在没有测试钉住（我的 y3 存活）（低，confirmed）。

**Verdict**: APPROVED

## High-level view

走到旧点就结束（e15f813）：(a) C1 的结束条件里加了"走到了这次行走最后发的点"，排在"看到、5 码内、10 秒"之后，所以这时他一定在 5 码外；`arrived` 不作废视线失败、不记超时，下面的规则当轮就能再走向他。(b) 别的规则走到同一个点的移动（C2 的"先停下再读 Heal"）不再算行走自己的，行走以 `broken` 结束。上一轮的探针里是 (a) 先生效（离点 2.85 码就结束了），(b) 是站在点上时的第二道保险。

`arrived` 不设冷却，又不清视线失败，行走途中给他放的 Renew 因视线失败又记上，所以他一直在视线外、速度和治疗差不多时，行走一次接一次没有尽头，10 秒的 timeout 每次都重新算。Supervisor (2) 的上限：起点跟着 `arrived` 接力、看到他就重新算，到 20 秒在 C1 停下、8 秒内不再找他、记一条红色的站位行。

被拒过的地方（6104c14）：被拒时站的地方记下来，20 码内再没带动就直接走过去。600 码、跟随在哪都不动时，每次被拒的地方都离上一次 71–91 码，这条一次不触发。我同意 Supervisor (1) 不限地方。难点在"跟随把人带动了"怎么认：现在的忘掉挂在重发计数上，不限地方以后第一次被拒之后不再重发，这条永远不会触发；换成"跟随发出后走了 0.5 码"又会被上一段 move_to 的余程骗过。

合并：lootplus-1b（2688e30）、small-3（6ead64d）、small-4（b8011a7）三个分支都在评审中途往前走了，按最后的头算，`git merge-tree` 都退出 0，三棵合并树的六套测试和 check.js 都通过。small-3 在 eb98e0c 时合并后有一个上船测试差 1 秒（small-2 的 D' 让第一段慢了 1 秒），6ead64d 已经按这个放宽了。

<details>
<summary>Issues (3)</summary>

1. **(1) 的"跟随又带动了"要从站住过的地方算起**（中，confirmed，下一个提交）：按"跟随发出后走了 0.5 码"判断，会把 `walk_to_main` 的 move_to 余程算成跟随带动，600 码探针退回 125 秒。在 `follow_watch` 里按"这次跟随下站住过 2 秒的地方"算，补 600 码闭环、90 码外直接走、余程不忘、换主力不忘的测试，重做 `test_follow_stalled.py` 471、481、490 行的三个测试。
2. **(2) 的上限排在 `timeout` 和 `arrived` 前面**（低，confirmed，下一个提交）：起点只在接力间隔内跟着 `arrived` 沿用，Owenheal 看到他就重新算；放弃时照 `timeout` 冷却 8 秒、写一条红色的 `gave up` 站位行。补测试，包括接上的行走满 10 秒时正好在点上（我的 y3）。
3. **条目编号对调**（低，confirmed）：`shared.py:73-81` 的注释、x5 测试的说明和 `mutations_small2.py` 的说明把 x5 记成第 2 条、被拒过的地方记成第 3 条，和 review-small2-followup-20261210 相反；(1) 的提交里对齐。

</details>

<details>
<summary>Details</summary>

### 走到旧点就结束、只认自己的 why

C1 的顺序是：他不在了、看到他、5 码内、10 秒、走到了点（`healer.py:908-919`）。`arrived` 用的 `ARRIVE_YD` 3 码和 `walk_state` 判断移动到了的距离相同，同一遍里 `memory["move"]` 已经清掉，所以 C1 不发停下；prepare 已经设了 `flags["walking"]`，这一轮下面的规则只放瞬发（探针第 7 轮的 DP 带 "(walking)"），下一轮才读条。`sight_follow` 的两种移动（332 行的重发、344 行的第一次）why 都以 "walk to him" 结尾，`decide/trees` 里别的移动都不是。

探针（`%TEMP%\s2f2\probes\probe_arrive.py`，上一轮的场景：坦克 20 码外，只有对坦克的施法因视线失败，治疗每轮走 5 码，坦克从第 5 轮起每轮走 3 码，治疗第 7 轮起 15%）：

```
                     a090135                  0c1bd0e                                6104c14
坦克 z 和治疗相同    r8 DP，r10 盾，r12 Heal   r7 DP，r8-r16 除 r9 的盾外都是原地停下，   r7 以 arrived 结束（离点 2.85 码、离他 5.5 码）
                                              r17 Heal                               并放 DP，r9 盾，r11 Heal
坦克 z 高 0.4        r7 DP，r9 盾，r11 Heal    同左                                   同左
```

他一直走时谁先（`probe_c1.py`，坦克每轮 0 / 3 / 6 码）：6104c14 濒危第 4 轮 DP、被打第 4 轮去安全点，和 0c1bd0e 相同。唯一的差别在每轮 3 码、濒危那组：C2 第 5 轮停下以后，第 6–9 轮的盾不再带 "(walking)"，这是 (b) 让停下结束了行走。

### `arrived` 之后接着走：没有总上限，和 Supervisor (2) 的改法

探针 `probe_chain.py`：70 轮，没人濒危，Owentank 60% 在视线外沿 +y 每轮走 v 码，治疗每轮 5 码，只有对他的施法因视线失败：

```
他每轮走            0c1bd0e                                        6104c14
3 码               14 次行走都以 close 结束，43 轮在走              27 次行走（arrived / close 交替），动作逐轮相同
5 码               1 次行走，第 10 轮 timeout，之后 8 秒不找他，     8 次行走、7 次 arrived，68 / 70 轮在走，
                   再往后是 C4 的走近（out of range）               最长连续 59 轮
7 码               1 次，timeout                                   同左
5 码，第 40 轮站住  timeout，之后走近，第 43 轮再找一次，close       连续 30 轮走向他（4 次 arrived），第 41 轮 close
```

接得上的原因：每次 `arrived` 后，下一次行走从头算 `lf["t"]`，10 秒的 timeout 碰不到；视线失败不清，而且每串里每 9 轮左右有两轮是 C4 给他放 Renew，失败又记上，一直留在 8 秒窗口里。每次行走写一条 `follow`、一条 `follow_end`，都是控制台的站位关键事件：每轮 3 码时 70 秒 53 条（0c1bd0e 27 条），5 码时 15 条（0c1bd0e 2 条）。

Supervisor (2) 怎么加最稳妥：

常量放在 `LOS_FOLLOW_*` 旁边（`healer.py:100`）：`LOS_CHASE_MAX_S = 20.0`，再加一个接力间隔，比如 3 秒（`MOVE_RESEND_S`）；探针里下一次行走都在 `arrived` 后 0–1 轮开始。

起点：`los_follow` 加一项 `since`。`end_sight_follow`（368 行）对 `arrived` 记下 `memory["los_chase"] = {"id", "since", "t"}`，别的结束原因都删掉它；`sight_follow` 开始新的行走时（341 行），同一个人、离上次 `arrived` 不超过间隔，就沿用 `since`，否则从现在算。C1 已经算了 `sees(c, p)`：Owenheal 自己看到他（比如 40 码外看到、还不够 "sees him"）就把 `since` 设成现在，这是"连续看不到"的意思。

C1（896-926 行）在 `close` 之后、`timeout` 之前加一行 `gave up`：`c.now - since >= LOS_CHASE_MAX_S`。排在 `arrived` 前面，否则 `arrived` 先结束、C4 当轮又开始下一次；排在 `timeout` 前面，因为接上的那次行走正好满 10 秒时两条都成立，`timeout` 先结束就没有这条关键事件。结束时照 `timeout` 写 `los_follow_fail`（8 秒内不再找他），还在走就由 C1 现有的停下停住；`spotlog.follow_end` 的 why 写 `gave up`，用 `**extra`（`spotlog.py:232`）带上这一串一共走了几秒。控制台：`WALK_END`（`renderer.js:531`）加一句文字，并加进 582 行的红色列表（和 timeout、refused 一样），一长串站位行里只有它是红的；check.js 加一个用例。

不建议的做法：让 `arrived` 不重新算 `lf["t"]`，那等于退回 10 秒上限；只按人记"从什么时候起看不到"而不设接力间隔，停过一阵再找他时会马上放弃。C2（濒危的人在视线外）和 C4 共用 `los_follow`，上限对两边都生效；如果 Supervisor 想让 C2 走向濒危的主力不受限，要单独说。放弃以后视线失败仍会再记上，他一直在视线外跑时节奏是走 20 秒、站 8 秒、两次失败的读条、再走；想停得更久，调的是放弃后的冷却。

测试（`decide/tests/test_sight_walk.py`，用 `AtThePointItWalkedTo` 的场景，他每轮走 5 码，没人濒危）：一串行走在第一次开始后 20 秒（±1 轮）以 `gave up` 结束，之前至少两次 `arrived`，只有一条 `gave up` 行，那一轮还在走就停下，之后 8 秒不再找他；中途 Owenheal 看到他一轮（`seen_by`，40 码外，不触发 "sees him"），20 秒重新算；`arrived` 和下一次行走之间隔得比接力间隔长（中间给视线内的人读一个 3 秒的 Heal，或被 C3 的安全点打断），算新的一串；他跑得比治疗快（每轮 7 码）的单次行走仍在 10 秒 `timeout`；接上的那次行走满 10 秒时也在点上，钉住结束原因（我的 y3）；`AtThePointItWalkedTo` 的"DP 后 4 轮 Heal"和 `probe_c1` 的第 4 轮不变。变异：`since` 不沿用、沿用到 `timeout` 或 `broken` 之后、上限排在 `arrived` 后面、放弃后不冷却、看到他不重新算、常量。

### 被拒过的地方：20 码规则、600 码探针和 Supervisor (1) 的改法

`refused_here`（`decide/trees/shared.py:1848-1857`）在 `memory["follow_refused_at"]`（`refollow` 1882-1883 行记下，最近 8 个）里找 20 码内最近的地方，有就在第一次发现没带动时直接走（1877 行）。忘掉有两处：开打（1771-1772 行）；重发计数因为角色在同一个跟随下走了 0.5 码而结束（1773-1776 行）。

`probe_cycle.py`（longmove 的 Walker，D' 默认，600 码开阔地，治疗由它的树驱动），跟随在哪都不动：6104c14 125 秒，决策和 0c1bd0e 逐项相同（follow_stalled 重发 14 次、走过去 7 次，longmove 等 Owenheal 6 次，每次 4–6 秒）；七次被拒在第 0、17、36、55、74、93、112 秒，相邻两次相隔 71、91、91、91、91、91 码（`probe_cycle2.py`），从没进过 20 码。把 `FOLLOW_REFUSED_HERE_YD` 设成很大：101 秒，重发只有开头 2 次，等 5 次、每次 2 秒。跟随正常（晚 0–3 秒起步）：新旧都是 86–88 秒。12-04 两段记录重放：治疗 14 / 7 次、法师 12 / 6 次 follow，没有一次 follow_stalled，和 0c1bd0e 相同。

我的看法：同意 Supervisor (1)。600 码这种"跟随整段都坏了"的情况，20 码帮不上；两边出错的代价也不对称：误以为还坏着，只是一次没带动时用 move_to 走 10 秒到主力那里；误以为好了，又要站着重发两次，大约 6 秒，主力走出 40 码。所以宁可晚忘。

不限地方以后，第一次被拒之后每次没带动都直接走、不再重发，`follow_stall` 计数不会再出现，挂在它上面的"跟随又带动了就忘掉"永远不触发。直接换成"在这次跟随下，离跟随发出后的第一个位置 0.5 码就忘掉"也不行：被拒后 `walk_to_main` 的 move_to 每 1.5 秒重发，10 秒到了 `b_follow` 再发 follow 时角色往往还在走，`learn`（1325-1341 行）收到 follow 不清 `memory["move"]`，角色接着把上一个点走完，这段路被当成了跟随带动的。我在副本里试了两种（`patch_sup1.py`）：

```
                               600 码，跟随在哪都不动                跟随正常（晚 0–3 秒起步）
naive（发出后走 0.5 码就忘）    125 秒，重发 14 次（每次都忘了）     86–88 秒
anchor（站住过再走 0.5 码）     101 秒，重发 2 次                    86–88 秒
```

anchor 的做法：`follow_watch` 里，跟随在当前主力上，`follow_stalled` 的 2 秒窗口（起点不早于这次跟随发出）里角色走了不到 0.5 码，就按这次跟随的 `sent` 记下站住的地方；之后同一次跟随下离那里 0.5 码以上，就忘掉被拒的记录。跟随不动时，同一轮 `refollow` 已经走过去、清掉了跟随，坏的跟随走不到"忘掉"这一步。开打照旧忘掉，喝水的 stop_follow 照旧不忘。

改动的位置：`refused_here` 去掉 20 码的筛选（或者只留最近一次被拒的 `{"at", "t"}`），删掉 `FOLLOW_REFUSED_HERE_YD`，refollow 的 why 改成"这段脱战里 N 秒前被拒过"；`follow_watch` 加 anchor，计数自己的结束保留；`decide/README.md`、`决策树/` 三个文件里"20 码内"的说法跟着改。

测试（`decide/tests/test_follow_stalled.py`）：600 码闭环（照 `AtLongmovesStart` 的写法）重发 2 次、走过去 7 次、约 101 秒；被拒后在 90 码外再没带动，第一次就走（换掉 471 行的 `test_beyond_20_yd_the_re_sends_as_before`）；余程：10 秒的走过去到时发 follow，这时上一个 move_to 还要走 10 码（decide 的 Sim 发 follow 时不停下上一次移动），不忘，下一次没带动照样直接走；跟随下站住 2 秒、之后跟随带着走了 0.5 码以上，忘掉，下一次没带动又是两次重发；换了主力，旧主力那次跟随下的站点不算（我的 y10 现在存活）；开打忘掉、喝水不忘、法师同样，这几条已有，场景要重做。我在 anchor 的副本上跑了这个文件：38 个里 471、481、490 行这三个失败，它们的场景靠"20 码外还会重发"搭起来。变异：naive 的忘法、不忘、任何主力的跟随都算、20 码筛选放回去。

改完以后 600 码里还剩每 15 秒左右等一次、每次 2 秒，来自"被拒的 10 秒走完、再发 follow、2 秒后才认出没带动"。要再快，下一个可调的是被拒过以后的 `FOLLOW_REFUSED_S`，不在这次的决定里。

这一轮的提交说明和代码注释（`shared.py:73-81`、`test_follow_stalled.py` 的 x5 测试、`mutations_small2.py` 的说明）把 x5 写成 review-small2-followup-20261210 第 2 条、被拒过的地方写成第 3 条，上一轮评审的 Issues 里正好相反；(1) 的提交会重写这些注释，顺手对齐。

### 变异

四个脚本都在 wow-small2 里跑（只读，改动在 `%TEMP%\s2f2\tmp` 的副本里，副本里 0 个 `__pycache__`），基线都通过：`mutations_small2.py` 95 / 95（新加的 a22–a24、b32–b41，b32 就是 x5）；`mutations_small1.py` 46 / 46；`mutations_breath.py` 120 / 120（分两半各 60 个，每半先跑基线）；`mutations_danger.py` 基线 156 个测试，108 / 108。x5 单独放在 83e7157 上，只跑 `test_a_short_step_after_the_first_resend_ends_the_count`（`test_follow_stalled.py:360`）就失败：计数还在。

我写的 10 个（`%TEMP%\s2f2\probes\mine3.py`）杀掉 4 个：y1 走到 1 码内才算到了点、y2 `arrived` 作废视线失败、y4 C1 结束时总发停下、y8 直接走的那次不记地方。存活的：y3 `arrived` 排在 `timeout` 前面，是缺口，归到 (2) 的测试里；y5（why 里含 "walk to him" 就算）和 y6（只看 why、不看点）实际等价，行走的移动都发到 `lf["to"]`、都以那句结尾，别的移动没有；y7 记的地方不截断、y9 直接走时不清跟随记忆（被受理的移动本来就清）、y10 换了主力的跟随走动也忘掉，都在 (1) 要换掉的代码里，y10 的条件要进 (1) 的测试。

### 验证与合并

6104c14 的副本（`git archive` 用 Python 解开，`%TEMP%\s2f2\new`），`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`、TMP / TEMP 指向 `%TEMP%\s2f2\tmp`，依次前台运行：decide 1,285、longmove 526、collector 282、common 179、lootplus 272、route 16 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（42,747 行）：96,651 项通过、0 项失败、0 行缺格式。这一轮没有改 longmove，D' 的探针没有重跑。

三个分支在评审中途都往前走了，下面按评审结束时的头（lootplus-1b 2688e30、small-3 6ead64d、small-4 b8011a7）。

lootplus-1b（2688e30）：`git merge-tree --write-tree` 退出 0（树 a3e7d8e），从 merge-base b14080a 算两边都改了 `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/engine.py`、`longmove/http.py`、`longmove/tests/test_http.py`，这一轮只碰到前两个。合并树：decide 1,285、longmove 535、collector 282、common 179、lootplus 284、route 16 通过，check.js 96,677 项通过、0 项失败（fa4b059 时的合并树也全部通过）。

small-3（6ead64d）：退出 0（树 f896436），从 merge-base 8d24529 算两边都改了 `decide/README.md`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/config.py`、`longmove/engine.py`、`longmove/tests/test_engine.py`、`决策树/通用-决策流程.md`，这一轮碰到其中的 decide/README.md、renderer.js、check.js、通用-决策流程.md。合并树：decide 1,288、longmove 578、collector 282、common 179、lootplus 272、route 16 通过，check.js 96,671 项通过、0 项失败。评审开始时 small-3 在 eb98e0c，那时的合并树里 `Riding.test_the_12_08_menethil_deck_under_the_new_default`（613d840 新加）要开船前剩 49 秒，实际 48 秒；它在 small-3 自己的树上通过，在合并树里关掉 D'（`start_yd`、`start_s` 设 0）也通过，是 small-2 的 D' 让走向码头的第一段慢了 1 秒。6ead64d 已经把它改成 45–49 秒，说明里写了 small-2 的原因。

small-4（b8011a7）：评审开始时它的头还是 8d24529（就是 merge-base），评审中途提交了 b8011a7（浮上来先走到 8 码外的干地）。退出 0（树 ff60003），两边都改了 `decide/README.md`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`决策树/通用-决策流程.md`。合并树：decide 1,296、longmove 526、collector 282、common 179、lootplus 272、route 16 通过，check.js 96,661 项通过、0 项失败。small-4 的 worktree 里还有没提交的改动，其中有 `decide/trees/shared.py`，small-2 的跟随改动都在这个文件里，它提交以后要再合一次。

</details>

<details>
<summary>文件</summary>

- `decide/trees/healer.py`：走到旧点就结束，`SIGHT_WALK_WHY`、`sight_walk_lost` 认 why、C1 的 `arrived`、`end_sight_follow` 对 `arrived` 不冷却。
- `decide/trees/shared.py`：被拒过的地方，`FOLLOW_REFUSED_HERE_YD` / `FOLLOW_REFUSED_KEEP`、`follow_watch` 忘掉被拒的地方、`refused_here`、`refollow` 记地方并直接走。
- `heal-guard-app/renderer/renderer.js`、`test/check.js`：`arrived` 的文字和用例。
- 测试：`decide/tests/test_sight_walk.py`（`EndsAsTheFollowDid` 的 why 用例、`OnlyOn`、`AtThePointItWalkedTo`）、`test_follow_stalled.py`（x5 的测试、`RefusedHereBefore`）；变异 `decide/tests/mutations_small2.py`（a22–a24、b23 改写、b32–b41）。
- 文档：`decide/README.md`、`决策树/` 三个文件。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small2 diff 0c1bd0e..6104c14`。探针和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\s2f2\probes\` 和 `s2f2\` 下的 `mut-*.txt`、`suites-status.txt`、`checkjs*.txt`、`cycle.txt`、`probe_c1.txt`。

</details>

VERDICT: APPROVED
