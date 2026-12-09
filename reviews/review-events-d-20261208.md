# D：守护在自己的施法被受理后读 events，撤回事后失败的施法等待

这次改动让每个守护在自己的施法回 "OK queued" 之后读本角色的 `events`：下一轮读一次，读条 ≥ 1.5 秒的在读条后半段再读一次。读到 "cast failed: <技能> (<原因>)" 并且技能名和在等结果的那次施法相同，就在执行器里撤回受理时设的标记（`cast_ok_t` 兜底、技能自身冷却、`cast_at`），并在五棵树的 prepare 里把 `gcd_until` / `busy_until` 退回这次施法之前的值，服务器报过剩余毫秒的等待保留（`gcd_kept`）。AURA_BOUNCED 同样撤回等待，树里"他身上有了"的记账不动。读取次数的上限（1 / 2 / 0）和撤回范围符合要求，`decide` 905 个测试通过。

Watch for：守护刚启动时（以及暂停结束后）第一次读到的旧行和别人留下的行会被算成新施法的失败，能让治疗打断自己正在读的 Heal（中，确认，已复现）；读失败不退避，1 秒超时还会丢掉 MCP 会话，后端变慢时每个施法轮多 1 秒阻塞和 3 个请求（中，确认，已复现）；失败的 Polymorph 留下约 21.5 秒的羊标记，其他守护都不处理这只怪（中，确认；旧问题，D 第一次让它能修，建议随 D 修）。

**Verdict**: NEEDS_CHANGES

## High-level view

读只发生在门放行的轮、决策树之前，每轮至多一次，第二个动作和出错都不会多读。上限因此是每个被受理的瞬发 1 次、读条 ≥ 1.5 秒的 2 次；被拒绝、演练、门停下的轮、没有施法都是 0 次。每分钟汇总的 `events.calls` 含失败的调用，按角色把一天的汇总行加起来就是一天多出的调用数。代价是施法后那一轮的决策晚一次调用，平时约 100 毫秒，超时时 1 秒。

归属只看技能名。`ambiguous` 规则防住了守护自己这次运行里的同名施法，自己打断自己的读条不会循环。它不认识这次运行之外的行：启动时 `read_t` 为 None、`casts` 为空，暂停期间别人放的施法也不在 `casts` 里，这时读到的同名失败行会被当成新施法的。

读失败只记日志，下一次施法照读。events 超时 1 秒（动作 2.5 秒），超时按掉线处理、丢掉会话，同一轮的施法要重新握手；后端慢到 1-2.5 秒时 events 每次超时，正好在后端吃紧时加压。

撤回两边都只动"这次受理写的、之后没被改过的"值，而被认出的总是最新受理的施法、读又在这一轮任何新施法之前，所以只有错误归属才会撤掉更新的等待。被打断（interrupted）的施法是例外：读条开始过，撤回时却按"公共冷却没开始"处理。

AURA_BOUNCED 没有找到循环：有自身冷却的 buff 在光环还在时会先被服务器以冷却拒掉，到不了弹回；其余会弹回的 buff 都有计时或 miss 退避挡住立即重放。

非弹回失败后树的记账照旧，D 之前也一样错。Polymorph 的羊标记影响所有守护，应该随 D 修；Divine Protection 失败后的 60 秒 Forbearance 窗口概率小，但发生时骑士在 20% 血以下没有自保，两三行能改，建议一起修；HoJ 眩晕标记和盗贼连击点只影响几秒或输出，可以以后修。读条结束那一刻才出现的失败不在任何一次读的窗口里，只会作为下一次读的 not_pending / ambiguous 行进日志。

<details>
<summary>Issues (8)</summary>

