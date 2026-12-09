# loot+ 宿主一侧：longmove 托管 Looter、`Live.call_once` 和锁外等间隔、采集器过载重试、控制台的拾取日志

审查范围是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-run diff 2ffe527 7ef54e5 -- longmove collector heal-guard-app`（14 个文件，+865 −74），行号按 7ef54e5。`lootplus/` 包本身的规则由另一位审查员看，这里只看 longmove 怎么调 `Looter` 和 `lootplus/http.py`。`Live` 加了 loot+ 用的 `call_once` / `Deferred` / `record()`，`_send` 的每次发送（包括丢了回答后的重发和回忙后的重发）都改成在角色锁外等间隔、进锁后再看一眼。longmove 服务进程托管一个 `Looter`：主循环先 walker 再 loot+，各自 try/except；方式 2（`longmove_delegate`）把 walker 的拾取步骤交给 loot+；`/api/loot*` 经 8772 转发。采集器对 quest_log / equipment / skills 的过载错误改成 60 秒内重试，控制台接入 `logs/lootplus.jsonl` 的关键行。

Watch for：`mode` 是 `off` 时，longmove 和 2ffe527 逐个调用、逐个事件相同。我用两个比对脚本在两份副本里各跑一遍，结果逐字节一致：`Live` 的 34 个单线程调用序列（退避开 / 关），walker 拾取的 7 个场景（含真 `Looter` 的 off / dryrun）。真线程压测里，同一角色的间隔一次都没有不足，`call_now` 最多等 0.016 秒。没有高 / 中问题。先看两条低项：方式 2 下服务退出时 loot+ 按 A 类结束，B 类停人不会发生（低，confirmed）；"回忙后的等待在锁外"和"进锁再看一眼"这两条新规则没有测试守着，变异 X1 / X2 都活下来了（低，confirmed）。

**Verdict**: APPROVED

## High-level view

`Live` 的改动修好了 lows-1 复审的第 1、2 条低项。`_enter` 先在锁外 `_pace_unlocked`，进锁后 `pace_wait > 0` 就放开锁再等，会话只在锁里用；丢了回答的重发和回忙后的重发都走这条路。单线程下，发送时刻、睡眠、会话数和 `sent_t` 都和 2ffe527 相同（退避开关两种）。多线程下，`call_now` 不再被锁里的等待挡住，两个等同一角色的线程也不会同时放行。`call_once` 做到了设计 2.2 的要求，它的各条规则都有测试守着（变异都被抓住）。锁外等待的两条新规则还没有测试。`_enter` 里有一处裸 `acquire`，`pace_wait` 抛异常时锁会留住。

托管照设计 2.2 做：`make_looter` 建不起来只记一行 error，`tick_both` 把两边的错误隔开。off 时 `Looter.tick` 只 stat 一次配置文件，`stop` 没有在跑的一轮就立刻返回，主循环时序和退出都不变。方式 2 的接受、拒绝、`loot_max_s + 5` 秒、暂停 / 停止 / abort / start 时让 loot+ 停，都照附录 A 做了。缺口都是低项：服务退出时，walker 自己的停止先把委托轮按 A 类结束，B 类停人落空；暂停分支只测了 fight；状态里的 `looted` 不算 loot+ 捡的；宿主对 loot+ 的返回值和 `lootplus.http` 的导入没有兜底。

退出顺序是 `stop_or_abort` → `looter.stop("exit", halt=True)` → `flush_danger` / `flush_notify`，和设计一样。live 时 B 类停人是串行的 `call_now`，丢了回答还会重发，最坏情况远长于设计写的"一次 5 秒"（低）。

`/api/loot*` 走 longmove 服务器原有的检查：只听 127.0.0.1，GET / POST 都先查 Host，POST 先读有上限的 body，再查 Origin 和 JSON 的 Content-Type。`lootplus/tests/test_http.py` 通过真服务器测了 415 / 403 / 503。longmove 原有接口只改了 404 的提示文字。

控制台只在 `line.daemon === 'lootplus'` 时进 `formatLoot`，原有日志行的显示不变（真实日志 30,464 行，0 行没有格式），lootplus 行的字段里也没有通用键。主工作树的 `logs` 里还没有 `lootplus.jsonl`，所以我另用 loot+ 测试写出的 404 行日志跑了一遍 check.js，0 行没有格式。设计 7.2 说"包满且删不了的用 `bags` 事件"，但 `LOOT_ONLY` 把 `skip` 行滤掉了，这个 `bags` 分支在控制台里走不到（低）。

采集器的改动只在 `learn_items` 里（quest_log / equipment / skills 三种读数），look / status / 包裹不受影响，三种读数默认 0、线上关着。两处模块说明没跟上（低）。

<details>
<summary>Issues (10)</summary>

1. **锁外等待的两条新规则没有测试守着**（低，confirmed）：`longmove/live.py:734-737` 回忙后的等待已经挪到锁外，`:696-699` 进锁后会再看一眼 `pace_wait`，但 longmove 352 条测试里没有一条测到这两点。把回忙后的等待放回锁里（X1）、或者去掉进锁后的再看一眼（X2），全套照样通过。改法：补两条测试。一条照 `test_a_lost_answer_s_resend_waits_for_its_pace_outside_the_lock`，让 `call_patient` 第一次回忙，在它等待时另一个线程发 `call_now`，断言立刻发出。另一条在第一次 `pace_wait` 时注入别的线程的 mark，断言这次调用在 mark 之后 `pace_s` 才发。两条的写法见 Details 里的 `scratch_busy.py` / `scratch_recheck.py`。
2. **`_enter` 的裸 `acquire` 在 `pace_wait` 抛异常时不放锁**（低，代码路径 confirmed，触发条件很窄）：`longmove/live.py:696-697`。`lock.acquire()` 之后的 `self.pace_wait(member)` 不在 try 里，2ffe527 的同一处是在 `with lock` 里。快照正好在这一刻重读、读到一份 `snapshot.is_stale` 接不住的记录（例如 `ts` 是超大整数，`float()` 抛 OverflowError）时，这个角色的锁永远不放。之后 walker 的调用、停下主力的 `call_now`、退出时的 `_halt_main` 都会卡死，loot+ 的调用一直是 `Deferred("lock")`。改法：`try: ok = unpaced or self.pace_wait(member) <= 0` / `except BaseException: lock.release(); raise`。
3. **方式 2 下服务退出时，B 类停人不会发生**（低，confirmed）：主循环的 `finally` 先 `stop_or_abort(walker)`（`longmove/__main__.py:247`），`_stop` 停下主力后进 `_end`，`_end` 调 `_lp_end(…, "longmove stop")`（`longmove/engine.py:1580-1581`），loot+ 按 A 类结束这一轮。轮到 `after_stop` 的 `looter.stop("exit", halt=True)`（`__main__.py:110`）时已经没有在跑的一轮，什么都不发。场景：`longmove_delegate` 开着，委托轮里 loot+ 派 Owenblade 去 25 码外的尸体，这时控制台退出。Owenblade 会一直走到尸体，没人看着。同样情况下 walker 自己的拾取会停下拾取人（`_loot_end(halt=True)`，`engine.py:1578-1579`）。设计 3.3 把"服务退出"列在 B 类，3.1 第 2 条把 walker 的停止列在 A 类，没说退出时哪条优先。改法：请 Supervisor 定。要按 B 类，就在 `_end` 里看 `self.closing`（`__main__.py:245` 在 `stop_or_abort` 之前设为 True），为真时调 `looter.stop("exit", halt=True)`；这时主力已经停了，不会推迟主力的 halt。要按 A 类，就在 README 写明"委托轮在退出时不停人"。
4. **退出时 B 类停人的最坏耗时比设计写的长**（低，confirmed）：`lootplus/runner.py:1647-1660` 对每个正在走的非主力串行调 `_halt`，`_halt`（`:373-385`）用的是 `Live.call_now`。`move_to` 在 `RETRY_TOOLS` 里，丢了回答会换会话重发一次。sidecar 卡住时，一个人最多 5 + 5 秒，3 个人加上 `view()` 的 1.5 秒，大约 31 秒后才轮到 `flush_danger`。控制台写 stop 文件后约 3 秒就杀进程（设计 2.2 引的 `heal-guard-app/main.js:440-442`），所以这段时间里学到的高等级怪记忆会丢。设计写的是"一次 call_now 最长可能等到 5 秒"，按单次发送算没错，但没算串行和重发。off 时不受影响。改法：退出时的停人只发一次、不重发（例如加一个不受间隔限制、不重发的发送），第一次传输错误后就跳过剩下的人；或者给整段停人一个约 2 秒的总时限。至少把真实的上限写进 README。
5. **方式 2 的几条宿主路径没有测试**（低，confirmed）：变异 X9（暂停分支只对 fight 让 loot+ 停，retreat / transport 不停）、X3（`_resumed` 去掉 `self.lp is None`，`engine.py:1239`）、X8（拒绝以后没有尸体时不写 `loot_scan`，`engine.py:1315`）都让全套通过。另外，`test_exit_order` 测的是 `shutdown()`（`__main__.py:98-103`），`main()` 不调它，而是自己写了 `stop_or_abort` + `after_stop`（`:247-248`），所以 `main()` 里的顺序没被测到。改法：`test_a_fight_while_it_waits…` 加 retreat 和 transport 两种；补一条委托中读数断了再恢复、断言暂停计时不提前关闭的用例；补一条拒绝而且没有尸体时 `loot_scan` 带 `lootplus_refused` 的用例；让 `main()` 的 `finally` 直接调 `shutdown()`（或者删掉 `shutdown`，让测试对着 `main()` 用的那两步）。
6. **一条断言拿自己和自己比**（低，confirmed）：`longmove/tests/test_lootplus_host.py:161` 是 `assertEqual(wd.sent("move_to", "Owenheal")[-1:], wd.sent("move_to", "Owenheal")[-1:])`，永远为真。看上下文，本意是"拾取人 Owenheal 没被停"。改法：在暂停前记下 `len(wd.sent("move_to", "Owenheal"))`，断言暂停后没有变多。
7. **宿主对 loot+ 的兜底不完整**（低，confirmed）：`make_looter` 把 `lootplus.runner` 的导入包在 try 里，但 `longmove/http.py:58` 在模块顶层 `from lootplus import http`。现在 `lootplus/http.py` 只导入 `time`，没问题；以后它一旦在顶层导入 runner，或者有语法错误，longmove 服务就起不来。`_loot_begin` 的 `r.get("accepted")`（`engine.py:1302`）和 `_lp_tick` 的 `done.get('how')`（`:1344`）都假定 loot+ 返回 dict，不是 dict 时 walker 的这一轮出错，这趟移动被 `stop_or_abort` 停下。这和注释里"loot+'s trouble never stops the move"不符。改法：把 http 的导入挪进 `make_server` 里或者包上 try（失败时 `/api/loot*` 回 503）；`r` / `done` 不是 dict 时按拒绝 / `error` 处理。
8. **控制台里"包满"的 `bags` 关键事件走不到**（低，confirmed）：`renderer.js:827-830` 给理由里有"包满"的 `skip` 行标 `key: 'bags'`，设计 7.2 也这么写，但 `main.js:508` 的 `LOOT_ONLY` 不含 `skip`，这些行根本不会送到页面。改法：在 `only` 里放行理由含"包满"的 `skip` 行（`rec.loot === 'skip' && /包满/.test(rec.why || '')`），在 check.js 补一条；或者删掉这个分支，并改掉设计里的那句话。
9. **委托时状态里的 `looted` 不算 loot+ 捡的**（低，confirmed）：`engine.py:799` 的 `looted` 只来自 walker 自己的 `_loot_one`（`:1427`）。方式 2 下这趟移动的状态和简报一直写 0 具，loot+ 捡到的东西只出现在 `loot_done` 事件的 `summary` 文本里。改法：从 `run_done` 的结果里带回 loot+ 捡的具数，累加进去；或者在 README 写明这一点。
10. **采集器两处模块说明没跟上**（低，confirmed）：`collector/runner.py:96-99`（模块说明）和 `:590-591`（`learn_items` 的说明）仍写"min(period, ITEMS_LOST_S) when there was no reply"，没提过载错误也走这条路。README 已经改了。改法：两处各补半句"或回了 BACKOFF_ERRORS 那种过载错误"。

</details>

<details>
<summary>Details</summary>

### 锁外等间隔：`_enter` 和三种重发

```python
# longmove/live.py:687-700
def _enter(self, member, tool, cancelled, unpaced):
    lock = self.locks[member]
    while True:
        if not unpaced:
            self._pace_unlocked(member, tool, cancelled)   # 锁外等；cancelled 时 GameError、不发
        lock.acquire()                                     # Issue 2：下一行抛异常时锁不放
        if unpaced or self.pace_wait(member) <= 0:         # 进锁后再看一眼（Issue 1：没有测试）
            self.sent_t[member] = self.mono()
            return lock
        lock.release()
