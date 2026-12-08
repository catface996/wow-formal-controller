# 骑士自救复审：让位救治疗、Forbearance 记忆、改成树的第一个节点（b7ccfda、59f6046）

b7ccfda 修了上一轮审查（review-paladin-self-save-20261208，NEEDS_CHANGES）的第 1、3、4、7 条。59f6046 按 Supervisor 的三条决定（msg_67d193f88234）改了留下的第 2、5、6 条：`self_save` 成了骑士树的第一个节点，排在上浮前面，气剩 10 秒以内时上浮优先；一条规则取代了大撤退、赶路、救治疗前的三处放置；"被打"改成 10 码内有攻击者或 2 秒内掉血；20% 线改用 `shared.dangers`（现在或 3 秒后低于 20%）。不在大撤退时，只要 Owenheal 需要保命技能（`healer_saves` 不为空），自救就让给救治疗。在导出的 59f6046 上，539 个 Python 测试和 check.js（71294 项）都通过。

**Watch for：** 自救让位只看 `healer_saves` 里有没有技能，不看技能放不放得出去。Owenheal 在视线外或射程边上时，服务器每轮都拒绝 Lay on Hands 和 Blessing of Protection；执行器对这类拒绝不标不可用，下一轮自救照样让位，骑士自己的 Divine Protection 一直放不出去（确认，模拟：8 轮 0 次）。Owenheal 低于 25% 但在 30 码外时不会这样：`healer_saves` 不含 Blessing of Protection，第 1 轮就放 Divine Protection（确认，模拟）。另外，`travel_hold_hp_pct` 设到 25 以下时，自救会让给一个 `T_travel` 里根本不跑的救治疗（确认，模拟，依赖配置）。

**Verdict**: NEEDS_CHANGES

## High-level view

b7ccfda 说"救治疗组里再放一条 `self_save` 永远轮不到"，在树这一层成立：不在公共冷却里时，`healer_saves` 一有技能，`save_healer` 就返回施法；在公共冷却里两条都跳过。漏洞在执行器那一层，规则返回了施法，不等于服务器放了。被拒为视线、射程、目标无效时，`healer_saves` 不会变空，自救等的"下一个空轮"永远不来。上一轮我建议的"救治疗组里再放一条"也有这个洞。能堵住它的，是把 Divine Protection 接在 Owenheal 保命技能的回退链后面，被拒时执行器同一轮就退到它。

其余几条修复的核对结果：第 3 条有效，Divine Protection 被受理后记 `forbearance_until`，60 秒内不对自己放 Lay on Hands，去掉记录或判断都有测试失败。第 4 条被 59f6046 取代，自救排在树的最前面，赶路不还手组挡不住它，只剩下面说的让位例外。第 7 条的角色文档 59f6046 又改了一遍（流程图、表格第 0a 行）。

模拟里，自救和上浮移动确实在同一轮发出：水下气剩 18 秒、开着第二个动作，第 1 轮发 Divine Protection，同一轮第二遍由 `A_breath` 发上浮移动。关掉第二个动作，上浮晚一轮，大约 1 秒（守护每分钟跑 55-60 轮）。所以 Supervisor 要求的"必须在同一轮"，只在 `second_action` 开着时成立；`decide/config.json` 现在开着，README 1b 写了"发不了就下一轮"。大撤退里，上一轮的走路命令还在执行，第二遍没东西要发。

`hp_seen` 在第二遍里不会重复记录，因为第二遍用同一个决策时间和同一份数据。"被打"判断里"状态里的攻击者"这一支实际是空的：只在状态里出现、谁都没看到的攻击者不在 `c.mobs` 里，只能靠 2 秒内掉血才算被打。

我在导出的 59f6046 上做了 14 处单点改动，11 处有测试失败。大撤退里不让位的例外、2 秒掉血窗口的长度、那条空分支，改了都没有测试失败。第 1 条（被拒的施法）和第 2 条（赶路里让位）没有测试。

<details>
<summary>Issues (6)</summary>

