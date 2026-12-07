# longmove 通知 outbox 修复复审（6769505）

审查对象：`lm-outbox2` 分支的 6769505（worktree `C:\Users\Administrator\Desktop\wow-lm-dev5`，父提交 27f61a1，再往上是 638b679；线上仍是 337409f）。对照 `reviews/review-longmove-notify-outbox-20261207.md` 里 638b679 的 16 条和 27f61a1 的 6 条逐条核对，并找修法本身带来的新问题。

6769505 按上次的审查改了 outbox：过期改成按最后一次心跳或结束时间算；发送结果分成 error / timeout / gone 三种，每封通知带编号 `notice #<nid>`；坏记录不再让服务起不来；outbox 命令和服务用锁文件错开，服务在接受请求之前 recover；卡住通知可以转发和重试；控制台每条退出路径都起 outbox 命令；另外新增了直接跑 `main()` 的 `Service` 测试。157 个测试全部通过，上次的探针 P1–P6 现在都给出预期结果，P7 的竞争被锁挡住了。22 条里 13 条修好（其中 3 条的修法带来了小问题），8 条部分修好，第 10 条按约定没做（我同意），没有哪条完全没修。新问题集中在卡住通知的重试时机、超时上限的漏口、残留的锁文件和坏记录的处理上。

**Watch for:**
- 卡住通知的重试在 60 秒后照发，不看这一趟是否已经恢复或到达（已确认：N5）。执行者可能在 `arrived` 之后收到“这一趟还没结束……需要时 POST /api/longmove/stop”。
- 超时上限只管住了最常见的路径，即只有 handoff、没有其他失败的情况（已确认：N3、N4、N6）。带 `reply_to` 时最多 4 封；超时和 cc 出错同时出现时 6 封都不带“[重发]”；两次超时后放弃的记录，每次服务启动或 outbox 命令都再发一封。README 里“不发第三封”的说法不成立。
- 锁文件只看 pid 是否还活着（已确认机制：N7）。outbox 命令在 Windows 关机时被杀会留下锁文件；pid 被别的进程复用以后，每次服务启动都要等满 45 秒（端口已绑定但不回答），之后的 outbox 命令一律跳过。
- 测试：35 个可测的变异里 16 个让全部测试照样通过（已确认）。锁等待的用例是空的：把等待去掉照样通过。卡住通知的 4 项改动都没有用例覆盖。
- 上线时要重启一次控制台（已确认）：main.js 的改动只有重启后才生效，线上控制台（337409f）里没有 `longmoveOutbox`。只换服务的话，“控制台退出时补发”这条路不存在，要等下次服务启动。

**Verdict**: APPROVED（可以上线。剩下的都是小问题和测试缺口，没有会丢通知的主路径问题；建议先修第 1、2 条）

## High-level view

上次两条“必须修”都落实了。过期改成按最后的生命迹象算以后，长途一趟的失败重发（P1）、发送中途的过期检查（P1b）、长途中崩溃后的通知（P2）都正常。只有 handoff 的路径上，超时最多发两封；退出码 0 不再重发；对象不存在时只转发或放弃。

重复封数的上限还有三个漏口。带 `reply_to` 时，reply 超时会在同一次发送里接着发 handoff；超时和别的失败（例如 cc 出错）同时出现时，不算“只有超时”，所以不封顶；两次超时后放弃的记录，每次服务启动或 outbox 命令都再给一次。线上 33 次带 notify 的出发都没用 `reply_to` 和 `cc`，眼下影响很小。每封都带 `notice #nid`，重复的至少认得出来。

服务和 outbox 命令之间的竞争由锁文件解决，服务在接受任何请求之前 recover。锁只按 pid 是否活着判断：残留的锁在 pid 被复用后会一直有效。正常情况下这段等待也有副作用：outbox 命令还在发的时候（退出控制台后最多约 35 秒）再打开控制台，服务要等它发完才开始回答，控制台等 6 秒没回应就报“没起来”。

坏记录不再让服务起不来，但并没有像 README 说的那样“放到一边”：日志里只留 160 个字符，下一次保存时它就从文件里消失了，而且每条记两次。读文件时遇到“文件不存在”以外的 OSError，会当成空 outbox，下一次保存覆盖原来的记录（触发条件少见）。

