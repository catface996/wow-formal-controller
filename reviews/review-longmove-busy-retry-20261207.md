# 游戏服务器拒绝调用（server busy）时，longmove 停一下再重发

2026-12-07 12:49:52 UTC 起，游戏服务器在负载高时用 isError 文本拒绝调用："ERR server busy"（每 3–8 秒一次，每次持续 1–2.5 秒），有时是 "sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)"。12:50:02，一个被拒的 move_to 让 `_send_step` 停掉了整趟，离 Lakeshire 还有 116 码。这次改动（0cf893a，对比 72e78e9）把 `Live.call` 改成一个循环：path_plan / flight_map / move_to / look / status 的错误回答匹配 `BUSY_RE` 时，持着该成员的锁先停 1 秒再发，之后停 2 秒、3 秒，每次记一条 `call_busy`；第四次还被拒，就抛出和以前同样文本的 GameError。fly / board_transport / leave_transport / loot / follow 不重发，传输错误仍然只重开一次。

非忙路径和旧版逐项一致：我用新旧两版 `Live.call` 对照跑了 10 个工具 × 13 种回答，结果全部相同。163 个测试通过，测试不写真实日志。步行确实修好了：在模拟的限流里走 1200 码，旧代码 40 趟全停，新代码 40 趟全到。

需要注意：停顿发生在一轮 tick 的中间。多成员循环里排在后面的成员，拿到的是按这一轮开始时的视图算出来的命令。地铁进站、出站时，一个成员的 move_to 在等的时候，另一个成员已经换了地图，接着就收到另一张地图坐标的 move_to（confirmed：模拟里 80 趟地铁有 23 趟因此掉队停下；容忍失败的循环不做忙重发时，0 趟）。主力的步进和停下命令同样最多晚约 6 秒、重新规划后约 13 秒才送达，用的是旧视图（likely）。控制台退出时 4.5 秒后就杀进程，tick 如果正停在重发里，停下命令和结束通知都来不及发（likely，低）。`BUSY_RE` 也会匹配 sidecar 断线，不只是限流（likely，低）。

**Verdict**: NEEDS_CHANGES

## 高层视图

一次调用最多重开一次传输、停顿三次，两个额度互不重置。只有错误回答才拿去匹配 `BUSY_RE`。快速拒绝时，一次调用最多多花约 6.3 秒（4 次发送加 6 秒停顿）；如果每次被拒都要等到 5 秒的 HTTP 超时，约 26 秒。

按工具决定重发，范围划得太宽。move_to 既用在失败就停掉整趟的地方（`_send_step`、`_halt_main`），也用在本来就容忍失败、2–3 秒后会自己重发的循环里（地铁和码头的 `_resend`、飞行点集合、战后拾取）。在后面这类循环里，停顿除了拉长 tick，还会让后面的成员收到按旧视图算出的命令：地铁出站时，map 369 的出口坐标会发给已经回到 map 0 的人。让这类循环只发一次，模拟里地铁 80 趟就全部到达。

主力的步进点和停下位置，都是按 tick 开始时的视图算的。停顿期间开始的战斗照样收到 40 码的一步，晚到的停下命令会把主力拉回几秒前站的地方。卡住检测在模拟里没有被误触发。

快速拒绝时，单轮最多阻塞：步行约 13–19 秒，五人循环（flight_map、地铁、码头）约 32 秒，都在 `tick_stall_s` 120 秒以内。成员锁只有 tick 线程和 POST /plan 会抢。POST /stop 要等当前这一轮结束才生效，控制台退出时等的时间可能不够。

重发的五个工具都是幂等的，即使 sidecar 报错时命令其实已经执行了，再发一次也无害。follow 不重发是对的，walker 会在 5 秒后补发。fly / board_transport 不重发也对，但步行现在能熬过限流，会有更多行程在限流中走到飞行和上车；如果服务器的 "ERR server busy" 是在命令交给游戏之前就返回的，可以只对这一句给它们加重发，这要先看服务器代码确认。

