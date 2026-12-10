# 小批次 3 修改轮复审：开船前的 move_to、停靠时间表和 250 码岸上点、开船前全员下船（fa6c4fb..eb98e0c）

审查范围：`git diff fa6c4fb..eb98e0c`，worktree `C:\Users\Administrator\Desktop\wow-small3`，分支 small-3，四个提交：9c0ede1（上一轮第 1 条）、a11ddba（第 2、3 条）、613d840（第 5–8 条）、eb98e0c（第 4 条，最后一招）。依据：review-small3-20261210（NEEDS_CHANGES，2 中 6 低）、Supervisor msg_09bdbef6c2cc / msg_cd24e1ad16cd 和这一轮的决定。行号都按 eb98e0c。

这一轮把上一轮的两个中项都改了。开船前检查只在剩余时间够一个"被 move_to 带下船、再 board_transport 回来"的来回时才发 move_to。岸上点放宽到 250 码，但沿路线走回码头点要少于这一站停靠时间的一半（新表 `ship_dock_s`），从那里错过一班就回等船点。最后一招按 Supervisor 的 a 做：开船前 10 秒内还有人不对，五个人一起 leave_transport，下一班在岸上点等，每趟一次。上一轮的低项里第 3、5–8 条也改了，有测试，变异全部被杀。问题出在最后一招的触发条件：它把"比主力低 1.5 码"单独当成"在甲板下掉气"，探针里一个站在低一层甲板、正常呼吸的人，23 次里有 16 次单凭这一条让五个人下船、多等一班。

**Watch for:** 最后一招单凭 `low` 触发（中，confirmed）。最后一招下船以后有三个低项：leave_transport 失败的人收不到 move_to，船开走时他一个人在船上（confirmed）；修过以后 status 读数晚到，最后一招照旧读数判断（likely）；不知道岸上点时，下船只换来同样的下一班（likely）。leave 以后船体会不会再把人带上，决定最后一招会不会把队伍分开（possible，外场试验 4）。和 small-2 合并后有一个新测试失败（上船时剩 48 秒，测试要 49 秒）；和 lootplus-1b 的合并冲突还在原处。

**Verdict**: NEEDS_CHANGES

## High-level view

上一轮的 9 条里，第 1–3、5–8 条改了，有测试，对应的变异都被杀掉。第 4 条（最后一招）按 Supervisor 的 a 做了，这次的问题都在这里。第 9 条的合并冲突还在原处。

开船前的 move_to 现在看剩余时间（`engine.py:3536`）：status 1 秒时门槛 9 秒，采集器退避、status 3 秒时 13 秒。审查模型（move_to 让人下船 X 秒）的 45 种组合里没有人留在码头。和最后一招的时间窗有一处牵连：修的 move_to 把人带下船、他在船边游泳时，窗口里收不到 board_transport（3534），改由最后一招让五个人下船。

岸上点的规则按路线长度算，岸上 7 码/秒、水里 4.35 码/秒，要少于这一站停靠时间的一半。停靠时间表的 10 项和客户端 TaxiPathNode 的 delay 对得上，一个码头点 60 码内只会落进一站。12-10 的岸上点游回去要 47 秒，不用。还没确认的是从 250 码外能不能看到船（外场试验 5）：看不到的话，等满 900 秒停下，不会分开。

最后一招在退避时也来得及：开船前 10–12 秒触发，leave 走 call_now，开船时船上没人（15 种组合）。飞艇、地铁不受影响。要改的是两件事，一是谁算不对：单凭 `low` 就算，status 读数是不是在修之后读的也不看；二是下船以后：只给 leave 成功的人发 move_to，没有岸上点时照样下船。谁算不对的两处和 move_to 那一处在临时副本里改过以后，现有测试只有一条要跟着改，它本来就断言 `low` 单独会触发。leave 以后船体会不会再把人带上，只能靠外场试验 4。

验证：六套测试、check.js、四个变异脚本（109、120、108、124 个）全部通过或全部被杀；我另写的 11 个变异杀掉 5 个，存活的 6 个里 4 个是真缺口。small-3 和 small-2 合并没有冲突，但合并后 longmove 有一个测试失败，原因是 small-2 的 D' 让第一段步行开头放慢；和 lootplus-1b 合并有一处冲突，两边都保留后测试全部通过。

