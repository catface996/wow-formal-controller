# 坦克 G2 修正轮（eaa186f）复审：拉长的一轮修好了，紧跟着的 0.55 秒那一轮仍只按 0.55 秒量

eaa186f 修的是首轮评审（`reviews/review-tank-g2-merge-20261208.md`，7d9e1f4，NEEDS_CHANGES）的四条。`coming()` 在 2 秒窗口里没有点、上一个点又在 `WATCH_GAP_S`（4 秒）以内时，从上一个点量锁定靠近了多少；观察开始得比当前锁定的 `t0` 早，就重新看满 2 秒；两份文档写明副本里 G2 不看 30 码、`heal_reach` 上线前要问用户，删掉了 4 秒重看的柱子例子，常量表补上了 `WATCH_GAP_S`。首轮第 2、3、4 条已修好，第 1、2 条列出的 Sim 场景现在都等怪过来。第 1 条只修好一半：采集器每拉长一轮（2.75 秒），紧接着就是一轮 0.55 秒，这一轮窗口里还有 0.55 秒前的点，回退不触发，锁定每秒要靠近 2.7 码以上才算"在过来"，每秒 2.5 码走近的锁定在 3.3 秒、37 码外被 G2 走上去；拉长那一轮的门槛又没有按跨度折算，大陆上每秒漂近 0.55–0.75 码的锁定在读超时期间一直清零 4 秒计时。正面跑来的怪（每秒 7 码上下）不受影响，读超时本身也少，所以定为低。decide 测试 883 条通过。

**Watch for**：(1) 读超时期间 `coming()` 的量法随轮次长短变化：0.55 秒那一轮把每秒靠近 0.75–2.7 码的锁定判成"不在过来"，副本里 G2、大陆上 `on_healer` 当轮走上去；2.75 秒那一轮每秒 0.55 码就算"在过来"，大陆上 `other_wait` 的 4 秒每 3.3 秒被清零一次（低，confirmed，Sim）；(2) 锁定在羊的最后 2 秒里被重新锁上时，2 秒重看看的是一只不动的羊，羊醒的那一轮怪还没走出 1.5 码，G2 就走过去（低，confirmed，Sim；首次锁定原来就这样，对重锁这次是改进）；(3) README 第 11 条第 1 行留着半句旧文本，把"中间换过锁定"说成 4 秒门槛的例子，`tank.py:191` 的注释也是（低，confirmed）；(4) `WATCH_GAP_S` 取 3.5 秒到无穷大测试都通过，4 秒的上限没有钉住；拉长轮次的新测试用每秒 4 码，测不到 (1)（低，confirmed，变异）。

**Verdict**: APPROVED

## High-level view

首轮四条：第 1 条部分修好，拉长的那一轮、柱子后面回来的那一轮都从上一个点量起了，拉长那一轮后面紧跟的 0.55 秒那一轮没有覆盖。第 2 条修好，A→B→A（B 活 2 轮或 3 轮）和跨战斗停 2 轮都重新看满 2 秒，等到怪进近战距离。第 3 条按"写进文档、上线前问用户"修好，代码和 `test_healer_far_is_not_used_in_an_instance`（副本里走向离治疗 33 码的锁定）都没动。第 4 条修好。

回退只在窗口完全空的时候触发，而读超时期间每个 2.75 秒的轮次后面都紧跟一个 0.55 秒的轮次。同一个 1.5 码门槛，按 2 秒量是每秒 0.75 码，按 0.55 秒量是每秒 2.7 码，按 2.75 秒量是每秒 0.55 码，同一只怪隔一轮就换一种判法。窗口里最早的点不到 1 秒时也往前取一个点、门槛按跨度折算，在副本里试过：883 条全过，交替轮次和每轮 1 秒的判断一致。

