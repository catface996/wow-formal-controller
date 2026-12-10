# 小批次 2 审查：看不到人时走过去、跟随没带动就重发、长途出发慢一点（8d24529..a090135）

审查范围：`git diff 8d24529..a090135`，worktree `C:\Users\Administrator\Desktop\wow-small2`，分支 small-2，三个提交（Supervisor msg_e36503f2ceac A、B，msg_9399531c52e9 D'）。行号都按 a090135。现场：2026-12-10 00:39–00:42 UTC 雷斧堡垒团灭，线上 `logs/decide_Owenheal.jsonl`、`logs/longmove.jsonl` 的副本。

21476e7（A）把治疗在战斗里"看不到人就跟随"从服务器跟随改成 `move_to` 他现在的位置，他走动就由 C1 用 `shared.go` 重发。75976ec（B）在治疗和法师的脱战组里、`follow_main` 前面加了 `follow_stalled`：守护以为跟随开着，主力 2 秒里走了 ≥ 2 码（1 秒前就已经走了这么多），自己没动 0.5 码，就马上重发 follow。a090135（D'）让 longmove 每段步行的头 60 码 / 20 秒走 15 码一步，每步之前同伴都要在主力 8 码内。六套测试、两份日志上的 check.js、small-2 自己的变异脚本都通过，B 的重放和实现者的数字一致，D' 全关时和 8d24529 逐字节相同，和 lootplus-1b 合并没有冲突。问题在 A 的优先级：重发放在了 C1，排在安全点和濒危救治前面。

**Watch for:** 看不到的人一直在跑（每轮 ≥ 4 码）时，C1 每轮都重发移动，被打的治疗最多 10 秒去不了安全点，濒危时只剩瞬发（中，confirmed）。B 只会重发 follow；现场在同一个地方三次 follow 都没让治疗动，B 在那里同样没用，D' 等满 40 秒后停下（中，likely）。另有四条低：出发等待时 W6a 的上浮被跳过；D' 让一条水下测试失效、`mutations_danger.py` 跑不完；我写的变异里有两个没被杀；决策树流程图里 C1 还写着 stop_follow（都是低，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

A：终点是他脚下，和以前的跟随一样不检查怪；结束条件、走的路上只放瞬发，都和跟随时一样。变了的是谁先占这一轮。以前跟随由服务器维持，C1 只在结束时占一轮；现在他离上次发的点超过 4 码，或者过了 3 秒，C1 就发一次移动。C1 排在 C2_danger 和 C3_safe_spot 前面，他一直跑，后面两条就一直轮不到。

B：12-04 两段正常走路的记录重放，新旧都是 26 次和 13 次 follow，`follow_stalled` 一次没触发；跟随一直没带动人时每两轮重发一次。B 处理的是"跟随悄悄断了"。如果跟随在那个地方根本走不动（现场三次都是这样），B 只能一直重发 follow，没有退路改走 `move_to`。

D'：正常出发不会卡住。骑士和盗贼离主力超过 8 码才有人叫他们跟，所以每次出发都在第一步的点上等他们一次；跟随者落后 5–8 码时，每个出发步都可能再等 2–3 秒（粗略模型里 400 码多 6–7 秒，README 写的 2 秒是理想跟随下的数字）。D' 全关时 7 个场景和 8d24529 逐字节相同。问题有两个：出发等待挡住了 W6a"开始游泳那一轮把这一步按水面重发"；实现者把 8 处旧测试改成关掉 D' 来跑，漏掉的一条水下测试在默认设置下已经测不出东西。

合并：`git merge-tree --write-tree small-2 lootplus-1b` 退出码 0（树 876b26b），没有冲突，合并后的树测试和 check.js 都通过。

<details>
<summary>Issues (6)</summary>

