# 小批次 3 审查：坐船的等船点、开船前检查船上的人、交通工具上掉气的日志（8d24529..e06e328）

审查范围：`git diff 8d24529..e06e328`，worktree `C:\Users\Administrator\Desktop\wow-small3`，分支 small-3，三个提交：c78e056（第 1 条）、148b588（第 2 条）、e06e328（第 3 条），Supervisor msg_e1fbdb931e51 / msg_62793c5505ad。行号都按 e06e328。审查期间收到 Supervisor msg_09bdbef6c2cc（退到岸上点的上限放宽到 250 码，另加"走到码头点的时间小于停靠时间的一半"），按这条规则另评了一节，并按要求加了外场试验清单。

c78e056 让坐船前的那段步行停在码头点往回 40 码的等船点（到点半径 5 码）；等船点在水里时，退到这段步行最后一个不在游泳的检查点（80 码内）；船靠岸时从队伍身上开过来，就等它停稳再全员 board_transport。148b588 在船还停在上船码头时检查算上了船的人：在游泳、呼吸条在掉或比主力低 1.5 码以上，就再 board_transport，3 秒后 move_to 主力，两种轮流；开船后每人每趟记一条 `deck_breath`。e06e328 让免动作检查的 `transport` 停下带一条附注，守护每段记一条 `{"breath": "aboard"}`，停下本身不变。12-08 米奈希尔港的甲板几何在新默认下没人提前上甲板，也没有分开。问题在第 2 条：轮流发的 move_to 不看还有几秒开船，最后一次可能在开船前 1–5 秒发出，而服务器自己的报错把"船停着时 move_to"当作下船的办法。

**Watch for:** 开船前几秒的 move_to（中，likely；代码路径 confirmed）：`_deck_check` 不看 `departs_in_sec`，码头阶段那一处调用只在剩余时间不够上船（少于 11.2 秒）时才走到；探针里一个一直"低 1.5 码以上"的人，在 22 种组合里有 7 种被留在码头，停下 split。Supervisor 的 250 码规则要用每一站自己的停靠时间（中，confirmed）：代码里现在没有停靠时间；四条船都停 60 秒，羽月要塞渡船那一站停 30 秒，用一个 60 秒常数，羽月要塞每趟都赶不上。留在水里时第 2 条能不能兜住，取决于两个没确认过的服务器行为（外场试验 1、2），要 Supervisor 定要不要最后一招。另有 6 个低项，含和 lootplus-1b 的一处合并冲突。

**Verdict**: NEEDS_CHANGES

## High-level view

第 1 条把坐船前那段步行的终点从码头点（DBC 的船站点，在水上，到点半径 40）改成沿路线往回 40 码的等船点（`_ship_wait_cut`，半径 5）。等船点在水里时退到这段步行最后一个不在游泳的检查点（`_track_dry`，用 W6a 的 `main_dry`），现在的上限是离码头点 80 码。船就停在码头点（12-08 的 board 行 `at` 等于 DBC 站点），等船点在 40 码圈上，上船距离 `margin` 也是 40 码，所以现在几乎每次都要先"走近船"到 33 码，停靠时要多剩约 5 秒。

第 2 条从上船后 settle 秒起，在 board_transport 和 move_to 主力之间每 3 秒轮流，一直到开船，不看还有几秒开船。船停着时的 move_to 很可能让人下船，下船后要过 settle 秒才会再 board_transport，所以开船前几秒发出的 move_to 可能把人留在码头。

第 3 条的附注只是一条日志：`Stop` 加了默认 None 的 `note`，只有 `transport` 带；守护每段写一次，附注出错时变成 `log_error`。`Stop` 的用法都按属性取，加字段不影响别的停下。

Supervisor 的 250 码规则：Serenity's Shore 停 60 秒（DBC 和线上 `departs_in_sec` 一致），规则允许 210 码。回码头那段是游泳；采集器退避时只赶得上 209 码，而最远的人还落后主力最多 12 码，这时每班都会赶不上，900 秒后停下。羽月要塞那一站停 30 秒，规则允许的 105 码游泳时赶不上。12-10 的岸上点按 7 码/秒是 29.4 秒，比 30 秒只少不到 1 秒。

