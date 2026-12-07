# longmove 结束通知落盘（outbox）：崩溃、强制结束、发送失败后补发

审查对象：`lm-outbox` 分支的 638b679（worktree `C:\Users\Administrator\Desktop\wow-lm-dev4`，父提交 337409f 是线上版本）。用户要求（2026-12-07）：“如果longmove过程中异常，不就丢失了唤醒消息吗，所以异常要处理呀”。文末另有一节追加审查 27f61a1（`lm-outbox2`，父提交 638b679）。

这次提交把 start 的结束通知从“移动结束时在线程里发一次”改成先落盘再发：出发时在 `data/longmove/notify_outbox.json` 记一条 armed（每 15 秒写一次最后状态），结束时变成 pending，发出去才删，失败按 60、120、240 秒……重发 6 次后 gave_up。服务启动时（以及控制台退出时另起的 `python -m longmove outbox`）把 armed 发成“进程异常结束”的通知，把没发出去的加“（补发）”再发；另加看门线程（一轮 120 秒没完成就发一条 stalled）和 abort 兜底。143 个测试全部通过，崩溃、强制结束、Orca 暂时没开这几条主路径都补上了。剩下的问题在过期规则、重发去重、坏记录，以及没有测试的接线。

**Watch for:**
- 过期按出发时间算（已确认：P1、P1b、P2）。`created` 是出发时刻，所以出发超过 `notify_outbox_max_s`（2 小时）的一趟，结束通知第一次发送失败后 5 秒内就被删、不再重发；第一次发送还没回来时也会被删，并记一条 `notify_dropped`；崩溃 20 秒后重启，armed 记录同样因为“出发超过 2 小时”被丢，崩溃通知不发。
- 重发不分“没发出去”和“不知道发没发出去”（已确认机制：P5）。orca 10 秒超时（进程树被杀，Orca 可能已经投递）、rc 0 但输出里没有 msg id、`terminal_not_found` 这类永久错误，都按失败重发，标题正文和第一封一模一样，最多 6 封；服务每重启一次再给 6 次。线上日志 07:34:01 就有一条 `terminal_not_found`。
- 一条字段类型不对的 outbox 记录（例如 `created` 是字符串）让服务启动时抛异常退出（已确认：P4）。recover 在 try 外调用，控制台每 30 秒拉起一次、每次都死；同一条记录在 tick 里也抛，正在走的一趟 5 秒内被停下。
- 控制台退出只在长途移动服务还活着时才起 outbox 进程（已确认：`main.js:432-442`）。服务崩溃后、控制台 5–30 秒的重启之前退出，崩溃通知要等下次打开控制台。
- 测试：14 个变异里 10 个让全部测试照样通过，包括“服务启动不 recover”“看门线程不启动”“outbox 命令不等发送完”“tick 出错改回 `walker.stop`”。

**Verdict**: NEEDS_CHANGES（需要修改）

## High-level view

outbox 走的是“至少一次”：发送前落盘，确认后才删，所以通知只在盘上没有记录或记录被删时丢，代价是重复。armed 的心跳 15 秒一次，崩溃通知里的“最后状态”最多晚 15 秒。

还会丢的路径集中在几处。过期规则以出发时间为准，超过 2 小时的一趟会失去重发和崩溃通知。控制台在服务崩溃后、重启前退出时不起 outbox 进程。写盘失败、文件读不懂都被静默当成空。outbox 命令和新服务同时跑时，命令最后一次写盘会把服务刚记下的 armed 从盘上抹掉，最长 15 秒。一轮永远卡住时只有一次 stalled，发不出去也不重试。一条坏记录会让服务根本起不来。

重复有四个来源：强制结束落在发送中间（控制台退出时写 stop 文件后只等 3 秒就 `taskkill /T /F`）；超时或没有 msg id 的发送按失败重发；outbox 命令和新服务各补发一次；gave_up 每次重启重新给 6 次。“补发”标记只加在重启 / outbox 命令那一次，进程内的重发没有任何标记；标记只在正文第一行，标题不变，也没有这一趟的编号可供去重。

除了 stalled，`events` / `seq` / `notified` 仍然只有 tick 和持锁的代码写，发送线程的结果经 `notify_inbox` 由 tick 记日志。stalled 的线程直接调 `deps.log`：事件只进 jsonl、不进 events，并且和别的线程同时追加同一个日志文件。