```

单线程等价：`equiv.py` 用 `test_http.Backoff` 的假游戏和假时钟跑 17 个序列，退避开关各一遍。序列包括：普通调用、`call_now` 之后的调用、丢回答后重发、连丢两次、`fly` 丢了不重发、`call_now` 丢了重发、连续回忙 3 次和 4 次、回忙后又丢回答、`on_busy` 返回 False、等间隔时和回忙等待中请求停止、`route_pace`、未知角色、错误回答。2ffe527 和 7ef54e5 输出的发送时刻、睡眠、开会话数、`sent_t` 和结果逐字节相同。所以"不退避时零等待"和"`call_patient` 在 `cancelled` 时不发"都和以前一样。区别只在多线程：

```
scratch_busy.py（call_patient 第一次回忙，等待中另一个线程发 call_now）
  7ef54e5：不退避 / 退避中都是立刻发出；重发在 call_now 之后 1 / 3 秒
  2ffe527：两种都被挡住（等满回忙的 1 / 3 秒）
  X1（回忙后的等待放回锁里）：被挡住，但 longmove 352 条全过
scratch_recheck.py（第一次 pace_wait 之后注入别的线程的 mark）
  7ef54e5：这次调用在 mark 之后 3.0 秒发出，补睡 [3.0]
  X2（去掉进锁后的再看一眼）：和 mark 同一时刻发出，longmove 352 条全过
