# 同一轮第二个动作：第一个动作被接受后再跑一次决策树

审查范围：`git diff 803e8e3 b454561`（一个提交）。

这次改动让守护在第一个动作被服务器接受后，用同一份数据再跑一次决策树：树先学到第一个动作（公共冷却、停止跟随、开始攻击），再由 `decide/pairing.py` 判断第二个动作能不能放进同一轮，能就发并给它一个更晚的 `t`，不能就把记忆深拷贝复原。单次决策仍然只出一个动作，五个角色在 `decide/config.json` 里都开了。记忆复原、学习顺序、日志行和控制台这套框架是对的，但在五棵树里实际走下来，有几种组合在游戏里会出问题，下面的四项里有三项用测试夹具复现了。

需要注意：坦克和盗贼把技能放进第二格后，下一轮的嘲讽、脚踢会撞上 1 秒的服务器公共冷却，嘲讽最多晚 2 秒（确认，模拟）；第二次决策用的是被第一次 `drop_dead` 改过的数据，刚死的怪在第二次里又算成活的，治疗会为一只死怪走去安全点（确认，模拟）；停止跟随后约 0.1 秒就开始 3 秒读条，服务器会不会断条没验证，断了以后树还要空等 3 秒（可能）；`walk_state` 一轮采样两次，卡住判断从两轮缩成一轮（确认，模拟）。

**Verdict**: NEEDS_CHANGES

结论：修完再上线。修好之前，可以先把 `decide/config.json` 里的 `second_action` 改回 false（设置每轮重读，不用重启）。

## 高层视图

第二个动作的判断分两层。树自己先学到第一个动作，所以公共冷却、`unfollow_first`、坦克的"先平 A 再嘲讽"这些规则在第二次决策里照常生效；`pairing.allowed` 再按动作类型挡掉不能同轮的组合（两个技能、读条后再动、移动后读条、两个移动类命令、喝药）。这两层都只看"这一轮"，不看"下一轮"。

坦克和盗贼的服务器公共冷却约 1 秒，正好一轮。第二格的技能比第一格晚约 0.1 秒发出，下一轮第一格的技能离它只有约 0.9 秒，要么被树自己的 0.8 秒公共冷却挡住，要么发出去被服务器拒绝。坦克攻击后第二格放破甲，正好挤掉下一轮的嘲讽；盗贼攻击后第二格放邪恶攻击，下一轮来了施法者，脚踢被拒。这和"tank 主抗拉仇恨、盗贼打断"的角色定位相反。

第二次决策复用了第一次的 `info`。`shared.drop_dead` 在第一次把死怪从 `info` 里删掉，第二次重新算 `flags["dead"]` 时已经找不到它们，状态里还挂着的死怪攻击者（状态每 2 秒才读一次）就不再被排除。

`pairing` 把 `move` 当作会打断读条，却不把 `stop_follow` 当作会打断。原来的设计（`unfollow_first`、治疗和法师的 `stop_follow` 规则）是故意让读条等下一轮，现在两者只隔约 0.1 秒，服务器端的跟随能不能在这 0.1 秒内停稳没有实测过。

`walk_state`、逃跑怪轨迹、羊的位置这些按 `c.now` 采样的记账，在第二个动作发出的那一轮会记两次同样的位置。对 `walk_state` 来说，"连续两轮走不到 1 码才算卡住"变成了一轮。

不发第二个动作时记忆复原是完整的，唯一的残留在 `info` 上（上面的死怪问题）；下一轮按 `last_t` 只学一次，不会学漏或学两次。新测试在旧代码上会失败，但测试夹具一轮之内时钟不走，上面和时间有关的问题在测试里都看不到。文档里"坦克攻击 + 嘲讽"的例子和"37 次先攻击下一轮才嘲讽"的收益估算与树的实际行为不符，检查脚本还不统计第二个动作。

<details>
<summary>问题（12）</summary>