看门线程对空闲服务、第一轮之前和服务退出都不会误报。会误报的是合法的长 tick：`_fly` 发现有人没开航点时在 tick 里同步重新规划（`engine.py:1586`），route 带 path_plan 验证，最多 12 轮、每次 path_plan 15 秒超时，还可能在等 HTTP `/plan` 占着的 `route_lock`。这种 tick 会触发一条“卡住”通知，并用掉这一趟唯一的一次。

abort 在停下本身抛异常时把这一趟标成 stopped 并通知，但不叫停主力和拾取者。不带 notify 时行为有两处变化：服务每次启动都写一个 `[]` 的 outbox 文件；停下抛异常时这一趟现在会结束（以前 phase 留在 moving，下一轮接着走）。

控制台一侧，detached 是必需的（libuv 只把非 detached 的子进程放进随父进程关闭的 job），python 不在时 `error` 事件被吞掉、留给下次服务启动。问题是调用位置只覆盖“服务还活着”这一种退出，命令的报错全进了 NUL。

测试按需求各有一条主路径用例，但接线全靠源码字符串匹配，这些字符串在别处也出现，所以删掉接线测试照样通过。README 有几处和代码对不上：电脑重启后的恢复时机、gave_up 之后“再补发一次”、旧的“控制台退出时通知可能发不出去”还在。

<details open>
<summary>Issues (16)</summary>

**必须修**

1. **过期按出发时间算，长途的一趟丢通知**（必须修，已确认：P1、P1b、P2）— `engine.py:1154-1156`（`_outbox_retry`）、`engine.py:1179`（`recover_outbox`）都用 `created`。出发超过 `notify_outbox_max_s` 的一趟，结束通知第一次失败后就被删、不再重发，发送还在进行时也会被删并记 `notify_dropped`；崩溃后重启时 armed 被丢，崩溃通知不发。修：armed 按 `last_t`、其余按 `ended` 算年龄（缺了再退到 `created`）；`sending` 为真的不删；加“出发 2 小时以上的一趟发送失败仍会重发”和“长途中崩溃仍会报”的用例。
2. **重发不分失败种类，重复的唤醒分不出来**（必须修，已确认机制：P5）— `engine.py:1120-1137`、`live.py:120-131`。超时（可能已经投递）、rc 0 但没有 msg id、永久错误都当成“没发出去”，按相同的标题正文重发最多 6 次，重启后再 6 次。修：rc 0 一律算投递；超时算“不知道”，最多再发 1 次，标题标“[重发]”；`terminal_not_found` 这类永久错误不重试（27f61a1 对主目标改成转给 orca_cc，见文末追加一节）；每封通知带这一趟的 entry id。

**建议修**

3. **一条坏记录让服务起不来**（建议修，已确认：P4）— `engine.py:226-231`（只查是不是 dict）、`engine.py:1154`、`:1178-1179`、`__main__.py:93-94`（recover 在 try 外）。修：加载时逐条校验字段类型，不合格的移到 `notify_outbox.bad.json` 并记事件；serve 里的 recover 包 try（失败记 error，服务照常起来）；retry 和 recover 的循环里逐条 try。
4. **服务崩溃后、重启前退出控制台，不起 outbox 进程**（建议修，已确认）— `main.js:433`（没有子进程时直接 return）、`main.js:437-442`（`longmoveOutbox()` 只在 `if (mover)` 里）。修：`before-quit` 的每条路径（包括提前 return 之前）都调一次 `longmoveOutbox()`，命令自己会在服务还在跑时什么都不做。
5. **outbox 命令和新服务同时跑**（建议修，已确认：P7）— `__main__.py:66-77`、`live.py:265`。两边各补发一次；命令最后一次写盘抹掉服务新记下的 armed，最长 15 秒；共用一个 tmp 文件。修：命令启动时独占一个锁文件（pid + O_EXCL），服务 recover 前看到锁且进程还在就等它结束；或者每次保存前重新读盘按 id 合并，只删自己发掉的；tmp 文件名带 pid。
6. **测试没锁住接线和命令行**（建议修，已确认：14 个变异里 10 个未被发现）— `test_engine.py:1820-1824` 的源码字符串匹配被别处的同一字符串满足。修：直接测 `stop_or_abort`（stop 抛异常的假 walker）；把 `config.ROOT` / Live 的路径指到临时目录、注入假 notify，跑 `main(["outbox"])` 和 serve 启动时的 recover；补 recover 的 gave_up / tries、`sending`、心跳间隔、retry 不删 armed 的用例。

**小问题**

