# 小批次 3 附加修改轮第二轮复审：码头上离船 40 码等、船开走以后再确认、船边水下交给守护（c039368..95e2b70）

审查范围：`git diff c039368..95e2b70`，worktree `C:\Users\Administrator\Desktop\wow-small3`，分支 small-3，一个提交 95e2b70。依据：review-small3-followup2-20261210（NEEDS_CHANGES）的第 1、2、4、6 条和 Details 里的五组测试；Supervisor msg_e1df68322981、msg_0c11013bce27、msg_cd24e1ad16cd、msg_09bdbef6c2cc；审查期间的 msg_314d55adc34e（三条偏离都保留；"船的甲板，停着还是开着，都不算干地"定为硬规则，在 small-3 + small-4 合并时检查和测试）。行号都按 95e2b70。

上一轮的第 1、2、4、6 条都做了。Supervisor 的决定只有一处没做到：交出那一轮的 move_to 被退避挡住、最后一招又在同一轮触发时，这个 move_to 永远发不出去（msg_0c11013bce27 第 4 点）。码头上的等船点改成了 `off_to`，`deck_all_off ok` 要等刚下的那条船开走 settle 秒才记，保底（`_handoff`）只认 board 之后读的新鲜 status。实现者报的数字我复现了：15 种组合是 9 / 2 / 4，11 条新测试在 c039368 上全部失败，177 个变异全部被杀。剩下的问题都出在交出的记号（`r["handoff"]`）的生命周期上：只有 `deck_ok` 会清掉它，而且它只按船的 id 记。

**Watch for:** 交出以后，他如果被船体带回船上、落在甲板下，就没有人管他了：longmove 不修他，最后一招不叫他下船，码头阶段也不再叫，开船后不记 `deck_breath`；守护那边，他的标志亮着，被 gate 挡住。探针里停 60 秒的船按分开停下，船上只有他一个人；最后一招已经用过时五个人照常坐船，他的气降到 0.0（中，confirmed，测试世界）。

退避挡住交出那一轮的 move_to、最后一招又在同一轮时，这个 move_to 永远发不出去，因为补发只写在 `_deck_check` 里。探针里 3 秒的挡住窗口就让他留在船体下，船开时被带走，按分开停下（中，confirmed，测试世界）。

同一条船下一次停靠时，记号还在：他再出问题，longmove 也不修、不记 `deck_breath`（低，confirmed，测试世界）。

shore_main 的风险在 small-3 现在的代码里是真的（breath.py 417-433 不看主力在不在船上），要在合并时加上。

**Verdict**: NEEDS_CHANGES

## High-level view

码头上的等船点和下船后的确认按 Supervisor msg_0c11013bce27 第 1、2 点做到了。船体 5 秒以后才再带人的 9 种组合都坐下一班；0 / 2 秒就带人的 6 种都记 `ok: false`，这几种还要看外场试验 4 d。

保底的计数按 Supervisor 第 5 点做到了，交出时会让其余四个人下船（第 3 点）。所有问题都在交出以后。交出的记号只在 `deck_ok` 时清掉，而且只按船的 id 认，结果有两种情况它管得太宽。一是他回到船上、落在甲板下：开船前检查、最后一招、码头阶段的 leave、`deck_breath` 都跳过他，守护也因为他在船上不动。二是同一条船转一圈回来再停靠：上一次的记号还在。偏离 b（开船后不给交出的人记 `deck_breath`）的理由是"他不在船上"，这两种情况下这个理由不成立。

偏离 a（退避挡住时补发一次 move_to）只在 `_deck_check` 里补发。交出落在最后一招的时间窗里时（停 26 / 30 秒的船都是这样），同一轮就转到码头阶段，`_deck_check` 不再运行；码头阶段又因为他还在水里而跳过他。退避时，交出那一轮离他上一次 board 修通常不到 pace_s，所以被挡住很常见。