按 `t0` 重看在换锁、`take_near`、柱子、背靠背的战斗这些路径上没有误触发或漏触发。它在大陆上同样生效（第 4、8 行写了）：重新锁上的怪打 Owenheal 时，要先看满 2 秒才 `on_healer`，和新锁定一样；`next_in_fight` 排在 `coming` 前面，不受影响。`heal_reach`、`near_mob_over_far_lock` 开着时，被 `take_near` 换下的远处锁定再被锁上也会重看，那时 `healer_far` 本来就让坦克在等。

羊的最后 2 秒（`SHEEP_REENGAGE_S`）里锁定可以被重新锁上，2 秒重看正好落在这段时间里，看的是一只站着不动的羊；羊醒的那一轮怪如果还没走出 1.5 码，G2 就走过去。线上（ccd147c）同样的重锁当轮就走向那只羊，首次锁定这样一只羊时两个版本一样。

文档里剩一处措辞（README 第 1 行的半句旧文本、`tank.py:191` 注释）。测试没钉住 0.55 秒那一轮和 `WATCH_GAP_S` 的上限。

<details>
<summary>Issues (4)</summary>

1. **读超时交替轮次的跨度和门槛不配**（低，confirmed）— `decide/trees/tank.py:434-444`。场景：地图 34，Owenheal 读超时，决策间隔 2.75 / 0.55 秒交替，锁定打 Owenfrost、从 45 码以每秒 2.5 码走近；3.3 秒那一轮只按 0.55 秒量（1.4 码 < 1.5），G2 在 36.8 码外 attack（每轮 1 秒时一直等）；大陆上同样的锁定打 Owenheal 时走 `on_healer`；大陆上每秒漂近 0.6 码的锁定 `coming` / `other_wait` 交替，4 秒计时一直被清零（ccd147c 在 6.6 秒 attack）。修法：窗口里最早的点不到 `COMING_WINDOW_S / 2` 时也取窗口外、`WATCH_GAP_S` 内最近的点，门槛按跨度折算（代码见详情，副本里 883 条通过）；拉长轮次测试改成每秒 2.5 码，再加一条大陆上漂近 0.6 码的交替测试。
2. **羊的最后 2 秒里重锁**（低，confirmed）— `decide/trees/tank.py:426-433`、`:241-245`。场景：A 在 30 码外打 Owenfrost，看一轮后被羊到 3.9 秒；B 1 秒锁上、2 秒死；A 被锁回，2、3 秒看的是不动的羊，3.9 秒醒来每秒 7 码跑近，4 秒那一轮只走了 0.7 码，G2 attack。修法（可选，首次锁定原来就这样）：锁定在 `asleep(c)` 里时每轮重设 `first_seen`，2 秒从羊醒那一轮算起；或者在文档里记为已知限制。
3. **README 第 1 行的旧半句和常量注释**（低，confirmed）— `decide/README.md:396`、`decide/trees/tank.py:191`。README 括号后面多出"比如上一场战斗、或中间换过锁定"，把换锁说成 4 秒门槛的例子；`tank.py:191` 仍说 `WATCH_GAP_S` 管 "another lock meanwhile"。修法：删掉那半句（角色文档 `决策树/Owentank-坦克-决策树.md:108` 已经没有）；注释改成"同一只锁定这么久没被看（比如没有目标）；换锁和上一场战斗看 lock t0"。修第 1 条时，两份文档里的"读超时拉长的一轮"改成"拉长的一轮和紧跟的一轮"。
4. **`WATCH_GAP_S` 的上限没有测试**（低，confirmed）— `decide/tests/test_tank.py:742-800`。`WATCH_GAP_S` 取 3.5、5、6、10 秒或无穷大，tank 和 npc_mobs 测试都通过。它现在只管同一只锁定很久没进 `coming()`：副本里锁定没有目标 5 轮后又打 Owenheal，4 秒时先看 2 秒再 attack，无穷大时当轮 attack。修法：加这样一条测试，或者在常量表写明它只管这一种情形。

</details>

<details>
<summary>Details</summary>