1. **启动 / 暂停后的旧行被认成新施法的失败**（中，确认）：`castwatch.py:168-176`、`194-198`。启动后和 `paused_legacy` 等观察结束时先空读一次清队列；或者 `since is None` 时同名行一律判 ambiguous，并在观察结束时把 `read_t` 置回 None。README 补"守护运行时别人不要用这个角色施法"。
2. **读失败不退避，超时丢会话**（中，确认）：`castwatch.py:155-167`、`execute.py:216-237`。读失败后暂停读（30 秒起，连续失败加倍到 5 分钟，单独计数）；考虑 events 超时不丢会话。
3. **失败的 Polymorph 留下羊标记**（中，确认，旧问题）：`mage.py:763-766`。随 D 修：失败且不是 bounced 时，在法师 prepare 里走 `learn` 已有的"被拒的新羊 / 续羊"分支撤标记。
4. **interrupted 也退回公共冷却和执行器兜底**（低，很可能）：`shared.py:1210-1214`、`execute.py:650-653`。interrupted 只退回 `busy_until`，或者先实测"读条开始后马上被打断再施法"的回复。
5. **Divine Protection 失败后 60 秒没有自保**（低，确认）：`paladin.py:299-300`。失败且不是 bounced 时撤回 `forbearance_until`，建议和第 3 条一起改。
6. **HoJ 失败后的眩晕标记**（低，确认）：`paladin.py:294-296`。以后在 prepare 里删掉 `marks.stun[tid]`。
7. **盗贼建点技能失败后多算连击点**（低，确认）：`rogue.py:333-340`。以后给失败的建点技能减回 1。
8. **缺的测试**（低，确认）：`test_castwatch.py`。补启动 / 暂停后的旧行、读超时后的会话和退避、头一秒被打断的守护级测试；把依赖"启动后第一次读即可匹配"的 8 个测试改成先空读。

</details>

<details><summary>Details</summary>

### 读取时机和调用量

```
一轮:  门放行 ─► load_spellbook ─► [castwatch.check: 到期就读 events 一次] ─► 决策树 prepare: learn → undo_failed_cast
                                         │ 认出失败                                   │
                                         └─► Executor.cancel_cast                     ▼
                                                                         第一个动作 ─► note_cast ─► 第二个动作 ─► note_cast
                                                                                     (受理的施法成为 pending)
Heal 2.5 s:  t 受理 ── 下一轮 第一次读 ── [t+1.25, t+2.5) 里第一个轮 中途读 ── t+2.5 之后不再读
```

`runner.py:257-263` 每轮只调一次 `watch.check`；`castwatch.py:130-146` 的 `due()` 让每次施法最多读两次，第一次晚于 5 秒就作废（计入 `expired`）；`castwatch.py:155-157` 先计数再调用，失败不重试。同一轮两个动作都是受理的施法时只有后一个成为 pending（`pairing.py` 本来也不允许两个施法同轮），"每轮至多一次"是结构上保证的。`take_stats` 只在写汇总时取走，汇总因为没有新一轮而跳过时计数累积到下一条，`seconds` 给出实际跨度，加总不丢。按这个上限，坦克和盗贼战斗中几乎每轮都有瞬发，每个角色每分钟最多约 60 次读。

### 启动和暂停之后的第一次读把旧行算到新施法上

**[中，确认] 旧行 / 别人的行被认成这次施法的失败** · `decide/castwatch.py:168-176`、`194-198`；`decide/runner.py:193-200`、`247-249`

`_other_cast` 只拿 `self.casts` 里自己这次运行放过的施法判断歧义。守护启动时 `read_t` 为 None、`casts` 为空，第一次读回来的是"上次有人调用 events 以来"的全部行（最多 30 行）：上一个守护进程最后一次读之后才到的失败行，守护停着时 agent 或旧 teamfight 脚本放的施法留下的行。第一次部署时，队列里很可能还留着 Southshore 实测之后没人读过的 Renew 弹回和 Heal 被打断。暂停也一样：`paused_legacy` 期间旧脚本放的 Heal 失败了，守护恢复后第一个 Heal 的第一次读会把它当成自己的，因为 `forget` 只清 `pending`，观察结束时 `read_t` 和 `casts` 都不重置。守护运行时有人用同一角色手动施法，结果相同。

在仓库外的副本里用治疗的模拟器复现了启动这一种（`Sim` 来自 `decide/tests/test_healer.py`）：

```python
s = Sim(); s.guard.cast_time = CAST_TIME["Owenheal"]; fight(s, tank_hp=50)
s.game.lines = ["cast failed: Heal (interrupted)"]   # 守护启动前就在队列里
s.round()   # Heal 受理，服务器上读条到 +2.5 s
s.round()   # 第一次读：认成这次 Heal 的失败
# -> cast_failed Heal, read first, cancelled [gcd_backstop, gcd, cast_bar]；同一轮 C4_heal 又发了 Heal
```