shore_main 现在只看主力的 `swimming`，停着的船的甲板因此会被当成岸。small-3 里它排在 up、air 之后。small-4 把三种干点放在最前面，而且 `on_dry_ground`、`_keep_main_dry` 也不看在不在船上，合并以后其余四个人站着的甲板就是离他最近的"干地"。

验证：longmove 552 个、decide 1,235 个测试在 `git archive 95e2b70` 的副本里全部通过；mutations_small3 基线通过，177 个变异全部被杀。控制台格式我没有改判，所以没有跑 check.js。线上目录 `git status --short` 和预期一样：11 个修改（route/ 下 9 个，加 lootplus/config.json、common/config.json），15 个未跟踪（decide/skills 下 5 个 `.bak`，`r1.json`–`r10.json`），审查前后没变。

<details>
<summary>Issues (5)</summary>

1. **交出的人回到船上、在甲板下以后没人管**（中，confirmed，测试世界）：记号的船对得上时，`_handoff` 直接返回 True（engine.py 3602-3606）。`_last_resort` 不给他 leave（3716-3717）。`_off_deck` 因为 `_wet` 跳过他（4046），而 `_handoff_dry` 要读到"不在游泳"才清 `wet`（3650-3651）。开船后不记 `deck_breath`（3537）。守护被 gate 的 transport 检查挡住（decide/gate.py 91-97）。改法：这一轮有一份交出之后读的新鲜 status 说他在船上，就清掉记号（记一行），让他回到平常的开船前检查（修、`_under_deck`、最后一招的 leave）；标志亮着的人 `_wet` 不成立。补测试：BesideAub 里交出 3 秒后船体把他带回甲板下，停 60 秒时最后一招给他 leave，开船时船上没人；最后一招已经用过时，他会收到修和一条 `deck_breath`。
2. **退避挡住交出的 move_to、最后一招又在同一轮时，这个 move_to 永远发不出去**（中，confirmed，测试世界）：只有 `_handoff` 的记号分支会补发（3602-3605），而它只被 `_deck_check` 调用。最后一招在同一轮转到码头阶段（3729），发 move_to 时跳过他（3741），码头阶段的 `_stay_on_land` 也跳过他（4003）。改法：在 `_dock_ship` 里 `_handoff_dry` 旁边（3860），对 `wet`、`moved` false、有 `to` 的记号补发一次。补测试：在时间窗里交出，`_held` 在交出那一轮挡住他，下一轮码头阶段发出这一次 move_to，之后不再发。
3. **记号留到同一条船的下一次停靠**（低，confirmed，测试世界）：记号只记船 id（3621，`_handed` 3630-3635），只有 `deck_ok` 会清它；`deck_ok` 要求 `deck` 里有他（3527-3530），最后一招又把 `deck` 清空了（3729）。一条航线只有一条船，所以下一班就是同一个 id：他再出问题也不修、不记 `deck_breath`，等船的文字一直带着"交给了守护"。改法：交出他的那条船离开这里时，把记号里的船清掉（`wet` 留着，码头阶段照旧跳过他，直到他出水）；只对这一次停靠交出、又不在船上的人不记 `deck_breath`。补测试：第二次停靠时他又被放到甲板下，会收到修，等船的文字里没有"交给了守护"。
4. **shore_main 把停着的船的甲板当岸**（合并时做，代码事实 confirmed）：decide/trees/breath.py 417-433 只要求主力 `swimming is False`，不看 `transport`；small-4 的 `on_dry_ground` 和 `_keep_main_dry` 也是这样。合并时给这几处加"不在船上"的条件。自己的干点（`_keep_dry` 335-349）现在只靠 gate 的 transport 检查拦着，要加一个显式条件或一条测试。
5. **上一轮 Details 里的第 5 组测试（守护那边）还没写**（合并时做）：和 Supervisor 的硬规则一起写，见 Details 的"合并 small-3 + small-4 时要做的"。

</details>