新测试覆盖了需求：被拒后带停顿重发，最后一次也被拒就放弃，fly / board_transport / follow 和其他错误都不重发。没测到的有：非忙错误的文本、忙和传输错误混在一起的情况、日志写不进去的情况，以及任何引擎层面的行为。

<details>
<summary>Issues (8)</summary>

1. **地铁换图后收到旧地图的坐标** — 进站 / 出站阶段的 `_resend` 在 tick 中间停顿，后面的成员已经换了地图，还会收到另一张地图的 move_to（模拟 23/80 掉队停下）。让容忍失败的循环（`_resend`、`_fly` 集合阶段、`_loot_tick`）不做忙重发，比如给 `Live.call` 一个只发一次的开关或单独的 deps 方法，并加一个引擎测试。
2. **主力的命令按旧视图晚到** — `_send_step` / `_halt_main` 停顿后才送达，停顿期间开始的战斗照样收到 40 码的一步，停下命令把主力拉回旧位置；again 补发被拖延后，下一轮还会多记一次 still。要么接受并在 README 里写明，要么换成引擎层的做法：被拒就本轮不发、`w["sent"]` 保持不变，下一轮按新视图重算，连续被拒超过 N 秒再停。
3. **退出时来不及停下** — 控制台 POST stop 之后 4.5 秒就杀进程，tick 停在重发里时，`_stop` 的停下命令和结束通知都发不出去，通知会被当成异常结束补发。服务退出时（`walker.closing`）不再做忙重发，或者让控制台多等一会儿。
4. **BUSY_RE 也匹配 sidecar 断线** — 单独一句 "sidecar transport error" 就算忙，某个成员的 sidecar 挂了时每次调用都白等约 6 秒，报告里还记成 busy。只匹配已知的两句（server busy；sidecar transport error 加 too many open files），或者在 call_busy 里记下匹配到的是哪一句。
5. **限流中走到 fly / board_transport** — 模拟里 80 趟飞行有 1 趟因为第二个人的 fly 被拒而分队。先确认服务器的 "ERR server busy" 是不是在执行前返回；如果是，只对这一句给 fly / board_transport / leave_transport 加重发（possible）。
6. **测试缺口** — 补上：ok:false 和 "ERR" 文本这两种非忙错误的文本断言；不重发时 GameError 的文本；忙和传输错误混合（只重开一次，最后抛传输错误的文本）；忙时不重开会话；日志抛 OSError 时照样重发；一个引擎层测试，覆盖 12:50:02 这一幕：一次被拒的 move_to 之后仍然到达终点。
7. **call_busy 在状态里看不到** — 它由 `Live.log` 直接写入，没有 seq，也不进 `walker.events`，GET /api/longmove 和 wait 都看不到，轮询的 agent 只会看到一轮很慢。可以在状态里加一个计数，或者交给 walker 来记。
8. **文档小错** — README 说 follow"由下一轮重发"，实际要等 `follow_every_s`（5 秒）；`live.py` 模块说明里 `call(...)` 那一行没提忙重发。

</details>

<details>
<summary>Details</summary>

## 重发循环和旧行为的对照

对照方法：把 72e78e9 的 `live.py` 作为另一个模块加载，用同一个假客户端，对 10 个工具（BUSY_TOOLS 五个，加 follow、fly、board_transport、leave_transport、loot）分别跑 13 种非忙回答：成功文本、成功 dict、ToolError、`{"ok": false, "error"}`、没有 error 的 ok:false、" err …" 和 "ERROR: …" 文本、McpError 一次和两次、OSError(24) 一次、ValueError 两次、RemoteDisconnected 一次、开会话失败。返回值、GameError 文本、发送次数、client_factory 调用次数全部和旧版相同。唯一的差别是 ToolError 路径不再 `from None`，只影响异常上的 context 标志，打印出来的 traceback 一样，也没有代码读它。