1. **坦克 / 盗贼：第二格的技能挤掉下一轮的嘲讽和脚踢**（必须修，确认）— `decide/trees/tank.py:574-577`、`decide/trees/rogue.py:370`、`decide/runner.py:330-332`、`decide/trees/shared.py:53`。怪打治疗时第 0 轮"攻击 + 破甲（+0.09 秒）"，第 1 轮的嘲讽在 0.95 秒时被树的公共冷却挡住、在 1.05 秒时被服务器拒绝（离破甲 0.96 秒），嘲讽从第 1 秒推迟到第 2 或第 3 秒；盗贼"攻击 + 邪恶攻击"后下一轮的脚踢 0.91 秒后被拒，晚一轮。修法：`pairing.allowed` 按角色处理，坦克和盗贼的第二个动作不放技能（至少在锁定目标不在坦克身上、或有可打断的读条时不放）；第二个动作的 `t` 改成调用之前取，和第一个一致。
2. **第二次决策里死怪又算成活的**（必须修，确认）— `decide/trees/shared.py:154-164`、`decide/runner.py:321`。怪 B 在 1 码外、血量 0、还在治疗的状态攻击者里：第一格给坦克上恢复，第二次决策认为治疗被打，同一轮走去安全点 (-8, 0, 0)；同一原因还会让刚结束的战斗多算 3 秒（很可能）。修法：第一次决策前深拷贝 `info`，第二次用干净的拷贝。
3. **停止跟随紧接读条**（必须修或先实测，可能）— `decide/pairing.py:21`、`decide/pairing.py:76`、`decide/trees/healer.py:734-739`、`decide/trees/mage.py:816`。治疗跟着坦克从 8 码走到 6 码，坦克进战斗 72 %：同一轮发出 `stop_follow` 和 3 秒的治疗术；断条的话 `busy_until` 让治疗空等约 3 秒。修法：上线前实测"跟随中停止跟随 + 立刻读条"；验证之前把 `stop_follow` 也算作会打断读条。
4. **一轮采样两次，卡住判断变快**（建议修，确认）— `decide/trees/shared.py:576`、`decide/trees/shared.py:584`，同类还有 `shared.fleeing` 的轨迹和 `decide/trees/mage.py:440`。治疗去安全点、第一轮只走 0.5 码、之后每轮 6 码：开了第二个动作后第 1 轮就判卡住，安全点记为已到达（离 B 1.5 码），不开则第 3 轮正常到达；逃跑怪和羊的速度偏高约 11 %。修法：采样按数据轮次（`source.seq` / `source.ts`）去重，或让这些采样只在第一次决策做。
5. **检查脚本看不到第二个动作**（建议修，确认）— `scripts/check_issues.py:74-90`、`scripts/observe_rounds.py:46`、`heal-guard-app/renderer/renderer.js:447`。`check_issues.py` 不统计 `second` / `second_skip`，也分不出公共冷却拒绝是不是紧跟在第二格技能之后（第 1 项要靠它在实战里核对）；`observe_rounds.py` 不记 `second`；控制台统计行不显示 `second_skip`。修法：`check_issues.py` 加一节，按角色统计第二个动作次数、配对、失败率、第二格技能后下一轮的公共冷却拒绝数和 `second_skip`；`observe_rounds.py` 记下 `second`。
6. **测试夹具时钟不走，缺关键场景**（建议修，确认）— `decide/tests/party.py:142-159`、`decide/tests/test_second.py`。一轮之内两个动作时间相同，第 1、4 项在测试里出不来；`test_allowed` 把"停止跟随 + 治疗术"钉成允许。修法：夹具每次游戏调用让时钟走 0.09 秒；补上第 1 到第 4 项的场景、演练模式整轮、第二个动作失败、没发出的变羊不写标记。
7. **演练模式按要放的技能判断读条**（小问题，确认）— `decide/pairing.py:71`。恢复没冷却好、演练选了备选里的治疗术时仍按恢复判断，允许接移动，实战会被 `cast_bar` 挡掉。修法：`took = r.get("spell_id") or (r.get("args") or {}).get("spell") or first.get("spell")`。
8. **查不到的技能当作没有读条**（小问题，确认）— `decide/pairing.py:46-55`，文档 `决策树/通用-决策流程.md:49`。法术书里没有的技能返回假，和"算不出来按有读条处理"相反；坦克、盗贼、骑士只靠 `BAR_NAMES`，`Owenlight.json` 的圣光术 `cast_s` 2.5 没用上。修法：默认 `cast_time` 对所有角色读技能文件的 `cast_s`，查不到条目按有读条处理。
9. **攻击后可以接读条**（小问题，确认，目前没有树会走到）— `decide/pairing.py:21`、`decide/pairing.py:76`。`allowed(attack, 治疗术)` 返回允许，而攻击指令会让服务器追着目标走。修法：读条技能前面是 `attack` 时也拒绝。
10. **第二个动作的标记在执行之后才写**（小问题，确认）— `decide/runner.py:330-333`。法师依赖"先写标记再执行"（`decide/trees/mage.py:41`），`stop_follow + 变羊` 时待定的羊标记晚一个调用（超时则更晚）才写。修法：通过 `allowed` 后先 `publish_marks(now)` 再执行。
11. **第二次决策没有异常保护**（小问题，确认代码路径）— `decide/runner.py:247-248`、`decide/runner.py:306-335`。`second_pass` 抛异常时整轮作废：决策文件和第一个动作的日志行都不写，记忆停在第二次决策的状态。修法：包一层 try，出错时复原记忆、记一行带 `second: true` 的错误，第一个动作照常记录。
12. **文档和代码不一致**（小问题，确认）— `决策树/通用-决策流程.md:48`、`决策树/通用-决策流程.md:52`、`decide/pairing.py:17`，以及 `decide/trees/healer.py:25`、`decide/trees/mage.py:34-35`、`decide/trees/rogue.py:31-32`、`decide/trees/tank.py:52`、`decide/trees/shared.py:821`、`decide/__init__.py:2`。"攻击 + 坦克嘲讽"不会出现（`tank.py:406` 要攻击满 0.8 秒）；"37 次先攻击下一轮才嘲讽"正是第 1 项会变坏的轮次；树的说明还写着一轮一个动作、读条下一轮。修法：按修完后的行为改写例子和估算，各棵树的说明加一句第二个动作的情况。