复现都在仓库外做：`git archive` 把 eaa186f 和 ccd147c 解到 `%TEMP%\2\g2fu\`，用 `decide/tests/test_tank.py` 的 `Sim` 跑；变异和修法也只在那里的副本里试。没有连线上服务器。

### 读超时期间的两种轮次

```python
    old = [(t, p) for t, p in track.get(x["id"], []) if now - t <= COMING_WINDOW_S]
    if not old and seen and now - seen[-1][0] <= WATCH_GAP_S:   # 只在窗口完全空时
        old = [seen[-1]]
    hist = old + [(now, here)]
    gain = dist(hist[0][1], me[:2]) - dist(here, me[:2])        # 0.55 秒那一轮：hist[0] 是 0.55 秒前的点
    ...
    c.flags["coming"] = (fresh or gain >= COMING_MIN_YD, gain)  # 跨度 0.55 秒还是 2.75 秒，都是 1.5 码
```

`decide/trees/tank.py:434-444`。0.55 秒那一轮来自采集器的调度：截止时间 2 秒（`collector/runner.py:94`、`:424`），读取还没结束的角色这一轮不再发（`:410`），下一轮最早在上一轮结束 0.3 秒后开始（`:585`，`MIN_GAP_S`）。超时那一轮在开始后 2 秒写记录；下一轮 0.3 秒后开始，卡住的角色不发，其余四个 0.25 秒左右回来；再下一轮又发给卡住的角色、又超时。守护收到记录就决策，决策间隔就是 2.75 / 0.55 交替，和 main 的 `test_owenheal_reads_timing_out_still_reach_the_10_s` 用的一样。

Sim（时间是距第一轮的秒数，括号里是锁定离坦克的码数）：

```
地图 34，2.75 / 0.55 秒交替，锁定打 Owenfrost，从 45 码走近
  每秒 4 / 3 码    eaa186f 一直 in_instance              ccd147c 2.75 秒 attack
  每秒 2.7 码      eaa186f 3.3 秒 attack（36.1）         ccd147c 2.75 秒 attack（37.6）
  每秒 2.5 码      eaa186f 3.3 秒 attack（36.8）         ccd147c 2.75 秒 attack（38.1）
  每秒 2.0 码      eaa186f 3.3 秒 attack（38.4）         ccd147c 2.75 秒 attack（39.5）
  每秒 1.0 码，从 30 码   eaa186f 3.3 秒 attack（26.7）
  每轮 1 秒，每秒 2.5 / 2.0 码：两个版本都一直 in_instance
地图 0，锁定打 Owenheal，2.75 / 0.55，每秒 2.5 / 2.0 码
  eaa186f 3.3 秒 on_healer→attack                       ccd147c 2.75 秒 on_healer→attack
地图 0，锁定打 Owenfrost，从 25 码每秒漂近 0.6 码
  每轮 1 秒          两个版本都在 6 秒 other_wait→attack
  2.75 / 0.55 交替   eaa186f coming / other_wait 交替，16 秒内没有 attack   ccd147c 6.6 秒 attack
```

修复让每秒 3 码以上的锁定在交替轮次里也被等着，这是首轮第 1 条的主要场景（每轮 1 秒里只拉长一轮、每秒 3 码走近的场景也一直 `in_instance`）。剩下两处都出在跨度和门槛不配：0.55 秒那一轮的门槛相当于每秒 2.7 码，比每轮 1 秒时（每秒 0.75–1.5 码，看轮次准不准）严；2.75 秒那一轮相当于每秒 0.55 码，比它宽。正面跑向坦克的怪按跑速每秒 7 码上下，0.55 秒也有 3.9 码，不受影响。受影响的是径向速度在每秒 0.75–2.7 码之间的锁定（走得慢，或者斜着去追站在坦克侧面的队员），读超时期间每 3.3 秒就有一次被判"不在过来"，副本里 G2 当轮 attack；还有大陆上每秒漂近 0.55–0.75 码的锁定，`other_wait` 的计时每次在拉长那一轮被 `hold_restart_wait` 清零，读超时持续多久坦克就站多久，这一处是这次新出现的。读超时本身少，首轮评审查到 12-08 全天 30 次，都在 00:03Z 那一分钟里，所以定为低。文档和提交说明写的"读超时拉长的一轮……从上次看到它的位置量"只对拉长那一轮成立。

修法：窗口里最早的点不到 1 秒时也往前取一个点，门槛按跨度折算。

```python
    pts = track.get(x["id"], [])
    old = [(t, p) for t, p in pts if now - t <= COMING_WINDOW_S]
    if not old or now - old[0][0] < COMING_WINDOW_S / 2:
        # a stretched round (~2.75 s), the short one after it (~0.55 s), a short pillar: from the point before
        old = [(t, p) for t, p in pts if COMING_WINDOW_S < now - t <= WATCH_GAP_S][-1:] + old
    hist = old + [(now, here)]
    ...
    need = COMING_MIN_YD * max(1.0, (now - hist[0][0]) / COMING_WINDOW_S)   # the same yd/s over a longer span
    c.flags["coming"] = (fresh or gain >= need, gain)