真实服务器上，这个 1 秒后发出的 Heal 会打断正在读的 Heal，正是 `ambiguous` 规则要防的情况。它只发生一次：被打断那一条会落进新 Heal 的第一次读，被判为 ambiguous。代价是每次启动或恢复可能丢一个读条，汇总的 `matched` 多一条假的失败。旧的 Renew 弹回行配上新的 Renew，会让下一次施法撞上服务器的 GCD，被 hold B 接住。旧的 Desperate Prayer 失败行配上一次真正生效的 Desperate Prayer，会撤回 10 分钟的冷却标记和 `cast_at`，之后治疗每次想放它都会被服务器以冷却拒绝，执行器按"别人放的"每次锁 15 秒，直到真正的冷却结束。

修法（二选一）：一是启动后、以及 `paused_legacy`（或任何比 `FIRST_READ_WITHIN_S` 长的观察）结束时先读一次 events 清空队列，不匹配，计入 `calls`，每次启动 / 恢复多 1 次调用；二是不多调用，`since is None` 时把所有同名行判为 ambiguous，并在上述观察结束时把 `read_t` 置回 None，代价是启动或恢复后第一次施法的失败用不上（等待照旧，和 D 之前一样）。我在副本里试了第二种，现有 8 个测试失败，它们都依赖"启动后第一次读就能认出失败"，要先在测试里放一次施法或一次空读。README 也应补一句：守护运行时别人不要用这个角色施法。

### 读失败：不退避，1 秒超时还丢会话

**[中，确认] 后端变慢时每个施法轮多 1 秒阻塞和一次重新握手** · `decide/castwatch.py:155-167`；`decide/execute.py:126`、`216-237`、`627-639`

`read_events` 用 1 秒超时调用 `_call`。超时属于传输错误，`_call` 会 `mcp.discard` 当前会话（后台 DELETE）并把 `client` 置空，这一轮随后发施法时要新建 `mcp.Client`，构造时发 `initialize` 和 `notifications/initialized`。`check()` 失败后只计数并限频记日志，下一个受理的施法照读。副本里复现（`FakeGame.drop` 让每次 events 失败）：连续 5 次，每次读失败之后那一轮的施法都新开了会话，`take_stats()` 为 `{"calls": 5, "errors": 5}`。

动作的超时是 2.5 秒，后端在 1-2.5 秒之间时动作还能成功，events 却每次超时。每个施法轮因此多 1 秒阻塞，请求从 1 个变成 4 个（events、DELETE、initialize、initialized），后端越慢加得越多，和 msg_061f33073075 的初衷相反。等待照旧这一点是安全的。

修法：读失败（至少传输失败）后暂停读一段时间，例如 30 秒、连续失败加倍到 5 分钟，暂停期间不读、单独计数（`paused`）；events 超时可以考虑不丢会话（HTTP 会话没坏，只是这次回复晚了），保留现在的做法就至少要有退避。测试：连续读失败后读停下；如果选择保留会话，一次读超时后同一轮的施法不新开会话。

### 撤回的范围：执行器、决策树和 GCD hold B

执行器的 `cancel_cast`（`execute.py:641-667`）把 `cast_ok_t`、`unavailable[技能]`、`cast_at[技能]` 退回受理前，前提是它们还等于受理时写的值；树的 `undo_failed_cast`（`shared.py:1195-1224`）要求 `cast_wait.t` 等于失败施法的时间，`gcd_until` 退回 `max(gcd_before, gcd_kept)`。拒绝报的剩余毫秒和传输失败的等待都进 `gcd_kept`（`shared.py:1153-1161`），执行器的 `gcd_hold_until` 不碰，hold B 不会被撤。拒绝和受理不会出现在同一个动作里（GCD 拒绝就 `break`），所以 `gcd_before` 里已带着更早的 hold。受理时清掉的 `gcd_seen` 不恢复，只让下一次 `gcd_stuck` 判断晚一次，偏保守。第二个动作两边用同一个 `t2`，第二遍的 Context 不带 `cast_failed`，不会撤两次；第一个是施法、第二个是走路时 `cast_wait` 仍是那次施法。传输失败的施法不成为 pending，只参与歧义判断，它写的 `cast_ok_t` 和 `last_accept` 不同，兜底不会被撤。演练不读也不记 pending。