<details>
<summary>Issues (8)</summary>

1. **最后一招单凭 `low` 就让五人下船**（中，confirmed）：`engine.py:3576-3577` 的 `wrong` 和 3534 的"窗口里不再修"都按 `set(why) - {"off"}` 算，只有 `low`（比主力低 1.5 码以上，只看位置）的人也算；Supervisor 的条件是"还在甲板下掉气"，控制台那一行也说"在甲板下掉气"。探针 LowDeck（一个人一直站在低 2 码的那层甲板上，呼吸正常）23 次全部下船，16 次的理由只有 `low`，停 60 秒的船到达晚 240 秒。改法：两处都要求这一轮判断里有新鲜的 `swimming` 或 `breath`，`low` 只留给修；`test_the_last_resort_s_conditions`（test_engine.py:5955）跟着改。
2. **leave_transport 失败的人收不到 move_to**（低，confirmed）：3602-3605 只给 leave 成功的人发 move_to 去下一班的等船点，失败的人只等 `_off_deck` 每 3 秒再发一次 leave。一直失败时，船开走时他一个人在船上，停下 split；改之前五个人会一起坐船。改法：五个人都发这个 move_to（服务器说过，船停着时 move_to 到船外的点会让人下船）。
3. **修过以后 status 晚到，最后一招照旧读数判断**（低，likely）：`swimming` / `breath` 用的 status 最旧可以到 `water_status_max_s`（10 秒），最后一招只要求离上次修过了 1 + status_s 秒（3575），不看这次读数是不是修之后读的。探针里 status 晚 6–8 秒的 18 次有 7 次，五个人照旧读数下船，而那个人已经站在甲板上。改法：3533 记下读数时间（`ts` 减 `status_age_s`），3576 要求它晚于 `st["t"]`，和 `_land_check` 对 t0 的做法一样。
4. **不知道岸上点时，下船只换来同样的下一班**（低，likely）：`r["dry"]` 为空时，五个人下船以后回到原来的等船点（3598-3605），船就是从这里开过来、停在他们身上的。下一班照样从他们身上开过来，最后一招已经用过，结果和 12-10 一样，只是晚了一班。请 Supervisor 定：没有岸上点时不下船（照常坐船、记 `deck_breath`），还是另找一个点等。
5. **leave 以后船体会不会再把人带上**（possible，要外场试验 4）：测试世界假定 leave_transport 以后船体 10 秒内不再带人（test_engine.py:5053）。探针里船体只再带上甲板下那两个人（他们本来就在船体下面）时，开船时他们俩在船上、三个人在码头，停下 split：甲板下的人照样在甲板下，队伍还分开了。试验结果如果是会再带上，请 Supervisor 重新定最后一招。
6. **我写的变异 4 个真缺口**（低，confirmed）：q2（最后一招不把五人记进 `early_left`）、q4（第一次停靠的读数时间不再更新，同一条船第二次停靠时"停靠后亮的标志也算带上去的"失效）、q8（去下一班等船点的 move_to 不在下船那一轮发）、q9（最后一招之后 900 秒不重新计时）都没被测试杀掉。改法：各补一条断言（见 Details）。
7. **和 small-2 合并后一个新测试失败**（低，confirmed）：`test_the_12_08_menethil_deck_under_the_new_default`（test_engine.py 合并后 4606 行）断言上船时 `departs_in_sec` 正好 49；small-2 的 D'（每次移动第一段步行开头放慢，`start_yd` / `start_s`）让上船晚 1 秒，得到 48。把 `start_yd`、`start_s` 设成 0，测试就通过。改法：后合并的一方把断言放宽到"第一班、剩 45 秒以上"。
8. **和 lootplus-1b 的合并冲突**（低，confirmed）：`longmove/engine.py` 合并后 186–214 行，和上一轮是同一处，两边都在 `SWIM_QUIET` 后面加了模块常数；两边都保留即可。

</details>

