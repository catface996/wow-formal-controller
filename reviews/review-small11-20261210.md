# 审查：small-11 数据断档后的长途移动（6669913..ba9254e）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-small11`，分支 small-11，`git diff 6669913..ba9254e`：33c2c23（A）、f12e257（B）、521e498（C）、370c98b（D）、ba9254e（变异和补的测试）。基线 6669913 是合并线 merge-s34（线上 main f297c2b + small-2 修复 + small-3 + small-4）；线上 main 现在是 c9b7dd7（f297c2b + small-5/6）。依据：Supervisor msg_93d1da71e80d（A + B + C + D，修 bug，不加开关，测试要含 22:11 回放），分析报告 `%TEMP%\osc22\report.md`（行号按 f297c2b）。本文行号按 ba9254e。严重程度分 中 / 低；把握程度分 confirmed / likely / possible。

small-11 修的是 2026-12-10 22:11 银松森林那次 218 秒的两点来回。A 让路线下标在主力一口气跑过检查点和后面的短段之后追上主力（`Walker._caught_up`）；B 让数据断档只暂停 15 秒的无进展计时，不再清零；C 让一两轮没数据不算断档，`live.view` 按长途移动自己的 5 秒判断快照，`/api/party` 请求失败时沿用上一次的回答；D 在采集器每分钟统计里加相邻两轮的最长间隔和读完以后的耗时。实现者的说法都对得上：22:11 回放不再来回，无断档的四条路线新旧逐条相同，旧下标时 B 在第一次往回走后 14 秒打 strike，三条旧测试从 1–2 轮改成 3 轮，34 个变异全被杀。复跑 longmove（676）、collector（284）、变异（34/34）都通过；在 merge-s34 现在的头 5fabd8c 和 main c9b7dd7 上各试合了一次。问题出在 C：走路用的快照放宽到 5 秒，退避状态却还按 3 秒判断。

**Watch for:** 采集器退避期间，3–5 秒旧的快照现在会被 walker 拿来发命令，`backoff_of` 却仍按 `snapshot.is_stale` 的 3 秒把同一条记录判成不新鲜，当作退避已结束：`pace_wait` 返回 0，主力的步进、path_plan、follow 不再按 pace_s 隔开（中，confirmed）。以前这样的记录直接没有视图，walker 什么都不发。探针：同一条带 backoff 的记录 2.9 秒旧时 `pace_wait` 是 2.5 秒，3.2 / 4.5 / 4.9 秒旧时是 0，三次 view 都有。另有几条低：记录年龄在 `/api/party` 请求之前算，沿用回答那一路要先等完 1.5 秒超时，walker 实际用的记录最多 6.5 秒旧（confirmed）；A 在没有断档的急弯上也改变走法，结果更好，但和"无断档一律不变"的说法不符（confirmed）；`snapshot_max_age_s` 现在真正管走路，范围却到 30，设到 10 时冻住的记录会造成假的 still（confirmed）；`CARROT_AHEAD_YD` 固定 40，`step_yd` 设大时追不全（likely）。

**Verdict**: NEEDS_CHANGES

## High-level view

A 的下标追赶只在主力离 `path[i]` 前后两段都超过 `reach_yd`（6 码）时才动：按路线顺序找第一段主力在 6 码内、离它最近的点沿路线离 `path[i]` 不超过 40 码的段，下标只往前。它由主力的位置决定，跳过的段都离主力 6 码以上，落到的那段主力就站在旁边，所以抄不了它没到过的近路。离线探针里回头弯一次也没被抄近路；和船边截断、入口、D' 起步、W5 回气、`_shore_back` 的交互逐个核对，没有新问题。之字坡、小螺旋、小半径绕行在无断档时新旧也不同：旧版自己就来回走、挨一次 strike，新版不挨。这是改进，说法和测试要跟上。

B 的上限来自 C：断档的前两轮不进等待，照样计时，所以长期反复断档时 15 秒的计时仍然会走满。最坏情形（每段断档 25 秒以内、两段之间只有一轮新数据）一次 strike 约 130 秒，三次停下；以前永远不 strike。

