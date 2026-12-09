# D 后续：短停顿不清旧行、启动 4 秒窗口、同一施法连续失败等 3 秒、Lay on Hands / Shadow Word: Pain 撤回

8ec1f5d 在 D 两轮审查通过之后又加了四件事。门的停下超过 3 秒（`STOP_DRAIN_MIN_S`，从停下的第一轮算到放行的那一轮，换了停法也算同一段）才在结束时清旧行，更短的当作晚到的一轮。守护启动 4 秒（`START_LINES_S`）内答复过的读之后，下一次读到的同名失败行不算（`ignored: "start"`，上轮 F1）。同一技能对同一目标连续第二次非弹回失败时，治疗的 Renew / 盾 / Shadow Word: Pain 计时改成 3 秒后到期，这 3 秒里落到 Heal（F2）；失败的 Lay on Hands 退回 `loh_t`，失败的 Shadow Word: Pain 撤 dot 标记和计时（F3）。`decide` 950 个测试通过，我推过的几处交互（跨停法、死亡、短停顿里的在等施法、连续失败的定义和重置、飞行中启动、标记发布、弹回、读取次数）都没有中项。

Watch for：旧脚本的 3 秒检查让 `paused_legacy` 至少停 3.0 秒，阈值又是 `<= 3.0`，恰好 3.0 秒的那段不清旧行，而旧脚本正是"别人用这个角色施过法"的那种停下（低，副本复现，整数时钟；线上要两轮的时间差恰好是 3.0）。启动窗口一直延到启动后的第一次读：启动几分钟后才第一次施法，这次施法的第一次读也不算，README 和控制台只说"头几秒"（低，确认）。启动时赶上一次短停顿，`observe end` 记 `drain: false`，同一轮却做了启动的清旧行（低，确认）。没有测试覆盖"第二段停顿是短的"，`pause_since` 不按段重置的变异能活下来（低）。

**Verdict**: APPROVED

## High-level view

停顿长度由 `Guard.pause_since` 计：`observing` 从 None 变成某种停法时记下，换停法时不动。3 秒及以内的停顿什么都不改，在等的施法照常读，启动时还没做的清旧行照旧要做；死亡照旧在第一轮就丢掉记忆和在等的施法，和停顿长短无关。按 12-07、12-08 的日志，3 秒及以内的停顿是 248/445、91/251 次，和提交说明一致。阈值和 `LEGACY_CHECK_S` 是同一个数，也正好落在每秒一轮的格点上（F1）。

启动窗口按"上一次读在什么时候答复"判断，边界没问题：`Guard` 在 pid 检查之前构造，旧进程退出后新进程才走下去；技能文件里最长的读条是 Fireball 5 级的 3.5 秒；飞行中启动、4 秒后才清旧行的，旧行已被清掉。代价比文档写的大：窗口要等到"有一次读在启动 4 秒后答复"才结束（F2）。

连续失败只看两次受理之间：`cast_wait.prev`（这个技能对这个目标上一次受理的时间）等于 `cast_fails` 里记的上一次非弹回失败，且相隔不超过 10 秒。弹回、受理后没读到失败、换目标、换技能、超过 10 秒都会打断，当场被拒的不打断，第三次照样等。只有治疗的三个计时用 `repeat`；羊标记、眩晕标记、Divine Protection、Lay on Hands 只在日志里带 `repeat`，照旧马上重放，README 写明交 Supervisor 定。

F3 两项走原来的撤回链路（`failed_cast`，弹回除外），dot 标记在认出失败的同一轮写进 data/marks。读取次数只少不多：短停顿少了那次清旧行，跨过短停顿的在等施法至多再读它本来就有的 2 次。

<details>
<summary>Issues (4)</summary>