1. **[中｜确认｜模拟｜阻塞] Owenheal 的保命技能被拒时，自救一直让位** — `decide/trees/paladin.py:528`（`self_save_now` 只看 `healer_saves`）、`:340-351`（`healer_saves`）、`:366-372`（`r_save`）、`decide/execute.py:303-318`（视线、射程、目标被拒不标不可用）。场景：骑士 15% 被打，Owenheal 10% 在 11 码外的柱子后面，Lay on Hands 和 Blessing of Protection 每轮都被拒为视线问题，8 轮里 Divine Protection 0 次；Owenheal 在 38 码外、Lay on Hands 被拒为射程，或者 Owenheal 20%、只有 Blessing of Protection 且被拒为视线，结果一样。改法：`r_save` 在 `r_self_save` 本轮会出手时，把 Divine Protection（不带目标）插在 Owenheal 的保命技能之后、Hammer of Justice 之前（对自己的 Lay on Hands 不进这条链）；或者在 Owenheal 近 4 秒有视线失败时（`S.los_fails(c, id, 4.0) > 0`）`self_save_now` 不让位，这个改法只管视线。加一个被拒为视线的两人同时濒危测试。
2. **[低｜确认｜模拟｜依赖配置] 赶路不还手里，自救让给一个不会执行的救治疗** — `paladin.py:528`、`:707`（`T_travel` 里没有救治疗）、`common/config.py:18`、`common/travel.py:180-190`。场景：`travel_hold_hp_pct` 设成 10，Owenheal 12% 被打，骑士 15% 被打，两人都在线上，赶路不解除，每轮都是 `T_travel/hold`，没人放保命技能。b7ccfda 第 4 条修过这种情况，59f6046 的单一规则又把它打开了。改法：`return S.retreat_on(c) or S.travel_hold(c) or not (...)`，加测试。
3. **[低｜确认] "被打"里状态攻击者那一支是空的** — `paladin.py:484-493`、`collector/record.py:203-213`。场景：一只怪只在骑士状态的攻击者里出现（谁的 look 都没看到它，`seen: false`，带自己的 `distance`），在 3 码外打骑士；它不在 `c.mobs` 里，不算被打，只能靠掉血。改法：直接看攻击者自己的距离，`any(a.get("distance") is not None and a["distance"] <= HIT_YD for a in me.get("attackers") or [])`；或者删掉这一支，改掉 docstring。加一个"只在状态里、血没掉"的测试。
4. **[低｜确认｜变异] 大撤退里不让位这个例外没有测试** — `paladin.py:528`（`S.retreat_on(c) or`）。删掉它，539 个测试照样通过；那样的话，大撤退中 Owenheal 一需要保命技能，骑士就让给一个 `R_retreat` 不会跑的救治疗。现在的代码是对的（模拟：撤退中骑士 14%、Owenheal 10%，第 1 轮放 Divine Protection）。改法：`test_retreat` 里加这个场景。
5. **[很低｜确认｜变异] 2 秒掉血窗口的长度没测到** — `paladin.py:99`（`HP_FALL_S`）、`decide/tests/test_paladin.py:934`。把 `HP_FALL_S` 改成 1.0，测试照样通过，因为测试里的掉血就在 1 秒前。改法：掉血在 1.5 秒前算被打，2.5 秒前不算。
6. **[很低｜确认] 文档还写着 `A_breath` 是五棵树的第一个节点** — `decide/README.md:48`、`:447`，`decide/trees/breath.py:11`、`:217`，`决策树/README.md:40`（还写着上浮"期间不做别的"）。改法：注明骑士的 `self_save` 排在它前面，气剩 10 秒以内时除外。

</details>

<details>
<summary>Details</summary>

## 两人同时濒危：让位条件和被拒的施法

`self_save_now`（`paladin.py:521-528`）不在大撤退时，只要 `rescue` 有目标、`healer_saves(c)` 不为空，就不出手。`healer_saves`（`:340-351`）看血量线、距离和 `top()`（学会了、执行器没标不可用），距离超了的技能不算，所以第 1 行第 1 轮就自救。模拟里骑士 15%，被 1 码内的 M 打；Owenheal 被 W 打：

```
Owenheal                                   r1                          之后
20%，35 码（BoP 超出 30 码）                DP（自己）                  —
10%，35 码（LoH 在 40 码内）                LoH -> 2137                 r2 attack W，r3 DP
10%，11 码，LoH / BoP 都被拒：视线           LoH、BoP 被拒，什么都没放    r2-r8 一样，DP 0 次
10%，38 码，LoH 被拒：射程                   LoH 被拒                    r2-r6 一样，DP 0 次
20%，11 码，BoP 被拒：视线                   BoP 被拒                    r2-r6 一样，DP 0 次
```

