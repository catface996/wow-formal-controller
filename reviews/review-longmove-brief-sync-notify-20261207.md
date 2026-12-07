# 长途移动的简报、同步等待和 Orca 结束通知

这次提交给 longmove 加了三项扩展：简报（`brief=1`，运行中的服务实测 177 字节，完整状态 7,087 字节），同步等待（`wait?until=end` 和 start 的 `wait_s`，只在整趟到达或停下时回答），结束通知（start 的 `notify`，移动结束时从单独的线程用 Orca CLI 发一条 reply 或 handoff）。原来 `_wait` 里的轮询抽成了 `wait_for`，GET 和 start 共用；简报是对完整状态的过滤；通知的正文在 tick 线程里拼好，发送线程只调 CLI，结果由下一次 tick 记日志。不带新字段时，回答只多了 `notify: null` 和一段说明文字。问题集中在通知"有界、不影响服务"这条承诺上。

**Watch for:**
- orca 调用的超时实际不封顶（很可能）：`orca.exe` 是启动器，它拉起的 `Orca.exe` 继承了 Python 的输出管道。超时后 `subprocess.run` 只杀启动器，然后无期限等管道关闭。本机用同样的进程结构复现：`timeout=1`，8.1 秒后才返回。
- 服务退不掉、端口不释放（很可能，接上一条）：发送线程是非守护线程，`flush_notify` 35 秒后放手，解释器还要等它；退出路径没有 `server_close()`，8772 一直被占着，控制台再开长途移动会失败。
- reply 抛异常时不回退 handoff，也不发 cc（已确认），测试把这个行为写成了预期。
- 测试没锁住要求（已确认，变异实验）：8 个变异里有 6 个让全部测试照样通过，包括"在 tick 里同步发送"和"wait_s 不算规划时间"。

**Verdict**: NEEDS_CHANGES（需要修改）

## High-level view

不带新字段时，`wait_for` 是原 `_wait` 循环原样搬出来的，检查顺序不变，start 传给 walker 的参数也不变；逐字比较只有三处加字段 / 改说明文字。start 的回答现在在锁外写出（旧代码在 `with lock:` 里写），慢客户端不再拖住 tick。

同步等待复用事件游标：`until=end` 只认 `end` / `stop`，不做 cursor_old，靠 phase 兜底；`wait_s` 从请求到达开始算，含规划时间；等待全程不拿锁。`since` 不给、`timeout <= 0`、规划超过 `wait_s` 这几种边界都处理对了。不一致的只有一处：拿旧 `since` 等 `until=end` 时，上一趟的 end 还在最近 60 条事件里就立刻回答，已经滚出去就等到这一趟结束。

通知的线程分工经得起检查：标题、正文、cc、这一趟的 t0 都在 tick 线程里算好，发送线程只碰 CLI 和收件箱；`events` / `seq` / `notified` 仍然只有持锁的代码写，收件箱里的结果带 t0，旧一趟的结果改不了新一趟的状态。没有找到竞态。缺口在失败处理：三次调用包在同一个 try 里。

"有界"被 Windows 的进程结构打破了。`notify_timeout_s` 只能杀掉启动器，杀不掉真正干活的 Electron 子进程，`subprocess.run` 会一直等它；非守护线程再把这个等待带进服务退出。

退出顺序是 stop → 通知 → 持锁 `flush_notify`（最多 35 秒）→ `srv.shutdown()`。这期间 HTTP 还在接 start，锁一放就能提交一趟不会再有 tick 的移动。35 秒和最坏的 3 × `notify_timeout_s`（可配到 60）对不上。控制台退出只给 1.5 + 3 秒就 `taskkill /T /F`，Orca 慢时退出时的通知会丢，日志里也没有 `notify_failed`。

命令行一侧：参数列表、`shell=False`、正文走 stdin、`to` / `reply_to` / `cc` 用 `fullmatch` 校验；同目录的 `orca.cmd` 本身拒绝 send / reply，`shutil.which` 按 PATHEXT 先取 `.exe`。没有找到能到达 shell 的路径。

