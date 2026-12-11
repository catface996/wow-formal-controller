# 小批次 3 第四轮修改复审：他回到船上交出就结束、码头阶段补发 move_to、记号只管一次停靠、shore_main 不认船上的主力（4ed4d68..3e3d48a）

审查范围：`git diff 4ed4d68..3e3d48a`，worktree `C:\Users\Administrator\Desktop\wow-small3`，分支 small-3，只有一个提交 3e3d48a。依据：review-small3-followup3-20261210（NEEDS_CHANGES）的第 1–4 条；Supervisor msg_e1df68322981、msg_0c11013bce27、msg_cd24e1ad16cd、msg_09bdbef6c2cc、msg_314d55adc34e（偏离 a、b、c 保留；"船的甲板不算干地"是硬规则）；msg_b375513bad02（这是 small-3 最后一轮）；审查期间的 msg_d6a82e1f14ae（17:36 米奈希尔港的现场情况）。行号都按 3e3d48a。

上一轮的三条和 shore_main 那一条都改好了。交出以后，只要有一份新鲜、并且是交出之后读的 status 说他在船上，交出就结束（`_handoff_back`）。被退避挡住的那次去岸上的 move_to，码头阶段也会补发（`_handoff_move`）。记号只管交出时的那一次停靠（`_ship_stops`）。8 条新测试在 95e2b70 的代码上全部失败，在 3e3d48a 上通过；197 个变异全部被杀；实现者报的四个探针和 26 次扫描的结果我都复现了。17:36 米奈希尔港坦克淹死，是到岸下船时出的事。small-3 从来没有说过要管这一段，所以这是新条目。

**Watch for:** 最后一招已经用过、船体又把交出的人带回甲板下时，现在他会重新被修。修的 move_to 把他带下船，他第二次被交出，船开走后按分开停下（他在岸上，最低的气 44.7–46.4）。扫描里有 6 种这样的情况，在 95e2b70 上结果是"到达"，但他的气掉到 0.0–8.7。新结果符合已有的决定，但要告诉 Supervisor（信息，confirmed，测试世界）。

17:36 米奈希尔港：下船那一刻，坦克被放进码头下 z −11.7 的深水。small-3 的代码里没有一处管到岸下船：longmove 的下船阶段不看水；W5 在他第二次潜水时就交回执行者；守护那边只剩"向上浮"，发了 39 秒，一码也没动（新条目，不属于 small-3，代码和日志 confirmed）。

`deck_handoff_back` 不进控制台。交出结束以后，控制台上那句"交给守护上浮，这一班长途移动不再给他发命令"就不对了（低，confirmed，不挡合并）。

**Verdict**: APPROVED

## High-level view

交出结束有三个条件：status 不超过 status_s + 1 秒（带视图的年龄）；读的时间在交出之后；transport 亮着。开船前检查和码头阶段都这样判断，所以旧的 status 结束不了交出。结束时没上去的次数清零，至少再有两次 board 修失败才会再交出，所以不会每一轮交出、结束地来回。扫描里每次停靠最多交出两次。

船停着时，读数断了超过 settle 秒，记号也会结束。但上船、坐船阶段原来的规则会先停下或判分开，所以 `_ship_stops` 在这里没有带来新的行为。今天日志里船的 id 是 64 位的 GUID，两条船不会共用一个 id。

扫描里有 6 种情况，从"到达，他的气掉到 0.0–8.7"变成了"分开停下，他在岸上"。这 6 种都是最后一招已经用过、他又第二次被交出。按 msg_e1df68322981 和 msg_cd24e1ad16cd（每趟一次）的规则，交出加上最后一招已用过，结果就是分开停下，95e2b70 里也是这样写的。以前能"到达"，靠的是上一轮第 1 条的漏洞：他在甲板下没人管。气到 0 会淹死，今天的现场就是这样，所以新结果更安全。代价是移动停下，船上四个人要由大副在对岸手动下船。

