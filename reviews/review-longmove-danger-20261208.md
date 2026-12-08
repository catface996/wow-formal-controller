# 长途移动遇到高等级怪：拒绝出发、路上停下（a0466d6，基于 1b5eeee）

这次提交让长途移动记住比主力高 `danger_levels`（5）级以上的敌对怪，并在三个时点检查路线：start 时（终点 60 码、每段步行的直线 40 码）、每次 path_plan 之后（整条路线 40 码）、走路时（视野里前方 100 码路线 40 码）。命中就拒绝出发，或者让主力原地停下交回执行者，落实 Supervisor 2026-12-08 的决定"终点或路线经过的怪比队伍主力高 5 级以上，就拒绝或绕开"。记忆按地图和名字存，每只最多 20 个相距 25 码的地点，写在 `data/longmove/danger.json`。"路线要比主力现在近 5 码才算"这条规则用来保证从怪旁边能走开。种子脚本从 module 2 的撤退日志补进 Mor'Ladim 等 5 只怪；198 个测试全部通过。

**Watch for：** "走开"规则按单个地点算，在 Mor'Ladim 这种留下一串地点的巡逻怪的区域里不成立。用种子数据模拟，从 00:31 团灭时的战斗点往 16 个方向各走 300 码，全部被拒绝（confirmed）。执行者唯一的办法是带 `ignore_danger`，可它把这只怪在视野里的停下也一起关了，偏偏是在他最可能出现的地方（confirmed）。另外：start 对第一段步行的直线检查和第一轮 path_plan 后的检查重复，只会多出误报（confirmed）；飞行之后同一张地图上的步行段，会把"主力到落地点"的飞行连线当成步行路线去查视野里的怪（confirmed，已模拟）；`{"entries": null}` 这样的文件会让服务起不来（confirmed）；在临时副本里做变异测试，有 12 处检查去掉后测试仍然通过（confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

记忆的来源是采集记录里的 `mobs`。这份列表由五个人的 look 合并而成（`collector/record.py` 的 `merge_mobs`），所以只有其他队员看见的怪也会被记住。三个检查点都按主力**现在**的等级比，都用平面距离，也都套用"比主力现在近 5 码"的规则。route 的每段都带 `map`，换了地图的步行段只查记忆，不查视野，所以问题出在同一张地图上。

"走开"规则对单个地点有效，对一串巡逻地点无效。主力站在 Mor'Ladim 的 8 个地点中间时，往任何方向走都会靠近其中某一个。这正是团灭后的处境，也正是 `danger.py` 文档里写的"a party next to Mor'Ladim must be able to walk off"。这是本次唯一的阻塞问题。改法是按怪判断，不按点判断：主力已经在某只怪的范围里时，只看终点是不是更深。

`ignore_danger` 是执行者唯一的开关，而且一开就是整趟、三个检查点一起关。为了绕过一次记忆里的误报，执行者就得放弃"他真的出现在前方时停下"这层保护。

start 时的直线检查对从主力出发的那一段是多余的：第一轮就会在发出第一步之前检查真实路线。飞行后同一张地图上的步行段，视野检查把飞行连线也当成了路线，和 README 不一致。终点检查不考虑 `stop_short_yd`。

走路时原地停下和其他所有停下的做法一致。检查排在战斗、撤退、交通工具、休息、拾取这些暂停之后，所以不会打断它们，也不会在坐车、飞行时触发；暂停结束后的重新规划会经过 path_plan 检查。只有"赶路不还手"（hold）时它会改变 module 2 的状态：主力站住，hold 就变成就地战斗。停下的说明缺少离主力的距离，同一只怪的名字会写两遍。

线程和开销都没有需要改的地方。`danger_state()` 在 HTTP 线程里不拿锁读记忆，写者只有 tick 线程一个；`list(self.entries.values())` 在 CPython 3.12 的 GIL 下一次完成，地点列表在 `max()` 遍历时被增删，最坏只是这一次的 `places` / `last_at` 不准。空闲时每 2 秒的 `view()` 是读约 7 KB 的 snapshot 加一次 `GET /api/party`（超时 1.5 秒），都在 walker 锁里，所以采集服务卡住时，一个 start 拿锁最多多等 1.5 秒。

持久化的问题都在边缘情况：`entries` 不是列表时 Walker 构造会失败；读不懂的文件被当成空记忆，很快就被覆盖，也没有日志；退出时不保存；种子脚本只靠 README 提醒要先停服务，而且是直接写文件。worktree 里的 `data/` 是普通目录（只有 `logs` 是 junction），在这里跑种子脚本写不到正式文件。

