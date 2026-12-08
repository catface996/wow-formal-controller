# 码头阶段"提前上甲板"的返工（longmove 813030f + 33dba5e，对比 6d27fe7）

33dba5e 重写了码头阶段对提前上甲板者的处理。每个人的 transport 标志亮起，或者刚收到 leave_transport，都要稳定 settle 秒（2 + 2×status_s，实地 status_s 为 1，即 4 秒）才算数，这期间码头阶段只等。判定之后的路径会真正结束这一轮。等船点改成沿步行路线、离码头点 35 码的位置。船停着、时间够、但有人够不着时，远的人走到离船 33 码处。远端下船改为看标志。前次 12 项都有处理，其中第 7 项只改了码头这一处停下原因，第 9 项新增的等待没有超时。222 个测试通过，前次探针的三个场景现在都正常到达。

Watch for：settle 等待推迟了下船。从走上甲板到收到 leave_transport 约 6 秒（标志晚两轮，再加 4 秒 settle），开船前 6 秒内走上甲板的人会被船带走（confirmed，探针复现：主力在开船前 5 秒走上甲板，split 停下）。"走近"也没有退出路径：它按固定 5 秒的预算判断时间够不够，时间用完后没人叫停，主力继续走向 33 码的点，其余人跟着主力。如果甲板超过 33 码，开船时人刚好走上甲板（confirmed，探针：远的人离船 80 码以上，剩 16–17 秒时开始走近）。步行的路线丢失时，等船点的退路是朝步行起点的直线，在米奈希尔港离栈桥路线 27 码，多半在水里（likely）。

**Verdict**: NEEDS_CHANGES

## High-level view

标志跟踪、settle 和 `early_left` 修好了前次的第 2、3、4 项，返回值修好了第 1 项，远端下船看标志修好了第 6 项。电车路径没有变：tram 时跳过 `_dock_deck`、走近、集合点和上船阶段的标志判断，下车仍然是"每人 leave 成功，或标志连续关掉"就算完。没有找到会永远等下去的循环。shaky 窗口最长 settle 秒，off_deck 的反复最多持续到船开，船与船之间仍检查 `boat_wait_max_s`。唯一的例外是"五人都在船上但看不到船"这个新等待。

settle 的代价落在下船方向。码头阶段把"标志刚亮"也算作 shaky，这期间整轮只等，不发 leave_transport。前次要求 settle 是为了两件事：刚 leave 后的旧标志（`early_left` 已覆盖），以及判定谁已上船。给标志刚亮的人发 leave_transport 没有风险，不在船上的人只会被服务器拒绝。主力每次到米奈希尔港都会在步行结束后接着走到最后一步的点，也就是甲板上，所以每次靠岸都要过这个窗口：步行如果在开船前最后约 6 秒内结束，主力和跟着它的守护会被带走。

走近能不能做，只看 left ≥ need + 5 秒，不看要走多远。时间不够之后，没有人撤回主力的走近 move_to，其余人又按主力的位置集合，于是全队继续走向 33 码的点。这个点多半已在甲板上，人走上去后又进入 settle 等待，开船时还在甲板上。只有远的人离船 70–80 码以上时才会出现。

等船点的几何仍有不确定。在米奈希尔港，路线上 35 码的点夹在步行结束处（40.0 码，在栈桥上）和甲板上的那一步（32.3 码）之间，是否在甲板上不知道。路线丢失时的退路点在水里。

LagWorld 和 30 码甲板模型能复现前次的问题。在临时副本上做的变异检查发现，有四处代码改掉后没有测试失败，其中包括上面那个"标志刚亮"的 settle。

<details>
<summary>Issues (7)</summary>

1. **刚亮的标志推迟 leave_transport（阻塞）** — 从走上甲板到 off_deck 约 6 秒，开船前 6 秒内走上甲板的人会被带走。这班上不了时，标志一亮就把人放进 off_deck；settle 只用在"算作已上船"和"五人都在船上就坐"上。
2. **走近没有退出路径（阻塞）** — `APPROACH_S` 固定 5 秒，不算距离和走上甲板后的 settle，时间不够后主力仍走向 33 码的点。预算按最远者的距离加 settle 算；放弃走近时，把走近的人（包括主力）送回 `r["land"]`。
3. **路线丢失时的等船点** — 从战斗或休息恢复时已在码头 40 码内，`w["path"]` 为 None，退路直线在米奈希尔港落在水里。从栈桥重新出发时，等船点就是起点（可能在甲板上）。清空前保留最后一条路线，或沿主力走过的位置回退。
4. **35 码等船点可能在甲板上** — 它夹在 32.3 码（甲板上）和 40.0 码（栈桥上）之间。在米奈希尔港实测甲板边缘，或把 `ship_wait_yd` 设成 40。
5. **看不到船的等待没有超时** — 五人在船上但找不到船时，跳过了 `boat_wait_max_s`（探针等了 1491 秒）。这个分支也要检查超时。
6. **另两处 split 没有下船提醒** — 上船阶段（`engine.py:2378`）和坐船阶段（`2397`）的停下原因也写上"船上的人到了对岸要 leave_transport"。
7. **未被测试锁住的部分** — 补三个测试：开船前 5 秒走上甲板；远的人在 80 码外、剩 16 秒时走近；split 时船仍在 60 码内，停下后不再发调用。另外给"集合点跳过有标志的人"补一个断言。