109 个测试全部通过，新用例覆盖了简报、until=end、wait_s 的两种结局、校验和 `orca_notify` 的参数形状。但"不阻塞 tick""从请求到达计时""pending""cc 写 handle""t0 判断""退出时 flush"都没有能失败的用例，reply 异常那一条断言的是错误行为。

<details open>
<summary>Issues (11)</summary>

**必须修**

1. **orca 超时管不住 Orca.exe 子进程**（很可能）— `longmove/live.py:67` 用 `subprocess.run(capture_output=True, timeout=...)`；超时后 Python 杀掉 `orca.exe` 启动器，再在 `subprocess.py:558` 无期限 `communicate()`，等继承了管道的 `Orca.exe` 退出。修：`Popen` + `communicate(timeout)`，超时用 `taskkill /PID <pid> /T /F` 杀整棵树（或 KILL_ON_JOB_CLOSE 的 Job 对象），或者 stdout / stderr 写临时文件不用管道；补一个"假 exe 拉起长睡孙进程"的用例。
2. **非守护发送线程让退出卡住、8772 不释放**（很可能，依赖第 1 条）— `longmove/engine.py:874` `daemon=False`；`longmove/__main__.py:99` 只 `srv.shutdown()`，pid 文件已删、监听套接字还开着，控制台再开长途移动时连不上、新进程绑定失败。修：`daemon=True`（`flush_notify` 已经给了退出时的有限等待），退出时补 `srv.server_close()`。

**建议修**

3. **reply 抛异常时不回退 handoff，也不发 cc**（已确认）— `longmove/engine.py:861-873` 一个 try 包住三次调用；`longmove/tests/test_engine.py:1396-1405` 断言异常后只有一条 `notify_failed`，修好后这条测试会失败。修：每次调用各自 try，异常记成这一次的失败再走下一步；测试改成断言 reply 异常后 handoff 被调用。
4. **测试没锁住的要求**（已确认，变异实验）— 同步发送、`wait_s` 不含规划时间、去掉 pending、cc 写 handle 被忽略、去掉 t0 判断、退出时不 flush，6 个变异全套测试照样通过。修：补阻塞的假 notify（断言 tick 返回、phase 已是 arrived、state 是 pending）、慢 `make_plan` 下的 `wait_s` 总用时、cc `term_...`、两趟之间不 drain、`walker.stop()` + `flush_notify()` 各一个用例。

**小问题**

