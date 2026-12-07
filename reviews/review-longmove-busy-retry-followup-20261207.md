# 服务器忙时只在三处等待：24e8d07 跟进评审

24e8d07 回应第一次评审（0cf893a，NEEDS_CHANGES）。`Live.call` 回到 72e78e9 的一次性发送。新的 `Live.call_patient` 在回答被判为忙（`server busy`、`too many open files`）时停 1、2、3 秒再发，每次停之前问一次 walker 的 `_busy_note`。walker 只在"一次失败就停掉整趟"的三处用它：主力步进的 move_to（`_send_step`）、步行的 path_plan（`_plan_walk`）、飞行点的 flight_map（`_fly`）。坐车坐船、飞行点集合、拾取、follow、停下仍然只发一次。call_busy 改由 walker 自己记（有 seq，进 events），状态里多了 `busy_retries`。

新旧 `live.py` 并排对照了 740 次：`Live.call` 在包括忙在内的全部回答上、`call_patient` 在非忙回答上，都和 72e78e9 一致。171 个测试通过，没有写日志或数据文件。第一次评审的 8 条里，第 1、4、6、7、8 条已改，第 2、5 条在 README 里写明接受，第 3 条只解决了一部分。

Watch for: 飞行点那一轮，flight_map 循环停顿之后，fly 循环仍然按这一轮开始时的视图认定"没人在战斗、没人要求停"（confirmed，模拟：停顿期间 POST /stop，五个人照样起飞；停顿期间盗贼被打，五个人的 fly 都发了出去，真实服务器会拒绝正在战斗的那个人，队伍分开，正是 review 3 要防的情况）。停顿期间请求停止，这一趟的停止原因会变成"move_to 失败：move_to: ERR server busy"，还多记一次 call_failed（confirmed）。`_busy_note` 里的 `closing` 判断在 tick 中永远是 False，已经开始的停顿也不会被停止打断，控制台退出的 4.5 秒在最坏情况下会被用掉大半（likely，低）。新的引擎测试拦不住有人把 `_halt_main`、飞行点集合、拾取或 `_direct_check` 改成 patient（confirmed，变异测试）。

**Verdict**: APPROVED with suggestions

## 高层视图

`Live` 现在有两个入口，共用一个 `_send`。`call` 传入空的等待表，行为和 72e78e9 逐项相同。`call_patient` 只对 BUSY_TOOLS 停顿，所以 fly、board_transport、leave_transport、loot、follow 即使走 `call_patient` 也只发一次。`BUSY_RE` 去掉了单独的 "sidecar transport error"，sidecar 断线时不再白等 6 秒。

三个 patient 调用点只会从 tick 里被调到，而 tick 持有服务的锁，所以 `_busy_note` 改 `busy_retries`、`seq`、`events` 时，和这一轮其他日志在同一个线程里。POST /plan 的 `_direct_check` 和 POST /start 的 `start` 都不走 patient 调用，HTTP 线程上不会出现停顿，也不会记 call_busy。

步行一侧"按旧视图送达"的问题，README 写明接受：步进最多晚约 6 秒，重新规划时约 13 秒，期间开始的战斗要到下一轮才暂停。停下命令改回了一次性，第一次评审说的"晚到的停下把主力拉回旧位置"不会再发生。飞行一侧 README 没有写：flight_map 循环最多停 5 × 6 秒，之后的 fly 循环既不重新看视图，也不看 `stop_req`。fly 发出去就撤不回，有一个人在战斗中被拒就会分队。这一轮只要有过停顿，就应当在 fly 循环之前重新检查一次，有变化就留给下一轮。

停止请求只在下一次停顿之前起作用，正在进行的停顿会睡完，之后的发送照常进行；`closing` 判断在 tick 里走不到。步行时如果拒绝回得快，控制台的 4.5 秒还够发出停下命令，但余量很小。停顿期间请求停止时，停止原因会被换成服务器忙导致的失败。

变异测试显示，新测试能拦住"步进、path_plan、flight_map 不再 patient"，也能拦住"坐车、上车、follow、fly 变成 patient"，但拦不住 halt、飞行点集合、拾取和 `_direct_check` 变成 patient。

作为只重启 longmove 的部署是安全的。没有被拒时的行为和 72e78e9 相同；没有新的配置项、数据文件或文件格式，控制台不用改，状态只多一个 `busy_retries`（brief=1 的状态里看不到它）。拒绝回得快时，一轮最长约 32 秒（五人的 flight_map 都停满），步行约 13 秒，都在 `tick_stall_s` 120 秒以内。

<details>
<summary>Issues (6)</summary>

