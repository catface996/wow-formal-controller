# 坦克 G2 上线（ccd147c）：合并修正 WATCH_GAP_S 4 秒在副本里把"正在走过来"判成"不过来"

ccd147c 把分支 `tank-g1-g2` 上评审过的 G2（8e9edd1）摘到 main 5ca1069，不带开关上线：副本里，远处锁定在打队员，看满 2 秒没朝坦克靠近 1.5 码，它 15 码内和直线路上都没有没开打的怪，坦克就 attack 过去。和分支相比，代码只多了一处合并修正：重看的门槛从 2 秒（`COMING_WINDOW_S`）改成 `WATCH_GAP_S` 4 秒，修好了 main 的读超时测试。main 新加的 `near_mob`、`healer_far`、`attack_stale` 和"读不到治疗"的计数都在开关后面，开关关着时不影响 G2。问题出在 4 秒门槛和 2 秒观察窗口之间：观察中断 2–4 秒时，窗口里只剩当轮一个点，`coming()` 判成"不在过来"，G2 就走向一只正在走过来的怪；分支上遇到这样的中断会重新看 2 秒。decide 测试 880 条全过，测试和文档两边的内容都没有丢。

**Watch for**：(1) 读超时把一轮拉长到 2.75 秒，或者锁定被柱子挡住 2–3 轮后回来，这时正在走过来的锁定会被 G2 当轮走上去（中，confirmed，Sim 复现；今天线上两种事件都出现过）；(2) "上一场战斗 / 中间换过锁定"只靠 4 秒计时判断，换锁后 4 秒内回到同一只，第一轮就走（低，confirmed）；(3) `heal_reach` 打开以后，副本里 G2 不看 30 码限制，`next_in_fight` 却看（低，confirmed）；(4) 文档仍拿"被柱子挡住"当 4 秒重看的例子，常量表里没有 `WATCH_GAP_S`（低，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

逐行对比两份补丁，`tank.py` 里 ccd147c 和 8e9edd1 只差 `WATCH_GAP_S` 那一处和措辞。G2 的测试原样带了过来，main 上 `test_tank.py` 的测试一个不少。开关关着时，main 新加的行影响不到 G2：`near_mob`、`healer_far` 排在 `in_instance` 后面，副本里走不到；`healer_far` 关着时恒为假，所以 `next_in_fight` 和分支上一样；`attack_stale` 只在 `heal_reach` 打开时写入；"读不到治疗"的计数只有 `healer_far` 用。线上行为就是 main 加分支上的 G2，差别全在 4 秒门槛上。

`coming()` 只用最近 2 秒内的位置算锁定靠近了多少。分支上任何超过 2 秒的中断都会从头再看 2 秒，所以窗口不会空。现在中断 2–4 秒时既不重看，窗口里又只剩当轮的点，靠近量恒为 0，结果是"不在过来"，而这正是 G2 在副本里走过去的条件。读超时拉长的一轮（2.75 秒）、锁定在柱子后面待 2–3 轮再出来，都正好落在这个区间；这两种事件发生在拉怪途中时，怪正朝队伍走。分支和 main 在这些情形都原地等；线上坦克会走上去，正是用户 12-06 "等怪自己过来，tank不要走上去"要防的。修法是窗口空了就从上一个点量起。

4 秒门槛也成了判断"上一场战斗 / 中间换过锁定"的唯一依据。比如羊或凿击期间坦克杀掉身边那只，4 秒内又锁回同一只；又比如战斗计时只停一轮就重拉同一只。这两种情形 G2 都在第一轮就走，首轮评审第 1 条在这个窄区间里又出现了。副本里的怪不脱战，跨战斗的情形很少，换锁更可能。改成看"这只锁定是不是在观察开始以后才锁上的"（`memory["lock"]["t0"]`），就不用靠计时。

`heal_reach` 打开以后，副本里能让坦克走过去的只有 G2，而它不看 30 码限制；大陆上同类的 `next_in_fight` 看。Supervisor 的 30 码规则字面写的是"大陆上"，所以这不算违反规则，但合并后的 `test_healer_far_is_not_used_in_an_instance` 把"副本里走向离治疗 33 码的锁定"写成了期望，用户没有对这一点表过态。