17:36 的现场：leave_transport 发出后的第一份读数里，坦克在码头下的水里，其余四人站在栈桥上（−3897.6, −597.3, 5.6），离坦克最后卡住的地方 27.9 码。W5 让他回到的"最后能呼吸的点"是他还在船上时记下的，很可能是甲板上的位置。之后 W5 在到岸 10 秒后就交回执行者。守护那边，他自己是主力，他自己的干点又都在 1 号图，只剩"向上"可用，而"向上"没有用。small-3 没改这些代码，这段也不在它的范围里。

<details>
<summary>Issues (4)</summary>

1. **6 种分开停下的情况要告诉 Supervisor**（信息，confirmed，测试世界）：最后一招已经用过、他第二次被交出时，按分开停下，他在岸上，船上四个人到对岸要手动下船。这符合决定，不用改代码。如果 Supervisor 更想让他坐船，要另做决定。
2. **控制台不显示交出结束**（低，confirmed）：`deck_handoff_back` / `deck_handoff_end` 不在 `LONGMOVE_ONLY` 里（heal-guard-app/main.js 520），控制台的 `deck_handoff` 却写着"这一班长途移动不再给他发命令"。可以把 `deck_handoff_back` 放进控制台，或者把那句话改成"除非他回到船上"。不挡合并。
3. **到岸下船进了深水，small-3 不管**（新条目，不属于 small-3，confirmed）：longmove 的下船阶段（engine.py 4297-4331）不看水；W5 的 `main_air` 在他还在船上时就记下了，很可能记的是甲板上的点（2549-2553，不看 transport）；`water_dives_max` 让 longmove 到岸 10 秒后就停下（2685）；主力自己落水、这张图上又没有自己的干点时，守护只有"向上"（breath.py 131、425、448）。要 Supervisor 定一条到岸的规则，候选见 Details。
4. **合并 small-3 + small-4 时要做的**（合并时做）：硬规则扩到 small-4 的三种干点和 longmove 的 `main_air` / `main_dry`；`_keep_dry` 加显式条件或测试；补守护那边的第 5 组测试；合并后重跑 BesideAub 的测试和 mutations_small3。见 Details 最后一节。

</details>

<details>
<summary>Details</summary>

### 对照：上一轮的条目、实现者的说法和要查的漏洞

```
上一轮第 1 条 交出后回到船上没人管   改好了。_handoff 的记号分支先调 _handoff_back（3612），结束时 st["miss"] = 0（3613），
                                    返回 False，他进 fixing，同一轮就修；码头阶段 _handoff_dry 先对每个记号调 _handoff_back
                                    （3726-3731），之后 _off_deck 照常叫他下船。测试 6501、6532、6629
上一轮第 2 条 码头阶段不补发          改好了。_handoff_move（3640-3647）由记号分支（3615）和 _dock_ship（3943-3945，在
                                    _handoff_dry 之后，只给 wet 的人）调用，moved 为真后不再发。测试 6556
上一轮第 3 条 记号留到下一次停靠      改好了。_ride 每轮先调 _ship_stops（4160-4161）；记号带 stop（3631）；离开这次停靠时
                                    mark["car"] = None，记 deck_handoff_end（3695-3696），wet 留着。偏离 b 收窄到 _handed_here
                                    （3698-3704、3537-3539）。测试 6586、6671、6708
上一轮第 4 条 shore_main             改好了。decide/trees/breath.py 431：指示器或主力自己的 status 里 transport 亮着就不算。
                                    测试 test_breath.py 1048；mutations_breath 的 s3 两个变异都被杀
旧的 status 结束交出                 不会。3657 要求年龄（带视图）<= status_s + 1、read_t > 交出时间；测试 6629 覆盖太旧、加视图
                                    年龄后太旧、交出前读的、不在船上、新鲜且在船上五种
被船体带着、在甲板下游泳             transport 亮，交出结束，这正是上一轮要的：时间窗里由 _under_deck 触发最后一招，窗外照常修
交出 / 结束每轮来回                  不会。再交出要两次新的 board 修失败，每次都要 board 之后读的新鲜 status；board 和 move
                                    轮流（3565），每 3 秒一次，两次交出至少隔 6–9 秒。扫描里每次停靠最多两次（1111 / 1119 / 1132）
_ship_stops：船停着、读数断了         记号结束，再出现的 docked 读数算新的停靠（测试 6671 的 "out of sight 4.5 s"）。原来的规则先
                                    起作用：上船阶段看不到船立刻判分开（4243-4246），坐船阶段 docked_here 为假、不在船上的人
                                    3 秒后判分开（4261-4284）；码头阶段最后一招已用过，记号只影响 _handed 和等船文字。没有新影响
_ship_stops：两条船共用 id           今天的 id 是 9223372036854952039 这样的 64 位 GUID，不现实
msg_314d55adc34e 偏离 a / b / c     a：码头阶段也补发一次；b：只对这一次停靠交出、又不在船上的人；c：没变
```

