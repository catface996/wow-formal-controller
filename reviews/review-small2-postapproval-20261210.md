# 小批次 2 批准后的改动复审：被拒一次以后直接走、"走向他"连续 20 秒放弃、条目编号对齐（6dd4b90..a68cb8a）

审查范围：`git diff 6dd4b90..a68cb8a`，worktree `C:\Users\Administrator\Desktop\wow-small2`，分支 small-2，三个提交：ec929d8（Supervisor msg_7336a6783da6 (1)）、14988fa（(2)）、a68cb8a（(3)，编号）。按 Supervisor msg_d6664e7c59d6 核对。行号都按 a68cb8a。

三项都照 review-small2-followup2-20261210 的建议做了：600 码、跟随在哪都不动的闭环 101 秒（6dd4b90 是 125 秒），跟随正常时 86–88 秒和 12-04 两段重放都不变；"走向他"在 6dd4b90 上连续 59 轮，现在第 21 轮以 `gave up` 结束，y3 有了测试，C2 / C3 的先后和 15% 治疗的 Heal 时机逐轮不变。六套测试、check.js、两个变异脚本（109 / 109、46 / 46）都通过，和 main、small-3、small-4 的合并都干净。实现者留下的缺口（主力站着、离它 5 码外时重发跟随不算没带动）后果比"每 3 秒重发、不走过去"重：longmove 停下来等 Owenheal 时两边互相等，40 秒后 longmove 把整段移动停掉。这个缺口在 6dd4b90 上完全一样，不是这次引入的，但改动只有一个条件，值得现在就修。

**Watch for:** 主力站着时重发不算没带动：longmove 开始等人（`group_yd`，或走路段开头 D' 的 8 码）正好和 follow_main 的 3 秒重发落在同一轮时，Owenheal 站着重发跟随，主力站着等它，40 秒后 longmove 停下（"Owenheal 掉队 N 码，等了 40 秒没跟上"）。`group_yd` 20–40、治疗速度 0.8–1.1 倍的 56 次运行里 25 次这样停下，默认 30 码、起点差 0–6 码的 28 次里 1 次；`_stall_goes_on` 也认 `follow_refused_once` 以后都是 0 次（中，confirmed；6dd4b90 相同，建议下一个提交修）。C2_danger 的行走也受 20 秒上限，这一条没有测试钉住，我的 z1（只对 C4_heal 设上限）存活（低，confirmed）。

**Verdict**: APPROVED

## High-level view

被拒一次以后直接走（ec929d8）：`refollow` 只记这段脱战里最后一次被拒（`follow_refused_once`），之后任何一次没带动都直接走到主力那里，不再先重发两次，开打就忘。"跟随又带动了"从站住过的地方算起（`follow_moved_again`）：在当前主力的这一次跟随下站住 2 秒，记下那个点，离开那里 0.5 码才忘，所以上一段 move_to 的余程、换了主力以后旧跟随下的走动都不会让它忘掉。

遗留缺口：`follow_stalled` 认"没带动"要主力在窗口里走了 2 码。主力站着时规则一直不触发，b_follow 每 3 秒重发一次。主力自己走开时只是少追了一段；longmove 停下来等 Owenheal 时，主力不会再走，等满 `straggle_max_s` 40 秒就把移动停掉。被拒过以后，`_stall_goes_on` 里"主力站着、离它 5 码外也算没带动"这一条可以直接用到 `follow_refused_once` 上。

"走向他"的上限（14988fa）：一串行走的起点 `since` 跟着 `arrived` 接力（3 秒内、同一个人），Owenheal 自己的 look 看到他就重新算（40 码外看到也算）。C1 里 `gave up` 排在 `timeout` 和 `arrived` 前面，结束后 8 秒不再找他，站位行是红的，带 `chase_s`。C2_danger 和 C4_heal 共用这一条，主力没有例外。

编号（a68cb8a）：代码注释、测试说明、变异脚本、README 和 `决策树/` 里，x5 都是 review-small2-followup-20261210 第 3 条，被拒过的地方直接走都是第 2 条，和那次评审的 Issues 一致；83e7157、6104c14 的提交说明没法改，a68cb8a 的说明里写明了。

<details>
<summary>Issues (3)</summary>