1. **C1 的重发抢走安全点和濒危读条**（中，confirmed）：`decide/trees/healer.py:901-904` 在 C1（1484 行，排在 C2_danger、C3_safe_spot 前面）重发移动；看不到的人每轮跑 ≥ 4 码时，被打的治疗最多 `LOS_FOLLOW_MAX_S` 10 秒不去安全点，濒危时读条的 Heal 发不出去（开着 `second_action` 时瞬发还能作第二动作发出去）。改法：重发移到 `sight_follow` "已经在走向他"的分支（314–326 行，`go(...)` 或 HOLD），C1 只管结束；补"目标每轮跑 6 码，治疗被打 / 濒危，下一轮就是 C3 / C2"的测试。
2. **跟随走不动时 B 没有退路**（中，likely）：`decide/trees/shared.py:1798-1805` 只会重发 follow；现场 00:39:42、00:39:55、00:41:35 在同一个地方三次 follow 都没让 Owenheal 动，同一个地方 `move_to` 走得动。出发时 D' 会等满 40 秒然后停下。建议（请 Supervisor 定）：连续第二次 `follow_stalled` 后还是没动 0.5 码，就记 `memory["follow_refused"]`、清掉 `memory["follow"]`，由 `b_follow` 现成的分支（1866 行起）在 10 秒内走到主力站的位置。
3. **出发等待跳过 W6a 上浮**（低，confirmed）：`longmove/engine.py:2728` 在出发等待成立时 return，2738 行的 lift 走不到，主力继续走向岸上发的、在水面线以下的那一步。改法：等待且 `lift` 时用 `self._send_step(mp, w["sent"], again=True, lift=True)` 按水面重发这一步（不往前走）；补一条 D' 开着时开始游泳、同伴在 8 码外的测试。
4. **D' 弄弱的测试和变异脚本**（低，confirmed）：`longmove/tests/test_engine.py:2019` `test_an_air_point_on_another_map_is_not_used` 在默认设置下空气点只离主力 1 码，断言总成立，`mutations_breath.py` 的 `fix3 an air point of another map` 存活（119 / 120）；改用 `START_OFF` 或先断言地图 0 时 `halt.air` 为 True。`longmove/tests/mutations_danger.py:67-68` 的 S5 / S6 片段在 `engine.py` 出现两次（602、2797 行），脚本退出码 1；把片段加长到 602 行独有的上下文。另外 8 处 `START_OFF` 让 W5 / W6a / loot / 坐船在默认设置下都没有测试，至少给入水和水下等待各补一条 D' 开着的。
5. **两个变异没被杀**（低，confirmed）：r2 改找别人时不写 `follow_end`、r8 出发等待写最近而不是最远的同伴，测试都没发现。补两条断言：`test_sight_walk` 里换人时有一行 `why: "switch to …"`；两个同伴在 8 码外时，等待文字和停下原因写远的那个。
6. **决策树流程图还写 stop_follow**（低，confirmed）：`决策树/Owenheal-治疗-决策树.md:57` 的 `C1Y["stop_follow"]` 改成"还在走就原地停下（走到自己脚下）"；59、67 行的"跟随他"、95 行"不是看不到人的那种跟随"跟着改。

</details>

<details>
<summary>Details</summary>

### C1 的重发抢在安全点和濒危救治前面

`c1_sight_follow`（`decide/trees/healer.py:881-910`）在没结束时调用 `go(c, walk_point(c, p["pos"]), ...)`（901 行）。`go` 在新目的地离上次发的点超过 `MOVE_SAME_YD` 4 码时马上返回移动，否则每 `MOVE_RESEND_S`（实际 2.5 秒）返回一次。C1 排在 C2_danger、C3_safe_spot 前面（1484–1487 行），只要这一轮有重发，后面两条就不跑。以前 C1 在走的中途一律返回 None，C3 的移动下一轮就打断跟随。

探针（`%TEMP%\s2rev\probe_c1.py`、`probe_c1b.py`，`decide.tests.test_healer.Sim`）：坦克在 20 码外看不到，第 1 轮开始走过去，从第 3 轮起坦克每轮往前走，第 4 轮起治疗血量 15% 或者被一只怪打，治疗每轮走 5 码。8d24529 和 a090135 各跑一遍：