首轮评审第 2、4、5、6 条在 main 上照旧成立，文档写明留给用户定。复审第 1 条（副本兜底）的改动没有带过来，回归测试在。复审第 2 条（大陆上柱子挡 2 轮，攻击推迟 6 轮）被 4 秒门槛消掉了，现在和 main 一样第 6 轮 attack；但两份文档还在用"被柱子挡住"举重看的例子。`WATCH_GAP_S` 取 2.8 到 5.9 之间任何值，tank 和 npc_mobs 测试都通过：没有测试覆盖副本里中断 2–4 秒的情形。

<details>
<summary>Issues (4)</summary>

1. **中断 2–4 秒时只按一个点判断**（中，confirmed）— `decide/trees/tank.py:426-436`、`:794`。场景：地图 34，Owenheal 的读取超时，采集一轮相隔 2.75 / 0.55 秒；锁定在打 Owenfrost，从 45 码外以每秒 4 码跑近，2.75 秒时它在 34 码外、这一轮比上一轮近了 11 码，G2 发 attack 走上去（分支和 main 都等到它进 6 码）。被柱子挡 2 轮的锁定（每秒 2.5 码走近）在 15 码外重新出现时也一样。修法：窗口里没有点、上一个点又在 `WATCH_GAP_S` 内时，从上一个点量靠近量（代码见下）；加两条副本测试（拉长的轮次、柱子后面回来，都要一直 `in_instance` 到它进近战距离）。
2. **换锁 / 跨战斗只靠 4 秒计时重看**（低，confirmed）— `tank.py:426`。场景：A 在 30 码外打 Owenfrost，被看了一轮后被羊 2.5 秒；坦克锁上身边 30% 血的 B，两轮打死；A 醒来再成为锁定、正从 30 码走近，线上第一轮就 attack（分支看满 2 秒）。战斗计时只停一轮就重拉同一只时，中断正好 4.0 秒，结果相同。修法：观察开始早于这只锁定的 `t0` 时重看（`first.get(id, -inf) < memory["lock"]["t0"]`），`WATCH_GAP_S` 只管同一只锁定的长时间中断；加一条 A→B→A 的测试。
3. **`heal_reach` 打开后 G2 不看 30 码**（低，confirmed）— `tank.py:794` 对比 `:769`，`decide/tests/test_tank.py:931-936`，`decide/README.md:402`。场景：开关打开，副本里 Owenheal 在 (-15, 5)，锁定在 18 码外打 Owenfrost、离治疗 33 码，第 3 轮 G2 attack 过去。修法：在 README 第 11 条第 1、7 行和角色文档写明"副本里 G2 不受 30 码限制"，作为 `heal_reach` 上线时要问用户的一条；或者照 `next_in_fight` 给 `instance_on_member` 加 `and not healer_far(c)`。
4. **文档的柱子例子和常量表**（低，confirmed）— `decide/README.md:399`、`决策树/Owentank-坦克-决策树.md:111`、`:155`。锁定看不见超过 3 秒（`LOCK_GONE_S`）就结束，被柱子挡住的中断最长约 4 秒，不会触发 4 秒重看。修法：例子换成"上一场战斗、换过锁定后超过 4 秒"，常量表加 `WATCH_GAP_S`；第 1 行"这样的轮次不算断开"要等第 1 条修好以后才成立。

</details>

<details>
<summary>Details</summary>

复现都在仓库外做：用 `git archive` 把 ccd147c（线上）、8e9edd1（分支）、5ca1069（main）解到 `%TEMP%\2\g2review\` 下，用 `decide/tests/test_tank.py` 的 `Sim` 跑。修法也只在那里的副本里试过。线上日志只读：`wow-formal-control\logs\collector.jsonl` 和 `decide_Owentank.jsonl`，时间是 UTC。

### 中断 2–4 秒：观察窗口里只剩一个点

```python
    if not seen or now - seen[-1][0] > WATCH_GAP_S:          # 2-4 秒：不重看，first_seen 还是旧的
        first[x["id"]] = now
        stall.pop(x["id"], None)
    hist = [(t, p) for t, p in track.get(x["id"], []) if now - t <= COMING_WINDOW_S] + [(now, here)]
    gain = dist(hist[0][1], me[:2]) - dist(here, me[:2])      # 窗口空了：hist 只有当轮的点，gain = 0
    fresh = now - first[x["id"]] < PULL_WATCH_S               # 旧的 first_seen：不算刚开始看
