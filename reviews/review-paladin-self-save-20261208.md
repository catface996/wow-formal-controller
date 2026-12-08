# 骑士自救：Divine Protection，回退对自己 Lay on Hands（b843aa0）

起因是 09:17 的大撤退：Owenlight 沿自己的来路从 79% 一路掉到 12%，09:18:24 死了，守护一直只在走路。Supervisor 替用户定了做法：撤退中或者被打时，骑士血量低于 20%，先放 Divine Protection，没有或在冷却就对自己放 Lay on Hands，有 Forbearance 时都不放。b843aa0 加了规则 `self_save`（`paladin.r_self_save`，`SELF_SAVE_HP = 20`），一个施法动作：Divine Protection 不带目标，Lay on Hands 作回退、带自己的 id，只放学会了且可用的。在大撤退组里它排在 `walk` 前面，在主树里排在 `rescue` 前面，公共冷却里让给下面的规则（`hold=False`）。撤退路线和触发条件没改。534 个测试和 check.js 都通过。

**Watch for：** 骑士和 Owenheal 同时在保命线下时，`self_save` 抢在救治疗前面，和"救治疗是骑士自己规则里最高优先"冲突。Divine Protection 在冷却时，唯一一个 Lay on Hands 给了骑士自己，Owenheal 只剩 Blessing of Protection；Divine Protection 可用时，Owenheal 的 Lay on Hands 比改动前晚 2 轮（确认，模拟）。另外两处会挡住或白费这条规则：上浮换气期间 `A_breath` 每轮 HOLD，自救一直放不出去（确认，模拟）；放完 Divine Protection 后，挡住 Lay on Hands 的只有新读到的 Forbearance，守护自己不记，模拟里 2 秒后就对自己放了 Lay on Hands（确认，模拟；线上要等状态读数滞后才会触发）。

**Verdict**: NEEDS_CHANGES

## High-level view

在 1.12 里这两个技能确实能救命。技能书里的 Divine Protection 是 Rank 2（5573，冷却 300 秒，35 蓝）。按 1.12 的说明，它让骑士 8 秒内免疫所有伤害和法术，期间能走路、施法，之后 60 秒带 Forbearance；50% 减伤是 3.0 以后的版本。套到 09:18 的记录上：09:18:19.43 血 21%，22.11 血 12%，24.44 死，守护那几轮隔 2 秒，规则最多有 19.93 和 22.10 两轮能出手。在 12% 放出去，无敌能撑到 09:18:30 前后；之后还有没有怪追它，记录里看不出来。

排在救治疗前面，在只有骑士快死的时候站得住：Divine Protection 不占救治疗要用的技能，只占一次公共冷却。角色文档里没确认的 v2 草案也写着"保命 > 救治疗"（第 185 行），不过那里的保命只有 Divine Protection。Owenheal 自己也低于 15% 或 25% 时就不同了：改动前第 1 轮就给他 Lay on Hands，现在 Divine Protection 可用时晚 2 轮才给，在冷却时 Lay on Hands 给了骑士自己。这次的决定没有改用户的那条规则，这种情况应该先让 `save_healer` 出手。

大撤退里，施法不会打断走路。施法不改 `memory["move"]`，下一轮 `go()` 照常按 3 秒重发，或者马上发新的一段。线上 `decide/config.json` 给骑士开了第二个动作，"瞬发之后接移动"是允许的组合，这一轮该发的移动同一轮就发出去；测试里第二个动作关着，才会晚一轮。治疗 09:17:43 的记录可以作证：发了移动之后紧接着放 Desperate Prayer，3 秒走完了 15.7 码。

放完 Divine Protection 后，按决定 60 秒内不放 Lay on Hands。这是 Supervisor 加的限制，1.12 本身不拦：Lay on Hands 不看 Forbearance，只会抽干骑士的蓝。结果是 8 秒无敌之后，后面 52 秒什么都不放。代码判断 Forbearance 只看状态里的 aura，不记自己刚放过 Divine Protection；状态读数一滞后，就会在无敌期间放掉 Lay on Hands。

规则覆盖的范围有三个缺口。上浮换气排在最前面，上浮期间每轮 HOLD，自救排不上，09:18 那次死亡里就有一段上浮。赶路不还手里没放自救，靠的是模块 2 在"被打的人低于 `travel_hold_hp_pct`"时当轮解除，默认 50% 没问题，但这个配置允许设到 0。"被打"用的是 `attackers`，凡是 look 目标是骑士的怪都算，不管多远。

