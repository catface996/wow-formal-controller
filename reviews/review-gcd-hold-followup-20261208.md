# 公共冷却保持改由各树的 shared.gcd 等待（修复轮复审）

依据：第一次审查 `reviews/review-gcd-hold-20261208.md`（d4e7486 对 ce4584c，NEEDS_CHANGES，8 条）；修复提交 efa0b36（`git diff d4e7486..efa0b36`，worktree `wow-gcd-hold`，分支 `gcd-hold`）；Supervisor 决定 msg_4588656a789f（第 2 条照提议修；第 1 条选 (a)，照样等保持，"不走"晚一轮判出来可以接受；第 3 条保持结束时不加决策，下一轮出手）；`wow-formal-control/logs/decide_*.jsonl`（2026-12-08，只读）。严重程度分 高 / 中 / 低；把握程度分 已确认（读代码，或用测试里的 `Sim` / `Party` / `Executor` 重放、在内存里改常量做变异检查，脚本在仓库外的 `%TEMP%\review_gcd_hold_fu\`）/ 很可能 / 可能。仓库里除了这份审查没有改任何文件。`$env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s decide/tests -t .`：780 个测试全部通过。

efa0b36 把保持从 `ready()` 挪到了树里：`shared.learn_common` 读拒绝里的 "global cooldown (N ms left)"，把 `memory["gcd_until"]` 设到 N 毫秒以后（封顶 2 秒，判成"公共冷却不走"的和没有毫秒数的不设），于是 `shared.gcd` 为真，各条规则走自己为公共冷却写的分支；`ready()` 不再看保持，执行器的跳过留作兜底。第 1、3 条按 Supervisor 的决定写进 README，并加了每秒一轮的测试。8 条里，第 2、4 条修好，第 1、3 条按决定处理，第 5、7、8 条只做了一部分，第 6 条没动。新发现一个低问题：树的保持从这一轮的决策时刻起算，执行器的保持从被拒的那次调用起算，施法链里被拒的技能前面还有别的调用时，树早结束大约一次调用的时间。

**Watch for:**
- 树的保持比执行器早结束（低，已确认）：重放里护盾先因蓝不够被拒，Heal 再被回 950 ms，每次调用 0.09 秒。树的保持到 t0+0.950，执行器的到 t0+1.040；t0+1.00 那一轮树选了 Heal，执行器三个技能都跳过，没有调用，记成一次失败。hold=False 规则下面的跟随或走路会丢这一轮。当天 679 次带毫秒数的拒绝里只有 5 次不是链里的第一次调用，没有一次落进这个空当。
- 第 6 条没处理（低，已确认）：判"不走"的比较 `decide/execute.py:334` 和 README 的说明 `decide/README.md:152` 都没改，也没有决定记录。
- 法师和坦克没有保持的树层测试（低，已确认）：法师 C2_survive 的修复只靠读代码和仓库外重放确认，测试只覆盖了治疗。
- 日志仍分不出"在等服务器报的公共冷却"（低，已确认）：拒绝记录没有保持时长，被挡的轮次和自己施法后的公共冷却记得一样。

**Verdict**：APPROVED（第一次审查的中等问题都修好了，或者按 Supervisor 的决定处理了；剩下的和新发现的都是低，可以放到下一个提交）

## High-level view

五棵树都看得到这次拒绝：各树 `learn` 的第一行都调 `shared.learn_common`，从根组的 `prepare` 进来，每轮按 `last["t"]` 学一次，第二个动作被拒时下一轮也学得到。治疗 C2_danger 在保持里整轮等（新测试）；法师 C2_survive 等一轮再放 Frost Nova，不再走开（仓库外重放）；法师休息时不会因为造水"没就绪"改去喝水。

`shared.gcd` 最长为真 2 秒，各树多出来的只有它们自己为公共冷却写好的分支，没有一棵树把 `gcd_until` 当成"刚有施法被受理"。坦克、骑士、盗贼当天带毫秒数的拒绝最大 651 / 949 / 548 ms，下一轮来时保持已经结束。hold=False 的规则让给下面的跟随和走路；保持唯一会引出的移动是治疗走在非安全点路线上时 `stop_here` 停下等读条。第二个动作的配对判断用按角色固定的公共冷却长度，不读 `gcd_until`。

缺口在起算时刻。`learn_common` 用的 `last["t"]` 是 runner 调用执行器之前的时刻，执行器用被拒那次调用开始时的时钟。链里前面还有一次被拒的调用（蓝不够、技能冷却、"不走"）时，树早结束 80–125 ms，落进空当的那一轮树选出施法、交给兜底跳过。拒绝的解析和 2 秒封顶也因此在两处各写了一份，测试只钉住了封顶相等。

第一次审查的低问题里，第 4 条随 `ready()` 的改动修好了；第 5 条补了每秒一轮的测试，测试名和 README 没改；第 6 条没动；第 7 条只补了治疗；第 8 条只把 README 改成"兜底"，日志还是看不出保持。

<details>
<summary>Issues (6)</summary>

1. **树的保持比执行器早结束**（低，已确认）— `decide/trees/shared.py:829`（`t = last["t"]`）、`:847-851`；`decide/runner.py:261`、`:268`、`:357`；`decide/execute.py:350`、`:396-398`。场景：链里被拒的技能前面还有一次调用，树的 `gcd_until` 比执行器的 `gcd_hold_until` 早一次调用的时间（实测 80–125 ms）；落进去的那一轮树选出施法、执行器全部跳过，hold=False 规则下面的跟随或走路丢一轮，记一次失败。修：执行器设保持时把绝对的结束时刻放进施法结果（如 `res["gcd_hold_until"]`），`learn_common` 直接取它，不再自己解析，`shared.py:200-202` 的 `REPORTED_GCD_MAX_S`、`_REPORTED_GCD` 随之删掉；或者让 `shared.gcd` 同时读 `c.book.gcd_hold_until`。加一个 `Party(call_dt=0.09)` 的测试：两次调用的链，下一轮在 +1.0 秒，断言树 HOLD、结果里没有 `skip`。
2. **判"不走"的比较仍分不出"正在走"**（低，已确认；第一次审查第 6 条，没修）— `decide/execute.py:334`、`decide/README.md:152`。场景：保持之后同一技能第二次被拒时，读数一定来自另一段冷却或卡住的那段；别人刚起的一段冷却只要比上次少不到 500 ms，就被当成卡住，那个技能锁 1.5 秒、换下一个。修：判据改成两次读数相差不超过约 100 ms，README 里"正在走的公共冷却一般不会被误判"那段跟着改；不改的话，请 Supervisor 给个决定并写进 README。
3. **测试名和 README 仍按"正在走的冷却"描述不可能的读数**（低，已确认；第 5 条的剩余部分）— `decide/tests/test_decide.py:314`（`test_a_global_cooldown_that_runs_down_still_ends_the_round`，[1426, 200] 隔 1.5 秒）、`:319-328`（[900, 500] / [900, 300] 隔 1.0 秒）、`decide/README.md:152`。场景：第二个读数之前上一段冷却已经走完，测的是"另起的一段冷却"。修：改测试名和 docstring，README 改成"另起的一段冷却"。
4. **法师、坦克没有保持的树层测试**（低，已确认；第 7 条的剩余部分）— `decide/tests/test_mage.py`、`test_tank.py`；被测代码 `decide/trees/mage.py:822-823`（C2_survive 的 Frost Nova）、`:1480`（休息时造水）、`decide/trees/tank.py:671`（嘲讽）。场景：法师 C2_survive 在 d4e7486 下会走开最多 12 秒，efa0b36 下等一轮，这个差别只有仓库外的重放看得到。修：照 `Survive.test_frost_nova_first_when_hit_in_melee` 的布局，让 Frost Nova 被回 "global cooldown (1400 ms left)"，断言下一轮 `by` 为 C2_survive、没有动作、`memory` 里没有 `save`，再下一轮放 Frost Nova；坦克加一个嘲讽被回带毫秒数的公共冷却、下一轮不嘲讽、不记 `taunt_t` 的测试。
5. **日志看不出保持**（低，已确认；第 8 条的剩余部分）— `decide/execute.py:399`、`decide/runner.py:297-299`、`decide/trees/shared.py:1054`。场景：设保持的那条拒绝记录没有时长；被挡的轮次只在持有节点变化时记一行 `hold: Owenheal/C_fight/C2_danger`，和自己施法后的公共冷却一样；`no_cast_in_gcd` 设了 `flags["gcd_held"]`，没有地方读它。修：第 1 条的 `gcd_hold_until` 一并写进日志（或在拒绝条目里加 `hold_s`）；`hold` 行带上 `flags["gcd_held"]` 和保持剩下的秒数。
6. **执行器字段注释过时**（低，已确认）— `decide/execute.py:208`：`gcd_hold_until` 的注释还写 "no spell before this (ready)"，`ready()` 已经不读它了。修：改成"`_cast` 的兜底；树经 `shared.gcd` 等"。

</details>

<details>
<summary>Details</summary>

## 第一次审查的 8 条

| # | 问题 | 结论 | 位置 | 说明 |
|---|---|---|---|---|
| 1 | "公共冷却不走"晚一轮 | 按决定处理（Supervisor 选 (a)） | `decide/README.md:151` 末句；`decide/tests/test_decide.py:427-437` | 每秒一轮：被回 1426 → +1 秒不发调用 → +2 秒仍是 1426，判"不走"，这一轮放出 Renew。README 写明"'公共冷却不走'因此晚一轮才判得出来（Supervisor 选择照样等）"。 |
| 2 | 树把保持当成"冷却中" | 已修好（缺口见 Issues 第 1 条） | `decide/trees/shared.py:200-202`、`:847-851`；`decide/execute.py:273-277`、`:351-354`；`decide/README.md:151` | `learn_common` 按拒绝里的毫秒数设 `gcd_until`；`ready()` 不再看保持；`_cast` 的跳过留作兜底。治疗 C2_danger 有测试（`decide/tests/test_healer.py:248-265`）。法师 C2_survive 在仓库外重放：第二轮 HOLD，第三轮放 Frost Nova；换成 d4e7486 的做法，第二轮记下 `save` 走开。 |
| 3 | 出手不提前 | 按决定处理 | `decide/README.md:151`（"下一轮才出手"） | 保持结束时不加决策，README 不再写成"N 毫秒后出手"。 |
| 4 | "不走"锁下限的测试被保持遮住 | 已修好 | `decide/tests/test_decide.py:342`（没改）；`decide/execute.py:273-277` | `ready()` 不看保持之后，`:342` 只查 Fade 自己的锁；把 `GCD_STUCK_S` 改成 0.9，`:342` 失败。 |
| 5 | 改过的测试用不可能的读数，缺真实节奏 | 部分 | 新增 `decide/tests/test_decide.py:427-437`；没改 `:314`、`:319-328`、`decide/README.md:152` | 每秒一轮的回放补上了；测试名和 README 见 Issues 第 3 条。 |
| 6 | 判"不走"的比较分不出"正在走" | 没修 | `decide/execute.py:334`、`decide/README.md:152` | 提交说明里没提，也没有决定记录。 |
| 7 | 树层没有保持的测试 | 部分 | `decide/tests/test_healer.py:248-265` | 只有治疗；法师、坦克见 Issues 第 4 条。 |
| 8 | 日志里看不见保持 | 部分 | `decide/README.md:151`；`decide/execute.py:399`；`decide/runner.py:297-299` | README 把 `skip: not_ready, hold: gcd` 改写成兜底的记录（Issues 第 1 条的空当正是它出现的时候）；拒绝记录、被挡的轮次仍没有保持的信息。 |

## 保持期间五棵树做什么

`learn` 的第一行都调 `S.learn_common`（`decide/trees/tank.py:405`、`healer.py:359`、`mage.py:750`、`paladin.py:274`、`rogue.py:316`），都在根组的 `prepare` 里、`last["t"]` 变了才调（`tank.py:379-381`、`healer.py:311-313`、`mage.py:715-717`、`paladin.py:233-235`、`rogue.py:301-303`）；根组没有 `when`，每次决策都先跑 `prepare`（`decide/tree.py` 的 `Group.pick`）。第二个动作被拒时 `self.last` 换成它（`decide/runner.py:369`），下一轮学到。`gcd_until` 只在 `shared.py` 里读写。

五棵树里每一处施法都挡在 `shared.gcd` 后面（`no_cast_in_gcd`、规则条件里的 `not gcd`，或函数里自己查），所以保持期间各规则走的是作者为公共冷却写的分支：

坦克的 taunt、interrupt、threat 条件带 `not S.gcd(c)`（`decide/trees/tank.py:671-674`），保持里跳过，落到 attack 和 hit 的 HOLD，`taunt_t` 不动。骑士的 buffs、save_healer、hammer_of_justice、seal、judgement 带 `not gcd(c)`（`paladin.py:756-782`），落到 attack 或组末 HOLD；heal_healer、heal 整轮等；SELF_SAVE 是 hold=False（`paladin.py:579`）。`loh_cooling`（`paladin.py:412`）读 `ready()`，不再把保持当成圣疗在冷却。盗贼的连击、Evasion、Feint 带 `not S.gcd(c)`（`rogue.py:291`、`:354`、`:416`），近战范围里有施法者时 HOLD（`:371-372`），撤退和赶路组里没有施法。这三个角色当天带毫秒数的拒绝最大 651 / 949 / 548 ms，按每秒一轮，下一轮来时保持已经结束，实际碰不上。

法师的战斗施法都经 `casts()`（`mage.py:1995-1999`，hold=True）。撤退时的 `r_nova` 自己查 `S.gcd`（`mage.py:1020`），保持里让给撤退的走路。休息时 conjure_more / conjure 是 hold=True（`mage.py:1480`、`:1484`），不会落到喝水。buffs、restock 是 hold=False（`mage.py:2017`、`:2019`），跟随照走。保持里唯一不是"等"的动作是 `c3_refresh` 照样先延长羊的标记，那条规则本来就为公共冷却这样设计（`mage.py:1030`）。

治疗的 heal_below_70、C2_danger、C4_heal、C5 是 hold=True（`healer.py:770`、`:780`、`:784`、`:785`），这一轮下面的 C3 安全点和药水都不动。撤退和赶路的 instant_heal、buffs、C3_safe_spot 是 hold=False（`:763`、`:766`、`:774`、`:782`），让给走路和跟随。保持唯一会引出的移动在 C2_danger 里：走在不是去安全点的路线上、手里有读条技能时，`not S.gcd(c)` 不成立，就 `stop_here` 停下等读条（`healer.py:454-458`）。这也是树为公共冷却写的分支；改之前那一轮是发护盾被拒、人接着走。

`pairing.allowed` 拿到的 `gcd_s` 是 `shared.gcd_s(ctx)`（`decide/runner.py:347-348`），即按角色固定的 0.8 / 1.5 秒（`shared.py:58-62`），不读 `gcd_until`，保持不改变哪些组合被允许。第二遍在这一轮的决策时刻判 `shared.gcd`，保持中第一遍放出的移动后面不会跟施法。

## 树的保持从决策时刻起算

runner 在调用执行器之前取 `now`（`decide/runner.py:261`），记成 `last["t"]`（`:268`；第二遍的 `t2` 也在调用前取，`:357`），`learn_common` 用它加 N（`decide/trees/shared.py:829`、`:847-851`）。执行器在每个技能调用前重新取时钟（`decide/execute.py:350`），保持从被拒那次调用开始算（`:396-398`）。链里前面还有一次真正发出去的调用时，执行器的保持晚结束一次调用的时间。

用 `decide/tests/party.py` 的 `Party(who=("Owenheal",), call_dt=...)` 重放：坦克 15% 血，护盾被回 "not enough mana"，链里下一个 Heal 被回 "global cooldown (950 ms left)"，第二轮之前去掉 Heal 的失败：

```
每次调用   树的 gcd_until   执行器保持    t0+1.00 那一轮
0 s        t0+0.950         t0+0.950     Heal 放出
0.09 s     t0+0.950         t0+1.040     树选 Heal（C2_danger），执行器 Heal / Lesser Heal / Renew 都记
                                         skip: not_ready, hold: gcd，没有调用，failed 计数加 1