1. **flight_map 停顿后 fly 用旧视图** — `_fly` 的 flight_map 循环（`engine.py` 1772-1779）里有过停顿（`busy_retries` 变了）时，在 fly 循环（1800-1810）之前先看 `stop_req`，再用 `self.deps.view()` 检查有没有人 combat / attacked、是否都还在 `fm_gather_yd` 内，有变化就 return，交给下一轮。补两个引擎测试：停顿期间请求停止，没人起飞；停顿期间有人被打，没人起飞。
2. **停止原因被换成 move_to 失败** — `_busy_note` 因为 `stop_req` 拒绝停顿时，`_send_step`、`_plan_walk`、`_fly` 的 except 分支改用 `self._stop(self.stop_req or f"…失败：…")`，否则状态、结束通知和报告都说是服务器忙导致失败。
3. **停顿不会被停止打断，closing 判断走不到** — 把停顿改成分段睡（比如每 0.25 秒看一次 `stop_req`），或者让控制台在 POST stop 后多等几秒；README 的"服务正在退出时不再等"改成实际行为（只靠 POST /stop，正在进行的停顿会睡完）。
4. **测试漏掉的一次性调用点** — `BusyServer` 里改成断言"patient 的 move_to 次数等于 step 事件数"（能拦住 patient 的 halt；现在"等于 Owentank 的全部 move_to"在有 halt 的场景里会误报）；飞行测试断言集合阶段的 move_to 不走 patient；加一个拾取场景，断言 look 和拾取的 move_to 不走 patient；`make_plan(walk_only=True)` 断言 `_direct_check` 不走 patient。
5. **brief 状态看不到 busy_retries** — 把它加进 `BRIEF_KEYS`，像 `looted` 一样为 0 时省掉；用 brief=1 轮询的 agent 现在只能看到一轮变慢。
6. **README 小错** — 日志一节（171 行）的 call_busy 写"见下面'服务器忙'"，那一条在上面（112 行）。

</details>

<details>
<summary>Details</summary>

## 第一次评审 8 条的去向

第 1 条（地铁换图后收到旧地图的坐标）已改：`_resend`、飞行点集合的 move_to、`_loot_tick` 的 move_to 都走 `deps.call`，`test_the_rides_and_halts_send_once` 断言坐车阶段没有一次 patient 调用。第 4 条已改：`BUSY_RE` 只认 "server busy" 和 "too many open files"，"sidecar transport error … connection refused" 有测试。第 6 条的缺口基本补齐：ok:false 和 "ERR" 文本的错误文本、不重发时 GameError 的文本、忙和传输错误混合、忙时不重开会话（`opened` 只有 1 个）、12:50:02 那一幕的引擎测试都有了。"日志抛 OSError 时照样重发"不再需要单独测，日志改由 `Walker.log` 写，它吞掉所有异常。第 7 条已改：call_busy 有 seq，进 `walker.events`，状态里有 `busy_retries`，只是 brief=1 里没有（Issue 5）。第 8 条已改：README 里 follow 的说明改成"过 follow_every_s 秒会再发"，`live.py` 的模块说明加了 call_patient。

第 2 条在 README"服务器忙"一条里写明接受，halt 改回一次性后，"拉回旧位置"那一半已经不存在。第一次评审还提到 again 补发被拖延后可能多记一次 still，README 没写；这次的模拟里，同样的站立时间不加停顿也会记一次 still，没能把它和停顿区分开，所以不再列为问题。第 5 条（限流中 fly / board_transport 被拒导致分队）README 写明接受，没有去确认服务器是在执行前还是执行后返回 "ERR server busy"。第 3 条只解决了一部分，见"停止请求和控制台退出"。

## Live 的两个入口和 72e78e9 的对照

对照方法：用 `git archive` 把 24e8d07 导出到 %TEMP%，把 72e78e9 的 `longmove/live.py` 作为 `longmove.live_old` 放进去，用同一个假客户端分别构造新旧 `Live`，`log` 和 `sleep` 换成列表。10 个工具是 BUSY_TOOLS 五个，加 follow、fly、board_transport、leave_transport、loot。回答序列有 15 种非忙：成功文本、成功 dict、ToolError、带和不带 error 的 ok:false、" err …" 和 "ERROR: …" 文本、McpError 一次和两次、OSError(24) 一次、ValueError 两次、RemoteDisconnected 一次、McpError 后接 ToolError、McpError 后接 "ERR" 文本、KeyError。另有 7 种忙：isError、文本、dict 三种形式的 server busy，"Too many open files"，单独的 sidecar 断线，McpError 后接忙，连续五次忙。每种序列再分开会话成功和第一次开会话失败两种情况。比较的是返回值或异常类型和文本、发送次数、开会话次数、日志条数。新 `call` 和旧 `call` 在全部 22 种上一致，新 `call_patient` 和旧 `call` 在 15 种非忙上一致，unknown member 的文本也一致，两版都没有调用 `Live.log`。