</details>

<details>
<summary>细节</summary>

### 坦克和盗贼：第二格的技能占掉下一轮的公共冷却

`shared.GCD_BY_MEMBER` 给坦克和盗贼 0.8 秒（`decide/trees/shared.py:53`，注释是"1 s less the jitter of once-a-second rounds"）。这个值成立的前提是每轮的技能都在一轮的同一个时刻发出，两次施法相隔约 1 秒。第二格的技能在第一个调用返回之后才发，比第一格晚约 90 毫秒；它的 `t` 又是在自己的调用返回之后才取（`decide/runner.py:332`；第一个动作的 `t` 在调用之前取，`runner.py:239-246`），所以树记的 `gcd_until` 大约是"本轮开始 + 0.18 + 0.8 = 0.98 秒"。下一轮在 0.9 到 1.1 秒后到来：早于 0.98 秒，树自己挡住；晚于 0.98 秒，技能发出去，但离服务器接受第二格技能只有约 0.9 秒，被服务器以公共冷却拒绝。

坦克的情况是确定会发生的。怪打治疗时，坦克第一格攻击它；第二次决策里嘲讽要等攻击满 `TAUNT_AFTER_ATTACK_S`（0.8 秒，`tank.py:117`、`tank.py:406`），不出手；仇恨规则（`tank.py:577`）在射程内、不在公共冷却里，于是放了破甲。下一轮本来是嘲讽的轮次，被上面的机制挡掉。嘲讽被服务器拒绝时 `taunt_t` 已经在挑选时记下（`tank.py:415`），`TAUNT_RETRY_S` 还要再等 2 秒。

