# 坦克离治疗 30 码与撤退卡住朝治疗走：修复轮复审

审查对象：worktree `wow-tank-reach`，分支 `tank-healer-reach`，修复提交 c4bb020（`git diff e341faa..c4bb020`），对照第一轮 `reviews/review-tank-healer-reach-20261208.md`（e341faa，基线 877da51，NEEDS_CHANGES，11 条）。

修复轮处理了第一轮除第 7 条（按约定留给 Supervisor）以外的全部条目。撤退部分：`stuck_target` 改为返回 (位置, 原因)，只认这次撤退名单里、离坦克 200 码内的成员，Owenheal 只是读不到时最多等 3 秒再回来路；`stuck_skip` / `stuck_to` 行带上血量、被几只怪打、debuff、最近几步、这一段的用时和位移，另有 `stuck_to_arrived` 和带 `why` 的 `stuck_to_end`。坦克部分：锁定以 dead 以外的原因结束时，挂在它身上的攻击命令记为旧命令 `attack_stale`，重新锁定时不再走每 4 秒的追击，而是经过远处目标决策表；飞行 / 船上的 Owenheal、读不到超过 10 秒的 Owenheal 不再限制上前。`decide/tests` 675 个全过，tank.py 和 decide/README.md 的 CRLF 保持不变。

Watch for：旧命令在 `update_lock` 里仍然优先当"首个锁定"，旧锁定的怪和一只贴身打坦克的怪同一轮出现时，坦克锁远处那只、原地等，对身边的怪不动手（确认，内存模拟），所以第 4 条只修了一半；只有 `healer_far` 时也有同样的结果（锁定远、另一只怪在近战里打坦克、坦克一直不还手），这是 e341faa 的规则组合，第一轮没提，要 Supervisor 定（确认，内存模拟）；`healer_unread_t` 跨过守护停判的轮次继续计时，坦克落地后第一轮读不到 Owenheal 就直接不限制（确认，影响小）。

**Verdict**: NEEDS_CHANGES

## High-level view

撤退部分的六条（1、2、3、8、9、10）都修好了。读不到 Owenheal 时的等待最多约 2.5 秒（3 轮），期间上一次朝 Owenheal 的 move_to 照走，坦克只在那次走已经结束时站着；3 秒一到就记 `stuck_to_end(why=unread)` 回自己的来路，没有找到等得更久的路径。

旧命令堵住了第一轮第 4 条说的追击绕过。旧命令下 `on_lock` 不成立：锁定远就走决策表，近就重发一次 attack。旧命令不会一直挂着：任何受理的 attack / stop_attack、战斗结束、守护重启或坦克死亡都会清掉；实战日志里坦克 962 次 attack 只被拒 8 次（7 次"已经死了"，1 次"没有这个目标"），不会出现每轮重发 attack、挤掉仇恨技能的循环。没堵上的是锁定选择：`update_lock` 仍把旧命令所在的怪当成"坦克已经在打的那只"优先锁定，坦克因此可能对身边打它的怪不动手。

更大的同类情形来自 e341faa 本身：锁定在 30 码外被 `healer_far` 拦住时，规则 1（一只打到死）让锁定不变，另一只怪贴身打坦克，坦克整轮不发命令，既不自动攻击也不放仇恨技能。改它就要动用户的规则 1 或 Supervisor 的"原地等"，所以交给 Supervisor 定。

`healer_far` 对飞行 / 船上 / 读不到超过 10 秒的 Owenheal 不限制，符合"没有 Owenheal 可靠近就不限制"的原则，但这两个取值第一轮是请 Supervisor 定的，提交里没有记录 Supervisor 认可。读不到的计时在第二遍里没有问题（同一个 `now`，`setdefault` 不变，恢复内存也无害）；守护重启后从 0 重新计，最多多等 10 秒，偏保守；问题出在守护停判（飞行、数据过期、旧脚本在跑等，内存保留）的轮次。

新增的测试覆盖了第一轮第 11 条列出的缺口，第二遍的用例确实跑了第二遍。还没测到的是首个锁定偏好、停判之后的计时、真实撤退里的 `not_in_retreat`。控制台 `check.js` 278 过、3 不过，不过的 3 个都要读项目的真实日志，worktree 里没有 `logs/` 目录；撤退文案的 4 个检查都通过。

<details>
<summary>Issues (5)</summary>

