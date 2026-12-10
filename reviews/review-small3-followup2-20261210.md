# 小批次 3 附加修改轮复审：最后一招只认新读的"在船上、在游泳或掉气"，下船后五人都 move_to，下船后再确认，没有岸上点时码头原地等（c6f9698..e16638b）

审查范围：`git diff c6f9698..e16638b`，worktree `C:\Users\Administrator\Desktop\wow-small3`，分支 small-3，六个提交：95643b4（上一轮第 1、3 条）、b5010fc（第 2、4 条）、e5b7545（第 3 条：下船后的确认）、6fb86f3（第 6 条：q2 q4 q8 q9）、6ead64d（第 7 条：small-2 合并后那条测试）、e16638b（mutations_small3 的 i2、f4 改到新的行上）。依据：review-small3-followup-20261210（NEEDS_CHANGES，1 中 7 低）、Supervisor msg_2269fa712ca3（这一轮的 5 点），以及审查期间的新决定 msg_e1df68322981（同意偏离 1，加一条保底，评完后单独小提交）。行号都按 e16638b。

Supervisor 的 5 点都做了。最后一招现在只认这一轮新读的 status：年龄加记录本身的年龄不超过 status_s + 1 秒，读在他最后一次修和成功的 board_transport 之后，而且这份 status 要说他在船上、在游泳或呼吸条在掉。只比主力低的人、在船边水里显示不在船上的人都不触发。下船那一轮五个人都收到去岸上点的 move_to，leave 失败的人也收到；控制台的关键事件改成下船后读的 status 显示五个人都下来了才记（`deck_all_off`）；没有岸上点时照样下船，在码头原地等。探针里 LowDeck 23 次、status 晚到的 B2 27 次都没有误下船，12-10 的复现和退避的 15 次都在开船前下了船、船开时船上没人。剩下的问题都在下船以后。没有中项；结论是 NEEDS_CHANGES，因为 Supervisor 新定的保底还要加，下面第 1、2 条在同一段代码里，改动小，适合一起做。

**Watch for:** 没有岸上点时，leave 失败、已经走下甲板的人 3 秒后又被 `_stay_on_land` 叫回主力身边，也就是船边。船体在 10 秒内再带人的话，他会一个人被带走，队伍分开（低，confirmed，测试世界）。`deck_all_off ok` 只要读到一次"都下来了"就记，船体随后再把人带上，控制台不会知道：显示"全员下船了"，实际坐的是刚下的那条船，或者随后分开（低，confirmed，测试世界）。Supervisor msg_e1df68322981 的保底还没加，加法见 Details。和 small-4 合并有 7 处冲突，其中 engine.py 一处要两边合写；和 main 的冲突还在原处；和 small-2 没有冲突；三棵合并树解开后测试都通过。

**Verdict**: NEEDS_CHANGES

## High-level view

最后一招的触发按 Supervisor 第 1、3 点做对了，三条偏离我都同意，理由见 Details 的表。"在船上"这一条不会漏掉 12-10：02:09:36 那行 board 的 `walked_on` 是五个人，甲板下那两个人的标志也亮着。我原来的 LowDeck 模型改得对，原模型在 e16638b 上剩下的 2 次下船，都是他真的在甲板下。按今天守护日志的 217 行呼吸读数，status 年龄 p90 是 1.1–1.4 秒，超过 2 秒的只有 1 行，所以"新鲜"这一条在实际里几乎每轮都满足，不会把最后一招饿死。

下船那一轮的 move_to 在有岸上点时五个人都发，修好了上一轮第 2 条。没有岸上点时只有 leave 失败的人收到 move_to，去离船 `ship_wait_yd`、往步行起点方向的点；其他人留在 leave_transport 放下他们的地方。问题出在 `_stay_on_land` 的码头模式：它把主力站的地方当集合点，3 秒后又把走开的人叫回船边。测试世界里 15 种组合（船体 0 / 2 / 5 / 10 / 60 秒后再带人 × leave 正常 / 失败 / 回答 OK 但没下）有 7 种分开、4 种坐了刚下的那条船。临时副本里五个人都去那个点以后，分开 4 种、坐刚下的船 2 种、等到下一班 9 种。实现者的测试把船体不再带人的时间设成 60 秒，所以没碰到这个问题。

