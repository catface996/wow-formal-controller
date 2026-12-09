# longmove 退避后续低项、读条后续低项和下船立刻发：审查（44402d1..16a0043，另加 lows-1b 986483d）

审查范围是 `git diff 44402d1 16a0043`：db0675e 修 `reviews/review-mcp-keepalive-final-20261209.md` 留下的 5 条 low，16a0043 修 `reviews/review-castbar-followups-20261209.md` 留下的 4 条 low；补充一节审 `lows-1b` 的 986483d（Supervisor msg_52ca00475b5e：`leave_transport` 立刻发）。9 条 low 都修到了：退避中被压住的重发不再清空卡住历史，拾取人的停下也走 `call_now`，route 的验证调用按同一份每人间隔放慢，`root_end` 只给定身前就在读的条并带上 `held`，`adopt_bar` 不再接手定身表行读的条，测试和文档都补上了。新问题出在第 3 条的实现方式：`Live.route_pace` 拿着角色锁睡着等间隔，而 `call_now` 也要这把锁，所以移动中有人调 `POST /api/longmove/plan` 时，停下主力会排在 route 的验证后面。986483d 在同一 tick 里不会给同一个人连发两条调用，不退避时行为不变，但对岸下船失败后在退避中变成每轮重发。行号按 16a0043，补充一节按 986483d。

Watch for：退避中、一趟移动进行时调 `POST /api/longmove/plan`，route 给主力的验证调用在 `Live.locks[主力]` 里最多睡 3 秒，这期间 walker 停下主力的 `call_now` 只能等着（中，confirmed：副本里停下晚了 2.91 秒；按主工作树未提交的并行 route，同一主力 4 个验证排队时晚 11.91 秒）。主工作树 route 的未提交改动去掉了 `Prober.clients`，新测试 `test_route_s_own_checks_are_paced_like_the_walker_s_calls` 在那份 route 下报 AttributeError（低，confirmed），生产代码能用。986483d：对岸下船的 `leave_transport` 失败时，退避中每个 tick 重发一次，不再隔 3 秒（低，confirmed：副本里 13 秒发了 14 次，改动前 6 次）。

**Verdict**: NEEDS_CHANGES

## High-level view

卡住判断（db0675e 第 1 条）：不退避时 `_held` 恒为假，`_walk` 和以前完全一样。退避时只有"主力已到步进点、等下一步"（`new`）被压住才清空历史，被压住的重发（`again`）保留历史，真卡住时照样判出来，也不会误判。回放测试在 `resend_s` 1 和 2 下都是三次判卡住后停下，每次比不退避最多晚 3 秒。

停止类命令（第 2 条）：longmove 只发两种停止，`_halt_main` 和 `_loot_end(halt=True)` 的 `move_to`，两处都走 `call_now`，整个 longmove 没有 `stop_follow`、`stop_attack` 或取消类命令。不退避时 `Live.call_now` 和 `Live.call` 只差 `_pace` 里那次 `backoff()`（最多一秒读一次快照），发送、丢了回答的重发、出错处理都一样，所以 `_loot_end` 不退避时行为不变。walker 是单线程的，它自己的调用不会和 `call_now` 同时进行；会撞上的是别的线程拿着同一角色的锁。

route 验证放慢（第 3 条）：`PacedClient` 每次调用前问 `Live.route_pace`，它走 `Live._pace`，读写同一份 `sent_t`，所以 route 和 walker 共用一个每人间隔（route 的成员来自 `collector/config.json`，和 `Live.locks` 的键一致）。route 的会话（`collector.mcp.Client`）、超时（`plan_timeout_s`）、`mcp_config`、`max_age_s` 都和 `RouteService` 自己建 Prober 时一样，会话在第一次间隔之后才开。不退避时不睡，只是同一角色有调用正在进行时要等它答完才拿得到锁（通常零点几秒）。退避时 `route_pace` 拿着角色锁睡最多 3 秒，而 `POST /plan` 跑在 HTTP 线程、移动中也能调：停下主力被锁挡住，route 的验证还占满主力的每个 3 秒窗口，这次规划期间主力的步进一直被压住。

主工作树的 route（只读看了 `git diff -- route`）：`RouteService(cfg, data, links, prober, cache)` 和 `Prober(..., client_factory=, ...)` 的签名都还在，合并部署后生产路径能用。用那份 route 跑 longmove 测试，只有上面那条测试在最后一步 `prober.clients` 报错。新 route 读 `sessions_per_member`，`make_route` 没传，现在只是碰巧和默认值一样是 4。新 route 并行验证，退避时多个验证在 `route_pace` 里排队，停下主力被挡的时间跟着成倍增加。