C 的 3 轮在默认 `tick_s` 1 秒下是 2 秒不发命令，`/api/party` 超时的情形约 3 秒；这两轮在 stale 等待里本来也不发命令，区别只是不清零各个计时、不显示等待。多出来的风险在 5 秒：walker 现在在 3–5 秒旧的快照上做决定，沿用的 `/api/party` 回答带着最多 5 秒旧的 `main` / `travel` / `retreat`。对步进、停下、打架、气、甲板逐项看过，多出来的暴露是"多发一步"和"停下点往回最多 35 码"，可以接受，README 应写明。不能接受的是退避：同一条记录，走路认它新鲜，退避认它不新鲜。

D 很便宜：每轮一次比较、一次减法、一个列表元素，只加统计键，没有这些键的旧采集器控制台照旧不显示。

合并：合到 5fabd8c 上没有冲突，longmove 681 个测试通过；再合到 c9b7dd7 上，唯一的冲突是 engine.py 顶部的 import 块，那是 merge-s34 和 main 自己的冲突，small-11 没有增加冲突，longmove 688 个测试通过。

<details>
<summary>Issues (6)</summary>

1. **退避按 3 秒判断记录，走路按 5 秒**（中，confirmed）— `Live.backoff()` / `pace_wait()`（`longmove/live.py:695-709`）用的 `backoff_of`（:424-440，:431 `snapshot.is_stale`）仍是 3 秒，`Live.view`（:648）现在接受到 `snapshot_max_age_s`。让 `backoff_of` 按同一个上限判断（例如加 `max_age_s` 参数，`Live.backoff` 传 `self.cfg["snapshot_max_age_s"]`，比现在晚 FUTURE_S 以上照旧不算），加测试：带 backoff 的记录 4 秒旧时 `pace_wait` > 0、主力的步进被 `_held` 挡住；加一行变异（改回 `is_stale`）。
2. **记录年龄在 `/api/party` 之前算**（低，confirmed）— `Live.view` 在请求前算 age（`live.py:648`），engine 的 `now` 也在 `view()` 之前取（`engine.py:1653`、`:1666`）；沿用那一路等完 1.5 秒超时才返回，walker 用的记录最多 6.5 秒旧，`view_age_s` 却算成 5 秒以内。在 party 读完或沿用之后，按当时的时钟再检查一次记录年龄。
3. **A 在无断档的急弯上也改变走法**（低，confirmed）— 之字坡、小螺旋、小半径绕行上新旧不同（旧版来回走、挨 1 次 strike，新版不挨，快 6–12 秒）。改正 `longmove/README.md` 的"没有数据断档的走法都是这样"和 `_caught_up` docstring 的 "every walk without a data gap"，在 `test_gaps.py` 加一个之字坡场景，断言新版和旧版不同、不挨 strike、走到。
4. **`snapshot_max_age_s` 范围到 30**（低，confirmed）— 这个设置现在真正管走路（以前被 3 秒的 `is_stale` 盖住）；设到 10 时，冻住 8 轮的记录在测试世界里造成一次假的 still strike，从旧位置重新规划。把有效值限制在 `stuck_s` 以下（例如 `longmove/config.py:99` 的上限改成 5，或用 `min(设置, stuck_s - 1)`），至少在 README 写明。
5. **`CARROT_AHEAD_YD` 固定 40，`step_yd` 可到 140**（低，likely）— 默认 `step_yd` 40 时步点不会超出窗口；设得更大时，断档里主力可以跑到 `path[i]` 后 40 码以外，`_caught_up` 找不到它，要先往回走一步再追上。用 `max(CARROT_AHEAD_YD, step)`，或在 README 的 `step_yd` 一行写明。
6. **README 没写 C 的代价**（低，confirmed）— 写明 walker 现在按最多 5 秒（加 `/api/party` 的等待）旧的位置发步、停下、判断打架，沿用的 party 回答可能晚几秒看到撤退、换主力或 released；分析报告 3.2 节 C 说过"需要先有 A 才安全"。

</details>

<details>
<summary>Details</summary>

### A：下标只跟着主力的位置往前（`_caught_up`，engine.py:3594-3617）