带忙文本的情况只在 BUSY_TOOLS 上有差别。有一个组合值得知道：忙 → 传输错误 → 忙 → 传输错误时，第二次传输错误用掉了唯一的重开额度，最后抛出的是传输错误的文本（`Owentank move_to: t2`），不是忙的文本。本进程自己的句柄耗尽（errno 24）是 OSError，走传输错误那条路，不会被当成忙。

## tick 里的停顿：地铁换图后的旧坐标

（confirmed）多成员循环在 tick 开始时就决定好了给谁发、发什么，然后一个一个发：

```python
# engine.py 1988-1998，地铁出站阶段；1859-1872 进站阶段同样
out = [n for n in alive if mem[n].get("map") == c["tram_map"]]   # 本轮开始时的视图
...
for n in out:
    self._resend(n, exit_p, now)     # 每个 move_to 现在都可能在 Live.call 里停 1+2+3 秒
```

以前每次调用约 100 ms，视图几乎来不及过时。现在一个成员被拒后要停几秒，排在后面的成员可能就在这几秒里走进出口触发点、加载到了 map 0，然后照样收到 map 369 的出口坐标：

```
tick 开始：视图里 A、B 都在地铁站（map 369）
  _resend(A, 出口点) ── server busy ── 停 1 s ── 停 2 s ── OK
                         （这期间 B 走进出口触发点，加载到 map 0）
  _resend(B, 出口点) ── OK：B 在 map 0 收到 (80.2, 2490.9, -1.9)
下一轮：B 不在 out 里，没人再给它发命令，它朝那个坐标走远 → 掉队 40 秒 → 停下
```

模拟：用 `longmove/tests/test_engine.py` 的 World 和 Riding.tram_world，外面包一层，按新版 `Live.call` 的规则处理忙。忙的时段按现场的规律随机生成（每 3–8 秒一次，每次 1–2.5 秒），停顿期间世界时间按 0.25 秒一步推进（脚本是放在 %TEMP% 里的临时文件，没进仓库）。铁炉堡到暴风城跑 80 趟：旧代码 0 趟到达，都停在步行的 "move_to 失败"；新代码 57 趟到达，23 趟停在 "Owenheal 掉队 322 码，等了 40 秒没跟上"，这 23 趟每一趟都有跨地图的 move_to。只让 `_resend`、`_fly` 集合阶段、`_loot_tick` 里的 move_to 不做忙重发时，80 趟全到，一次跨地图的 move_to 都没有。坐船（模拟里码头和船都在 map 0）三种做法没有差别。真实服务器收到另一张地图的坐标会怎么做（拒绝，还是按单次 150 码的规则朝那个方向跑），决定了现场有多严重，但命令一定会发出去。

这三类循环有个共同点：失败都被吞掉，2–3 秒后（`resend_s` 或 `resend_s + 1`）会重发。在这里做忙重发，好处只是早一两秒，代价是整轮的视图都过时了。地铁上车也一样：先给边缘的成员补发 move_to，同一轮再 `_board`，而剩余时间是按停顿之前的读数判断的（`min_board_s` 6 秒 + 每人 0.2 秒）。战后拾取每具尸体限 10 秒（`loot_corpse_s`），两次 move_to 的停顿就能把这 10 秒用完。

## 主力的步进和停下按旧视图送达

（likely）`_send_step` 发的是 tick 开始时算出的、前方 `step_yd` 40 码的点；`_plan_walk` 后面紧接着 `_send_step`，最坏两条停顿链连在一起，约 13 秒。停顿期间 walker 看不到战斗，也就不会进入暂停。战斗如果在这段时间开始（比如治疗在后面被打，主力自己没被打），主力照样收到这一步，要等下一轮才暂停。`_halt_main` 发的是停顿之前的位置；停顿期间主力如果还在朝上一个步进点走，晚到的停下命令会让它走回几秒前站的地方，最多一个步长。旧代码遇到这种情况会直接停掉整趟，所以这不比以前差，但这是新出现的行为，README 没有写。