读条（16a0043）：live 里施法时刻是 runner 发出动作后的时钟（`decide/runner.py:305`、`:313`），晚于决策时刻，所以严格的 `cast_bar["t"] < t0` 正好把定身第一轮及以后开始的条排除在 `root_end` 之外：P1 写 `retreat`，P2 写 `root_end` 带 `stun`，M9 写 `retreat`。还会标错的只有一种：同一个定身表读条里来了第二次定身，第二次结束后关掉开关，这个条又写成 `root_end`。`adoptable` 加的 `bar_busy(c, "root")` 只影响 P3。没有 `held` 字段的旧日志行照旧显示"定身结束"。

下船立刻发（986483d）：两处 `leave_transport`（对岸下船、太早上甲板的人在船开前下来）都去掉了 `_held`、走 `call_now`。同一 tick 里不会给同一个人连发两条：太早下船那处后面的 `move_to` 回岸边仍然先看 `_held`，刚下船的人在退避中被压到以后。船上的人 OK 之后的重发间隔是 `max(settle, resend_s + 1)`，`settle` 至少 4 秒（退避且没人打架时 8 秒），比 3 秒的间隔稀，不会太密。会太密的是失败以后：对岸下船失败的人不进 `r["left"]`，下一个 tick 立刻再发。

测试和文档：四套测试在 16a0043 的副本里全过（decide 1141、collector 221、common 160、longmove 333），986483d 的 longmove 334 条全过；check.js 接上 live 日志的拷贝是 37236 passed、0 failed（17408 行真实日志，0 行没有格式）。我抽做的 11 个变异抓住 10 个，剩下一个是等价的。CRLF 文件的换行都保持了。文档和代码一致，例外是第二次定身的那个边界情况和 `live.py` 里 `call_now` 的说明没提下船。

<details>
<summary>Issues (6)</summary>

1. **停下主力被 route 的间隔等待挡住**（中，confirmed）：`longmove/live.py:593-602`（`route_pace` 在 `with self.locks[member]` 里调 `_pace`）、`:614-620` 和 `:647`（`call_now` 进 `_send` 也要这把锁）。场景：退避中、移动进行时调 `POST /api/longmove/plan`，route 正在给主力做验证，这时要停下主力（开打、等掉队的人、`stop_short_yd`、stop / abort），停下晚 2.9 秒；按主工作树的并行 route，4 个验证排队时晚 11.9 秒，整个 tick 停住。986483d 以后下船的 `call_now` 也一样。改法：`route_pace` 在锁里只算要等多久、到点时盖 `sent_t`，睡觉放到锁外；补一条"route 在等间隔时，另一个线程的 `call_now` 立刻发出"的测试。
2. **移动中规划时 route 的验证占满主力的间隔**（低，likely）：同一处。场景：同上，一次 POST /plan 给主力做 k 次验证，主力的下一步被压住约 3k 秒，停在步进点。改法：在 longmove/README.md"跟着采集器退避"里写明这个代价；要不要在退避中限制移动时的 POST /plan，由 Supervisor 定。
3. **新测试依赖 HEAD 的 `Prober.clients`，`make_route` 不传 `sessions_per_member`**（低，confirmed）：`longmove/tests/test_http.py:1129`、`longmove/live.py:251`。场景：主工作树的 route 改动提交以后，这条测试报 AttributeError；以后改 route 的 `sessions_per_member` 配置，longmove 建的 Prober 不跟着变。改法：测试在 `client` 工厂外面包一层，记下造出来的 `PacedClient`，对它调 `close`，不碰 Prober 内部；`make_route` 在 `rcfg` 里有 `sessions_per_member` 时才传（两份 route 都兼容）；合并前告诉 route 的改动者。
4. **同一读条里第二次定身后关开关，定身表的条仍写 `root_end`**（低，confirmed）：`decide/trees/shared.py:869-873`、`:1079-1081`。场景：开关开着，定身时 `rooted/C4_heal` 读 Heal，定身结束，读条没完又被定身，第二次结束后关掉开关，`walk` 丢掉这个条时写 `root_end`，控制台写"撤退开始时就在读的条"，而 `decide/README.md:96` 说这种条写 `retreat`。很少见，只影响文字。改法：条件里再加 `not bar_busy(c, "root")`，补一条测试。
5. **对岸下船失败后，退避中每个 tick 重发**（低，confirmed）：986483d 的 `longmove/engine.py:2708-2720`。场景：退避中（后端本来就在出错）到了对岸，某人的 `leave_transport` 被拒或丢了回答，它不进 `r["left"]`，之后每秒发一次，最多 `leave_max_s` 20 秒；改动前最多 3 秒一次。改法：第一次下船和 OK 之后的重发照旧立刻发，失败以后的重试在退避中隔 `pace_s`（记下这次尝试的时刻，或者只对失败后的重试看 `_held`）；补一条带 `no_leave` 的测试。顺带：`_off_deck` 的重发间隔是 `resend_s + 1`，`resend_s` 配成 1 时退避中 2 秒一次。
6. **`live.py` 里 `call_now` 的说明没提下船**（低，confirmed）：986483d 的 `longmove/live.py:10-12`（接口列表）、`:614-620`（docstring）仍写"the walker's stops"。改法：加上"和下船的 `leave_transport`（msg_52ca00475b5e）"。