主力离通往 `path[i]` 的那一段或 `path[i]` 之后那一段在 6 码内时，`_caught_up` 原样返回，以后和旧版逐字相同。否则沿路线找第一段 6 码内的，不是最近的一段（变异 a9 杀了分析报告草案的"取最近"），所以回头弯、螺旋这种前后几段都靠近主力的地方，落点偏向路线前面的那段，不会越过主力真正所在的那段。会越过的只有一种情况：主力离它真正所在的段超过 6 码，同时离 40 码内更后面的某段不到 6 码。那时主力确实站在那段旁边，下一步从那里沿路线往前算，不会被送去穿过什么。

离线探针（`%TEMP%\s11rev\probe_a.py`，测试世界 `test_engine.World`，主力直线走向步点，每秒一轮；新旧版各跑一遍，比较 move_to、事件、到达时间和 strike）：

```
几何                                             无断档 新 / 旧                     40 个断档起点（冻 4 轮 + stale 3 轮）
回头弯，宽 6/8/10/12/14/16 码，腿长 30 码         逐条相同                           40/40 相同
之字，每 8 码一点，±6 / ±10 码                    逐条相同                           40/40 相同
120° / 150° / 165° 急转                           逐条相同                           40/40 相同
半径 12 码半圆绕行                                逐条相同                           36 相同，4 新版更快
之字坡 4 层，层距 6 / 9 码，每层升 4.5 码         不同：旧 48 / 43 秒各 1 次 strike， 40/40 新版更快
                                                  新 37 / 37 秒 0 次
螺旋，半径 5 / 8 码，每圈升 4 / 5 码              不同：旧 42 / 40 秒各 1 次 strike， 40/40 新版更快
                                                  新 36 / 33 秒 0 次
半径 6 码半圆绕行                                 不同：旧 55 秒 1 次 no_progress，   40/40 新版更快
                                                  新 43 秒 0 次
新版没有一次比旧版慢、多挨 strike 或走不到。
```

不同的那几种，旧版在无断档时自己就两点来回（之字坡 6 码：步点在 y 6.6 和 11.2 附近来回十几步，17 秒时 no_progress），原因和 22:11 一样：步点在急弯另一边，主力直线走过去，离 `path[i]` 前后两段都超过 6 码，下标卡住。新版在那一刻跳段（之字坡：主力离新段 0.5 码；螺旋出口：从第 17 段跳到第 23 段，跳过的 6 段离主力都在 7 码以上）。测试世界里主力是三维直线穿过坡面的，游戏里服务器的路径贴着路走，离段更近，这种差别会少一些；出现时旧版就是往回走。说法因此不对（Issue 3，confirmed）：README 写"没有数据断档的走法都是这样（测试逐条比对新旧的 move_to 和事件）"，docstring 写 "every walk without a data gap"，而那条逐条比对的测试只有 22:11 路线、直线、一个 60 码宽的大折返和 8 码一点的锯齿，都碰不到这种情形。

和其他用下标的地方逐个核对：`_ship_wait_cut`（3815）在规划时、下标为 0 时截路线，A 越不过路线终点（等待点）；进入口的判断（`entering`、换图后 `_next`）看到终点的距离和地图；D' 的 `_start_on` 看离起点的直线距离和走路秒数，`_start_hold` 看同伴；W5 回气、`_shore_back`（含 5fabd8c 的起步交接）都让主力往回走，往前找不到段；`_water_path` / `_danger_path` 只在规划时看整条路线；`_track_dry`（3850）的候选点还要离主力最后的干地位置 6 码内；`_danger_ahead`（1149）在 `_carrot` 之前用旧下标，断档恢复那一轮的前方先往回绕，`danger_ahead_yd` 100 码里仍有约 20 码在主力前面，加上 `danger_path_yd` 40 码的横向范围，那一步还在覆盖内。都没有新问题。

`CARROT_AHEAD_YD` 是常数 40，正好等于默认 `step_yd`：步点离主力沿路线最多 40 码，断档里主力最多跑到 `path[i]` 后 40 码。`step_yd` 的范围是 5–140（`config.py:15`），设成 60 时主力可以跑到窗口外，`_caught_up` 返回原下标，旧的往回走先发生一次，主力走回窗口里以后才追上（Issue 5，likely：按代码推的，探针里的折线路线在 60 / 80 码步长下没有出现来回）。线上没有 `longmove/config.json`，用的是默认值。