下船后的确认（`_all_off_watch`）看的是叫下船之后读的新鲜 status，这一点是对的。问题是第一次读到五个人都不在船上就记 `ok: true` 并收起监视，之后船体再把人带上就没人管了。我的探针 C（船体 0–2 秒后再带人）5 次和 P（没有岸上点、10 秒）里，控制台都显示"全员下船了"，五个人实际坐的是刚下的那条船；C2 里显示下船以后，那两个人又被带走，按分开停下。

Supervisor 的保底最好加在 `_deck_check` 里，每人那一段，记完这一轮的 status 以后、发修以前。"没上船"要按和 `_under_deck` 一样的新鲜规则来算：读在那次 board_transport 之后的新鲜 status 还显示不在船上，才记一次。交出的记号要放在 `r["deck"]` 以外，码头阶段几个发 move_to 的地方都要跳过他。我建议船还停在这里、这一趟最后一招还没用过时，让其余四个人也按最后一招下船，否则按分开停下。守护的上浮只在剩 30 秒以内（而且 10 秒没动）或 20 秒以内才动，交出以后他还会在水下待一段时间。

验证：上一轮的 8 条里，第 1、3、6、7 条改了，有测试；第 2 条在有岸上点时改好了，没有岸上点时见 Issues 第 1 条；第 4 条按 Supervisor 第 4 点做；第 5 条仍要外场试验 4；第 8 条（和 lootplus-1b 的冲突）随 loot+ 1b 进了 main，还在原处。六套测试、check.js 全过；四个变异脚本（137、120、108、124 个）全部被杀；我另写的 12 个变异杀掉 3 个，存活的 9 个里 6 个是真缺口，其中 3 个就在 Issues 第 1、2 条要改的代码上。和 small-2、small-4、main 的三棵合并树（冲突按两边都保留解开）上，五套测试和 check.js 都通过，上一轮和 small-2 合并后失败的那条测试现在也通过。

<details>
<summary>Issues (6)</summary>

1. **没有岸上点时，走下甲板的人又被叫回船边**（低，confirmed，测试世界）：`_last_resort` 只给 leave 失败的人发 move_to 去 `off_to`（engine.py 3640），码头模式的 `_stay_on_land` 却把集合点设成主力站的地方（3861-3864），主力留在 leave 放下它的地方，也就是船边。3 秒后离主力 12 码以上的人又收到回主力身边的 move_to（3871-3875）。探针：船体 5 秒后再带人、Owenheal 的 leave 失败：1141 去 `off_to`（离船 40 码），1144 被叫回 (6400, 796)，1147 又被船体带上，船开时只有他在船上，按分开停下。改法：码头模式下五个人都去 `off_to`，在那里集合（`_stay_on_land` 用 `off_to` 不用主力的位置）；测试用船体 5 / 10 秒后再带人的世界，不用 60 秒。请 Supervisor 确认"码头原地"指的是这个点，而不是 leave_transport 放下他们的地方。
2. **`deck_all_off ok` 只是一瞬间的确认**（低，confirmed，测试世界）：第一次读到五个人都不在船上就记 `ok: true`、收起监视（3688-3691），之后 3789 / 3793 / 3805 / 3810 那几处 `final=True` 找不到监视，什么也不记。探针 C（有岸上点，船体 0–2 秒后再带人，退避开 / 关 6 种里 5 种）和 P（没有岸上点，10 秒）里，`ok: true` 记完以后五个人又被带上、坐了刚下的那条船，控制台一直是"开船前全员下船了……下一班……等"；C2 里记了 `ok: true`，8 秒后按分开停下。改法：监视留到刚下的那条船离开这里 settle 秒以后。可以等到那时再记 `ok: true`；也可以照旧先记，但其间新鲜 status 又显示有人在船上，或者走 3793 这条"五个人都在船上照常坐"的路，就补一行 `ok: false`（`aboard`、`retaken: true`）。补一条测试：船体 1 秒后再带人的世界。
3. **Supervisor msg_e1df68322981 的保底还没加**（按决定在评完后单独小提交）：放在 `_deck_check` 每人那一段（3540-3552），用新鲜、读在那次 board 之后的 status 计"没上船"。交出的记号放在 `r["deck"]` 以外，码头阶段的 `_stay_on_land`、`_to_dry`、`_off_deck`、`_approach`、`_board` 都跳过他；记一行 `deck_handoff`。建议船还停在这里、这一趟最后一招还没用过时让其余四人也下船。测试见 Details。
4. **`_under_deck` 对 draining 的说明不对**（低，confirmed）：docstring（3583）写"state draining: it went down since the reading before"。实际上 state 是服务器给的呼吸条方向，采集器原样转过来（collector/record.py 98-109 `_breath`），没有比较两次读数。改成"服务器说呼吸条在掉"。
5. **和 small-4 合并：7 处冲突，engine.py 那一处要两边合写**（低，confirmed）：small-4 930baf1 在 `decide/README.md`、`decide/trees/breath.py`（docstring）、`heal-guard-app/renderer/renderer.js`（3 处）、`longmove/README.md`、`longmove/engine.py` 冲突。engine.py 合并后 3215-3220 要写成先 `self._ship_wait_cut(seg, mp)`，再 `bad = self._danger_path(mp, w["path"], seg) or self._water_path(mp, w["path"])`，水的检查也用截短后的路线。和 main 951bb00 的冲突还在 engine.py 合并后 188-219（两边的模块常数，都保留）。和 small-2 a68cb8a 没有冲突。三棵合并树解开后测试都通过。
6. **我写的变异 6 个真缺口**（低，confirmed）：p1（监视的新鲜不算记录本身的年龄）、p5 / p6 / p7（3793 / 3805 / 3810 三处 `final=True` 去掉）、p10 / p11（码头原地等时的集合）都没被测试杀掉。p5、p10、p11 会被第 1、2 条的测试覆盖；p1、p6、p7 各补一条断言（见 Details）。