```

真线程压测 `stress.py` 用真实时钟，`backoff` 固定为开，同时跑 6 个线程：2 个 `call`（`path_plan`，25 % 丢回答）、1 个 `call_patient`（`move_to`，30 % 回忙）、1 个 `route_pace`、1 个 `call_once`、1 个隔 0.5–0.9 秒发一次的 `call_now`。`sent_t` 的每次写入都在锁里按顺序记下：

```
间隔 0.2 s，15 s：92 次 mark，受间隔限制的 mark 离前一次不足间隔的 0 次（最短 0.203 s）；call_now 23 次，最多等 0.016 s
间隔 0.05 s，10 s：174 次，0 次（最短 0.062 s）；call_now 15 次，最多等 0.016 s
```

0.016 秒是这台机器 `time.monotonic` 的精度。X1 / X2 在压测里也没出错：X2 的竞争窗口太窄，X1 那 10 秒里碰巧没有 `call_now` 落在回忙等待里。所以这两条规则要靠 Issue 1 那样的确定性测试来守。

lows-1 复审的两条都有测试了。第 1 条是 `test_a_lost_answer_s_resend_waits_for_its_pace_outside_the_lock`。第 2 条是 `test_a_waiting_call_looks_again_after_its_sleep`：先把假时钟拨快 1.5 秒再发停下，断言补睡 `[3.0, 1.5]`、发送在 54.5。变异 MH（睡一次就走）现在被 3 条测试抓住。变异 MW（重发的等待放回锁里）也被抓住，但方式是全套挂住、被 240 秒超时杀掉，而不是测试失败：gated sleep 的线程测试没有每条测试的总时限。

### mode off：和 2ffe527 逐事件相同

`walker_equiv.py` 用 `test_engine` 的 `World` 跑 7 个场景：普通拾取 3 具；拾取中有人被打又停手；travel hold；大撤退；拾取中请求停止；拾取中 abort；读数断两轮。2ffe527 用 `w.tick()`。7ef54e5 跑 4 种：没有 looter；真 `Looter` 且 `mode: off, longmove_delegate: true`；真 `Looter` 且 `mode: dryrun`（`World` 没有 `record()`，loot+ 连错 3 次变 off，顺带试了 loot+ 出错不影响 walker）；`delegating()` 返回 False 的假 looter。后三种走 `tick_both`。5 份输出（调用带时刻、事件、拾取）的哈希相同，都是 36,626 字节。`test_lootplus_host.Off` 比的是 7ef54e5 里有没有 looter，这个脚本补上了和 2ffe527 的比对。off 时 `make_looter` 只在 `logs/lootplus.jsonl` 写一行 `config`，`logs/longmove.jsonl` 不多任何一行。

### 方式 2：委托、等待、暂停和停止

```
walker.tick()（锁里）                                looter.tick()（同一把锁里，紧接着）
  calm → _loot_begin
    delegating()? ──否──→ 自己 look / 拾取（和 2ffe527 相同）
        │是
    start_run("longmove", loot_yd, enemy_yd, max_s=loot_max_s)
        ├─拒绝 / 抛异常 → 自己拾取，loot_scan 带 lootplus_refused
        └─接受 → wait ("loot", "loot+ 拾取中")          按 call_once 派人；结束时写 results[run]
  每 tick _lp_tick：run_done(run) 有结果，或满 loot_max_s + 5 → 继续（休息 / 停下 / 走）
  暂停 fight / retreat / transport → looter.stop("longmove pause: …")   A 类，walker 照旧 _halt_main
  _end（到达 / 停止，含退出）/ abort → looter.stop("longmove stop")    A 类（Issue 3）