### B：断档暂停 15 秒计时，有上限

暂停从第 3 轮（进 stale 等待的那一轮）算起，前两轮照样计时，这正是上限的来源。`hist` 仍在每次等待时清空，所以 6 秒的 still 判断在每次 stale 等待后照旧从头算，兜底的只有 15 秒计时。长期反复断档、主力真的卡住时（`%TEMP%\s11rev\probe_bc.py`，`test_gaps.swinging`：主力在 96 / 100 之间来回，每 n + 1 轮只有 1 轮新数据）：

```
n（连续没数据的轮数）    3     5     10    15    20
第一次 strike（秒）     21    31    56    81    106
```

每个周期计入 3 秒（1 轮新数据 + 2 轮不进等待），15 秒要 5 个周期。一段断档超过 `stale_max_s` 25 秒就直接停下，所以一个周期最多约 26 秒，一次 strike 最多约 130 秒，`max_strikes` 3 次停下。以前每次 stale 等待都清零，这种情形永远不 strike。断档期间 walker 不发命令，主力只是在两点之间走，不会走到别处去。

### C：3 轮、5 秒和沿用的 `/api/party`

`tick_s` 默认 1 秒（`longmove/__main__.py:233` 每轮补睡到 1 秒）。快照太旧时 `view()` 不发 HTTP，马上返回，第 1、2 轮约 2 秒；`/api/party` 失败又没有可沿用的回答时每轮先等 1.5 秒超时，约 3 秒。这两轮和 stale 等待一样不发命令，但 `far_since`、`hit_since`、`water_since`、`start_wait`、坐车 / 飞行的 `t0` 和 `sent` 都不清零，掉队和水下的等待照样往下数，最多早 2 秒停下，偏向保守。

真正改变决策的是 `live.view` 的 5 秒（648）：以前 3.0–3.7 秒旧的记录（22:11 那几分钟的多数）没有视图，现在 walker 在上面做决定。新的一步只在旧位置已在步点 6 码内时才发（3186 `new`），那时主力早就站在步点上；冻住的记录下 `again` 每 2 秒重发一次同一个点（探针：冻 5 轮时 12、14 秒各一次），没有害处。停下用的 move_to 指向记录里的位置（`_halt_main`，2229），打架暂停、掉队等待、W5 停下时主力会走回 5 秒前的地方，按 7 码 / 秒最多 35 码，以前最多约 21 码再加 HTTP 的时间。打架暂停按记录里的 `combat` / `attacked`，最多晚 2 秒，这期间守护自己按 3 秒的 `is_stale` 也看不到。气的判断是状态年龄加 `view_age_s` 比 `water_status_max_s` 10 秒，仍有上限；甲板检查（4082 起）在旧状态上不动作，偏向保守。记录里 3–5 秒内新出现的怪看不到，最多多发一步；以前同样看不到，只是不发这一步。

沿用的 `/api/party` 回答（`_party_again`，662）按 `age_s` 加经过的秒数，仍由 `compose` 的 5 秒挡住；沿用期间它的 `main` / `travel` / `retreat` 可能晚约 4 秒看到换主力、released 或撤退，最多多发一步，下一次成功的回答到了就照常暂停或停下。`ok: false` 不沿用、不保存（变异 c10 杀了）。这些代价可以接受，但 README 只说了"不再先按 3 秒丢掉"，没说代价（Issue 6，confirmed）。

退避（Issue 1，中，confirmed）：`Live.view` 读记录时 `_note_record` 把同一条记录交给 `backoff()`，`backoff_of`（431）仍按 `snapshot.is_stale` 判断，阈值是 max(3 秒, 2.5 × 记录的 `poll_s`)；采集器退避时 `poll_s` 不变（`collector/runner.py:842` 写的是 `self.poll_s`，放慢的只是额外读取），阈值还是 3 秒。探针（`%TEMP%\s11rev\probe_bo.py`，带 `backoff.on` 的记录，主力 0.5 秒前刚调用过）：