```
                                            8d24529                         a090135
坦克每轮 6 码，治疗 15%，没有第二动作        第 4 轮 Desperate Prayer         第 3–9 轮都是 C1 重发，濒危 6 轮没有救治
坦克每轮 6 码，治疗被打，没有第二动作        第 4 轮 C3 去安全点              第 3–9 轮都是 C1 重发，C3 一次没轮到
坦克每轮 3 码，治疗 15%                      第 4 轮 Desperate Prayer         第 4、5 轮重发，第 6 轮才轮到 C2
坦克每轮 6 码，治疗被打，second_action 开   第 4 轮 C3 去安全点 + Renew      第 3–9 轮都是 C1 重发，C3 一次没轮到
坦克每轮 6 码，治疗 15%，second_action 开   第 4 轮 Desperate Prayer          瞬发作第二动作照常发（第 4 轮 Desperate Prayer，
                                                                              第 6–9 轮盾），读条的 Heal 一直发不出去
```

线上 `decide/config.json` 给 Owenheal 开了 `second_action`。这时 C2 的瞬发可以跟在 C1 的移动后面发出去，但 C3 的移动和 C2"先停下再读 Heal"的停下都是移动，两个移动不能配对（`decide/pairing.py` 的 movement 规则）。最长持续 `LOS_FOLLOW_MAX_S` 10 秒。条件是他每轮离上次发的点超过 4 码，也就是在跑（坦克换怪、盗贼追逃跑的怪、法师后撤）。他站着时 C1 每三轮占一轮。

`test_healer.py:557` 的 `test_attacked_while_walking_to_him_the_safe_spot_wins` 只测了目标站着、刚开始走就被打，那一轮 C1 不重发，所以测不到。

改法：把重发放回发起这次行走的规则里，C1 只管结束。`sight_follow` 里"已经在走向他"那个分支（314–326 行）原来返回 HOLD，改成：

```python
    if lf and lf["id"] == p["id"]:
        act = go(c, walk_point(c, p["pos"]), f"{p['name']} out of sight, {p['dist']:.0f} yd: walk to him")
        if act:
            lf["to"] = act["pos"]
        return act or HOLD
```

C1 的 901–904 行改成 `return None`。这样 C2 为它的濒危目标重发，排在 C2 自己的位置；C4 为它的目标重发，排在 C3 后面。被打时 C4 本来就不为任何人走（`stay`），C3 的移动下一轮结束这次行走，和跟随时一样。代价：C4 的顺序里排在他前面的人这一轮先拿到瞬发时，这一轮不重发，移动走向上次的点，10 秒超时照旧兜底。

`move_to` 的终点就是他脚下，5 码内结束要到下一轮才判断，所以通常停在离他 0–2 码处（`test_sight_walk` 里停在离 Owenblade 1.4 码，打他的怪离他 1.2 码），在打他的怪的近战范围里，和以前的服务器跟随一样。

### follow_stalled：重放和重发间隔

开环重放（`%TEMP%\s2rev\replay_follow.py`）把 `data/observe/rounds-1312.jsonl` / `-1525.jsonl` 的副本按记录里的位置、血量、战斗状态和每轮的 `ts` 喂给治疗和法师的守护，follow / move 一律回 OK：

```
                       8d24529                    a090135                    follow_stalled
rounds-1312   治疗 14、法师 12（共 26）    治疗 14、法师 12（共 26）    0
rounds-1525   治疗 7、法师 6（共 13）      治疗 7、法师 6（共 13）      0
FOLLOW_REACT_S 0 / 0.5：rounds-1312 治疗 1 次、法师 2 次误触发；1.0 / 1.5：0 次
```

0.5 和 0 一样，因为取样点是"至少 FOLLOW_REACT_S − 0.5 秒前"的那一轮，0.5 时取到的就是这一轮。所以 1.0 比会误触发的值只多一轮余量，服务器跟随反应慢过 1 秒时（比如 12-07 那种服务器忙）会多出几次重发。