1. **旧命令仍然抢首个锁定**（中，确认）— `decide/trees/tank.py:368-369`。怪 A 以 `gone` 结束、攻击命令还挂在它身上，A 回到 40 码外打 Owenfrost，同一轮怪 B 在 3 码打坦克：锁定是 A，坦克原地等、不打 B。修法：首个锁定的优先条件加上 `m.get("attack_stale") != cur`，这时由 `pick_lock` 选（会选 10 码内的 B）；补一条测试；`决策树/Owentank-坦克-决策树.md:48` 同步写明。
2. **healer_far 原地等时身边的怪打坦克，坦克一直不还手**（中，确认，e341faa 引入）— `decide/trees/tank.py:650` 加上规则 1 保留锁定（`tank.py:361-362`）。锁定 A 离 Owenheal 55 码，B 贴身打坦克，坦克每轮都不发命令。修法：请 Supervisor 定；可选做法是 `healer_far` 拦住时，6 码内有在打队伍的怪就换锁定（加一种结束原因），或允许不换锁定先 attack 身边的怪；定了以后补测试。
3. **healer_unread_t 跨过停判轮次继续计时**（低，确认）— `decide/trees/tank.py:408-412`，停判且保留内存的是 `decide/gate.py:46-49、52-56、72-91`、`decide/runner.py:163-164`。Owenheal 读不到一轮后坦克飞行 30 秒，落地第一轮 Owenheal 又读不到，`healer_unread_s` 算成 31 秒，坦克不经 10 秒等待就上前。修法：同时记上一次 `prepare` 的时间，两轮相隔超过约 2 秒就把时间戳重置为当前轮；补一条测试。
4. **第 5、6 条的取值没有 Supervisor 确认的记录**（低，确认）— `decide/trees/tank.py:644-645`（飞行 / 船上不限制）、`tank.py:161`（`HEALER_UNREAD_S` 10 秒后不限制）。第一轮这两条写的是"请 Supervisor 定"。修法：请 Supervisor 确认，在 AgentIssue 或提交说明里记下。
5. **坦克决策树文档和两处日志细节**（低，确认）— `决策树/Owentank-坦克-决策树.md:48、96、100-101` 没写旧命令（只在 `decide/README.md:336` 和 tank.py 模块说明里）；`stuck_to_arrived` 的 `after_s` 从撤退开始算（`decide/trees/shared.py:696`），控制台写成"走到 Owenheal 身边了（9.5 秒…）"，像是走过去用的时间；`st["arrived"]` 整次撤退不复位，同一次撤退里第二次切到 `stuck_to` 再走到时没有记录。修法：补文档；`after_s` 改名或加上从切换算起的 `walk_s`；设置 `st["to"]` 时清掉 `arrived`。

</details>

<details>
<summary>第一轮 11 条逐条核对</summary>

1. **一轮读不到就退出 stuck_to**：已修。`decide/trees/shared.py:657-658`（`unread`），`shared.py:725-726`（等 `STUCK_TO_UNREAD_S − TICK_SLACK_S`），`shared.py:727-731`（结束带 `why`、hp、hit_by）；测试 `decide/tests/test_retreat.py:243`。
2. **away 的 Owenheal 没有距离上限**：已修。`shared.py:655-656`（不在 `retreat(c)["routes"]` 里）、`shared.py:616`、`shared.py:665-666`（200 码）；测试 `test_retreat.py:285`、`test_retreat.py:300`。
3. **请求 2 的原因和日志字段**：已修。`shared.py:670-684`（`debuffs`、`stuck_facts`）、`shared.py:743-752`；`decide/README.md:75` 写了"多半是 Torn Fin Tidehunter 的冰霜新星定身加 Dazed"，提交说明说 AgentIssue 里也写了（我没读 AgentIssue）。这和日志不矛盾：第 2 段 17:42:25.20 出发，17:42:32.32 判卡住时走了 9.9 码，而判卡住要求最后两轮几乎没动，即后半段是停住的。下次新字段里的 debuff 名和每步位移可以直接确认。
4. **gone 的怪经追击当轮 attack**：部分修好。追击绕过已堵：`decide/trees/tank.py:268-271`（`on_lock`）、`tank.py:289-290`（`end_lock` 记旧命令）、`tank.py:475-476`（taunt）、`tank.py:491`（attack）、`tank.py:435-436`（learn 清除）、`tank.py:420`（战斗结束清除）；测试 `decide/tests/test_tank.py:868`。首个锁定偏好没改，见 Issues 第 1 条。
5. **飞行 / 船上两处判法相反**：已修，`tank.py:644-645`，测试 `test_tank.py:833`。取值待 Supervisor 确认，见 Issues 第 4 条。
6. **长时间读不到时永远不上前**：已修，`tank.py:161`、`tank.py:408-412`、`tank.py:648-649`、`tank.py:653-657`，测试 `test_tank.py:856`。停判轮次的计时见 Issues 第 3 条，取值确认见第 4 条。
7. **已经离远时"走完更靠近"的上前也被拦**：按约定没改，没有变坏。判断仍是 `tank.py:650`；本轮对飞行、船上、读不到的改动只放宽 `healer_far`。旧命令让重新锁定的怪也经过这一行，第 7 条的情形因此也覆盖它们，这正是第 4 条要的结果。
8. **stuck_to 模式下撤退的结束和收尾记录**：已修。`shared.py:693-697`（`stuck_to_arrived`，一次撤退一行），`decide/README.md:75` 写明这个模式下模块 2 一般要等脱战或"主力 6 秒没动"才结束（common/README 没改，decide/README 已经说清）。
9. **r_to_member 的说明**：已修，`shared.py:687-691` 改成"它在走时几乎每轮重发、不会被判卡住，只在它站着时判卡住"。
10. **stuck_to_end 原因字段和文档**：已修。`shared.py:727-729`，`heal-guard-app/renderer/renderer.js:206-208、229`，`决策树/Owentank-坦克-决策树.md:173`，检查 `heal-guard-app/test/check.js:396-404`。
11. **测试缺口**：已修。`test_tank.py:833-904`（鬼魂、不在记录、飞行、船上、100 码外、读不到 10 秒、gone 后重新锁定、dead 不留旧命令、战斗结束清除），`test_retreat.py:223-317`（日志字段、开第二遍、一轮读不到、新撤退复位、到达一次、300 码、`stuck_target` 各原因）。开第二遍的用例确实跑了第二遍：模拟里坦克跑了 5 次第二遍，都是 `nothing`，内存都恢复了。