7. **卡住通知在长规划时误报**（小问题，很可能）— `engine.py:1253-1262`、`engine.py:1586`。修：tick 里调 `make_plan` 前后刷新 `tick_t`，或者记一个 `busy = "replan"` 并在这期间不计时；通知正文写明卡在哪一步。
8. **卡住通知只有一次、不重试，日志由另一个线程写**（小问题，已确认）— `engine.py:1267-1279`。修：结果放进 `notify_inbox`（或单独的队列）由 tick 记；发送失败时过 `notify_retry_s` 再试一次。
9. **写盘失败、读不懂的文件都不出声**（小问题，已确认）— `engine.py:1039-1045`、`live.py:254-269`。修：保存失败记 `outbox_save_failed`（连续失败只记一次）并放进状态；tmp 写完 `os.fsync` 再 replace；读不懂时把原文件改名留底并记事件。
10. **控制台退出时服务常在发送中途被杀**（小问题，很可能）— `main.js:438-441`。修：杀之前 GET `/api/longmove`，`notify.state` 是 pending 时最多再等 3 × `notify_timeout_s` + 5 秒。
11. **“补发”标记不够用**（小问题，已确认）— `engine.py:1195-1196`。修：标题前加“[补发]”，正文带 entry id 和原消息时间；措辞改成“上次没有确认发出”，不写“重启后”。
12. **gave_up 每次重启重新给 6 次**（小问题，已确认：P6）— `engine.py:1197`。修：recover 时 failed / gave_up 只给 1 次（`tries = notify_tries - 1`），或者 README 照实际写。
13. **不带 notify 时也写文件**（小问题，已确认：P3）— `engine.py:1202`。修：只在有删除或改动时保存。
14. **abort 不叫停主力和拾取者**（小问题，已确认）— `engine.py:1244-1251`。修：abort 里先 `self._halt_main()`（本身不抛），再在 try 里 `self._loot_end(now, "aborted", halt=True)`，最后确保 `self.lt = None`。
15. **outbox 命令的错误看不到**（小问题，已确认）— `main.js:691-692`（`stdio: 'ignore'`）。修：把 stderr 接到 `logs/longmove-app.err`（打开文件句柄传给 stdio），或者命令自己把异常写进 `longmove.jsonl`。
16. **README 出入**（小问题，已确认）— `README.md:41`、`:43`、`:45`、`:48`，`engine.py:79-82`。修：电脑重启要等控制台再打开；写明 2 小时从什么时候算；gave_up 之后的实际次数；删掉“控制台退出时通知可能发不出去、日志里也不会有记录”；`notify.state` 加 `gave_up` / `tries`；模块说明的 deps 列表加 `load_outbox` / `save_outbox`。

</details>

<details>
<summary>Details</summary>

## 通知还会丢的路径，逐条

按生命周期从头到尾过一遍。P1–P7 是在临时副本（`%TEMP%\2\lm638-mut\probe_outbox.py`，复用测试里的 World）上跑的探针，没有碰源码、线上数据和游戏。

- 出发：`start` 在返回前写 armed（`engine.py:640-642`），HTTP 回答在它之后。写盘失败时这条只在内存里（第 9 条）。
- 移动中崩溃、被杀、电脑重启：盘上是最多 15 秒前的 armed，下次服务启动发 `longmove stopped`。缺口：出发超过 2 小时就被丢（P2，第 1 条）；控制台在重启前退出时不起 outbox 进程（第 4 条）；电脑重启后要等控制台再打开，不是 README 写的“5–30 秒”。
- 结束和写 pending 之间崩溃：盘上还是 armed，下次报“没有正常停下或到达”，哪怕这一趟其实到了。窗口只有 `_end` 里一次日志写入，不单列。
- 结束后、发送前崩溃：`_notify` 先写 pending 再起线程（`engine.py:1083-1092`），下次启动补发。
- 停下抛异常：abort 照样转 pending 并发送；stop 和 abort 都抛时 armed 留在盘上，下次启动报崩溃。
- 发送中被杀：盘上仍是 pending，下次补发；第一封如果已经投递就多一封（第 10 条）。控制台的 `killPid` 用 `taskkill /T`，orca 子进程一起被杀；服务自己崩溃时 orca 子进程成了孤儿，可能照样投递。
- 发出后、写盘前退出：同上，多一封带“补发”的。
- 发送失败：进程内按退避重发；出发超过 2 小时的被删（P1，第 1 条）。outbox 命令只发一次，失败的留在盘上等下次服务启动。
- 服务和 outbox 命令同时跑：P7，第 5 条。
- 写盘失败、断电后文件是空的：读代码确认，没有探针（第 9 条）。
- 一轮永远卡住：只有一次 stalled，不进 outbox、不重试（第 8 条）；进程不退出就没有结束通知，直到被杀后由 outbox 命令或下次启动发崩溃通知。
- outbox 里有一条坏记录：服务起不来，所有通知都发不出去（P4，第 3 条）。