引擎一侧，不带 patient 的 `_call` 仍然是 `self.deps.call(member, tool, **args)`。三个 patient 调用点在被拒次数用完、或 `_busy_note` 拒绝停顿时，抛出的 GameError 文本和 72e78e9 相同，停止文本也就相同。

## `_busy_note` 的调用路径

patient 调用点的全部调用路径是 `tick` → `_walk` → `_plan_walk` / `_send_step`，`_walk` → `_strike` → `_plan_walk`，以及 `tick` → `_fly`；`__main__.py` 179-181 在 `with lock` 里调用 `walker.tick()`。HTTP 一侧，POST /start 在锁里调用 `start()`，`start` → `_begin_segment` 只建状态，不发游戏调用；POST /plan 在锁外调用 `make_plan` → `_direct_check`，它在 `engine.py:593` 用的是一次性的 `_call`；`_fly` 重新规划时调的 `make_plan` 和命令行的 `python -m longmove plan` 也一样。跨线程的输入只有 `stop_req`（`request_stop` 在 HTTP 线程里不拿锁，只做一次属性赋值）和 `closing`。

## flight_map 循环之后的 fly：停顿期间的战斗和停止

（confirmed）飞行这一轮的判断都在 tick 开头做完：`_pause_reason` 看到有人在战斗，就按"战斗中不能坐飞行点，打完再飞"暂停（review 3，`test_nobody_flies_while_one_fights_even_in_a_hold`）；集合阶段检查每个人都在 `fm_gather_yd` 5 码内；`stop_req` 也只在 tick 开头看一次。之后的两个循环不再看这些：

```python
# engine.py 1772-1810（节选）
for n in alive:                                   # alive、没人在战斗、都在飞行管理员旁边：本轮开始时的视图
    r = self._call(n, "flight_map", patient=True, target=fm["id"])   # 每人最多停 1+2+3 秒
    ...
flown = []
for n in alive:
    self._call(n, "fly", target=fm["id"], destination=node)          # 不重新读视图，也不看 stop_req
```

72e78e9 里，从 tick 开头的判断到最后一个 fly 是 10 次调用，大约 1 秒；flight_map 一旦被拒，整趟就停下，没人起飞。现在每个人的 flight_map 最多多出约 6.3 秒。模拟用 `test_engine.py` 的 `Flying.flight_world`，外面包一层按 `live.BUSY_WAITS_S` 规则处理拒绝的假 `call_patient`，每次停顿把 World 的时钟往前推（脚本在 %TEMP%，没进仓库）。第一种情况：Owenlight 的 flight_map 第一次被拒，停顿期间 POST /stop，同一轮里五个人的 fly 全部发出，下一轮在天上停下（why"停止（请求）"）。第二种情况：Owenlight 的 flight_map 连续被拒两次，停顿期间 Owenblade 被打，五个人的 fly 都发出去了，包括战斗中的 Owenblade。World 不模拟"战斗中不能飞"；真实服务器会拒绝 Owenblade，前四个人飞走，它一个人留在怪旁边，`_stop(..., split=True)`。

要撞上这种情况，得在限流期间、在飞行管理员旁边，正好在停顿的几秒里开打或有人按停止，概率低，但后果是 review 3 专门防过的分队。修法见 Issue 1：重新读视图不需要任何游戏调用。另一种写法是"有过停顿就 return"，代价是下一轮五个 flight_map 重发一遍，持续限流时可能一再停顿。

步行一侧做了同样的模拟（path_plan 连续被拒两次，停顿期间治疗被打）：40 码的一步照样发出，下一轮（1 秒后）进入战斗暂停，主力走了 7 码后被叫停，和 README 的描述一致。

## 停止请求和控制台退出

（likely，低）控制台退出时（`heal-guard-app/main.js` 429-451，`longmoveStop` 631-648）：POST /stop，回答 stopping 后等 1.5 秒，写 `longmove.stop`，再等最多 6 × 500 ms，然后杀进程。POST /stop 不拿锁，tick 停在 `Live._send` 的 `self.sleep` 里时也能马上设好 `stop_req`。但这次停顿会睡完，`on_busy` 只在每次停顿之前问；第三次停顿之后已经没有额度，也就不再问。最坏的时间线：

