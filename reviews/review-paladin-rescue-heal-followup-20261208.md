# 骑士救治疗加血：审查修正复查（2889ada）

复查对象是 `guards-rescue-heal` 分支的 2889ada，它修的是 `review-paladin-rescue-heal-20261208.md`（对 5e7b548，NEEDS_CHANGES）提出的问题；整个功能对照 `git diff 44cfcdb..HEAD -- decide/trees/paladin.py` 读。只读：没改代码、没提交、没启停进程、没调游戏工具。测试全过（`decide/tests` 521，`node test\check.js` 53471）。探针在 `C:\Users\ADMINI~1\AppData\Local\Temp\2\rescue-mut2`（HEAD 的 decide / common / collector 副本）：`mutate2.py` 每次拿掉修正的一部分，跑 `test_paladin`、`test_travel`、`test_second`；`probe2.py`、`probe3.py`、`probe_old.py` 用测试的 Sim 跑场景，`probe2.py` 也在旧目录 `rescue-mut`（5e7b548 副本）跑了一遍做对比。

上次的第 1-4 条都修好了。应急治疗给别人的读条不再挡救援：t+1 attack、t+2 Hammer of Justice，和 44cfcdb 一样。重启后 Lay on Hands 第一次被拒为 cooldown 就开始算一小时，15-50% 这一段每 3 秒一发 Holy Light，不再在 16 秒后停掉。Owenheal 或怪在走时不开读。上次没测到的三处（40 码、默认冷却、骑士自己的眩晕标记）和 t+2 的读条断言，现在拿掉任何一处都有测试失败。第 5 条（视线失败一轮记两次）作者说明了是旧代码、和治疗共用，留着不改，这里不再提。用户定的顺序没变：保命技能 > 给 Owenheal 的读条 > Hammer of Justice > attack > heal_healer > hold。

Watch for：`track_rescue` 只在有救援时取样，所以每次救援开始（或救援目标换了一只怪）的第一轮只看不读。骑士本来就站在怪的近战里时，Holy Light 比 5e7b548 晚 1 秒；最多晚一轮（确认，模拟）。修正是往回看的：Owenheal 被打时每 6 秒重选一次安全点（从选点时算，走路时间也算在内），站了一轮后开读的 Holy Light 仍可能在读条中途碰上他起步（很可能，Sim 不模拟服务器追击）。另有三处新判断拿掉后没有测试失败（确认）：同一只怪、第二遍同一时刻、拒绝原因必须是 cooldown。这三处出错的后果都很小。

**Verdict**: APPROVED with suggestions

## 高层视图

`rescue/casting` 改成 `healer_bar`：只有骑士自己的 Holy Light / Flash of Light 读条目标是 Owenheal 时才挡（`learn` 记下目标 `bar_on`）。给别人的读条照旧会被救治疗的 Hammer of Justice 和 attack 打断；这两条都不出手时，`heal_healer` 不开第二条读条，等那条读完。应急治疗给 Owenheal 本人的读条也算"给 Owenheal 的"，救援会等它读完；README 第 2 条这样写了，第 2a 条那句"救治疗……照常会打断读条"还没有加上这个例外。

Lay on Hands 被拒、原因是 cooldown 时，`learn` 也写 `loh_t`，宁可算成在冷却。被拒发生在执行器 2.6 秒的公共冷却窗口里时，执行器的原因是 "gcd"，这一轮不记；下一轮再被拒就是 "cooldown"，晚一轮记上。重启后到第一次被拒之前，15-50% 这一段仍然只能靠 Forbearance 触发，上次的审查已经接受了这一点。

`track_rescue` 在 `prepare` 里每遍记一份（时间、怪的 id、怪和 Owenheal 的位置），和更早一轮的那份比；`heal_healer` 要求两者都没动 1 码。第二遍和守护进程用的是同一个 memory 字典，开始前先深拷贝一份备份，第二个动作不发就还原；它的 `now` 和第一遍一样，`track_rescue` 遇到同一时刻就用第一遍存下的那份更早的记录比。按 `pairing` 的规则，`heal_healer` 不可能成为真正发出去的第二个动作，所以这一段只是让记录保持一致。