11 处单点回退各有测试失败，测试是真的。没测到的是放完 Divine Protection 之后的几轮、两人同时濒危、上浮中濒危，以及开着第二个动作的情况。角色文档的"当前决策流程"只在 `R_retreat` 一行加了 `self_save`，主树的流程图和表格里都没有它。

<details>
<summary>Issues (7)</summary>

1. **[中｜确认｜模拟｜阻塞] 两人同时濒危时，自救抢在救治疗前面** — `paladin.py:651`（`SELF_SAVE` 排在 `rescue` 前）、`paladin.py:466`（自己的 Lay on Hands 回退）、`paladin.py:330-341`（`healer_saves`）。场景：Owenlight 15% 被打，Owenheal 10% 被 11 码外的怪打。Divine Protection 在冷却时，r1 Lay on Hands 给了 2135，Owenheal 到 r3 只拿到 Blessing of Protection；Divine Protection 可用时，Owenheal 的 Lay on Hands 从 r1 推到 r3。改法：`rescue` 有目标且 `healer_saves(c)` 不为空时，主树的 `self_save` 不出手，在 `save_healer` 后面再放一条 `self_save`（或者至少在 Owenheal 低于 `LOH_HP` 时去掉自己的 Lay on Hands 回退，由 Supervisor 选），再加一个两人同时濒危的测试。
2. **[中｜确认｜模拟] 上浮换气期间自救放不出去** — `paladin.py:641`（`breath.RULE` 排第一）、`breath.py:175`（两次重发之间 HOLD）。场景：15%、被打、气剩 18 秒，4 轮都是 `A_breath`；09:18:12-15 那次上浮时血在 29-21%。改法：把 `SELF_SAVE` 放到 `breath.RULE` 前面（瞬发不打断游泳，第二个动作同一轮发上浮），要 Supervisor 同意，因为"上浮优先"是用户规则；加第 3 级 + 15% 被打的测试。
3. **[低｜确认｜模拟] 放完 Divine Protection 后不记 Forbearance** — `paladin.py:464-466`，`learn` 在 `paladin.py:255-284`。场景：放完 Divine Protection 后状态读数没刷新，第 3 轮对自己放 Lay on Hands（633），这时还在 8 秒无敌里；`test_retreat.py:142` 跑 5 轮时 r3 就是这样，测试照样通过。改法：Divine Protection 被受理时记 `memory["forbearance_until"] = t + 60`，`r_self_save` 同样看它；测试断言之后几轮没有 633。
4. **[低｜确认] 赶路不还手的前提依赖配置** — `paladin.py:646`、`common/travel.py:180-213`、`common/config.py:18`。场景：`travel_hold_hp_pct` 设到 20 以下时，被打的骑士留在 `T_travel`，不自救。改法：`SELF_SAVE` 放进 `travel_group` 的最前面，或者在 `paladin.py:15` 和 README 1b 写明这个依赖。
5. **[很低｜很可能] "被打"包括远处盯着骑士的怪** — `paladin.py:462`、`collector/record.py:201-205`。场景：打完一场还剩 18%，30 码外一只怪转过来，Divine Protection 马上放出，8 秒里三四秒白费。改法（Supervisor 定）：要求攻击者在近战距离内或正在读条，或者 `hp_loss_per_s > 0`。
6. **[可选｜确认] 20% 只看当前血量** — `paladin.py:459-460`。场景：09:18 那次从 20% 到死约 4.5 秒，轮次隔 2 秒，只有两轮机会。改法（Supervisor 定）：用应急治疗的 `shared.dangers` 线（3 秒后低于 20% 也算，`shared.py:955-963`）。
7. **[低｜确认] 角色文档的主树流程没写 `self_save`** — `决策树/Owenlight-圣骑士-决策树.md` 第 38、45、86-87、173 行。改法：流程图和表格加上 `self_save`（主树在 `stop_chase` 和 `rescue` 之间，`R_retreat` 在 `walk` 前），删掉第 173 行的"没有保命"。

</details>

<details>
<summary>Details</summary>

## 骑士和 Owenheal 同时在保命线下