</details>

<details>
<summary>Details</summary>

## 旧命令仍然抢首个锁定

`update_lock` 在没有旧锁定时，先找"坦克已经在打的那只"（tank.py:368-369）：

```python
cur = m.get("attacking")
x = next((y for y in cands if y["id"] == cur and not lk), None)
```

修复轮引入了旧命令：`on_lock`、`taunt`、`attack` 都把 `attack_stale == 锁定` 当作"没在打"。这一处没跟着改，旧命令照样算"已经在打"。我用 `test_tank.Sim` 在内存里跑了一遍（确认）：A 在 3 码被攻击，退到 12 码，从所有人视野消失 5 轮，以 `gone` 结束，`attacking` 和 `attack_stale` 都是 "A"；之后每轮 A 在 40 码外打 Owenfrost（离 Owenheal 约 55 码），B 在 3 码打坦克。10 轮里锁定一直是 A，依次是 `far_lock/coming` 2 轮、`far_lock/healer_far` 8 轮，每轮都没有动作。B 在近战里一直打坦克，坦克没有自动攻击，也不放仇恨技能，因为这些规则都只看锁定。

修复前这条路径会当轮"chase A 40 yd: attack again"跑过去（第一轮第 4 条）；现在不跑了，但锁错了怪。去掉旧命令的优先权后，`pick_lock` 在 10 码内选 B，坦克打 B，A 等 B 死了再说。触发条件比较窄：A 结束时没有别的候选，之后 A 和 B 同一轮成为候选（例如 B 一直被羊着，A 回来的同时羊破了）。修法见 Issues 第 1 条，测试照 `test_tank.py:868` 的前半段，再加一只 3 码的 B，断言锁定是 B、动作是 attack B。

## healer_far 原地等时身边的怪（e341faa 的规则组合）

这条不是修复轮引入的，没有旧命令结果也一样（确认，内存模拟）：A 在 40 码外打 Owenfrost（离 Owenheal 55 码），先锁定 A；第 4 轮起 B 在 3 码打坦克。12 轮里锁定一直是 A，`coming` 2 轮之后全是 `healer_far`，没有任何动作。规则 1 让一只锁定打到死（tank.py:361-362 在怪还在打队员时保留锁定），`healer_far` 让远处的锁定原地等、这一轮不发命令，两者合起来，坦克站在 Owenheal 附近挨打不还手，直到 A 走进 Owenheal 30 码、死掉或不再打人。e341faa 之前，`other_wait` 4 秒后会走向 A，B 跟着打。

请求 1 原话是"超过就原地等，这一轮不发命令"，规则 1 是用户的"每次只锁定一个目标，直到目标死亡"，所以要 Supervisor 定怎么处理。一种做法是 `healer_far` 拦住时，如果有在打队伍的怪站在坦克 6 码内，就以一种新原因（比如 `out_of_reach`）结束锁定，交给 `pick_lock`；另一种是不换锁定，先对身边的怪 attack。定了以后在 `FarLock` 里补用例。