</details>

<details>
<summary>Details</summary>

### 停下主力和 route 验证共用一把锁

```python
# longmove/live.py:593-602
def route_pace(self, member, tool):
    if member not in self.locks:
        return
    with self.locks[member]:
        self._pace(member, tool, None)      # 退避时在这里睡最多 pace_s，锁一直拿着

# longmove/live.py:644-651
def _send(self, member, tool, args, patient, on_busy, cancelled=None, unpaced=False):
    ...
    with self.locks[member]:                # call_now 也从这里进
        ...
        if unpaced:
            self.sent_t[member] = self.mono()
```

`POST /api/longmove/plan` 由 `ThreadingHTTPServer` 的线程处理（`longmove/http.py:294-298`），不拿 walker 的锁，移动中也不拒绝；`make_plan` 带 `req["char"] = 主力`，route 用主力验证每段步行。这时 tick 要停下主力，`call_now` 卡在锁上，整个 tick 也停着。副本（`%TEMP%\2\lows1-review\scratch_halt_lock.py`、`scratch_halt_lock4.py`，真实时钟，假游戏客户端）里量到：

```
主力 0.1 秒前刚发过一步，一个 route 验证在 route_pace 里等         -> call_now 等了 2.91 s
同样情况，4 个 route 验证同时排队（主工作树 route 的并行验证）      -> call_now 等了 11.91 s（3 次都是）
```

用 HEAD 的 route（验证一个接一个），停下最多晚一个 `pace_s`，正是 4642acc 刚去掉的那 3 秒；用主工作树的 route，Python 的锁不排队，`call_now` 可能排在所有 route 验证后面。要退避、移动进行中、有人调 POST /plan 三件事同时发生才出现，所以定为中而不是高。

改法里的循环：锁里读 `pace_wait`，为 0 就记 `sent_t` 返回，否则放开锁睡这么久再来。route 和 walker 仍是同一份间隔。`_direct_check` 在 HTTP 线程里经 `Live.call` 发的那次 `path_plan`（`longmove/engine.py:883`）也在锁里等间隔，这是 4642acc 就有的，不在这次改动里，`_send` 用同样的写法也能解决。

同一机制的另一个后果（Issue 2）：route 的等待是阻塞排队，walker 的 `_held` 只是每轮看一眼 `pace_wait`，route 每次在窗口到点的那一刻就把它占掉。被压住的是新步进，会清历史，不会误判卡住。README 的"退避中一次规划会多等几秒……规划后主力的第一个调用也从 route 的最后一次调用算起"没写移动中规划会让主力停下。

### 卡住判断的两种被压住

```python
# longmove/engine.py:2104-2117
new = w["sent"] is None or (d3(mp, w["sent"]) <= c["reach_yd"] and d3(carrot, w["sent"]) > 1.0)
again = (w["sent"] is not None and seen_t - w["sent_t"] >= c["resend_s"]
         and d3(mp, w["sent_pos"]) < 1.0 and d3(mp, w["sent"]) > c["reach_yd"])
if new or again:
    if self._held(self.main):
        if new:
            w["hist"] = []
        return
```

`new` 和 `again` 互斥：一个要主力在步进点 `reach_yd` 以内，另一个要在以外；`w["sent"] is None` 时 `again` 为假，卡住判断本身也要求 `w["sent"]` 不为空。被压住的重发保留历史以后，卡住判断（`stuck_s` 6 秒没走出 `stuck_yd`）和来回走判断（`w["prog"]`）都恢复了。不会误判，因为重发的前提是主力没离开发步时的位置 1 码；退避时重发最晚在上一步后约 3–4 秒发出，主力真能走的话，6 秒窗口满之前就已经走出 `stuck_yd`。