卡住检测（`stuck_s` 6、`noprog_s` 15、`resend_s` 2）在 40 趟限流中的 1200 码步行里一次都没有被触发。原因是只有主力离当前步进点不到 `reach_yd` 6 码、还在走的时候才发新一步，7.5 秒的历史窗口里有移动中的样本；重新规划又会清空 `hist` 和 `prog`。会被触发的是 again 那条路（likely，低）：主力已经站了 `resend_s` 2 秒才补发，补发再停 6 秒，加起来超过 `stuck_s`，下一轮记一次 still 并重新规划。要连续 3 次、中间进展不到 20 码才会停下，而旧代码遇到这次被拒就直接停了。

## 每轮最多阻塞多久，和看门狗、锁、退出的关系

Live 开会话时 HTTP 超时是 5 秒（`timeout=5.0`）。快速拒绝时每次调用最多多花约 6.3 秒，每次被拒都要等满 5 秒时约 26 秒，再加一次传输重开（新会话要发 initialize、initialized、call）还要多约 15 秒。按快速拒绝算，单轮最多：步行 path_plan + move_to 约 12.6 秒，move_to 最终失败时 `_stop` 的 `_halt_main` 再加约 6.3 秒；飞行最后一轮五个 flight_map 约 31.5 秒，之后五个 fly 不停顿；地铁或码头最多五个 `_resend` 约 31.5 秒；拾取两个 move_to 约 12.6 秒。`check_stall` 从 tick 开始计时，阈值 120 秒，只在重新规划时（`self.busy`）放宽到 3 倍。所以只有每次被拒都要等满 5 秒时，五人循环（约 130 秒）才会发出一次 stalled 通知，这个通知也不会停掉行程。

成员锁在停顿期间一直拿着。会调用 `Live.call` 的只有 tick 线程，和 HTTP 的 POST /plan（`make_plan` → `_direct_check` → 主力的 path_plan，只在 walk_only 或疑似绕路时才调）。POST /start 的 `make_plan` 只在没有行程时跑。通知、outbox、stall、看门狗线程只调用 orca。route 的 RouteService 用自己的 Prober 会话和锁（`route/verify.py:143`），不经过 `Live.call`。GET /api/longmove 和 wait 不拿 walker 锁；POST /nodes 要等这一轮结束；POST /stop 只是打个标记，下一轮才生效。

（likely，低）控制台退出时（`heal-guard-app/main.js` 428-447）：POST stop，等 1.5 秒，写 stop 文件，再等 6 × 500 ms，然后杀进程，一共约 4.5 秒。tick 停在重发里时，stop 请求要等这一轮结束才生效，`_stop` 里的 `_halt_main` 自己又可能停顿，所以进程可能在发出停下命令和结束通知之前就被杀掉。结果是主力一直走到最后一个步进点（≤ 40 码），outbox 里 armed 的条目由 `longmove outbox` 按"服务异常结束"补发。

## 哪些工具重发：幂等性，以及留在外面的 fly、board_transport、follow

BUSY_TOOLS 都是幂等的。path_plan、look、status 只读；move_to 设置目的地，以最后一次为准；flight_map 打开飞行点地图，顺带开启这个点，再开一次无害。所以即使 "sidecar transport error" 发生在命令已经到了 sidecar 之后，再发一次也只是重复同一个动作。status 在 walker 里没有调用点。

follow 不重发是对的。`_follow` 在调用之前就记下了 `follow_t`，失败了也吞掉，5 秒后（`follow_every_s`）人还在 `follow_yd` 8 码以外就再发一次；超过 `group_yd` 30 码，主力会停下来等。如果给它重发，每一轮步行都可能为两个跟随者各停 6 秒左右。leave_transport 失败了，下一轮靠站时会再试；loot 失败了就跳到下一具尸体，这两个也不需要重发。