1. **F1 最短的 `paused_legacy` 停顿不清旧行**（低，副本复现）：`decide/runner.py:74`（`LEGACY_CHECK_S = 3.0`）、`171-180`、`255-260`；`decide/castwatch.py:80`、`173`。经过 `paused_legacy` 的停顿不看长度一律清旧行（比如 runner 记下这段停顿出现过的停法，`stop_ended` 加 `force`）；补一个不绕过 3 秒缓存的守护级测试（patch `runner.others_running`）。
2. **F2 启动窗口延到启动后的第一次读**（低，确认）：`decide/castwatch.py:138`、`243`；`decide/README.md:182`（"代价：启动后头几秒"）；`heal-guard-app/renderer/renderer.js:580`（"守护刚启动 4 秒内"）。至少改 README 和控制台文字；更好的是把启动的清旧行推到启动 4 秒后的第一轮再做，调用次数不变，`start` 这个忽略原因可以去掉。
3. **F3 启动时的短停顿记 `drain: false`，同一轮却清了旧行**（低，确认）：`decide/runner.py:257-260`、`heal-guard-app/renderer/renderer.js:638`。`drain` 记 `stop_ended(...)` 之后的 `self.watch.drain_due`，或者 `stop_ended` 在启动的清旧行还没做时返回 "start"；check.js 加一条。
4. **F4 缺"第二段停顿是短的"测试**（低，变异存活）：`decide/runner.py:188-189`；`decide/tests/test_castwatch.py:408` 一带。补：一段长停顿、正常一轮、再一轮"读不到"，期望第二条 `observe end` 的 `pause_s` 1.0、`drain` false。

</details>

<details><summary>Details</summary>

### 停顿怎么量

```
放行 ─ 停(读不到) ─ 停(飞行) ─ … ─ 放行
       ▲ pause_since（observing 从 None 变成某种停法时记，换停法不动）
       ▲ observe_since（每换一种停法重记，after_s 用它）
                                     └─ pause_s = now0 - pause_since → stop_ended：> 3 s 清旧行、扔掉在等的施法
```

过期轮（stale）在门里先返回，不调 `observe`，也不结束停顿，中间夹着过期轮的停顿照样算一段。量的是"停下的第一轮到放行的这一轮"，最后一次放行到第一次停下之间的那一轮间隔不算在内。死亡在第一轮就 `forget()` → `watch.drop()`，在等的施法没了，但 `casts` 还在，之后同名的旧行仍按 `_other_cast` 判 ambiguous，死亡再短也一样。

### F1：`paused_legacy` 的最短停顿正好是 3.0 秒

**[低，副本复现（整数时钟）] 旧脚本跑过的停顿不清旧行** · `decide/runner.py:74`、`171-180`（`legacy_running` 每 3 秒才看一次文件）、`255-260`；`decide/castwatch.py:173`（`lasted_s <= STOP_DRAIN_MIN_S`）

`legacy_running` 发现旧脚本的那一轮就是 `pause_since`，结果缓存 3 秒；能看到"旧脚本没了"的第一轮满足 `now - _legacy_t >= 3.0`，而 `pause_s` 用的是同一对数，所以 `paused_legacy` 的停顿至少 3.0 秒。恰好 3.0 时 `stop_ended` 判短：不清旧行，在等的施法也留着。七种停下里只有这一种意味着别人用这个角色施过法，清旧行本来就是为它设的。

副本复现（`decide/tests/test_healer.Sim`，每轮 1 秒，守护已运行很久（`start_until` 设成 0），patch `runner.others_running`，不绕过缓存）：治疗 1008 受理 Shadow Word: Pain；1009 发现旧脚本；1012 复查时旧脚本已退出，放行，日志 `{"observe": "end", "was": "paused_legacy", "after_s": 3.0, "pause_s": 3.0, "drain": false}`；队列里旧脚本留下的 "cast failed: Shadow Word: Pain (line of sight)" 被认成 1008 那次的失败（`after_s: 4.0`，`cancelled: ["dot_mark", "swp_timer"]`）。线上 `time.time()` 在这台机器上精度 15.625 毫秒（Python 3.12，`GetSystemTimeAsFileTime`），两轮恰好相差 192 个刻度时差值就精确等于 3.0，概率小但不是零；12-06 到 12-08 的日志里一次 `paused_legacy` 也没有。`test_lines_from_a_stop_of_the_gate` 用 lambda 替换了 `legacy_running`（绕过缓存），又停了 4 轮，测不到这个边界。