卡住通知现在可以转发、失败时重试一次，结果由 tick 记日志；重新规划路线时阈值放宽到 360 秒。重试之前不检查这一趟是否还卡着（N5），超时也会重试，可能多出一封没有标记的。abort 现在会叫停主力和拾取者，但绕过了 `_stop` 里“坐船、飞行中不发 move_to”的判断。

测试方面，`Service` 类补上了服务启动顺序、看门线程、abort、退出顺序和锁的用例，上次没被发现的 11 个变异里，现在 6 个会让测试失败。仍有 16 个变异不会被发现，集中在锁等待、卡住通知和几处出错时的兜底上。

第 10 条（控制台杀服务之前先等发送完）没做，我同意。pending 在起发送线程之前就已落盘（`engine.py:1144-1152`），服务被杀时盘上留着 pending，紧接着起的 outbox 命令用同一个 `notice #` 加“[补发]”再发一次。最坏的结果是一封认得出来的重复，不会丢。如果再等最多 35 秒，每次退出控制台都会变慢。这个结论的前提是 outbox 命令真的会跑：遇到第 4 条的残留锁时它会跳过，通知要等下次服务启动，而且受 2 小时的限制。

<details open>
<summary>Issues (10)</summary>

**建议修**

1. **测试没锁住新接线和卡住通知**（建议修，已确认：35 个可测变异里 16 个未被发现）— 锁等待的用例 `test_engine.py:2260-2266` 是空的：`run_main` 的 3 轮 tick（`tick_s` 0.5，`:2226`）本身就超过 0.9 秒，所以把 `__main__.py:139` 的等待删掉，或者缩到 0.01 秒，测试都照样通过。另外没被发现的有：`check_stall` 的转发、重试、360 秒和 `busy`（`engine.py:1403`、`:1425-1432`、`:1742`）；tick 对 outbox 异常的兜底（`engine.py:714-725`）；outbox 命令在服务运行时也发（`__main__.py:101-103`）；retry 跳过 armed（`engine.py:1260`）；recover 给 failed 记录只多一次（`engine.py:1310`，用例 `:2091` 用的是 `tries=6`，本来就只剩一次）；serve 里 recover 抛异常时服务照常起来（`__main__.py:141-147`）；`to == orca_cc`（`engine.py:1197`）；`terminal_handle_stale` 归为 gone（`live.py:155`）；查询返回的 handle 不一致（`live.py:120`）；3 秒查询时限（`live.py:343`）。修法：锁用例改成用 `LOCK_WAIT_S` 2 秒、`ticks_then_stop=1`，并断言 `recover` 发生在锁被释放之后；为上面每一项补一条行为用例。
2. **卡住通知的重试不看这一趟是否已经恢复或结束**（建议修，已确认：N5）— `engine.py:1425-1433`。第一次发送失败后睡 `notify_retry_s`（60 秒）再发，期间 tick 可能已经恢复、这一趟已经到达，执行者先收到 `arrived`，再收到“这一趟还没结束，也没有停下……需要时 POST stop”，而那时它可能已经开始了下一趟。超时也会重试，多出一封没有标记的。修：重试前检查 `self.t0 == t0 and self.phase == "moving" and self.tick_t` 没变（仍然卡着），否则不发；超时不重试。

**小问题**