1. **主力站着时重发不算没带动，longmove 等满 40 秒后停下**（中，confirmed，6dd4b90 上相同，建议下一个提交）：`_stall_goes_on`（`shared.py:1851-1868`）里让 `follow_refused_once` 和 `follow_stall` 一样生效（主力站着、离它 5 码外、这次跟随发出 2 秒还没走 0.5 码就算没带动），`refollow` 随后走 `refused_before` 那一支直接走过去。补测试：被拒以后跟随再发出时主力已经站在 5 码外，2 秒内走过去，不再每 3 秒重发；`A600YdWalk` 加一个 `group_yd=24` 的闭环（现在第 74 秒停下）；重写 `test_the_mage_too`（`test_follow_stalled.py:585`）的场景。变异：去掉这个条件。
2. **C2_danger 的行走受 20 秒上限没有测试**（低，confirmed）：我的 z1（C1 的 `gave up` 只对 C4_heal 的行走生效）存活，`test_a_walk_to_another_man_is_a_new_chase`（`test_sight_walk.py:464`）里 C2_danger 只走了一次、10 秒超时。补一个 C2_danger 接力走向视线外濒危队友、20 秒放弃的测试，钉住 Supervisor "主力没有例外"的决定。
3. **忘掉被拒要走多远没钉住**（低，confirmed）：我的 z8（离站点 1 码才忘）存活，测试里跟随带动的一步都是 1.2 码。`test_the_follow_moving_it_again_forgets_it` 加一步 0.6 码就忘的用例。

</details>

<details>
<summary>Details</summary>

### 被拒一次以后直接走：600 码、跟随正常、余程和换主力

`probe_cycle.py`（longmove 的 Walker，D' 默认，600 码开阔地，治疗由它的树驱动）：跟随在哪都不动时 a68cb8a 101 秒，follow_stalled 发 follow 2 次、走过去 7 次；6dd4b90 125 秒、14 次和 7 次。被拒的记录从第 7 秒一直留到终点，余程没有让它忘掉。跟随正常、晚 0 / 1 / 2 / 3 秒起步：两边都是 86 / 86 / 87 / 88 秒，没有走过去。12-04 两段记录（`rounds-1312` / `-1525` 的副本）重放：治疗 14 / 7 次、法师 12 / 6 次 follow，没有一次 follow_stalled，和 6dd4b90 相同。

余程和换主力有专门的测试：`test_the_rest_of_a_move_to_does_not_forget_it`（`test_follow_stalled.py:515`，跟随发出时还有 10 码余程）、`test_a_change_of_main_does_not_forget_it`（559 行，我的 y10）；变异 b37（从发出时算起）、b40（任何主力的跟随都算）、b42（旧一次发送下的站点也算）都被杀掉。

### 遗留缺口：主力站着、离它 5 码外时不算没带动

`follow_stalled`（`shared.py:1814-1848`）第一次认"没带动"要主力在 [现在 −2 秒, 现在 −1 秒] 里走了 2 码，窗口起点不早于跟随最后一次发出。`_stall_goes_on`（1851-1868 行）的"主力站着、离它 5 码外也算"只在 `follow_stall` 计数存在时生效，计数只由 `refollow` 的重发建立；被拒过以后第一次没带动就直接走、不再建计数，所以这一条用不上。主力一直站着，规则就一直不触发，b_follow 每 3 秒重发一次（1988-1992 行：5–10 码 "not moving 3 s"，10 码外直接重发），每次重发又把窗口起点往后推。

主力站着通常是 longmove 在等 Owenheal：离主力超过 `group_yd`（30 码）就停下主力等人（`longmove/engine.py:2661-2671`），走路段开头的 D' 要同伴在 8 码内才迈下一步（2812-2832 行），两种都是等满 `straggle_max_s` 40 秒停掉整段移动。`cycle_trace.py`（`group_yd=24`，两人速度相同）：

```
第 30 秒     被拒的 10 秒走完，follow_main 发 follow（21 码），角色接着走完上一个 move_to 的余程
第 33 秒     余程走完，follow_main 3 秒重发（28 码）；同一轮 longmove 开始等人，主力站住
第 34–73 秒  主力不动，follow_stalled 不触发，follow_main 每 3 秒重发，角色不动
第 74 秒     longmove 停下："Owenheal 掉队 28 码，等了 40 秒没跟上"
```

默认 30 码时主力晚一轮站住，第 33→34 秒那一步还在窗口里，第 35 秒认出没带动、走过去，所以 600 码闭环是 101 秒。两种结局只差 longmove 的停下落在哪一轮；线上的轮次不像模拟这样对齐到整秒，跟随坏掉时迟早会碰上（likely）。

`cycle_sweep.py`（跟随在哪都不动，治疗 move_to 的速度乘 k）：