`bar_on` 读条结束后不清，但只在 `casting()` 为真时读；`busy_until` 和 `bar_on` 由同一次被受理的 Holy Light / Flash of Light 写入，骑士没有别的带读条的技能。被拒的 Holy Light 两个都不写，所以旧的 `bar_on` 不会被错读。

<details>
<summary>Issues (4)</summary>

可信度：确认 = 读代码能指到具体行（模拟 = 用测试的 Sim 跑出来了）；很可能 = 从代码推出来，Sim 跑不了。

1. **[低｜确认｜模拟] 第一轮只看，原地换目标晚 1 秒** — `paladin.py:400-411`（没有救援时 `cur` 是 None，`rescue_seen` 也就是 None），`paladin.py:431`。场景：骑士协助坦克，已经在近战里打 W，Hammer of Justice 在冷却，W 原地转打 Owenheal（或是一只施法怪）：5e7b548 当轮读 Holy Light，HEAD 先 `rescue/hold` 一轮。每次救援目标换成另一只怪也一样。改法（可选）：怪上一轮的位置直接取 `memory["flee"]["track"]`（`shared.py:485`，每遍、每只怪都记，救援开始前就有）；Owenheal 的位置在 `prepare` 里每遍都记，不只救援时记。这样就不需要看的那一轮；`RescueHeal.sim` 的 warm 断言（`test_paladin.py:619`）跟着改。
2. **[低｜很可能] Owenheal 6 秒重选安全点，仍会在读条中途起步** — `healer.py:519`（`SAFE_REPICK_S` 从 `picked` 算，走路时间也算在内），`paladin.py:431`。场景：p 时刻选点，走 3 秒，p+3 站定，p+4 `rescue_still` 成立、开读 2.5 秒，p+6 他还在挨打就重选，起步，怪跟上去，骑士被追击带着走，Holy Light 在读完前 0.5 秒断掉。这一条和上次第 3 条用的是同一个没在游戏里验证过的前提：读条时服务器的追击会带着骑士走。改法：先不改代码，头几场看日志，数一数 `heal_healer` 开读后 2.5 秒内 Owenheal 是否起步；常见的话，再考虑 Owenheal 站定超过 `SAFE_REPICK_S - cast_s` 仍挨打时不开读。代价是：他找不到安全点、原地加血时，骑士也不读。
3. **[很低｜确认] 三处新判断没有测试** — `paladin.py:409`（`prev["mob"] == cur["mob"]`）、`paladin.py:404-405`（第二遍同一时刻的分支）、`paladin.py:271`（`why == "cooldown"`）：分别拿掉，`test_paladin` / `test_travel` / `test_second` 全过。第一处拿掉后，新怪恰好站在旧怪 1 码内、骑士已经在打它时，换目标那一轮不再只看；第二处今天影响不到发出去的动作（`heal_healer` 不会成为发出去的第二个动作）。第三处拿掉后，Lay on Hands 因视线、距离被拒也会开始算一小时，错在安全的一边。改法：三个小用例：W 换成同一位置的 V，要有一轮只看；同一个 `now` 跑两遍 `prepare`，`rescue_still` 相同；Lay on Hands 因视线被拒不写 `loh_t`。
4. **[很低｜确认｜模拟] README 2a 漏了给 Owenheal 本人的应急读条** — `decide/README.md:256` 写"救治疗、大撤退、上浮在它前面，照常会打断读条"；Owenheal 蓝 10%、血 15% 时，应急治疗给他读的 Holy Light 会让救援 `rescue/casting` 两轮，然后才放 Hammer of Justice（`probe3.py` E）。行为和 README 第 2 条、角色文档 6.1a 一致。改法：2a 那句加上"给别人的"，或者写明给 Owenheal 的读条救援会等。

</details>

<details>
<summary>Details</summary>

### 给 Owenheal 的读条才挡：`healer_bar` 和 `bar_on`

`probe_old.py` 重跑了上次的 P1：Owenheal 蓝 10%，应急 Holy Light 给 Owenblade，下一轮怪开始打 Owenheal。现在是 t+1 `rescue/attack`、t+2 `rescue/hammer_of_justice`，和 44cfcdb 相同（5e7b548 是两轮 HOLD）。`casting` 规则改回 `casting`、`healer_bar` 不看 `bar_on`、去掉 `r_heal_healer` 里的 `casting(c)`（`paladin.py:431`），都会让 `test_an_emergency_bar_on_someone_else_does_not_hold_the_rescue`（`test_paladin.py:768`）或 `test_no_heal_on_owenheal_into_a_bar_on_someone_else`（`test_paladin.py:782`）失败。