5. **退出时持锁 flush 期间仍接受 start**（很可能）— `longmove/__main__.py:96-99` 持锁等通知时 HTTP 还开着，POST start 规划完卡在 `longmove/http.py:277` 的锁上，锁一放就提交一趟没有 tick、也不会通知的移动。修：在锁里先置 closing 标志让 `start` 拒绝，或先 `srv.shutdown()` 再 stop + flush；flush 不必持锁。
6. **flush 预算与 notify_timeout_s 不对应**（已确认）— `longmove/engine.py:896` 固定 35 秒，一次通知最多 3 次调用，`notify_timeout_s` 可配到 60（`longmove/config.py:75`）；`longmove/__main__.py:98` 注释写的"notify_timeout_s a message"也不对。修：`flush_notify(3 * cfg["notify_timeout_s"] + 5)`，改注释。
7. **控制台退出只给约 4.5 秒就强杀**（已确认）— `heal-guard-app/main.js:437-441`：POST stop 后等 1.5 秒、写停止文件、再等 3 秒、`taskkill /T /F`，连 orca 子进程一起杀；Orca 慢时退出时的通知丢失且没有日志。修：before-quit 里 `notify.state` 是 `pending` 时多等（上限 3 × `notify_timeout_s`），README 写明强制结束时不发。
8. **until=end 用旧 since 时结果取决于缓冲区**（已确认）— `longmove/http.py:67-69`：上一趟的 end / stop 还在最近 60 条里就立刻拿它回答（配新一趟的状态），滚出去了就等到新一趟结束。修：`until=end` 时忽略 since 之后最后一个 `start` 事件之前的 end / stop（或回 `cursor_old`），或在 README 写明 since 用 start 回答的 seq。
9. **通知正文里的状态地址用配置端口**（已确认）— `longmove/engine.py:839` 读 `cfg["port"]`，`longmove/__main__.py` 的 `--port` 不写回 cfg。修：`__main__` 里把实际端口写进 cfg。
10. **不带新字段时回答不是逐字不变**（已确认）— 完整状态多了 `"notify": null`（`longmove/engine.py:412`），start 事件 / 日志行多了 `"notify": null`（`:591`），start 回答的 `wait` 说明加了半句（`:598-601`）；控制台页面和 app 不读这些。若要求严格逐字不变：没有 notify 时不放这个键，说明文字只在用了新字段时加。
11. **README 和注释与代码不符**（已确认）— `longmove/README.md:41` 的"每次最多 notify_timeout_s 秒""回复失败就发 handoff""包括长途移动程序退出"分别被第 1、3、7 条推翻；`:36` 没写 start 失败时回答就是失败本身、没有 `started` / `woke`（`longmove/http.py:282`）。修：随上面的修复改文字。

</details>

<details>
<summary>Details</summary>

## 通知的流程和失败回退

```
_end(phase) ─► _notify（tick 线程，持锁）：拼好 subject / body / cc，notified = pending
                 └─► 发送线程（daemon=False）：reply? ──失败──► handoff ──► cc?
                        结果 (t0, [...]) 放进 notify_inbox
下一次 tick ─► _drain_notify：记 notify / notify_failed；t0 仍是这一趟才改 notified
```

`_notify` 在 `engine.py:861-873` 里用一个 try 包住了三次调用：

```python
try:
    if spec.get("reply_to"):
        out.append(dict(self.deps.notify(..., reply_to=spec["reply_to"]) or {}, how="reply", ...))
    if not out or not out[-1].get("ok"):
        out.append(dict(self.deps.notify(spec["to"], subject, body) or {}, how="handoff", ...))
    if cc:
        out.append(...)
except Exception as e:
    out.append({"ok": False, "how": "error", ...})
```

reply 抛异常时直接跳到 except，handoff 和 cc 都不发；handoff 抛异常时 cc 也不发。需求和 README:41 写的都是"reply 失败就发 handoff"。生产中 `orca_notify` 已经接住 `TimeoutExpired` 和 `OSError` 并转成 `{ok: False}`，剩下的是 `ValueError` 一类（参数里有 NUL、正文 UTF-8 编码失败），所以触发面窄（已确认）。更要紧的是 `test_engine.py:1396-1405`：第一次回答预设为 `RuntimeError`，第二次预设为超时失败，最后断言只有一条 `notify_failed`。第二个预设回答从来没被用到，这条测试锁住的是"异常后不回退"；在临时副本上把每次调用各自包 try（即修复），这条测试就失败。

正文里查状态的地址用的是 `cfg["port"]`（`engine.py:839`），`__main__` 的 `--port` 不写回 cfg（已确认）。控制台启动时不带 `--port`，现在两者一致；手动换端口启动时地址就错了。

## orca.exe 启动器让超时和退出都不封顶

```
发送线程 ─► subprocess.run([orca.exe, ...], capture_output=True, timeout=10)
              └─ orca.exe（启动器：CreateProcessW，等子进程，回传退出码，没有 Job 对象）
                   └─ Orca.exe（ELECTRON_RUN_AS_NODE，跑 CLI 的 JS，继承同一对 stdout / stderr 管道）
超时：run() 杀 orca.exe ─► subprocess.py:558 communicate() 不带超时 ─► 等 Orca.exe 退出才返回
```