<details>
<summary>Details</summary>

### 最后一招的触发条件

开船前检查给每个人算 `why`：新鲜 status 说在游泳（`swimming`）、呼吸条在掉（`breath`），比主力低 1.5 码以上（`low`，只看位置），修的时候标志灭了（`off`）。最后一招在 3576-3577 取这一轮 `set(why) - {"off"}` 不为空的人：

```python
        wrong = {n: list(st["why"]) for n, st in (r.get("deck") or {}).items()
                 if st.get("seen") == now and set(st.get("why") or ()) - {"off"} and now - st["t"] >= shows}
```

所以只有 `low` 的人也算，窗口里也不再修他（3534）。12-10 那两个人 swimming、breath、low 三样都有，要求 swimming 或 breath 不会漏掉这一次。单凭 `low` 会误判的情形，就是上一轮外场试验 3 要量的：船有几层甲板，主力站在高的那层，或者 board_transport 把人放在不同高度。

探针（`%TEMP%\2\s3f\probe_lr.py`、`probe_lr4.py`）用测试里的 LowDeck：board_transport 和船体都把 Owenblade 放在比主力低 2 码的那层，不在水里，呼吸正常。停靠 26–36 秒 × X = 4 / 8 秒，加上停 60 秒的一次，共 23 次：

```
                       eb98e0c               要求 swimming 或 breath（临时副本 exp）
最后一招触发           23 次                 9 次（都是修的 move_to 把他带下船、在船边游泳时）
其中理由只有 low       16 次                 0 次
停 60 秒的船到达       1460 秒（多等一班）    1220 秒（和甲板正常时一样）
分开                   0                     0
```

两处要一起改。只改 3576、不改 3534 的话，窗口里只有 `low` 的人既收不到 board_transport，也不触发最后一招：

```python
            if now - st["t"] < DECK_FIX_S or self._held(n) or (leaving and set(w) & {"swimming", "breath"}):
...
        wrong = {n: list(st["why"]) for n, st in (r.get("deck") or {}).items()
                 if st.get("seen") == now and set(st.get("why") or ()) & {"swimming", "breath"}
                 and now - st["t"] >= shows}
```

临时副本里加上这处和 Issues 第 2 条的 move_to 以后，DeckCheck、ShipWaitPoint、Riding 的 67 个测试只有 `test_the_last_resort_s_conditions` 失败：它在 5955 行断言只有 `low` 时会触发。12-10 的几条测试、审查模型的 45 种组合和退避探针的结果都不变。

剩下那 9 次的 `why` 是 swimming + off：修的 move_to 把人带下了船，他在船边游泳。这一种建议照旧算：模型里船体 X 秒内不再带他，不下船的话，船开走时他会留在码头。

### 最后一招下船以后

`_last_resort`（3558-3606）只给 leave 成功的人发 move_to 去下一班的等船点；船还停着时，`_off_deck` 每 3 秒（resend_s + 1）给还显示在船上的人再发 leave；船开走时还有人的标志稳定显示在船上，就按原来的规则停下 split。

探针 `probe_lr.py`（C 组）、`probe_lr2.py`、`probe_lr3.py`、`probe_lr5.py`，都是 12-10 的船（停 60 秒，board_transport 和 move_to 都不起作用）：

```
Owenheal 的 leave_transport 每次报错          没收到 move_to，3 次 leave 都失败，开船时他一个人在船上 → split
  （同上，五个人都发 move_to，临时副本）        move_to 让他下了船，开船时船上没人
leave 回答 OK，人还在船上                      同一轮的 move_to 让他下了船
leave 后船体 0–2 秒内把五人都再带上             五人一起坐船，同 12-10，期间发了 15–20 次 leave
leave 后船体只再带上甲板下那两个人              开船时 Owenlight、Owenblade 在船上，三人在码头 → split
不知道岸上点                                  回原等船点，下一班又从他们身上开过来
```

