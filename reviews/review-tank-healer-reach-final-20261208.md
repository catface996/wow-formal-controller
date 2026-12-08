# 坦克离治疗 30 码：复审第 1、3、5 条的修复

审查对象：worktree `wow-tank-reach`，分支 `tank-healer-reach`，只看 `git diff c4bb020..b7d6a33`（一个提交），对照 `reviews/review-tank-healer-reach-followup-20261208.md`（c4bb020，NEEDS_CHANGES，5 条）。第 2、4 条按提交说明交给 Supervisor，这里不再评。

提交改了三处。`update_lock` 不再把旧攻击命令（`attack_stale`，`end_lock` 记的）所在的怪当作首个锁定，交给 `pick_lock` 选。`prepare` 每轮记下 `healer_check_t`，Owenheal 读不到的计时 `healer_unread_t` 只在相邻两轮相隔不超过 `HEALER_CHECK_GAP_S`（2 秒）时累计，否则从这一轮重新算。坦克决策树文档第 48 行写了旧命令，控制台 `stuck_to_arrived` 改成"撤退第 N 秒"。`decide/tests` 677 个全过，两个新测试在 c4bb020 的 tank.py 上都不过（已验证），tank.py 的 CRLF 保持不变。

Watch for：2 秒的间隔比采集器超时轮的间隔短。Owenheal 的读超时时，采集器那一轮要等满 2 秒的截止时间，坦克的两轮相隔约 2.75 秒，计时每遇到一次超时轮就被重置，10 秒上限永远到不了，坦克一直原地等（确认，代码加内存模拟）。这正是 `HEALER_UNREAD_S` 要处理的"掉线 / 卡住"情形。另外，旧命令的怪贴身打坦克、6–10 码外有一只更好杀的怪时，现在锁远的那只，坦克约 6 秒不动手（确认，内存模拟；开打时还没打过任何怪也是这样，属于较早的规则组合）。

**Verdict**: NEEDS_CHANGES

## High-level view

第 1 条的目标做到了：40 码外的旧命令怪不再抢首个锁定。排除只作用于"这一轮开始时没有锁定"的首选，锁定建立后照旧保持，不会来回换；旧命令的怪单独回来或者它最好杀时仍被选中，重发一次 attack。结果变坏的只有一种：10 码内另一只怪的"血量 % × 品级系数"更小、又在 6 码近战距离外，它要先过远处目标决策表，贴身打坦克的旧命令怪这段时间没人管。

第 3 条处理了它要处理的停判。飞行、船上、数据过期等轮次不跑 `prepare`，恢复后第一轮间隔大于 2 秒，计时重新开始；第二遍用同一个 `now`，间隔为 0，不受影响；守护重启后内存为空，从 0 开始，和修复前相同。问题在阈值：采集器有成员超时时一轮最多等 2 秒，这一轮比上一轮晚约 2.75 秒写出，而读超时正是 Owenheal 读不到的原因之一（门禁说明把"超时、加载中"列为角色读不到的原因，decide/gate.py:15）。于是在这种情形下 c4bb020 为第一轮第 6 条加的 10 秒上限失效。阈值放到约 4 秒，或改按采集轮序号判断，就能解决。

第 5 条只做了一部分。控制台文案和第 48 行的文档写得对，但 `decide/README.md`、tank.py 模块说明和决策树表格里"首个锁定""攻击已挂在锁定上"的说法没改，2 秒的新规则也没写进文档；上一轮第 5 条里"再次切到 `stuck_to` 时清掉 `arrived`"没做，提交说明也没提。

<details>
<summary>Issues (4)</summary>

1. **采集超时轮让读不到的计时清零**（中，确认）— `decide/trees/tank.py:162、411-419`；轮次间隔来自 `collector/runner.py:36、90、92-93、419`。Owenheal 的读超时时，坦克两轮相隔约 2.75 秒，`healer_unread_t` 反复重置，`healer_far`（tank.py:656）一直成立，坦克永远原地等。修法：`HEALER_CHECK_GAP_S` 提到约 4 秒，在注释里写明推算（截止 2 秒 + 周期 1 秒，约 2.8 秒）；或改成比较 `c.info["source"]["seq"]`，跳号才算有轮次被跳过。补一条测试：轮间隔 2.75 / 0.55 秒交替、Owenheal 读不到，约 10 秒后出现 `("other_wait", "attack")`；第 914 行的测试可改成真的跑几轮 `flying` 让门禁拦住。
2. **旧命令的怪贴身时输给 6–10 码外更好杀的怪**（低，确认）— `decide/trees/tank.py:370-372`，加上 `pick_lock`（tank.py:320，10 码）和远处目标决策表（6 码外）。A（旧命令）在 3 码打坦克，B 在 9 码打 Owenfrost、血更少：锁 B，坦克 6 轮不动手，第 7 轮才 attack B；c4bb020 当轮 attack A。修法：旧命令的怪在 `TAUNT_REACH_YD` 内时保留首选权，补一条用例；或者把这个例子并进上一轮第 2 条，请 Supervisor 一起定。
3. **文档没写新规则**（低，确认）— `decide/README.md:311、333`，`decide/trees/tank.py:51、63-64`，`决策树/Owentank-坦克-决策树.md:95、96、100、101、111、139-153`。修法：写明旧命令的怪不当首个锁定；表格条件里注明旧命令不算"已挂在锁定上"；写明读不到的计时遇到被跳过的轮次重新算，常量表加 `HEALER_CHECK_GAP_S`。
4. **arrived 不复位没处理**（低，确认）— `decide/trees/shared.py:694-696、745`。同一次撤退里第二次切到 `stuck_to` 再走到 Owenheal 身边时没有 `stuck_to_arrived` 行。修法：设 `st["to"]` 时 `st.pop("arrived", None)` 并补测试，或在提交说明 / AgentIssue 里写明这一项留着。