</details>

<details>
<summary>Details</summary>

### 偏离的判断

```
1 "在甲板下" = 同一份新鲜 status 说在船上，并且在游泳 / 掉气；     同意（Supervisor 在 msg_e1df68322981 也同意了）。12-10 02:09:36 的 board
  在船边水里、显示不在船上的不触发，只再发 board_transport           行 walked_on 是五个人：甲板下那两个人的标志也亮着，这一条不会漏掉 12-10。
                                                                代价见探针 S：他的 board_transport 一直不起作用时，船开走按分开停下
                                                                （8 次里 8 次；eb98e0c 这 8 次都在开船前 9–10 秒让五个人下了船，第一班开船时
                                                                船上没人，之后在下一班也分开，因为这个模型里他的 board_transport 一直
                                                                不起作用）。保底见下面那一节
2 我的 LowDeck 模型被改了（船体再带他时放在低一层）               同意。原模型在 e16638b 上 23 次里下船 2 次（26 / 27 秒、X 4 秒），前一轮
                                                                Owenblade 都是在船上、比船低 2.2 码、在游泳：AubWorld 的 UNDER 里有他，
                                                                船体再带他时放到了 UNDER_Z。这已经不是"低一层、呼吸正常"，这时下船是对的
3 呼吸在掉 = breath.state == "draining"，不比较两次读数           同意。state 是服务器给的（collector/record.py _breath 原样转过来），
                                                                engine.py _air（297-301）和守护的呼吸树用的是同一个；比较两次读数要多等
                                                                一次新鲜读数。docstring 的说法要改（Issues 第 4 条）
4 码头原地等可能被同一条船再带上（测试用 leave_off_s 60）           同意要靠外场试验 4 d。但测试世界默认的 10 秒下，原地等的五个人船开时都被
                                                                带上（探针 P），leave 失败的人还会被叫回船边（Issues 第 1 条）
5 我的探针 C2 照样分开，但记 deck_leave_still / ok false           分开是对的（要外场试验 4）。我这次的 C2（leave 和 move_to 以后船体都马上
                                                                再带他）先记了 ok true，之后分开，没有 ok false（Issues 第 2 条）
```