主树的顺序是 `stop_chase` → `self_save` → `rescue`（`paladin.py:650-653`）。`rescue` 组最后一条是 `hold`，所以改动前，救援期间骑士根本不会给自己放 Divine Protection；这次改动补上了这一点。代价出现在 Owenheal 自己也在 `healer_saves`（`paladin.py:330-341`）的线下时。模拟条件：Owenlight 15%、被 M 打；Owenheal 10%、被 11 码外的 W 打，两人都在 40 码内。

```
                     r1                      r2           r3
父提交 5fab511    LoH -> Owenheal          attack W     BoP -> Owenheal
b843aa0, DP 可用  DP（自己）               attack W     LoH -> Owenheal
b843aa0, DP 冷却  LoH -> Owenlight(2135)   attack W     BoP -> Owenheal
```

Divine Protection 可用时，Owenheal 的 Lay on Hands 晚 2 轮，因为树里的公共冷却是 1.5 秒，r2 还在冷却里。布甲治疗 10% 挨打，2 秒可能就没了。Divine Protection 在冷却时，`r_self_save` 的回退（`paladin.py:466`）用掉了冷却 60 分钟的 Lay on Hands，`save_healer` 只能放 Blessing of Protection。`test_before_the_rescue`（`test_paladin.py:881`）里 Owenheal 是满血，只覆盖了没有争议的那种情况。

建议的改法：`rescue` 有目标、`healer_saves(c)` 不为空时，主树那条 `self_save` 不出手，在 `rescue` 组里 `save_healer` 后面再放一条 `self_save`。这样 Owenheal 的保命技能先放，骑士的 Divine Protection 放在下一个空出来的轮次（Owenheal 再吃一个 Blessing of Protection 的话，还要再晚一次公共冷却）。如果 Supervisor 只想守住 Lay on Hands，改法更小：Owenheal 在 Lay on Hands 线下时，`self_save` 去掉 Lay on Hands 回退，Divine Protection 照旧先放。不管选哪种，都加一个两人同时濒危的测试，把选定的顺序固定下来。

## 放完 Divine Protection 之后的几轮

Divine Protection 被受理后，执行器把它标为 300 秒不可用（`execute.py:289-290`），`learn` 不记它（`paladin.py:255-284` 只记 Lay on Hands 的 `loh_t`）。下一次能出手是第 3 轮（树里的公共冷却过后），这时血还在 20% 以下，怪还在打，`top(DIVINE_PROTECTION)` 是 None，`top(LOH)` 可用。唯一挡住 Lay on Hands 的，是 `auras_of(c, SELF)` 里有没有 Forbearance（`paladin.py:464`）。

两个测试替身都不会在状态里加 Forbearance。`SelfSave.sim()` 跑 5 轮：r1 Divine Protection，r2 `assist/idle`，r3 `self_save` 对 2135 放 Lay on Hands（633）。`test_the_paladin_in_danger_saves_itself_and_walks_on`（`test_retreat.py:142`）的场景跑 5 轮也一样，r3 是 `R_retreat/self_save` 放 633；这个测试只断言第 1 轮是 Divine Protection、后面出现过 `walk`，所以照样通过。线上收集器每轮都读状态（`collector/config.json` 里 `status_s: 1`），r2 或 r3 的状态多半已经有 Forbearance。但只要状态读数失败或滞后一次（收集器在 09:17:21 那一分钟就有一次 `status_failed`），骑士就会在 8 秒无敌里放掉 Lay on Hands。这违反了决定里"有 Forbearance 时不放"，Owenheal 接下来一小时也没有 Lay on Hands 可用。骑士树别处防过这种情况：`verify_buffs` 要求状态的读取时间晚于施法 0.2 秒。

改法：`learn` 里 Divine Protection 被受理时记下 `memory["forbearance_until"] = t + 60`，`r_self_save` 把它和 aura 一样当成 Forbearance。测试：先放 Divine Protection，接着 2-3 轮不刷新状态，断言没发 633；`test_retreat.py:142` 也加上"后几轮没有 633"。

## 上浮换气挡住自救