3. **超时上限有漏口**（小问题，已确认：N3、N4、N6）— `engine.py:1189-1193`：reply 超时后在同一次发送里接着发 handoff，再加一次重试就是 4 封。`engine.py:1229-1234`：只有“全部失败都是超时”才封顶，handoff 超时加 cc 出错的组合会发满 6 封，而且都不带“[重发]”。`engine.py:1308-1311`：两次超时后放弃的记录，每次服务启动或 outbox 命令都再发一封（3 次重启后共 5 封）。修：reply 超时当作“不知道”，这次不再接着发 handoff；超时按目标（主目标和 cc 分开）计数，主目标第二次超时就放弃，不管别的失败；recover 跳过 `timeouts >= 2` 的 gave_up 记录，或者 README 照实际写。
4. **残留锁文件的 pid 被复用时，服务每次启动等 45 秒，outbox 命令什么都不做**（小问题，已确认机制：N7）— `__main__.py:36`、`:139`，`collector/runner.py` 的 `running_pid` 只看 pid 是否活着。outbox 命令在退出控制台之后才跑，用户紧接着关机时它会被杀，锁文件留下；开机后这个 pid 可能已经属于别的进程。等待期间端口已绑定但不回答，`ensureLongmove` 6 秒后放弃（`main.js:666-671`），点“长途移动”会报“等了 6 秒没有回应”。修：锁文件里本来就有 utc 时间，比 `LOCK_WAIT_S` + 15 秒还旧的锁按残留处理（`take_lock` 和服务启动时的等待都这样判断），服务把残留锁删掉；等待时记一条 `outbox_lock_wait` 事件。
5. **坏记录没有真正留底，并且每条记两次**（小问题，已确认：N1、N2）— `engine.py:226` 和 `:249-252`：构造时读一遍、reload 再读一遍，每条坏记录在 `outbox_bad` 里出现两次。`engine.py:273`：只保留 160 个字符的 repr。`engine.py:1321-1322`：没有改动时不保存，所以文件里只有坏记录时它们一直留在文件里，每次启动都记，`longmoveOutbox`（`main.js:690`）看到文件非空，每次退出控制台都起一个 outbox 命令；一旦有新的一趟出发并保存，坏记录就从文件里消失，只剩那行被截断的日志。修：把坏记录完整追加到 `notify_outbox.bad.json`，然后立即保存一份不含坏记录的文件；`reload_outbox` 开头清空 `outbox_bad`。README:43 的“放到一边”照实际改。
6. **读文件遇到“文件不存在”以外的错误时当成空，下一次保存覆盖原记录**（小问题，已确认机制：N8；触发少见）— `live.py:313-316` 只把 FileNotFoundError 当作没有文件，其他 OSError 往外抛；`engine.py:258-262` 接住以后当成空 outbox，文件既不改名也不保留。另外，`live.py:324-328` 把读不懂的文件改名失败时，错误信息仍然写“kept as …”，文件留在原处，下一次保存同样会覆盖。修：遇到 OSError 时先重试几次（间隔 0.2 秒），仍然失败就记下“这次加载失败”，在下一次成功读到文件之前，`_outbox_save` 先把盘上的记录按 id 合并进来再写。
7. **abort 绕过 `_stop` 的坐车 / 飞行判断**（小问题，已确认）— `engine.py:1374` 无条件调用 `_halt_main()`，而 `_stop` 在飞行中、船上、坐车时不发 move_to（`engine.py:1036-1038`）。abort 只在 stop 本身抛异常时才走到，所以很少见。修：把这个判断抽成一个函数，`_stop` 和 abort 都用它。
8. **outbox 命令提前退出和启动出错时仍然没有记录**（小问题，已确认）— `__main__.py:101-106` 两种提前退出（服务在运行、另一个命令持有锁）只写 stderr，而 main.js 用 `stdio: 'ignore'` 启动它（`main.js:693`）；import、读配置、构造 Live 时出的错也一样看不到。修：两种提前退出都记一条 `outbox_command`（带 `skipped`）；main.js 把 stderr 接到 `logs/longmove-app.err`。
9. **出发前的终端查询仍是串行，每个 handle 最多 3 + 5 秒**（小问题，已确认）— `live.py:343` 把时限降到了 3 秒，但 `bounded_run` 杀掉进程后还会再等最多 5 秒（`live.py:89`），`http.py:285` 对 `to` 和 `cc` 逐个查，最坏约 16 秒。修：两个 handle 用线程并行查；查询这条路径上杀进程后的等待改成 1 秒。
10. **README 出入**（小问题，已确认）— `README.md:41` 仍然写着“控制台退出时只给它几秒就强制结束，那时通知可能发不出去，日志里也不会有记录”；`:50` 兜底理由里还有“控制台退出时被强制结束”；`:45` 的“下次服务启动时再补发一次（只一次）”实际是每次启动一次，“不发第三封”见第 3 条；`:43` 的“放到一边”见第 5 条；`:170` 的事件列表里还有 `notify_stall`（现在记成 `notify`，how 是 `stall`），却缺 `outbox_bad` / `outbox_save_failed` / `outbox_command` / `outbox_error`。修：照实际行为改。

</details>

<details open>
<summary>逐条核对（638b679 的 16 条、27f61a1 的 6 条）</summary>

**638b679**