新鲜规则在实际里够不够：守护日志（今天的 `logs/decide_*.jsonl`）带 `age_s` 的呼吸行共 217 行（`age_s` 和 longmove 的算法一样，是 status 年龄加上离采集那一轮的时间）。Owenblade 28 行，p90 1.1 秒；Owenfrost 54 行，1.2 秒；Owenheal 55 行，1.4 秒；Owenlight 26 行，1.1 秒；Owentank 54 行，0.6 秒，最大 3.0 秒，超过 2 秒的只有这一行。status_s 1 时门槛是 2 秒。

### 没有岸上点时码头原地等

`_last_resort` 在没有岸上点时（3640）：

```python
        to, movers = (list(dry), list(alive)) if dry is not None else (off_to, failed)
```

`off_to` 是 `_land_of(car)`，离船 `ship_wait_yd`、往这段步行起点方向的点。`_stay_on_land` 的码头模式（3861-3864）：

```python
        if r.get("land_how") == "pier":
            if (flags.get(self.main) or (False, 0))[0]:
                return
            land = mp                                  # the others stay with the main where it got off (on the pier)
```

接着 3871-3875 给离 `land` 12 码以上、标志不在船上的人发 move_to。主力的 leave 成功时它不动，站在 leave_transport 放下它的地方（测试世界里离船 3 码，在船体 20 码范围内），走去 `off_to` 的人就被叫回来。探针（`probe_trace.py`，12-10 的船，没有岸上点，船体 5 秒后再带人，Owenheal 的 leave 失败）：

```
1141  leave_transport 报错，move_to off_to (6390.4, 754.3)      Owenheal 离船 21 → 40 码（1144）
1144  move_to (6400.0, 796.0)：主力站的地方                       往回走，1147 离船 19 码，船体带上他
1150  开船：只有 Owenheal 在船上                                 → split
```

15 种组合（`probe_exp.py`，船体 0 / 2 / 5 / 10 / 60 秒后再带人 × leave 正常 / 失败 / 回答 OK 但没下），e16638b 和临时副本 exp（五个人都去 `off_to`）对比：

```
                          e16638b                      exp：五个人都去 off_to
等到下一班                 4（5 秒正常、60 秒三种）        9（5、10、60 秒各三种）
坐了刚下的那条船           4（0、2、10 秒正常，10 秒失败）  2（0、2 秒正常）
分开                       7                            4（0、2 秒的失败和回答 OK 没下）
```

没有岸上点的情形很少：每段走向码头的步行都从岸上开始，主力的 status 读到一次"不在游泳"就有这个点。不过一旦走到这条路，现在的实现会把 Supervisor 第 2 点（leave 失败的人也收到 move_to）在 3 秒后抵消掉。

### deck_all_off 的确认

`_all_off_watch` 第一次读到五个人都不在船上（每人一份叫下船之后读的新鲜 status）就记 `ok: true`，然后 `r["all_off_check"] = None`（3688-3691）。码头阶段还会照旧给标志亮着的人发 leave（`_off_deck`），但控制台只收 `deck_all_off`，不收 `deck_leave_still`、`off_deck` 和 `board`。探针（`probe2.py`，12-10 的船）：

```
C2：船体在 leave 和 move_to 之后马上再带那两个人
  1141 deck_leave；1143 deck_leave_still [Owenblade, Owenlight]；1144 off_deck；1145 deck_all_off ok true
  1145 / 1148 他们又在船上；1153 stop："Owenlight、Owenblade 走上了船，船开了……队伍分开了"
C：有岸上点，船体 1 秒后再带人
  1145 deck_all_off ok true；1148 五个人又在船上；1153 board walked_on 五人；1220 到达（坐的是刚下的那条船）
P：没有岸上点，船体 10 秒后再带人
  1143 deck_all_off ok true（how pier）；1151 五个人又在船上；1156 board walked_on 五人；1220 到达
```

eb98e0c 的控制台关键事件是叫下船那一行，同样不知道之后被带上，所以这不是倒退。只是 Supervisor 第 3 点要的是"确认下来了才记"，现在的确认在船开之前可能又不成立了。分开的情形有 stop 那一行，坐了原船的情形在控制台上没有任何提示。

### Supervisor msg_e1df68322981 的保底：加在哪里、要不要让其余的人也下船、要哪些测试