</details>

<details>
<summary>Details</summary>

## Owenheal 读超时，计时每遇到一次超时轮就清零

`prepare`（tank.py:411-419）每轮先取上一轮的 `healer_check_t` 再写入当前时间，Owenheal 读不到且两轮相隔超过 `HEALER_CHECK_GAP_S`（tank.py:162，2 秒）就把 `healer_unread_t` 设为当前轮：

```python
h, last = c.members.get(HEALER), m.get("healer_check_t")
m["healer_check_t"] = c.now
if isinstance(h, dict) and h.get("state") not in ("dead", "ghost") and not h.get("pos"):
    if last is None or c.now - last > HEALER_CHECK_GAP_S:
        m["healer_unread_t"] = c.now
```

守护的轮次跟着采集器走（poll_s 1 秒）。采集器一轮等所有成员回话，最多等 `max(DEADLINE_MIN_S, DEADLINE_ROUNDS × poll_s)` = 2 秒（collector/runner.py:92-93、419），模块说明写着"a timed-out round is 2.3 s"（runner.py:36）。下一轮在 `max(开始 + 1 秒, 现在 + MIN_GAP_S 0.3 秒)` 开始（runner.py:90、577-583）。一次读最多等 2.5 秒（collector/mcp.py:16），还没读完的成员下一轮不再发、也不等（runner.py:404-408）。Owenheal 的读超时时，时间线大致是：

```
采集轮  开始     Owenheal              写出 / 坦克这一轮   与坦克上一轮相隔
k-1     t0-1     正常                  t0-0.7              -
k       t0       超时，等满 2 秒        t0+2.06             2.76 s  -> 重置
k+1     t0+2.3   上次还没读完，不等     t0+2.6              0.54 s
k+2     t0+3.3   重发，又超时           t0+5.36             2.76 s  -> 重置
```

这几轮里 Owenheal 都是 `ok: false`，`state` 为 unreadable，`pos` 为空（common/indicators.py:11-12、28），坦克的门禁不拦（记录年龄约 2 秒，过期要 3 秒）。计时每遇到一次超时轮就重新开始，`healer_unread_s` 不超过约 2.5 秒，`healer_far`（tank.py:656）一直成立。

用 `test_tank.Sim` 在内存里跑（确认）：A 在 18 码打 Owenfrost，Owenheal 一直 `ok: false`。轮间隔都是 1 秒时第 10 秒 `other_wait` 发 attack（与 test_tank.py:856 一致）；间隔交替 2.75 / 0.55 秒时跑 40 秒、25 轮，只有 `coming` 和 `healer_far`，一次 attack 都没有，`healer_unread_s` 最大 0.55 秒；交替 0.55 / 1 / 1 / 2.75 秒时最大 2.55 秒，同样不动。把 `HEALER_CHECK_GAP_S` 临时设成 4 秒，2.75 / 0.55 的节奏下第 9.9 秒发 attack。

连接被拒、或很快返回错误时，采集轮仍是 1 秒，计时正常，所以出问题的只有"读超时"这一种读不到。今天的采集日志（`wow-formal-control/logs/collector.jsonl`，1146 分钟）只有 00:03:04 这一分钟有超时（30 次，五个人一起），`round_ms_max` 2001，和上面的推算一致；没有只有 Owenheal 超时的一段，实际多常见不知道。一轮慢过约 1.25 秒也会重置一次（今天有 6 分钟的 `round_ms_max` 超过 1240 毫秒），偶尔出现只是多等几秒。

阈值要大于不停判时可能出现的最长间隔：截止 2 秒 + 周期 1 秒 − 正常一轮约 0.25 秒，约 2.8 秒。设成 4 秒不影响第 3 条要的效果（飞行这类停判动辄几十秒），代价是 1–3 秒的短暂停判（一轮过期、一轮读不到自己的位置）不再触发重置，最多早几秒解除等待。比较 `c.info["source"]["seq"]` 更准：采集轮序号跳了不止 1 才算有轮次被跳过，和轮次快慢无关（要先确认模块 2 每个采集轮都写一次守护文件）。现有第 914 行的测试是直接改 `memory["healer_check_t"]` 来模拟停判，没有走门禁。