1. 过期按出发时间算 — **修好**。`_age`（`engine.py:1247-1250`）：armed 看 `last_t`，其余看 `ended`；`_outbox_retry` 跳过 sending 和 armed（`:1260`）；recover 把崩溃通知的 `ended` 设成当前时间（`:1306`）。P1：4 次发送，最后一次成功，outbox 清空；P1b：只有 `notify`，没有 `notify_dropped`；P2：崩溃通知照发。用例 `test_age_counts_from_the_last_sign_of_life…`，变异“age 改回 created”会被发现；“retry 连 armed 一起删”不会（第 1 条）。最后一次心跳超过 2 小时的崩溃通知仍然会被丢，README:43 写明了。
2. 重发不分失败种类 — **部分修好**。退出码 0 算送到（`live.py:151`）；timeout / gone / error 分类（`live.py:145-156`）；只有超时时最多两封，第二封带“[重发]”（`engine.py:1232-1239`，P5）；gone 只转发或放弃；每封带 `notice #nid`（`engine.py:1165-1169`）。漏口见第 3 条（N3、N4、N6）。
3. 坏记录让服务起不来 — **部分修好，修法带来新问题**。加载时校验（`engine.py:254-274`），recover 逐条 try（`:1317-1320`），serve 里 recover 包了 try（`__main__.py:141-147`），tick 里 outbox 出错不再停下移动（`engine.py:714-725`）。P4：recover 和 tick 都不抛异常。坏记录并没有被留下，而且每条记两次，见第 5 条。
4. 控制台在服务崩溃后退出时不起 outbox 命令 — **修好**。`main.js:434`（没有子进程时也调用）、`:444`（不管服务是否在运行都调用）。main.js 没有测试。
5. outbox 命令和服务同时跑 — **修好，修法带来新问题**。锁文件（`__main__.py:28-54`、`:104-120`），服务启动时等锁、reload、在 serve 之前 recover（`:136-148`），每个进程用自己的 tmp 文件（`live.py:334`）。残留锁见第 4 条；锁等待的用例是空的，见第 1 条。
6. 测试没锁住接线 — **部分修好**。`Service` 类（`test_engine.py:2157-2266`）直接跑 `main()`。上次没被发现的 11 个变异，现在 6 个会被发现：服务启动不 recover、看门线程不启动、outbox 命令不 flush、tick 出错改回 `walker.stop`、recover 跳过 gave_up、重发不看 sending。仍然不会被发现：outbox 命令在服务运行时也发、recover 的次数、retry 连 armed 一起删、心跳每轮都写（“补发前缀叠加”这一项随着设计改变已不适用）。整体情况见第 1 条。
7. 卡住通知在重新规划时误报 — **修好**（没有用例）。tick 里唯一一处 `make_plan` 调用（`engine.py:1744`）前后设置 `busy`（`:1742-1746`），这期间阈值放宽为 3 倍（`:1403`）。
8. 卡住通知只发一次、由另一个线程记日志 — **修好，修法带来新问题**。现在可以转发、重试一次，结果经 `notify_inbox` 由 tick 记日志（`engine.py:1423-1433`、`:1348`）。重试不看这一趟的状态，见第 2 条。
9. 写盘失败、读不懂的文件都不出声 — **部分修好**。`outbox_error` 进状态，`outbox_save_failed` 只记一次（`engine.py:1093-1102`、`:1336-1338`）；写盘带 fsync（`live.py:338`）；读不懂的文件改名保留（`live.py:322-328`）。读文件遇到其他 OSError 时仍然当成空，见第 6 条。
10. 控制台杀服务前等发送 — **按约定没做，同意**。理由见 High-level view 的最后一段。
11. “补发”标记不够用 — **修好**。“[补发]”/“[重发]”加在标题和正文第一行，正文第二行是 `notice #nid`，重发时注明“第 N 次发送，同一个 # 号只算一次”（`engine.py:1165-1169`）。卡住通知不带编号（它最多重复一次，见第 2 条）。
12. gave_up 每次重启重新给 6 次 — **修好**。recover 把 failed / gave_up 的 `tries` 设成 `notify_tries - 1`（`engine.py:1309-1310`）；P6：重启后发 1 次，然后仍是 `('gave_up', 6)`。README:45 写的“只一次”不对，实际是每次启动一次，见第 10 条。
13. 不带 notify 时也写文件 — **修好**。只在有改动时保存（`engine.py:1321-1322`）；P3：`outbox_saved` 是 None。
14. abort 不叫停主力和拾取者 — **修好，修法带来新问题**。`engine.py:1373-1380`，用例 `test_abort_halts_the_main_and_ends_the_loot_stage`。没有看是否在坐车，见第 7 条。
15. outbox 命令的错误看不到 — **部分修好**。命令运行过程中的异常和结果记进 `longmove.jsonl`（`__main__.py:111-117`）；提前退出和启动时的错误仍然看不到，见第 8 条。
16. README 出入 — **部分修好**。电脑重启要等控制台再打开、2 小时从什么时候算、`notify.state` 的 gave_up / tries、模块说明的 deps 列表（`engine.py:79-84`）都改了；`README.md:41`、`:50` 的旧句子还在，另外新增了几处出入，见第 10 条。