后三行的原因在执行器：`execute.py:303-318` 只对冷却、蓝不够和"其他"标不可用，视线、射程、朝向、目标无效都不标。`top(LOH)` 下一轮还是可用，`healer_saves` 还是不为空，自救继续让位，`save_healer` 再发一次被拒的施法。这种状态一直持续到 Owenheal 死掉、被加到 25%（只有 Lay on Hands 时是 15%）以上、回到视线里，或者怪离开他。骑士这时在 20% 以下挨打；09:18 那次，从 20% 到死大约 4.5 秒。治疗被打时按用户规则往坦克那边跑，绕柱子、过门框时断视线是常事；应急治疗专门有 `EMERGENCY_LOS_FAILS`，就是因为线上出现过对墙施法。

`r_save` 每轮重试一个被视线挡住的 Lay on Hands、不往下去打 W，这是 5fab511 就有的行为，不在这次范围里。这次新加的是自救和它绑在了一起。

改法有两种。第一种：`r_save` 里，当 `r_self_save` 本轮会出手（濒危、被打或在撤退、没有 Forbearance）时，把 `(top(c, DIVINE_PROTECTION), None)` 插在 Owenheal 的保命技能后面、`stun_opts` 前面。Owenheal 的技能被受理时，骑士自己什么都不花；被拒时，执行器在同一轮退到 Divine Protection，它不带目标，不会因为视线或射程被拒。对自己的 Lay on Hands 不放进这条链，它留给 Owenheal。第二种改动更小：`self_save_now` 在 Owenheal 近 4 秒有视线失败时不让位（`S.los_fails(c, h["id"], 4.0) > 0`，视线失败已经记在 `memory["los"]`，`shared.py:837`）。它晚一轮，也管不了射程被拒，射程失败没有记录。不管选哪种，都加上表里第 3 行的测试。

## 赶路不还手里的让位

`T_travel` 组只有 `stop_attack`、`casting`、`buffs`、`hold`（`paladin.py:707`），救治疗不跑。59f6046 的单一规则在大撤退以外都会让位，`T_travel` 也算在内。模块 2 在"被打的人低于 `travel_hold_hp_pct`"时解除赶路（`common/travel.py:180-190`），默认 50%，两人一濒危就解除了。可这个配置允许 0 到 100（`common/config.py:18`）。设成 10 时，Owenheal 12%、骑士 15%，两人都被打，赶路不解除；模拟（强制赶路状态）4 轮都是 `T_travel/hold`，Divine Protection 0 次。b7ccfda 第 4 条修的就是这个配置下的缺口，现在只剩"Owenheal 也需要保命技能"这一种情况。改法：`self_save_now` 在 `S.travel_hold(c)` 时和大撤退一样不让位。

## 第二个动作：上浮和走路

`runner.py:253` 在第一个动作被受理后，用同一份数据和同一个决策时间再跑一遍树；`pairing.allowed` 放行"没有读条的施法 + 移动"。Divine Protection 在 `paladin.cast_time` 里是 0（`CAST_S` 和技能文件都没有它的读条），所以这一对是允许的。开着第二个动作（模拟里打开 `second_action`）时：

```
水下气剩 18 秒，开：  r1 self_save DP + 第二遍 A_breath move_to（同一轮）
水下气剩 18 秒，关：  r1 self_save DP；r2 A_breath move_to
大撤退，开或关：      r1 self_save DP（第二遍：没东西要发）；r2 R_retreat/walk 重发
```

大撤退那一行，第二遍不发是因为 `go()` 每 3 秒才重发同一段路（`MOVE_RESEND_S`），上一轮的移动命令还在执行；如果这一轮正好要走新的一段，第二遍会发。关掉第二个动作时，每次自救让移动晚一轮；Divine Protection 之后有 60 秒的 `forbearance_until`，Lay on Hands 之后有一小时冷却，所以每次濒危最多晚一轮。两次自救都被拒时（比如被眩晕），没有第二遍（`runner.py:320`，`first_failed`），移动等下一轮；被拒的两个技能标为不可用 2 秒，所以不会每轮重复。