### route 放慢和主工作树的 route

主工作树 `route/` 有 9 个文件的未提交改动（614 行增、94 行删）。相关的部分：`Prober.__init__` 多了 `sessions_per_member=4`，`clients` / `lock` 换成 `_idle` / `_open` / `_cv`，每次调用借一个空闲会话，失败时交给 `collector.mcp.discard`（`PacedClient.close` 接得住）；`RouteService` 建默认 Prober 时传 `self.cfg["sessions_per_member"]`，验证用 `parallel(..., workers=cfg["parallel"])` 并行跑。我把那份 `route/` 拷到 `%TEMP%\2\lows1-mainroute`（主工作树没动）跑 longmove 测试：332 条过，`test_http.py:1129` 的 `prober.clients["Owentank"].close(timeout=0.5)` 报 `AttributeError: 'Prober' object has no attribute 'clients'`，这条测试前面的间隔、会话时刻、超时断言都过了。HEAD 的 route 配置里没有 `sessions_per_member`，所以按"有就传"写两份 route 都兼容。

### 读条：`root_end` 的判断和 `adopt_bar` 的范围

`held_freed` 只记最近一次结束的定身，副本里（`%TEMP%\2\lows1-review\decide\tests\test_scratch_review.py`，用 test_castbar 的场景）复现了 Issue 4：

```
开关开着，定身时 rooted/C4_heal 读 Heal（施法时刻 1016.0）
→ 定身结束，rooted_bar/casting（held_freed t0 = 1016.0）
→ 读条没完又被冰霜新星定住（t0 = 1017.4），rooted/casting
→ 第二次定身结束，rooted_bar/casting（held_freed t0 = 1017.4），然后关掉开关
→ walk move；dropped why=root_end held=root（root_bar 还是 1016.0 那个条）
```

`bar_busy` 不看开关，所以加上 `not bar_busy(c, "root")` 就能排除这种条。

`adoptable`（`decide/trees/healer.py:1168-1178`）的 `S.bar_busy(c, "root")` 也不看开关。开关开着时，它为真就意味着 `rooted_bar_on` 为真，`rooted_bar` 排在 `mobbed_heal` 前面先返回，`adopt_bar` 走不到；开关一直关着时 `ROOTED` 行不决策，没有 `root_bar`。所以这条排除只改变 P3。P6（撤退开始时的条被定身留着）没有 `root_bar`，照样被接手。

### 测试、变异和换行

我在副本里抽做的变异（`%TEMP%\2\lows1-review\scratch_mut.py`、`%TEMP%\2\lows1b-review\scratch_mut.py`）：被压住的重发照旧清历史、`route_pace` 什么都不做、拾取人的停下不走 `call_now`、`root_end` 不比施法时刻、`adoptable` 接手定身表的条、`kind` 恒为 `root`，以及 986483d 的两处下船各自加回 `_held` 或不走 `call_now`（4 个），10 个都被抓住。没抓住的是把旧的数字 `held_freed` 当作匹配：守护记忆只在进程里（`decide/runner.py:121`），部署重启后不会有旧值，等价。没有测试覆盖的是 Issue 1 的并发（现有测试都是单线程、假时钟）和 Issue 5 的下船失败重试。

换行按 blob 字节数过：`decide/README.md`（617 行）、`决策树/通用-决策流程.md`（321 行）改前改后都全是 CRLF；`decide/trees/tank.py`、`decide/trees/mage.py`、`heal-guard-app/README.md` 不在改动里，仍全是 CRLF；其余改动文件（包括 986483d 的 3 个）全是 LF。`git diff --shortstat` 带不带 `--ignore-cr-at-eol` 结果相同（16a0043：15 个文件 +565 −63；986483d：3 个文件 +104 −28）。`collector/README.md` 的新句子"照常每 `status_s` 秒读一次（默认 2 秒……）"和 `collector/runner.py:280-285` 一致；live 的 `collector/config.json` 把 `status_s` 设成 1，线上实际每轮一次。

</details>

## 补充：下船立刻发（lows-1b，986483d）

范围是 `git -C C:\Users\Administrator\Desktop\wow-lows1b diff 16a0043 986483d`：`longmove/engine.py` 的两处 `leave_transport` 去掉 `_held`、走 `call_now`（`_off_deck` 在 `:2550-2568`，对岸下船在 `:2708-2720`），README、docstring 和测试跟着改。改动只有这两处调用，longmove 里没有别的 `leave_transport`。