### 现在分开停下的 6 种情况

我在 `git archive` 的副本上重跑了实现者的扫描：BesideAub，board 报错，交出后过 after 秒，船体把 Owenblade 放回甲板下。数字是他最低的气（秒）。

```
最后一招  停靠  after(秒)        95e2b70                               3e3d48a
未用      30    1 / 3 / 6        到达，开船时无人，46.4                同左
未用      60    1–28（8 种）     分开，只有他在船上，31.7–46.4         到达，开船时无人，44.7–46.4（交出 1–2 次）
未用      60    32 / 36          到达                                  同左
已用      30    1 / 3 / 6        到达，五人在船上，12.2 / 17.1 / 19.1   同左（结束后修一次 board，记一行 deck_breath）
已用      60    1–20（6 种）     到达，五人在船上，0.0–8.7             分开，四人在船上，他在岸上，44.7–46.4
已用      60    25               到达，11.9                            到达，21.0
已用      60    28 / 32 / 36     到达，13.9 / 16.5 / 19.1              同左
```

这 6 种的过程都一样：交出结束 → 修 → 修的 move_to 把他带下甲板进水 → 两次 board 失败 → 第二次交出（then "split"）→ 去岸上的 move_to → 船开走后按"Owenblade 不在船上，队伍分开了"停下。交出加上最后一招已用过就判分开，95e2b70 的 docstring 就是这样写的（3597-3599），上一轮也没有反对。以前能"到达"，是因为他在甲板下没人管、气掉到 0，也就是上一轮的第 1 条，所以这不是倒退。要让 Supervisor 知道的是：移动停下的情况变多了，船上四个人要在对岸手动 leave_transport，而今天的现场说明到岸下船这一步本身就会出事。

### 17:36 米奈希尔港：到岸下船时被放进深水

现场跑的代码是 f297c2b（integrate），没有 small-3。我把这些文件复制到私有目录读：`logs/longmove.jsonl`、`logs/decide_Owen*.jsonl`、`logs/collector.jsonl`、`data/guards/Owentank.json`（17:44:45 的快照，带每个人的 trail）、`data/route/verify_cache.json`。采集器不把每一轮的 status 落盘，所以位置只能从这些文件里找。