## 过期按出发时间算

两处删除都用 `created`，而 `created` 是 `_outbox_arm` 时的出发时刻：

```python
# engine.py:1154-1156  _outbox_retry（每 5 秒一次，tick 里）
if now - float(e.get("created") or now) > self.cfg.get("notify_outbox_max_s", 7200.0) \
        and e.get("state") != "armed":
    self.outbox.remove(e)
# engine.py:1179  recover_outbox
if now - float(e.get("created") or now) > c.get("notify_outbox_max_s", 7200.0):
```

探针把出发时间往前拨 7,300 秒、让 orca 失败（P1），让第一次发送慢一点再在中途跑一轮 tick（P1b），以及一条出发 7,300 秒前、最后心跳 20 秒前的 armed（P2）：

```
P1 phase arrived | sends 1 | outbox after end [('failed', 1)] | outbox now [] | events ['notify_failed', 'notify_dropped']
P1b dropped-while-sending events ['notify_dropped', 'notify']
P2 recovered 0 | sends 0 | events ['notify_dropped']
```

P1 的结束通知只发了一次，失败后第一次 retry 检查就被删，之后一小时没有任何重发。P1b 的日志先是 `notify_dropped`，一秒后是成功的 `notify`，读日志的人会以为通知丢了。P2 崩溃 20 秒后重启，崩溃通知没发。recover 算显示用的 `age` 用的是 `last_t`，删除却用 `created`，两者不一致。

默认 2 小时下要一趟走两个小时以上才会碰到（线上日志 140 次 end / stop 里最长 1,695 秒），或者崩溃后很久才重开控制台。但 `notify_outbox_max_s` 允许配到 300 秒，那时任何超过 5 分钟的一趟都会失去重发。recover 把 armed 转成崩溃通知时只更新 `ended`、不动 `created`，所以刚生成的崩溃通知发送失败后，也按出发时间被删。

## 重发分不清失败种类，重复的唤醒也分不出来

`_send_entry` 的结果只有 ok / 非 ok（`engine.py:1120-1137`）。`orca_notify` 在三种很不一样的情况下都返回 ok false：10 秒超时（`live.py:120-121`，进程树已被杀，Orca 是否已经投递不知道）；rc 0 但输出里没匹配到 `msg_...`（`live.py:126`）；orca 明确拒绝，例如线上日志 07:34:01 的 `terminal_not_found`（handle 打错一位）。

前两种重发会产生重复。P5 确认重发的标题和正文与第一封逐字相同：执行者在 30 分钟里最多收到 6 封一模一样的 `longmove arrived`，没有“这是重发”的字样；服务重启后 recover 把 tries 清零，再来最多 6 封（这次带“补发”）。第三种不会重复，但会白跑 6 次 orca、记 6 条 `notify_failed`，重启后再来一轮。

recover 加的“补发”标记（`engine.py:1195-1196`）只在正文第一行，标题不变；正文里没有这一趟的编号（entry id 或 `move_t0`），接收方没法判断这一趟是不是已经处理过。控制台退出那条路径上补发是 outbox 命令发的，标记里的“长途移动重启后”不对。

各路径的重复数：发送中被杀或发出后没写盘，多 1 封（cc 没确认的话也多 1 封；已确认的 cc 不会重发，`sent` 按 main / cc 分别记）；超时但已投递，进程内最多 6 封相同的，加每次重启 6 封；outbox 命令和新服务同时补发，多 1 封；写盘一直失败时，每次重启多 1 封。

## 服务和 outbox 命令争同一个文件

outbox 命令只在开头看一次 pid 文件（`__main__.py:66-69`），自己不留任何标记，新服务不知道它在跑。P7 用两个 Walker 共享一个临时文件，模拟控制台退出后几秒又打开、执行者马上带 notify 出发：

```
P7 sends: cli ['longmove arrived: 0:1,2,3'] svc ['longmove arrived: 0:1,2,3'] | disk before CLI save ['armed'] | after [] | service memory ['armed']
```