**加在哪里。**放在 `_deck_check` 每人那一段：3543-3546 记完这一轮的 `st["aboard"]`、`st["age"]`、`st["read_t"]` 以后，3551 的跳过条件和发修以前。在上船、坐船阶段，只有这里给算上了船的人发修；这里能直接用 `_under_deck` 的新鲜规则，晚到的 status 不会被算成"没上船"（B2 的教训）；`st` 在他回到甲板、`deck_ok` 时会被清掉，计数自然重来。具体做法：

- 发 board 修时（3555-3558，`how == "board"`）记 `st["board_t"] = now`，并把这次 board 标成还没判断；
- 这一轮的 status 新鲜（`st["age"] <= status_s + 1`），读在 `st["board_t"]` 之后，而且这次 board 还没判断过：说不在船上，`st["miss"] += 1`；说在船上，`st["miss"] = 0`。move 修不计数，也不清零。船停着、离开船还早时修是 board / move 轮流的（探针 S：停 60 秒时船边水里的人收到 10 次 board、6 次 move），move 也清零的话，要到开船前 9 秒内只发 board 时才可能连着两次；
- `st["miss"] >= 2`，这份 status 说不在船上，并且 `why` 里有 `breath`（新鲜的 draining）：交出。记 `r["handoff"][n] = now` 和一行 `deck_handoff`（`member`、`boards`、`why`、`left_s`、`sails_in`、`at`），以后这一趟不再给他发 board / move（加进 3551 的条件）。这一行建议也进控制台（`LONGMOVE_ONLY`，关键事件「水下呼吸」），Supervisor 才能把它和守护随后的上浮行对上。

交出的记号不能放在 `r["deck"]` 里：最后一招会把 `deck` 清空（3632）。之后码头阶段的 `_stay_on_land`（3871-3875）、`_to_dry`、`_off_deck`（3927-3930）、`_approach`、`_board` 都可能给他发 move_to 或 board_transport，这些地方都要跳过 `r["handoff"]` 里的人，直到一份新鲜的 status 说他不在水里了（`swimming` false），之后照常集合。他如果自己回到了甲板上（新鲜 status 说在船上，而且不在游泳、不在掉气），就清掉这个记号。

分开规则不用改。坐船阶段 4056-4057 在船停在这里、他还在 `deck` 里时不算分开；交出以后他的 `why` 至少有 `off`，一直在 `deck` 里。船开走 settle + 3 秒后，按分开停下。

**守护那边的时间。**small-4 的 `breath.due()`（small-4 decide/trees/breath.py 265-287）：剩 30 秒以上什么都不做（`breath_main_above` 开关默认关，而且主力要在他上面的水里）；剩 30 秒以内要"卡住"（10 秒里移动不到 1 码，不在站着打的战斗里）才上浮；剩 20 秒以内一定上浮。60 秒的呼吸条，交出时一般还剩 40–50 秒，所以交出以后他还会在水下待 10–20 秒，守护才开始走向干地。Supervisor 如果要他马上出水，longmove 就得在交出那一轮给他发一次去这段步行最后一个岸上点的 move_to，之后再什么都不发。这和"不再 move_to"不一样，请 Supervisor 定。small-3 的 gate 在他自己的标志亮着时不让守护动作，交出的人标志是灭的，不受影响。

**要不要让其余的人也下船。**建议要，但有条件：船还停在这里，这一趟最后一招还没用过。做法是让交出的人也算最后一招的触发（`wrong` 里记 `why: ["handoff"]`），时间窗不变（`ALL_OFF_S`）。其余四个人照最后一招 leave_transport、去岸上点；交出的人不发 leave（他不在船上），也不发 move_to。最后一招已经用过，或者船已经开了，就按 Supervisor 说的分开规则停下。理由：分开以后四个人在对岸、一个人在码头，要人工把队伍凑回来，至少两个航次；下船只多等一班（295 号路线约 4 分钟），用的是已经测过的代码（立刻 leave、去岸上点、这条船这次不再上、下船后的确认）。代价是交出的人要在码头阶段被跳过，直到他出水；还有 Issues 第 1、2 条的问题也会落到这条路上，要一起修。按探针 S 的时间和上面的计数（move 不清零），第二次 board 的结果出来时离开船还有约 5 秒（停 26 秒）、9 秒（30 秒）、15 秒（36 秒）、39 秒（60 秒）。在时间窗里交出，就马上下；更早交出，其余的人等到时间窗再下。立刻 leave 来得及：这一轮 D 组在开船前 7–12 秒、上一轮 B 组最晚在 5 秒触发，都在开船前下来了。