```
17:33:38.78  在塞拉摩上 Proudmore's Treasure，五人，departs_in_sec 57.6
17:36:22.59  ride_stage leave，船在 [-3905.2, -585.8, 0.0]，五人 leave_transport
17:36:23.3   下船后的第一份位置（trail）：Owentank [-3925.3, -576.9, -11.7] 在水里；其余四人都在 [-3897.6, -597.3, 5.6]（栈桥上）
17:36:23.61  坦克守护：breath notice，剩 59.7 / 60 秒，no_air 0.0（他在船上时一直能呼吸，是下船时才落水）
17:36:26.52  ride_stage done（所有标志灭了），第 3 段步行开始
17:36:27.52  W5 dive n=1，air = [-3915.6, -576.9, 3.1]，halt 回到那里（17.7 码）
17:36:30.56  他在 [-3915.6, -576.0, 0.5] 能呼吸（breath ok）；17:36:31.59 air_ok
17:36:32.49  他在 z -1.9，又在水下，剩 59.8 秒；17:36:32.52 dive n=2（离第一次 13.8 码，在 stuck_reset_yd 20 码内）
17:36:32.61  stop："主力第 2 次……潜到水下没气（这段路线在水下，长途移动走不过去）……交回执行者"
17:37:02.59  守护：剩 30 秒并且卡住 10 秒 → stop_follow；17:37:03 起 move_to 正上方 z 28.09，到 17:37:42 共 14 次，
             progress 0.0，skipped：air "here"、shore_main "none"、shore_own "none"
17:37:43.65  剩 0.0 秒，no_air 71.2；17:37:45 死亡，尸体在 [-3916, -576, -1.9]
```

按今天的位置，small-3 的代码各处会做什么：

开船前检查只在上船的码头修人（`docked_here` 4261-4262）。到了目的地，它只给在船上、气在掉的人记一行 `deck_breath`（3532-3546）。今天他在船上时气是满的，所以这里什么都不会发生。

下船阶段（4297-4331）给五个人发 leave_transport，所有标志灭了 2 + status_s 轮就进下一段，不看谁在水里，也不记岸上的点。small-3 没改这一段（`git diff 8d24529..3e3d48a` 在 4290 之后没有改动）。

W5 在步行里（2636-2694）。`_air_track` 每一轮都跑，坐船时也跑（1442），而 `main_air` 只看能不能呼吸、不看 transport（2549-2553）。所以 dive n=1 时的"最后能呼吸的点" [-3915.6, -576.9, 3.1]，很可能是他下船那一刻在甲板上的位置（likely：比栈桥面 5.6 低 2.5 码；船的原点 z 0.0，在 13.7 码外）。他游到那个 x、y，只到了水面 z 0.5，上不去那个点。之后 swim_surface 用的是 `main_dry`（2555-2558），同样不看 transport。第二次潜水在 20 码内，`water_dives_max` 是 2（2685），longmove 就以"路线在水下"为由停下，可这段路线并不在水下；停下时他刚换过气，还剩约 60 秒。small-3 没改这些行。

守护的呼吸树里，small-3 的 WAYS 是 up、air、shore_main、shore_own（breath.py 131）。他自己是主力，shore_main 直接是 none（425 要求主力是别人）。他的干点都在 1 号图，shore_own 按图过滤后也是 none（448）。air 是 "here"。剩下的 up 发了 14 次都没动。small-3 在 breath.py 的改动（船上掉气记一行、shore_main 看 transport）不在这条路上。

最后一招、交出、干点等船、码头上的等点，都是上船那一侧的逻辑（`_dock_ship`、`_deck_check` 的 at_origin），到岸时不会运行。

日志里能找到近处的干点：其余四人下船时站的 [-3897.6, -597.3, 5.6]，离他卡住的 [-3915.6, -576.0, -1.9] 水平 27.9 码、高 7.5 码；`verify_cache.json` 里一条验证过的路线终点 [-3905.0, -592.0, 6.1]，19.2 码；17:44:45 Owenlight 就站在 [-3905.0, -592.0, 6.0]。这几个点都在栈桥面上，从他所在的水里能不能游上去，日志看不出来。longmove 不知道这些点（`r["dry"]` 是塞拉摩那一侧的），他的守护也不知道：他自己的干点在 1 号图，small-3 的守护也没有"去别的成员站的干地"这条路。