依据有三条。启动器里没有 `CreatePipe` / `PeekNamedPipe`，只有 `GetStdHandle`、`WaitForSingleObject`、`GetExitCodeProcess`，字符串里有 "Unable to locate Orca.exe next to"。帮助文字不在启动器里，却出现在 Python 的管道里（`capture_output` 收到 1,041 字节），说明是子进程直接写进了继承来的管道。Python 3.12 的 `subprocess.run` 在 Windows 上超时后先 `kill()` 再无期限 `communicate()`（`subprocess.py:551-558`）；本机用"子进程拉起拿着管道睡 8 秒的孙进程"复现，`timeout=1`，8.1 秒后才抛 `TimeoutExpired`。所以 `notify_timeout_s` 只在 Orca CLI 正常时成立；CLI 卡住时（超时本来就是为这种情况设的），发送线程等多久取决于 `Orca.exe`（很可能）。

移动本身不受影响，`notify` 一直停在 `pending`。退出时才出事：`flush_notify` 35 秒后放手，`main()` 删掉 pid 文件、返回，解释器退出前还要等这个非守护线程（`engine.py:874`）。`__main__.py:99` 只调 `srv.shutdown()`，没有 `server_close()`，监听套接字在进程退出前一直开着。控制台下次打开长途移动时，`httpOk` 拿不到回答，新进程绑定 8772 失败退出（很可能）。

## 退出路径：持锁 flush、35 秒预算和控制台强杀

```
控制台退出（main.js:437-441）
  POST stop ──► 回 stopping，app 等 1.5 s ──► 下一次 tick：_stop → halt → _end → _notify
  写 longmove.stop ──► 主循环 break → finally：stop（已停，无事）→ flush_notify（持锁，最多 35 s）→ srv.shutdown()
  最多再等 3 s ──► taskkill /PID <longmove> /T /F（orca.exe / Orca.exe 一起杀）
```

`__main__.py:96-99` 在锁里等发送线程，HTTP 服务这时还在接请求。一个 POST start 能通过 `check_start`（phase 已是 stopped），在锁外规划完，卡在 `http.py:277` 的锁上；锁一放就提交新移动，回答 ok，随后进程退出，这趟没有 tick，也不会有通知（很可能）。旧代码也有这个窗口，但只有 `stop()` 那一下；现在有通知在发时，窗口拉长到通知发完。

`flush_notify` 的默认 35 秒（`engine.py:896`）是按 3 × 10 秒定的，`notify_timeout_s` 却可以配到 60（`config.py:75`），超过约 11 秒时退出等不完，结果不进日志（已确认）。

控制台退出时留给通知的是 1.5 + 3 秒，不是 longmove 自己的 35 秒（已确认）。本机 `orca.exe ... --help` 0.2 秒返回，Orca 正常时 reply + handoff + cc 多半来得及；Orca 慢时 `taskkill /T` 连 orca 子进程一起杀，消息丢失，`notify_failed` 也来不及记，而 README:41 写的是"包括长途移动程序退出"。

## until=end 和旧 since

`until=end` 不做 cursor_old（`http.py:67`），结果依赖事件缓冲区（已确认）。调用方拿上一趟的 `since` 去等时，上一趟的 `end` / `stop` 还在最近 `events_kept`（60）条里，就立刻拿它回答，状态却是新一趟的（`phase: moving`、`done: false`）；已经滚出去的话，又会一直等到新一趟结束。用正常的 since（start 回答或上一次回答的 seq）时，"一趟结束、马上开新一趟"混在一个回答里的情况碰不到：新的 start 要等 `check_start` 看到停下再规划几秒，比 0.5 秒的轮询长。

start 失败时（已在移动、规划失败、`check_start` 拒绝），带 `wait_s` 的回答就是失败本身，没有 `started` / `woke`（`http.py:282`）；README:36 只写了"出发的回答放在 started 里"。