```
t=0     POST /stop → stop_req；tick 刚进入第 3 次停顿（3 秒）
t=1.5   控制台写 longmove.stop
t=3.0   第 4 次发送 → 又被拒 → GameError → _stop("move_to 失败：…") → _halt_main（一次）→ 通知线程
t≈3.3   tick 结束 → 主循环看到 stop 文件 → finally：closing = True、stop_or_abort（已停）、flush_notify
t≈4.5   控制台杀进程；通知没发完的，由 longmove outbox 补发
```

如果停顿的是 path_plan，它在第 3 秒成功后，`_send_step` 还会先发一个新步进（第一次发送不需要问 `_busy_note`），停下命令要等 finally 里的 `stop_or_abort`，大约在第 3.5 到 4 秒。如果停顿的是 flight_map，就是上一节的起飞。4.5 秒内没发出停下命令时，主力会走到最后一个步进点（≤ 40 码）。0cf893a 最多要等约 13 秒，现在最多 3 秒，但 README 的"服务正在退出时不再等"说得比实际多。

`closing` 在 `__main__.py:200` 置位，那是在主循环退出之后；tick 只在循环里（181）运行，finally 里的 `stop_or_abort` 只会走到一次性的 `_halt_main`。所以 `_busy_note` 的 `closing` 判断在服务里永远看不到 True，`test_no_pause_once_a_stop_is_asked_for_or_the_service_exits` 里这个标志是手动设的。父进程消失时 `stop_req` 没有被设置，tick 会把停顿全部等完再退出。

（confirmed）停顿期间请求停止，还会换掉这一趟的停止原因。模拟：主力的 move_to 被拒，停顿期间 POST /stop，下一次又被拒，`_busy_note` 返回 False，GameError 传到 `_send_step`，执行 `self._stop("move_to 失败：move_to: ERR server busy")`，`_end` 再把 `stop_req` 清掉。事件依次是 call_busy、call_failed、stop。状态的 why、结束通知、报告里的失败调用数都说这一趟是服务器忙导致失败，实际上是用户（或控制台退出）停的。`_plan_walk` 和 `_fly` 的 flight_map 也一样。

## 引擎测试拦得住什么

在 %TEMP% 的导出副本里每次只改一处，跑 `BusyServer` 和 `test_http.Live`。会失败的变异：`_send_step`、`_plan_walk`、flight_map 改成一次性；`_resend`、board_transport、follow、fly 改成 patient；`_busy_note` 去掉停止或 closing 判断；`BUSY_RE` 加回 sidecar；`call` 也做忙重发。不会失败的变异：`_halt_main`、飞行点集合的 move_to、拾取的 move_to 和 look、`_direct_check` 的 path_plan 改成 patient。

`test_the_rides_and_halts_send_once` 名字里有 halts，但它只断言 patient 调用属于 {(path_plan, Owentank), (move_to, Owentank)}，halt 的 move_to 和步进的 move_to 在这里分不出来。`test_a_refused_step_is_waited_out_and_the_walk_arrives` 断言"patient 的 move_to 次数等于 Owentank 发出的全部 move_to"，这只在没有 halt 的场景里成立：场景里一旦有一次正确的一次性 halt，这条断言就会误报。飞行测试只排除了 fly、follow、board_transport、loot、look，没排除成员的 move_to，而飞行点集合正是第一次评审第 1 条点名的三类循环之一。`_direct_check` 如果变成 patient，`_busy_note` 会在锁外的 HTTP 线程上运行，和 tick 争用 `seq += 1`，还会把 POST /plan 的 call_busy 记进正在跑的那一趟。

</details>

<details>
<summary>File map</summary>

- `longmove/live.py` — 模块说明加 call_patient（10-11）；注释和 `BUSY_RE` 收窄（47-55）；`call` / `call_patient` / `_send`（400-441）。
- `longmove/engine.py` — `busy_retries`（241、507、679）；`_call` 的 patient 参数和 `_busy_note`（1026-1045）；三个 patient 调用点（1675、1685、1774）。
- `longmove/tests/test_engine.py` — `patient_calls` 和 `BusyServer` 五个测试（2341-2421）。
- `longmove/tests/test_http.py` — `_busy_live` 和六个 Live 测试（678-779）。
- `longmove/README.md` — "服务器忙"一条（112）；日志一节的 call_busy（171）。
- `scripts/longmove_report.py` — 每趟 busy 计数和汇总（0cf893a），`--trips` 单行加 busy（24e8d07，171 行）。
- `reviews/review-longmove-busy-retry-20261207.md` — 第一次评审，随这次提交进库。

完整 diff：在 `C:\Users\Administrator\Desktop\wow-lm-dev9` 里运行 `git diff 0cf893a 24e8d07`（这次的修改）和 `git diff 72e78e9 24e8d07`（相对线上版本的全部改动）。

</details>

**Verdict**: APPROVED with suggestions