还没带动人时：上次发 follow 那一轮本身就是下一个窗口的起点，一秒一轮时隔两轮重发（`test_the_start_as_it_was` 的第 3、5 轮），轮间隔不匀时最短 1.5 秒。用户的"减少重复跟随"里 5–10 码要站满 3 秒，这里只在主力走开时缩成约 2 秒，这是 Supervisor 的 B；主力站着、离它 5 码内时照旧不发（1793–1794 行）。

### 重发 follow 帮不了在那个地方走不动的跟随

B 的唯一动作是再发一次 follow（`refollow`，`decide/trees/shared.py:1798-1805`）。现场在同一个地方三次 follow 都没让 Owenheal 动：00:39:42.31 `follow_main` 重发"Owentank 6 yd, not moving 447 s"，1 秒后开打，位置没变（这一次和 B 要做的完全一样，B 在测试里 00:39:44.3 才第一次触发）；00:39:55 战斗里跟随 31 码外的坦克 6 秒、00:41:35 跟随 6.6 码外的 Owenblade 3 秒，位置都没变。同一个地方 `move_to` 却走得动，A 就是因此改成走过去的。447 秒里主力没走过，所以"跟随早就断了"和"跟随在这里走不动"分不出来，后两次说明是后一种。`test_the_start_as_it_was` 结束时也断言 Owenheal 还在原地：测试只证明 B 发了 follow，没证明 follow 有用。

后果：脱战时同样的事再发生，B 每 2 秒发一次 follow，治疗还是不动；D' 在出发时等它 40 秒，然后整趟停下（"Owenheal 掉队 15 码……"）。这比 8d24529 安全（不会丢下治疗往前走），但治疗还是跟不上。

建议（请 Supervisor 定）：连续第二次 `follow_stalled` 之后角色还是没动 0.5 码，就按跟随被拒处理，记 `memory["follow_refused"] = c.now`、清掉 `memory["follow"]`。`b_follow` 现成的分支（1866 行起）会在 `FOLLOW_REFUSED_S` 10 秒内走到主力站的位置，每 1.5 秒重发一次。

### 出发阶段：等人和代价

`_follow` 在出发等待之前跑，所以等的时候 follow 照发。骑士和盗贼离主力超过 `follow_yd` 8 码才收到 follow，出发时大家站在一起，所以第一步走出去以后总要在第一步的点上等他们一次：模拟世界（跟随没有延迟、保持 2 码）里 400 码和 1500 码各多 2 秒、各等 1 次，和 README 一样。下一步在主力离这一步的点 6 码（`reach_yd`）时就要发，那时主力还在走，落后 5–8 码的跟随者正好在 8 码线上下。粗略的延迟模型（`%TEMP%\s2rev\probe_lag.py`：跟随晚 1 秒起步，追的是主力 1–1.5 秒前的位置）里 400 码多 6–7 秒，出发阶段 4 步每步都等一次，4 次共 9–10 秒，每次主力在步点站住后跟随者就跟上。README 的"多 2 秒"是理想跟随下的数字。

只有不过来的人会让它停下：等满 `straggle_max_s` 40 秒，按掉队停。等掉队（`group_yd` 30）排在前面，结束后紧接着可能是出发等待，两个计时各自从头算，最坏共 80 秒。

每段步行都有自己的出发阶段。飞行、坐船之后正合适；但 path_plan 只走到半路时拆成的两段直接步行（`engine.py:1191-1196`）中间也会重新开始，主力在半路终点 D 改成 15 码一步、等所有人进 8 码，这时队伍本来就一起在走。只多几秒；如果不想要，可以只在第一段和非步行段之后启用。

请求里要核对的其余几项：W5 排在前面并清掉 `start_wait`；战斗、休息、读不到数据后的 `_resumed` 也清掉它，loot+ 之后照样先等人；等待时 `hist` 被清空，不算卡住，也不计入 `start_s`；`_danger_ahead` 每个步行轮都在等待之前跑；`/plan` 的 `eta_s` 不含出发等待，每段几秒。

### W6a 上浮在出发等待时被跳过