```

只要上一个轨迹点在 2 到 4 秒之前，这一轮的结果就是"不在过来"，和怪怎么动无关。`instance_on_member`（`tank.py:794`）在锁定有目标、`walk_clear` 时把它当成走过去的条件。分支上中断超过 2 秒就重看，`fresh` 为真，所以不会这样判。合并修正为了让 main 的 `test_owenheal_reads_timing_out_still_reach_the_10_s`（大陆，一只站着不动的锁定）能走到 `other_wait`，把"一直在过来"换成了"每个这样的轮次都不在过来"；那条测试里怪站着不动，所以看不出差别。

Sim 复现（地图 34，锁定打 Owenfrost，周围没有闲怪；时间是距第一轮的秒数，后面是锁定离坦克的码数）：

```
采集轮次 2.75 / 0.55 秒（Owenheal 读超时），每秒 4 码从 45 码跑近
  线上   0.0 45 in_instance | 2.75 34 instance_on_member→attack | 之后 chase
  分支   0.0 … 9.35 7.6 都是 in_instance | 9.9 5.4 attack（进了近战距离）
  main   同分支
每轮 1 秒，第 4 轮拉长到 2.75 秒，每秒 3 码从 40 码走近
  线上   0-3 秒 in_instance | 5.75 22.8 instance_on_member→attack
  分支 / main   一直 in_instance
每轮 1 秒，每秒 2.5 码从 30 码走近，第 4、5 轮谁也看不见（lock_out_of_view）
  线上   6: 15 码 instance_on_member→attack
  分支   6-10 in_instance，它在 8 码停下 2 秒后 11: instance_on_member→attack
  main   一直 in_instance
```

两种触发事件今天线上都出现过。collector 今天的 1365 条分钟汇总里有 30 次读超时，全在 00:03Z 那一条里。坦克日志今天有 16 段 `lock_out_of_view`，其中 5 段结束后锁定仍在远处，有 2 段是 `far_lock/in_instance`（看不见那一行之后 4.0 秒、0.9 秒）。副本里一段停留多少次落进 2–4 秒、当时锁定是不是在走过来，日志里查不到，因为没有记录怪列表。后果是坦克迎着一只本来就会过来的怪往前走，第一个场景里从 34 码外就开始走。走得越远，`walk_clear` 查不到的东西（绕墙的那段路、谁也看不见的怪，首轮第 6 条）就越多。

大陆上，`coming` 行在拉长的一轮里也会判"不在过来"：同样的走近场景，锁定打 Owenheal 时，main 和线上都在 5.75 秒走 `on_healer` attack 过去（分支是 `coming`）。这在 main 上就有，不是这次引入的，下面的修法也会顺带改掉它。

修法：窗口空了、上一个点又不太旧时，从那个点量起。

```python
    old = track.get(x["id"], [])
    hist = [(t, p) for t, p in old if now - t <= COMING_WINDOW_S]
    if not hist and old and now - old[-1][0] <= WATCH_GAP_S:
        hist = [old[-1]]          # 拉长的一轮、柱子后面回来：从上一个点量
    hist += [(now, here)]
```

在副本里套上这几行：decide 880 条通过，`test_owenheal_reads_timing_out_still_reach_the_10_s` 仍然走到 `other_wait`（站着的怪，2.75 秒靠近 0 码）；上面三个场景都等到怪进近战距离，或停下 2 秒以后才走；大陆的 `on_healer` 场景变成 `coming`。代价是靠近量最多按 4 秒量，1.5 码的门槛相当于每秒 0.4 码，比原来宽；想保持原来的标准，可以把门槛按时间折算（`COMING_MIN_YD * 跨度 / COMING_WINDOW_S`）。同时要加两条副本测试：采集轮次 2.75 / 0.55 秒时一只走近的锁定，以及被柱子挡 2 轮后回来、仍在走近的锁定，两条都要求在它进近战距离前一直是 `in_instance`。

### 换锁和跨战斗只靠 4 秒计时

`tank.py:427-429` 的注释写的是"上一场战斗，或者中间换过锁定：重新看"，代码判断的却只是时间。分支上 2 秒的门槛把这两种情形几乎都盖住了，4 秒门槛留下一个窄区间：

```
A→B→A（地图 34）：0 秒 A 在 30 码外打 Owenfrost，锁定、看一轮；Owenfrost 羊 A 2.5 秒；
  1 秒锁 B（2 码外打坦克，30% 血）attack，2 秒 threat，B 死；3 秒 A 醒了再成为锁定，从 30 码走近
  线上   3: instance_on_member→attack A
  分支   3-6 in_instance（重新看）
  B 活 3 轮：线上 4 秒 attack（中断正好 4.0 秒，不大于 4），分支 in_instance