## healer_unread_t 的计时：第二遍、重启、停判

`prepare`（tank.py:408-412）在 Owenheal 没死、没有位置时用 `setdefault` 记第一轮的时间，读到、死了、不在记录里就清掉。第二遍（`decide/runner.py:311-348`）用同一个 `now0` 重跑，`setdefault` 不改值，第二个动作没发时恢复内存也只是恢复成同一个值，没有影响。守护重启后内存是空的，计时从 0 开始，最坏多等 10 秒，偏保守。

停判轮次有问题（确认，内存模拟）。门禁里数据过期、旧脚本在跑、飞行、船上、没有位置这几种停判都保留内存（`decide/gate.py:46-49、52-56、72-91`，`runner.py:163-164`），这些轮次 `prepare` 不跑，时间戳留在原处。模拟：t=1000 时 Owenheal 读不到一轮，记下时间戳；坦克随后飞行 30 轮；落地后 Owenheal 又读不到，锁定 A 在 18 码外打 Owenfrost。结果是 `coming` 2 轮、`other_wait` 4 轮、第 7 轮 attack，没有 `healer_far` 的 10 秒等待，因为 `healer_unread_s` 算成了 31 秒。要同时满足"停判前最后一轮读不到"和"恢复后第一轮又读不到"才会出现，影响是少等 10 秒，所以定为低。修法见 Issues 第 3 条。

## 撤退里的 3 秒等待和名单

等待只在 `st["to"]` 已经设好、`stuck_target` 返回 `unread` 时发生（shared.py:725-726），从第一轮读不到算起 2.5 秒内返回 None，树走 `R_retreat/hold`，没有第一个动作，也就不跑第二遍。这几轮服务器继续执行上一次发向 Owenheal 上次位置的 move_to。坦克真正站着不动只有两种情况：已经到了那个位置 4 码内（读得到时也是 HOLD），或者朝 Owenheal 的这段也被判卡住（读得到时也要等 `STUCK_SKIP_S`）。差别只在 Owenheal 这 3 秒里走开时，坦克要等读到它才重发，最多晚约 2.5 秒。第 4 轮记 `stuck_to_end(why=unread)`、清掉 `unread_t`，从站的地方接着走来路；中途读到一轮就清掉 `unread_t`，下一次读不到重新计（test_retreat.py:243 断言了这一点）。名单来自模块 2 开撤那一轮（common/retreat.py:214-216、270-274），整次撤退不变，`not_in_retreat` 不会在中途冒出来顶掉 `unread` 的等待。

判卡住那一轮如果 Owenheal 正好读不到，坦克不等，直接跳点（`stuck_skip`，`not_to.why = "unread"`）；下一段再卡住时会重新检查，最多损失一段。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py`：`STUCK_TO_MAX_YD`、`STUCK_TO_UNREAD_S`；`stuck_target` 返回 (位置, 原因) 并检查名单和距离；`debuffs`、`stuck_facts`；`r_to_member(c, st, pos)` 和 `stuck_to_arrived`；`r_walk` 的读不到等待、`stuck_to_end` 的 `why`、`stuck_skip` 的 `not_to`、`leg_t` / `leg_from`；模块说明。
- `decide/trees/tank.py`（CRLF）：`HEALER_UNREAD_S`、`healer_unread_s`，`prepare` 维护 `healer_unread_t`、战斗结束清 `attack_stale`；`end_lock` 记旧命令；`on_lock`、`taunt`、`attack` 认旧命令；`learn` 清除；`healer_far` 加飞行 / 船上和读不到上限；模块说明。
- `decide/tests/test_tank.py`：`FarLock` 6 个新用例。
- `decide/tests/test_retreat.py`：`StuckTo.stuck(second=)`、`switched`，7 个新用例。
- `heal-guard-app/renderer/renderer.js`：`STUCK_TO_WHY`、`stuckFacts`，`stuck_skip` / `stuck_to` / `stuck_to_arrived` / `stuck_to_end` 文案。
- `heal-guard-app/test/check.js`：上面四种文案的检查。
- `decide/README.md`（CRLF）、`决策树/Owentank-坦克-决策树.md`：撤退、`healer_far`、旧命令（只在 README）和日志表。
- `reviews/review-tank-healer-reach-20261208.md`：第一轮审查。

完整 diff：`git diff e341faa..c4bb020`（在 `C:\Users\Administrator\Desktop\wow-tank-reach`）。

</details>

**Verdict**: NEEDS_CHANGES