`_walk` 在 2725 行算出 `lift`（主力开始游泳那一轮，把在岸上发的、终点在水面线以下的那一步按水面重发），2728 行出发等待成立就直接 return，2738 行的 `if lift and not new: ... lift=True` 走不到。`lift` 时 `new` 或 `again` 常常也成立（15 码一步里有 6 码在 `reach_yd` 内），这时如果有同伴在 8 码外，主力继续走向岸上发的那一步。等待持续多久，`swim_start` 就留多久，每一轮都被跳过。

探针（`%TEMP%\s2rev\probe_lift.py`，`World(LONG)`，第 1–4 轮之后五人开始游泳，Owenblade 在主力后面 10 码、不动）：D' 关时第一个游泳轮就有 lift；D' 开时 6 轮里一次 lift 都没有，主力的移动停在开始游泳前发的那一步。两处记录过的岸边入水（`BankWorld` 1280、1331）里 D' 反而更好：第一步只有 15 码，留在岸上，主力在水面线以下 0 秒（D' 关时 1 秒）。所以影响小，W5 也会在呼吸条开始掉时把主力带上去，但这一步确实被跳过了。

改法：出发等待成立而 `lift` 也成立时，按水面重发现在这一步，不往前走：

```python
        if (new or again) and self._start_hold(mem, now):
            if lift and not self._held(self.main):
                self._send_step(mp, w["sent"], again=True, lift=True)
            return
```

### D' 关掉的测试和两个变异脚本

`test_engine.py` 新加的 `START_OFF` 用在 8 处（747、852、1276、1338、1946、2087、5496、6777 行）：等掉队计时、Duskwood 河、W6a 岸边入水（含 lift）、两条水下等待、loot 顺序、坐船下甲板。我把 `START_OFF` 换成 `{}`（默认设置）跑了一遍：10 条失败，逐条看过，都是步长、时间或事件顺序写死了（比如"岸上那一步是 40 码，走到河床"、"resume 在 loot 之后"，现在多了一条 `resume key=start`），没有一条是行为坏了。但这样 W5 / W6a / loot / 坐船在默认设置下都没有测试，上一节的 lift 问题就是这样漏掉的。

漏改的一条：`Water.test_an_air_point_on_another_map_is_not_used`（2019 行）还用默认设置。D' 开时，第 4 轮主力正站在步点上等人，它"最后能呼吸的点"离它 1 码，按 2 码规则本来就不算点，不管地图对不对断言都成立。`mutations_breath.py` 的 `fix3 an air point of another map` 因此存活（119 / 120，small-1 审查时 120 / 120）。D' 关时这个变异会被杀（空气点 14 码，变异后 `halt.air` 为 True）。

`longmove/tests/mutations_danger.py:67-68` 的 S5 / S6 用片段 `or m.get("life") != ALIVE or m.get("flying")` 定位，`_start_hold` 的 2797 行有同样的文字，片段出现两次，脚本报 "SNIPPET x2"，106 / 108，退出码 1。

### 我写的变异

`%TEMP%\s2rev\mine.py`，用 `mutations_breath.py` 的 harness，10 个，杀掉 4 个：r3 C1 每轮都重发、r6 / r7 `FOLLOW_REACT_S` 0.5 / 1.5、r9 出发等待结束后状态里还留着 `start`。存活的 r1（战斗里的 stop_follow 在走向他时也发）、r4（1 秒前没有样本就不判断）、r5（窗口起点自己的位置没读到时不再跳过）、r10（出发等待不挡"站在步点前重发"）实际等价：走过去的移动被受理时 `memory["follow"]` 已经清空；有更早的样本就一定有 1 秒前的样本；`dist(None, …)` 返回无穷大，照样不触发；出发等待时主力站在步点上，是 `new` 不是 `again`。另外两个是缺口：r2 改找别人时不写 `follow_end`（"switch to …" 那一行只有 check.js 测了显示）；r8 出发等待的文字和停下原因写最近的同伴而不是最远的。

### 验证