跨战斗：0 秒 A 在 18 码外打 Owenheal；1、2 秒它没有目标，坦克脱战；3 秒 B_out_of_combat；
  4 秒同一只 A 又被拉，从 40 码走近
  线上   4: instance_on_member→attack   分支   in_instance
  停 2 轮以上（5 秒、6 秒才重拉）：两边都重新看
```

`common/README.md:80` 写着 cmangos 在副本里不让怪脱战，所以副本里一场战斗基本是打完或团灭才结束，跨战斗的窄区间很难碰到。羊被打醒或凿击结束之前杀掉身边那只，再锁回原来那只，更容易落进 4 秒。醒来的锁定会去找它的目标；目标在坦克附近时它正在走过来，判断却和上一节一样只靠一个点。

修法：按事件重看，观察开始早于当前锁定的 `t0` 就重看。`m["lock"]["t0"]` 在 `update_lock` 和 `take_near` 锁上新目标时写入，被柱子挡住时不变。

```python
    if not seen or now - seen[-1][0] > WATCH_GAP_S \
            or first.get(x["id"], -math.inf) < (m.get("lock") or {}).get("t0", -math.inf):
```

在副本里和上一节的修法一起试过：decide 880 条通过，A→B→A 和跨战斗两个场景都重新看满 2 秒。战斗结束会结束锁定，下一场的锁定有新的 `t0`，所以不必另在 `prepare` 里清 `track` / `first_seen` / `stall`。要加一条 A→B→A 的测试（B 两轮内死掉）。现有的 `test_the_same_mob_pulled_in_the_next_fight_is_watched_afresh`（`test_tank.py:742`）停了 5 轮，中断 6 秒，`WATCH_GAP_S` 取 2.8–5.9 秒时它都通过，所以 4 秒这个值没有测试钉住。

### `heal_reach` 打开以后

开关打开后，副本里只有 G2 会让坦克走过去，它不调 `healer_far`（`tank.py:794`）；`next_in_fight` 在大陆上做同一件事（去打一只在打队员的锁定），会调（`tank.py:769`）。`test_healer_far_is_not_used_in_an_instance`（`test_tank.py:931-936`）在 main 上的意思是"副本里谁也不走，所以用不到 30 码"，合并后改成断言"第 3 轮 `instance_on_member` attack 一只离 Owenheal 33 码的锁定"。README 第 11 条第 7 行（`decide/README.md:402`）还写着"副本里第 1 条先成立，用不到这一条"，读起来像副本里第 1 行总是成立。`healer_far` 本身可以在任何地图上用（它检查治疗在不在同一张地图）。要不要在副本里也受 30 码限制，应当和 `heal_reach` 上线时的问题一起问用户；在那之前，文档里写明 G2 不受这个限制。线上开关关着，现在没有影响。

另一处开关打开后的变化：一只带旧命令（`attack_stale`）的锁定在副本里重新锁上时，现在先看 2 秒再由 G2 attack，main 上它会一直等到进近战距离。`near_mob` 排在 `in_instance` 之后，副本里仍然走不到。

### 早先两轮评审的未决项

首轮（`git show 899dfd9:reviews/review-tank-g1-g2-20261208.md`）：第 1 条（跨战斗残留）被计时重看修掉了，只剩上一节的窄区间。第 2 条（最近的锁定被闲怪挡住，另一只走得过去的怪没人接）在线上照旧：Sim 里 A 在 12 码外打治疗、身后 12 码有闲怪，B 在 14 码外打法师、周围干净，10 轮都是 `in_instance`，锁定一直是 A。第 4 条（字面 15 码）和第 5 条（锁定这一轮要有目标）由 `test_tank.py:696`、`:652` 钉成期望，第 6 条（只查直线）写在文档里，这三条都列为实现者自定。第 9 条（回放措辞）已经改成"按日志重建"。G1 的几条（第 3、7、8 条）不在这次改动里。

复审（`-followup-20261208.md`）：第 1 条的副本兜底没有带过来，`pick_lock` 和 main 一样，回归测试 `test_in_an_instance_a_mob_next_to_the_tank_stays_the_lock`（`test_tank.py:756`）在。第 2 条（大陆上柱子挡 2 轮，`other_wait` 从第 6 轮推到第 12 轮）：4 秒门槛下，挡 2 轮和 3 轮都不再重看，Sim 里线上和 main 一样第 6、7 轮 attack，分支是第 12、13 轮。可文档在第 2 条之后加的那句"被柱子挡住"留了下来（Issues 第 4 条）。

### 文档、测试的合并结果

README 第 11 条和角色文档的远处目标表都从 7 行变成 8 行，main 的 `near_mob`、`healer_far` 原文都在，"见第 6 条 / 不被第 6 条挡住"改成了第 7 条，分支第 1 行的原文只把 2 秒改成 4 秒、措辞改成上线。`decide/README.md`、`tank.py` 仍是 CRLF（README 555 处 CRLF，没有单独的 LF），其他文件是 LF。文档的问题只在 Issues 第 4 条那两处。分支的测试补丁和这次的测试补丁的差别只有：`test_healer_far_is_not_used_in_an_instance`（main 才有的测试）、行序测试（main 多了两行）和两处措辞。`test_npc_mobs.py:180` 改成先等 2 轮再 attack，"先进近战距离就在那里打"那一半保留了。在副本里跑 `check.js`：354 条通过（包括新的节点名检查），3 条失败，失败的都是要读线上日志的检查（副本里没有 `logs\`）。

### 测试覆盖

G2 的条件各有一条测试：看满 2 秒、施法怪、闲怪在锁定附近 / 路上 / 在坦克身后、羊、杀掉一只后、没有目标、跨战斗、贴身的锁定。还有 13:58 监狱的回放，以及去掉这一行的对照。main 的读超时测试钉住了"站着不动的锁定在拉长的轮次里也会走到 `other_wait`"。

Not tested：副本里一只正在走近的锁定碰上拉长的一轮（2.75 秒）；副本里被柱子挡 2–3 轮后回来、仍在走近的锁定；A→B→A 在 4 秒内回到同一只；中断正好 3–4 秒的跨战斗（现有测试是 6 秒，`WATCH_GAP_S` 2.8–5.9 秒都通过）；`heal_reach` 打开时副本里锁定离治疗超过 30 码，现在测试钉成会走过去，用户没有对此表态。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py`（CRLF）：`WATCH_GAP_S` 常量；`coming()` 在中断超过 4 秒时重看（重设 `first_seen`、清 `stall`）；`idle_near_lock` / `walk_clear` / `instance_on_member`；`FAR_LOCK` 第一行；模块说明和 `CONTINENTS` 注释。
- `decide/tests/test_tank.py`（LF）：`FarLock` 里 G2 的七条新测试、改过的 `in_instance` 测试和 `healer_far` 副本测试、行序；`Stockade20261208` 回放。
- `decide/tests/test_npc_mobs.py`（LF）：副本里先等 2 轮再 attack，原来钉的是等 3 轮。
- `decide/README.md`（CRLF）：第 11 条决策表加第 1 行，重新编号，第 4、8 行加 G2 的重看说明。
- `决策树/Owentank-坦克-决策树.md`（LF）：远处目标表同上，日志表的节点名。
- `heal-guard-app/renderer/renderer.js`：`instance_on_member: '副本里怪不过来：上前'`。
- `heal-guard-app/test/check.js`：这个节点名的显示检查。

完整差异：`git diff 5ca1069 ccd147c`；分支上的原提交：`git show 8e9edd1`。

</details>

Verdict: NEEDS_CHANGES