同一条 pending 被两边各发一次。命令发完后按自己的内存写盘，服务刚为新的一趟记下的 armed 从盘上消失，要等服务的下一次心跳（最多 15 秒）才写回来，这期间服务崩溃就丢了这一趟的通知。两个进程还共用同一个 `notify_outbox.tmp`（`live.py:265`），一边的 replace 可能拿走另一边写了一半的 tmp，失败时被静默吞掉。窗口是控制台退出后命令运行的几秒到 35 秒。

## 坏记录让服务起不来

`_load_outbox`（`engine.py:226-231`）只检查列表里是不是 dict。recover 和 retry 对每条都做 `float(e.get("created") or now)`，对 `e.get("notify") or {}` 再 `.get`，字段类型不对就抛：

```
P4 recover raises ValueError could not convert string to float: 'yesterday'
P4 tick raises ValueError could not convert string to float: 'yesterday'
```

`__main__.py:93-94` 的 `walker.recover_outbox()` 在主循环的 try 外面，异常直接结束进程；控制台 30 秒后重启，又死在同一处，长途移动整体不可用，直到有人手动删文件。就算服务起来了，`_outbox_retry` 在每轮 tick 的开头（phase 检查之前）抛异常，`stop_or_abort` 会把正在走的一趟停下。只有手改文件或者以后改了记录格式（新旧版本互相读）才会出现，但后果是整个长途移动停摆。

## 写盘失败和读不懂的文件

`_outbox_save`（`engine.py:1039-1045`）吞掉所有异常，`_write_json`（`live.py:262-269`）再吞一次 OSError，没有事件，状态里也看不到。内存里照常发送，盘上却停在上一次成功的样子，这时崩溃，之后的变化全部丢失。`_read_json`（`live.py:254-259`）把读不懂的文件当作 `[]`，下一次保存直接覆盖，原来的记录没有留底。tmp 写完没有 fsync 就 replace，断电重启后文件可能是空的或乱码，正好落进“读不懂当空”。Windows 上 Python 打开文件不带 FILE_SHARE_DELETE，另一个 Python 进程（outbox 命令或服务）正在读时 replace 会失败，同样被吞掉。

## 看门线程

`check_stall`（`engine.py:1253-1279`）在 `now - tick_t >= tick_stall_s` 时发一条 stalled，每趟一次。普通 tick 远小于 120 秒（每次游戏调用 5 秒超时，`live.py:236`，可重试的工具最多再试一次）。会超过的是 tick 里同步调用 `make_plan` 的地方：`_fly` 的 gather 阶段发现有人缺航点就重新规划（`engine.py:1586`），route 的验证最多 `max_rounds` 12 轮、每次 path_plan `plan_timeout_s` 15 秒（`route/config.py:21-22`），还要和 HTTP 的 `/plan`、start 的规划抢 `route_lock`；route 自己的命令行给一次规划留了 180 秒（`route/__main__.py:102`）。游戏慢的时候这种 tick 会发出“卡住”通知，执行者可能去 POST stop 一趟正常的移动；这一趟唯一的一次也用掉了，之后真卡住不会再通知。

stalled 不进 outbox：发送失败不重试，也不发 cc。结果由看门线程自己 `deps.log`（`engine.py:1273`），所以 `notify_stall` 只在 jsonl 里，不在 `events` / `seq` 里，`wait` 看不到；它可能和其他线程（HTTP 线程里 make_plan 失败记的 `call_failed`、tick 恢复后的主线程）同时追加同一个文件，`logfile.append` 每行重新打开文件，没有锁。看门线程不拿锁读 `phase` / `req` / `tick_t` / `t0`，最坏是某一次检查看到新旧混合的值，没有找到会出错的组合。

## abort 和不带 notify 时的变化

`stop_or_abort`（`__main__.py:24-32`）在 `walker.stop` 抛异常时调 `abort`（`engine.py:1244-1251`）。abort 不调 `_halt_main`，也不处理 `self.lt`：主力会走到最后一个 move_to 的点，拾取阶段的人继续走向尸体，`lt` 留到下一趟 start 才清掉。`_halt_main` 本身不抛异常，abort 里可以直接调。

不带 notify 时，`recover_outbox` 无条件 `_outbox_save()`（`engine.py:1202`），每次服务启动都写一个 `[]` 文件（P3）；测试只断言了移动期间不写。

## 控制台退出时的 outbox 进程

`before-quit`（`main.js:431-450`）只在 `mover`（`moveChild` 还活着）时进入长途移动那一段，`longmoveOutbox()` 在它的末尾（`:442`）；没有其他子进程、也没有 mover 时，`:433` 直接 return。所以服务崩溃后、控制台的重启（每 5 秒检查，30 秒内最多一次，`:716-721`）之前退出，armed 记录要等下次打开控制台，那时离出发超过 2 小时就被丢（第 1 条）。