**[低，很可能] 被打断的施法也退回了公共冷却和执行器兜底** · `decide/trees/shared.py:1210-1214`；`decide/execute.py:650-653`、`401-402`

AURA_BOUNCED 在施法开始前就失败（实测没扣蓝），退回 GCD 没问题。interrupted 不同：读条已经开始，服务器的公共冷却通常在开始时就跑了，被打断后是否重置没有测过。被怪打断或被自己的走路打断发生在头一秒、第一次读就认出来时，树会马上再施法，服务器回 "global cooldown (N ms left)"，hold B 接住，多一次被拒的调用。如果服务器回的是旧文本 "not ready"，而下一招有自身冷却（HoJ、Kick、Taunt），撤回后的 `cast_ok_t` 已超过 `GCD_S`，这次拒绝会被当成技能自身冷却锁 2-15 秒，即基础设施审查第 3 条修过的问题。修法：kind 为 interrupted 时只退回 `busy_until`，保留 `gcd_until` 和 `cast_ok_t`；或者先在 Southshore 实测"读条开始 0.5 秒内被打断后马上施法"的回复。

### AURA_BOUNCED：按已上身处理，没有循环

弹回时执行器的自身冷却标记也被撤回，要看会不会每轮放一次、弹一次。弹回要求服务器上这个技能没在冷却。Evasion 这类有自身冷却的 buff，只要光环还在，冷却就还在跑，第二次会在前置检查里被 "not ready" 拒掉，执行器随后按冷却锁住它，到不了弹回；盗贼的 `c1_survive` 按 `my_auras` 判断 Evasion，同样被前置检查挡住。其余会弹回的都有记账挡住立即重放：Renew 和盾的计时、`self_buff_check`（miss 后 30 秒起加倍退避）、`party_buff_verify`、骑士的 `buff_pending` / `buff_wait`、坦克 Demoralizing Shout 的 30 秒。弹回循环需要"无自身冷却、没有记账、按名字核对对不上更强的那个光环"同时成立，五棵树里没有这样的技能。

### 非弹回失败后树里的记账（实现者的开放问题）

这些记账在 D 之前同样是错的，只是守护不知道。现在 `ctx.cast_failed` 在 prepare 里可用，修起来都很小，下面按风险排序。

**[中，确认；旧问题，建议随 D 修] 失败的 Polymorph 留下约 21.5 秒的羊标记** · `decide/trees/mage.py:763-766`（learn 写标记）、`236-238`、`1073`；`decide/trees/healer.py:26`、`50`；`decide/trees/paladin.py:355-358`；`decide/trees/tank.py:233-236`

Polymorph 被受理后，`learn` 把 `sheep[tid] = t + 读条 + sheep_secs`（默认 20 秒）发布到 data/marks。读条中被怪的打断技或眩晕打断、或开始时就失败，D 会在下一轮撤回法师的等待，但标记留着。之后约 21.5 秒里，治疗的 C3 和 Fade 不把这只怪算作攻击者，骑士救治疗时选怪跳过它（`asleep`），坦克要到标记最后 2 秒才会锁它，法师自己因为 `own_sheep` 里有它（MAX_SHEEP = 1）不会再羊别的，也要到最后 3 秒才"续羊"。`sheep_update` 只在怪掉血、读条或以 ≥ 4 码/秒移动时撤标记，一只已经贴身打治疗的近战怪三样都不满足，会在治疗身上打 20 秒没人管。

修法：`learn_common` 在 `cast_wait` 里记下目标 id，`undo_failed_cast` 把它放进 flags；法师 prepare 里，失败的是 Polymorph 且 kind 不是 bounced 时，走 `learn` 里已有的分支（`mage.py:772-781`：被拒的续羊退回 `held_until`，被拒的新羊删标记和 `sheep_info`），再 `publish_sheep`。测试：Polymorph 受理后 events 给 "cast failed: Polymorph (interrupted)"，下一轮 marks 里没有这只怪，法师可以再羊。读条结束时才出现的失败（读完时出了视线）不在 D 的读取窗口里，这个修法只覆盖读条中的失败。

**[低，确认；建议一起修] Divine Protection 失败后 60 秒没有自保** · `decide/trees/paladin.py:299-300`、`564-565`