用 `decide/tests/party.py` 模拟（假服务器 1 秒公共冷却，每次游戏调用让时钟走 0.09 秒，一轮 1 秒，怪 A 打治疗，坦克在 2 码外）：

```
关:             第0轮 0.00 attack                第1轮 1.00 Taunt                       第2轮 Sunder
开, 下轮早0.05: 第0轮 0.00 attack + 0.09 Sunder  第1轮 不发（树的公共冷却）            第2轮 Taunt
开, 下轮晚0.05: 第0轮 0.00 attack + 0.09 Sunder  第1轮 Taunt 被拒（离破甲 0.96 秒）    第2轮 Sunder  第3轮 Taunt
```

嘲讽从第 1 秒推迟到第 2 秒或第 3 秒，怪多打治疗 1 到 2 秒。文档估算的"坦克先攻击下一轮才嘲讽 37 次"（`决策树/通用-决策流程.md:52`）正是这类轮次：它们不会合并成"攻击 + 嘲讽"，而是变成"攻击 + 破甲、嘲讽推迟"。

盗贼是同一个机制，概率性发生（确认，模拟）。第 3 轮攻击 + 邪恶攻击（第二格 +0.09 秒），第 4 轮怪开始读一个可打断的法术，脚踢在 0.91 秒后发出被服务器拒绝，第 5 轮才踢到；不开第二个动作时第 4 轮就踢到。只有施法者正好在配对轮的下一轮开始读条时才会这样，但打断是盗贼的本职（`rogue.py:370` 在公共冷却里对近身施法者直接 HOLD）。

治疗、法师、骑士的树公共冷却是 1.5 秒，本来就隔一轮才能再放技能，第二格把技能提前一轮，不会挤掉下一轮。

修法：第二格放技能要看"下一轮"。最简单的是在 `pairing.allowed` 里按角色处理：坦克和盗贼的第二个动作不放技能（新原因，比如 `next_round_gcd`），保留"技能 + 攻击 / 移动"。如果想保留坦克的"攻击 + 仇恨技能"，至少在锁定目标不在坦克身上（嘲讽马上要来）或锁定目标在读条（盾击要来）时拒绝。同时把第二个动作的 `t` 改成调用之前的时间。

### 第二次决策看到的是被第一次改过的数据

`shared.drop_dead`（`decide/trees/shared.py:154-164`）把血量为 0 或服务器说已死的怪从 `c.info["collected"]["mobs"]` 里删掉，然后 `flags["dead"] = out`。第二次决策用的还是同一个 `info`（`runner.py:321`），`c.mobs` 里已经没有这些怪，`out` 算出来是空的。可是 `fighting_ids`（`shared.py:99-106`）、`mob_spots`、治疗的 `attackers`（`healer.py:134-140`）还会从成员状态里取攻击者，再减去 `flags["dead"]`。状态每 2 秒读一次，怪死后还会在状态的攻击者里挂一两轮，第二次决策就把它当成活的、在打人的怪。

模拟（确认）：坦克 85 % 在打 A，怪 B 在治疗身边 1 码、血量 0，治疗的状态里还列着 B。不开第二个动作时，治疗只给坦克上恢复；开了以后，第一格恢复，第二次决策认为治疗"被打"，走 C3 去安全点 (-8, 0, 0)，两个动作同一轮发出。

同一个原因还会让第二次决策的 `fight_clock` 在第一次刚判定战斗结束后又判成开始（很可能）：死怪算进 `fighting_ids`，`fight_t` 被刷新，第二个动作发出时这份记忆保留下来，战斗多算 3 秒（`FIGHT_CALM_S`），脱战跟随推迟。

修法：在 `step()` 里第一次决策之前深拷贝 `info`，第二次决策用这份干净的拷贝；或者让 `drop_dead` 把删掉的 id 记在 `info` 里，第二次合并进 `flags["dead"]`。前者更稳，以后别的地方改 `info` 也不会再出同样的问题（现在改 `info` 的只有 `drop_dead` 和 `Context._area`，后者两次结果相同）。

