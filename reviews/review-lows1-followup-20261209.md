# lows-1 修改轮复审：f025a44 逐条核对上一轮 6 条

审查范围是 `git -C C:\Users\Administrator\Desktop\wow-lows1b diff 8b78ea9 f025a44`，对照 `reviews/review-lows1-20261209.md`（NEEDS_CHANGES：1 中 5 低），行号按 f025a44。6 条都修到了：等间隔挪到角色锁外（`Live._pace_unlocked`），按主工作树未提交的并行 route 实测，4 个验证给主力排队时停下主力 0.000 秒发出；`make_route` 有 `sessions_per_member` 才传，测试不再读 `Prober.clients`；`bar_drop_mark` 不再把定身表行读的条写成 `root_end`；对岸下船失败后，退避中隔 `pace_s` 才重试；`live.py` 和 README 的说明补上了。新问题有 3 条，都是低：普通调用丢了回答以后的那次重发仍在锁里等间隔，和新写的"等间隔从不拿锁"不符；新的线程测试没覆盖"睡完再看一眼"；engine.py 的说明没写下船失败后的间隔。

Watch for：退避中、移动进行时调 `POST /api/longmove/plan`，如果 `_direct_check` 在 HTTP 线程里经 `Live.call` 发的 `path_plan` 丢了回答、而且很快报错，重发会在 `locks[主力]` 里等约 3 秒，这期间停下主力的 `call_now` 只能等着（低，confirmed：副本里等了 2.70 秒）。把 `_pace_unlocked` 改成"睡一次就走、不再看"的变异（MH）让 longmove 337 条全过（低，confirmed）。

**Verdict**: APPROVED

## High-level view

第 1 条（中）修好了。`route_pace` 在一次拿锁里查间隔并占位，要等就放开锁睡，睡完再查；普通调用（`_send`）先在锁外等，进锁后由 `_pace` 再查一遍并记 mark。所以同一角色的调用之间仍隔 `pace_s`（真线程压测里没有一次短于间隔），请求停止时照旧不发，不退避时一次都不等。`call_now` 不再被正在等间隔的 route 验证或普通调用的第一次等待挡住。残留在 `_send` 锁里的 `_pace`：丢了回答的重发要从第一次发出算满 3 秒，这段等待在锁里；锁外只看不占，还留下一个很窄的竞争。走到这两条路，停下主力仍会晚近 3 秒。

第 2 条：README 写明了移动中规划的代价（k 次验证约 3k 秒，主力停在步进点上）。route 验证在到点那一刻就占住间隔，walker 每轮只看一眼 `pace_wait`，所以这段描述和代码一致。

第 3 条：测试改成记下 `make_route` 交给 route 的 `PacedClient`，不碰 Prober 内部；`make_route` 按"配置里有才传"，两份 route 都兼容。用主工作树 `route/` 的只读副本跑，longmove 337 条（含地铁那条）和 route 自己的 30 条全过；换成真的并行 Prober 后，停下也是立刻发出。这个分支从 44402d1 起没碰 `route/`，合并时和主工作树的未提交改动不重叠。

第 4 条：`bar_busy(c, "root")` 只对定身表行自己读、被服务器接受过的条为真。撤退开始时就在读、被定身或昏迷留住的条不会进 `root_bar`，所以这两种情况（含 P2 的昏迷）仍写 `root_end`。改成 `retreat` 的只有"定身表的条熬过第二次定身后关开关"这一种，和 README 说的一致。

第 5 条：对岸下船第一次照旧立刻发。回答 OK 之后还在船上的人，到了 `max(settle, resend_s + 1)` 也立刻再发（成功时删掉失败记录）。只有失败以后的重试，在退避中隔 `pace_s`。太早上甲板的人，每次下船重发都隔 `max(resend_s + 1, pace_s)`。不退避时两处新条件都不起作用。第 6 条：`live.py` 的接口列表和 `call_now` 的说明写上了下船。

测试：四套测试在 f025a44 的副本里全过（decide 1142、collector 221、common 160、longmove 337）。新的线程测试连跑 300 次，加 32 个忙进程时再跑 200 次，都没有失败，最慢一次 0.81 秒，离 2 秒的超时还远。我做了 5 个变异，抓住 4 个，漏掉的是 MH。7 个改动文件改前改后都是纯 LF，`git diff --shortstat` 带不带 `--ignore-cr-at-eol` 都是 +197 −18。