## 测试覆盖

在临时副本（`git archive a186e29`，不碰仓库）上做了 8 个变异，每个都跑全套测试。副本里有一个与数据文件路径有关的基线错误（`test_the_tram_link_is_planned_with_the_triggers_coordinates`），下面只看新增的失败。能测出来的只有两个："until=end 也返回 cursor_old" 让 `test_wait_until_end_sleeps_through_segments_and_fights` 失败；"reply 异常后回退 handoff"（也就是修复）让 `test_a_failed_reply_falls_back_...` 失败。

Not tested（变异后全套测试照样通过）：把发送改成在 tick 里同步调用，即"tick 从不等它"（可用一个阻塞在 Event 上的假 notify，断言 tick 返回、phase 已是 arrived、state 是 pending）；`wait_s` 改成出发后才开始计时，即"含规划的秒数"（FakeWalker.make_plan 睡 1 秒、`wait_s` 2，断言总用时约 2 秒）；去掉 `pending` 状态；cc 写 `term_...` 时仍发给 `orca_cc`；去掉 `t0 == self.t0` 判断，让旧一趟的结果覆盖新一趟的 notify；`__main__` 退出时不调 `flush_notify`（可用 `walker.stop()` + `flush_notify()` 走退出路径）。

另外没测：`orca_notify` 超时后是否真的在 `notify_timeout_s` 附近返回，用一个拉起长睡孙进程的假 exe 就能测出第 1 条的挂起。`test_http.py:157`、`:192` 用真实时间断言 `1.0 < took < 4.0` 这类区间，机器很忙时可能偶发失败。

## README 和注释

`README.md:41` 有三处和代码不符："每次最多 `notify_timeout_s`（10）秒"在 CLI 卡住时不成立；"没给或回复失败就给 to 发 handoff"在 reply 抛异常时不成立；"包括长途移动程序退出"只对正常退出成立，控制台退出只给约 4.5 秒，`taskkill` 强制结束时不发。`README.md:36` 缺了 start 失败时的回答形状。`__main__.py:98` 的注释把上限写成了"每条消息 notify_timeout_s"，实际一次通知最多 3 次调用。简报字段、start 简报、wait 简报去掉列表、notify 的标题 / 正文 / 状态、400 校验的描述和代码一致。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`brief_of` / `brief_event` / `brief_start`；`wakes(e, until)` 和 `END_EVENTS`；`notified` / `notify_inbox` / `notify_threads`；`start(notify=)`；`_end` 调 `_notify`；`_notify_text` / `_notify` / `_drain_notify` / `flush_notify`；状态的 `notify`。
- `longmove/http.py`：`wait_for` 从 `_wait` 抽出，加 `until`；`flag`、`notify_of`、`HANDLE` / `MSG_ID`；GET 的 `brief`；start 的 `brief` / `wait_s` / `notify` 校验；start 回答改到锁外写。
- `longmove/live.py`：`orca_exe`、`orca_notify`、`Live.notify`。
- `longmove/config.py`：`notify_timeout_s`（2–60），`orca_exe` / `orca_from` / `orca_cc`。
- `longmove/__main__.py`：退出时 `flush_notify()`。
- `longmove/README.md`：请求表、"简报、同步和通知"一节、配置表、日志事件。
- `longmove/tests/test_engine.py`：until=end、简报、start 简报、`Notify` 四个用例。
- `longmove/tests/test_http.py`：GET 简报、until=end、wait_s 两种结局、兼容性、校验、`orca_notify` 参数。

全部改动：`git show a186e29`。审查方式：只读；`python -m unittest discover -s longmove/tests -t .`（109 个，通过）；变异实验在 `%TEMP%` 下的副本上做；看了 `orca.exe orchestration send/reply --help` 和启动器的导入字符串；对运行中的服务只发了两次 GET。没有调用 POST，没有改代码，没有提交，没有碰 route/ 和 r1..r10.json。

</details>