### 停止跟随紧接读条

`pairing.MOVES` 只有 `move` 和 `follow`（`pairing.py:21`、`pairing.py:76`），`stop_follow` 后面可以接任何读条技能。这推翻了原来的设计：`shared.unfollow_first` 的说明是"a cast with a cast bar becomes stop_follow, the cast comes next round (the follow would move the character and break the bar)"（`shared.py:819-821`），治疗的 `stop_follow` 规则放在 C4 之前也是同样的考虑（`healer.py:738-739`）。`pairing` 却会拒绝 `stop_here`（走到自己脚下停住）之后接读条，两种"停下来再读条"的写法待遇不同。

模拟（确认会这样发）：战斗前治疗跟着坦克，从 8 码走到 6 码；坦克进战斗、72 %（低于主力治疗线 75 %）。这一轮依次发出 `stop_follow` 和治疗术（3 秒读条），之后两轮都是 `C0_casting` 等待。C1 视线跟随结束时（`healer.py:734`）治疗一定还在走，停下后马上就读条；法师 `stop_follow`（`mage.py:816`）之后接寒冰箭或变羊也一样。

服务器会不会断条（可能）：取决于停止跟随后角色在 0.1 秒内是否已经停稳，没有实测。断了的代价是确定的：`learn_common` 按"施法被接受"记下 `busy_until = t + 3.0`，接下来约 3 秒治疗什么都不做，而这时正有人掉血。

修法：上线前在游戏里实测一次"跟随中停止跟随 + 立刻读条"，看下一次状态里蓝有没有扣、目标血有没有涨。验证之前，把 `stop_follow` 也算作会打断读条（读条技能，包括备选里的，在 `stop_follow` 后面拒绝）。

### 一轮采样两次：卡住判断从两轮缩成一轮

`walk_state`（`shared.py:567-590`）每次决策都往 `walk_track` 里追加 `(c.now, 位置)`，只留最近 3 个点；最近两段都不到 1 码、而且第二个点晚于这次走路开始，就判卡住（`shared.py:584`）。第二个动作发出的那一轮，第一次和第二次各追加一个点，位置相同、时间差约 0.1 秒，等于白送一段 0 码。走路开始的那一轮正是第二个动作最常见的场景（移动 + 恢复、移动 + 火焰冲击、走向坦克 + 邪恶攻击），第二次的点又晚于这次移动的 `started`，所以下一轮只要走不到 1 码就判卡住，原来要两轮。

模拟（确认）：治疗被 1 码外的 B 打，去 (-14, 0, 0) 的安全点，第一轮只走了 0.5 码，之后每轮 6 码。不开：没有判卡住，第 3 轮到达。开：第 0 轮"移动 + 恢复"，第 1 轮就判卡住，安全点记为已到达，这时它离 B 只有 1.5 码。卡住会清掉 `memory["move"]`，`flags["walking"]` 变成假，后面的规则以为它站住了，可能开始读条，而服务器还在让它走。

实战里第一轮走不到 1 码不常见（下一轮的数据大约在移动发出 0.6 秒后读取，正常能走 3 到 4 码），寻路慢、被减速时会碰上（可能）。同一个原因让 `shared.fleeing` 的轨迹和法师 `sheep_update` 的 `pos_t`（`mage.py:440`）在下一轮按 0.9 秒而不是 1 秒算速度，偏高约 11 %，影响小。

修法：采样按数据轮次去重，比如点里带上 `source.seq` 或 `source.ts`，同一份数据只记一次；或者给第二次决策的 `Context` 一个标记，让这些采样只在第一次做。

### 五棵树里查过、没有问题的组合