**27f61a1**

1. 转发失败后，重发又走一遍已经不存在的目标 — **修好**。`done["gone"]` 记进 `e["sent"]`（`engine.py:1194-1196`），重发时跳过 reply 和 handoff。用例 `test_after_a_failed_forward_the_retry_only_forwards`；变异“不记 gone”会被发现。
2. 没有 `orca_cc`、或 cc 不存在时重试 6 次 — **修好**。`main_given_up` 让记录立即放弃并移出 outbox（`engine.py:1203`、`:1220-1225`），cc 不存在时这份 cc 放弃（`:1211-1212`）。用例 `test_a_gone_target_without_a_coordinator…`；两个变异都会被发现。
3. 卡住通知不转发 — **修好**（没有用例，见第 1 条）。`engine.py:1428-1429`。
4. 出发前的查询没有单独时限 — **部分修好**。降到 3 秒（`live.py:343`），但仍是串行，杀进程后还要等最多 5 秒，见第 9 条。
5. 测试缺口 — **部分修好**。补了“转发失败后的重发”。`to == orca_cc`、`terminal_handle_stale`、查询返回别的 handle 这 3 个变异仍然不会被发现；“reply 失败后 handoff 发现对象不存在”的用例也没有补。
6. README 里“只转一次” — **修好**。`README.md:46` 现在写的是“转发失败会再转，直到送到或放弃”，也写明了没有 `orca_cc` 时直接放弃。

</details>

<details>
<summary>Details</summary>

## 探针

都在临时副本 `%TEMP%\2\lm676-mut` 上跑（`probe_followup.py`，用测试里的 World 和 Outbox 夹具），没有碰源码、线上数据、游戏和 Orca。前 7 行是上次的探针在新代码上重跑的结果，后面是这次新加的：

```
P1 sends 4 | outbox [] | events ['notify_failed', 'notify_retry', 'notify_failed', 'notify_retry', 'notify_failed', 'notify_retry', 'notify']
P1b events ['notify']
P2 recovered 1 | sends ['longmove stopped: node:Darkshire'] | events ['notify_recover', 'notify']
P3 outbox_saved None
P4 recover ok | events ['outbox_bad']        P4 tick ok
P5 sends ['longmove arrived: 0:400,0,0', '[重发] longmove arrived: 0:400,0,0']
P6 after one restart: [('gave_up', 6)] | sends in that run 1
N1 outbox_bad events 2 (one bad entry)
N2 after recover: saved None (the bad entry still in the file) | after the next start with notify: saved ids ['1000.00']
N3 reply_to + timeouts: reply, handoff, [重发] reply, [重发] handoff  (4 copies, then gave_up)
N4 copies after 2 timeouts + 3 restarts: 5  ['…', '[重发] …', '[补发] …', '[补发] …', '[补发] …']
N5 phase arrived | sends in order ['longmove stalled: 0:400,0,0', 'longmove arrived: 0:400,0,0', 'longmove stalled: 0:400,0,0']
N6 main copies (each timed out, may have arrived): 6 | marked [重发]: 0
N7 running_pid True | take_lock False | lock still there True     (lock "<live pid> 2026-12-01T00:00:00Z")
N8 outbox after a locked read [] | set aside ["load: PermissionError …"] | file kept as .bad [] | file after the next save ['new']
```

N5 把 `notify_retry_s` 临时改成 0.3 秒（走的是同一段代码）：第一次卡住通知遇到 Orca 出错，在等待重试的这段时间里 tick 恢复、这一趟到达，重试的“stalled”排在“arrived”后面发出。N7 的锁文件写的是一个活着的无关进程的 pid 和一周前的时间，`take_lock` 照样返回 False。N8 用 `CreateFileW` 以不共享的方式打开 outbox 文件，再构造 Walker。