阈值也落在每秒一轮的格点上：按日志时间戳（精度 10 毫秒），12-07、12-08 在 2.5-3.6 秒之间的 13 段停顿里有 10 段落在 3.00-3.12 秒，停三轮的这一档清不清由几十毫秒的抖动决定。

修法：经过 `paused_legacy` 的停顿一律清旧行，按日志一天 0 次，调用次数不变。只把 `<=` 改成 `<` 不够，阈值和复查间隔仍是同一个数。测试：patch `runner.others_running`，旧脚本在发现后 3 秒内退出，期望 `drain: true` 和一条 why 为 stop 的 `drained`。

### F2：启动窗口一直延到启动后的第一次读

**[低，确认] 启动后很久才第一次施法，这次施法的第一次读也不算** · `decide/castwatch.py:138`、`243`；`decide/README.md:182`；`heal-guard-app/renderer/renderer.js:580`

判断条件是"这次读的上一次读在 `start_until` 之前答复"。启动的清旧行在第一轮，之后没有施法就没有读，所以不管第一次施法离启动多久，它第一次读的 `since` 都是清旧行那次，失败行判 `start`。副本：100 启动并清旧行，400 受理 Renew，401 读到 "Renew (out of range)"，结果 `ignored: "start"`。判断本身没错：上一个进程的行若在清旧行之后、启动 4 秒之前到达，401 时仍在队列里。问题在代价和文字：瞬发只有这一次读，丢了它就回到 D 之前，治疗重启后第一次给人上的 Renew / 盾失败了要等 15 秒；守护一天启动 20-85 次。README 写"启动后头几秒自己施法的失败用不上"，控制台写"守护刚启动 4 秒内"，几分钟后的读也显示这句话。

修法：最小改法是改 README 和 `CAST_IGNORED.start` 的文字。更好的是把启动的清旧行推迟到启动 4 秒后的第一轮（"start" 的 `drain_due` 从 `start_until` 起才生效，之前到期的读位作废、计 `skipped`），清旧行仍是 1 次调用，之后的读都能认，`StartWindow` 的测试相应改写。

### F3、F4：短停顿的日志和缺的测试

**[低，确认] 启动时的短停顿：日志说不清，这一轮却清了** · `decide/runner.py:257-260`；`heal-guard-app/renderer/renderer.js:638`

守护启动时赶上一轮读不到，下一轮放行：`stop_ended(1.0)` 返回 False，`observe end` 记 `drain: false`，控制台显示"（只停了 1 秒，events 不清旧行）"；同一轮 `check()` 照样做启动的清旧行，紧跟一条 `{"events": "drained", "why": "start", ...}`（副本复现）。修法：`drain` 记 `stop_ended` 之后的 `self.watch.drain_due`，或者 `stop_ended` 在启动的清旧行还没做时返回 "start"，控制台照此区分。

**[低，变异存活] 第二段停顿** · `decide/runner.py:188-189`

把 `self.pause_since = now` 改成 `self.pause_since = self.pause_since or now`（第一段停顿的起点一直留着），`test_castwatch` 全部通过；这样之后每段停顿都量成"很长"、都清旧行，悄悄退回 936f32d 的行为。现有测试每个 `Sim` 只停一段。补一个测试：一段 4 秒的停顿、正常一轮、再一轮读不到，期望第二条 `observe end` 的 `pause_s` 是 1.0、`drain` 是 false。

### 连续失败的边界