**要哪些测试。**

1. `_deck_check` 单元：在船边水里、标志灭、在游泳、呼吸在掉的人，两次 board 修以后，读在每次 board 之后的新鲜 status 都说不在船上，下一轮对他没有任何调用，只记一行 `deck_handoff`，之后也只有一行。反例要覆盖这些情况：status 读在 board 之前或者太旧（B2 那种晚到）不计数；呼吸不在掉（在水面游）继续发 board；两次 board 之间有一份新鲜 status 说他在船上，就清零；中间的 move 修不计数也不清零；在船上又在游泳 / 掉气的人永远不交出，走最后一招。
2. 一次完整运行：AubWorld 的变体（探针 S 的 BesideFail 加上"不在船上也在水下掉气"），修的 move_to 把他带下船，board_transport 报错或回答 OK 没用。交出以后到船开走，longmove 给他的 board_transport、move_to、leave_transport、follow 都是 0 次；船开走后按分开停下，stop 的原话不变。其余四人照常。
3. 如果加了"其余的人也下船"：在最后一招的时间窗里交出，四个人 leave、去岸上点，交出的人什么都收不到；他出水（新鲜 status `swimming` false）以后照常集合，等下一班，不分开。最后一招已经用过的那一趟，按第 2 条分开。
4. 变异：计数用了晚到的 status；在船上的 status 不清零；不看呼吸在掉；交出以后还发 board、还发 move；码头阶段还给他发 move_to；交出那一行每轮都记。
5. 守护那边（合并 small-4 以后，decide/tests/test_breath.py）：赶路的守护里，船边水里、标志灭、主力在停着的船的甲板上（不在水里）的人，剩 30 秒并卡住 10 秒、或剩 20 秒时走向干地（dry_own / dry_member / dry_main）。上岸以后，small-4 B 的"主力还在水里就在岸上等"不成立（主力在甲板上），治疗和法师的守护会恢复跟随主力。要写明这时它会不会把他又带回船边的水里。

### 探针

都在 `%TEMP%\2\s3g\` 的 `git archive e16638b` 副本上跑，用 test_engine.py 的测试世界。

```
LowDeck（e16638b 的测试模型）26–36 秒 × X 4 / 8 秒 + 停 60 秒     23 次下船 0 次，不分开；停 60 秒的到达 1220，和五个人在同一层一样
LowDeck（我在 eb98e0c 时的模型）                                  23 次下船 2 次（26 / 27 秒、X 4），前一轮他在船上、低 2.2 码、在游泳：
                                                                 是真在甲板下；停 60 秒的到达 1220
B2（FreezeAub，修之后 status 停 3 / 6 / 8 秒，停靠 18–26 秒）      27 次下船 0 次；deck_ok 在停住的时间过后；都到达，不分开
D（退避：status 每 3 秒、status_s 3、调用间隔 3 秒，look 每 0 / 1 / 3 秒，停 60 / 30 / 20 / 14 / 9 秒）
                                                                 15 次都在开船前 10–12 秒下船（停 9 秒的 7–9 秒），leave 没被扣，
                                                                 deck_all_off ok 在叫下船后 2–4 秒，开船时船上没人，最低的气 21.0 秒
E（飞艇，停 9 / 60 秒）                                           没有任何 deck 事件，只有到站的 5 次 leave
12-10 复现（停 60 秒，board_transport / move_to 都不起作用）        开船前 9 秒下船，sent / moved 五人，dry_yd 204，2 秒后 ok true，
                                                                 开船时船上没人，坐下一班，到达 1460，最低的气 19.7 秒
  （同上，look 不给 departs_in_sec，和 12-10 一样）               不下船，两人各一条 deck_breath（这部分没改）