留在水里时（岸上点太远或没有），队伍站在船开进来的航道上，船会再从身上开过来；第 1 条让大家等停稳再 board_transport，第 2 条在停着时修。两条都靠服务器对"已经在船上的人再 board_transport"和"停着时甲板上 move_to"的反应，两样都不起作用时就是 12-10 那一趟，只是多了日志。

验证：六套测试、check.js、`mutations_small3.py`（58 个）和三个较早的变异脚本（120、108、124 个）全部通过或被杀；我另写的 10 个变异只杀掉 2 个。small-3 和 small-2 合并没有冲突；和 lootplus-1b 合并在 `longmove/engine.py` 有一处冲突，两边都保留即可，合并后的树测试通过。

<details>
<summary>Issues (9)</summary>

1. **开船前几秒的 move_to**（中，likely；代码路径 confirmed）：`longmove/engine.py:3404-3417` 每 3 秒在 board_transport 和 move_to 之间轮流，不看 `departs_in_sec`；3525-3526 只在 `left < need`（开船前 11.2 秒内）时走到；3726-3736 从上船一直到开船。move_to 让人下船后，要过 settle 秒（3355）才会再 board_transport，开船前来不及。改法：`_deck_check` 拿到 `left`（`departs_in_sec` 减读数年龄，同 3459），`left` 不够一个来回（例如 `left < DECK_FIX_S + settle + 2`）或读不到时只发 board_transport，不发 move_to。补测试：剩余时间少时只有 board；修的时候被带下船、船开了 → split。
2. **停靠时间的来源**（中，对 msg_09bdbef6c2cc 的后续提交）：代码里没有停靠时间（route 的 boat 边只带 `wait_s` = 周期一半、`period_s`，`route/world.py:155-156`；`departs_in_sec` 只在停靠后才有，晚于决定在哪等）。用那一站的 DBC delay（`route/world.py:127` 的 `q["delay"]`，加进 boat 边的 info），没有时用 longmove 配置常数 60 秒，并在 `ship_wait` 日志里写明用了哪个。不要用单一的 60 秒常数：羽月要塞（303 号路线）那一站是 30 秒。线上工作树 `route/` 有 9 个没提交的改动（含 `world.py`），要协调。
3. **从岸上点每班都赶不上**（低，confirmed，计算）：60 秒的船规则允许 210 码，可回码头那段是游泳（12-10 实测 4.35 码/秒），采集器退避（settle 8 秒）时只赶得上 209 码，再加落后的 12 码就赶不上；赶不上时 3527-3533 走回岸上点，下一班一样，900 秒后停下。改法：距离按路线长度算（`_land_check` 现在用平面直线，3298）；从岸上点走近船失败过一次，下一班留在原等船点等。
4. **留在水里时没有最后一招**（待 Supervisor 定）：等船点在水里又不退时，安全只靠第 1、2 条里服务器的两种反应（外场试验 1、2）。两样都不行时会重演 12-10（两人在甲板下坐约 150 秒，气剩 10 秒）。可选：开船前 N 秒还有人在甲板下掉气，五人一起 leave_transport，下一班从岸上点等，不管多远。
5. **12-08 的甲板几何在新默认下没有测试**（低，confirmed）：`longmove/tests/test_engine.py:4504-4513` 的 `deck_world` 默认 `old_end=True`。探针 12 种情形在新默认下都没分开、没人提前上甲板，但停靠 26 秒时错过了旧终点能上的第一班（剩 15 秒，现在要先走近船，要 16 秒）。改法：加一组 `old_end=False` 的断言；README 写明现在几乎每次都先走近船、需要的剩余时间多约 5 秒。
6. **标志在船显示停靠之后才亮的人不算"带上去的"**（低，likely）：`engine.py:3325` 要求标志亮起那一轮船"没显示停靠"。status 晚一两轮，船体最后才扫到的人会按"自己走上甲板"算，不发 board_transport，只剩第 2 条。改法：船第一次显示停靠后 settle 秒内亮起的标志也算。
7. **8 个存活的变异**（低，confirmed）：r1（修的时候不算分开，开船后也不算：`engine.py:3736`）、r7（退避中被扣住的"带上去的"人照样上船：3466）、r8（全被拒时不稳定的标志也算：3474）、r23（码头阶段只有一部分人在甲板上也检查：3526）、r24（有人在甲板上也做水里检查：3535）、r25（比参照高 1.5 码也算低：3380）、r15（附注的键不分种类：`decide/runner.py:211`）没有被测试杀掉；r3（3284）基本等价。改法：每个补一条断言（见 Details）。
8. **看不到船时 `deck_breath` 的文字说错**（低，confirmed）：`engine.py:3399` 在 `car` 为空（换大陆地图后、"坐船（看不到它）"）时 `state` 是 None，`heal-guard-app/renderer/renderer.js:270` 把一切非 moving 都说成"已经不在上船的码头"。改法：`state` 为空时说"看不到船"。
9. **和 lootplus-1b 合并有一处冲突**（低，confirmed）：`longmove/engine.py` 合并后 181–198 行，两边都在 `SWIM_QUIET` 后面加模块常数（small-3：`SHIP_WAIT_TOL_YD…`、`DECK_LOW_YD…`；lootplus-1b：`EXIT_HOWS`、`LOOT_SEEN_KEEP_S`）。两边都保留；合并后 longmove 521、decide 1,234、lootplus 274 个测试和 check.js 通过。