同一 tick 连发：对岸下船的循环每人每 tick 只发一次 `leave_transport`，进入 leave 阶段的那一 tick 之前也没有给他们的调用。`_off_deck` 发完下船紧接着 `_resend(n, land)`，`_resend` 先看 `_held(n)`，而 `call_now` 刚盖了 `sent_t`，所以退避中这次 `move_to` 被压住，不会连发；不退避时下船和回岸边的 `move_to` 在同一 tick 发出，和以前一样。附带看到一件 986483d 之前就有的事：退避中主力太早下船以后，回岸边的 `move_to` 一直没发（`_stay_on_land` 跳过主力，`_off_deck` 只在 3 秒后主力还显示在船上时连同新的下船再试一次，那次又被压住）。副本 `%TEMP%\2\lows1b-review\longmove\tests\test_scratch_deck.py` 里，主力下船后 12 秒内只收到这一次 `leave_transport`，同时下船的 Owenheal 3 秒后收到回岸边的 `move_to`；16a0043 上结果一样，不算这次改动的问题。

重发太密：船上的人 OK 之后还显示在船上，隔 `max(settle, resend_s + 1)` 再问一次，`settle = 2 + 2 × status_s`。退避且没人打架时记录的 `status_s` 是 3，间隔 8 秒；有人打架或不退避时 live 的 `status_s` 是 1，间隔 4 秒，都比 3 秒的间隔稀。失败后的重试没有间隔（Issue 5）：

```
副本 %TEMP%\2\lows1b-review\longmove\tests\test_scratch_leave.py：到对岸后 Owenblade 的 leave_transport 一直失败到第 12 秒
  986483d（call_now）     0, 1, 2, ..., 13 秒各一次，共 14 次
  16a0043（_held 压住）   0, 3, 6, 9, 12, 15 秒，共 6 次
```

不退避时：`_held` 恒为假，去掉它不改变什么；`call_now` 和 `call` 不退避时的差别见上面"停止类命令"；没有 `call_now` 的 deps 退回 `call`。行为不变。

测试：longmove 334 条全过。`test_a_ride_s_leave_goes_at_once_like_the_stops` 钉住对岸下船立刻发，`test_on_deck_too_early_under_the_backoff` 钉住太早下船立刻发，`test_held_boards_leaves_and_retries_on_rides` 的地铁一例改成不到 3 秒；`short_gaps(st=)` 只把 `call_now` 发的那次排除在"间隔太短"之外，它后面的普通调用离得太近照样算。4 个变异都被抓住。文档：README 和 engine.py 的说明都改了，`live.py` 没改（Issue 6）。

<details>
<summary>File map</summary>

- `longmove/engine.py`：`_walk` 被压住时只在 `new` 清历史；`_loot_end` 的停下走 `now=True`；模块、`_call`、`_held`、`_loot_end` 的说明。986483d：`_off_deck` 和对岸下船的 `leave_transport` 走 `now=True`，不再看 `_held`。
- `longmove/live.py`：`make_route(pace=)`、`PacedClient`、`Live.route_pace`，`plan` / `node_ids` 用它建 route；接口列表和 `call_now` 的说明。
- `longmove/tests/test_engine.py`：`World.status_s`、`SlowStatusWorld`、`deck_world(slow=)`，Backoff 里 4 条新测试。986483d：`backing_off(now=)`、`short_gaps(st=)`，1 条新测试，2 条改动。
- `longmove/tests/test_http.py`：Backoff 里 3 条新测试（`call_now` 的重发、route 验证放慢、`Live` 建 route）。
- `longmove/README.md`、`collector/README.md`：退避的说明；986483d 加下船立刻发。
- `decide/trees/shared.py`：`bar_drop_mark` 的 `root_end` 条件和 `held`，`held_end` 记 `{since, t0, kind}`，`learn_common` / `drop_cast_bar` 传 `held`。
- `decide/trees/healer.py`：`adoptable` 排除 `bar_busy(c, "root")`，注释。
- `decide/tests/test_castbar.py`：RootedBar 5 条、AdoptBar 3 条新测试，原 `root_end` 测试加查 `held`。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：昏迷结束 / 定身结束的文字和两条检查。
- `decide/README.md`（CRLF）、`决策树/通用-决策流程.md`（CRLF）、`决策树/Owenheal-治疗-决策树.md`、`决策树/Owenfrost-法师-决策树.md`：`held`、接手范围、`adopted`。

完整改动：`git diff 44402d1 16a0043`；`git -C C:\Users\Administrator\Desktop\wow-lows1b diff 16a0043 986483d`。

</details>

VERDICT: NEEDS_CHANGES