退出时服务的时间很紧：`longmoveStop` 拿到 stopping 后等 1.5 秒，写 stop 文件后最多等 3 秒，然后 `taskkill /T /F`（`:438-441`），不看通知是否还在发。这 4.5 秒里要走完下一轮 tick 处理 stop、`_halt_main` 的一次 move_to、一次 orca 调用（reply 失败时两次，再加 cc）。超出时发送被腰斩，盘上是 pending，outbox 命令补发，第一封如果已经到了就是重复。

outbox 命令以 `stdio: 'ignore'` 和 `--quiet` 启动，它在导入、读配置、写日志之前出的错没有任何记录；服务的 stderr 写进 `logs/longmove-app.err`，这个命令没有。

## 重试节奏和 recover 的语义

退避是 60、120、240、480、900 秒，第 6 次失败后 gave_up，从第一次失败到放弃约 30 分钟。`sending` 防止同一条在上一次还没回来时被再发，但没有用例（变异未被发现）。

recover 把 pending / failed / gave_up 一律改成 pending、`tries` 清零后立即发（`engine.py:1194-1197`），不看 `next_t`。P6：一条 gave_up 在一次重启后变成 `('failed', 1)`，接着在进程内再重试 5 次。README（`:45`）写的是 gave_up 后“下次服务启动时再补发一次”。控制台对退出的服务 30 秒重启一次，持续崩溃的服务会让同一条每 30 秒补发一次，直到 2 小时。

## 测试和变异实验

新增的 `Outbox` 类（`test_engine.py:1847-1991`）和 Live 的读写往返（`test_http.py:368`）覆盖了出发 armed、心跳带最后状态、发出后删除、失败重发和退避、cc 只发一次、gave_up、过期删除、recover 的崩溃通知和补发、abort 照发通知、stalled 一趟一次。

接线部分只有 `test_engine.py:1820-1824` 的源码字符串匹配，而 `walker.recover_outbox()` 也出现在 outbox 命令分支里，`stop_or_abort(walker` 也出现在 finally 里，所以删掉服务启动时的 recover、或者把 tick 出错的路径改回 `walker.stop`，测试照样通过。在临时副本上做了 14 个变异（`mutate.py`，每个跑全部 143 个测试）。

被发现的：退避不加倍、stalled 每次都发、abort 不发通知、abort 不改 phase、`stop_or_abort` 里删掉 abort。

没被发现的：服务启动不 recover；看门线程不启动；outbox 命令不 `flush_notify`（发送线程是守护线程，进程退出时被杀，什么都发不出去）；outbox 命令在服务运行时也发；tick 出错改回 `walker.stop`；recover 不清零 tries；recover 跳过 gave_up；重发不看 `sending`；retry 检查连 armed 一起删；“补发”前缀每次重启都加一层；心跳每轮都写。

main.js 的改动没有测试。缺的行为用例还有：出发 2 小时以上的一趟发送失败仍重发（现在会失败，第 1 条）、坏记录、写盘失败、`main(["outbox"])` 整条命令。

## README 出入

`README.md:43` 说“崩溃、被强制结束、电脑重启：控制台 5–30 秒内会把它重新拉起”：电脑重启时要等控制台再打开，控制台退出时的强制结束走的是 outbox 命令，不是重启；2 小时从什么时候算没写（代码是出发时间）。`:45` 的“下次服务启动时再补发一次”实际是 6 次。`:41` 的旧句子“控制台退出时只给它几秒就强制结束，那时通知可能发不出去，日志里也不会有记录”和 `:48` 兜底理由里的“控制台退出时被强制结束”没随这次改动更新。`GET /api/longmove` 的 `notify.state` 现在还可能是 `gave_up` 并带 `tries`，README 只写了 sent / failed。`engine.py:79-82` 模块说明的 deps 列表没有 `load_outbox` / `save_outbox`。

</details>

<details>
<summary>File map</summary>