```
记录年龄   view    backoff().on   pace_wait(Owentank)
1.0 秒     有      True           2.5 秒
2.9 秒     有      True           2.5 秒
3.2 秒     有      False (stale)  0.0 秒
4.5 秒     有      False (stale)  0.0 秒
4.9 秒     有      False (stale)  0.0 秒
```

engine 这边 `self.bo` 变成 None，`_held` 返回 False，主力的步进和 path_plan、follow 不再等 pace_s；`again` 的 `seen_t` 退回用 `now`（3190），退避分支专门防的"拿发步之前的读数重发正在走的一步"又会发生；`_follow_backoff` 会按 BACKOFF_LOG_S 限速写 backoff end（stale）/ start 行，控制台看起来像退避结束又开始。退避多半出在服务器忙（2026-12-07 每次调用被拒 1–2.5 秒），那时一轮本来就慢，记录 3–5 秒旧正是常见情形。Supervisor msg_c559a8784f0f 要长途移动跟着采集器退避放慢；small-11 之前这种记录没有视图，不会有调用。

记录年龄在请求之前算（Issue 2，低，confirmed）：探针里记录 4.9 秒旧，`/api/party` 超时 1.5 秒后沿用上一次回答，`view()` 返回时这条记录已经 6.4 秒旧；engine 的 `now` 在 `view()` 之前取，`view_age_s` 算成 4.9 秒，传给 `air_of`。以前请求失败就没有视图，慢而成功的请求最多让 3 秒的记录变成 4.5 秒。

`snapshot_max_age_s` 的范围是 2–30（`config.py:99`），以前大于 3 的值对记录不起作用，现在起作用（Issue 4，低，confirmed）。探针（`%TEMP%\s11rev\probe_c2.py`，直线路线，冻住同一条记录 n 轮）：默认 5 秒时冻 4–9 轮都没有 strike，冻 9 轮那次第 18 秒进 stale 等待；设成 10 秒时冻 8、9 轮都在第 17 秒挨一次 still，从冻住的旧位置重新规划。

### 测试覆盖

`test_gaps.py` 有 19 个测试（汇报写 21，加上 RoundTiming 的 2 个是 21），另有 `test_runner.RoundTiming` 2 个、`check.js` 3 个检查。A 覆盖了 22:11 的两个点和回放（新旧对照）、回头弯、"第一段而不是最近的段"、40 码边界、无断档逐条对比；B 覆盖了旧下标的回放、3 轮断档、断档秒数不计、等人后照旧清零；C 覆盖了 1–3 轮的界限、`stale_max_s` 从第一轮算、`live.view` 的年龄和沿用。34 个变异压住了每条新规则的边界。

没测的：退避中 3–5 秒旧的记录（Issue 1）；沿用 party 回答时记录在请求之后的年龄（Issue 2）；无断档的急弯（Issue 3）；`snapshot_max_age_s` 设大（Issue 4）；`step_yd` 大于 40 时的追赶（Issue 5）；沿用回答期间撤退 / 换主力开始（由 `compose` 的年龄上限决定，补一条可以把"最多晚几秒"钉住）。

### 复跑和核对

全部 Idle 优先级、一次一个进程、`PYTHONDONTWRITEBYTECODE=1`、TEMP / TMP 指向 `%TEMP%\s11rev\tmp`，每次跑完清空：

```
longmove（ba9254e）                          676 个，OK，42 秒
collector（ba9254e）                         284 个，OK，24 秒（含 RoundTiming 2）
mutations_small11.py                         基线通过（test_gaps、RoundTiming），34 / 34 被杀，21 秒
变异匹配行（ba9254e 上，每条正好出现 1 次）   small2 118、small3 197、small4 150、danger 108、breath 136、small11 34，全部匹配
试合 t1 = 5fabd8c + small-11                 无冲突；longmove 681 个 OK；匹配行同上（small4 153）全部匹配
试合 t2b = c9b7dd7 + t1                      1 个冲突（engine.py 顶部 import，merge-s34 自己的）；longmove 688 个：
                                             685 通过，3 个因为稀疏检出缺 scripts/、data/coords 报错，补上后 31 个 OK；
                                             check.js 684 通过、3 个"真实日志"检查失败（私有副本没有 logs/）
```