```
                                              a68cb8a     6dd4b90     副本（_stall_goes_on 也认 follow_refused_once）
group_yd 20–40 × k 0.8–1.1，56 次                25 次停下   25 次停下   0 次
group_yd 30 × 起点差 0–6 码 × k 0.9–1.05，28 次    1 次停下    1 次停下    0 次
600 码默认闭环                                   101 秒      125 秒      101 秒
```

30 码那一次是起点差 6 码、k 0.9：follow_main 在第 17 秒发出跟随（9 码），同一轮 D' 开始等 8 码内的同伴，主力只再走了 1 码，第 58 秒停下。两个版本停下的组合完全相同。从 75976ec 引入 follow_stalled 起，第一次认没带动就要主力在走；5fedaf3 的 `_stall_goes_on` 只补了重发以后的情形。没有 small-2 的 main 上跟随一坏就一直不动，更糟。

副本里的改法（`%TEMP%\s2pa\probes\patch_left.py`）：`_stall_goes_on` 开头改成"有当前主力上的 `follow_stall` 或有 `follow_refused_once`"，返回值只在有计数时带 `again`。只在被拒过以后生效，没被拒过的跟随不受影响；5 码内照旧不算（用户"5 码内不重发"）。副本上 600 码 101 秒，跟随正常 86–88 秒，12-04 重放不变，decide 1,298 个测试里只有 `test_the_mage_too` 失败：法师的 Sim 根本不动，被拒走完以后它离站着的主力 9 码，旧规则下要等主力走开才算没带动，新规则下第 18 轮就认出来（这一轮的移动和上一次相同，`go` 不重发，是 HOLD），测试数的"走过去"少了一次。这个场景要按新规则重写。

建议现在就修，作为 Supervisor (1) 的补充放在下一个小提交里：改动只有一个条件，不修的后果是 longmove 整段停掉，而 (1) 要的"被拒一次以后在哪都直接走"在主力站着时也应该成立。不建议把"主力站着也算"放开到没被拒过的时候：那会改动第一次没带动的规则（两次重发、用户的"减少重复跟随"），我的网格里所有停下都发生在被拒以后。

### "走向他"的 20 秒上限

`probe_chain.py`（70 轮，没人濒危，Owentank 60% 在视线外沿 +y 每轮走 v 码，治疗每轮 5 码）：

```
他每轮走            6dd4b90                                  a68cb8a
3 码                27 次行走，arrived / close 交替            逐轮相同
5 码                8 次行走、7 次 arrived，68 / 70 轮在走，    3 次行走（第 1、11、20 轮开始），两次 arrived，第 21 轮 gave up，
                    最长连续 59 轮                            19 / 70 轮在走
7 码                1 次，timeout                             逐轮相同
5 码，第 40 轮站住   连续 30 轮走向他，第 41 轮 close            第 21 轮 gave up，第 42 轮重新开始一串，第 47 轮 close
```

每轮 5 码那组放弃以后，第 22–26 轮什么都不做，第 27 轮起是 C4 的 "out of range" 走近：他已经在 40 码外，这是另一条更早的规则，6dd4b90 上 timeout 之后也一样，治疗照样一直跟着他跑。

y3 由 `test_at_its_point_when_its_10_s_are_over_timeout`（`test_sight_walk.py:487`）钉住，变异 a29 被杀掉；`gave up` 排在 `timeout`、`arrived` 前面由 `test_a_walk_taken_over_at_its_10_s_on_its_point_gives_up` 钉住（a27、a28 被杀掉）。`probe_c1.py`（濒危 / 被打 × 他每轮 0 / 3 / 6 码）两边 66 行逐字相同；`probe_arrive.py` 两边相同，第 7 轮 Desperate Prayer、第 9 轮盾、第 11 轮 Heal。

`ACapOnTheChase`（`test_sight_walk.py:380`）里 C2_danger 只出现在"换了人就是新的一串"：Owenfrost 濒危，C2_danger 走向他一次，10 秒超时。没有测试让 C2_danger 的接力满 20 秒，所以 z1（`gave up` 只对 `rule` 不以 C2 开头的行走生效）存活。

### 变异

在 wow-small2 里跑（只读，改动在 `%TEMP%\s2pa\tmp` 的副本里，副本里 0 个 `__pycache__`），基线都先通过：`mutations_small2.py` 109 / 109（a25–a37 新加，b33–b42 改写，a18、a24、b21 跟着改了的行）；`mutations_small1.py` 46 / 46。