最后一行在测试世界里显示"第二班好了"，因为 AubWorld 只在第一次把 UNDER 的人放到甲板下（`self.carried`）；真船从同一个位置开过来，多半还是同样。只再带上两个人的那一行要靠外场试验 4：12-10 船是在还在动、靠岸的时候把人带上的，停稳的船会不会带上站在船体下面的人，没有确认过。奥伯丁这一站，船开走时向北（295 号路线第 24 → 25 个点），队伍游向南边的岸上点，开船时不会再从他们身上开过去；别的码头没有核对。

采集器退避时（`probe_lr4.py` D 组：status 每 3 秒读一次、记录里 status_s 3，调用间隔 3 秒，look 每 0 / 1 / 3 秒一读，停靠 60 / 30 / 20 / 14 / 9 秒，共 15 次），最后一招在开船前 10–12 秒触发（停 9 秒的在 7–9 秒），leave 没有一次被扣住，开船时船上没人，最低的气 21 秒。飞艇（E 组，停 9 / 60 秒）没有任何 deck 事件，只有到站的 5 次 leave。

### status 晚到时的误判

`_deck_check` 的 swimming / breath 来自 `_air`，status 不超过 `water_status_max_s`（10 秒）就算新鲜。最后一招只等离上次修过 `shows` = 1 + status_s 秒（3575），这是按"status 每 status_s 秒读一次、晚一轮"估的。服务器忙或超时的那几轮，collector 的读数失败（今天的 collector.jsonl 里有 30 次 `look: ERR server busy`、5 次 `timeout: no reply within 2 s`），这时 status 的年龄会超过这个估计。

探针 `probe_lr2.py` B2：第一次 board_transport 把 Owenblade 放到甲板下，修的 board_transport 把他放上甲板；从修的那一刻起，他的 status 停在修之前的那次读数 3 / 6 / 8 秒（status_age_s 跟着涨，仍在 10 秒内），停靠 18–26 秒，共 27 次。晚 6 秒和 8 秒的 18 次里有 7 次，五个人按"Owenblade 在游泳、呼吸条在掉"下船，而他前一轮已经站在甲板上（相对船 z +3.0）；晚 3 秒的 9 次都没有。临时副本 exp3 按 Issues 第 3 条改了以后，这 7 次都在 1101 秒记 `deck_ok`。

### 停靠时间表和 250 码岸上点

`docktab.py` 把 `ship_dock_s` 的 10 项和 coords.json 的 transport path 对了一遍：每项离它那一站 0–0.1 码，delay 相同。不同站之间最近的是米奈希尔港的 295 / 292（196 码）和奥伯丁的 295 / 293（198.5 码），都超过 `ship_near_yd`（60）的两倍。route 的 `dock_points` 里唯一的实测码头点 293:17 (6581.2, 763.4) 离 293 奥伯丁那一站 13.7 码，离 295 那一站 184.9 码。羽月要塞（303）的 path 第 19–21 个点重复了第 0–2 个点（样条首尾），第 1 和第 20 个点是同一站，各写 30 秒，所以是一站 30 秒，不是停两次。

250 码外看不看得到船：collector 的 `range_yd`（100）只过滤怪；look 的工具说明写着 "Ships/zeppelins are visible from far (watch one approach the dock)"。测试世界的船 5000 码内都看得到。

### 实现者说明的判断

```
停靠后亮的标志，只有这条船靠岸时已经带上过人才算带上去的     同意：没带上过人时按自己走上甲板算，和以前一样
12-10 的点不用（游回去 47 秒 > 30 秒）                      同意：主力从 02:07:30 起一直在游，按游泳算
开船前 8–10 秒触发（status 晚一轮），没有 departs_in_sec 不做  同意；退避时 10–12 秒（D 组）
停稳时只剩 9 秒就马上下船                                    符合"不够再修一次"
每趟一次，第二趟坐船记 deck_breath                           符合 Supervisor 的规则；没有岸上点时见 Issues 第 4 条
测试世界假定 leave 后 10 秒不再被船体带上                     要外场试验 4，见 Issues 第 5 条
250 码可能看不到船（900 秒）                                 工具说明说看得到，外场试验 5 确认
_stay_on_land 只看主力自己的标志                             需要：最后一招把五人都记进 early_left，按旧条件主力不会被再送回岸上点（变异 f4 被杀）
```