控制台格式没有疑问，check.js 只在试合树上跑过，`roundTiming` 的 3 个检查都通过。实现者对 9 次来回的离线复查没有重做（脚本不在提交里）。

### 合并说明

先合到 merge-s34。现在的头 5fabd8c（起步阶段把岸上等待交给 `_shore_back`）和 small-11 改的地方不重叠，`git merge` 自动合并 engine.py 和 README。5fabd8c 的交接走 `_wait("shore_back")`，不是断档键，按 B 会清零无进展计时，两者一致。5fabd8c 在 `_walk` 里加的 `if w.get("shore_back"): return` 在 small-11 加 `_restart_progress()` 的退避分支上面几行（ba9254e 的 3199-3213），起步修复如果还有后续提交改这一块，要重新看这里的合并。合并后在 merge-s34 上跑 longmove 全套和 `mutations_small11.py`、`mutations_small4.py`。

再合到 main c9b7dd7。small-5/6 改 engine.py 的拾取部分、live.py 的 `member_view`、renderer.js / check.js 的 loot+ 部分，都不碰 small-11 的块。唯一的冲突是 engine.py 顶部：merge-s34 的 `from longmove import water as water_mod` 和 main 的 `try: from lootplus import bags / config / plan ... LP_RULES_ERROR` 块，两边都留（试合时 water import 在前、loot+ 块在后）。合并后跑 longmove、collector 全套和 check.js（线上日志副本）。

Issue 1 的修法在 `live.py` 的 `backoff_of` / `Live.backoff`，main 和 merge-s34 都没改这两处，先在 small-11 上修再合最省事；Issue 2 在同一个函数附近，可以一起改。部署后要重启 longmove（A / B / C）和采集器（D 的统计键只有新代码的采集器才写），控制台重新加载 renderer。

### 线上树

开始和结束时 `git -C C:\Users\Administrator\Desktop\wow-formal-control --no-optional-locks status --short`：11 个修改（route/ 9 个、lootplus/config.json、common/config.json），15 个未跟踪（decide/skills/*.json.bak 5 个、r1..r10.json 10 个），HEAD c9b7dd7，和预期一致。线上树里没有写任何文件，没有调用 MCP 或 longmove 的 HTTP 接口。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py` — `CARROT_AHEAD_YD` / `GAP_KEYS` / `STALE_TICKS` 常数，`seg_near`，`_caught_up` 和 `_carrot` 的调用（A）；`_wait` / `_resumed` / `_restart_progress` / `_walk` 的计时暂停（B）；tick 里的 `stale_n`（C）。
- `longmove/live.py` — `view()` 按 `snapshot_max_age_s` 和 FUTURE_S 判断记录，`/api/party` 失败时 `_party_again` 沿用上一次回答（C）。
- `longmove/README.md` — A / B / C 三段说明，`stuck_yd` 和 `snapshot_max_age_s` 两行表格。
- `collector/runner.py` — `last_t0` / `read_end`、`post_done`、每分钟统计的 `gap_ms_max` / `post_ms_avg` / `post_ms_max`（D）。
- `collector/README.md` — 轮次耗时的说明和运行时文件一节。
- `heal-guard-app/renderer/renderer.js` — `roundTiming`，统计行加两段文字。
- `heal-guard-app/test/check.js` — 统计行的 3 个检查。
- `longmove/tests/test_gaps.py` — 新的 19 个测试（22:11 回放、回头弯、计时暂停、stale 容忍、`live.view`）。
- `longmove/tests/mutations_small11.py` — 34 个变异。
- `longmove/tests/test_engine.py`、`longmove/tests/test_lootplus_host.py` — 三条旧测试从 1–2 轮改成 3 轮 stale。
- `collector/tests/test_runner.py` — `RoundTiming` 2 个测试。

完整 diff：`git diff 6669913..ba9254e`。

</details>

VERDICT: NEEDS_CHANGES