</details>

<details>
<summary>Details</summary>

### 前次 12 项的状态

1. **已修**。`_dock_deck` 的三条判定路径返回 True，调用方 `engine.py:2321` 直接 return。`test_everyone_on_deck_early_rides_even_just_before_it_sails` 锁住了五人在甲板、开船前 9 秒的情形（改成返回 None 就会失败）。
2. **已修**。刚 leave 的人在 settle 秒内算 shaky（`engine.py:2187-2188`），这期间不上船。去掉这一项，`test_those_on_deck_too_early...` 会失败。
3. **已修**。同一机制下，开船前 1–2 秒 off_deck，下一轮的旧标志不再误报 split（前次探针场景 B 现在正常到达）。
4. **已修**。集合点只在等船时生效，跳过有标志和 shaky 的人，船停着时不会把人叫到离船 35 码以内。标志还没亮的人仍可能收到 move_to，但目标在岸上，结果是把他带下甲板。"跳过有标志的人"这一条没有测试锁住。
5. **部分**。路线上 35 码的取法见下文"等船点的几何"。
6. **已修**。船只在全员标志连续 2 + status_s 轮为关时才算下完。回复过 OK 但仍在船上的人，每 max(settle, resend_s + 1) 秒重发一次。电车规则保留（`engine.py:2415`、`2430-2432`）。
7. **部分**。码头 split 的停下原因提醒"到了对岸要 leave_transport"（`engine.py:2202`）。上船阶段的 split（`2378`，"X 没上去，Y 已经在船上走了"）和坐船阶段的 split（`2397`）没有这句提醒，Y 同样留在船上。
8. **README 已写明**为限制。
9. **已修，但没有超时**。见下文"看不到船时的等待"。
10. **README 已写明**为限制。
11. **已修**。LagWorld、30 码甲板、守护自己走上甲板、船停着时 move_to 会把人带下船、strict_board、fake_leave 都已建模。没有锁住的部分见下文"测试"。
12. **已修**。`SHIP_CLEAR_YD` 删掉了，`START_AT_MAIN_YD` 的注释还原。

### settle 推迟了下船（confirmed）

```python
shaky = [n for n in alive if (flags[n][0] and now - flags[n][1] < settle)      # 标志刚亮
         or now - r["early_left"].get(n, -1e9) < settle]                       # 刚让他下船
...
if shaky and (...):        # 只要有人 shaky，这个条件就一定成立
    self._wait("car", "等船上 / 岸上的状态稳定：...")
    return True
```

`engine.py:2187-2193`。第二个条件是多余的：shaky 的人要么标志亮着，要么在 `early_left` 里，所以"有人 shaky"就等于"整轮只等"。

探针 `lm_boat_probe2.py late_step_on2` 用 LagWorld，Owenlight 和 Owenblade 卡在 80 码外，所以这条船上不去，必须让甲板上的人下来。主力和两个守护在开船前 x 秒走上甲板。x ≤ 6 时，整个过程没有发出一次 leave_transport，船带着主力开走，split 停下；x = 7 时，off_deck 在走上甲板 6 秒后发出，离开船只剩 1 秒。strict_board 下结果相同。变异检查中，去掉"标志刚亮"这一项后 20 个 Riding 测试全部通过，没有测试依赖它。

修法建议：船停着、这班上不了（时间不够，或有人够不着又来不及走近）时，标志一亮就把这个人放进 off_deck。这样从走上甲板到发出 leave_transport 约 2 秒（标志晚的那两轮）。

### "走近"没有退出路径（confirmed）

```python
if not tram and far and car.get("state") == "docked" and (left is None or left >= need + APPROACH_S):
    self._approach(far, car, mem, now)            # move_to 离船 33 码，主力也在内
    return self._wait("car", ...)
if not tram:
    self._stay_on_land(alive, mem, car, mp, now)  # 不动主力；主力离船 ≥ 35 码时集合点 = 主力当前位置
```

`engine.py:2343-2347`，`APPROACH_S = 5.0`（`engine.py:100`），need = 10 + 0.2×5 = 11 秒。5 秒的预算没算上要走的距离，也没算上走上甲板后的 settle（约 6 秒）。走近一旦因为时间不够而停止，没有任何调用撤回已发出的 move_to。`_stay_on_land` 跳过主力，`_off_deck` 只管标志已稳定的人，而集合点就是那个正在走向 33 码点的主力。

