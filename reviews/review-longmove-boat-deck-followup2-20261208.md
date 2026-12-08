# 船的码头阶段合并为 `_dock_ship`（longmove 6f8a72b，对比 6d27fe7）

6f8a72b 把船的码头阶段合成一个方法 `_dock_ship`（`engine.py:2177-2272`）。这班船带不走全队时，谁的标志一亮就给谁发 leave_transport，不再先等 settle。走近改为按最远者到 33 码的距离（7 码/秒）加 settle 和上船时间算预算，预算不够时把走近的人送回等船点。五人标志都亮时不让下船。前次两个必改项都已修好：探针里开船前 3–12 秒走上甲板、45–100 码外剩 16–28 秒走近，现在都不会分开。电车和正常上船没有回归。测试是 226 个（不是 227），全部通过。

Watch for：你判为等价的变异（`stable` 不再排除刚让下船的人）其实不等价（confirmed，探针）。放弃走近后，远的人下一轮可能已进入上船距离，同一班船又能上了；去掉排除后，刚下船的人会凭旧标志算作已上船，船开后判 split。代码是对的，只是缺测试。还有两处窄的残留：一是主力在开船前约 2 秒内自己走上甲板（confirmed，Menethil 模型的 60 个相位中出现 1 个）；二是五人检查会被刚被 move_to 带下船的人的旧标志骗过一轮（confirmed，探针）。

**Verdict**: APPROVED with suggestions

## High-level view

必改 1 已修。船停着但带不走全队时，`engine.py:2252` 对 `flagged` 调 `_off_deck`，从走上甲板到发出 leave_transport 约 2 秒，也就是标志晚显示的那两轮。开船前 2 秒内走上甲板的人仍会被带走，这个窗口靠 leave 救不回来，只能不让主力走上去。

必改 2 已修。预算在 `2217-2219`，送回在 `2254-2261`。在宽松和 strict 服务器、30/34/36 码甲板、远的人卡住或不卡住的组合下，探针都没有出现分开。放不下时第一班不走近；中途放弃时还剩 18 秒以上，甲板上的人当轮下船。

五人都在甲板上不下船：五个标志同时亮时成立，测试锁住了。但五人检查用的是原始标志，刚被 `_stay_on_land` 用 move_to 带下船的人，旧标志还会亮一两轮，可能凑成"五人都在"，那一轮就不发 leave。

建议 3 只做了一半：暂停清掉路线后会改用 last_path，但在码头 40 码内重新出发时没有任何路线，等船点仍是起点。建议 4（40 码）已改。建议 6 要求的测试都已补上，每个新测试在对应部分改掉后都会失败。

电车路径除去只属于船的几行，和 6d27fe7 相同。正常情况（全队走到码头、船靠岸、五人用 board_transport 上船）：普通码头 60 个相位全部一班上齐；Menethil 模型 56 个干净，3 个先下船再坐下一班，1 个落在上面的 2 秒窗口。

<details>
<summary>Issues (5)</summary>

1. **early_left 排除没有测试，且不等价（confirmed）** — 用 probe5 的场景补一个测试：放弃走近，甲板上的人下船，下一轮远的人进入上船距离，同一班船上齐。把 `2206` 的 `set(stable)` 改成 `set(flagged)` 在这个场景下同样会分开，也没有测试锁住，这一个测试能同时锁住两处。
2. **最后约 2 秒的上甲板窗口（confirmed，非阻塞）** — 船停着但带不走全队、主力离船不到 `ship_wait_yd` 且标志没亮时，也把主力送去等船点（`_stay_on_land` 现在跳过主力），在它走完最后一步之前拦住。
3. **五人检查被旧标志骗过一轮（confirmed）** — `2252` 判断"五人都在"时，不计入最近 settle 秒内被 move_to 送走或被要求 leave 的人。
4. **在码头附近重新出发时的等船点（confirmed，读代码）** — 起点在码头点 40 码内时，既没有 path 也没有 last_path，`_wait_point` 返回 None，`_land_of` 退到起点本身。可以沿主力走过的位置回退，或在 README 里写明这是限制。
5. **还没被测试锁住的部分（confirmed，变异检查）** — 以下各项分别改掉后，24 个 Riding 测试仍全部通过：预算里的 settle 项、"最远者"（max 改 min）、船离开视野后的 split 停下（`2237-2242` 去掉 return）、last_path 回退。