<details>
<summary>Issues (3)</summary>

1. **丢了回答的重发仍在角色锁里等间隔**（低，confirmed）：`longmove/live.py:673-693`，循环里的 `self._pace(member, tool, cancelled)`（`:677`）在 `with self.locks[member]` 里面。丢了回答后 `continue`（`:693`），重发要从第一次的 mark 算满 `pace_s`。场景：退避中、移动进行时调 `POST /plan`，`_direct_check`（`longmove/engine.py:883`）在 HTTP 线程经 `Live.call` 给主力发 `path_plan`，第一次很快报传输错误（McpError / OSError），重发在锁里睡约 3 秒；这时 walker 要停下主力（开打、等掉队的人、stop / abort），`call_now` 等了 2.70 秒。锁外只看不记 mark，也留下一个很窄的竞争（`:669-671`）：别的线程赶在这里记了 mark，进锁后的 `_pace` 照样在锁里睡（40 秒压测里一次也没碰上）。`live.py:13`、`call_now` 的说明和 `longmove/README.md:144` 写的是"等间隔时从不拿锁"。改法：`_send` 每次发送（包括重发）都先在锁外等，进锁后 `pace_wait > 0` 就放开锁回去再等，会话照旧只在锁里用；补一条"第一次回答丢失、重发等间隔时，另一个线程的 `call_now` 立刻发出"的测试。不改代码的话，就把三处说明收窄成"第一次等待不拿锁"。
2. **新的线程测试没覆盖"睡完再看一眼"**（低，confirmed）：`longmove/tests/test_http.py:1138-1176`。停下和前一步在同一个假时刻发出（`:1147` 以后时钟没动），等的那一方睡满 3 秒就已经到点，所以 `_pace_unlocked` 里的第二次查看没被测到。变异 MH（睡一次就记 mark 返回）让 longmove 337 条全过；真实时钟、间隔 1 秒时，MH 让 route 验证在停下 0.45 秒后就发出，原代码是 1.00 秒。改法：发出停下前先把假时钟拨快 1–2 秒，断言 route 的 mark 和那次 `path_plan` 都在停下 3 秒以后，`slept` 里多一次补睡。
3. **engine.py 的说明没写下船失败后的间隔，README 的一句不完全准**（低，confirmed）：`longmove/engine.py:89`、`:101-104`（模块说明）、`:1397-1404`（`_call`）、`:1454-1461`（`_held`）只写"下船立刻发"。`longmove/README.md:144` 写"第一次下船和回答 OK 之后的重发照旧"，但 `_off_deck`（`engine.py:2556-2559`）对 OK 之后的重发也用 `max(resend_s + 1, pace_s)`：`resend_s` 配成 1 时，退避中从 2 秒变成 3 秒（默认 2 时不变）。改法：这几处说明各加半句"被拒以后的重试在退避中隔 `pace_s`"；README 那句改成只说对岸。

</details>

<details>
<summary>Details</summary>

### 锁外等间隔：两个等待者、取消和不退避

```python
# longmove/live.py:610-623
def _pace_unlocked(self, member, tool, cancelled, mark=False):
    lock = self.locks[member]
    while True:
        with lock:
            w = self.pace_wait(member)
            if w <= 0:
                if mark:
                    self.sent_t[member] = self.mono()    # route_pace：查和占在同一次拿锁里
                return
        if not self._pause(w, cancelled):            # 锁外睡，cancelled 时 GameError、不发
            raise GameError(...)
```

两个线程等同一个角色时，同时醒来也不会一起放行：`route_pace` 后到的看到新 mark 就回去再睡；`_send` 进锁后由 `_pace` 重新查。`call_now` 不查间隔，但会记 mark，排在它后面的调用从它起算。压测脚本 `%TEMP%\lows1fu\a\scratch_lock.py race` 用真实时钟：2 个线程循环 `route_pace`，2 个线程循环 `Live.call`，第 5 个线程隔一会儿发一次 `call_now`，`sent_t` 的每次写入都在锁里按顺序记下：

```
间隔 0.2 s，20 s：普通调用 / route 的 mark 离前一次短于间隔的 0 次（最短 0.203 s）；call_now 44 次，最多等 0.016 s
间隔 0.05 s，20 s：0 次（最短 0.062 s）；call_now 169 次，最多等 0.016 s
```