</details>

<details>
<summary>Details</summary>

### 开船前几秒的 move_to

`_deck_check`（`engine.py:3332-3418`）对每个算上了船、上船后已过 settle 秒的人判断对不对，不对就每 3 秒发一次：第 1、3、5 次 board_transport，第 2、4 次 move_to 参照的位置（3406、3412）。没有一处看剩余时间。三个调用点：

```
码头阶段 3525  docked、五人标志都亮、没进 3464 的上船分支   → 只剩 left < need（11.2 s）时才走到
上船阶段 3703  有人还没上去                              → 停着时
坐船阶段 3731  docked_here（停在上船码头 60 码内）        → 从上船后 settle 秒一直到开船
```

码头阶段那一处：五人都亮时 `far` 是空的（3462 排除了亮着的人），`docked and (left is None or left >= need)` 一定进上船分支并 return；能走到 3525 的只有剩余时间不够上船，也就是开船前最后十来秒。

船停着时 move_to 到甲板上的点会怎样，没有确认过（外场试验 2）。move_to 的工具说明写着 "a deck is not on the navmesh, so move_to cannot reliably walk onto one. (move_to to a point off the vehicle while it is at a station still steps you off)"；12-08 04:16:25 服务器拒绝船上 move_to 的原话是 "wait until it stops (look.transports state 'docked'), then leave_transport or move_to off it"。代码也按"会下船"准备了：修的时候标志灭了不算分开（3736），下一次再 board_transport。但下船后标志一变，`since` 就重新计时，要过 settle 秒（3355；status 1 秒时 4 秒，退避时更久）才会判断、才会发 board_transport。开船前这段时间不够，人就留在码头。

探针 `%TEMP%\2\s3rev\probe_deckfix.py`（测试里的 AubWorld，加了"move_to 让人离开甲板 X 秒、之后船体再把他带上"的模型）：

```
B1 船从五人身上开过来，停稳时只剩 9 秒（test_all_on_deck_without_time_to_board_are_checked_too 的场景），
   board_transport 以"已经在船上"被拒：
   X = 0（测试世界原来的假设：在甲板上走过去）   开船前 6 秒两人各 move_to 一次，到达，没分开
   X = 10                                      两人下了船；码头阶段随即给另外三人发 leave_transport（off_deck，3524；
                                               测试世界里船体又把他们带上），船开走时三人在船上、两人在码头，停下 split
B2 上岸等、全员 board_transport，Owenblade 每次都被放在比主力低 2 码处（假设有两层甲板），停靠 30 秒：
   9 次修，最后一次 move_to 在开船前 4 秒；停靠 26–36 秒 × X = 4 / 8 秒共 22 种组合里 7 种停下
   "Owenblade 不在船上，队伍分开了"，这 7 种的最后一次 move_to 都在开船前 1–5 秒
```