"攻击一个目标再对另一个目标施法"在现有的树里走不出来：坦克第二格的盾击和仇恨技能都打锁定目标（雷霆一击、挫志怒吼以自身为中心），骑士第二格是圣印（自身）或审判（同一个协助目标），盗贼第二格是对同一个目标的连击技能，治疗和法师不攻击。法师冰霜新星之后，第二次决策学到 `walk_off`，同一轮先冰霜新星、后走开。溺水组在两次发送之间返回 HOLD；大撤退组里近战的"停止攻击 + 走"被 `two_movements` 挡掉，治疗"走 + 瞬发"、法师"冰霜新星 + 走"是这个组本来的设计；赶路不还手组里治疗"瞬发 + 跟随"可以配。prepare 的计数器（盗贼连击点、停止跟随失败次数）都在 `learn` 里，靠 `last_t` 去重；首次计时用 `setdefault`；spotlog 的 pick / none / resume 靠记忆去重。

### 记忆复原和学习顺序

不发第二个动作时：`self.memory` 用深拷贝整体复原；第二次决策的 `ctx.flags`（spot、breath、flee、retreat、rotation 日志行）丢弃；`publish_marks` 不调用，标记文件不写；第二次决策只调用 executor 的 `spell`、`ready`、`ranks`、`item_ready`，没有 `execute`，`unavailable`、`cast_ok_t`、`cast_at` 不变。留在外面的只有第二次决策的规则错误（带 `second: true` 记进日志）、`second_skip` 统计，和上面说的 `info`。发出第二个动作时，第一个动作已在第二次决策里学过并保留在记忆里，第二个动作的 `t` 比第一个晚，下一轮学它一次；不发时 `self.last` 还是第一个，下一轮学它一次。第二个动作失败、下一轮被免动作检查挡住（坐飞行点等），都是之后按 `last_t` 学一次。

### pairing.allowed 的几处判断

演练模式下判断错了技能（确认）：读条判断用 `result.spell_id or first.spell`（`pairing.py:71`），演练结果没有 `spell_id`，只有 `args.spell`。恢复没冷却好、演练选了备选里的治疗术时，`pairing` 仍按恢复（瞬发）判断，允许接移动；同样的情况实战会被 `cast_bar` 挡掉，演练报出的配对数会比实战多。修法：`took = r.get("spell_id") or (r.get("args") or {}).get("spell") or first.get("spell")`，和 `learn_common` 的取法一致。

"算不出来时按有读条处理"只对了一半（确认）：`has_bar`（`pairing.py:46-55`）只在 `cast_time` 抛异常时按有读条处理，法术书里查不到的技能直接返回假。坦克、盗贼、骑士没有 `CAST_TIME`，只靠 `BAR_NAMES`；`decide/skills/Owenlight.json` 里圣光术 `cast_s` 2.5 没有被用上（恰好在 `BAR_NAMES` 里）。修法：默认的 `cast_time` 对所有角色读技能文件的 `cast_s`，查不到法术书条目时按有读条处理。

攻击后可以接读条（确认，目前没有树会走到）：`attack` 不在 `MOVES` 里，`allowed(attack, 治疗术)` 返回允许。服务器的攻击指令会让角色追着目标走（`shared.py:713` 的注释；盗贼树说明里"a new attack/move_to/follow supersedes it"）。现在治疗和法师不攻击、近战树没有读条技能，只是隐患。修法：读条技能前面是 `attack` 时也拒绝。

第二个动作的标记在执行之后才写（确认）：`second_pass` 先 `ex.execute` 再 `publish_marks`（`runner.py:330-333`），第一个动作是先写标记再执行（`runner.py:237` 在 `runner.py:245` 之前）。法师树依赖"the runner publishes marks before it executes"（`mage.py:41`），`stop_follow + 变羊` 时待定的羊标记晚一个调用才写，调用超时的话更晚。修法：通过 `allowed` 之后先 `publish_marks(now)` 再执行。