C（船体 0 / 1 / 2 / 3 / 5 / 10 秒后再带人 × 退避开 / 关）          3 秒以上：开船时船上没人；0–2 秒（退避时 0–1 秒）：五个人又被带上、
                                                                 坐原船（和 eb98e0c 一样），但先记了 ok true（Issues 第 2 条）
C2（船体马上再带甲板下那两个人）                                  分开（同实现者说的）；先记 ok true，再分开
C3（Owenheal 的 leave 一直报错 / 回答 OK 没下，世界里一直不恢复）    第一班开船时船上没人（eb98e0c：他一个人在船上，分开）；1471 在对岸
                                                                 "Owenheal 20 秒没下来"停下，因为这个世界里他的 leave 一直不起作用
P（没有岸上点）                                                   见上面那一节
S（Owenblade 在船边水里，board_transport 报错 / 回答 OK 没用）      停 26 / 30 / 36 / 60 秒 × 2 种：8 次都按分开停下，开船前给他发了 4–10 次
                                                                 board；eb98e0c 这 8 次第一班都在开船前 9–10 秒下了船（之后在下一班分开，
                                                                 模型里他的 board_transport 一直不起作用）
```

### 测试、变异和合并的数字

六套测试在 `%TEMP%\2\s3g\new`（`git archive e16638b`）里依次运行，带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，TMP / TEMP 指向 `%TEMP%\2\s3g\tmp`：decide 1,235、longmove 541、collector 282、common 179、lootplus 272、route 16 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（复制，没有建 junction）：113,105 项通过、0 项失败，50,283 行真实日志，0 行缺格式。

四个变异脚本在 wow-small3 里依次运行（工作树只读，改动在 `%TEMP%` 的副本里做），每个先跑基线。`mutations_small3.py`：基线（ShipWaitPoint、DeckCheck、test_gate、Backoff、Riding）通过，137 个全部被杀（这一轮新加 x1 6、x2 1、x3 12、x4 5、x5 4 个，i2、f4 的 6 个改到新行上），副本里 0 个 `__pycache__`。`mutations_breath.py`：基线通过，120 个全部被杀，0 个 `__pycache__`。`longmove/tests/mutations_danger.py`：基线 156 个测试通过，新测试在 27d8975 上 19 个全挂、修改轮测试在 cc7b8a1 上 9 个全挂，108 个全部被杀。`lootplus/tests/mutations_run.py`：三组基线（host 23、live 23、lp 272）通过，124 个全部被杀。

我另写的 12 个（`mine2.py`，用 mutations_breath.py 的 harness，每个跑整个 `longmove.tests.test_engine`，基线通过，副本里 0 个 `__pycache__`）杀掉 3 个：p3（监视把开走的原船也当成"在这里"）、p4（监视只记每人第一份新鲜读数）、p8（监视期间 leave 失败不记 off_deck）。存活 9 个：

```
p1   3680  监视的新鲜不算记录本身的年龄（view_age_s）    → 补：记录 1.5 秒旧、status 1 秒旧时不算（_under_deck 有这条，监视没有）
p5   3793  五个人都在船上、照常坐原船时不记 ok false     → 第 2 条的测试会覆盖：确认之前船体就把五人都带上，船开走
p6   3805  看不到船、有人在船上要分开时不记 ok false      → 补：look 里看不到船（car None）的两条路
p7   3810  看不到船、五个人都在船上时不记 ok false
p10  3864  码头原地等时，其他人不向集合点走             → 第 1 条改完后补：集合点在哪、谁收到 move_to
p11  3862  主力标志还亮着时也向它集合                   → 同上：主力标志亮着的几轮，其他人不收到 move_to
p2   3684  监视不看是不是刚下的那条船                   基本等价：同一个码头一次只停一条船
p9   3550  时间窗里不修的条件只看游泳                   基本等价：甲板下掉气的人也在游泳
p12  3634  下船后再检查一次等船点                       基本等价：走到最后一招之前 land_checked 已经是 True
```

合并（`git -C C:\Users\Administrator\Desktop\wow-integrate merge-tree --write-tree`，merge-base 都是 8d24529）：main 951bb00 退出码 1，冲突只有 `longmove/engine.py` 合并后 188-219（small-3 的 `SHIP_WAIT_TOL_YD` … `ALL_OFF_S` 和 main 的 `EXIT_HOWS`、`LOOT_SEEN_KEEP_S`），两边都保留。small-2 a68cb8a 没有冲突，树 3b30719。small-4 930baf1 退出码 1，7 处：`decide/README.md` 591（`dry` 那一行：small-4 加了 `main_wait_s`、`ashore`、`shore_wait`，small-3 加了 `aboard`）、`decide/trees/breath.py` 124-138（docstring 的同一段）、`heal-guard-app/renderer/renderer.js` 12（呼吸说明）、627（类名表：small-3 的 `aboard`，small-4 的 `ashore`、`shore_wait`）、666-681（呼吸的几种格式）、`longmove/README.md` 297（日志事件列表）、`longmove/engine.py` 3215-3220（见 Issues 第 5 条）。在临时副本里按"两边都保留"解开以后（`resolve.py`；small-4 那一处 engine.py 按 Issues 第 5 条合写），三棵合并树上 longmove、decide、lootplus、collector、common 依次运行，再跑 check.js：

```
small-2（无冲突）   longmove 578  decide 1,301  lootplus 272  collector 282  common 179   check.js 113,115 通过 / 0 失败
small-4（7 处）     longmove 567  decide 1,257  lootplus 272  collector 282  common 179   check.js 113,122 通过 / 0 失败
main（1 处）        longmove 550  decide 1,235  lootplus 284  collector 282  common 179   check.js 113,131 通过 / 0 失败
```

全部通过。上一轮和 small-2 合并后失败的 `test_the_12_08_menethil_deck_under_the_new_default` 现在也通过。

### 外场试验清单（更新）

上一轮的 1–6 条不变。第 4 条（停着的船上 leave_transport，下船后会不会再被带上）现在还决定 Issues 第 1、2 条的影响有多大；4 a 记 leave 以后人落在哪里，正好回答"码头原地"在实际里是不是在船体下面。第 2 条的后一半（move_to 下船以后再发 board_transport 能不能回到甲板）现在也决定偏离 1 和保底：在船边水里的人 board_transport 能上船，保底就很少用到。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`_deck_check` 每人记这一轮 status 的 `aboard`、`age`、`read_t`，时间窗里只对在船上又在游泳 / 掉气的人不修；新的 `_under_deck`；`_last_resort` 用它，下船那一轮的 move_to（有岸上点给五人，没有给 leave 失败的人去 `off_to`），没有岸上点时 `land_how: pier`、`ship_wait how pier`，`all_off_check`；新的 `_all_off_watch`（`deck_all_off`、`deck_leave_still`）和码头阶段的 4 处 `final=True`；`_leave_text` 的码头说法；`_stay_on_land` 的码头模式；`_off_deck` 在监视期间 leave 失败也发 move_to；`_resend` 返回是否发出。
- `heal-guard-app/main.js`：`LONGMOVE_ONLY` 的 `deck_leave` 换成 `deck_all_off`。`heal-guard-app/renderer/renderer.js`：`deck_all_off` 的 ok / not ok 格式。`heal-guard-app/test/check.js`：这些格式和过滤。
- 文档：`longmove/README.md`、`heal-guard-app/README.md`。
- 测试：`longmove/tests/test_engine.py`（AubWorld 的 move_to 下船、LowDeck 改成一直低一层、FreezeAub、StuckAub；DeckCheck 的条件、旧读数、低一层、status 晚到、五人 move_to、码头原地等、确认、q2 q4 q8 q9；12-08 那条测试放宽到 45–49 秒），`decide/tests/mutations_small3.py`（x1–x5，i2、f4 改行）。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small3 diff c6f9698..e16638b`。探针（`probe.py`、`probe2.py`、`probe_exp.py`、`probe_trace.py`、`probe_s.py`、`mine2.py`、`resolve.py`）和它们的输出在 `C:\Users\Administrator\AppData\Local\Temp\2\s3g\`；树的副本、临时副本 exp、旧树 old、合并树和 TMP 目录审查后删除。

</details>

VERDICT: NEEDS_CHANGES