fly 和 board_transport 不重发，是因为命令可能已经执行了，这个理由对 sidecar 报错成立。但步行现在能熬过限流，就会有更多行程在限流中走到飞行和上车这一步。fly 循环里第二个以后的人被拒，就会分队（`_fly` 1786，`split=bool(flown)`）。模拟的 80 趟飞行：旧代码 24 趟到达，其余停在步行或 flight_map；新代码 79 趟到达，1 趟停在 "Owenlight 起飞失败：fly: ERR server busy"，分队。（possible）如果 MCP 服务器的 "ERR server busy" 是在把命令交给游戏之前就返回的，只对这一句给 fly / board_transport / leave_transport 加重发是安全的，"sidecar transport error" 仍然不能算。这要看服务器限流那段代码才能确认；在确认之前，不建议增删工具。

## BUSY_RE 的范围和 call_busy 的记录

（likely，低）`BUSY_RE` 有三个分支，不区分大小写，没有锚点，只用在错误回答上：ToolError 的 "tool: <回答前 200 字>"、ok:false 的 error（没有 error 时是整个 dict 的文本）、"ERR" 开头的文本。单独一句 "sidecar transport error" 就算忙，所以某个成员的游戏客户端或 sidecar 挂了（连接被拒）、sidecar 超时、连接被重置，都会被当成限流。对这五个幂等工具，后果只是每次调用多等约 6 秒再失败，但 call_busy 和报告里的 "busy retries" 会把这类故障也算成限流。反过来，如果服务器改成在 HTTP 层限流（503 / 429），会走传输错误那条路，立刻重开一次，不停顿；这次现场的拒绝都是 isError，眼下碰不到。

`trips_of` 按行程统计 call_busy，汇总里打印 "busy retries N"（我用合成日志试过）；`--trips` 的单行里没有这个计数。call_busy 由 `Live.log` 直接写入 jsonl，不经过 `Walker.log`，所以没有 seq，也不进 `walker.events`：GET /api/longmove 的事件列表、wait、页面都看不到，只有日志文件和报告里有。POST /plan 线程里产生的 call_busy，会按时间算进当时正在跑的那一趟。

## 测试

`_busy_live` 用真实的 collector 配置（只读）构造 Live，把 `sleep` 和 `log` 换成列表，所以新测试不会真的停顿，也不写文件。整套测试跑完，worktree 里仍然没有 `logs/` 目录，`data/` 下也没有文件被改动；引擎测试用的是 World.log，只写在内存里。

新测试断言了需求的三部分：带停顿重发并记 call_busy（isError、文本、dict 三种形式都有），四次都被拒时抛出原文本，不该重发的工具和非忙错误只发一次、不停顿、不记日志。没测到的：ok:false 和 "ERR" 文本这两种非忙错误的文本（改前改后都没有断言，上面的对照只是这次评审跑的）；不重发时 GameError 的文本；忙和传输错误混合；忙时不重开会话（假客户端没有数 `__init__` 的调用次数）；日志抛 OSError 的情况；leave_transport 和 loot（只靠集合成员关系隐含覆盖）。也没有引擎测试覆盖 12:50:02 这一幕本身（一次被拒的 move_to 之后仍然到达终点），或者保证容忍失败的循环不停顿，所以第一条问题没有被任何测试拦下。

</details>

<details>
<summary>File map</summary>

- `longmove/live.py` — 新增 `BUSY_WAITS_S` / `BUSY_TOOLS` / `BUSY_RE`（45-51）；`answer_error` 提出错误文本（173-179）；`self.sleep`（295）；`Live.call` 改成带传输额度和忙额度的循环（396-432）。
- `longmove/tests/test_http.py` — `_busy_live` 假客户端和三个忙重发测试（678-738）。
- `scripts/longmove_report.py` — 每趟的 `busy` 计数，汇总里加 "busy retries"。
- `longmove/README.md` — 日志事件列表加 call_busy 的说明。

完整 diff：在 `C:\Users\Administrator\Desktop\wow-lm-dev9` 里运行 `git diff 72e78e9 0cf893a`。

</details>

**Verdict**: NEEDS_CHANGES