<details>
<summary>Details</summary>

### 对照：上一轮的条目和 Supervisor 的决定

```
上一轮第 1 条 码头上等的点        做到。_last_resort 3727 off_to、3738-3744 同一轮给五人（交出的人除外）发 move_to、3753-3756 land = off_to；
                                 _stay_on_land 3987-3989 主力离它 3 码以上就走过去，3995 其余的人在 r["land"] 集合（最后一招把五人都记进
                                 early_left，所以 main_deck 为真），离它 12 码以上才叫；_leave_text 3824 "在码头离船 40 码的地方等下一班"。
                                 测试 6825（p10、p11）
上一轮第 2 条 deck_all_off        做到。_all_off_watch 3784-3789 记每人最新一份新鲜 status 和读的时间；3796-3800 deck_leave_still / retaken；
                                 3801-3803 一直看到船开走 settle 秒；3805-3810 每人都有开船以后读的 status、都不在船上才 ok true，否则
                                 3811-3813 ok false；3914 / 3918 / 3930 / 3935 的 final 带 aboard=stable。测试 6037（p1）、6085、6124（p5）、
                                 6167（p6 p7）
上一轮第 4 条 docstring           做到（3670-3672）
上一轮第 6 条 我的存活变异        p1 p5 p6 p7 p10 p11 都有测试（见上），mutations_small3 的 y1 / y2 里都被杀
Details 测试 1-4                  有：6208、6245、6312、6329、6376、6421、6441；第 5 组（守护）没写，见"合并 small-3 + small-4 时要做的"
msg_e1df68322981                 船边水里的人不触发最后一招：_under_deck 3677 仍要求 aboard。保底：两次 board 没上去 + 呼吸在掉才交出（3607-3613）
msg_0c11013bce27 (1)             等的点 = off_to：同上一轮第 1 条
                 (2)             船开走以后才确认：同上一轮第 2 条
                 (3)             其余的人也下：3708-3709 交出的人算触发，3716-3717 其余的人 leave
                 (4)             交出时 move_to 去岸上：3615-3620；退避挡住、最后一招又在同一轮时没做到（Issues 第 2 条）
                 (5)             只认 board 之后的新鲜 status：3573-3574 记 board_t，3607-3612 新鲜并且读在 board_t 之后才判断一次
msg_cd24e1ad16cd (a)             最后一招照旧五人 leave（交出的人不在船上，不发），时间窗 ALL_OFF_S 10 秒（216、3703）
msg_09bdbef6c2cc                 这个提交没改 _land_check / _dry_walk / _dock_s 和配置；route/ 没有改动（diff --stat 里没有）
```

### 交出以后又回到船上、落在甲板下

只要记号的船对得上，`_handoff` 就直接返回 True，不再看这一轮的 status（3602-3606）：

```python
        mark = hand.get(n)
        if mark is not None and mark.get("car") == cid:
            if not mark["moved"] and mark["to"] is not None:
                r["sent"].pop(n, None)
                mark["moved"] = self._resend(n, mark["to"], now)
            return True
```

他回到甲板上、什么问题都没有时，`deck_ok` 会把记号清掉（3527-3530）。落在甲板下就不一样了：`w` 里有 swimming / breath，记号留着，他不进 `fixing`。st 照样每轮更新，`_under_deck` 能认出他，但 `_last_resort` 把他算进 `hand`，`if n in hand: continue` 不给他 leave（3716-3717）。码头阶段的 `_off_deck` 因为 `_wet` 跳过他（4046）：`_handoff_dry` 要读到"不在游泳"才清 `wet`（3650-3651），而甲板下的人一直在游泳。开船后，只要他在记号里就不记 `deck_breath`（3537）。他自己的标志亮着，gate 的 transport 检查让守护什么都不做（decide/gate.py 91-97，CHAIN 121）。

探针 `probe_retake.py` / `probe_retake_spent.py`（BesideAub，board 报错；交出 3 秒后，船还停着，直接把他放回船上）：