## 卡住通知的重试

```python
# engine.py:1425-1433
for attempt in (0, 1):
    r = dict(one(n["to"], subject, body), how="stall", to=n["to"])
    ...
    if out[-1].get("ok") or r.get("kind") == "gone" or attempt:
        break
    time.sleep(float(self.cfg.get("notify_retry_s", 60.0)))
```

`subject` 和 `body` 是在卡住的那一刻生成的，重试时不再看 `self.phase`、`self.t0`、`self.tick_t`。超时（`kind` 是 timeout，第一封可能已经送到）同样会进入重试，第二封和第一封一模一样，既没有“[重发]”也没有编号。

## 超时上限的漏口

`only_timeouts` 要求这一次发送里所有失败都是超时（`engine.py:1232`），`timeouts` 却是只要出现一次超时就加一（`:1229-1231`）。handoff 超时加 cc 出错的组合永远不满足 `only_timeouts`，于是按 error 的规则重试满 `notify_tries` 次（N6）。带 `reply_to` 时，reply 超时不会让 `out` 里出现成功的结果，`:1191` 会接着在同一次发送里发 handoff（N3）。recover 不看 `timeouts`，两次超时后放弃的记录在每次启动时 `tries` 被设成 5，再发一封带“[补发]”的（N4），直到距结束超过 2 小时。

## 变异实验

在临时副本上做了 37 个变异（`mutate.py` 33 个，`mutate2.py` 4 个；每个都跑全部 157 个测试）。其中“共用 tmp 文件名”和“去掉 fsync”单元测试测不出来，不计入。剩下 35 个里，没被发现的 16 个：

- 上次就有的：outbox 命令在服务运行时也发；recover 给 failed 记录的次数；retry 连 armed 一起删；心跳每轮都写。
- 27f61a1 的：转发给目标自己；`terminal_handle_stale` 不归为 gone；查询返回别的 handle 也算存在。
- 6769505 新增的：tick 对 outbox 异常的兜底；服务启动时不等锁；只等 0.01 秒；serve 里 recover 的异常让服务退出；卡住通知不转发；不重试；不放宽到 3 倍；`busy` 从不设置；查询时限改回 `notify_timeout_s`。

被发现的 19 个：服务启动不 recover、看门线程不启动、outbox 命令不 flush、tick 出错改回 `walker.stop`、recover 跳过 gave_up、重发不看 sending、过期改回 created、退出码 0 没有 msg id 时算失败、超时不封顶、不加“[重发]”、没有 `orca_cc` 时继续重试、cc 不存在时继续重试、不记 gone、加载时不校验、服务启动时不 reload、abort 不叫停主力、状态里没有 `outbox_error`、outbox 命令不检查锁、不释放锁。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`num`、`_load_outbox` 的校验和 `reload_outbox`；`_new_entry`（nid）；`_send_entry` 的分类、转发、放弃和标记；`_age`；recover 只多给一次、逐条 try；`_drain_notify` 记 `outbox_save_failed` 和 nid；abort 叫停主力和拾取者；`check_stall` 的转发、重试和 `busy`；tick 里 outbox 出错不停下移动；状态和简报里的 `outbox_error`。
- `longmove/__main__.py`：`take_lock` / `release_lock`；outbox 命令持锁、reload、记 `outbox_command`；serve 先等锁、reload、recover，再开始服务。
- `longmove/live.py`：`orca_notify` 返回 `kind`，退出码 0 算送到；`load_outbox` 把读不懂的文件改名保留并抛异常；`save_outbox` 用每个进程自己的 tmp 文件并 fsync，失败时抛异常；`check_terminal` 最多 3 秒。
- `heal-guard-app/main.js`：`before-quit` 在每条退出路径上调用 `longmoveOutbox()`。
- `longmove/README.md`：异常唤醒一节重写。
- `longmove/tests/test_engine.py`：`Outbox` 新增 8 个用例，新增 `Service` 类 3 个用例。
- `longmove/tests/test_http.py`：读不懂的文件改名保留；`orca_notify` 的 `kind`。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-lm-dev5 show 6769505`。探针和变异脚本：`%TEMP%\2\lm676-mut\probe_followup.py`、`mutate.py`、`mutate2.py`（源码副本，不在仓库里；副本里的源码已恢复，只是换行变成了 CRLF）。

</details>