作者逐一去掉检查、每次都有测试失败，这一点成立。但另有 12 处去掉后测试仍然通过，包括 start 时的视野检查、"终点就是当前位置"、path / ahead 的 `ignore_danger`、移动中学习，以及重新规划时的"走开"规则。

<details>
<summary>Issues (11)</summary>

1. **巡逻区里走不出去（阻塞）** — `Memory.hits` 的"近 5 码"按每个地点单独判断，站在 Mor'Ladim 的地点中间时 16 个方向全被拒绝（confirmed）。改成按怪判断：主力已在这只怪某个地点 `danger_path_yd` 以内时，只有终点离它最近的地点比主力现在更近 `APPROACH_YD` 才算（视野检查照旧），并用这 8 个种子地点加一个测试。
2. **ignore_danger 连视野一起关** — 带上名字后，这只怪真的出现在前方也不停（confirmed）。让 `ignore_danger` 只跳过记住的地点，视野里的停下另设一个参数，或者干脆不能跳过。
3. **第一段步行的直线检查多余** — 第一轮 path_plan 后的检查在发出任何一步之前就会停下，直线检查只会多出误报（confirmed）。去掉从主力出发那段的直线检查，或者只给 warning。
4. **飞行后同图步行段的视野检查** — `live_hits` 收到的是 `[主力, a, b]`，飞行连线也被当成路线；模拟中一只在主力西边 60 码、和第一段步行方向相反的怪拒绝了第 3 段（confirmed）。视野检查只对第一段做（和 README 一致），或者只传 `[a, b]`。
5. **stop_short_yd 不参与检查** — 终点和最后一段按完整终点算，带 `stop_short_yd` 打算停在 60 码以外也会被拒绝（confirmed）。改成按实际停下的点算。
6. **坏文件让服务起不来** — `{"entries": null}` 或数字会让 `Memory()` 抛 TypeError，而 `_load_danger` 的 try 没有包住构造（confirmed）。把构造放进 try，或者先确认 `entries` 是列表。
7. **坏文件被悄悄覆盖** — 读不懂的 `danger.json` 被当成空记忆，下一次学到东西就覆盖掉，种子数据丢了也没有日志（confirmed）。像 outbox 那样留一份 `.bad` 并记一条日志。
8. **种子脚本和运行中的服务互相覆盖** — 只靠 README 提醒（confirmed）。脚本先探一下 8772（`GET /api/longmove/danger` 有回答就拒绝，除非 `--force`），并改用临时文件加 replace。上线在主目录按"停 longmove → 跑种子 → 启 longmove"的顺序做。
9. **退出时不写记忆** — 最后不到 30 秒学到的会丢（confirmed）。在 `__main__` 的 finally 里，dirty 时写一次。
10. **停下说明缺距离、名字重复** — 前方停下只写"离路线 N 码"，hit 里有的 `from_main_yd` 没写进去；同一只怪记忆和视野各命中一次时写成"Mor'Ladim…（另有 Mor'Ladim）"（confirmed）。加上离主力的距离，按名字去重。
11. **测试缺口** — 12 处变异测试仍然通过（confirmed）。至少补上：巡逻轨迹里走开、start 时视野里的怪、终点就是当前位置、path / ahead 的 `ignore_danger`、移动中学到的怪拦下下一次 start、重新规划时从记住的地点旁边往外走。

</details>

<details>
<summary>Details</summary>

### Mor'Ladim 巡逻区里的"走开"规则

`Memory.hits`（`longmove/danger.py` 125–145）对每个记住的地点 q 单独判断：路线离 q 不超过半径，**而且**比主力现在离 q 近 `APPROACH_YD`（5 码）以上，才算命中（138 行）。对单个地点，往外走的路线最近点就是起点，永远不会命中，`test_a_move_away_from_one_is_not_held_back` 测的就是这种情况。巡逻怪留下的是一圈地点，主力站在中间时，不管往哪边走，总有某个地点会被路线靠近。

把种子脚本从真实日志学到的 8 个地点（只读重算，没有写文件）画出来，坐标相对 2026-12-07 00:31 的战斗点 P（-10455.1, 404.4）：

```
  +30 |        5      1
    0 |  2       P
  -15 |                   7     8
  -30 |  3
  -60 |   4                6
      +----------------------------
       -50  -25  0    +25  +50  +75   （码）
```