开船前检查本来是兜底，在最后几秒却可能制造一次 12-08 那样的分开。改法：

```python
    def _deck_check(self, v, mem, car, now, aboard, at_origin, left=None):
        ...
            late = left is None or left < DECK_FIX_S + settle + 2.0   # no time for move -> flag -> settle -> board
            how = "move" if st["tries"] % 2 and ref is not None and ref_n != n and not late else "board"
```

三处调用都传 `left`（`car["departs_in_sec"]` 减读数年龄，和 3459 一样）。读不到 `departs_in_sec` 时也只发 board_transport：它只在停着时起作用，不会让人下船。码头阶段那一处因此只会发 board_transport。补两条测试：剩余时间少于门槛时只有 board；修的时候被带下船、船开了 → split（变异 r1 说明现在没有测试守着这一点）。

### Supervisor 的 250 码规则（msg_09bdbef6c2cc）

**停靠时间从哪来。** DBC 的 TaxiPathNode delay（`data/coords-1.12.1/coords/out/coords.json`，`flight_paths[].waypoints[].delay`；`route/world.py:127` 读作 `q["delay"]`）：295 号路线（米奈希尔港—奥伯丁，Serenity's Shore）两站都是 60 秒，292、293、241 号也都是 60 秒；303 号（羽月要塞渡船）羽月要塞那一站 (-4197.3, 3286.6) 是 30 秒（环线的首尾，第 1、20 个点各写一次），另一站 (-4347.8, 2444.4) 60 秒。线上读数：第一次读到停靠时 `departs_in_sec` 59.7 秒（12-07 03:09:44 米奈希尔港，当场上船）、59.3 秒（12-08 04:29:45）；晚到时 43 / 41.8 秒（12-07 03:15:43 Moonspray）、40 秒（12-08 04:15:17），都和 60 秒对得上。12-09 19:56:30、12-10 02:09:36 两条 walked_on 的 board 行 `departs_in_sec` 是 null，因为那时船还在动，look 只给停着的船这个数。

代码里现在没有停靠时间：route 的 boat 边只带 `wait_s`（周期的一半，平均要等多久下一班，295 号约 127 秒）和 `period_s`（`route/world.py:155-156`）；`min_board_ship_s`（10）是上船最少要剩的秒数；`departs_in_sec` 要等船停靠后才有，而在哪等是船来之前（`_land_check`）决定的。所以后续提交要么把那一站的 delay 加进 boat 边的 info（比如 `dock_s`），要么在 longmove 配置里放一个常数。单一常数在羽月要塞是错的：30 秒的一半是 105 码，60 秒常数会允许 210 码。线上工作树的 `route/` 有 9 个没提交的改动，其中 `world.py` +2 行，改 route 要和那边协调。

**会不会赶不上。** 引擎自己的上船条件：有人在 40 码外时，每一轮要满足 `left ≥ 11 + (离船 − 33)/7 + settle`（3490），否则走回等船点（3527-3533）；都进了 40 码，剩 11 秒以上就上船。从岸上检查点回码头，按定义就是主力游过来的那段：12-10 02:07:30–02:08:05 主力沿这段岸边游了 152 码，用了 35 秒，4.35 码/秒。逐秒推算（第一次读到停靠晚 1 秒）能上船的最远距离：

```
停靠   回程速度          settle 4 s（status 1 s）   settle 8 s（采集器退避，status 3 s）   规则允许
60 s   跑 7 码/秒          341 码                     313 码                              210 码
60 s   游 4.35 码/秒       227 码                     209 码                              210 码
30 s   跑 7 码/秒          131 码                     103 码                              105 码
30 s   游 4.35 码/秒        96 码                      79 码                              105 码
```