```
                                   交出   放回   开船   开船时船上        结果                 交出到开船给他的调用
甲板下，停 30 秒                   1111   1114   1120   无人              到达                 1111 / 1114 / 1118 move_to，1115 leave
  （交出在时间窗里，同一轮转到码头阶段；1113 已经 deck_handoff_dry，所以 _off_deck 照常叫他下船）
甲板下，停 60 秒                   1111   1114   1150   只有 Owenblade    分开停下             只有 1111 那一次 move_to
  （1140 其余四人按最后一招下船，1142 deck_leave_still [Owenblade]，之后没有人叫他）
甲板上，停 60 秒                   1111   1114   1150   五人              到达                 1119 deck_ok，记号清掉，照常
最后一招已用过，甲板下，停 30 秒   1111   1114   1120   五人              到达，最低的气 17.1   只有 1111 那一次 move_to
最后一招已用过，甲板下，停 60 秒   1111   1114   1150   五人              到达，最低的气 0.0    只有 1111 那一次 move_to，没有 deck_breath
```

c039368 没有交出这一步。他在甲板下时由 `_under_deck` 触发最后一招，五个人一起下；最后一招用过了，也照常修，开船后记 `deck_breath`。所以这是交出带来的倒退，只是范围小。会不会发生，要看交出以后船体会不会再把船边水里的人带上。12-10 船靠岸时就是这样带上人的，上一轮探针 C 里测试世界的船体也是这样。BesideAub 把这条路关掉了（`off_until` 1e9），所以现有测试碰不到。这时控制台上只有那一行 `deck_handoff`，写的是"交给守护上浮，这一班长途移动不再给他发命令"。

### 退避挡住交出的 move_to，最后一招又在同一轮

补发写在 `_handoff` 的记号分支里，只有 `_deck_check` 调它，而 `_deck_check` 只在上船、坐船阶段运行。交出时离开船已经不到 10 秒（BesideAub 停 26 / 30 秒时分别是 5 / 9 秒），最后一招在同一轮触发，转到码头阶段。`_last_resort` 发 move_to 时跳过他（3741），码头阶段的 `_stay_on_land` 也跳过 `wet` 的人（4003）。退避时，`_resend` 只要他上一次调用不到 pace_s 就挡住（`_held` 1890-1903）。交出那一轮离他上一次 board 修只隔一两份新鲜 status（BesideAub 里是 1109 → 1111），而退避时 pace_s 是 3 秒，所以挡住是常见情况。

探针 `probe_held.py`（BesideAub，停 30 秒，board 报错，1110-1112 挡住 Owenblade 的调用）：

```
1111 deck_handoff moved false，sails_in 9，then all_off；同一轮 deck_leave（其余四人）
交出以后给 Owenblade 的调用：0 次；没有 deck_handoff_dry（他没动，一直在水里）
1120 开船，船体把船边水里的他带走（甲板下 z -2.2）→ "Owenblade 在船上，……还在码头：队伍分开了"
对照（不挡住）：1111 move_to，1113 出水，下一班五人一起上
```

船开走时会把船边水里的人带上，是测试世界的建模，实际要看外场试验 4 d。但不管会不会带，这条路上都没有做到 Supervisor 第 4 点要求的"交出时给他一次去岸上的 move_to"，他只能等守护到期再上浮：剩 30 秒以内并且卡住 10 秒，或者剩 20 秒以内。

### 同一条船再停靠时，记号还在

记号只记船的 id（3621），`_handed` 也只比 id（3630-3635）。最后一招把 `deck` 清空（3729），而 `deck_ok` 要 `deck` 里有他才清记号，所以下船以后，记号一直留到这一段结束。一条航线只有一条船，下一班就是同一个 id。探针 `probe_mark.py`（BesideAub，停 30 秒，board 报错）：