## 旧命令的怪贴身时，坦克锁 9 码外更好杀的那只

tank.py:370-372 去掉了旧命令的首选权。`pick_lock`（tank.py:320）在坦克 10 码内（`EASY_PICK_YD`）选"血量 % × 品级系数"最小的，而近战距离是 6 码（`TAUNT_REACH_YD`，tank.py:150）。选中的怪在 6–10 码之间时，它是"远处的锁定"，要先过远处目标决策表。

内存模拟（确认）：A 在 3 码被攻击，退到 12 码，从所有人视野消失 5 轮，以 `gone` 结束，旧命令挂在 A 上；之后 A 回到 3 码打坦克（100%），B 在 9 码打 Owenfrost（90%）。b7d6a33 锁定 B，9 轮依次是 `coming` 2 轮、`other_wait` 4 轮不动，第 7 轮 attack B，然后 `chase`。这 6 轮里坦克不放仇恨技能；服务器是否还在对 A 自动攻击，要看旧命令是否仍然有效，日志里确认不了。c4bb020 同样的输入锁定 A，当轮 attack A，之后每两轮一个仇恨技能。

同样两只怪在开打时出现、坦克还没打过任何一只时，现在的代码也是锁 B、等 6 轮（模拟结果相同），这是 2026-12-05 的选怪规则（10 码）和 2026-12-07 的远处目标决策表（6 码外）合起来的结果，和上一轮第 2 条（`healer_far` 原地等时身边的怪打坦克）同属"锁定在远处，身边的怪没人管"。本提交让旧命令的怪也落进这一类，只在 10 码内另有一只更好杀、又在 6 码外时发生；A 单独回来或者 A 更好杀时，模拟里仍然锁 A、重发 attack、下一轮清掉 `attack_stale`。所以定为低。

一种改法是旧命令的怪在坦克 6 码内时保留首选权，只在它在近战距离外时交给 `pick_lock`，第 898 行的测试（A 在 40 码）仍然成立：

```python
x = next((y for y in cands if y["id"] == cur and not lk
          and (m.get("attack_stale") != cur or dist(y["pos"], me) <= TAUNT_REACH_YD)), None)
```

## 文档和第 5 条剩下的部分

旧命令的怪不当首个锁定，只写在决策树文档第 48 行。`decide/README.md:311` 仍是"开打时坦克已经在打其中一只，就先锁它"，tank.py 模块说明 63-64 行仍是"The first lock of a fight is the mob the tank already attacks"。决策树表格 5.5 / 5.6 / 5.10 / 5.11 行（第 95、96、100、101 行）的条件仍写"attack 已受理""攻击已挂在锁定上""还没挂在它上面"，没注明旧命令不算；这几行是上一轮第 5 条点名的位置。

2 秒的新规则只在 tank.py:162 和 415 行的注释里。决策树文档 `healer_far` 行（第 111 行）、`decide/README.md:333`、tank.py 模块说明第 51 行都只写"最多 10 秒"，没写"中间有轮次被跳过就重新算"；决策树文档的常量表（第 139-153 行）没有 `HEALER_CHECK_GAP_S`。

控制台文案"走到 Owenheal 身边了（撤退第 9.5 秒…）"（heal-guard-app/renderer/renderer.js:228，检查 check.js:401-402）和数据一致：`after_s` 是 `c.now − st["t0"]`（decide/trees/shared.py:696），`t0` 是这次撤退的走路状态建立的那一轮（shared.py:717）。`check.js` 278 过、3 不过，不过的 3 个和上一轮一样是 worktree 里没有 `logs/`。

上一轮第 5 条的第三部分没做：shared.py:745 设 `st["to"]` 时不清 `arrived`，同一次撤退里第二次切到 `stuck_to` 再走到 Owenheal 身边时没有 `stuck_to_arrived` 行（shared.py:694-696）。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py`（CRLF）：`HEALER_CHECK_GAP_S`；`update_lock` 首个锁定排除旧命令；`prepare` 记 `healer_check_t`、按间隔重置 `healer_unread_t`。
- `decide/tests/test_tank.py`：`FarLock` 两个新用例（第 898 行旧命令不抢首个锁定，第 914 行停判后重新计时）。
- `决策树/Owentank-坦克-决策树.md`：第 48 行选新锁定一段加旧命令。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`stuck_to_arrived` 文案改成"撤退第 N 秒"。
- `reviews/review-tank-healer-reach-followup-20261208.md`：上一轮复审。

完整 diff：`git diff c4bb020..b7d6a33`（在 `C:\Users\Administrator\Desktop\wow-tank-reach`）。

</details>

**Verdict**: NEEDS_CHANGES