60 秒的船，平时有十几码余量；采集器退避时正好在边上，而船停靠时离船最远的是跟在主力后面的人（`_stay_on_land` 允许落后 12 码）。赶不上不会分开，也不会淹水：他们走回岸上点，下一班还是同样的距离、同样赶不上，900 秒（`boat_wait_max_s`）后停下"等了 900 秒没上船"。羽月要塞那一站，游泳时规则允许的 105 码总是赶不上。

12-10 的岸上点是 (6371.1, 620.5)，离码头点平面 205.6 码，沿路线约 202 码，按 7 码/秒是 28.9–29.4 秒，比 30 秒少不到 1 秒：规则会让队伍退到岸上，路线多绕几码就不退了。

建议：停靠时间用那一站的 delay，没有时用常数并在 `ship_wait` 日志里写明来源，船停靠后把第一次读到的 `departs_in_sec` 也记进去，对不上时能看出来；距离用这段步行路线从那个检查点到终点的长度（`_land_check` 现在用平面直线，3298）；从岸上点走近船失败过一次，下一班就留在原来的等船点等。

### 留在水里时第 2 条够不够

Supervisor 的规则是赶不上就留在原地，靠第 2 条兜底。原地就在船开进来的航道上：12-10 船沿 295 号路线第 23 → 24 个点进港，正是队伍游过的那段岸边水面，船会再从身上开过来。之后第 1 条让大家等停稳、全员 board_transport，第 2 条在停着时 board_transport、move_to 轮流。两步都靠没确认过的服务器行为。对标志已亮的人再 board_transport：现有测试按"服务器以已经在船上拒绝"写（`strict_board`、`refuse_aboard`），真这样的话第一下没用。move_to：按服务器原话是下船，下船后 board_transport 才可能把人放到甲板上，一个来回约 3 + settle 秒，还受上面第一节的时间限制。两样都不行时，结果就是 12-10：两人在甲板下坐约 150 秒，气从 49 秒掉到 10 秒，只是现在会记 `deck_breath` 和 `breath aboard`。是否要最后一招（开船前 N 秒还有人在甲板下掉气，就五人一起 leave_transport，下一班从岸上点等，不管多远）请 Supervisor 定，外场试验 1、2 的结果是依据。

### 2026-12-08 米奈希尔港在新默认下

`Riding.deck_world` 的测试现在都关掉 `_ship_wait_cut`（`test_engine.py:4504-4513`），所以新默认下没有测试跑过 12-08 的几何。探针 `%TEMP%\2\s3rev\probe_menethil.py` 把它打开，停靠 14 / 18 / 26 / 60 秒 × 标志不晚 / 晚一轮 / 每 3 秒一次，新旧各 12 种：

```
                 旧终点（old_end=True）                           新默认（old_end=False）
分开              1 种（14 秒、每 3 秒一次：两人走上了船）            0 种
提前上甲板        off_deck 5 种（14、18 秒；等船时离船最近 0–3 码）    0 种（等船时最近 40 码，走近船时 33 码；甲板 30 码）
停靠 14 秒        两种等 900 秒停下，一种分开                        三种都等 900 秒停下（剩的时间不够走近再上）
停靠 18 秒        两种第二班上船（剩 17 秒），每 3 秒一次的等 900 秒停下   同左
停靠 26 秒        第一班剩 15 秒时上船                               错过第一班，第 173 秒上第二班（剩 25 秒）
停靠 60 秒        剩 49 秒上船，走近船 1 次                          同左
```

代价是走近船：等船点在 40 码圈上，`margin` 也是 40 码（3461），要先走到 33 码（3487），需要的剩余时间从 11 秒变成约 16 秒。真船停 60 秒，只有在剩 11–17 秒时才到等船点才会因此多等一趟（约 4 分钟）。走近船的终点在船中心 33 码，12-08 真实甲板在码头点 32 码处就有落脚点；走上去按原规则稳定后算上了船。

### "船靠岸时带上去的"的判定