```
1111 交出 → 1111 最后一招 → 1113 出水（wet false）→ 1270 同一条船（The Bravery）再停靠，五人上船
1270-1299 坐船的文字："坐船：The Bravery docked；Owenblade 在船边水下上不了船，交给了守护"（29 轮）
第二次停靠时让他的第一次 board 落到甲板下（first_board_under）：1270 以后他没有一条 deck_fix，开船后没有 deck_breath，
最低的气 1.5，"到达目的地"
```

第二次停靠时最后一招已经用过了（每趟一次），就算没有这个问题，他也只能靠修和 `deck_breath`；记号把这两样也拿掉了。

### 三条偏离和 shore_main

Supervisor msg_314d55adc34e 已经定了三条偏离都保留，这里只说里面的真问题。a（退避挡住时补发一次）：码头阶段不补发，见 Issues 第 2 条。b（开船后不给交出的人记 `deck_breath`）：他回到船上（Issues 第 1 条）和同一条船下一次停靠（Issues 第 3 条）时记号都还在，所以要限制成"这一次停靠交出的、又不在船上的人"。c（`deck_handoff_dry`，只在长途页面）：没发现问题。

shore_main 的风险在 small-3 现在的代码里是真的。decide/trees/breath.py 417-433 的 shore_main 只要求主力活着、在同一张图、自己的 status `swimming is False`、而且不超过 STALE_S，不看 `transport`，所以主力站在停着的船的甲板上时，那里就算一个"岸"。small-3 的顺序是 up → air → shore_main → shore_own（131，`_next_way` 471-480），up 和 air 都没进展才会走到 shore_main；交出时 longmove 那一次 move_to 又会先把他带离船体，所以只有 small-3 时这条路不容易走到。自己的干点 `_keep_dry`（335-349）也不看 `transport`，现在靠的是 gate 的 transport 检查：在船上的那几轮到不了 `prepare`（gate.py 91-97、121）。longmove 交出时的 move_to 去步行路线上的干点、等船点或 `_land_of`，这些都不在甲板上。longmove 的 `main_dry`（engine.py 2555-2558）同样不看 `transport`，它用来定游泳的水面高度，也给 `_track_dry`（3311-3327）找路线上的点，合并时要一起确认它算不算在这条硬规则里。

### 合并 small-3 + small-4 时要做的

1. small-4 的 WAYS 把 dry_own、dry_member、dry_main 放在 up 之前。`on_dry_ground`（dry_member 用的）和 `_keep_main_dry`（dry_main 的轨迹）都只看 `swimming`，不看 `transport`。按硬规则加上"在船上（新鲜 status 的 `transport`）就不算干地"，主力在开着的船上时的轨迹点也不记。如果合并后 shore_main 还在，同样要加。
2. `_keep_dry`：加一个显式的"不在船上"条件，或者写一条测试证明 gate 让在船上的那几轮不记干点。
3. 上一轮 Details 里的第 5 组测试（decide/tests/test_breath.py）。赶路的守护里，他在船边水里、标志灭，主力和其余的人在停着的船的甲板上；剩 30 秒并且卡住 10 秒、或者剩 20 秒时，他要走向真正的岸（dry_own / dry_member / dry_main 都不选甲板上的人和点）。上岸以后，small-4 B 的"主力还在水里就在岸上等"不成立（主力在甲板上），治疗和法师的守护恢复跟随主力时不会把他带回船边的水里。再加一条：主力在开着的船上时，它的甲板点不进 `breath_main_dry`。
4. 本审查第 1–3 条如果在合并前修，合并后再跑一遍 BesideAub 的那几条测试。上一轮第 5 条列的合并冲突我这次没有重查（不能跑 merge-tree）。engine.py 这一轮又改了约 300 行，冲突的位置可能变了。

### 测试、变异和探针

两套测试在 `C:\Users\Administrator\AppData\Local\Temp\s3rev4\new`（`git archive 95e2b70`）里运行，带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，TMP / TEMP 指向私有目录：longmove 552 个、decide 1,235 个全部通过，副本里 0 个 `__pycache__`。