从 P 往 16 个方向各走 300 码直线，用 `hits(0, [P, B], 40, 28, 5, (), P)` 判断，16 个全部命中。从 2026-12-08 00:41 的战斗点（-10388.9, 413.7）出发，16 个里有 11 个命中。`_danger_path`（engine.py 447–462）用的是同一个函数，起点同样是主力，所以就算去掉直线检查，第一轮 path_plan 后也会停下。

结果是团灭、复活之后，从墓地出发的任何一次长途移动都会被拒绝。README 那句"站在 Mor'Ladim 旁边往外走不会被拦住"只对单个地点成立。执行者只能带 `ignore_danger: ["Mor'Ladim"]`，于是走出巡逻区的这一趟里，他真的出现在前方也不会停（见下一节）。

建议按怪判断，不按点判断：主力已经在这只怪某个地点的 `danger_path_yd` 以内时，这只怪只看终点。

```python
here_d = min(d2(q, here) for q in e["pts"])
if here is not None and here_d <= radius:      # 已经在它的范围里：往外走不拦，往深处走才拦
    end_d = min(d2(q, pts[-1]) for q in e["pts"])
    hit = end_d < here_d - APPROACH_YD
```

这样做的代价是：从巡逻区一侧穿过中间走到另一侧再离开，记忆这一层拦不住。视野检查不受影响，他出现在前方时照样会停（前提是没有被 `ignore_danger` 关掉）。

### 出发时的直线检查，以及 ignore_danger 的范围

`_danger_start`（engine.py 409–445）检查每段步行起点到终点的直线。从主力出发的那一段，第一轮 tick 会先 `_plan_walk` → path_plan → `_danger_path`（1897 行）检查真实路线，然后才 `_send_step`，这时主力一步都还没走。所以对第一段来说，直线检查漏掉的由真实路线检查兜住，它多报的却没有兜底：路线绕开了、直线却经过 40 码以内时，start 就被拒绝。直线检查唯一的好处是能在 start 的回答里同步拒绝，而 path 检查要到第一轮才停，执行者要通过 wait 或 notify 才知道。

误报之后执行者只能带 `ignore_danger`。这个名字在 `_danger_path` 和 `_danger_ahead` 里也生效（455、479 行，读的都是 `req["ignore_danger"]`），所以一次直线误报会让这只怪在整趟里都失去保护，包括 path_plan 的真实路线检查和视野里前方的停下。如果 `ignore_danger` 只跳过记住的地点，执行者说"我知道他在这一带出没，照样走"时，"他真的就在前面"仍然会停。

飞行之后在同一张地图上的步行段，视野检查调用的是 `live_hits(mobs, here, [a, b], ...)`（436–438 行），而 `live_hits` 会把路线拼成 `[mp] + ahead`（danger.py 167 行），也就是 `[主力, a, b]`。主力到 a 这一截是飞行，不是步行。模拟：第一段向东走 200 码到飞行管理员，飞到西边 2000 码外，然后第 3 段步行；一只 35 级怪在主力西边 60 码、在视野里。start 被拒绝，回答是"第 3 段步行路线上有高等级怪：Mor'Ladim …离路线 5 码"，可这一趟走路的方向正好背离它。README 写的是"现在视野里就有一只在第一段的直线附近"，代码却对所有同图步行段都做了这项检查。

`_danger_start` 拿不到 `stop_short_yd`，终点检查用的是完整终点，最后一段的直线也一直画到终点。执行者想走到怪堆外 80 码停下观察（field report 5 之后加 `stop_short_yd` 就是为了这种情况），也会被拒绝，只能再带 `ignore_danger`。

### 走路时前方有怪：原地停下

hold 期间 `_pause_reason` 返回 None，照常走路。前方停下会通过 `_stop` → `_halt_main` 让主力站住，module 2 随即把 hold 变成就地战斗（engine.py 1027–1028 行的注释说的就是这一点）。这时继续走会更靠近那只高等级怪，所以停下是代价较小的一边，但读日志时会看到"停下"后紧跟着一场战斗。

最远在前方 100 码路线再偏 40 码处就会触发。可如果是一只正朝队伍走来的巡逻怪，原地站着会让它越来越近，执行者要先判断该不该往回退，这时需要知道它离主力多远。停下的说明（`_danger_text`，403–407 行）只写 `h['yd']`，也就是离路线的距离；`live_hits` 的结果里有 `from_main_yd`，没有写进说明。同一只怪同时在记忆和视野里命中时，说明会写成"Mor'Ladim（35 级精英…）…（另有 Mor'Ladim）"，这一点已用测试替身复现。

### 记忆文件：坏文件、退出、种子脚本