0.016 秒就是这台机器 `time.monotonic` 的精度（Python 3.12，GetTickCount64，15.6 ms）。

取消：`_pause` 带 `cancelled` 分片睡，中途请求停止、或者睡完时已经请求了停止，就抛"not sent"、不发，和改前锁里的 `_pace` 一样；`route_pace` 传 None，和以前一样不看停止。不退避时 `pace_wait` 恒为 0，`_send` 前后各拿一次锁，什么都不等；另一个调用正在进行时，等它答完的位置从 `with self.locks[member]` 挪到了第一次拿锁，总时长一样。

### 锁里还剩的等待：丢了回答的重发

`_send` 锁里的循环没改：

```python
# longmove/live.py:671-693
with self.locks[member]:
    while True:
        if unpaced: self.sent_t[member] = self.mono()
        else:       self._pace(member, tool, cancelled)   # 重发时从第一次的 mark 算，睡在锁里
        ...
        except (mcp.McpError, OSError, ValueError, http.client.HTTPException) as e:
            ...
            continue                                      # path_plan / move_to / look …（RETRY_TOOLS）再发一次
```

walker 线程自己的调用在锁里睡时，挡住的只是别的线程（HTTP 线程、route 的验证）；walker 是单线程的，它自己的 `call_now` 不会和它同时发。会挡住停下的，是 HTTP 线程里的普通调用，也就是 `_direct_check` 给主力发的那次 `path_plan`。路线可疑地绕路、或者 `walk_only` 时才会发它，移动中也能调（`make_plan` 不拿 walker 的锁）。退避的时候后端本来就在出错，传输错误比平时多。`%TEMP%\lows1fu\a\scratch_lock.py lost` 用真实时钟：HTTP 线程的 `path_plan` 第一次马上返回 `McpError("sidecar transport error")`，0.3 秒后主线程发 `call_now`：

```
lost-answer resend of a paced call: call_now waited 2.70 s
sent: (-0.31 http path_plan) (2.70 http path_plan) (2.70 MainThread move_to)
```

第一次回答如果是超时（Live 的会话 5 秒）才丢的，重发时间隔已经过了，不会再睡，所以只有"很快报错"这种丢法会挡住停下。退避、移动中规划、触发直接检查、很快丢回答、这 3 秒里要停下，几件事要同时发生，所以定为低。竞争那条路更窄：锁外查完、放开锁，到进锁之前，别的线程正好记了 mark（`:669-671` 之间没有占位）。上面 40 秒的压测一次也没碰上。两条路的改法相同：每次等待都在锁外，进锁后发现还要等，就放开锁回去再等。

### 新线程测试：稳定，但没测第二次看

`test_no_pacing_wait_holds_a_member_s_lock` 用门控的假 `sleep`：等待方进了 `_pause` 才 `entered.set()`，这时锁已经放开，停下线程 `join(2.0)` 看它有没有被挡。断言不依赖时序，超时只是兜底；改回锁里睡时，停下线程卡在锁上，测试失败，`finally` 里的 `go.set()` 放行，不会挂住。`%TEMP%\lows1fu\a\scratch_repeat.py` 连跑 300 次 0 失败，加 32 个忙循环进程（16 核）再跑 200 次也是 0 失败。

缺口在断言（Issue 2）。停下和前一步在同一个假时刻（50.0），等待方睡满 3 秒醒来时，从停下算也正好满 3 秒，所以"再看一眼"有没有都一样。`%TEMP%\lows1fu\mut.py MH` 把循环改成睡一次就记 mark 返回，longmove 337 条全过。`%TEMP%\lows1fu\scratch_mh.py` 用真实时钟、间隔 1 秒，停下在等待中途发出：

```
f025a44：route 的验证在停下 1.00 s 后发出
MH：      0.45 s 后发出（短于间隔）
```

### 主工作树的并行 route

主工作树在 44402d1 上，`route/` 有 9 个文件未提交（614 行增、94 行删）；分支新增的文件只有 `reviews/review-lows1-20261209.md`，也不和未跟踪文件重名。那份 Prober 是 `Prober(members, mcp_config, timeout_s=, snapshot_path=, max_age_s=, client_factory=, snapshot_reader=, sessions_per_member=4)`，每次调用借一个空闲会话；非 `ToolError` 的错误交给 `collector.mcp.discard`，它调 `close(timeout=)`，`PacedClient.close(*a, **k)` 接得住。`RouteService(cfg=, data=, links=, prober=, cache=)` 也接得住 `make_route` 传的三个参数。