受理就写 `forbearance_until = t + 60`，`self_save_opts` 在这 60 秒里既不放 Divine Protection，也不放对自己的 Lay on Hands。自保只在 20% 血以下、正挨打时触发；这时 Divine Protection 若在服务器端失败（例如此刻被眩晕而前置检查没拦），骑士在最危险的时候 60 秒没有任何自保。D 已经撤回了执行器 5 分钟的冷却标记，只差树里这一项。修法：失败的是 Divine Protection 且不是 bounced 时，把 `forbearance_until` 退回施法前的值（只在它仍等于 `t + FORBEARANCE_S` 时）。概率小，但只有两三行，建议和 Polymorph 一起改。

**[低，确认；以后] HoJ 失败后的眩晕标记** · `decide/trees/paladin.py:294-296`、`262-276`

标记持续眩晕时长减 0.5 秒（1.12 的 HoJ 3-6 秒），怪读条或移动 3 码就撤，其他守护最多几秒把它当成被控。以后在 prepare 里按 `cast_failed` 删掉 `marks.stun[tid]`。

**[低，确认；以后] 盗贼建点技能失败后多算一点** · `decide/trees/rogue.py:333-340`

Backstab / Sinister Strike 受理就 `cp += 1`，失败（例如不在背后）后计数偏高，终结技提前，伤害或 SnD 时长偏短，只损失输出。以后在 prepare 里给失败的建点技能减回 1。SnD 被弹回时 `self_buff_check` 判为 landed，`cp` 已在受理时清零，而服务器没有消耗连击点，计数偏低，同样只影响输出。README 提到的"超出射程的 Renew 仍算 15 秒"和盾计时也属于这一类：目标少一个 HoT 或盾，直接治疗规则会补上，可以以后再定。

### 测试

`python -m unittest discover -s decide/tests -t .`：905 个，OK。`test_castwatch.py` 钉住了 1 / 2 / 0 次读、门停下和死亡后不读、第二个动作的施法被盯、执行器只撤自己写的值、hold B 保留、五棵树 prepare 都调用撤回、汇总计数。仓库外副本里补做的 4 个变异中，`cancel_cast` 无条件恢复 `cast_ok_t` 被抓到；去掉 `undo_failed_cast` 里 `busy_until == w["busy"]` 的比较、`casts` 永不修剪这两个没被抓到，都是等价变异（`busy_until` 只有 `learn_common` 写，新的写入同时替换 `cast_wait`；修剪条件和 `> since` 的歧义条件一致）。`node heal-guard-app/test/check.js` 361 通过、3 失败，失败的 3 项都是"真实日志行 0 条"，这个工作树里没有 logs。

**[低，确认] 缺的测试** · `decide/tests/test_castwatch.py`

没有测到：启动时队列里已有同名失败行；`paused_legacy` 期间别人放的同名施法失败、恢复后的第一次读；读超时之后同一轮的施法是否新开会话、连续读失败后是否退避；读条开始后头一秒被打断、马上再施法时的回复处理。修第 1、2 条时各补一个守护级测试，并把依赖"启动后第一次读即可匹配"的 8 个测试改成先空读一次。

</details>

<details><summary>文件</summary>

- `decide/castwatch.py`（新）：什么时候读、解析 "cast failed" 行、按技能名归属、ambiguous / repeat / not_pending、计数。
- `decide/execute.py`：`last_accept`、`read_events`（1 秒超时）、`cancel_cast`。
- `decide/runner.py`：决策树前读一次、`note_cast`（第一、第二个动作）、`forget` 清 pending、`cast_failed` 日志行、汇总里的 `events`。
- `decide/context.py`：`ctx.cast_failed`。
- `decide/trees/shared.py`：`learn_common` 记 `cast_wait` 和 `gcd_kept`；`undo_failed_cast`。
- `decide/trees/{healer,mage,paladin,rogue,tank}.py`：prepare 里 learn 之后调用 `undo_failed_cast`。
- `decide/README.md`：新的"施法受理后又失败"一段和单读者规则。
- `decide/tests/test_castwatch.py`（新，34 个）、`decide/tests/party.py`、`decide/tests/test_decide.py`：假游戏回答 events，`acts()` / `sent` 不含读。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`cast_failed` / `read_error` 行和汇总里的 events 部分。

完整 diff：`git diff 5ca1069 ef43e2e`。

</details>

Verdict: NEEDS_CHANGES