Owenlight、Owenblade 落水是在 17:37:55，位置 [-3752, -943, -2.2]；Owenheal、Owenfrost 是在 17:37:45，位置 [-3740, -949, -5.0]；最低都还剩 53.7–57.7 秒。这些地方离码头约 390–400 码，发生在 longmove 停下 80 多秒以后，和到岸下船无关。

归类：这是新条目，不属于 small-3。small-3 的范围（msg_e1fbdb931e51 / msg_62793c5505ad 和之后的决定）是奥伯丁上船这一侧和坐船途中，从来没有说过要管到岸下船。和合并有关的只有一部分：硬规则（"甲板不算干地"）也应该管 W5 的 `main_air` 和 W6a 的 `main_dry`。但只改这一处救不了今天的坦克：没有甲板上的点，`_main_air_point` 会因为上一个点在 1 号图而返回 None，他就停在 −11.7 不动。

供 Supervisor 选的候选：(a) 到岸 leave_transport 之后，有人的新鲜 status 说他在游泳、气在掉，longmove 让他 move_to 到一个刚下船、新鲜 status 说不在游泳的成员站的地方（今天就是栈桥上那四个人的点）；船还停着时，也可以再 board_transport 一次，再下船。(b) 到岸后刚开始的那段步行里，W5 的潜水不计入 `water_dives_max`，或者先做 (a) 再计。(c) 守护那边，主力自己落水、这张图上又没有自己的干点时，去别的成员站的干地。small-4 的 `dry_member` 最接近，但 17:37:02 时 Owenblade 按 trail 已经走到 [-3804, -782, 9.0]，离他约 234 码，合并后要看它会不会选到。

### 合并 small-3 + small-4 时要做的

1. 硬规则扩到 small-4 的三种干点：`on_dry_ground`（wow-small4 decide/trees/breath.py 632-640）、`dry_member`、`_keep_main_dry` 都要加上"新鲜 status 的 transport 亮着就不算干地"，主力在开着的船上时，它的轨迹点也不记。
2. longmove 的 `main_air`、`main_dry`（engine.py 2549-2558）：主力 transport 亮着的读数不记。small-3 的 `_track_dry`、`_dry_walk` 也读 `main_dry`，要一起确认。补一条测试：坐船到岸后的第一次潜水，W5 不回甲板上的点。
3. `_keep_dry`：加一个显式的"不在船上"条件，或者写一条测试，证明 gate 让在船上的那几轮不记干点（上一轮第 4 条）。
4. 守护那边的第 5 组测试（review-small3-followup2 的 Details，上一轮也列了）：船边水里的人在剩 30 秒并且卡住 10 秒、或者剩 20 秒时，要走向真正的岸，不选甲板上的人和点；他上岸以后主力在甲板上，"主力还在水里就在岸上等"不成立；治疗和法师的守护恢复跟随时，不能把他带回船边的水里。
5. 合并后重跑 DeckCheck（`retake_run` 那几条、BesideAub）、mutations_small3、mutations_breath。冲突的位置这次没有重查（不能跑 merge-tree），这一轮 engine.py 又改了约 115 行。
6. 到岸下船进深水（Issues 第 3 条）不是合并的任务。Supervisor 定了规则以后，测试要用今天的位置：坦克在 [-3925.3, -576.9, -11.7]，四人在 [-3897.6, -597.3, 5.6]。

### 测试、变异和探针