六套测试在 `%TEMP%\s2rev\new`（`git archive a090135`）里依次前台运行，带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`：decide 1,262、longmove 511、collector 282、common 179、lootplus 272、route 16 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（12-10，8,418 行）：19,472 项通过、0 项失败；用 `logs/archive/*-20261209-*.jsonl` 的副本（85,537 行，其中 12 条旧格式的 `follow`、12 条 `follow_end`，没有 `how`）：186,094 项通过、0 项失败、0 行缺格式。

变异脚本都在 wow-small2 里运行（只读工作树，改动在 `%TEMP%` 的副本里，副本里 0 个 `__pycache__`）。`mutations_small2.py`：基线通过，63 个变异全部被杀。`mutations_small1.py`：基线通过，46 / 46。`mutations_breath.py`：基线通过，119 / 120。`mutations_danger.py`（engine.py 改了，顺带跑）：基线 156 个测试通过，106 / 108，S5 / S6 没能应用。

D' 全关和 8d24529 的差分（`%TEMP%\s2rev\diff_off.py`）：400 码、1500 码开阔地，一人掉队 30 秒，BankWorld 1280 / 1331，打架加拾取，水下缺氧，共 7 个场景，调用和事件逐条相同。15 码拦不住第二步也核对过：`start_group_yd` 8、12 时 13 秒里只有 1 步，15 时有 2 步，主力走到离不动的 Owenheal 23.5 码处才停。

合并：merge-base 是 b14080a，lootplus-1b 不含 small-1。`git merge-tree --write-tree small-2 lootplus-1b` 退出码 0，树 876b26b，没有冲突。从 merge-base 算，两边都改了的文件有 `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/engine.py`、`longmove/http.py`、`longmove/tests/test_http.py`；前四个也在本次 diff 里，后两个是 small-1 的。`engine.py` 里 lootplus-1b 的改动在基线 174–1902 行之间（loot+ 退出、`recent_loots`），本次的在 8–52、141–153、1522–1535、2338–3085 行，不挨着，逻辑上也不交叉。合并后的树（`%TEMP%\s2rev\merged`）：longmove 520、lootplus 262、decide 1,262、common 179、collector 282、route 16 个测试通过，check.js 19,495 项通过、0 项失败。lootplus-1b 单独跑 longmove 有 1 条失败（`test_http.Live.test_bounded_run_passes_the_body_file_and_stops_at_the_limit_even_with_a_grandchild`，`%TEMP%` 里别处留下的 `longmove-notify-*.txt`，small-1 修过），合并后通过。

</details>

<details>
<summary>文件</summary>

- `decide/trees/healer.py`：A，`sight_follow` 发 `move`，`walk_point`、`sight_walk_lost`，C1 重发和结束时原地停下，prepare 用 `sight_walk_lost` 判断被拒 / 被打断；B，脱战组加 `S.FOLLOW_STALLED`，prepare 调 `follow_watch`。
- `decide/trees/shared.py`：B，`follow_watch`、`follow_stalled`、`refollow`、`FOLLOW_STALLED` 和四个常数。
- `decide/trees/mage.py`：B，脱战组加 `S.FOLLOW_STALLED`，prepare 调 `follow_watch`。
- `decide/trees/spotlog.py`：`follow` / `follow_end` 多 `how`、`to`。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`how: "walk"` 的站位行文字、`follow_stalled` 节点名。
- `longmove/engine.py`、`longmove/config.py`：D'，`_step`、`_start_on`、`_start_clock`、`_start_hold`、`_start_resume`，四个设置。
- 测试：`decide/tests/test_sight_walk.py`、`test_follow_stalled.py`、`longmove/tests/test_start.py`（新），`test_healer.py`、`test_spotlog.py`、`test_handoff.py`、`test_mage.py`、`longmove/tests/test_engine.py`（`START_OFF`）；变异脚本 `decide/tests/mutations_small2.py`（新）。
- 文档：`decide/README.md`、`longmove/README.md`、`决策树/` 三个文件。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small2 diff 8d24529..a090135`。审查用的副本、探针和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\s2rev\`。

</details>

VERDICT: NEEDS_CHANGES