我写的 10 个（`%TEMP%\s2pa\probes\mine4.py`）杀掉 6 个：z2 主力不受上限、z3 `>` 代替 `>=`、z4 `chase_s` 从这一次行走算、z6 接力间隔不加轮次余量、z7 只有 40 码内看到才重新算、z10 后来被拒不更新时间。存活的：z1 只对 C4_heal 设上限（Issues 第 2 条）；z8 离站点 1 码才忘（Issues 第 3 条）；z5 战斗结束不删接力，接力最多留 3.5 秒，下一次行走的任何结束也会删掉，实际等价；z9 站点在一次发送下只记一次、不跟着挪，站着时每 2 秒走不到 0.5 码，和实现者说明里"更小的一步会把站点往前挪"同属一类，实际等价。

### 验证与合并

a68cb8a 的副本（`git archive` 用 Python 解开，`%TEMP%\s2pa\new`），`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`、TMP / TEMP 指向 `%TEMP%\s2pa\tmp`，依次前台运行：decide 1,298、longmove 526、collector 282、common 179、lootplus 272、route 16 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（51,722 行）：115,496 项通过、0 项失败、0 行缺格式。

编号对齐：`shared.py:73-79`、1891-1892 行，`test_follow_stalled.py` 20、362、441 行，`mutations_small2.py` 的说明和 213、218 行，`decide/README.md:140`，`决策树/Owenheal-治疗-决策树.md:86`，`决策树/通用-决策流程.md:247`，都是"被拒过的地方直接走 = 第 2 条、x5 = 第 3 条"。

三个合并都是 `git merge-tree --write-tree` 退出 0，merge-base 都是 8d24529，每棵合并树的六套测试和 check.js（同一份日志副本）都通过：

```
main 951bb00（含 loot+ 1b）  树 6d577be  两边都改：renderer.js、check.js、longmove/README.md、longmove/engine.py
                             decide 1,298、longmove 535、collector 282、common 179、lootplus 284、route 16；check.js 115,522 通过
small-3 e16638b              树 3b30719  两边都改：decide/README.md、renderer.js、check.js、longmove/README.md、config.py、
                             engine.py、tests/test_engine.py、决策树/通用-决策流程.md
                             decide 1,301、longmove 578、collector 282、common 179、lootplus 272、route 16；check.js 115,516 通过
small-4 930baf1              树 394ad41  两边都改：decide/README.md、decide/trees/shared.py、renderer.js、check.js、
                             longmove/README.md、config.py、engine.py、tests/mutations_danger.py、决策树/通用-决策流程.md
                             decide 1,320、longmove 552、collector 282、common 179、lootplus 272、route 16；check.js 115,513 通过
```

上一轮 small-4 还没提交的 `shared.py` 现在是 a30f0da（刚浮上来、主力在水里时不跟随也不走向他），只动 b_follow 的刚浮上来那一支，已经包含在上面的合并里。

线上目录 `git -C C:\Users\Administrator\Desktop\wow-formal-control status --short`：10 个修改（route/ 下 9 个和 lootplus/config.json）、15 个未跟踪（`decide/skills/*.json.bak` 5 个、`r1.json`–`r10.json`），和预期一致。wow-small2 里没有 `__pycache__`，除了这份评审没有别的改动。

</details>

<details>
<summary>文件</summary>

- `decide/trees/shared.py`：`follow_refused_once` 和 `refused_before`（1871 行）代替 20 码内的地方表；`follow_moved_again`（1783-1806 行）从站住过的地方算"又带动了"；删掉 `FOLLOW_REFUSED_HERE_YD` / `FOLLOW_REFUSED_KEEP`。
- `decide/trees/healer.py`：`LOS_CHASE_MAX_S` / `LOS_CHASE_GAP_S`（108 行）、`sight_follow` 沿用 `since`（351-354 行）、`end_sight_follow` 的接力和 `chase_s`（380-402 行）、`chase_watch`（405-416 行）、C1 的 `gave up`（953-954 行）。
- `heal-guard-app/renderer/renderer.js`、`test/check.js`：`gave up` 的文字、红色、"这一串共 N 秒"。
- 测试：`decide/tests/test_follow_stalled.py`（`RefusedBefore` 改写、`A600YdWalk`、x5 的编号）、`test_sight_walk.py`（`ACapOnTheChase`、`OnlyOn` 收多个 id）；变异 `decide/tests/mutations_small2.py`（a25–a37、b33–b42）。
- 文档：`decide/README.md`、`决策树/` 三个文件。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small2 diff 6dd4b90..a68cb8a`。探针和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\s2pa\` 下：`probes\cycle_sweep.py`、`cycle_trace.py`、`patch_left.py`、`mine4.py`，`suites*-status.txt`、`checkjs*.txt`、`mut-*.txt`。

</details>

VERDICT: APPROVED