副本都在 `C:\Users\Administrator\AppData\Local\Temp\s3rev5\`，用 `git archive` 解出来，不是 git 仓库；运行时带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，TMP / TEMP 指向私有目录。

8 条新测试放进 `git archive 95e2b70` 的副本（只换 test_engine.py 和 test_breath.py），逐条运行，全部失败：`test_one_the_hull_takes_back_after_the_handoff_is_the_deck_check_s_again`（开船时船上是 ['Owenblade']）、`..._with_the_last_resort_spent_gets_the_fix_and_deck_breath`（没有修）、`test_the_handoff_s_move_held_in_the_last_resort_s_tick_goes_from_the_dock_stage`（分开停下）、`test_the_mark_is_for_the_stop_it_was_made_at`（1270 起一直 `_handed`）、`test_the_handoff_ends_by_a_fresh_status_read_after_it_saying_aboard`（没有结束）、`test_the_stops_of_a_ship_and_the_end_of_a_mark`（没有 `_stop_of`，接口失败）、`test_deck_breath_for_a_handed_one_aboard_or_from_another_stop`（没有 deck_breath）、`test_a_main_aboard_a_ship_is_no_shore`（主力在船上也给了点）。在 `git archive 3e3d48a` 的副本里，longmove 559 个、decide 1,236 个测试全部通过（包括这 8 条），副本里 0 个 `__pycache__`。

`mutations_small3.py` 在 worktree 里分 4 份并行运行，每份有自己的副本，先跑自己的基线：4 份基线都通过，197 个变异全部被杀（50 + 49 + 49 + 49），副本里 0 个 `__pycache__`，退出码都是 0。另外跑了 mutations_breath 的 s3 两个变异，都被杀。check.js、collector / common / lootplus / route 的测试和其余变异脚本，我没有重跑。

探针在 3e3d48a 和 95e2b70 的副本上各跑一遍：

- probe_retake：停 60 秒、交出 3 秒后放回甲板下。1119 deck_handoff_back（ride 阶段），1132 再交出，1140 其余人下船，开船时船上没人，到达（95e2b70：只有他在船上，分开）。交出 26 秒后放回：1141 在码头阶段结束，1143 leave_transport，到达。
- probe_retake_spent：停 30 秒时，1119 结束交出、修一次 board、1120 记一行 deck_breath，最低 17.1；停 60 秒时分开停下，他在岸上，46.4（95e2b70：到达，0.0）。
- probe_held：1113 码头阶段补发 move_to，1115 出水，开船时船上没人，下一班五人一起上（95e2b70：分开）。
- probe_mark：不重新放到甲板下时，第 3–5 次停靠不再有"交给了守护"；重新放时，第 4 次停靠给了他 5 次修，1291 再交出，分开停下，46.4（95e2b70：没有修，到达，1.5）。
- probe_exp 的 15 种组合是 9 / 2 / 4，两版输出逐字相同，也和实现者的输出相同。扫描结果见上面的表。

线上目录 `git status --short`：11 个修改（route/ 下 9 个，加 lootplus/config.json、common/config.json），15 个未跟踪（decide/skills 下 5 个 `.bak`，`r1.json`–`r10.json`），和预期一样，审查前后没变。我没有在线上目录写文件，日志是复制出来读的。副本、日志副本和输出都删了，探针脚本留在 `s3rev5\`；要重跑，先把 `git archive` 解到 `s3rev5\new`、`s3rev5\old`。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：新增 `_handoff_move`、`_handoff_back`、`_stop_of`、`_ship_stops`、`_handed_here`；`_handoff` 的记号分支先判断结束，记号带 `stop`；`_deck_check` 的 `deck_breath` 改用 `_handed_here`；`_handoff_dry` 先判断结束；`_dock_ship` 补发 move_to；`_ride` 每轮计停靠。
- `decide/trees/breath.py`：shore_main 不认 transport 亮着的主力。
- 测试：`longmove/tests/test_engine.py`（DeckCheck 7 条新测试和 `retake_run`），`decide/tests/test_breath.py`（1 条），`decide/tests/mutations_small3.py`（z1–z3，共 197 个），`decide/tests/mutations_breath.py`（s3，共 122 个）。
- 控制台和文档：`heal-guard-app/test/check.js`（两个新事件不进控制台），`heal-guard-app/README.md`、`longmove/README.md`。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small3 diff 4ed4d68..3e3d48a`。

</details>

VERDICT: APPROVED