### 测试缺口：我写的变异

`%TEMP%\2\s3f\mine.py`，用 mutations_breath.py 的 harness，每个跑整个 `longmove.tests.test_engine`，基线通过，副本里 0 个 `__pycache__`。杀掉 5 个：q3（离开的那条船一直不再上）、q6（窗口只按"不够再修一次"算）、q7（错过一班后回到岸上点本身）、q10（走回去全按跑速）、q11（只让不对的人下船）。存活 6 个：

```
q2  3582-3583  最后一招不把五人记进 early_left        → 补：下船后标志晚一轮才灭的人，下一轮不再收到 leave（现在每人多一次）
q4  3442-3443  first[cid] 只在第一次停靠时设          → 补：同一条船第二次停靠时，停靠后 settle 秒内亮的标志也算带上去的
q8  3604       去下一班等船点的 move_to 不在下船那一轮发 → 补：leave 那一轮五人都收到 move_to（Issues 第 5 条要它尽快离开船体）
q9  3593       最后一招之后不重新计时                  → 补：下船后还能再等 boat_wait_max_s
q1  3416       上船后也算错过一班                      基本等价：上船后不再回到码头阶段
q5  3387       离路线远的岸上点，那段偏移不算在岸上      基本等价：岸上点就是这段步行路线上的检查点
```

### 外场试验清单（更新）

在米奈希尔港或奥伯丁的码头做，船停靠后剩 30 秒以上才开始，每次只动一个人，其余四人站在栈桥上。每一步记下工具的原样回答，之后 5 秒内每秒的 `status.transport.on`、`status.pos`（特别是 z）、`swimming`、呼吸条，以及事件流里的 `transport:` / `move:` 行。

1. **对已经在船上的人再发 board_transport**（同上一轮）：(a) 正常上船、站在甲板上以后，用同一个 id 再发一次；(b) 能安全做到的话，站在船停靠的水面上让船体把人带上，船停稳后再发。看是被拒（原话）还是把人放到甲板上（回答里的 `pos`、之后的 z、swimming）。
2. **船停着时在甲板上 move_to**（同上一轮）：move_to 另一个站在甲板上的人的位置。看有没有 `transport: stepping off`，`transport.on` 几秒后变成 false，人最后在哪，再发 board_transport 能不能回到甲板，从 move_to 到重新显示在船上一共几秒（第 1 条的门槛 `DECK_FIX_S` + settle + 2 够不够）。
3. **甲板上各人的 z**（同上一轮，现在也决定 Issues 第 1 条）：正常 board_transport 后五个人的 z 各是多少；主力自己走上甲板、走到船尾高处时又是多少。差超过 1.5 码时，eb98e0c 的最后一招会让五个人下船。
4. **停着的船上 leave_transport，和下船后会不会再被带上**（新）：(a) 站在甲板上 leave_transport，记回答里的位置和之后 10 秒内每秒的 `transport.on`、pos：人落在栈桥、水里还是船体下面，不动的话标志会不会自己再亮；再 move_to 离开 30 码，记几秒后离开船体范围。(b) leave 以后马上 board_transport 同一条船，能不能再上（下船后的重新上船）。(c) 能安全做到的话，站在船停靠位置旁边的水里（不在船上），船停稳以后看标志会不会亮。(d) 船开走时，留在它旁边水里的人会不会被带上。这一条决定 Issues 第 5 条，也决定 leave 以后要不要马上把人带离船体。
5. **从 200–250 码外看船**（新）：在离码头点 200–250 码的岸上，船靠岸前后各 look 一次，看 `transports` 里有没有这条船，`state`、`departs_in_sec`、`distance` 各是多少。
6. （附加）羽月要塞第一次读到停靠时的 `departs_in_sec`（表里是 30 秒），以及一圈里在羽月要塞是不是只停一次。

### 测试、变异和合并的数字

六套测试在 `%TEMP%\2\s3f\new`（`git archive eb98e0c`）里依次在前台运行，带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，TMP / TEMP 指向 `%TEMP%\2\s3f\tmp`：decide 1,235、longmove 531、collector 282、common 179、lootplus 272、route 16 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（复制，没有建 junction）：86,977 项通过、0 项失败，38,158 行真实日志，0 行缺格式。