```

每轮 1 秒时窗口里最早的点在 1–2 秒前，两处改动都不起作用。0.55 秒那一轮从 3.3 秒前的点量，拉长那一轮已经把这个点存进了 `track`。在副本里试过：decide 883 条通过；上表副本里每秒 1.0–2.7 码的场景都一直 `in_instance`，大陆上打 Owenheal 的一直 `coming`，漂近 0.6 码的在 6.6 秒 `other_wait→attack`；站着不动的锁定照样在 2.75 秒被 G2 走上去，main 的读超时测试照样走到 `other_wait`。新测试应当用每秒 2.5 码走近的锁定和 2.75 / 0.55 交替的轮次，要求它进近战距离前一直是 `in_instance`。

### 按锁定 `t0` 重看：换锁、背靠背的战斗、大陆上的行

```python
    lock_t0 = (m.get("lock") or {}).get("t0", -math.inf)
    if not seen or now - seen[-1][0] > WATCH_GAP_S or first.get(x["id"], -math.inf) < lock_t0:
```

`tank.py:426-433`。`m["lock"]` 只在 `update_lock` 锁上新目标（`:408`）和 `take_near`（`:739`）时重建；柱子后面的 `kept_out_of_view`（`:380`）留着原来的 `t0`，柱子走回退那条路。锁定以 `controlled`、`fled`、`not_fighting` 结束的那一轮，同一只进不了候选（羊不可用；在逃和不打人的没有目标，记录里 `attacking` 跟着目标走），所以没有"结束又锁回、每轮重看"的循环。`fight_over` 在 `prepare` 里结束锁定（`:474`），下一场的锁定有新的 `t0`，背靠背的战斗不再靠 4 秒计时。

Sim 里首轮第 2 条的场景都修好了：A→B→A 时 B 活 2 轮或 3 轮（中断 3 秒或正好 4 秒），A 从 30 码以每秒 3 码走近，eaa186f 一直 `in_instance`，ccd147c 在 A 回来的第一轮 attack；跨战斗时 A 停 2 轮后被重拉，eaa186f 一直 `in_instance`，ccd147c 第一轮 attack。

`coming` 和 `other_wait` 只在大陆上走得到，重看在大陆上的效果是：重新锁上的锁定先看满 2 秒，`on_healer` 和 `other_wait` 的 4 秒都从那时算起，和新锁定一致，第 4、8 行也写了。Sim：地图 0，A 在 20 码外打 Owenheal，被羊后锁 B，B 被凿击，A 在羊的最后 2 秒被锁回，ccd147c 锁回后第一轮就 `on_healer`，eaa186f 晚 2 秒。

### 羊的最后 2 秒里重锁

`usable`（`tank.py:241-245`）让羊在最后 2 秒里重新算作能锁的怪。重锁的 2 秒观察正好和这 2 秒重合，观察期间羊不动，看完那一轮的判断只取决于羊醒后它走了多远：

```
地图 34，A 在 30 码外打 Owenfrost，0 秒锁上看一轮；1 秒被羊，锁 B（2 码，10% 血）；2 秒 B 死，A 还剩 1.9 秒，被锁回
  A 3.9 秒醒、每秒 7 码跑近   eaa186f 2、3 秒 in_instance，4 秒 A 只走了 0.7 码 → instance_on_member attack（29.3 码）
  A 3.5 秒醒                  eaa186f 4 秒走了 3.5 码 → 一直 in_instance
  两种                        ccd147c 2 秒 instance_on_member attack（A 还是羊）