## "被打"、20% 线和 hp_seen

第二遍的 `c.now` 和第一遍相同（`runner.py:325`），`track_hp`（`paladin.py:476-481`）先删掉同一时间的记录再记，一轮只留一条（模拟：有第二个动作的一轮后 `hp_seen` 只有 `[[1000.0, 15]]`）；第二遍不发动作时内存还原（`runner.py:331-333`）。两遍血量相同，`hp_falling` 的答案一样；就算不去重，相同的血量也不会被当成掉血。守护每分钟 55-60 轮（`logs/decide_Owenlight.jsonl` 09:15-09:19 的 summary），2 秒窗口里通常有 1-2 条更早的记录。

`being_hit`（`:484-493`）只遍历 `c.mobs`。`c.mobs` 是几个 look 合并出来的怪（`decide/context.py:151`）。`collector/record.py:203-213` 只在一只怪的 look 目标是骑士时，才把看得到的怪算进攻击者；状态里的攻击者，只有谁都没看到的才加进去（`seen: false`，带 `distance` 和 `pos`），而这些怪不在 `c.mobs` 里。所以 `str(x.get("id")) in ids` 这一支，能匹配的怪 look 目标本来就是骑士，状态里那些看不到的攻击者永远匹配不到。看不到的近战怪在打骑士，但血暂时没掉（比如治疗刚好加满），就不算被打。改法是直接看 `me["attackers"]` 每一项自己的 `distance`。

## 测试和文档

我在导出的 59f6046 上每次改 `paladin.py` 一处，跑 `test_paladin`、`test_retreat`、`test_breath`。去掉救治疗让位、去掉 `breath_urgent`、`HIT_YD` 改成 100 或 5、关掉 `hp_falling`、线只看现在的血、去掉 `forbearance_until` 的判断或记录、把 `self_save` 放到 `A_breath` 后面、公共冷却里改成 HOLD，都有测试失败。没被抓住的是：去掉大撤退例外（`S.retreat_on(c) or`）、`HP_FALL_S` 改成 1.0、去掉状态攻击者那一支（它本来就是空的），以及上面说的去重。

`decide/README.md:48`、`:447`，`decide/trees/breath.py:11`、`:217`，`决策树/README.md:40` 还写着 `A_breath` 是五棵树的第一个节点，第 40 行还写着上浮"期间不做别的"。

审查开始时，工作区里有还没提交的改动（后来提交成 59f6046），在工作区里跑有 6 个测试失败。上面的结果都是在 `%TEMP%` 下用 `git archive` 导出的 b7ccfda（536 个测试通过）和 59f6046（539 个通过）上跑的；check.js 用了工作区 `logs/` 的副本。

</details>

<details>
<summary>文件</summary>

- `decide/trees/paladin.py` — b7ccfda：`FORBEARANCE_S`、`learn` 记 `forbearance_until`，`SELF_SAVE_FIRST` 让位，`T_travel` 里加 `SELF_SAVE`。59f6046：`breath_urgent`、`hp_falling`、`track_hp`、`being_hit`、`in_danger`、`self_save_now`，`SELF_SAVE` 成为树的第一个节点，去掉大撤退、赶路、救治疗前的三处放置。
- `decide/tests/test_paladin.py` — 两人同时濒危、Divine Protection 后 60 秒、树的顺序、10 码 / 掉血、3 秒线、水下 18 / 8 秒；应急治疗对自己的测试把掉血放到 3 秒前。
- `decide/tests/test_retreat.py` — 节点名改成 `Owenlight/self_save`，"撤退中没有攻击者"清空 `hp_seen`。
- `decide/tests/test_breath.py` — 允许骑士的 `self_save` 排在 `A_breath` 前面。
- `decide/README.md` — 骑士 1b。
- `决策树/Owenlight-圣骑士-决策树.md` — 流程图、表格第 0a 行、"保命做了"那一行。
- `heal-guard-app/test/check.js` — 节点路径。
- `reviews/review-paladin-self-save-20261208.md` — 上一轮审查。

完整改动：`git diff 5fab511..59f6046`。

</details>

**Verdict**: NEEDS_CHANGES