`bar_on`（`paladin.py:268-269`，值是 `learn_common` 给的 `tid`，`shared.py:831`，服务器收下的目标）什么时候可能过时：`busy_until` 只由 `learn_common` 在被受理、`cast_time > 0` 的施法后写（`shared.py:833-834`），骑士的 `cast_time` 只对 Holy Light / Flash of Light 非零（`decide/skills/Owenlight.json` 里只有这两个有正的 `cast_s`，Consecration 是 0；内置的 `CAST_S` 在 `paladin.py:96`）。所以只要 `casting()` 为真，最近一次写 `busy_until` 的就是一发 Holy Light / Flash of Light，它也写了 `bar_on`。被拒的 Holy Light 两个都不写。三处会发 Holy Light 的规则都先看读条：`heal_healer`（`paladin.py:431`）、应急治疗（`paladin.py:632` 先 HOLD）、赶路组（`paladin.py:616`）。所以不会出现一发被拒的 Holy Light 接在一条正在读的读条后面。第二遍不发第二个动作时，memory 整个还原（`runner.py:332-333`），两个值一起回到之前。

给 Owenheal 本人的应急读条：`emergency_target` 可以选中 Owenheal（他蓝 < 15%、血 < 20%）。救援开始后 `healer_bar` 为真，`probe3.py` E 里是 `rescue/casting` 两轮，然后 `rescue/hammer_of_justice`。这是"给 Owenheal 的读条"，和 README 第 2 条、角色文档 6.1a 的说法一致；只有 README 2a 的笼统说法（第 4 条）没跟上。

### Lay on Hands 被拒为冷却：`loh_t`

`paladin.py:270-272` 遍历 `tried`，Lay on Hands 的条目 `ok is False and why == "cooldown"` 时写 `loh_t = t`。`tried[].spell` 是技能名（`execute.py:265`、`:317`），和 `LOH` 比对得上。上次的 P2 重跑（`probe_old.py`，`probe3.py` P2）：10% 时 Lay on Hands 被拒，Blessing of Protection 作回退放出，回到 40% 后，Holy Light 在第 1、4 秒来，到第 22 秒还在来，`loh_t` 已写。

执行器把"2.6 秒内刚有施法被受理之后的 not ready"算作公共冷却（`execute.py:300-304`，原因 "gcd"，标 0.5 秒，并且不再试后面的回退）。`probe3.py` P2b：第一次被拒落在这个窗口里，原因是 "gcd"，`loh_t` 没写；下一轮被拒是 "cooldown"，再下一轮 `learn` 记上。因为 "gcd" 那一轮什么都没被受理，`cast_ok_t` 不会往后推，所以最多晚一轮。

### Owenheal 和怪都站住：`track_rescue`

```
每一遍 prepare：
  cur  = {t: now, mob: 救援目标 id, mob_pos, healer_pos}，没有救援 / 没有位置时为 None
  seen = memory.rescue_seen
  seen.t == now（同一轮的第二遍） -> prev = memory.rescue_prev（第一遍存下的更早那份）
  否则                           -> prev = memory.rescue_prev = seen
  memory.rescue_seen = cur
  rescue_still = cur 和 prev 都有，同一只怪，两者都动了 < 1 码
```

第二遍（`runner.py:311-349`）：`Context` 拿到的是 `self.memory` 本身（`runner.py:325`），不是拷贝；开始前 `copy.deepcopy` 存一份备份（`:323`），不发第二个动作或出异常时还原（`:332-333`、`:340-341`）。`now` 是第一遍的 `now0`（`:253`、`:325`），所以同一时刻的分支会生效。`probe2.py` D 打开 `second_action` 跑：第 0 轮发 Hammer of Justice，第二个动作 attack 也发了，`rescue_seen.t = 1001`、`rescue_prev = None`；第 1、2 轮的 prev.t 是 1001、1002。按 `pairing.allowed`，`heal_healer` 发不出去：第一个动作是 attack 或 move 时，读条被 `moving_breaks_cast_bar` 挡住；第一个是施法时是 `two_spells`；第一个是 stop_attack 时，救援的 attack 到期了，第二遍里 Hammer of Justice 或 attack 排在 heal_healer 前面先出手。所以同一时刻分支今天只管记录一致；拿掉它，测试也不失败（第 3 条）。