首次锁定（B 先打着，A 在最后 2 秒里第一次被锁上），3.9 秒醒：两个版本都是 4 秒 attack
```

按每秒 7 码算，羊醒在那一轮之前不到 0.2 秒时会这样，约占五分之一；斜着走或慢的怪更多。这不是这次引入的，首次锁定一直这样，这次对重锁是改进。要补的话，可以让锁定在 `asleep(c)` 里时每轮重设 `first_seen`；或者在文档里记为已知限制。

### 文档和注释

README 第 11 条第 1 行（`decide/README.md:396`）现在是"隔了 4 秒以上没看它（`WATCH_GAP_S`）（上次看它在这次锁定开始之前，比如中间换过锁定，也重新看；隔得短……），比如上一场战斗、或中间换过锁定，就重新看满 2 秒"：括号后面留下了旧文本的半句，把"中间换过锁定"又当成 4 秒门槛的例子，括号套括号也难读。角色文档同一行（`决策树/Owentank-坦克-决策树.md:108`）没有那半句。`tank.py:191` 的常量注释还是 "not watched this long (an earlier fight, another lock meanwhile): watch it afresh"，可这两种情形现在都由 `t0` 管，`WATCH_GAP_S` 只剩同一只锁定很久没进 `coming()` 的情形。两个文件的行尾没变（README 555 处 CRLF、`tank.py` 870 处，都没有单独的 LF）。

### 测试和变异

提交说明里的变异都复现了：去掉回退，拉长轮次和柱子两条失败；去掉 `t0` 重看，A→B→A 那条失败；`WATCH_GAP_S` 改成 2 秒，柱子和 main 的读超时两条失败。另外 2.8 秒时柱子那条失败，`<` 改成 `<=` 有 25 条失败。

`test_a_stretched_round_measures_from_the_last_point`（`decide/tests/test_tank.py:756-773`）用每秒 4 码，0.55 秒那一轮靠 2.2 码就算"在过来"，测不到第一节的问题；改成每秒 2.5 码，eaa186f 会在 3.3 秒失败。`WATCH_GAP_S` 取 3.5、5、6、10 秒或无穷大，tank 和 npc_mobs 测试全部通过。Sim 里副本中一只锁定没有目标 5 轮（`instance_on_member` 在 `victim` 为空时不调 `coming()`）后又打 Owenheal，4 秒时先看 2 秒再 attack，无穷大时当轮 attack，这是 `WATCH_GAP_S` 现在唯一管的情形，没有测试。

Not tested：2.75 / 0.55 交替时每秒 0.75–2.7 码走近的锁定；交替时大陆上每秒漂近 0.55–0.75 码的锁定和 `other_wait`；同一只锁定 4 秒以上没进 `coming()` 后的重看；羊在最后 2 秒里被锁回、醒来那一轮的判断。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py`（CRLF）：`coming()` 按 `t0` 重看（`:426-433`），窗口空时从上一个点量（`:434-440`）。
- `decide/tests/test_tank.py`（LF）：`FarLock` 里三条新测试（`:756-800`）：拉长轮次、柱子后面回来（走近 / 站着）、A→B→A。
- `decide/README.md`（CRLF）：第 11 条第 1、4、7、8 行。
- `决策树/Owentank-坦克-决策树.md`（LF）：远处目标表第 1、4、7、8 行，常量表加 `WATCH_GAP_S`。

完整差异：`git diff ccd147c eaa186f`；首轮评审：`git show 7d9e1f4:reviews/review-tank-g2-merge-20261208.md`。

</details>

Verdict: APPROVED