```

规则是 hold=True 时，游戏里的结果和树自己等一样，只是决策记录变成一次失败的施法。规则是 hold=False 时，本该返回 None、让给下面的跟随或走路，现在返回了施法、被兜底挡掉，下面那条这一轮没机会执行；法师撤退时的 `r_nova` 也一样，Frost Nova 被跳过，那一轮的走路没发。

当天日志里，679 次带毫秒数的公共冷却拒绝有 5 次不是链里的第一次调用：法师 4 次是 Fire Blast 回冷却、接着 Scorch 回公共冷却（N 为 0.75–1.35 秒），治疗一次是 21:21:59 护盾判"不走"、接着 Heal 回 792 ms。这些结果整体耗时 156–253 ms，N 加上前面那次调用的时间都没跨过下一轮的时刻，当天一次也没落进空当（已确认）。

两边各算一遍还有维护上的风险：解析毫秒数的正则（`shared.py:202` 对 `execute.py:107`）和 2 秒封顶（`shared.py:200` 对 `execute.py:106`）各有一份，`test_decide.py:425` 只钉住了封顶相等，服务器回复的写法再变时可能只改了一边。让执行器把算好的结束时刻放进结果、树直接取，两个问题一起消失，日志里也就有了第 8 条要的保持时长。

## 测试和变异检查

新测试覆盖执行器的保持和兜底（`test_decide.py:394-407`、`:409-425`）、每秒一轮判出"不走"（`:427-437`）、`learn_common` 设 `gcd_until`（`:439-454`），以及治疗 C2_danger 在保持里整轮等（`test_healer.py:248-265`）。

在内存里改模块常量或方法再跑这些测试（`%TEMP%\review_gcd_hold_fu\mutate.py`）：`GCD_STUCK_S` 改成 0.9，`test_decide.py:342` 失败；`learn_common` 不认毫秒数，治疗测试（`:261`）和 `learn_common` 测试（`:451`）失败；`ready()` 恢复成看保持（d4e7486），治疗测试和 `test_decide.py:402` 失败；去掉执行器兜底（`GCD_HOLD_MAX_S` 改成 0），三个执行器测试失败，治疗测试照样通过，因为树自己会等；树的封顶改成 1 秒，治疗和 `learn_common` 两个测试失败。

没测到：法师 C2_survive 和休息造水在保持里的行为、坦克的嘲讽、链里前面有调用时树和执行器的结束时刻对不上（Issues 第 1 条）、第二遍碰上保持。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py`：`REPORTED_GCD_MAX_S`、`_REPORTED_GCD`；`gcd()` 文档；`learn_common` 按拒绝里的毫秒数设 `gcd_until`。
- `decide/execute.py`：`ready()` 去掉保持条件；`_cast` 的跳过改成兜底（`ready()` 不成立或保持未过）；模块文档改写。
- `decide/tests/test_decide.py`：保持测试改成 `ready()` 为真；封顶测试加树和执行器的封顶相等；新增每秒一轮"不走"和 `learn_common` 两个测试。
- `decide/tests/test_healer.py`：新增 C2_danger 在保持里整轮等的测试。
- `decide/README.md`：失败原因表"服务器报了公共冷却剩多少"一行改写。
- `reviews/review-gcd-hold-20261208.md`：第一次审查，随提交入库。

完整改动：`git diff d4e7486..efa0b36`。

</details>