`breath.RULE` 是树的第一个节点（`paladin.py:641`）。到第 3 级（气只剩 20 秒）后，它发一次上浮移动，两次重发之间每轮 HOLD（`breath.py:175`），一直到又能呼吸为止。模拟：Owenlight 15%、被打、气剩 18 秒，连续 4 轮都是 `A_breath`，没有 Divine Protection。09:18 的记录里，09:18:12.15 开始上浮，13.02 HOLD，15.22 才恢复呼吸，这 3 秒骑士的血在 29% 到 21% 之间；再晚几秒，就落在自救线下了。

按 `breath.py` 文档（第 26 行），只有读条会打断游泳，而 Divine Protection 和 Lay on Hands 都是瞬发。把 `SELF_SAVE` 放到 `breath.RULE` 前面，第二遍在公共冷却里跳过 `self_save`，同一轮把上浮移动发出去。"上浮优先"是五个守护共用的用户规则，改顺序前要 Supervisor 点头。测试：第 3 级、15%、被打，第 1 轮放 Divine Protection，上浮移动不晚于下一轮。

## 赶路不还手、"被打"的判定、20% 线

注释（`paladin.py:15`）和 README 1b 说赶路不还手里用不着自救，理由是模块 2 在被打的人低于 50% 时结束赶路。`common/travel.py:180-213` 确实在同一轮解除。但 50% 来自配置 `travel_hold_hp_pct`，`common/config.py:18` 允许 0 到 100；设到 20 以下时，被打的骑士会留在 `T_travel`（`paladin.py:646`），没有自救。`T_travel` 里本来就允许瞬发的 buff，把 `SELF_SAVE` 放在那一组最前面，就不用依赖这个配置。

"被打"读的是 `attacked` / `attackers`（`paladin.py:462`），`collector/record.py:201-205` 把所有 look 目标是这个人的怪都算进去，不看距离。不在撤退时，打完一场还剩 18% 的骑士，被 30 码外刚转过来的一只怪盯上，Divine Protection 立刻放出；8 秒里有三四秒怪还在路上，之后是 5 分钟冷却和 60 秒 Forbearance。可以改成要求有攻击者在近战距离内或正在读条，或者 `hp_loss_per_s > 0`。决定里只说"被打"，怎么算由 Supervisor 定。

20% 只看当前血量。09:18 那次从 20% 到死大约 4.5 秒，守护的轮次又隔 2 秒，只有两轮机会。骑士的应急治疗用的是 `shared.dangers` 的线：现在低于 20%，或按掉血速度 3 秒后低于 20%（`shared.py:955-963`）。用同一条线能早一轮左右出手。决定写的是"血量低于 20%"，改不改由 Supervisor 定。

## 测试和文档

我用一个临时脚本（没放进仓库）每次改 `paladin.py` 一处，跑 `SelfSave` 和两个新的撤退测试，11 处都有测试失败。只有"撤退组里放到 `walk` 后面"这一处，失败的只是节点名单（`test_tree_order`）：撤退测试那几轮 `walk` 多半返回 None，放前面放后面，动作一样。所有测试都把 `settings.of` 打成 `{}`，第二个动作关着，线上"同一轮施法加走路"的路径没有测试。

`决策树/Owenlight-圣骑士-决策树.md` 的第〇部分写着"现在的行为以这一节为准"，但这次只改了第 83 行的 `R_retreat`。流程图里 `RY`（第 38 行）没有 `self_save`，`D2 -- 否 --> RS`（第 45 行）中间少了 `self_save` 节点，表格第 5 行 `stop_chase`（第 86 行）和第 6 行 `rescue` 之间没有它，第 173 行还写着"没有保命（Divine Protection）"。

</details>

<details>
<summary>文件</summary>

- `decide/trees/paladin.py` — `r_self_save`、`SELF_SAVE`、`SELF_SAVE_HP`，放进 `R_retreat`（`before=`）和主树 `rescue` 前面，模块说明。
- `decide/tests/test_paladin.py` — `SelfSave` 8 个测试。
- `decide/tests/test_retreat.py` — 撤退中自救的 2 个测试。
- `decide/README.md` — 骑士第 1b 条。
- `决策树/Owenlight-圣骑士-决策树.md` — `R_retreat` 一行。
- `heal-guard-app/renderer/renderer.js` — 节点名"自救"，加入危险关键事件。
- `heal-guard-app/test/check.js` — 一个用例。

完整改动：`git show b843aa0`。

</details>

**Verdict**: NEEDS_CHANGES