</details>

<details>
<summary>Details</summary>

### 必改 1：标志一亮就下船（已修）

`lm_boat_probe2.py late2`：用 LagWorld，Owenlight、Owenblade 卡在 80 码外，主力和两个守护在开船前 x 秒走上甲板。x = 3 到 12 时，off_deck 都在走上甲板 2 秒后发出，没有分开。x = 2 时标志在开船后才显示，主力被带走，停下原因里有 split 和 leave_transport 提醒。strict 服务器下结果相同（`lm_boat_probe3.py late_strict`）。把 `_off_deck(flagged…)` 改回 `stable` 后，`test_the_main_on_deck_just_before_it_sails_gets_off_at_once`（`test_engine.py:1537`）会失败。

正常到达时也会碰到这 2 秒窗口。`lm_boat_probe4.py normal` 里，主力和守护会自己走上 30 码甲板（Menethil 模型），以 3 秒为间隔扫 60 个船期相位。相位 162 时全队在开船前 2–3 秒到达，主力走上甲板，标志在开船后才亮，结果分开。原因是 `_stay_on_land` 从不移动主力，主力会继续走向最后一步的点。船停着但带不走全队时，如果主力离船已在 `ship_wait_yd` 以内，可以把它和其他人一起送去等船点，在它走上甲板之前拦住。如果它其实已经上了船、只是标志还没亮，move_to 也会把它带下来（测试世界就是这样建模的）。

### 必改 2：走近的预算和撤回（已修）

`lm_boat_probe2.py approach2` 和 `lm_boat_probe3.py strict` 覆盖剩 16–28 秒、甲板 30/34/36 码、人在 45–100 码外的组合，全部到达，没有分开。走近只在放得下时开始，例如最远者离船 68 码时需要 11 + 35/7 + 4 = 20 秒，剩 20 秒及以下的那班就不走近。`lm_boat_probe4.py stuck` 中，Owenblade 卡在 80 或 100 码外，其余人走近并走上 34/36 码甲板。预算用完时甲板上的人当轮 off_deck（还剩 18–23 秒），走近的人被送回，全员坐下一班。

预算中 settle 这一项没有被测试锁住。`test_no_walk_up_without_the_time_for_the_farthest` 是一个人在 80 码外、剩 17 秒，去掉 settle 后需要 11 + 6.7 = 17.7 秒，仍然不够，测试照样通过。"最远者"也没锁住，因为只有一个人在远处。剩 20 秒、两个人分别在 50 和 80 码外，这一个场景可以同时锁住这两项。

### 五人都在甲板上（成立，有一个缺口）

`lm_boat_probe4.py five`：五人在开船前 x 秒同时走上甲板。x ≥ 4 时都正常，x = 3 时有三人被带走。开船前 1 秒那一轮的追踪：

```
(1039, docked, 1.0, flags=[Owentank, Owenlight, Owenheal, Owenfrost, Owenblade])  -> 不发 leave
    Owenheal / Owenfrost 在 1038 已被 _stay_on_land 的 move_to 带下船，标志是旧的
(1040, moving, flags=[Owentank, Owenlight, Owenblade])                             -> 三人在船上，split
```

只有主力上甲板时，x = 3 还来得及，所以这里是五人检查多丢了一轮。要出现这种情况，Owenlight 和 Owenblade 也得在最后几秒走上甲板，概率很低。这一轮的等待文字写着"先上了船：先下来"，但其实没有发 leave。

### 你判为等价的变异

我不同意"刚让下船的人不算 settled"是等价的。下船确实只在这一轮带不走全队时发生，但"带不走"是按这一轮读到的、晚一两轮的位置算的。放弃走近之后，远的人下一轮就可能进入 40 码；同一班船还有 need 秒以上时，`2205` 会立刻上船，这仍是同一次靠岸。