读失败退避中跳过的读、判 ambiguous 或 start 的读、被更新的施法顶掉的读，都不写 `cast_fails`，下一次失败的 `prev` 对不上，按"生效过"打断连续，偏保守（多一次马上重放，不会多等）。第二个动作（`pairing`）的施法由第二遍的 prepare 学到，第二遍被否决时记忆退回、下一轮再学，`cast_last` 不漏也不重复。`repeat_wait` 设的 `now - EVERY_S + 3` 总比受理时的 `t` 早（第一次读在施法后 5 秒内），所以只会让计时提前到期。

### F3 的两项撤回

骑士 `learn` 里另有一处写 `loh_t`：Lay on Hands 因冷却被拒时（`paladin.py:339-341`）。那次 Lay on Hands 没被受理，不会成为在等的施法，和 `loh_before` 的退回不交叉。治疗的 dot 标记和计时都按 `learn_common` 给的同一个 `tid` 记和删，法师按 `c.marked("focus", "dot")` 读（`mage.py:276`）。连续失败时 3 秒后重上的那次受理会再发布 18 秒的标记，到失败被读出之前约 1 秒，法师会把那只怪当作已上 dot，影响很小。

### 测试和验证

`$env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s decide/tests -t .`（工作树根目录）：950 个，OK。`node heal-guard-app/test/check.js` 在仓库外副本里放进 `wow-formal-control/logs` 现在的日志：4636 通过、0 失败（1885 行真实日志，0 行没有格式）。README 仍是 CRLF（0 个单独的 LF）。日志统计（只读 `wow-formal-control/logs/archive`）：12-07 停顿结束 445 次，3 秒及以内 248 次；12-08 是 251 次和 91 次，和提交说明一致；12-05、12-06 在同一个归档文件里，没有拆开核对。

副本里另做的 4 个变异：`repeat_wait` 从施法时间而不是现在算（3 个失败）、短停顿也扔掉在等的施法（2 个）、启动窗口完全关掉（2 个），都被抓到；`pause_since` 不按段重置存活（F4）。复现和变异脚本在 `C:\Users\Administrator\AppData\Local\Temp\2\evd-fo`（`repro_fo.py`、`mut_fo.py`、`stops.py`），不在仓库里，没有调用任何游戏服务器。

</details>

<details><summary>文件</summary>

- `decide/castwatch.py`：`STOP_DRAIN_MIN_S`、`START_LINES_S`、`stop_ended(lasted_s)` 返回是否清旧行、`start_until` 和忽略原因 `start`，文档。
- `decide/runner.py`：`pause_since`，观察结束行加 `pause_s` / `drain`，`cast_failed` 行加 `repeat` / `wait_s` / `waited`。
- `decide/trees/shared.py`：`REPEAT_FAIL_S` / `REPEAT_WAIT_S`，`learn_common` 的 `cast_last` 和 `cast_wait.prev`，`undo_failed_cast` 的 `cast_fails` 和 `repeat`，`repeat_wait`，`_cast_key`。
- `decide/trees/healer.py`：`hot_failed` 连续失败时等 3 秒，新的 `dot_failed`（dot 标记、Shadow Word: Pain 计时）。
- `decide/trees/paladin.py`：`learn` 记 `loh_before`，`cast_failed_marks` 退回 `loh_t`。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`start` 忽略原因、连续失败和等待的文字、`loh_cooldown` / `dot_mark` / `swp_timer` 标签、短停顿的观察结束文字。
- `decide/README.md`（CRLF）：先清旧行的 3 秒、启动 4 秒、各树撤回新增两项、连续失败一段、日志字段。
- `decide/tests/test_castwatch.py`（62 → 79）：短停顿、跨停法、启动窗口、连续失败的定义、Shadow Word: Pain、Lay on Hands；`PastStart` 让后面几轮的测试关掉启动窗口。

完整 diff：`git diff 3e73503 8ec1f5d`。

</details>

Verdict: APPROVED