看的那一轮。没有救援时 `cur` 是 None，所以救援开始后的第一轮 `prev` 一定是 None。`probe2.py` 的三个场景：

```
A  骑士已在近战里打 W（协助坦克），W 原地转打 Owenheal，Hammer of Justice 冷却中
     5e7b548:  heal_healer(Holy Light), casting, casting
     HEAD:     hold, heal_healer(Holy Light), casting
B  W 从坦克那边跑向 Owenheal，骑士跟着，第 4 轮起都站住
     两边相同: hold x5, 第 5 轮 heal_healer
C  两只怪打 Owenheal，离他最近的那只每轮互换
     5e7b548:  heal_healer(Holy Light), casting, casting, 之后每轮 attack 换目标
     HEAD:     hold, 之后每轮 attack 换目标
```

晚的只有 A 这种情况：骑士已经站在近战里、怪不用走过来。B 里骑士自己在走，`moving()` 本来就要等它站住，看的那一轮和这段等待重叠了。所以是有界的：每次救援开始、每次换目标，最多一轮。C 里互换目标让 attack 每轮重发，两个版本在那之后都读不了；5e7b548 只是在 attack 还没到期的第一轮读了一发。第 1 条的改法（怪的位置取 flee 轨迹，Owenheal 的位置每遍都记）能把 A 的这一秒省掉；不改也可以接受。

还挡不住的情况（第 2 条）。这个判断看的是过去一轮，看不到 Owenheal 下一步什么时候走。治疗的 C3（`healer.py:502-536`）到点后，只要还在挨打，从选点那一刻起满 6 秒就重选。走 3 秒才到的点，他只会站 3 秒左右；骑士站了一轮后开读，第一发 Holy Light 在 p+4 到 p+6.5 之间，正好跨过 p+6。第二发连着读时更容易碰上。这一条要成立，读条时服务器的追击必须会带着骑士走，这一点和上次一样没在游戏里验证过。

### 测试

`mutate2.py` 一共 15 个改动。拿掉以下任何一处都有测试失败：`healer_bar` 改回 `casting`、不看 `bar_on`、不记 `bar_on`、`r_heal_healer` 里的 `casting(c)`、`loh_t` 在被拒时的写入、`rescue_still` 判断、怪的位移、Owenheal 的位移、40 码、`LOH_COOLDOWN_DEFAULT_S`、骑士自己的眩晕标记、整条 `rescue/casting` 规则（t+2 的断言和 `test_tree_order` 失败）。`rescue_still` 被拿掉时 12 个用例失败，多数是因为 `sim()` 的 warm 断言（`test_paladin.py:619`）先断了；专门测它的是 `test_not_while_owenheal_or_his_attacker_walks`（`test_paladin.py:693`）。没有测试失败的三处见第 3 条。

</details>

<details>
<summary>File map</summary>

`decide/trees/paladin.py`：`learn` 记 `bar_on`，Lay on Hands 被拒为 cooldown 时写 `loh_t`；新增 `healer_bar`、`track_rescue`（在 `prepare` 里调用）；`r_heal_healer` 加 `casting(c)` 和 `rescue_still`；`rescue` 组的 `casting` 改用 `healer_bar`；模块说明和 `loh_cooling` 的说明。`decide/tests/test_paladin.py`：`RescueHeal.sim` 加 warm（先看一轮）和 `mob_at`，新增 7 个用例，读条断言挪到 t+2。`decide/README.md`：第 2 条。`决策树/Owenlight-圣骑士-决策树.md`：6.1a、6.4。`reviews/review-paladin-rescue-heal-20261208.md`：上次的审查。

完整改动：`git show 2889ada`；整个功能：`git diff 44cfcdb..HEAD`。

</details>

**Verdict**: APPROVED with suggestions