`lm_boat_probe5.py`：主力和守护一开始就在甲板上，Owenblade 卡在 42–47 码外。预算用完后发出 off_deck，下一轮 Owenblade 出现在 36 码处。当前代码在 15 个场景中都在 off_deck 后 1 秒让五人上齐同一班船，下船的人收到了 board_transport。去掉 early_left 排除后，剩 20–22 秒的 5 个场景里，刚下船的三人凭旧标志被算作已上船，没收到 board_transport，船开后 ride 阶段停下："Owentank、Owenheal、Owenfrost 不在船上，队伍分开了"。把 `2206` 改成 `set(flagged)` 后，15 个场景全部这样分开。两处都应保留，并补测试。

如果你指的另一个变异是 `_stay_on_land` 里的 `shaky` 判断，那个确实等价：shaky 现在是 flagged 的子集，前面的标志判断已经把它们排除了。

### 建议 3、4、6

建议 3：`w["last_path"]`（`1986`）在暂停清掉 path 后仍保留，`_wait_point`（`2161`）会用它，所以前次米奈希尔港落在水里的退路点不会再出现。但如果在码头 40 码内重新出发（split 停下后很可能这样做），`_walk` 先判定已到达，不做规划，path 和 last_path 都是 None，等船点退到起点。`_land_of` 在起点离船不到 40 码时也返回起点。去掉 `or last_path` 后测试仍全过。

建议 4：`ship_wait_yd` 已改成 40，没有 config.json 覆盖它，只重启 longmove 就会生效。等船点和上船距离（`margin` 40 码）几乎重合，所以下船后坐下一班时，常常要先走近 7 码左右，预算多出约 5 秒。

建议 6：前次要求的三个测试都补了。"集合点跳过有标志的人"现在由 `test_everyone_on_deck_early_rides_even_just_before_it_sails` 锁住。split 测试断言停下后没有调用、也没有决定，但只覆盖船还在 60 码内的那条路径；船离开视野后的那条（`2237-2242`）去掉 return 后测试仍通过。

### 变异检查（`lm_boat_mut2.py`，临时副本，24 个 Riding 测试）

以下改动会让测试失败：off_deck 只发给 stable 的人、五人也让下船、预算固定 5 秒、不送回、看不到船时不超时、船在视野内 split 后不 return、集合点不跳过有标志的人、主力靠近停着的船时不改用等船点、board 阶段不看标志。以下改动后测试仍全部通过：去掉 early_left 排除、上船时把 flagged 算作已上船、预算去掉 settle、max 改 min、船离开视野后 split 不 return、去掉 last_path、`_stay_on_land` 去掉 shaky（只有这一项等价）。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：删掉 `APPROACH_S`；`_walk` 记录 `last_path`；`_wait_point` 在 path 为空时用 last_path；`_dock_deck` 和码头阶段里船的分支合并为 `_dock_ship`（上船、走近预算、送回、当轮下船、五人不下、split、看不到船时的超时）；board 和 ride 阶段船的 split 文字加上 leave_transport 提醒。
- `longmove/config.py`：`ship_wait_yd` 35 → 40。
- `longmove/tests/test_engine.py`：改了一个断言（没人被要求下船、只坐一班），新增 4 个测试（`1537-1619`），split 测试加了"停下后不再有调用和决定"的断言。
- `longmove/README.md`：坐船一节按 `_dock_ship` 重写，配置表改为 40。
- `reviews/review-longmove-boat-deck-followup-20261208.md`：前次复查。

完整 diff：`git diff 33dba5e 6f8a72b`（工作区 `C:\Users\Administrator\Desktop\wow-lm-boat`）。探针都在 `C:\Users\Administrator\AppData\Local\Temp`：`lm_boat_probe2.py`（改为 `why` 为 None 时不报错）、`lm_boat_probe3.py`、新增的 `lm_boat_probe4.py`（五人、卡住的走近、正常上船扫相位）、`lm_boat_probe5.py`（等价性场景，参数是源码根目录）、`lm_boat_mut2.py`（变异检查，加 `probe5` 参数会在每个变异副本上跑 probe5）。

</details>

Verdict: APPROVED with suggestions