```

`_resumed` 的条件加了 `self.lp is None`，读数断了再恢复时不提前关闭战斗暂停的计时，这一点没被测到（X3）。方式 2 下 loot+ 自己的超时是 `loot_max_s`（B 类，停人），比 walker 的 `loot_max_s + 5` 早 5 秒，正常情况下由 loot+ 自己结束。walker 被请求停止、出错时委托轮按 A 类结束、拾取人不停，这是设计 3.1 第 2 条写明的取舍；只有"服务退出"这一种和 3.3 的 B 类冲突（Issue 3）。

### 退出时间

`main()` 的 `finally`（`__main__.py:243-258`）在锁里依次做 `stop_or_abort` → `after_stop`（`looter.stop("exit", halt=True)`，在 try 里）→ `flush_danger` → `flush_notify`，然后 `srv.shutdown()`。`/api/loot/run` 的 `wait_s` 等待不占锁，处理线程是 daemon，`srv.server_close()` 不等它们。`flush_notify` 本身的上限（3 次 orca 调用 × `notify_timeout_s` + 5 秒）早就长于控制台的约 3 秒，所以 loot+ 停人（Issue 4）主要挤掉的是 `flush_danger`。

### 控制台

check.js 跑了两遍，跑完都删掉了 junction 和临时 `logs`。第一遍照要求让副本的 `heal-guard-app\node_modules` 和 `logs` 用 junction 指向主工作树：62,958 条通过，0 失败，真实日志 30,464 行，0 行没有格式。主工作树还没有 `lootplus.jsonl`，所以这一遍没跑到 lootplus 的真实日志。第二遍把 `gen_lootlog.py` 记下的 404 行 loot+ 日志放进副本自己的 `logs\lootplus.jsonl`。这些行是 `lootplus.tests.test_runner`、`test_http` 和 `longmove.tests.test_lootplus_host` 用真 `Looter` 写出的，共 18 种。结果 951 条通过，0 失败，0 行没有格式；这 404 行的顶层键里没有 `started` / `stopped` / `exit` / `interrupted` / `round_error` / `summary` / `event` / `action`。

### 测试和副本

7ef54e5 的副本（`git archive`，`data/coords-1.12.1/coords/out` 从主工作树只读拷贝）里五套测试全过：longmove 352、collector 280、lootplus 246、common 160、decide 1142。把 `route/` 换成主工作树未提交的那份以后，longmove 352、route 30 也全过。我做了 16 个变异：X4、X5、X6、X7、X10、X12、X13、MH、MW、MC 被抓住；X1、X2、X3、X8、X9 活下来，对应 Issue 1、5。X11（回忙等待前不先看 `cancelled`）也活下来，但它几乎等价（`_pause` 第一步就看 `cancelled`，只是多调一次 `on_busy`），而且是原有的逻辑，不算问题。脚本和输出在 `C:\Users\Administrator\AppData\Local\Temp\2\lphost\`：副本 `new`（7ef54e5）、`base`（2ffe527）、`newroute`（7ef54e5 加主工作树的 `route/`）、`mut`（变异用，已还原）；脚本 `equiv.py`、`walker_equiv.py`、`stress.py`、`scratch_busy.py`、`scratch_recheck.py`、`mut.py` / `mut2.py`、`gen_lootlog.py`；输出 `equiv-*.json`、`weq-*.json`、`mut-out.txt`、`check-*.txt`。

主工作树：审查前后 `git -C C:\Users\Administrator\Desktop\wow-formal-control status --short` 一样。`route/` 下有 9 个未提交的修改。另外还有未跟踪文件：`decide/skills/*.json.bak` 5 个（12-08 07:26）、根目录 `r1.json`–`r10.json`（12-05 06:58–07:04）。这些在我开始前就在（我 09:53 记下了它们的时间），不是这次审查写的。我没有写过主工作树，也没有调游戏、`events`、8771 / 8772。

</details>

<details>
<summary>File map</summary>

- `longmove/live.py`：`GameError(lost=)`、`Deferred`、`Live.record()`、`Live._enter`（替换 `_pace`）、`_send` 每次发送都锁外等间隔、回忙等待挪到锁外、`Live.call_once`；说明文字。
- `longmove/engine.py`：`Walker.looter` / `lp`；`_loot_begin` 的委托分支和 `lootplus_refused`；`_lp_delegating` / `_lp_tick` / `_lp_stop` / `_lp_end`；`start`、暂停分支、`_end`、`abort` 让 loot+ 停；`_resumed` 的条件。
- `longmove/__main__.py`：`make_looter`、`tick_both`、`shutdown` / `after_stop`；主循环和 `finally` 改用它们。
- `longmove/http.py`：转发 `/api/loot`、`/api/loot/run | hold | release`；404 提示。
- `longmove/README.md`：宿主 loot+、`call_once`、锁外等待的说明。
- `longmove/tests/test_http.py`：重发 / 再看一眼的线程测试，`call_once` 和 `record()` 的测试。
- `longmove/tests/test_lootplus_host.py`（新）：off 逐事件相同、委托接受 / 拒绝 / 超时 / 暂停 / 停止 / start、`tick_both`、退出顺序、`make_looter`。
- `collector/runner.py`、`collector/README.md`、`collector/tests/test_party_items.py`：过载错误 `min(周期, 60)` 秒后再试和它的测试。
- `heal-guard-app/main.js`：`LOOT_ONLY`、`EXTRA_LOGS` 的 lootplus 条目。
- `heal-guard-app/renderer/renderer.js`：`formatLoot`、`SRC_LABEL` / `KEY_LABEL` / `KEY_TIP` 的 loot。
- `heal-guard-app/renderer/styles.css`：`--r-lootplus`、`kb-loot` / `kc-loot`。
- `heal-guard-app/test/check.js`：每种 lootplus 行的用例、`tail` 的过滤、真实日志循环加 `lootplus.jsonl`。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-run diff 2ffe527 7ef54e5 -- longmove collector heal-guard-app`。

</details>

VERDICT: APPROVED