`%TEMP%\lows1fu\b\scratch_route_par.py` 在 `b` 副本（f025a44 加主工作树的 `route/`）里用真的 `make_route(pace=live.route_pace)`、假的 `mcp.Client`，间隔 1 秒，主力走一步后同时起 4 个验证，0.3 秒后发停下：

```
Prober: route.verify max_sessions 4
halt waited 0.000 s
sends: 0.00 live move_to, 0.42 live move_to(停下), 1.42 / 2.42 / 3.42 / 4.42 route path_plan
errors: ['OSError'], closed sessions: ['wow_owenzb']（出错的会话经 PacedClient.close 关掉）
```

上一轮同样的情况停下晚 11.91 秒，现在是 0.000 秒。

### `root_end` 加 `bar_busy(c, "root")`

`bar_busy(c, "root")` 要求 `memory["root_bar"]` 和正在读的 `cast_bar` 是同一个条（施法时刻、法术都相同），而且属于这次撤退。`root_bar` 只由 `bar_learn` 写，前提是定身表行（`bar_marked`）发出的施法被服务器接受、并且有读条。定身表的 casting 行留住旧条时返回 HOLD，`bar_mark` 不记 HOLD。所以撤退开始时就在读、被定身或昏迷留住的条，`bar_busy` 都是假，照旧写 `root_end` 带 `held`：`test_a_bar_of_the_retreats_start_the_root_kept_is_dropped_at_its_end_and_said_so`、P2 的 `..._kept_by_a_stun_...` 和 M9 都过。变异 MC（去掉这个条件）被新测试抓住。

### 下船失败后的间隔

```python
# longmove/engine.py:2713-2726（对岸）
failed = r.setdefault("leave_fail_t", {})
...
if n in failed and self.bo is not None and now - failed[n] < pace_s: continue
try:   self._call(n, "leave_transport", now=True); r["left"].add(n); r["left_t"][n] = now; failed.pop(n, None)
except: failed[n] = now
```

第一次下船不在 `failed` 里，立刻发。变异 ML（进入下船阶段就当所有人都失败过一次）被 3 条测试抓住。OK 之后还在船上的人到了时间立刻再发，这次再失败，就从失败时刻起隔 `pace_s`。`_off_deck`（`:2556-2559`）不分成功失败，每次重发都用 `max(resend_s + 1, pace_s)`，所以 README 那句"回答 OK 之后的重发照旧"对它不完全成立（Issue 3）。变异 MK（不记失败时刻）、ME（甲板上的间隔不看 `pace_s`）都被新测试抓住，新测试的不退避分支也断言了每轮重试。

</details>

<details>
<summary>File map</summary>

- `longmove/live.py`：`Live._pace_unlocked`（新）；`route_pace` 和 `_send` 的第一次等待改到锁外；`make_route` 有 `sessions_per_member` 才传；接口列表和 `call_now` 的说明写上下船。
- `longmove/engine.py`：对岸下船失败后记 `leave_fail_t`，退避中隔 `pace_s` 才重试；`_off_deck` 退避中的重发间隔取 `max(resend_s + 1, pace_s)`。
- `decide/trees/shared.py`：`bar_drop_mark` 的 `root_end` 条件加 `not bar_busy(c, "root")`。
- `longmove/README.md`：移动中规划的代价、锁外等间隔、下船失败后的间隔。
- `longmove/tests/test_http.py`：`test_no_pacing_wait_holds_a_member_s_lock`（真线程）、`test_make_route_passes_route_s_sessions_per_member_when_it_has_one`；route 验证那条改成记下 `PacedClient`。
- `longmove/tests/test_engine.py`：`test_a_failed_leave_is_tried_again_a_pace_later_in_the_backoff`。
- `decide/tests/test_castbar.py`：`test_a_rooted_bar_through_a_second_root_then_switched_off_is_no_root_end`。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lows1b diff 8b78ea9 f025a44`。副本和脚本在 `C:\Users\Administrator\AppData\Local\Temp\2\lows1fu\`（`a`：f025a44；`b`：f025a44 加主工作树的 `route/`）。

</details>

VERDICT: APPROVED