- `heal-guard-app/main.js`：退出时服务结束后，outbox 文件非空就 detached 起 `python -m longmove outbox --quiet`（`longmoveOutbox`）。
- `longmove/__main__.py`：`outbox` 子命令；serve 启动时 recover；看门线程；`stop_or_abort` 用在 tick 出错和退出两处。
- `longmove/engine.py`：outbox 的 arm / 心跳 / pending / 发送 / 重试 / recover，`abort`，`check_stall`，`utc_text`；`_drain_notify` 带上状态和次数。
- `longmove/live.py`：`load_outbox` / `save_outbox`，`data/longmove/notify_outbox.json`。
- `longmove/config.py`：`notify_retry_s`、`notify_tries`、`notify_outbox_max_s`、`outbox_beat_s`、`tick_stall_s`。
- `longmove/README.md`：异常时也唤醒的一节、配置表一行、新事件。
- `longmove/tests/test_engine.py`：`Outbox` 类 6 个用例，服务退出用例的源码匹配加了三项。
- `longmove/tests/test_http.py`：outbox 文件读写往返。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-lm-dev4 show 638b679`。探针和变异脚本：`%TEMP%\2\lm638-mut\probe_outbox.py`、`mutate.py`（源码副本，不在仓库里）。

</details>

---

# 追加：27f61a1 出发前查通知对象，对象不存在时转给 orca_cc

审查对象：`lm-outbox2` 分支的 27f61a1（worktree `C:\Users\Administrator\Desktop\wow-lm-dev5`，父提交 638b679）。起因是 07:26 一趟的 notify 把 `term_f7d20604-b198-…` 写成了 `-b194-`，07:34 的结束通知 `terminal_not_found`，没人被叫醒。

带 notify 的 start 现在先用 `orca terminal show --terminal <h> --json` 查 `notify.to` 和写成 handle 的 `cc`：Orca 回答 stale / not_found / unknown 就 400 拒绝，查不了（没有 CLI、超时、看不懂）就照常出发。结束通知的 handoff 因为对象不存在（`terminal_not_found`、`terminal_handle_stale`、“has no live pane”）失败、而且没有任何一封发出去时，改发给 `orca_cc`，标题前加“[转发：<to> 不存在]”；转发成功后，发给同一个 orca_cc 的 cc 不再单独发。146 个测试全部通过。用本机正在运行的 Orca 只读查询过（没有发消息）：作者的终端 rc 0、627 ms；07:26 打错的 `-b194-` 回答 `terminal_handle_stale`、rc 1、491 ms，会被拒绝；`-b198-` 和 Supervisor（`orca_cc` 默认值）都存在；不认识的子命令回答 `invalid_argument`，按“查不了”处理。

**Watch for:**
- 638b679 的问题在这个分支上都还在。这次只解决了其中第 2 条的永久错误部分，而且只对主目标、只在 `orca_cc` 有值且不等于 `to` 时；超时重发和重复的问题照旧。
- 转发本身失败（例如超时）时，下一次重发会再发一次给已经不存在的对象，再转发一次；第一次转发如果其实到了，Supervisor 收到两封（已确认：F1）。
- 没有 `orca_cc`、或者 cc 写的 handle 中途关掉时，对象不存在仍按临时失败重试 6 次（已确认：F2、F3）。
- 测试：9 个变异里 3 个未被发现，分别是“转发给目标自己”“`gone_target` 漏掉 `terminal_handle_stale`”“查询结果里的 handle 和查的不一样也算存在”。

**Verdict**: APPROVED（只看 27f61a1 本身；`lm-outbox2` 包含 638b679，整个分支仍是 NEEDS_CHANGES）

## High-level view（27f61a1）

出发前的检查放在 HTTP 线程里、锁外、`check_start` 之后、规划之前，拒绝时什么都没动。它是失败即放行的：只有 Orca 明确说对象不存在才拒绝，其余一律照常出发。代价是每个 handle 一次 orca 调用，实测约 0.5 秒，算在 start 的 `wait_s` 里；Orca 卡住时每个 handle 最多 `notify_timeout_s`（10 秒）再加最多 5 秒的结束等待，`to` 加 `cc` 最坏约 30 秒。

转发只在主目标这一侧没有任何成功、而且每个 handoff 都是“对象不存在”时发生，转发成功算作主目标已送达，这一条随后离开 outbox。转发记在本地的 `done` 里、不落盘：转发失败后的重发从头再走一遍 reply / handoff / 转发。cc 一侧、stalled 通知、没有 `orca_cc` 的情况都没有用上“对象不存在”的判断。

<details open>
<summary>Issues（27f61a1，6）</summary>

1. **转发失败后，重发再走一遍死目标和转发**（小问题，已确认：F1）— `engine.py:1128-1136`。转发超时后下一次重发：handoff 到不存在的对象、再转发一次；第一次转发如果已投递，Supervisor 收到两封。修：把“对象不存在”的结论记进 `e["sent"]`（如 `sent.gone = true`），重发时直接走转发；转发的超时按 638b679 第 2 条的“不知道”处理。
2. **没有 orca_cc、或 cc 对象不存在时仍重试 6 次**（小问题，已确认：F2、F3）— `engine.py:1128-1141`。修：对象不存在又没人可转时直接 gave_up，错误写明原因；cc 的发送也用 `gone_target` 判断，不存在就标记为放弃，不再重试。
3. **stalled 通知不转发**（小问题，已确认）— `engine.py:1297`。对象在行程中关掉时，卡住通知直接丢。修：对象不存在时同样转给 `orca_cc`，或者 stalled 也走 `_send_entry`。
4. **出发前的查询没有单独的时限**（小问题，已确认）— `http.py:284-288`、`live.py:103-122` 用 `notify_timeout_s`。Orca 卡住时 start 最多多等约 30 秒，算在 `wait_s` 里。修：查询用更短的时限（例如 3 秒，超时按“查不了”放行），两个 handle 并行查。
5. **测试缺口**（小问题，已确认：3/9 变异未被发现）— `test_engine.py:1972`、`test_http.py:262`、`test_http.py:382`。修：补 `to == orca_cc`、发送错误是 `terminal_handle_stale`、查询回答的 handle 和请求的不一样、转发失败后重发、reply_to 失败再 handoff 不存在（F4 现在行为正确，锁住它）这几个用例。
6. **README 的“只转一次”**（小问题，已确认）— `README.md:46`。实际是“转到发出去为止”，转发失败会连同 handoff 一起重发；没有 `orca_cc` 时不转、照常重试也没写。修：照实际行为写。

</details>

<details>
<summary>Details（27f61a1）</summary>

## 结束时转发

转发条件（`engine.py:1128-1131`）：主目标这一侧没有成功的、`orca_cc` 有值且不等于 `to`、所有 handoff 结果都是“对象不存在”。在临时副本上跑的探针（`%TEMP%\2\lm27f-mut\probe_forward.py`）：

```
F1 forward fails, then retry: [exec 'longmove arrived', sup '[转发…', exec 'longmove arrived', sup '[转发…'] | outbox []
F2 no orca_cc: sends 6 | last state gave_up
F3 gone cc handle: sends [exec, gone-0009 x 6] | last state gave_up
F4 reply fails, handoff gone: [exec reply, exec handoff, sup '[转发…'] | outbox []
```

F1 是第 1 条：转发超时后，重发又给不存在的对象发了一次 handoff。F2、F3 是第 2 条：没人可转、或者 cc 对象不存在时，永久错误被当成临时失败重试到 gave_up，每次重启再来一轮（638b679 第 12 条）。F4 说明 reply 先因为别的原因失败、handoff 再因为对象不存在失败时，转发照样发生，cc: true 也没有给 Supervisor 再发一封。

`gone_target`（`engine.py:128-131`）用子串匹配，包括“has no live pane”。07:34 的真实错误文本里同时有 `terminal_not_found` 和这句话，测试用的也是 `terminal_not_found`，所以去掉 `terminal_handle_stale` 的变异没被发现。

## 测试和变异实验

在临时副本上做了 9 个变异（`%TEMP%\2\lm27f-mut\mutate.py`，每个跑全部 146 个测试）。被发现的：reply / handoff 成功后仍转发、任何失败都转发、转发后不跳过 cc、出发前只查 `to`、None 也拒绝、任何错误码都拒绝。没被发现的：转发给目标自己（`fwd != n["to"]`）、`gone_target` 漏掉 `terminal_handle_stale`、查询回答的 handle 不一致也算存在（`orca_terminal_ok` 在 `live.py:119` 比较 handle，不一致时返回 None 放行，这条分支没有用例）。

</details>

<details>
<summary>File map（27f61a1）</summary>

- `longmove/live.py`：`orca_terminal_ok`（`orca terminal show --terminal <h> --json`），`Live.check_terminal`。
- `longmove/http.py`：带 notify 的 start 在规划前查 `to` 和字符串 `cc`，不存在就 400。
- `longmove/engine.py`：`gone_target`；`_send_entry` 的转发和 cc 跳过；`Walker.notify_target_ok`。
- `longmove/README.md`：“通知对象不存在”一条。
- `longmove/tests/test_engine.py`：转发一次、超时不转发。
- `longmove/tests/test_http.py`：出发前拒绝、None 放行、两个 handle 都查；`orca_terminal_ok` 的回答解析。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-lm-dev5 show 27f61a1`。

</details>