`_carried`（3324-3326）只认标志在船"没显示停靠"的那一轮亮起的人。代码自己说 status 晚一两轮；船体最后才扫到的人，标志可能在船显示 docked 之后才亮，于是按"自己走上甲板"算：不发 board_transport，稳定后算上了船，只剩第 2 条。12-10 不是这样（标志 02:09:31.8 亮，02:09:36 船还在动）。现在等船点离船 40 码，停靠后几秒内自己走上甲板的情况很少，所以停靠后 settle 秒内亮起的标志也可以算"带上去的"。

### 测试缺口：我写的变异

`%TEMP%\2\s3rev\mine.py`，用 `mutations_breath.py` 的 harness，longmove 的变异跑整个 `longmove.tests.test_engine`，r15 跑 `decide.tests.test_gate`；基线通过，副本里 0 个 `__pycache__`。杀掉 2 个：r2（任何没停靠时亮着的标志都算带上去的）、r13（在任何停靠的码头都修）。存活 8 个：

```
r1  3736  修的时候不算分开，开船后也不算        → 补：修的时候被带下船、船开了 → split
r7  3466  退避中被扣住的"带上去的"人照样上船     → 补：退避中带上去的人等扣住结束才 board
r8  3474  全被拒时，不稳定的标志也算上了船        → 补：一人标志刚亮、全被拒 → 不算，下一轮再看
r23 3526  码头阶段只有部分人在甲板上也检查        → 补：部分人先上了船、被 off_deck 时没有 deck_fix
r24 3535  有人在甲板上时也做水里检查              → 补：有人标志亮着时主力不改去岸上点
r25 3380  比参照高 1.5 码也算低                  → 补：比主力高的人不修
r15 runner.py:211  附注的键不分种类               → 补：同一段里先 log_error 再 aboard，两条都记
r3  3284  不要求主力在等船点 12 码内              → 基本等价（步行就停在等船点 5 码内）
```

### 外场试验清单

在米奈希尔港或奥伯丁的码头做，船停靠后剩 30 秒以上才开始，每次只动一个人，其余四人站在栈桥上。每一步记下工具的原样回答、之后 3 秒内每秒的 `status.transport.on`、`status.pos`（特别是 z）、`swimming`、呼吸条和事件流里的 `transport:` / `move:` 行。

1. **对已经在船上的人再发 board_transport。** (a) 正常 board_transport 上船、站在甲板上以后，用同一个 id 再发一次。(b) 能安全做到的话，站在船停靠的水面上让船体把人带上（标志亮、人在甲板下），等船停稳后发 board_transport。要看：是被拒（原话是什么，是不是 "already aboard"），还是成功并把人放到甲板上（回答里的 `pos`，之后的 z、swimming）。结果决定第 1 条"带上去的也 board_transport 一次"和第 2 条第一下有没有用，也决定 `_board` 把被拒的人按标志算作上了船对不对。
2. **船停着时在甲板上 move_to。** 站在甲板上，move_to 另一个站在甲板上的人的位置（第 2 条 move_to 的正是主力的位置）。要看：有没有 `transport: stepping off` 事件，`transport.on` 是否变成 false、几秒后变，人最后站在哪（栈桥、水里、甲板上），再发 board_transport 能不能回到甲板、从 move_to 到重新显示在船上总共几秒。结果决定第一节门槛 `DECK_FIX_S + settle + 2` 够不够，以及第 2 条要不要保留 move_to。
3. （附加）正常 board_transport 后，五个人在甲板上的 z 各是多少，主力自己走上甲板时又是多少。差超过 1.5 码（`DECK_LOW_YD`）时，第 2 条会把没问题的人当作甲板下的人来修，正是第一节 B2 的情形。

### 测试、变异和合并的数字

六套测试在 `%TEMP%\2\s3rev\new`（`git archive e06e328`）里依次在前台运行，带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，TMP / TEMP 指向 `%TEMP%\2\s3rev\tmp`：decide 1,234、longmove 512、collector 282、common 179、lootplus 272、route 16 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（复制，没有建 junction）：34,390 项通过、0 项失败，15,132 行真实日志，0 行缺格式。