`_load_danger`（engine.py 372–378）的 try 只包住了 `deps.load_danger()`，`danger_mod.Memory(raw, ...)` 在 try 外面。`Memory.__init__` 第 83 行直接迭代 `raw.get("entries", [])`，值是 `None` 或数字时抛 TypeError，`Walker.__init__` 随之失败，服务起不来。单个坏条目只丢它自己（有测试），出问题的是外层形状。已验证 `{"entries": null}` 和 `{"entries": 5}` 都会抛异常。

`live.py` 的 `_read_json` 遇到读不懂的文件返回 `{}`，记忆从空开始，下一次学到新东西（最快就是第一轮）就把原文件覆盖掉。outbox 遇到同样的情况会留一份 `.bad-<time>.json`，`danger.json` 没有这样做，种子数据丢了也没有任何日志。

`__main__.py` 的 finally（198 行起）会停止移动、发通知，但不保存 danger 记忆。改动最多晚 30 秒才写，所以退出前不到 30 秒内学到的会丢，这次上线本身就要重启 longmove。

种子脚本（`scripts/seed_longmove_danger.py`）读的是启动时的文件，合并后用 `write_text` 直接写（65 行），不经过临时文件。服务运行时跑它，服务下一次保存就会用自己内存里的记忆覆盖掉种子；反过来，种子脚本读到的文件可能缺服务最近不到 30 秒还没写的内容，它写完后服务再写，种子还是没了。README 只写了"要在长途移动服务停着的时候跑"。脚本可以先请求 `http://127.0.0.1:8772/api/longmove/danger`，有回答就拒绝（除非 `--force`），并改用临时文件加 replace。在 worktree 里跑会写到 `wow-lm-danger/data/longmove/danger.json`，不是正式文件，所以要在合并后的主目录里按"停 longmove → 跑种子 → 启 longmove"的顺序做。

记忆按"地图|名字"存，每个名字最多 20 个地点。这对 Mor'Ladim 这样独一只的巡逻怪正合适。像 Plains Creeper 这种一个区域里有很多只的怪，20 个地点只是最近见过的一批，更早的刷新点会被挤掉，那些地方以后不会再拒绝。

### 测试：变异后仍然通过的地方

在 `%TEMP%` 的副本里（没有动 worktree）逐一改掉下列代码，只跑 `test_danger`、`test_engine.Danger` 和 `test_http`，以下 12 处改掉后测试仍然全部通过。start 部分：视野检查（436–438 行改成不执行）、终点的"走开"规则（`near = None`，对应"终点就是当前位置"）、start 时重置 `danger_hit`。path 部分：视野检查那一行、`hits` 的 `here=mp`（重新规划时站在记住的地点旁边往外走）。前方检查：100 码的范围（改成无限）。path 和 ahead 两处的 `ignore_danger`（改成 `[]`）。学习部分：移动中的 `_learn_danger`、空闲时的 2 秒节流、30 秒保存节流。记忆部分：`KEEP_NAMES` 上限、等级取最大值。作为对照，去掉 `hits` 的"走开"判断、去掉 `_danger_ahead` 调用、去掉 stop 事件里的 `danger`，测试都会失败。

场景上也有缺口：没有一串巡逻地点的测试（也就是上面阻塞问题的情形），没有带飞行或坐船的多段计划，没有 `stop_short_yd`，没有外层形状错误的文件，种子脚本完全没有测试。

</details>

<details>
<summary>File map</summary>

- `longmove/danger.py`（新）：记忆（学习、合并地点、读写）、`hits` / `live_hits` 的几何和"走开"规则、说明文字。
- `longmove/engine.py`：载入和保存记忆、每轮和空闲时学习、`_danger_start` / `_danger_path` / `_danger_ahead`、`danger_state`、start 的 `ignore_danger`、state 和 stop 事件里的 `danger`。
- `longmove/http.py`：`ignore_danger` 校验、`GET /api/longmove/danger`。
- `longmove/live.py`：view 带上记录的 `mobs`（`MOB_KEYS`）和成员等级，`load_danger` / `save_danger`。
- `longmove/config.py`：六个 `danger_*` 参数。
- `scripts/seed_longmove_danger.py`（新）：从 module 2 的撤退日志补记忆。
- `longmove/README.md`：高等级怪一节、配置表、日志事件、已知限制。
- `longmove/tests/test_danger.py`（新）、`test_engine.py`（`Danger` 类）、`test_http.py`：对应测试。

完整差异：`git diff 1b5eeee a0466d6`

</details>

**Verdict**: NEEDS_CHANGES