四个变异脚本在 wow-small3 里依次运行（工作树只读，改动在 `%TEMP%` 的副本里做），每个先跑基线。`mutations_small3.py`：基线（ShipWaitPoint、DeckCheck、test_gate、Backoff、Riding）通过，109 个全部被杀；其中 i 类 56 个（i1 的 "no 80 yd cap"、"cap 40 yd" 换成了 f2 的两个），这一轮新加 f1 7、f2 19、f3 3、r 类 9、f4 15 个；副本里 0 个 `__pycache__`。`mutations_breath.py`：基线通过，120 个全部被杀，0 个 `__pycache__`。`longmove/tests/mutations_danger.py`：基线 156 个测试通过，新测试在 27d8975 上 19 个全挂、修改轮测试在 cc7b8a1 上 9 个全挂，108 个全部被杀。`lootplus/tests/mutations_run.py`：三组基线（host 23、live 23、lp 272）通过，124 个全部被杀。

合并（`git merge-tree --write-tree`）：small-2（6104c14，merge-base 8d24529）没有冲突，树 d3a99a3。重叠的文件有 `decide/README.md`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/config.py`、`longmove/engine.py`、`longmove/tests/test_engine.py`、`决策树/通用-决策流程.md`。合并后的树 decide 1,288、lootplus 272 个测试通过，check.js 88,416 项通过、0 失败；longmove 568 个里 1 个失败（Issues 第 7 条）。lootplus-1b（d20eed6，merge-base b14080a）退出码 1，冲突只有 `longmove/engine.py` 一处（e06e328 和它合并也冲突）。两边都保留后，longmove 540、decide 1,235、lootplus 274 个测试通过，check.js 88,433 项通过、0 失败。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：常数 `DRY_MAX_YD`、`SWIM_YD_S`、`DECK_MOVE_MARGIN_S`、`ALL_OFF_S`（去掉 `DRY_MAX_WAITS`）；`route_rest`；`_begin_segment` 的 `walk_path`、`pier_rest`；`_ship_wait_cut` 记 `rest_yd`；`_land_check` 的 250 码和半个停靠时间规则；新的 `_to_dry`、`_dry_walk`、`_dock_s`、`_dry_miss`、`_sails_in`、`_last_resort`、`_leave_text`；`_carried` 的停靠后 settle 秒；`_deck_check` 的 `sails_in`、`late`、`leaving`；`_dock_ship` 的 `skip_dock`、`_dry_miss` 和最后一招；`_stay_on_land` 只看主力的标志；上船阶段、坐船阶段的 `sails_in` 和最后一招。
- `longmove/config.py`：`ship_dock_default_s`、`ship_dock_s` 表和它的校验 `_dock_entry`。
- `heal-guard-app/main.js`：`LONGMOVE_ONLY` 加 `deck_leave`。`heal-guard-app/renderer/renderer.js`：`deck_leave` 的格式，看不到船时 `deck_breath` 的文字，`DECK_WHY` 加 `breath`。`heal-guard-app/test/check.js`：这些格式和过滤。
- 文档：`longmove/README.md`、`heal-guard-app/README.md`。
- 测试：`longmove/tests/test_engine.py`（LowDeck，AubWorld 的 `leave_off_s`，ShipWaitPoint 的岸上点规则、停靠时间、错过一班，DeckCheck 的 move_to 门槛、审查模型、最后一招、上一轮存活的变异），`decide/tests/test_gate.py`（r15），`decide/tests/mutations_small3.py`（f1–f4、r 类）。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small3 diff fa6c4fb..eb98e0c`。探针（`docktab.py`、`probe_lr.py`–`probe_lr5.py`、`probe_b2x.py`、`mine.py`）和它们的输出在 `C:\Users\Administrator\AppData\Local\Temp\2\s3f\`；树的副本、临时副本 exp / exp2 / exp3、合并树和 TMP 目录审查后已删除。

</details>

VERDICT: NEEDS_CHANGES