变异脚本在 wow-small3 里运行（只读工作树，改动在 `%TEMP%` 的副本里做，每次副本里 0 个 `__pycache__`）。`mutations_small3.py`：基线（ShipWaitPoint、DeckCheck、test_gate）通过，58 个变异全部被杀（第 1 条 24 个、第 2 条 23 个、第 3 条 11 个）。`mutations_breath.py`（改 breath.py、engine.py）：基线通过，120 个全部被杀。`longmove/tests/mutations_danger.py`（engine.py）：基线 156 个测试通过，新测试在 27d8975 上 19 个全挂、修改轮测试在 cc7b8a1 上 9 个全挂，108 个全部被杀。`lootplus/tests/mutations_run.py`（engine.py）：三组基线通过，124 个全部被杀。我自己的 10 个见"测试缺口"一节。

合并（`git merge-tree --write-tree`）：small-2（c195e20，merge-base 8d24529）没有冲突，树 907336e；small-3 自己改的文件里和它重叠的有 `decide/README.md`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/engine.py`、`longmove/tests/test_engine.py`、`决策树/通用-决策流程.md`；合并后的树 longmove 549、decide 1,275、lootplus 272 个测试通过，check.js 34,397 项通过、0 失败。lootplus-1b（483189e，merge-base b14080a）退出码 1，冲突只有 `longmove/engine.py` 一处（见 Issues 第 9 条；8d24529 和 lootplus-1b 合并没有冲突，所以是 small-3 带来的）；small-3 自己改的文件里和它重叠的有 `heal-guard-app/main.js`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/engine.py`。两边都保留后，longmove 521、decide 1,234、lootplus 274 个测试通过，check.js 34,415 项通过、0 失败。

不在这次 diff 里、但同一起事件：02:12:02 在米奈希尔港下船后，五人都在 z ≈ -14.9 的水下（02:12:03 守护的 breath notice），Owentank 02:12:09、02:12:36 又被显示在交通工具上。下船那一端第 1–3 条都没管。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：常数 `SHIP_WAIT_TOL_YD`、`DRY_DZ_YD`、`DRY_MAX_WAITS`、`DECK_LOW_YD`、`DECK_FIX_S`；`_begin_segment` 的 boat 状态（`land_how`、`dry`、`land_checked`、`carried`、`docked_t`）；`_ship_wait_cut`、`_track_dry`、`_land_check`、`_carried`、`_deck_check`、`_fix_text`、`_ring`、`_ship_seg`；`_dock_ship` 的等停稳、带上去的人 board、码头阶段的检查；`_stay_on_land` 走回岸上点；`_ride` 上船、坐船阶段的检查和分开判断；`_board` 的 `on_t`、`carried`。
- `decide/gate.py`：`Stop.note`、`transport` 的附注、`aboard_breath`。`decide/runner.py`：`gate_note`。`decide/trees/breath.py`：`bar`（`reading` 改用它）。
- `heal-guard-app/main.js`：`LONGMOVE_ONLY`（`backoff`、`deck_breath`）。`heal-guard-app/renderer/renderer.js`：`deck_breath`、`breath aboard` 的格式。`heal-guard-app/test/check.js`：这些格式和过滤。
- 文档：`longmove/README.md`、`decide/README.md`、`heal-guard-app/README.md`、`决策树/通用-决策流程.md`。
- 测试：`longmove/tests/test_engine.py`（AubWorld、SlowDock、ShipWaitPoint、DeckCheck，`deck_world` 的 `old_end`），`decide/tests/test_gate.py`；变异脚本 `decide/tests/mutations_small3.py`（新）。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small3 diff 8d24529..e06e328`。审查用的探针（`probe_deckfix.py`、`probe_menethil.py`、`ships.py`、`mine.py`）和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\s3rev\`；树的副本和 TMP 目录审查后已删除。

</details>

VERDICT: NEEDS_CHANGES