探针 `approach_deck`：五人在离船 x 码处，船停着、剩 left0 秒，甲板半径 d。

- x 约 45–60 码：全部情况正常，一班上船。
- x 约 80–88 码、d = 34 或 36、left0 = 16–17：split，2–3 人被带走（strict 和宽松服务器都一样）。left0 ≥ 18 时正常。
- x 约 100 码：left0 ≤ 20 时 split。
- d = 30（33 码点不在甲板上）：不会 split，最坏是等下一班。

在实地，步行结束时主力离码头点不超过 40 码（tol），其余人在 group_yd（30）以内，一般只差 5–10 码，所以要有人掉得更远才会出现。米奈希尔港 33 码的点多半在甲板上，一旦出现，后果就是事故本身。

关于走进水里：在米奈希尔港，从码头点向栈桥路线上的人（40–84 码）连直线，33 码处的点离路线 1–6 码（按 seq 1131-1146 的步点计算）。其他码头没有数据。

### 等船点的几何

路线上的 35 码点（possible）。按 `logs/longmove.jsonl` 的步点，35 码的取点约在 (-3695.6, -607.6)，离码头点 35.3 码。它前面是甲板上的那一步，(-3696.7, -604.8)，32.3 码；后面是步行结束的位置，(-3693.6, -611.8)，40.0 码，当时主力还在栈桥上。甲板边缘在这 7.7 码之间的哪里不知道。如果 35 码点在甲板上，off_deck 后人会走回甲板，被再次挂上，又回到上面"settle 推迟了下船"的窗口。`_stay_on_land` 的 12 码容差也允许人站在比等船点离船更近 12 码的地方。需要在米奈希尔港实测甲板边缘。另一个办法是把 `ship_wait_yd` 设成 40，这个位置已知在栈桥上。有了走近，40 码多出的代价只是走几码。

路线丢失时的退路（likely）。`_wait_point` 用的是上一段步行的 `w["path"]`。从战斗或休息恢复时，`_resumed(replan=True)` 会把它清空（`engine.py:1137`），而 `_walk` 先检查到达、再重新规划。所以只要恢复时已在 40 码以内，就以 `path=None` 进入坐船段，退路是"码头点朝步行起点的直线"。米奈希尔港这次的起点是 (-3792.3, -783.3)，得到的点是 (-3722.4, -607.6)，在码头点（船下的水面）以西 13 码，离栈桥路线 27 码。`_land_of` 的退路（从船朝步行起点）同理。另一种情况是从栈桥上重新出发（split 停下后很可能这样做），起点在 35 码以内，等船点就是起点本身，而起点可能就在甲板上。

### 看不到船时的等待（confirmed）

`engine.py:2207-2209`：五人都在船上但找不到船时等待，并且返回 True，跳过了后面的 `boat_wait_max_s` 检查。探针中（全员在船、look.transports 一直为空）等了 1491 秒还在等，配置上限是 900 秒。实地只有采集的 transports 读不到时才会这样，概率低。

### 测试

在临时副本上逐项改代码、跑 Riding（20 个测试）。以下改动都有测试失败：去掉 `early_left` 的 shaky、远端只认 OK、远端不重发、去掉走近、五人在船上的路径返回 None、上船阶段不看标志。以下四项改了仍全部通过：

- 去掉"标志刚亮"的 settle；
- 集合点不跳过有标志的人；
- 去掉"看不到船"的等待；
- 码头 split 停下后返回 None。没被发现是因为测试里检测到 split 时，船已经离开码头 60 码，`car` 为 None，走不到 `_off_deck`。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：新增 `APPROACH_S`；坐船段开始时算 `land`（`_wait_point`），并记 `flags`、`early_left`、`left_t`；新增 `_dock_deck`、`_stay_on_land`、`_track_flags`、`_land_of`、`_approach`、`_off_deck`；码头阶段改为先调用 `_dock_deck`，加入走近和 off_deck 分支；上船阶段把标志稳定为开的人算作已上船；远端下船改为看标志并重发。
- `longmove/config.py`：新增 `ship_wait_yd`（35，10–60）。
- `longmove/tests/test_engine.py`：World 增加 strict_board、no_leave、fake_leave，在船上 move_to 的行为，leave 时清掉目标；新增 `LagWorld`（265）、`deck_world` 和六个测试（1408-1549）。
- `longmove/README.md`：坐船一节写了提前上甲板的处理、远端下船规则和两条限制；配置表加了 `ship_wait_yd`。

完整 diff：`git diff 6d27fe7 33dba5e -- longmove`（工作区 `C:\Users\Administrator\Desktop\wow-lm-boat`）。探针在仓库外：`C:\Users\Administrator\AppData\Local\Temp\lm_boat_probe2.py`、`lm_boat_probe3.py`（时间和几何场景）、`lm_boat_mut.py`（变异检查，在临时副本上改，不动工作区）。

</details>

Verdict: NEEDS_CHANGES