第二次决策没有异常保护（确认代码路径，触发概率低）：`second_pass` 里抛出的异常一直传到 `run()` 的 `round_error`，这一轮的决策文件不写，第一个动作的日志行也不写（都在 `runner.py:248` 之后），记忆停在第二次决策的状态。修法：`second_pass` 包一层 try，出错时复原记忆、记一行带 `second: true` 的错误，第一个动作照常记录。

### 测试

`decide/tests/test_second.py` 在旧代码上会失败（`decide.pairing` 不存在，`Guard` 没有 `cast_time` 参数）；419 个测试和 `node test/check.js`（269649 项）都通过。`Party` 的时钟在一轮之内不动（`decide/tests/party.py:142-159`，所有守护跑完才 `now += dt`），第二个动作和第一个同一时刻，所以公共冷却挤占和 `walk_state` 的问题在测试里出不来；上面的模拟是给 executor 每次调用加 0.09 秒才看到的。缺的场景：停止跟随 + 读条（`test_allowed` 反而把它钉成允许）、坦克"攻击 + 仇恨技能"后下一轮的嘲讽、盗贼下一轮的脚踢、第二次决策里的死怪、走路第一轮慢、演练模式整轮的行为（`marks-dry`、`rec["marks"]`）、第二个动作失败后的统计和下一轮学习、没发出的变羊不写标记文件。

### 文档、控制台和脚本

`决策树/通用-决策流程.md:48` 和 `pairing.py:17` 把"开始攻击 + 坦克嘲讽"列为能配的例子，坦克树不会这样出（`tank.py:406`）；`通用-决策流程.md:52` 把这类轮次算作收益；`通用-决策流程.md:49` 的"算不出来时按有读条处理"见上一节。各棵树的说明还写着一轮一个动作、读条下一轮（`healer.py:25`、`mage.py:34-35`、`rogue.py:31-32`、`tank.py:52`、`shared.py:821`、`decide/__init__.py:2`）。

控制台把第二个动作单独成行，前面写"同一轮第二个动作："，`sig` 加了 `|second`，不会和第一个折叠；统计行显示 `second`（`renderer.js:447`），不显示 `second_skip`。`scripts/check_issues.py` 能读新的日志行（第二个动作也是普通的 action 行，带 `by` 和 `result`），但不统计 `second` 和 `second_skip`，[B] 部分（`check_issues.py:74-90`）也分不出"被拒是因为上一个技能是第二格发的"，而第一节要靠这个在实战里核对。`scripts/observe_rounds.py:46` 只取决策文件的 `action`，看不到 `second`。修法：`check_issues.py` 加一节，按角色统计第二个动作的次数、配对（第一个 do → 第二个 do / 技能）、失败率、第二格技能之后下一轮的公共冷却拒绝数，以及统计行里的 `second_skip`；`observe_rounds.py` 把 `second` 也记下来。

</details>

<details>
<summary>文件清单</summary>

- `decide/pairing.py`：新文件，`enabled`、`allowed`、`has_bar`、`BAR_NAMES`。
- `decide/runner.py`：`Guard.second_pass`、`cast_time` 参数、第二个动作的日志行和统计（`second`、`second_skip`）、`_flag_lines`。
- `decide/__main__.py`：把 `CAST_TIME` 传给 `Guard`。
- `decide/trees/__init__.py`：`CAST_TIME`（治疗、法师）。
- `decide/config.json`：五个角色 `second_action: true`。
- `decide/settings.py`：说明文字。
- `decide/tests/test_second.py`：新测试；`decide/tests/party.py`：`settings` 属性，第二个动作的移动也让角色走。
- `heal-guard-app/renderer/renderer.js`：第二个动作的前缀和统计；`heal-guard-app/test/check.js`：三项检查。
- `decide/README.md`、`决策树/通用-决策流程.md`：规则说明和流程图。

完整改动：`git diff 803e8e3 b454561`。复现用的模拟都基于 `decide/tests/party.py` 的 `Party`，另外给 executor 每次调用加 0.09 秒，没有写入仓库。

</details>