11 条新测试放进 `git archive c039368` 的副本（只换 test_engine.py）逐条运行，全部失败：`test_the_watch_logs_one_the_hull_takes_back`（`_all_off_watch` 没有 `aboard` 参数）、`test_the_hull_takes_all_five_back_ok_false_as_they_ride_it`（没有 `aboard` 字段）、`test_the_watch_s_ok_false_out_of_sight`（没有 `retaken`）、`test_the_handoff_after_two_failed_boards`（他还在 fixing 里）、`test_the_handoff_s_count`（没有交出）、`test_the_handoff_s_move_goes_once_the_backoff_lets_it` 和 `test_a_handoff_takes_the_others_off_and_all_wait_for_the_next_ship`（没有 `deck_handoff`）、`test_the_dock_stage_leaves_the_guards_one_alone`（码头阶段也给他 board）、`test_the_last_resort_for_one_the_guards_have`（不触发）、`test_a_handoff_with_the_last_resort_spent_is_the_split_stop`（'arrived' != 'stopped'）、`test_the_pier_wait_gathers_at_its_point`（在主力身边集合，不在 `off_to`）。前三条有一部分是因为接口变了才失败，不过它们断言的 `retaken`、`aboard`、开船后才 ok，正是这一轮改的行为。

`mutations_small3.py` 在 worktree 里运行（工作树只读，变异在私有 TMP 下的副本里做）：基线（ShipWaitPoint、DeckCheck、test_gate、Backoff、Riding）通过，177 个全部被杀，副本里 0 个 `__pycache__`，退出码 0。

复跑上一轮的 `probe_exp.py`（15 种组合，没有岸上点）：船体 5 / 10 / 60 秒后再带人的 9 种，开船时船上没人，`ok: true`（1154，开船后 4 秒），坐下一班；0 / 2 秒的组合里，leave 正常的 2 种坐了刚下的船，leave 失败或回答 OK 没下的 4 种分开，这 6 种都记 `ok: false`。

探针脚本 `probe_mark.py`、`probe_retake.py`、`probe_retake_spent.py`、`probe_held.py`（第 1–3 条的复现）和 `probe_exp.py` 留在 `C:\Users\Administrator\AppData\Local\Temp\s3rev4\`，副本和输出都删了。要重跑，先把 `git archive 95e2b70` 解到 `s3rev4\new`，脚本会 chdir 到那里。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：新增 `_handoff`、`_handed`、`_wet`、`_handoff_dry`；`_deck_check` 记 board 时间、调用 `_handoff`、不给交出的人记 `deck_breath`、`deck_ok` 时清记号；`_last_resort` 把交出的人算作触发、不给他 leave / move，没有岸上点时等在 `off_to`；`_all_off_watch` 一直看到开船后 settle 秒，加 `retaken`，final 带 `aboard`；`_leave_text`、`_fix_text` 的文字；`_stay_on_land` 的码头模式在 `off_to` 集合；`_board`、`_approach`、`_off_deck` 和上船阶段的走近都跳过 `wet` 的人；`_under_deck` 的 docstring。
- `heal-guard-app/main.js`：`LONGMOVE_ONLY` 加 `deck_handoff`。`heal-guard-app/renderer/renderer.js`：`deck_handoff` 的格式，`deck_all_off` 的 `sail_s`、`retaken`、`handoff` 和码头上的点。`heal-guard-app/test/check.js`：这些格式和过滤。
- 文档：`longmove/README.md`、`heal-guard-app/README.md`。
- 测试：`longmove/tests/test_engine.py`（`BesideAub` 5233，DeckCheck 的 11 条新测试和几条改动），`decide/tests/mutations_small3.py`（y1–y3，共 177 个）。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small3 diff c039368..95e2b70`。

</details>

VERDICT: NEEDS_CHANGES
