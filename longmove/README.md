# 长途移动（longmove）v1

用户 2026-12-06："能提供 plan，就能提供长途 move"，"先实现一个版本试下效果"。

输入目的地，用寻路模块（`route/`）规划路线，然后带五个人一起走过去。会步行、坐飞行点、坐矿道地铁（铁炉堡—暴风城）、坐船；电梯、传送门、炉石会停下，交回给执行者。

## 怎么用

- 控制台（WOW-蜥蜴脑）启动时就在后台启动 `python -m longmove serve`（控制台的子进程，控制台退出它也退出），执行者不用等谁点按钮就能用接口。顶栏「长途移动」打开它的页面（服务没起来时顺便再起一次）。
- 控制台的「一键停止」「强制结束全部」和退出时，都先让正在进行的长途移动停下（主力停在原地），再停其他模块。服务的错误输出写在 `logs/longmove-app.err`。
- 服务退出后控制台会在 5–30 秒内把它重新启动（新版本上线：写 `logs/longmove.stop`，不用重启控制台）。
- 页面：填目的地，点「规划」只看路线，点「出发」规划并开始走，「停止」随时停（主力停在原地）。
- 目的地写法和 `route` 一样：`0:-3793,-782,9`（地图:x,y,z，0 东部王国、1 卡利姆多），或 `node:Menethil`（飞行点、码头的名字片段）。起点总是主力（module 2 的 main，一般是 Owentank）现在的位置。
- 命令行：`python -m longmove plan --to node:Menethil` 只打印路线（JSON），什么都不动。

## 接口（127.0.0.1:8772，端口见 `longmove/config.json`）

| 请求 | 作用 |
|---|---|
| `GET /` | 页面 |
| `GET /api/longmove` | 状态：phase（idle 空闲 / moving 移动中 / arrived 已到达 / stopped 已停止）、wait / wait_key（在等什么：fight、grace、rest、rest_start（出发前等法师喝水，2026-12-08）、loot、group、water（有人在水下缺氧，2026-12-09）、gather、air、retreat、transport、stale、unread；坐地铁 / 坐船时 enter、car、ride、exit）、why（停下或到达的原因）、swim（主力游泳时按水面走："按水面 z 19.5 游（Owentank 在 z 20.5 能呼吸）"，2026-12-09 W6a，简报里也有）、split（停下时有人已经在天上）、stopping（停止请求还没生效）、segment / segments、fly_stage、ride_stage（enter / station / dock / board / ride / leave / exit）、strikes、最近 20 条事件、warnings（规划的提示）、service（服务的 pid 和父进程）、notify（出发时要了通知才有：armed / pending / sent / failed）。`?brief=1`：只回约 400 字节的简报（见下） |
| `GET /api/longmove/wait?since=<seq>&timeout=<1-300>` | 阻塞等待（用户 2026-12-07 经 Supervisor：“如果 longmove 可以计算出每一段跑动的时长，就可以让 AI Agent 减少轮询次数，降低 token 的消耗”）：编号 `since` 之后出现下面任一件事就立刻回答——到达 / 停下（含 split）、一段走完（`segment_done`）、开始打架或撤退的暂停、重新规划；否则到 `timeout` 秒回答。回答是完整状态加 `woke`（event / phase / timeout / cursor_old）和叫醒它的 `event`；下一次把回答里的 `seq` 当 `since`传回来就不会漏掉事件。`since` 不给就从现在算。不在移动中立刻回答（woke phase）。`&until=end`：只在整趟到达或停下时回答（同步模式，见下）；`&brief=1`：简报加去掉列表的 `event` |
| `POST /api/longmove/plan` `{"to": ..., "from"?: ..., "avoid"?: [...], "walk_only"?: bool, "ignore_danger"?: [...]}` | 只规划，返回 route 的完整计划；from 默认是主力现在的位置，也可以写坐标、`node:` 或 `char:<角色>`；`ignore_danger` 只影响危险记忆的简报和"出发会被拒"预告（见 W-D） |
| `POST /api/longmove/start` `{"to": ..., "avoid"?: [...], "stop_short_yd"?: 0-200, "walk_only"?: bool, "brief"?: bool, "wait_s"?: 0-300, "notify"?: {...}, "loot"?: bool}` | 规划并出发（总是从主力现在的位置）；正在移动时拒绝。`stop_short_yd`：在离终点这么多码（直线）的地方就算到达，主力停在那里，例如停在怪营的边上而不是中心。`brief` / `wait_s` / `notify` 见下面“简报、同步和通知”；都不给时回答和以前完全一样。`loot: false`：这一趟打完不拾取（见“战后拾取”） |
| `POST /api/longmove/nodes` `{"discovered"?: [...], "undiscovered"?: [...]}` | 告诉长途移动五个人都开过 / 都没开过哪些飞行点（编号或名字片段），记进 `data/longmove/nodes.json`；回答里 `usable` 是现在能飞的航点 |
| `GET /api/loot`、`POST /api/loot/run \| hold \| release` | loot+（战后拾取增强版）的状态、按请求拾取一轮（`wait_s` 0–120：等这一轮结束再回，带汇总句）、舵手的手动锁；见 `lootplus/README.md` 和下面"宿主 loot+" |

`avoid`：不能用的飞行点（编号或名字片段，最多 30 个，例如 `["Thorium Point", "Morgan's Vigil"]`），规划时当作没开过。另外，长途移动在飞行管理员旁边每次 flight_map 都会记下每个人开过哪些航点、缺哪个（`data/longmove/nodes.json`），之后每次规划都避开有人缺的航点；到了飞行管理员才发现有人飞不了这一跳时，它会避开这个航点从这里重新规划（每次移动最多 `max_replans` 次），而不是直接停下。记错了可以删掉这个文件。

少轮询：每段的预估在状态的 `segments[].eta_s` 里（步行 = 码数按 7 码/秒 × `walk_factor` 加这张地图学到的打架秒数，飞行 / 坐船 = 计划秒数）；当前这段 `segment` 有 `started_at`、`expected_done_at`、`left_s`（步行按还剩的直线码数 × 1.25 重算，其他按开始时间 + 预估），整趟有 `remaining_eta_s`、`expected_arrival_at`（都是 epoch 秒，和 `now` 一样）。`next_check_in_s` 是建议多久后再看：本段剩余的 70%，最少 10 秒、最多 120 秒；打架 / 撤退时 15 秒；等船、上下船、集合、走到飞行管理员这些要留意的阶段 10 秒；不在移动中是 null。start 的回答也带 `eta_s`、`segment_eta_s`、`remaining_eta_s`、`expected_arrival_at`、`next_check_in_s`、`seq` 和 wait 的用法。推荐：start 之后循环调用 `GET /api/longmove/wait?since=<上次的 seq>&timeout=120`，每次只在有事时醒来。

### 简报、同步和通知（2026-12-07，都是扩展：不用这些参数时什么都不变）

用户 2026-12-07 经 Supervisor：“longmove 可以改成支持同步也和异步，同步就相当于到达目的地会返回结果，自动唤醒 agent，异步就是只需要提交，让 agent 自己监控”；“实现一个支持 orca cli 发消息的能力，原有的能力不变，是做扩展”。

- 简报 `brief`：`GET /api/longmove?brief=1`、`wait?...&brief=1`、start 的 `"brief": true` 只回要紧的字段，约 400 字节（完整状态约 5.8 KB）：`phase`、`done`（不在移动中就是 true）、`why`、`to`、`seq`、`now`、`segment`（`n` / `of` 共几段 / `kind` / `to` / `left_s` / `expected_done_at`）、`wait` / `wait_key`、`remaining_eta_s`、`expected_arrival_at`、`next_check_in_s`、`elapsed_s`、`eta_s`、`strikes`、`stopping`、`split`、`near_target`、`retreated`、`notify`、`looted`、`error`，结束后加 `after_s`（这一趟用了多久）。没有值的字段不出现。start 的简报回答是 `ok`、`eta_s`、`segments`（每段 `n` / `kind` / `to` / `eta_s`）、`remaining_eta_s`、`expected_arrival_at`、`next_check_in_s`、`seq` 和 `warnings`（规划没能确认的地方，只在出发时给一次）。
- 同步 `wait?until=end` / start 的 `wait_s`：`GET /api/longmove/wait?since=<seq>&timeout=<1-300>&until=end` 只在整趟到达或停下（任何交还：split、死人、no_path、卡住、撤退后停下……）时回答，一段走完、打架这些中间的事不叫醒；到 `timeout` 还在走就回答 `woke: timeout`，把回答的 `seq` 当下一次的 `since` 接着等。`since` 之后又开始了新的一趟时，只认这一趟自己的到达 / 停下（上一趟的 end 不会替它回答）。start 带 `"wait_s": N`（0–300）时，出发后直接这样等：到达 / 停下或者从请求到达起 N 秒（含规划的几秒）就回答，回答是等待的结果（`woke`、`event`、状态），出发的回答放在 `started` 里；出发失败（正在移动、规划失败、服务正在退出）时回答就是那个失败本身（`ok: false`、`error`），没有 `started` / `woke`。一次调用最多等 300 秒：调用方自己的超时要比 `wait_s` 长（例如 `wait_s` 240，bash 超时 300，curl `--max-time 290`）。例：

      curl -s -m 290 -H "Content-Type: application/json" -d '{"to":"node:Menethil","brief":true,"wait_s":240}' http://127.0.0.1:8772/api/longmove/start
      curl -s -m 290 "http://127.0.0.1:8772/api/longmove/wait?since=<seq>&timeout=240&until=end&brief=1"

- 通知 `notify`（只在 start）：`{"to": "<终端 handle，term_...>", "reply_to"?: "<msg_...>", "subject_prefix"?: "<最多 40 个字符>", "cc"?: true | "<term_...>"}`。这一趟结束时（到达或任何停下，包括长途移动程序自己正常退出），长途移动用 Orca CLI 发一条消息：给了 `reply_to` 就回复那条消息（`orca orchestration reply --id`，会叫醒发那条消息的人），没给、或者回复失败 / 出错，就给 `to` 发 handoff（`orca orchestration send --type handoff`；status 不会叫醒人）；cc 不管前面成没成功都会发。标题 `<subject_prefix>longmove <phase>: <to>`，正文：phase 和原因、主力停在哪（离终点多少码）、用时和 eta、seq、查状态的地址、最后一行 `brief {...}` 是 JSON 简报。`cc: true` 再抄送 `orca_cc`（Supervisor），也可以直接写一个 handle；默认不抄送。发送人是 `orca_from`。调用是参数列表、不经过 shell，正文写在临时文件里（`--body-file <文件>`），输出也写临时文件、不用管道；每次最多 `notify_timeout_s`（10）秒，超时就连 orca.exe 拉起的 Orca.exe 子进程一起结束；长途移动程序退出时最多等 3 × `notify_timeout_s` + 5 秒，没发完的留在 outbox 里（见下一条）（审查 2026-12-07：orca.exe 只是启动器，原来用管道时子进程能让等待超过超时）。在单独的线程里发：移动从不等它，发不出去也不影响移动，只记 `notify_failed` 事件，`GET /api/longmove` 的 `notify` 是 `failed` 和原因；发出去是 `sent` 和 `message_id`；没要通知时状态里没有 `notify`。handle 和消息编号的格式不对时拒绝（400），什么都不动。
- 异常时也会唤醒（用户 2026-12-07：“如果longmove过程中异常，不就丢失了唤醒消息吗，所以异常要处理呀”）：带 `notify` 的一趟从出发起就记在 `data/longmove/notify_outbox.json` 里（armed，每 `outbox_beat_s`（15）秒写一次这一趟的最后状态），结束时变成要发的消息（pending），确认发出去才删掉。每条通知正文第二行是它的编号 `notice #<6 位>`：同一个编号的通知只算一次，重复的标题前有“[重发]”或“[补发]”。
  - 长途移动进程崩溃或被强制结束：控制台 5–30 秒内把它重新拉起，新进程在接受任何请求之前，把上次留下的 armed 记录发成一条 `longmove stopped: <to>` 通知（正文写明“长途移动进程异常结束，这一趟中断了”、最后一次心跳的时间和最后状态）；没确认发出的消息标题加“[补发]”再发一次。电脑重启：等控制台再打开时才发。记录从最后一次心跳（armed）或行程结束时起超过 `notify_outbox_max_s`（2 小时）就不再发，记 `notify_dropped`；正在发送的记录不会被删。格式不对的记录放到一边并记 `outbox_bad`，读不懂的文件改名为 `notify_outbox.bad-<时间>.json` 保留，都不影响服务启动。
  - 控制台退出：控制台结束长途移动以后（或者它本来就没在运行），outbox 里还有消息就另起一个独立进程 `python -m longmove outbox` 把它们发出去（控制台退出后它还在，做了什么记在 `logs/longmove.jsonl` 的 `outbox_command` 里）。它持有 `notify_outbox.lock`：同时只有一个在跑；服务启动时如果它还在发，最多等它 45 秒再读 outbox；超过 2 分钟的锁算失效（进程号可能已被重启后的别的进程占用）。服务在运行时这个命令什么都不做。
  - 发送失败分三种（`notify_failed` 的 `kind`）：`error`（Orca 没开等）过 `notify_retry_s`（60）秒再发，之后 120、240 秒……（最多 15 分钟），一共 `notify_tries`（6）次，还不行就记 `notify_gave_up`；`timeout`（orca 10 秒没回答，可能已经送到）：之后的重发标题都加“[重发]”，累计两轮出现超时就放弃（之后重启也不再补发）；`gone`（终端不存在）不再发给它，见下一条。orca 退出码 0 一律算送到。已经送到或放弃的部分（比如 cc）不会重发。因为别的原因放弃的记录留在 outbox 里，下次服务启动时再补发一次。带 `reply_to` 或 `cc` 时每一轮会多一封（回复和抄送各算一封）。
  - 通知对象不存在：出发时先用 `orca terminal show --terminal <handle> --json` 查一次 `notify.to`（和写成 handle 的 `cc`），每个最多 3 秒（两个依次查，最坏十几秒，算在 `wait_s` 里）；Orca 说没有这个终端（已关闭或写错），或者这个终端已经退出（列出来但 `orphaned` / 没有连接），就拒绝出发（400），什么都不动；查不了（Orca 没开、超时）就照常出发。2026-12-07 07:26 一趟写成了 `term_f7d20604-b194-…`（应为 `-b198-`），07:34 的结束通知 `terminal_not_found`，没人被叫醒。行程结束时如果对象已经不存在（`terminal_not_found` / `terminal_handle_stale`），这条通知转给 `orca_cc`（Supervisor），标题前加“[转发：<to> 不存在]”；转发失败会再转，直到送到或放弃，不会再发给不存在的对象。没有 `orca_cc`（或它就是 `to`）时直接放弃。`cc` 的终端不存在时 cc 放弃，主通知照常。
  - 一轮卡住：看门线程发现移动中超过 `tick_stall_s`（120）秒没有完成一轮（正在重新规划路线时 360 秒）就发一条 `longmove stalled: <to>`，每趟一条（对象不存在时转给 `orca_cc`；出错时过 `notify_retry_s` 再试一次，但这时行程已经恢复或结束就不再发；超时不重发），结果由下一轮记成 `notify`（how `stall`）；这一趟本身不受影响。
  - 一轮出错：这一趟照常停下并通知；停下本身也出错时直接结束这一趟（abort：先叫停主力和拾取者），通知照发。
  - 状态里 `notify` 的 `state` 是 armed / pending / sent / failed / gave_up，另有 `nid`、`tries`；outbox 写不进文件时状态里有 `outbox_error`（日志 `outbox_save_failed`，只记一次）。
- 执行者的兜底：start 带 `notify` 以后，执行者可以结束这一轮、等通知叫醒；同时留一个兜底，任选其一：在后台留一次 `wait?until=end`，或者到 `expected_arrival_at` + 60 秒还没收到通知时自己 `GET /api/longmove?brief=1` 看一次（通知可能发不出去：Orca 没开、handle 变了、控制台退出时被强制结束）。

### 战后拾取（2026-12-07）

用户 2026-12-07 经 Supervisor：“注意，打完怪，要loot”（本体 `wow:team:owen-five:rule:loot-after-every-fight:v1`）。执行者在行程中靠 notify 睡着，途中的战斗没人拾取，所以由长途移动来拾取。守护里没有战后拾取（decide/、common/ 里没有 loot 调用），不会重复。

- 时机：只在步行段（在码头等船、在飞行管理员旁边集合时打完不拾取：审查发现拾取把主力带离码头 28 码，船上不去）。打架或大撤退的暂停结束、平静 `calm_s` 秒以后：继续走的话，先照常休息，休息完再拾取（治疗这时没人要加血，不会被打断读条）；要交还执行者的话（撤退后停下、终点附近停下），先拾取再停下。主力 look 一次，列出队伍能拾取的尸体：死了、还没被拾取、这一趟还没拾过、有 `loot_owner`（或者没有归属但能拾取：自由拾取），离主力不超过 `loot_yd`（30）码，尸体 `loot_enemy_yd`（20）码内没有活着的敌对怪；刚大撤退过时这个距离是 `loot_enemy_retreat_yd`（40）码；活着的精英、稀有精英、首领按两倍距离算。
- 谁去拾取（沿用 `wow:rule:loot`）：尸体的 `loot_owner`（队伍拾取时任务物品也归他）；没有归属时由离尸体最近、没在吃喝、背包没满的人去。归属的人不在队伍里、死了、在吃喝或背包满了，就跳过并记下原因。
- 怎么拾取：从近到远一具一具来。拾取的人走到尸体上（治疗、法师的守护会把他们拉回主力 5 码内，所以他们去拾取时主力也一起走过去），到了 `loot_reach_yd`（4）码内就 loot。每具最多 `loot_corpse_s`（10）秒，一场战斗的拾取一共最多 `loot_max_s`（30）秒，然后重新规划、继续走。拾取中又打起来就停止拾取，打完再看一次；赶路不还手（hold）时有人被打，也停止拾取，接着走。拾取中这一趟停下或有人死了：先记 `loot_done`，正在走向尸体的拾取者停在原地，再停下。状态里 `wait_key` 是 `loot`。
- 背包满：loot 的回答里有 `bags_full`，或者 note 写着 bag full，就记 `bag_full`，这一趟后面归他的尸体都跳过，不丢弃、不卖任何东西。状态和简报里的 `bag_full` 列出这一趟背包满了的人。
- 记录：事件 `loot_scan`（找到哪些、跳过哪些和原因、这次用的敌人距离 `enemy_yd`）、`loot`（尸体、谁、`ok`、金币 `gold`、拿到的 `items`、留在尸体上的 `remaining`、`bag_full`、`master_loot`、失败原因 `error`）、`loot_done`（how：`done`、`loot_max_s 30 s`、`interrupted: fight` 之类、`attacked: <谁>`、`the move stopped`；`looted`、`failed`、`left`、`took_s`）。状态里的 `looted` 是这一趟拾取成功的尸体数（同一具只算一次），简报里只在大于 0 时出现；状态里 `loot` 说明这一趟开没开。
- 关掉：`longmove/config.json` 的 `loot` 设 0；或者 start 带 `"loot": false`，只对这一趟有效。
- 没做：需要掷骰（need / greed）的物品不在 loot 的回答里，长途移动看不到、不记、也不替任何人选；队长分配（master loot）的物品不分配，只记在 `loot` 事件的 `master_loot` 里；自由拾取时任务物品不会优先给最需要的人（拾取前不知道尸体里有什么），收集任务仍由执行者按任务名单拾取。

### 宿主 loot+（2026-12-09，`lootplus/`，设计 `docs/design-loot-plus-20261209.md`）

- 服务进程里多一个 `Looter`（`__main__.make_looter`，和 walker 共用同一个 `Live`：同一套会话、同一份每人调用间隔、同一个退避；建不起来只记一行 error，长途移动照常）。主循环在同一把锁里先 `walker.tick()` 再 `looter.tick()`，各自 try/except（`tick_both`）。退出时（`shutdown`，`main` 的 finally 就调它；Supervisor msg_50a4f69a2f1f：服务退出按 B 类）：先 `looter.stop("exit", halt=True)`（只停 loot+ 正在派去走的非主力，每人一次 `Live.call_now_once`：不受间隔限制、丢了回答不重发、不开新会话，一共约 1 秒，超了剩下的人放弃）→ 再 `stop_or_abort(walker, …)`（停主力；这时 loot+ 已经没有在跑的一轮，walker 自己的停止对 loot+ 照旧是 A 类）→ `flush_danger` / `flush_notify`。loot+ 的日志在 `logs/lootplus.jsonl`。
- `Live.call_now_once(member, tool, limit_s=None, **args)`：退出时停人用；只发一次，`limit_s` 给定时等锁最多这么久（拿不到抛 `Deferred("lock")`）、这个会话的超时（`collector.mcp.Client` 按每次 socket 操作读）这一次降到它、没有会话就不发（开会话本身要等它自己的超时）。
- `Live._enter` 拿到锁以后的 `pace_wait` 抛异常也会放锁。
- `lootplus/config.json` 的 `mode` 默认 `off`：loot+ 只写启动时一行 config，零调用，长途移动的一切和以前一样。
- **方式 2**（`longmove_delegate`，默认关）：开着并且 loot+ 的拾取实际是 live 时（`looter.delegating()`），`_loot_begin` 不再自己 look，先调 `looter.start_run("longmove", loot_yd, enemy_yd（撤退后 40）, max_s=loot_max_s)`。接受：walker 进入等待（wait key `loot`，"loot+ 拾取中"），每个 tick 看 `looter.run_done(run)`，结束了（`loot_done` 的 how 是 `lootplus: <how>`，带 `summary` 和 `looted`）或者自己计时满 `loot_max_s` + 5 秒（`looter.stop("longmove wait over")`，how `lootplus: wait_over`）就照常休息 / 停下 / 继续走。loot+ 捡到的尸体（`run_done` 的 `looted` id）算进这趟移动的 `looted`，之后的战后拾取也跳过它们。不接受：照旧自己捡，`loot_scan` 行带 `lootplus_refused: <原因>`。`start_run` / `run_done` 回的不是 dict：按拒绝（`error: … answer`）/ `error` 结果处理，移动照常。开关关着：`start_run` 根本不调，拾取逐个事件和以前一样（`tests/test_lootplus_host.py` 比对）。
- 等 loot+ 时 walker 的暂停分支判成 fight / retreat / transport：`looter.stop("longmove pause: <原因>")`（loot+ 零调用），walker 自己停主力照旧（`_halt_main`）；`stop` / `abort` / 出错的 `stop_or_abort`：`looter.stop("longmove stop")`；`Walker.start` 先 `looter.stop("longmove start")`（不停人）。
- HTTP：`/api/loot`、`/api/loot/run`、`/api/loot/hold`、`/api/loot/release` 转给 `lootplus/http.py`，Host / Origin / JSON 的检查和这里其他接口一样；`lootplus/http.py` 导入失败时长途移动照常，这几个接口回 503。

### 高等级怪：拒绝出发、路上停下（2026-12-08，`longmove/danger.py`）

Supervisor 2026-12-08（用户说以后由 Supervisor 来定）："终点或路线经过的怪比队伍主力高 5 级以上，就拒绝或绕开，比如 Deadwind Pass 的 56 级 Sky Shadow、Mor'Ladim 墓地"。起因：2026-12-07 18:31 Sky Shadow 打死坦克和治疗；2026-12-08 00:31 和 00:43 暮色森林墓地的 Mor'Ladim（35 级精英，队伍 28 级）两次团灭，撤退时身后只有 30–36 码轨迹，甩不掉。

**敌对 NPC 守卫不论等级都算、80 码**（Supervisor 2026-12-08，北京 18:15 / UTC 10:15：Hillsbrad 去 (268,-784) 的路上，Tarren Mill 的 55 级 Tarren Mill Deathguard（敌对阵营城镇的巡逻守卫，kind npc，roles 只有 gossip）打死 Owentank 和 Owenheal："敌对阵营城镇（Tarren Mill 这类）的守卫一律算危险，用更大的范围（例如 80 码）"；审查后又定："危险 NPC 只算守卫类，也就是敌对、而且除了 gossip 没有任何服务角色的。另外，其他敌对 NPC 照旧按比主力高 3 级算。80 码只在主力还在 80 码外时用"）。复盘：10:11:06 出发时记忆里没有它们（以前从没见过；固定 NPC 名录只收有服务角色的 NPC，守卫永远进不了名录），所以出发和规划路线都没拒；NPC 不在每轮的 look 里，只有宽视野（每轮轮到一个成员、只看最近 40 个实体）会把它们放进视野缓存。缓存 10:14:58.6 第一次有它们，长途移动每 15 秒读一次缓存，大约 10:15:13 才记下；longmove.jsonl 里一直正常 step 到 10:15:03，10:15:07 因大撤退暂停（之后走路检查不跑）。改法：`danger_guards_all`（1）时守卫（`danger.is_guard`：敌对 NPC，roles 只有 gossip 或者没有，比如 Deathguard [gossip]、Southshore Guard []）不论等级都算；任务 NPC、训练师、商人这类有服务角色的敌对 NPC 照旧按 `danger_levels_elite`（3 级）算（审查第 1 条：比主力低的 Deathstalker Lesh 25 级、影牙城堡里的 Deathstalker Vincent 21 级不该拦）。守卫的终点 / 后几段步行 / 规划路线 / 前方判断在主力离它还超过 `danger_npc_yd`（80 码）时用 80 码（和平常的 60 / 40 码取大的），主力已经在它 80 码内时用平常半径，和改之前一样（审查第 2、3 条：否则离它 41–80 码时一条穿过它的路线放行，而在城里往外走时视野检查按 80 码拦）。移动中每 `danger_sightings_moving_s`（3）秒读一次视野缓存，空闲时仍 15 秒，`start` 出发前先读一次（审查第 7 条，约 36 ms）。这三项对 10:15 那次的帮助有限：3 秒读一次最多早 12 秒知道，那时守卫多半已经在 55 对 29 级的仇恨范围里；真正的延迟在第一次被看到之前。采集那边的两项会让敌对 NPC 更早被看到：每个成员不打架时至少每 5 秒一次的只看 NPC 的 look（进视野缓存；已合入 main da47a0d，采集重启后生效），以及每轮 look 加上敌对 NPC（进记录的 `mobs`，长途移动每轮的视野检查就能看到；hostile-npc-mobs，2026-12-08，采集重启后生效）。记录里的敌对 NPC 要总是带 `kind: "npc"` 和 `roles` 列表（没有角色时是 `[]`），守卫才认得出来：`danger.roles_guard` 碰到没有 roles 列表的条目只看记忆里的守卫标记（`_seen_now` 给记忆认识的 NPC 补 kind 时也不带 roles，所以不能把缺的 roles 当成 `[]`）。第一次去一个从没见过的敌对城镇，看到之前仍然不知道；看到以后会记住，下次出发就拒绝。

**按种类分两条线**（Supervisor 2026-12-08 16:12）："精英、稀有、敌对 NPC 比主力高 3 级以上就拒绝或停下（Mor'Ladim、Samantha、Brumn 这类）；普通怪要高 7 级以上才拦"。起因：阿拉希高地遍地 30–35 级普通怪，五人组打它们没问题，34 级普通野兽 Highland Thrasher（主力 29 级，高 5 级）却让行程停了一次。精英、稀有、稀有精英、首领（look 的 `rank`）和敌对 NPC（视野缓存 / 固定 NPC 名录的 npc，记忆里记成 `npc`）用 `danger_levels_elite`（3），其余普通怪用 `danger_levels`（7）（`danger.Levels`）。

**友方主城里的稀有 / 精英怪只算 15 码内**（Supervisor 2026-12-08，msg_1c5743da3e30）："longmove 去 node:Stormwind 一直被拒，原因是 Sewer Beast（50 级稀有，运河水里的鳄鱼），离航点 57 码。它只在运河水里游，不上岸，挡住整座主城不合理 ... 游泳类、只在水里的怪（或者 swimming=true / 位置 z 在水面以下的），只在路线本身经过水的时候才算危险；或者在友方主城（Stormwind、Ironforge、Darnassus）范围内，稀有怪的半径缩小。你看哪种好就用哪种"。longmove.jsonl 里 12:36–13:01 四次 `danger_refused`：暴风城航点 (-8840.6, 489.7, 109.6)，Sewer Beast 在 (-8783.6, 487.4, 85.9)，平面 57 码（低 24 码，在运河水里），在 `danger_end_yd` 60 码内。选第二种，因为第一种没有数据：look 的实体、记录的 `mobs`、视野缓存都不说怪在不在游泳（`swimming` 只有成员自己的 status 有），path_plan 的路点不说经过哪里的水，也没有水面高度。做法（`danger.Capitals`）：稀有、精英、稀有精英、首领这几种**生物**（不是 NPC、不是守卫），在 `danger_capitals`（Stormwind City、Ironforge、Darnassus，status 的 zone 名字）里看到的位置，按 `danger_capital_yd`（15）码判断（和平常的 60 / 40 码取小的），终点、后几段步行、规划路线、走的时候的前方都一样；"主力已经在它范围里"也按 15 码算。敌对 NPC、守卫（80 码、不论等级）、普通怪（7 级线）照旧。位置的 zone 是"离它最近的那个成员当时的 status zone"：视野缓存本来就这样记（`collector/sightings.py`），记录的怪用它的 `nearest` 成员的 zone（`live.compose`）；记忆每个位置带上自己的 zone（`pts` 的第 5 项），同一只怪在城里和城外的位置各按各的半径算。只看怪的位置在不在主城，不看主力或终点在哪：从铁炉堡飞暴风城时主力在铁炉堡，终点的 zone 又没人知道。从航点走的路线经过它 15 码内（比如正好在它头顶的运河桥）照样拒绝 / 停下。今天 `danger.json` 里的 Sewer Beast 只有一个没有 zone 的位置，要在这个位置 25 码内再看到它（从视野缓存或记录）才会补上并写回文件；在 25 码外看到只会多一个带 zone 的位置，旧位置照旧按 60 码拒绝。所以**上线后第一趟去 node:Stormwind 多半还会被拒**，那一趟照今天的做法带 `ignore_danger: ["Sewer Beast"]`；落地后队伍在航点（离它 57 码）看到它，旧位置就补上了（两次看到隔了 6 小时都在同一个位置 25 码内）。不想带的话，上线时按种子脚本同样的时机（没有移动在走时）给那个位置补上第 5 项 `"Stormwind City"`，写完立刻只重启 longmove。同一只怪既有主城位置、又有别的位置（没有 zone 的旧位置、城外的位置）时，两组各自判断"主力在不在它范围内"：主力站在城里那个位置旁边、离另一个位置还超过半径时，经过另一个位置半径内的路线照样拒绝（比关掉主城规则时按整只怪判断更严，只会往严的方向偏）。

**只算 120 秒内见过的位置；看得到却不在就删；旧见闻只写进简报**（W-D，Supervisor msg_33f9aaf2a8cc 按记分卡定，msg_44d311798cf4 报的问题）。起因：2026-12-09 荆棘谷，40 级敌对 NPC Samantha Swifthoof 34 小时前（2026-12-08 02:43–03:42 UTC）留在记忆里的位置 (-11684.4, -228.1)、(-11687.7, -35.5)、(-11635.3, -259.7) 一直挡着去 Nesingwary (-11628.6, -54.6, 11.0) 的最短路线：13:13:43 和 13:17:22 UTC 两次"规划的路线上有高等级怪"（离 path_plan 路线 1 码的是 (-11684.4, -228.1)），13:19:08 一次 `danger_refused`（离终点 4 码的是 (-11635.3, -259.7)）。look 早就看不到她，舵手为此绕了 30 多分钟。以前位置没有时间限制，只有满了 `danger_points_max` 才挤掉最旧的，唯一失效的条件是主力升级。现在：

- **新鲜度**：出发时的检查（终点、不从主力出发的那几段步行）和规划后 path_plan 路线的检查，只用 `danger_fresh_s`（120）秒内真看到过的位置；更旧的位置当作不存在（也不算"主力已经在它范围里"）。守卫和种子名录里的精英 / 稀有怪例外（下一条）。走路时前方 `danger_ahead_yd`（100）码的检查用的是每轮的 look（记录的 `mobs`），不变；记忆里 30 秒内的 NPC 位置当成视野里的那部分，也不超过 `danger_fresh_s`，而且不会被"看得到却不在"删掉（修改轮，审查第 1 条）。13:19:08 那次按新规则照样拒绝，只是拦它的换成了 77 秒前（13:17:51）离终点 23 码的那个位置 (-11613.1, -273.8)；130 秒后再出发就放行。`POST /api/longmove/plan` 本来就不做危险检查，现在多了下面的简报和"出发会被拒"的预告。完整回到 W-D 之前要 `danger_fresh_s` 和 `danger_seen_yd` 都设 0（见下面"回滚"）。
- **守卫和种子名录里的精英 / 稀有怪不受 120 秒限制**（修改轮：审查第 2 条，Supervisor msg_fdda1f22866f 定守卫、msg_6a79c9cf5c7f 定种子、msg_2aa2bbba7b6f 定只限精英 / 稀有）：守卫（`guard` 为真的条目，也就是 `is_guard` / `danger_guards_all` 那一类，例如 Tarren Mill Deathguard）和种子补进来的精英、稀有、首领怪（条目带 `seed: true`、`rank` 是精英 / 稀有 / 稀有精英 / 首领，今天是 Mor'Ladim 和 Ursol'lok），见过的每个位置不论多久以前都照样拒绝出发、让规划的路线停下：守卫站岗不走，名录又不收守卫（缓存 10 分钟就忘），`danger.json` 是岗位唯一的长期记忆；种子怪是日志里打出来的危险点。它们不进简报（永远不算"旧"）；靠旧位置拦下时，拒绝 / 停下的文字多一句，例如"在 [400.0, 30.0, 0.0] 附近，离路线 30 码（10 分钟前见过；守卫看到过就一直拦）"，种子怪写"种子名录里的精英 / 稀有怪看到过就一直拦"，命中项带 `always: "guard"` / `"seed"`。"看得到却不在就删"照样适用：有人看得到那里却没看到，照删。其余的怪（Samantha 这类会走动的普通敌对 NPC、记录里学到的生物，以及种子名录里的普通怪 Plains Creeper、Highland Strider、Sky Shadow：它们在 Arathi 到处都是，一直拦会把路全堵死；走路时实时的 look 照样会拦）照 120 秒。普通种子怪照样带 `seed: true`，只是 `always` 为空。`GET /api/longmove/danger` 的每只怪多了 `seed` 和 `always`，这两类的 `fresh_places` 等于全部位置。
- **简报**：因为太旧而不再拦的怪，每只一句写进规划结果的 `warnings`，同时列在 `danger_old`（`name`、`level`、`at`、`yd`、`seen_t`、`ago_s`、`where`、`text`）里，例如"终点附近：3 分钟前在这附近见过 Samantha Swifthoof（40 级），现在不挡路（在 [-11613.1, -273.8, 39.7] 附近，离路线 23 码；只有 120 秒内见过的位置才拦，守卫和种子名录里的精英 / 稀有怪除外）"。规划结果指 `POST /api/longmove/plan` 的回答（从主力出发时）和 start 回答里的 `plan`（start 读完视野缓存后重算，替换规划时那几句）；start 被拒时，回答本身也带 `warnings` 和 `danger_old`（只列别的怪）。哪些怪写：按出发检查同样的终点和步行直线判断（从主力出发那段也用直线，因为这时还没有 path_plan 路线），本来会拦的才写；报的是按拦路规则（`APPROACH_YD`、`LOCAL_YD`、主城半径）本来会算的那些位置里最近一次被看到的那个和多久以前（修改轮，审查第 7 条：以前在半径内挑最新的，可能报一个本来不算的位置）；还有新鲜位置在拦的怪不写"不挡路"。走路时 path_plan 路线经过的旧位置也一样：每趟每只最多一句，追加到状态的 `warnings`，记一行 `danger_old` 事件。简报不改是否出发、是否停下。规划时的简报用规划读的那份 view，不再多读一次（审查第 5 条：以前多一次 `GET /api/party`）；HTTP 那边规划在服务的锁外，所以读记忆时拿 `danger_lock`（记忆的写入也拿它：每轮学习、start 前读视野缓存；`GET /api/longmove/danger` 读时也拿）。
- **`POST /api/longmove/plan` 预告"出发会被拒"**（修改轮，Supervisor msg_fdda1f22866f）：从主力出发的规划，按现在的危险记忆做一遍出发时的检查（终点、不从主力出发的步行；带规划请求里的 `ignore_danger`，和 start 一样的写法，名单里的怪不算"会被拒"、也不进简报（Supervisor msg_2aa2bbba7b6f）；没有 `stop_short_yd`），会被拒时在 `warnings` 最前面（路线自己的提示和旧见闻之前）加一句"按现在的危险记忆，出发会被拒（终点附近有高等级怪：…；交回给执行者：…）"，同时带 `would_refuse`（`text`、`danger`：和拒绝时的 `danger` 一样）。不会被拒、但从主力出发的那段步行按直线（和简报一样，这时还没有 path_plan 路线）`danger_path_yd` 码内有现在算数的位置（`danger_fresh_s` 内见过的，守卫和种子名录里的精英 / 稀有怪不论多久）时，`warnings` 最前面是"出发后第一段路会停下（按现在的危险记忆、按直线判断，出发后按 path_plan 的路线再判断：第 1 段步行路线上有高等级怪：…）"，同时带 `would_stop`（`text`、`danger`）（复审 review-danger-fresh-followup-20261209 低 2 选 a：以前这段路上 30 秒前见过的 Samantha、10 分钟前见过的守卫岗位，plan 回答里预告和简报都没有，start 成功后第一次 path_plan 就停下）；会被拒时不写这一句（出发都出不了）。只预告，不改规划结果；start 时重新判断（先读视野缓存），start 回答里的 `plan` 去掉这两句。start 自己的规划、走路中的重新规划不写这两句。
- **看得到却不在就删**：记忆每次学习时（空闲每 2 秒，移动中每轮），记录不超过 `snapshot_max_age_s`（5 秒）旧的前提下，一个这一轮 look 读到了（记录里他的 `ok`）、没有满 40 个实体（`look_full` 为 false）、活着、没在飞的队员，离记忆里某个位置 `danger_seen_yd`（60）码内（三维距离；也不超过记录的 `range_yd`），而这一轮记录的 `mobs` 里没有这个名字的怪（不分大小写），这一轮以前看到的这个位置就删掉，每个位置记一行 `danger_dropped`（`name`、`map`、`at`、`seen_t`、`age_s`、`by` 谁看的、`by_yd` 多远、`again_s` 离上次在这里删点多少秒，第一次为 null）。敌对 NPC 30 秒内（走路时当成视野里的那段，`danger_fresh_s` 更短时取它）见过的位置不删（修改轮，审查第 1 条：NPC-only look 2 秒前看到 Samantha 在前方 50 码的石头后面，每轮 look 看不到她，Owenblade 的 look 没满、离她 60 码内；以前这个位置当轮就删，前方检查不再为她停下，现在照样停下）。删掉的位置记成这只怪的 `gone`（存进文件，最多 `danger_points_max` 个，`danger_merge_yd` 内合并成一个）：视野缓存或固定 NPC 名录里同一位置、时间早于那一轮的记录不再被记回来（Samantha 有任务，是名录里的 NPC，名录一直留着她 6 个旧位置，每 3 / 15 秒读一次）；那一轮或之后又在那里看到她，照常记回来。`look_full` 只有采集器的 `loot_window_s` 大于 0 时才写进记录（现在是 90）；没有这一项时，任何人的 look 都不用来删位置。
- **只有 NPC-only look 看得到的 NPC 不反复"记回再删"**（修改轮，审查第 4 条）：以前缓存每读一次（移动中 3 秒、空闲 15 秒），就把她比删点更新的见闻记回来，同一轮又删掉，每次一行 `danger_dropped`。现在靠两层：一是上面的 30 秒保留，NPC-only look 每个人至少每三轮看一次 NPC（约 5 秒），只要还看得到她，她的位置就一直新鲜、不删；二是只有间隔很久才被 NPC-only look 看到一次的 NPC，每次新见闻照样记回（是真信息，走路时的前方检查要用）、30 秒后删掉，但同一个位置离上次删点不到 `DANGER_DROP_QUIET_S`（300 秒）的删点不再记 `danger_dropped`（照样删、照样更新 `gone` 的时间）。没选"墓碑在同一来源里多久内不再记回"：那样她真回来时，只有 NPC-only look 看得到的那段时间里记忆没有她，走路时的前方检查就看不见她，正是第 1 条的口子。也没选"删点只针对每轮 look 能看到的范围"：删点本来就只用离队员 60 码内、不超过 `range_yd` 的每轮 look；两种 look 都是服务器的视线过滤，分不出她是"每轮 look 看不到"还是"真不在"。
- **回滚**：`danger_fresh_s` 和 `danger_seen_yd` **两项都设 0** 才完整回到 W-D 之前：`danger_fresh_s` 0 让每个位置都拦（没有简报），`danger_seen_yd` 0 不再删点，学习时也不再看 `gone`（墓碑留在文件里，不用；再把 `danger_seen_yd` 设回来又会用）。只设 `danger_fresh_s` 0 时，墓碑照样挡住名录 / 缓存里更早的见闻。`POST /api/longmove/plan` 的"出发会被拒"预告和这两项无关，只有危险检查整个关掉（三个 `danger_levels*` 都 0）时才没有；它只是文字。
- **60 码的理由**：大陆上 look 大约能看 100 码，记录的 `mobs` 也只收离某个队员 `range_yd`（100）码内的怪，所以上限定为 100。look 有视线过滤，越远越容易被山坡、建筑挡住，60 码内没看到更可能是真不在。60 也等于出发时终点的半径 `danger_end_yd`。代价：她在 60 码内但被挡住视线时，这个位置照样会被删掉，下次有人看到她才记回来，这期间只靠走路时每轮的 look。一个人 look 满 40 只影响他自己：别人没满的 look 照样算数（每个人只为自己看到的范围作证）。

- **记住**：每份采集记录里的敌对怪（`mobs`，五个人看到的合集），以及从视野缓存和固定 NPC 名录（空闲时每 15 秒，移动中每 3 秒，出发前一次）（`/api/sightings`，`atlas=1`）读到的、能攻击的敌对怪和敌对 NPC（Supervisor 2026-12-08：荆棘谷路边的 Samantha Swifthoof，40 级部落 NPC，北京 11:30–11:45 打死 Owentank 一次、Owenheal 两次；NPC 不在每轮的 look 里，记录的 `mobs` 没有她；2026-12-08 起视线内的敌对 NPC 进了记录的 `mobs`，带 `kind: "npc"` 和 `roles`。每个位置带着看到它时的 zone（离它最近的成员的 status zone；以前记的位置没有，下次看到时补上），主城规则用它（见上）），比主力高到它那一类的线（普通怪 `danger_levels` 7 级，精英 / 稀有 / 首领 / 敌对 NPC `danger_levels_elite` 3 级，守卫不论等级）的，按地图和名字记进 `data/longmove/danger.json`，没在移动时也记（每 2 秒看一次）。每只最多记 `danger_points_max`（20）个位置，相距至少 `danger_merge_yd`（25）码，巡逻的怪会留下一串位置；超出时丢掉最久没见的位置（只有 `danger_fresh_s` 内见过的位置拦路，有人看得到却没看到的位置会删掉，见上面 W-D）。重启不丢：文件最多每 30 秒写一次，服务退出时再写一次。判断时按主力**现在**的等级比：队伍升级以后，低于那条线的怪就不算了。文件读不懂时先复制成 `danger.bad-<时间>.json`、记一条 `danger_error`，再从空记忆开始，服务照常启动。
- **出发时**（`start`）：终点（带 `stop_short_yd` 时是真正停下的那个点）`danger_end_yd`（60）码内、或者不从主力出发的那几段步行（起点到终点的直线）`danger_path_yd`（40）码内有记住的这种怪（`danger_fresh_s` 内见过的位置），就不出发，回答 `{"ok": false, "error": "没有出发：终点附近有高等级怪：Mor'Ladim（35 级精英，比主力 Owentank 高 7 级），在 [...] 附近，离路线 22 码；…", "danger": [...]}`，记一条 `danger_refused` 事件。从主力出发的那段不看直线，看它的 path_plan 路线（下一条），在发出第一步之前。
- **规划后**：每次 path_plan 给出路线，路线 `danger_path_yd` 码内有记住的（`danger_fresh_s` 内见过的位置）或视野里的这种怪，就停下交回（stop 原因"规划的路线上有高等级怪：…"）；更旧的位置只进简报（见上面 W-D）。
- **走的时候**：每一轮看视野里的这种怪，前方 `danger_ahead_yd`（100）码路线的 `danger_path_yd` 码内有一只，就让主力停在原地、交回（"前方有高等级怪：…，离路线 N 码、离主力 M 码"）。打架、撤退、拾取、坐车、飞行时不看（这些时候不走路）；赶路不还手（hold）时停下，等于就地开打。
- **只算往它那边走的**（按怪判断，`danger.APPROACH_YD` 5 码）：主力离这只怪的每个位置都超过半径时，路线进到某个位置的半径内才算（这本身就是往它那边走），身后的怪不算；主力已经在它某个位置的半径内（比如团灭复活后还在 Mor'Ladim 的巡逻区里），就只看终点：终点比主力现在更靠近它才算，往哪个方向走出去都可以（审查 2026-12-08 第 1 条：原来按位置判断，从 00:31 的战斗点往 16 个方向走全被拒绝）。守卫在主力离它超过 80 码时用 80 码当半径，进到 80 码内就用平常半径；按每个位置分别算（同一个名字记着好几只守卫的位置：主力离其中一个不到 80 码，离得远的那几个仍用 80 码；复审 2026-12-08）。距离都按平面 (x, y) 算。
- **执行者确定要去**：start 带 `"ignore_danger": ["Mor'Ladim"]`（名字，不分大小写，最多 10 个），这一趟不为记住的这些怪拒绝或停下；它出现在视野里、在前方路线上时照样停下，除非同时带 `"ignore_danger_in_view": true`（审查第 2 条：一个名字不该把正朝队伍走来的那只也放过去）。
- **查看**：`GET /api/longmove/danger` 的 `levels` 是 `{normal, elite_rare_npc, every_hostile_guard}`（两条线和守卫开关），`npc_yd` 是守卫用的范围，`capital` 是 `{yd, zones}`（主城半径和友方主城），`fresh_s` / `seen_yd` 是 W-D 的两个设置，列出记住的怪：地图、名字、等级、`rank`、`npc`（是不是敌对 NPC）、`guard`（是不是守卫）、`counts_now`（按它那一类的线、对主力现在的等级算不算）、记了几个位置（`places`；其中 `danger_fresh_s` 内见过、现在拦路的 `fresh_places`；被看得到却不在删掉的 `gone_places`）、`zone`（最近一个位置是在哪个 zone 看到的，不知道时 null）、`capital_places`（有几个位置按主城半径算）、最后在哪、什么时候看到。状态和 stop 事件里的 `danger {where: start / path / ahead, hits}` 说明这次为什么拒绝或停下；按主城半径算的那条带 `zone` 和 `capital_yd`，文字里写"主城 Stormwind City 里只算 15 码内"。
- **初始数据**：`python scripts/seed_longmove_danger.py` 从 module 2 的日志（每次撤退开始都记着怪的等级和位置）补进记忆，已有的记录保留。要在主目录跑，而且不能有新版服务在跑：8772 的新版回答 `/api/longmove/danger` 时脚本拒绝写（`--force` 强写）；没有这个接口的旧版（回 404）不读写这个文件，可以写。写文件用临时文件再替换。线上 `danger.json` 已经有 2026-12-08 跑出来的种子，**这次上线不用跑种子**，上线顺序是：合入 → 等没有移动在走 → 只重启 longmove（控制台停掉 longmove 后 5 秒内就会再启动它）。以后真要重跑：只给这次运行新建的条目和种子名录 `danger.SEED_NAMES` 的名字打 `seed`，文件里已有的条目（走路时学到的、上一次种子补进的）不打（复审 review-danger-fresh-followup-20261209 低 1：以前重跑会给碰到的每个条目打 `seed`，走路时学到的 38 级精英 Boulderfist Mauler 就会变成"见过就一直拦"）；脚本最后列出从此"见过就一直拦"的怪。2026-12-08 的日志里有 Mor'Ladim（8 个位置）、Sky Shadow（56）、Plains Creeper（33）、Highland Strider（31）、Ursol'lok（31，稀有）。种子补进的条目带 `seed: true`（脚本写，存进文件），其中精英 / 稀有 / 首领不受 `danger_fresh_s` 限制，见过就一直拦（修改轮，Supervisor msg_6a79c9cf5c7f、msg_2aa2bbba7b6f；见上面 W-D），普通的照 120 秒；这个标记以前没有，旧文件读进来时按种子名录 `danger.SEED_NAMES`（上面这五个名字，不分大小写、不分地图）补上，之后学到的同名新条目也带上。名录是照这里 2026-12-08 那次的输出写的：上线前请对一下线上 `danger.json` 里种子补进的名字，有出入就改 `SEED_NAMES`。
- **做不到的**："绕开"。path_plan 不能避开一片区域，所以只能拒绝或停下，由执行者换路线或换目标。视野外、从没见过的怪也拦不住。主力已经在一只怪的范围里时，它附近（`danger.LOCAL_YD` 120 码内）的那几个位置只看终点：路线从这里穿过它的巡逻区走到另一头，记忆不拦，只靠走的时候的视野检查（复审 2026-12-08 写明的代价）。"只在水里的怪只在路线经过水时才算"做不到：没有怪在不在水里、路线经不经过水的数据（见上面主城那段）。主城规则只看怪被看到时最近成员的 zone：一只在城墙外、被城里成员看到的稀有怪也按 15 码算（三座主城外面的 Elwynn、Dun Morogh、Teldrassil 的稀有 / 精英怪只有十来级，比如 Hogger，对现在 29 级的主力够不上线）。这个 zone 取自成员最近一次读到的 status，也可能是错的（名录里有两个铁炉堡城里的 NPC 标成了 Dun Morogh，这种偏严）；status 超过 10 秒（`live.ZONE_MAX_AGE_S`）没更新时，记录里的怪不带 zone，按平常半径算。
- **走的时候也看 NPC**：记录的 `mobs` 只有谁的每轮 look 现在看得见的敌对 NPC（2026-12-08 起；以前一个都没有），被墙挡住的不在里面。所以走的时候还把记忆里最近 30 秒内见过的 NPC 位置（视野缓存空闲时每 15 秒、移动中每 3 秒带来）当成视野里的怪一起看，视野里有没有同名的 NPC 都一样算。守卫成群同名，靠名字（审查 hostile-npc-mobs 2026-12-08 第 1 条：视野里一只 Tarren Mill Deathguard 让前方另一只的记忆位置失效）或者"视野里那只走得到"（复审第 1 条：离另一只的位置 50 码、那个位置 9 秒以后就不算了）都分不清是不是同一只。代价和 2026-12-08 之前一样（那时视图里根本没有 NPC）：视野里那只自己 30 秒内的旧位置也算，可能多停一次。和以前只有一处不同（第二次复审第 2 条）：记录把一只记忆里认识的 NPC 报成 creature 时，以前它同名的记忆位置不算，现在照算，只会多停、不会少停。
- 关掉：`longmove/config.json` 的 `danger_levels` 设 0 只关普通怪，`danger_levels_elite` 设 0 只关精英 / 稀有 / 首领 / 敌对 NPC，`danger_guards_all` 设 0 守卫回到敌对 NPC 的 3 级线；三个都设 0 整个检查关掉。`danger_capital_yd` 设 0 或 `danger_capitals` 设 `[]`：主城里也按平常半径算。

`walk_only`：不管 route 怎么规划，都从主力现在的位置直接走过去（一次 path_plan 验证；没走到终点就走到 path_plan 停下的地方停下）。另外，从主力出发的规划里，如果 route 选了坐车 / 飞、而步行加起来超过直线距离的 `detour_ratio`（1.5）倍，长途移动会从主力直接 path_plan 一次终点：complete 而且比 route 的步行短，就改成直接步行；partial 但停在离终点不到直线 `direct_partial_left`（35%）的地方（服务器单次寻路走不完长路），就改成两段：先走到它停下的地方，再从那里规划剩下的（回答里 `direct.used`，warnings 说明）；否则保留 route 的路线，warnings 里写“绕路可疑”和 path_plan 停在哪。实地报告 7（2026-12-07 00:57）：从 Abercrombie 去暗月镇，route 给了“步行 4,421 码到 Nethergarde Keep 再飞”，原因是 route 把一次没走到终点的 path_plan（partial，差 230 码）记成了不可达，而且这条结论在 `data/route/verify_cache.json` 里会挡住整片区域；直接步行约 1,600 码。

只飞五个人都开过的飞行点（`known_nodes_only` 1，实地报告 8）：规划只用 `nodes.json` 里五个人都记着开过的航点（在飞行管理员旁边 flight_map 学到的，或用 `POST /api/longmove/nodes` 告诉它的），再加出发点 `depart_new_yd`（600）码内的飞行管理员（到了用 flight_map 就开了），减去 `avoid`；`plan` / `start` 的 `allow: [...]` 只对这一次加上几个航点。没记过的航点一律当作没开过（默认拒绝）：2026-12-07 02:58 从暗月镇去 Astranaar，旧做法规划了飞藏宝海湾、坐船到棘齿城、再飞 Talrendis Point，这三个五个人都没开过。状态里 `known_nodes` 是现在能飞的航点。
| `POST /api/longmove/stop` | 停止：回答 `phase: stopping`，下一轮（1 秒内）生效，主力停在原地 |

POST 必须是 `Content-Type: application/json`，而且只能来自没有 Origin 的程序（执行者、脚本）或这个服务自己的页面；每个请求的 Host 必须是 `127.0.0.1:<端口>` 或 `localhost:<端口>`：浏览器里别的网页不能让角色动，也读不到状态。状态和停止不等正在进行的一轮（那一轮可能在等游戏回答）；出发先规划（要几秒），规划完才提交。

## 怎么走

```mermaid
flowchart TD
    S["出发：route 规划（从主力到目的地）\n法师在喝水 / 脱战蓝 < 40%：先等它（rest_start，最多 120 秒）"] --> G{"下一段是什么"}
    G -- 步行 --> P["主力 path_plan 到这一段终点"]
    P --> Q{"path_plan 结果"}
    Q -- "complete / truncated" --> M["主力 move_to 沿路点往前 40 码（游泳时 8 码，高度不低于水面下 1 码）\n骑士、盗贼跟随主力（治疗、法师由守护自己跟）"]
    Q -- "partial（到不了终点）/ portal / no_path / too_long" --> H["走到能到的地方，停下交回给执行者"]
    M --> C{"每秒检查"}
    C -- "队伍在打（travel 是 released / fight，或有人在战斗而不是 hold）" --> F["不发命令，守护去打，等打完\n打完 3 秒后休息：有人血 < 70% 或治疗蓝 < 60%，或法师在喝水 / 脱战蓝 < 40%，最多 120 秒\n最后一段离终点 100 码内打过：打完就停下交还"]
    F --> P
    C -- "有人离主力 > 30 码" --> W["主力停下等他；等 40 秒还不来就停下"]
    C -- "有人在水里、呼吸条在掉（主力自己也算）" --> WA["主力原地停下等他浮上来，不给他发 follow；75 秒还没好就停下交回"]
    WA --> C
    C -- "这一轮有人读不到 / 数据不新鲜" --> U["这一轮不发命令；读不到超过 5 秒、数据断了超过 25 秒就停下"]
    U --> C
    W --> C
    C -- "6 秒走不到 2 码，或 15 秒没沿路线前进（来回走）" --> K["卡住：重新 path_plan；第 3 次停下"]
    K --> P
    C -- "到了这一段终点" --> G
    C -- "继续" --> M
    G -- 飞行 --> A["视野里找主力 40 码内的飞行管理员\n五人走到它旁边；有人在战斗就等（hold 也等）"]
    A --> B{"五人的 flight_map 里都有目的地航点吗"}
    B -- 有 --> Y["五人各自 fly，等全部起飞、全部落地"] --> G
    B -- "有人没有" --> N["谁都不飞，停下说明是谁"]
    G -- 矿道地铁 --> TR["五人走进入口（进地铁地图）→ 站台\n车停靠、还有 6 秒以上才开、五人都在车旁：同一轮全部上车"]
    TR --> TR2["每秒看车：在远处那站停靠了，同一轮全部下车\n走进这一站的出口（回到大陆地图）"] --> G
    G -- 坐船 --> SH["五人站在等船点（码头点往回 40 码，岸上）；船停在码头 60 码内、还有 10 秒以上才开：同一轮全部 board_transport 上船"]
    SH --> SH2["船停靠在目的码头 80 码内：同一轮全部下船"] --> G
    TR -- "车开走时有人没上去" --> SP["停下，标出队伍分开了（split）"]
    G -- "电梯 / 传送门 / 炉石" --> X["停下，给出这一段的做法，交回给执行者"]
    G -- 没有了 --> E["到达"]
```

要点：

- **赶路不还手照旧**：路上被打，module 2 判成 hold（血都在 50% 以上、怪少、没有精英）时继续走，这就是 hold 的用途；判成 released / fight 时不再发命令，守护去打。被打时 module 2 还说 travelling（它晚一轮），2 秒（`hold_grace_s`）内什么都不发，等它判。2 秒后还没判成 hold、主力自己也没在打，就让主力停在原地。
- **飞行前不看 hold**：战斗中坐不了飞行点，有人在战斗就等，免得先飞的人走了、后面的人留在怪旁边。
- **一次只给主力一个 move_to**，最多 40 码远：打起来时主力不会一口气跑出 150 码（服务器 move_to 一次最多走约 150 码）。每轮每人最多一个移动命令；飞行那一轮给每人各发一次 flight_map 和 fly。
- **跟随**：骑士和盗贼离主力超过 8 码就发一次 follow（每人最多 5 秒一次）。治疗和法师的守护自己会跟随主力，这里不给它们发 follow（会打断它们脱战时的读条）。
- **停下**：任何原因停止（死人、换主力、掉队、卡住、调用失败、停止请求），只要不在天上，都让主力停在原地（没有新数据时用最后知道的位置）。
- **数据**：采集某一轮读不到某人（look 偶尔超时），这一轮不发命令，连续 5 秒读不到才停；快照或 module 2 的输出不新鲜，等待，超过 25 秒就停（模块被停了，不会等它回来又自己走）。
- **服务器忙**（2026-12-07 12:49–12:58 UTC，游戏服务器每 3–8 秒拒绝一次调用，每次 1–2.5 秒："ERR server busy"，或 sidecar 的 "Too many open files"；以前一次被拒的 move_to 就让整趟停在离终点 116 码处）：只有"一次失败就会停掉整趟"的三种调用会等：主力的步进 move_to、步行的 path_plan、飞行点的 flight_map。被拒后等 1、2、3 秒各重发一次，四次都被拒才和以前一样停下；每次等待记一条 call_busy（在 GET /api/longmove 的 events 里），状态和简报里的 `busy_retries` 是这一趟等了几次（简报里为 0 时省掉）。请求停止以后（控制台退出时也是先请求停止）不再等：正在进行的等待在 0.25 秒内结束，这次调用不再重发，停止原因仍然是"停止（请求）"。flight_map 等过之后，这一轮不起飞，下一轮按新的读数（有没有请求停止、有没有人在战斗、是不是都在飞行管理员旁边）再起飞，不重复问 flight_map。其余调用都只发一次：坐车 / 坐船时给每个人发的 move_to、飞行点集合、战后拾取、follow（过 `follow_every_s` 秒会再发）、停下用的 move_to。原因是这些循环本来就容忍失败、几秒后再发，在里面等几秒会让排在后面的人收到按旧视图算出的命令（地铁换图后收到另一张地图的坐标）。fly、board_transport、leave_transport、loot 不重发：命令可能已经执行了。等待期间主力还在走向上一个步进点，重发的那一步是按等待之前的位置算的，最多晚约 6 秒（重新规划时约 13 秒），这期间开始的战斗要等下一轮才暂停。单独的 "sidecar transport error"（sidecar 断线、超时）不算忙。限流中走到飞行或上车时，第二个人以后的 fly / board_transport 被拒仍然会分队。采集器退避时只在 3 秒后重发一次，见下面"跟着采集器退避"。
- **有人在水下缺氧**（2026-12-09，W5，Supervisor msg_9405d7109706 / msg_f6a3591e5bf6）：步行段里，有人在水里、呼吸条在掉（快照里的 `breath`，`state` 是 `draining`），主力自己也算，离主力多远都算，主力就原地停下（和等掉队的人一样发一次停下主力的 move_to），不再发新的一步，也不 path_plan；状态 `wait_key: water`，`wait` 写"等人浮上来：Owenheal 在水下（离主力 8 码，剩约 20 秒气）"，主力自己是"Owentank 在水下（主力自己，…）"（几个人都列出来，气最少的在前），开始时记一条 `wait` 事件。等到没人缺氧（呼吸条在回或没了）记一条 `resume`（`key: water`、`after_s`），接着走；等了 `water_max_s`（75 秒）还没好就照常停下交回执行者，原因里写谁在水下、等了多久。缺氧的人（骑士、盗贼）这期间也不发 follow：他的守护先停跟随再上浮（`decide/trees/breath.py` W1），这边的 follow 会把他拉回水下。来由：2026-12-09 12:10:36 希尔斯布莱德，这一趟从 (-780, -280, 20) 出发去 (-780, -340)，Owenheal、Owenfrost 在 8 码外水下、只剩 20 秒气，主力照走，走到 33 码才以 `group` 停下，两人淹死。Supervisor 第一版的条件是"离主力 > 5 码"；13:05–13:07 杜斯伍德那次五人都在主力 2 码内、主力自己也在掉气，长途移动沿河底一步步往前发（步进点 z 13–17，水面约 20），13:06:19 守护把人浮上去以后又带下去，有 5 码条件这一条一次都不会生效，所以改成谁缺氧都停（msg_f6a3591e5bf6："有人呼吸在掉时主力原地停下等、不再发新的一步"）。呼吸恢复后马上接着走，步进点仍按 path_plan 的检查点（可能在水底）。只看步行段；飞行集合、坐车坐船时不看。
  审查 `reviews/review-breath-w1-w5-20261209.md` 之后的修改轮：
  - **主力自己缺氧时回到它最后能呼吸的点**（第 3 条）：长途移动每一轮记下主力"不在游泳或呼吸条没在掉"时的位置（按 status 读到的时间取那时的位置：status 比位置旧，入水一步时读到的还是"没有呼吸条"；`AIR_TRACK_S` 10 秒内的位置）。主力自己缺氧时不再原地停在水里，而是 move_to 回到那个点（同一张地图、离现在 2 码以上、`water_air_yd` 40 码以内；否则原地停），`halt` 事件带 `air: true`、`frm`、`yd`，等待原因后面写"主力回到最后能呼吸的点 (x, y, z)"。别人缺氧、主力能呼吸时照旧原地停。来由：3f4d9e6 把主力和全队停在水下，所有人要等各自守护的 W3 在剩 30 秒时才浮；测试里的杜斯伍德河道（守护上浮用替身，剩 30 秒时浮到水面）停 21 次、每次约 32 秒、有人缺氧 671 秒、731 秒才到。
  - **同一处第二次潜到水下就停**（同一条）：主力回到能呼吸的点以后接着走，步进点还在河底，会再潜下去，来回不停（不加这一条时上面的河道 900 秒里来回 179 次、一步没前进）。所以主力自己缺氧时记一次 `dive` 事件（`n` 第几次、`air`）；离上一次不到 `stuck_reset_yd`（20 码）就算同一处，到 `water_dives_max`（2）次就回到最后能呼吸的点停下、交回执行者："主力第 2 次在 (x, y, z) 附近潜到水下没气（这段路线在水下，长途移动走不过去），回到最后能呼吸的点 (x, y, z) 停下，交回执行者"。同一条河道（测试 `WaterDuskwood`，`dk_cycle`）现在 11 秒停下，两次停下都回到能呼吸的点，有人缺氧的只有 5 秒、等水 3 秒，没有人要等守护上浮。
  - **等水时谁都不发 follow**（W6a 审查转来的 (a)）：缺氧的人本来就不发；能呼吸的骑士、盗贼这时也不发，跟随一个在水下的主力会把他们带下去；等水结束再照常发。
  - **刚浮上来的人先不 follow**（第 2 条）：骑士、盗贼缺氧过，直到他的 status 说不在水里、而且呼吸条没了或满了，都不给他发 follow。结束条件和守护 `breath.surfaced_lately` 相同；开始条件比守护宽：守护要 `A_breath` 接手过（发了 stop_follow）才等，这边只要读到过一次他缺氧（新鲜的 status 说在水里、呼吸条在掉）就等（复审 `reviews/review-breath-w1-w5-followup-20261209.md` 低 3）。status 不新鲜时这两样都不算（不开始、也不结束）。这期间他离主力超过 `follow_yd`、主力的 status 说能呼吸时，发 move_to 到主力站的位置（`air_walk` 事件），和守护的脱战跟随一样：主力离上一次发的点超过 4 码（`AIR_WALK_YD`）或过了 2 秒（`AIR_WALK_S`）就重发，同守护 `go()` 的 4 码 / 1.5 秒（复审低 3：以前每 `follow_every_s`（5 秒）才发一次，全队在水面游 40 秒时他落后到 35 码、超过 `group_yd`，主力停下等他 4 次；现在最多落后 15 码，不用等）。出水时记一条 `air_ok`。
  - **计时**（第 4、5 条）：打架、休息、数据断了以后，等水的计时从头算（和等掉队一样），不再把打架的时间算进 `water_max_s`；等水一开始，等掉队的计时就清掉，等水结束后有人还掉队才重新开始算，不再把等水的时间算进 `straggle_max_s`。潜水次数不跟着从头算（复审低 1）：主力第一次等水时数据断一轮、某人读不到一轮或打一小架，恢复后主力还缺氧，仍是同一次潜水，不再记一次 `dive`（以前这样就记成第 2 次，整趟以"这段路线在水下"停下：本来 62 秒走到的路 8 秒停下）；但新的这次等水一开始，按主力现在的位置再发一次往上的停下（有水面线就到水面线，否则回到最后能呼吸的点，都没有就原地停），等待原因照实写（批准后复审 `reviews/review-breath-w1-w5-postapproval-20261209.md` 低 1：打架暂停会把没被打的主力原地停在水里，以前恢复后什么都不发，等待原因却写"主力回到最后能呼吸的点"，探针里等满 75 秒停下；现在 68 秒到达）。没人缺氧以后（等水正常结束，或者恢复时已经没人缺氧），而且主力自己的 status 是新鲜的、说它能呼吸，主力再缺氧才是新的一次（低 2：主力自己的 status 旧了一轮时不知道它有没有气，以前这一轮就算"没人缺氧"、清掉了记数，下一轮又记成第 2 次，8 秒停下；现在 63 秒到达）。
  - **不用旧的 status**（第 7 条）：`live.member_view` 带上 `status_age_s`；status 年龄加上快照本身的年龄超过 `water_status_max_s`（10 秒，和守护 `breath.STALE_S` 一样）就不知道他有没有气：不算缺氧、也不当成能呼吸的点；从来没读到 status 的也一样。
- **游泳时按水面走**（2026-12-09，W6a，Supervisor msg_dc6439b3ec7c；修改轮按审查 `reviews/review-breath-w6a-20261209.md` 和 Supervisor msg_73b10123f57e；**还没实地验证**，Supervisor 会安排舵手在浅河陪着试）：主力在游泳时，发给它的步进点只改高度：z 不低于"水面 z"（下面叫水面线），x、y 照 path_plan 的检查点算，和以前一样。主力不在游泳时完全不变（测试逐条比对调用和事件）。
  - **水面线怎么来**：主力 40 码（`surface_near_yd`）内有人在游泳、呼吸条没在掉（没有呼吸条，或在回）时的最高 z，减 1 码（`surface_margin_yd`），主力自己也算。只用 status 比位置旧不超过 1.5 秒（`status_age_s`，`SURFACE_FRESH_S`）的人：采集器退避时 status 最多旧 3 秒，正在下潜的人还没读到呼吸条，刚上岸的人还说在游泳，都不是水面（审查第 2 条）；主力自己在游泳又能呼吸（它的 status 也不超过 1.5 秒）时，比它高 3 码以上（`SURFACE_ABOVE_YD`）的人不算（日志里漂浮比呼吸线高约 2.4 码，3 码挡不掉真的水面）。看到的水面又高了就跟着高，低的读数不让它变低。
  - **下水那一刻**（审查第 1 条，Supervisor 定的 a 和 b）：还没看到上面那样的人时，主力游泳从否变是的那一轮，水面线取主力**最后一次 status 说不在游泳时**站的地方的 z 减 1 码（按 status 读到的时间取那时的位置，同 W5 的"最后能呼吸的点"；`swim_surface` 的 `how: entry`、`src: dry`）。这一点不在这张地图、或离主力超过 40 码时，才用主力这一轮的 z 本身（`src: here`，旧的做法）。同一轮，正在走的那一步（岸上发出的 40 码一步，终点可能在河底）的高度低于水面线，就按水面线立刻重发一次（step 事件带 `lift: true`、`again: true`；采集器退避时等到间隔允许的那一轮）。之后看到的人比这个 entry 水面线高就马上换；比它低，要同一个人在差不到 0.5 码的高度连着两条采集记录都这样才换（审查第 8 条：滞后一轮的下潜者只出现一轮；按记录的 `ts` 数，不按长途移动的 tick 数：长途移动每秒读一次 `data/snapshot.json`，采集器约每秒写一次，同一条记录常被读两次，那只算一次读数，复审 `reviews/review-breath-w6a-followup-20261209.md` 低 2）。W6a 对入水做的就是这两件事：13:05:34（seq 1280，从岸上 z 29.2 到河底 z 16.1）和 13:07:00（seq 1331，z 30.6 到 z 10.2）那两次下水都是岸上发出的那一步造成的，主力第一次读到在游泳时已经在呼吸线下（z 16.9、17.2）；按日志搭的测试（`WaterBankEntry`，status 比位置旧 1 秒）里，旧做法的水面线在呼吸线下、五人在水下 25 秒以上等守护上浮，现在每人最多 1–2 秒、没人要守护上浮。岸上那一步本身不改：主力还没在游泳，仍是 40 码一步，第一下仍可能走进水下一两秒。
  - **离开这片水就忘掉**：主力不再游泳；看到的水面（`how: seen`）还要离记下水面的地方超过 150 码（`surface_forget_yd`）。下水那一刻取的 entry 水面线主力游泳期间不按距离忘（复审低 1：entry 只在游泳从否变是的那一轮取，忘掉以后主力还在游泳就没有水面线了；所有人的 status 都旧 2 秒时没有一个样本能换掉它，1280 那条约 290 码的河 150 码后步进点回到河底，49 秒以"这段路线在水下"误停）。主力还在游泳时水面线没了（看到的水面 150 码后忘掉、又没有新样本），清掉正在走的那一步，下一轮马上发下一步（这一步按路线高度记着，主力浮在原来的水面线上离它几码，不算到点也不重发，6 秒后被记卡住）；有人在水面线下 0.5 码以内（水面下 1.5 码以内）能呼吸时，"记下水面的地方"跟着他走（不然每 150 码忘一次、再从被压在水面下 1 码的主力身上重新记，水面会一次低 1 码；这条偏离了 Supervisor 原来"150 码就忘"的说法，Supervisor msg_73b10123f57e 第 3 条认可了）。实地留意浅水边游泳标志来回跳时成对出现的 `end` / `set`。
  - **走路的判断**（到没到步进点、卡没卡住、沿路线前进）在游泳时按主力正下方路线的高度算，所以 x、y 和以前一样（重新规划后的第一步也一样）；step 事件的 `to` 是实际发出的点，抬高了的带 `swim_z`（水面线）和 `path_z`（原来的高度），`at` 是主力实际的位置；stuck 事件、卡住后重新规划的 path 事件和卡住停下的原因里的位置也是主力实际的位置（审查第 7 条）。
  - **停下**：W5 让主力停下时，主力在水面线下面就停在它 x、y 正上方的水面线（`_at_floor`，Supervisor msg_27792d83f292；`halt` 事件带 `floor: true`、`frm`、`yd`）；还不知道水面时照上面 W5 的规则（主力自己缺氧就回到它最后能呼吸的点，否则原地），等待原因写"主力上浮到水面 z X"或"主力回到最后能呼吸的点 (x, y, z)"。等水当中水面线第一次知道、或比上次停下时高了 0.5 码以上（`SURFACE_RAISE_YD`）、而且比主力高 0.5 码以上，就再停一次到新的水面线（审查第 3 条）。其他停下（打架暂停、等掉队、`stop_short_yd`、停止请求、各种停下交回、abort）也一样：主力的 status 说在游泳、在水面线下面，就停在水面线上，不停在水下（审查第 5 条）；status 说不在游泳就原地。
  - **终点在水下**：这一段的终点比水面线低 `arrive_dz`（15 码）以上，按水面走永远到不了（到点要求高低差不超过 15 码）：主力到了终点正上方（水平 5 码内、已经走到路线最后一点）就停下交回："终点 (x, y, z) 在水面下 N 码（按水面 z X 游，到点要求高低差不超过 15 码），长途移动按水面走到不了：停在它上方 …，交回执行者"（审查第 6 条；以前要卡住 3 次、约 54 秒才以"卡住了"停下）。
  - **日志和状态**：`swim_surface` 事件：记下水面时 `state: set`（`how` 是 `seen` 看到有人在水面呼吸，`who`、`z`、`floor_z`；或 `entry`，`src` 见上），水面又高了 0.5 码以上再记一条（更小的升高只在 step 的 `swim_z` 里看得到）；忘掉时 `state: end`（`why` 是 `ashore` 上岸、`far` 游远了）。状态和简报的 `swim`（"按水面 z 19.5 游（Owentank 在 z 20.5 能呼吸）"，下水那一刻的是"Owentank 下水前在 z 22.2"）只在步行在跑时有：打架、撤退、休息、拾取、交通工具的暂停里不输出（那时步行不跑，水面线是暂停前的；审查第 10 条），页面上显示成"游泳：…"。
  - **守护那边**（审查第 4 条）：W5 等人时主力停在水面线上，治疗、法师离主力不到 5 码时守护不跟随，以前站在水下要等到剩 30 秒才上浮；开关 `breath_main_above` 打开时（`decide/config.json` 每个角色一个，默认关，Supervisor msg_92a96be42322），卡住 10 秒、主力在它上面的水面能呼吸，就提前上浮（`decide/trees/breath.py` 的 `main_up`，见 `decide/README.md`）；关着时照旧等到剩 30 秒。
  - 来由：2026-12-09 13:05–13:07 杜斯伍德，第 4 段步行沿河底的检查点一步 8 码，步进点 z 13–17，后来 6–10，水面约 20，五人全在水下；13:06:19 守护把人浮上去后又按河底的点继续走，13:07:00 第二次下水。
- **大撤退、有人在飞行 / 交通工具上**：暂停。**有人死了、主力换了人**：停止。暂停的时间不算进等人、集合的计时。
- 打完以后从主力当时的位置重新 `path_plan`。卡住的次数在主力又走出 20 码后清零。

## 跟着采集器退避（2026-12-09）

Supervisor msg_c559a8784f0f："longmove 也跟着采集器的退避放慢（退避期间它的读和移动命令间隔也拉到 3 秒级），统一一个退避状态，别各自乱重试加重 sidecar 负担。"

- 退避状态只有一个：采集写在每条记录里的 `backoff`（见 collector/README.md"共享的退避状态"）。长途移动自己不判断后端忙不忙，只看最新一条记录：记录新鲜（`snapshot.is_stale` 的标准）而且 `backoff.on` 是 true，就跟着退避；记录过期、没有记录（采集停了或很久没写），就当作没有退避，节奏和以前完全一样。快照每次读完最多用 1 秒，`view()` 读到的那份也算。
- 跟着退避时，长途移动给**同一个角色**的游戏调用（读：`look`、`path_plan`、`flight_map`；命令：`move_to`、`follow`、`fly`、上下车、`loot`；重开会话的 `initialize` 也算；规划时 route 验证路线的调用也算，见下）两次之间至少隔 `pace_s`（记录里给的，3 秒）（`live.py` 的 `Live._enter`）。停止类的命令和下船除外（见下）。按角色算而不是整个进程一起算：采集本来就是每轮每人一次；地铁、船、飞行点要在同一轮给五个人各发一次（全部上车、全部起飞），按进程排队就要拖十几秒、把队伍分开；长途移动自己的调用量很小（主力约 5 秒一步、两个人约 5 秒一次 follow），每人 3 秒一次封顶就是全队最多每秒约 1.7 次。
- 能放到下一轮的调用就放到下一轮，一轮不在里面干等（`engine.py` 的 `_held`）：主力的 `path_plan` 和步进（`path_plan` 之后的第一步不在同一轮发，等 3 秒后的那一轮；主力已经走到步进点、下一步被压住的那几轮不算卡住；没走到、要重发这一步时被压住照样算，真卡住时照样判卡住、重新规划、第 3 次停下。审查 review-mcp-keepalive-final-20261209 第 1 条：以前每次压住重发都清掉卡住的记录，退避中主力真卡住时判得晚或一直判不出）、`follow`、走到飞行管理员、飞行点的两轮（五个人的 `flight_map` 一轮、`fly` 一轮，`fly` 至少在 `flight_map` 之后 3 秒，按那一轮的新读数再看一遍有没有人在打、有没有请求停止）、坐车坐船时的走位、上车（五个人在同一轮上车：有人还没到 3 秒就这一轮谁都不上，状态写"等车：后端退避中，… 下一轮再一起上"，下一轮按新读数重新判断还剩几秒开，不够就等下一班）、战后拾取的走位和 `loot`（拾取的人和陪他走的主力一起等）。停止类的命令不等间隔、立刻发（`Live.call_now`；照样算这个角色的上一次调用，它的下一次调用从这里算 3 秒；丢了回答时的那次重发也立刻发）：停下主力（`_halt_main`：打架暂停时、等掉队的人时、`stop_short_yd` 停下时、这一趟停下或 abort 时；Supervisor msg_931eb11493bf："停下主力（stop）不受 3 秒限制，立刻发"），以及这一趟在拾取中结束时停下正在走向尸体的拾取人（`_loot_end`；msg_9760a9a6f6b4："拾取结束时停下拾取人也豁免 3 秒限制（和停下主力一样，停止类命令都立刻发）"）。长途移动只发这两种停止：它不发 `stop_follow`、`stop_attack` 或取消类的命令（跟着主力 follow 的人随主力停下）。下船的 `leave_transport` 也立刻发、不等间隔（对岸下船，和太早上了甲板、要在船开之前下来的人；Supervisor msg_52ca00475b5e："下船时机错过就会坐回去，代价大，调用很少"），同样算这个角色的上一次调用。下船被拒以后的重试在退避中隔 `pace_s`（对岸：记下失败的时刻；太早上了甲板的人：重发间隔取 `resend_s + 1` 和 `pace_s` 里大的那个；审查 review-lows1-20261209 第 5 条），第一次下船和回答 OK 之后的重发照旧。其余一次性的调用在 `Live` 里等（每次最多 3 秒）：拾取前主力的那次 `look`、出发 / 规划时的 `path_plan`（`POST /plan`、`/start`）、卡住以后的重新规划。规划时 route 验证每段步行的 `path_plan`（记录过期时还有读位置的 `status`）走 route 自己的会话和超时，也按角色隔 3 秒、算进这个角色的上一次调用（`live.make_route` 给 route 的 Prober 一个先问 `Live.route_pace` 的会话，route/ 本身没改；审查同一份第 2 条）：退避中一次规划会多等几秒（每次规划验证几段，有结论的段有缓存），规划后主力的第一个调用也从 route 的最后一次调用算起。移动进行中有人调 `POST /plan` 时，route 用主力做的每次验证也占主力的一个 3 秒间隔，主力的下一步要等这些验证做完（k 次验证约 3k 秒），这期间主力停在步进点上（审查同一份第 2 条）。等间隔时不拿这个角色的锁（`Live._pace_unlocked`），所以停下主力和下船（`call_now`）不会被正在等间隔的 route 验证或别的线程的调用挡住（审查同一份第 1 条）。丢了回答以后的那次重发、服务器回忙以后的那次重发也一样：每次发送都先在锁外等间隔，进锁后再看一眼 `pace_wait`，大于 0（别的线程刚发过）就放开锁回去再等，会话只在锁里用（`Live._enter`；review-lows1-followup-20261209 第 1 条：以前重发在锁里等，停下主力要等约 3 秒；第 2 条：测试 `test_a_waiting_call_looks_again_after_its_sleep` 在停下之前把假时钟拨快，等着的调用睡完再看一眼、补睡，在停下之后 `pace_s` 才发）。请求停止时，正在等的调用在 0.25 秒内放弃、不再发。
- loot+ 的调用走 `Live.call_once`（docs/design-loot-plus-20261209.md 2.2）：从不等、从不发第二次。这个角色的锁拿不到（别的调用正在发）或 `pace_wait` 大于 0，就抛 `live.Deferred`（带 `wait_s`，不是 `GameError`），不发、不记 `sent_t`、不睡，loot+ 下一个 tick 按新记录重新判断；能发就记 `sent_t`、发一次；回答丢了（`McpError` / `OSError` / `ValueError` / `HTTPException`）不重发，丢掉会话，抛带 `lost: True` 的 `GameError`；回忙、回错也不重发。loot+ 停人用 `call_now`。`Live.record()` 给 loot+ 原始快照记录（尸体、`corpse_view`、包裹），`compose` 不变。
- 服务器以忙拒绝（"server busy"、"Too many open files"）时，跟着退避就只在 `pace_s`（3 秒）之后重发一次（不再是 1、2、3 秒三次），再被拒才和以前一样停下；`call_busy` 事件的 `wait_s` 是 3。丢了回答的那次重发（重开会话）也在 3 秒之后。
- 不加调用：原来"停下 2 秒没到就重发这一步"在跟着退避时按读数的时刻算（这份读数是在这一步发出 2 秒之后读的，主力还在原地才重发）：这一步可能被压住最多 3 秒，采集也可能配置成几秒一轮，按时钟算会把主力正在走的一步再发一次。
- 采集退避时每轮照常（配置的 `poll_s`），每个人的 `look` 每轮照常，只有 `status` 等额外的读在没人战斗时放慢到每 3 秒一次（见 collector/README.md"后端出错时自动退避"），所以长途移动对读数新旧的判断（`snapshot_max_age_s`、`unread_max_s`）不变。`status` 慢下来时记录里的 `status_s` 是 3，上下车 / 坐船用的"标志稳定"时间（2 + 2 × `status_s`）跟着变长，交通工具标志晚到也不会误判。
- 移动只会慢一些，不会因为退避被丢掉或卡死。还没跟着改的：战后拾取的时限（每具 `loot_corpse_s` 10 秒、一场 `loot_max_s` 30 秒）不变，退避时远处的尸体可能来不及（记 `loot` 失败，照常继续走）；状态里的 `eta_s`、`left_s` 不算退避多出的时间。
- 日志一行（`backoff` 事件，在 `GET /api/longmove` 的 events 里，也在控制台）：开始跟着 `{"event": "backoff", "backoff": "start", "why", "since"（采集开始退避的时刻）, "pace_s", "poll_s", "configured_s", "phase"}`；不再跟着 `{"backoff": "end", "how": "ended"（采集说结束了）或 "stale"（没有新鲜的记录）, "after_s"（跟了多少秒）, "phase"}`。最多一分钟一行：一分钟里来回变的不单独记，下一行带 `flips`（中间又变了几次）；这一行比变化晚写时带 `late_s`。

## 坐地铁和坐船（2026-12-06，实地测试 2 的请求）

- 地铁是 `longmove/links.json` 里的一条连接（route 自己的 `route/links.json` 不动），两头是大陆地图上铁炉堡、暴风城的地铁入口（客户端 AreaTrigger 2175 / 2173）。规划时和飞行一样比较时间（地铁估 240 秒，还没实测）。
- 车和船的位置、停靠 / 行驶、几秒后开（departs_in_sec）来自采集：采集每轮的 look 里本来就有 `transports`，现在写进快照的每个队员（`transports`），长途移动不额外调用游戏。
- 地铁：五人走进入口（地图变成 369）→ 走到站台（`tram_platforms`，执行者站过的点）→ 车停靠、离开还有 `min_board_s` 秒以上、五人都在车旁 `board_yd` 码内时，同一轮给五人发 board_transport → 每秒看这辆车，停靠在离上车处 `tram_far_yd` 码外的那一站时，同一轮给五人发 leave_transport → 走进离这一站最近的出口（`tram_exits`）→ 五人都回到大陆地图，下一段。
- 船：五人站在计划的码头上 → 码头 `ship_near_yd` 码内有船停靠、还有 `min_board_ship_s` 秒以上才开、五人都在 `ship_board_yd` 码内时，同一轮全部上船 → 船停靠在目的码头 `ship_far_yd` 码内时，同一轮全部下船。
- 一个人都没上去：不算分开，等下一班。有人上去了、有人没上去，车 / 船开走了：停下，`split` 为 true，why 写清谁在车上谁没在。坐的途中有人的 status 显示不在车上（超过 3 秒）：也算分开。进站 / 出站超时时五个人分在两张地图上：也算分开。
- 上车用的"还有几秒开"扣掉了快照的年龄，并给五次上车调用留了时间（`min_board_s` + 每人 0.2 秒）。
- 下车：每人的 leave_transport 成功，或者 status 连续两秒以上显示没人在车上，就算下完了。谁都没下来车又开了：接着坐，等它下一次到站；有人下来了、有人没下来车又开了：分开，停下。
- 等船时大家站在上一段步行的终点（码头栈桥上）附近，不往码头点走（大多数码头点是船停的位置，在水上）。
- **走到码头的那段步行停在岸上的等船点，不停在码头点**（small-3 第 1 条，Supervisor msg_e1fbdb931e51 / msg_62793c5505ad；2026-12-10 02:06–02:12 奥伯丁 → 米奈希尔港）：下一段是坐船（不是飞艇）时，这段步行第一次拿到走到码头的 path_plan 路线，就沿这条路线从码头点往回 `ship_wait_yd`（40）码取等船点（就是下面"有人在全队上船之前自己走上了甲板"里的那个点），路线在那里截断，这段步行的终点改成它、到点半径 5 码，主力最后一步停在那里，不再往码头点（船停的位置，在水上）走；之后打架、卡住重新规划也走到它。事件 `ship_wait`（`how: route`，`at`、`pier`、`pier_yd`）。从主力现在的位置沿路线到码头不到 40 码时照旧（`how: inside`：到点半径 40 码，等船点照旧往这段步行的起点方向找）。
  - 等船点在水里：坐船这一段开始以后、还没人上甲板时，主力站在等船点，而且一次在这一段开始以后读到的新鲜 status 说它在游泳，就改到这段步行路线上主力最后一个不在游泳的检查点（主力的 status 说不在游泳时它站的位置，W6a 记的 `main_dry`；离那里平面 6 码、上下 3 码内的路线检查点里最后一个），主力走过去，其他人照旧围着主力等。修改轮（Supervisor msg_09bdbef6c2cc，审查 review-small3-20261210 第 2、3 条）：这个点要在码头点平面 250 码（`DRY_MAX_YD`）内，而且从它走回码头点用的时间要少于这一站停靠时间的一半，否则不改，照旧在等船点等，靠下面的开船前检查。走回去的路按这段步行的 path_plan 路线算（从这个点到路线上离它最近的地方，沿路线到等船点，再加截断时记下的等船点到码头点那一段路线 `rest_yd`），不按直线；主力最后一次 status 说不在游泳时站的地方（`main_dry`）之前的那一截按跑速 7 码/秒（`RUN_YD_S`），之后的、包括等船点到码头点没人走过的那一截按游泳 4.35 码/秒（`SWIM_YD_S`：12-10 02:07:30–02:08:05 主力沿这段岸边 35 秒游了 152 码），分不清的都按慢的算。停靠时间查 `ship_dock_s` 表（客户端 TaxiPathNode 的 delay：米奈希尔港—奥伯丁 295、米奈希尔港—塞拉摩 292、鲁瑟兰—奥伯丁 293、藏宝海湾—棘齿城 241 两站都是 60 秒，羽月要塞渡船 303 在羽月要塞那一站 30 秒、对岸 60 秒；码头点 `ship_near_yd` 60 码内的那一站，同一条 path 的优先），表里没有就用 `ship_dock_default_s`（30 秒，已知最短的）。`ship_wait` 事件 `how: dry`（`why: wet`，`at`、`was` 原来的等船点、`dry_yd`、`walk_yd`、`land_yd`、`walk_s`、`dock_s`、`dock_from` 用的是表里哪一站或 `default`）；不改是 `how: wet`（`no: far` 超过 250 码、`slow` 走回去太久、`none` 没有这样的点，同样带这些数）。12-10 那个点 (6371.1, 620.5) 离码头点 205.6 码，路线约 206 码、游回去 47 秒，不少于 60 秒的一半，所以不改。等船点不知道（`_wait_point` 算不出来）时同样找这个点（`why: unknown`），没有就照旧在步行结束的地方等（`how: none`）。
  - 从这个点等船错过了一班（这期间看到船靠岸、船又走了，没人上去）：下一班回原来的等船点等（`ship_wait` 的 `how: back`、`why: missed`，主力走回去），不会每班都从远处赶不上。
  - 船靠岸时把人带上了船：一个人的 transport 标志亮起来时，这条船（look 里 type 是 ship）没有显示停靠，而且已经超过 settle 秒没显示停靠（刚开走时标志晚一两轮才亮的，仍算自己走上了甲板，照旧），就算"船靠岸时带上去的"。修改轮（审查第 6 条）：这条船靠岸时已经带上过人（船还在动时就有人的标志亮了），船第一次显示停靠后 settle 秒内亮起的标志也算带上去的（status 晚一两轮，船体最后扫到的人可能在船显示停靠以后才亮）；没有人在船还在动时被带上，停靠后亮的标志照旧算自己走上了甲板。船还没停稳就等（`wait_key: car`，"船靠岸时把 X 带上了船：等它停稳，全员 board_transport 上船"，事件 `docked_around`）：这期间不算开船，也不算分开。停稳、时间够、大家都在上船距离内（远的照旧先走近）时，所有人，包括被带上去的，同一轮 board_transport，服务器把人放到甲板上（board 事件带 `carried`）；被带上去的人的 board_transport 被服务器以"已经在船上"拒绝时，照旧按稳定的标志算上了船。自己走上甲板的人（标志在船停着时亮的）规则不变：算上了船、不再 board_transport；时间不够时先下船（`off_deck`）；分开的规则也不变。以前船从一部分人身上开过去时，标志先稳定的人在船还没停稳时就被当成"走上了船，船开了"，按分开停下（测试里先后差 1 秒就会这样）。
  - 来由：02:06:53 落地，第 3 段步行沿岸边的水游到码头附近（从 02:07:30 起主力一直在游泳），02:08:08 在离码头点约 39 码处结束（原来的到点半径 40 码）：这里就是等船点的位置，也在水里；02:09:31 Serenity's Shore 靠岸时从五个人身上开过去，五个人的标志在船还在动时亮起，02:09:36 记成五个人 `walked_on`、没有 board_transport，直接坐船；Owenlight 和 Owenblade 在甲板下 z ≈ -2.2，气在掉。这次的路线从码头点往回 200 码都在水里，所以在这里起作用的是"等船停稳再全员 board_transport"和下面的上船检查，等船点本身仍在水里（`how: wet`）；码头前有一段岸的地方，大家就在岸上等，船不会从他们身上开过去。
  - 飞艇（route 的名字里有"飞艇" / zeppelin；联盟队伍用不到，飞艇塔顶旁边的码头点在空中、没有水）和地铁都照旧。
  - 代价（审查第 5 条，2026-12-08 米奈希尔港的甲板几何在新默认下：船停在码头点，甲板 30 码，等船点在 40 码圈上）：几乎每次都要先走近船到 33 码再上船，船停着时需要的剩余时间从 11 秒变成约 16 秒；12 种情形（停靠 14 / 18 / 26 / 60 秒 × 标志不晚 / 晚一轮 / 每 3 秒一次）都没人提前上甲板、没有分开，停 60 秒的船剩 49 秒时上第一班，停 26 秒的错过第一班、上第二班，停 14 秒的上不去（等 `boat_wait_max_s` 后停下）。
- **开船前检查船上的人**（small-3 第 2 条，同一起事件）：船停在上船的码头、还没开时，每个算上了船的人（board_transport 成功的从那一刻起、靠标志算上的从标志变化起，过 settle 秒才判断，免得用上船之前的 status）：新鲜的 status（不超过 `water_status_max_s`）说他在游泳或者呼吸条在掉，或者他比主力低 1.5 码以上（`DECK_LOW_YD`；主力自己在游泳 / 掉气时，比那个最高的没问题的人），就给他再发一次 board_transport；3 秒（`DECK_FIX_S`）后还不对，就 move_to 主力站的位置（甲板上的真实点；主力自己不对时是那个最高的人的位置），之后每 3 秒两种轮流（退避中照样等这个人的间隔）。离开船的时间（船的 `departs_in_sec` 减读数年龄）不到 `DECK_FIX_S` + settle + 2 秒（`DECK_MOVE_MARGIN_S`；status 1 秒时 9 秒，采集器退避、status 3 秒时 13 秒），或者 look 没给这个数时，只发 board_transport、不发 move_to（审查 review-small3-20261210 第 1 条：服务器说船停着时 move_to 会让人下船，下船后标志晚一两轮才灭、再过 settle 秒才会再 board_transport，开船前最后几秒发出的 move_to 会把人留在码头；审查的模型里 22 种组合 7 种因此分开，现在 0 种）。事件 `deck_fix`（`how: board / move`、`why`：swimming / breath / low / off、第几次 `n`、`to`、`ref`、`ok`、`error`、离开船还有几秒 `sails_in`），好了记 `deck_ok`（`after_s`、`tries`）。move_to 让他离开甲板、标志灭了的那一会儿，船还停在这里时不算分开。
  - 船开着时什么都不能动（12-10 船上 move_to 回答 ERR "aboard and moving"）：算上了船的人呼吸条在掉，每人每趟记一条 `deck_breath`（`left_s` 按 status 的年龄倒数、`why`、`at`、`main_z`、`state`），照常坐船；控制台的关键事件「水下呼吸」显示"船上 X 在水下掉气（剩 N 秒）"（控制台只收长途移动日志里的 `backoff` 和 `deck_breath`：heal-guard-app/main.js `LONGMOVE_ONLY`）。船还在靠岸、没在上船的码头停稳过（以前的走法，船从身上开过去时就记成上了船）时不记，等它停稳再按上面检查。到了别的码头停着时也只记、不动。
  - 飞艇（look 的 type 是 zeppelin）和地铁都照旧，不检查。
  - **最后一招：开船前全员下船**（修改轮第 4 条，Supervisor msg_cd24e1ad16cd 选 a）：船停在上船的码头，离开船不到 10 秒（`ALL_OFF_S`），或者剩的时间已经不够再修一次（不到 `DECK_FIX_S` + settle + 2 秒），开船前检查还判断有人在甲板下不对（新鲜的 status 说在游泳或呼吸条在掉，或者比主力低 1.5 码以上；只是"显示不在船上"的不算，那是分开的规则；他最后一次修发出不到 1 + status_s 秒的，等这次修的结果在 status 里显示出来再算），就五个人同一轮 leave_transport（和别的下船一样立刻发，退避时也不等间隔），这条船这一次停靠不再上（还显示在船上的照旧再叫下船），下一班船从这段步行最后一个岸上的检查点等（不管离码头多远，这一次不受 250 码和"半个停靠时间"的限制；没有这个点就在等船点等），之后照常等船、上船（从远处错过一班就回等船点，见上）。每一趟（这一段坐船）只做一次，不会来回循环：下一班还有人在甲板下修不好，就照常坐船、记 `deck_breath`。在这个时间里不再发修的命令。事件 `deck_leave`（`members` 不对的人、`why`、离开船还有几秒 `sails_in`、`sent` / `failed` 谁的 leave_transport 成功了、`to` 下一班在哪等、`dry_yd` 离码头多远），控制台关键事件「水下呼吸」："船上 X 在甲板下掉气，开船前全员下船，等下一班"；`ship_wait` 记一行 `how: all_off`。look 没给 `departs_in_sec` 时不知道什么时候开，不做。
- 有人在全队上船之前自己走上了甲板（2026-12-08 04:15 米奈希尔港，Supervisor 报告：最后一步的落点在停着的船上，坦克走上了船，治疗和法师的守护跟着它也上去了，圣骑和盗贼留在栈桥上；船开走，三个人到了黑海岸没下船，又被带回米奈希尔港）。坐船这一段的等船由 `_dock_ship` 处理，每一轮看五个人的 transport 标志（来自 status，会晚一两轮）和它上次变化的时间：
  - 船停着、五人都在上船距离内、时间够（离开船还有 `min_board_ship_s` + 每人 0.2 秒以上）：上船。标志已经稳定 settle（2 + 2×status_s）秒显示在船上的人算上了船，不再发 board_transport；其余的人发 board_transport。标志刚亮、board_transport 被服务器以"已经在船上"拒绝的人，在上船阶段等标志稳定后也算上了船。
  - 船停着、有人在上船距离外，但时间还够最远那个人走到离船 `ship_board_yd` − 5 码（按跑速算）再加 settle 再上船：让他们走过去（`走近船`）。这时有人走上甲板没关系，稳定后算上了船。
  - 其余情况（时间不够、船没停、没有船）：标志一亮就让这个人 leave_transport 下船（不等 settle：等 settle 会让主力被船单独带走），正在走过去的人回到等船点，全员在岸上等下一班（事件 `off_deck`）。五个人的标志都显示在船上时不让他们下船，船开了就接着坐（`board` 事件带 `walked_on`）。
  - 船开了，标志稳定显示在船上（而且不是刚让他下船）的只有一部分人：停下，`split` 为 true，why 写"X 走上了船，船开了，Y 还在码头"，并提醒船上的人到对岸要 leave_transport。上船阶段和坐船途中的分开也这样提醒。
  - 等船点：沿着走到码头的那段路（暂停清掉了路线时用最后一次规划的路线），从码头点往回 `ship_wait_yd`（40）码；实地报告里甲板上的一步离码头点 32 码，步行结束的地方 40 码在栈桥上。等船时其余的人照旧站在主力旁边；主力上过甲板以后、或者主力站的地方离停着的船不到 `ship_wait_yd`（它的标志可能还没显示），改到等船点；标志显示在船上的人不会被叫走。
  - 看不到船（五个人都在船上也一样）：等着，最多 `boat_wait_max_s` 秒。
- 到了对岸：五个人的标志都连续 2 + status_s 轮显示不在船上才算下完（leave_transport 回答 OK 不算数）；回答过 OK 但标志还在船上的人，每 settle 秒（至少 resend_s + 1 秒）再发一次 leave_transport；`leave_max_s` 秒还没下来就停下。地铁照旧：每人 leave_transport 成功就算。
- 限制：等船时打起来（暂停）不会让提前上船的人下船；status 的 transport 只有 on / off，不知道是哪条船。
- 坐车 / 坐船期间不因为战斗暂停，也不给任何人发停下的 move_to（在车上不能 move_to）；读不到人（换地图的读图）、读图时 module 2 暂时换了主力，最多容忍 `load_max_s` 秒。走到地铁入口的那一段在触发器外 15 码就算到了（触发器半径 10 码），读图落在坐车这一段里。暂停（打架、休息）的时间不算进进站、等车、等船的超时。
- 坐车时治疗和法师也会收到 move_to（走进入口、走到车旁、走进出口），这时它们的守护照常决策，没有冲突：脱战时守护只是跟随主力。
- 跨大陆坐船后如果按 id 找不到原来那条船，就用主力旁边最近的船。部落的飞艇塔两条航线只隔 50–60 码，按距离会认错，联盟队伍用不到。

## 谁在控制角色

长途移动进行中，主力的移动归长途移动；守护只在战斗时接管（它们照常决策）；执行者不要同时给这五个人发移动命令，要改目的地就先 `stop` 再 `start`，状态看 `GET /api/longmove`。

## 配置 `longmove/config.json`（都可以不写，默认值在 `longmove/config.py`）

| 键 | 默认 | 说明 |
|---|---|---|
| `port` | 8772 | 只监听 127.0.0.1（1024–65535） |
| `step_yd` / `swim_step_yd` | 40 / 8 | 主力一步走多远；游泳时短一点（岸边有导航网格的洞） |
| `reach_yd` / `resend_s` | 6 / 2 | 离这一步终点 6 码就发下一步；停下 2 秒没到就重发 |
| `stuck_yd` / `stuck_s` / `noprog_s` / `max_strikes` / `stuck_reset_yd` / `stuck_progress_yd` | 2 / 6 / 15 / 3 / 20 / 10 | 卡住的判断和次数：6 秒内走不到 2 码，或者 15 秒既没经过下一个路点、离它也没近 2 码（2026-12-06 22:20 在暴风城，主力在两个点之间来回走了 100 秒，每次都超过 2 码，原来的判断发现不了）；每次卡住都重新 path_plan，第 3 次停下；走出 20 码清零；这次卡住时沿路线还要走的路比这一段以前卡住时最少的那次还少 10 码以上，也从头算（比最少的那次，不是比上一次：重新规划先往旁边绕、再撞上同一堵墙时，绕出去的那几码不算前进；一次规划只给到半路时，剩下的路按半路终点到目的地的直线算；打完架重新规划后，从新路线重新算最少）（2026-12-07 21:11 湿地陡坡：每次重新规划都往上走了 11–13 码又停住，连续 3 次就把一趟能走到的行程停掉了）。stuck 事件带 `route_left_yd`（沿路线还剩多少码）和 `gained_yd`（比以前最少的那次少了多少） |
| `follow_yd` / `follow_every_s` / `follow_skip` | 8 / 5 / ["Owenheal", "Owenfrost"] | 跟随；follow_skip 里的人由自己的守护跟随 |
| `group_yd` / `straggle_max_s` | 30 / 40 | 等掉队的人 |
| `surface_margin_yd` / `surface_near_yd` / `surface_forget_yd` | 1 / 40 / 150 | 游泳时按水面走（W6a，见上，还没实地验证）：步进点不低于水面下 1 码；40 码内游泳又能呼吸的人才算看到水面（同一片水，不是别的池子）；离记下水面的地方 150 码就忘掉看到的水面（Supervisor 给的例子，河面沿着河会变；下水时的 entry 水面线游泳期间不按距离忘）|
| `water_max_s` | 75 | 有人在水下缺氧时主力停下等，最多 75 秒（W5，见上）。75 秒是一整条呼吸条（60 秒）加上守护上浮的时间，到那时他要么能呼吸了，要么死了（死了这一趟本来就停），要么是这里解决不了的事。打架、休息以后从头算 |
| `water_air_yd` | 40 | 主力自己缺氧时回到它最后能呼吸的点，最远这么远（再远就原地停）；和守护上浮去岸上的 40 码一样 |
| `water_status_max_s` | 10 | status 比这旧就不用来判断有没有气（守护 `breath.STALE_S`） |
| `water_dives_max` | 2 | 主力在同一处（`stuck_reset_yd` 以内）第这么多次潜到水下缺氧就停下交回（路线在水下） |
| `calm_s` / `hold_grace_s` | 3 / 2 | 战斗结束的判断；等 module 2 判 hold |
| `rest_hp_pct` / `rest_mana_pct` / `rest_max_s` | 70 / 60 / 120 | 打完以后的休息（治疗守护脱战时 70% 以下会读条治疗）。蓝从 40 提到 60：实地报告 5。继续走时的 `resume` 事件记下当时每个人的血（`hp`）、治疗的蓝（`healer_mana`）、法师的蓝和是否在喝水（`mage_mana`、`mage_drinking`） |
| `rest_mage_mana_pct` / `mage` | 40 / Owenfrost | 法师在喝水（状态里有喝水光环），或脱战（不在战斗、没被打）蓝低于这个数时也等它，打完以后（同一个 `rest_max_s` 上限）和出发前都等（Supervisor 2026-12-08 msg_91055706efa4："longmove 出发前和打完架以后，也等法师喝水"；法师守护从 40% 开始喝水 / 造水到满，`decide/trees/mage.py`）。出发前只等法师：`start` 之后状态是 `wait_key: rest_start`、`wait: 出发前休息：Owenfrost 蓝 25%`，主力不动；法师喝完（或到 `rest_max_s`）记一条 `resume`（`key: rest_start`、`rested_s`、`still_low`、`mage_mana`、`mage_drinking`）再走。0 = 只等它喝水的时候。开始等它以后一直等到蓝 ≥ `rest_mage_full_pct`（95）：两口水之间总有一轮没有喝水光环、蓝又过了 40%（审查 `reviews/review-mage-mana-20261208.md` 第 1 条：以前在这一轮就出发了，法师一个人在 30 码外喝到满）；休息中有一轮读不到 / 数据不新鲜，之后接着休息（第 6 条）；这个"等到 95%"在每次暂停（打架、撤退、交通工具）开始和每次出发时清掉，被打断或到时的休息不会带进下一次（复审 `reviews/review-mage-mana-followup-20261208.md` 建议 1） |
| `near_fight_yd` | 100 | 最后一段步行离终点这么近时打起来（战斗或大撤退）：打完不休息、不往里走，直接停下，状态和 stop 事件带 `near_target {left_yd}`，交还执行者手动靠近（0 = 关）。实地报告 5（2026-12-06 20:53）：终点是 Nightbane 狼人营地的中心，离终点 59 码打完一架后继续走，又拉了 4 只，撤退时 Owenheal 死了 |
| `resume_after_retreat` | 0 | 0：长途移动途中 module 2 大撤退过，撤退结束后直接停下交还执行者（状态和 stop 事件带 `retreated {why}`，why 是 module 2 的撤退原因），不再沿原路走回去；1：照旧休息后继续走。实地报告 6（2026-12-07 00:31–00:33）：Raven Hill 路上连续三次从 Mor'Ladim（35 级精英）撤退，每次撤退一结束长途移动又沿同一条路走回去，第三次被它追上，Owenheal 和 Owentank 死了 |
| `detour_ratio` / `direct_partial_left` | 1.5 / 0.35 | route 的路线坐车 / 飞、步行却超过直线距离这么多倍时，从主力直接 path_plan 一次来判断；partial 停在离终点不到直线这个比例时也算能走（见上） |
| `plan_real_walk` | 1 | 1：规划时让 route 按步行的真实代价选路：每码 = `walk_factor` / 7 秒 + 主力所在地图学到的每码战斗秒数（默认每 100 码 8 秒时约 4 码/秒，杜斯伍德每 100 码 17 秒时约 3 码/秒），只对这一次规划有效，route 自己的配置不变；这样能省时间的飞行都会被选上。用户 2026-12-07：“长途赶路没有飞行点时，能用多少段飞行就优先用多少段，目的就是运动时间最短最优”。例：杜斯伍德南边去西部荒野（2026-12-06 19:48 那趟走了 1,805 码、409 秒），按 7 码/秒算是直接走，按真实代价是走 315 码到暗月镇飞哨兵岭再走 905 码。回答里 `walk_cost` 说明这次用的速度；`plan_s` 也按这个速度算，eta 仍按码数算。0：用 route 自己的 7 码/秒 |
| `known_nodes_only` / `depart_new_yd` | 1 / 600 | 1：只飞五个人都开过的航点加出发点附近的飞行管理员（见上）；0：旧做法，除了有人确定没开过的都能飞 |
| `unread_max_s` / `stale_max_s` / `snapshot_max_age_s` | 5 / 25 / 5 | 读不到某人、数据断了多久停下；多旧算不新鲜 |
| `arrive_dz` | 15 | path_plan 走完、平面 5 码内时，上下差多少还算到达 |
| `fm_near_yd` / `fm_gather_yd` / `gather_max_s` | 40 / 5 / 30 | 飞行管理员 |
| `takeoff_max_s` / `flight_max_s` | 15 / 600 | 起飞超时（至少采集读两次 status 的时间）；落地超时（至少计划秒数的 1.5 倍加 60） |
| `walk_factor` | 1.2 | 状态里的 `walk_eta_s`：步行段的码数按 7 码/秒算的时间乘这个系数（2026-12-06 的 6 段步行，去掉战斗后是计划的 1.08–1.43 倍，中位 1.21）。`eta_s` = `walk_eta_s` + `fight_eta_s` + 飞行 / 乘车的计划时间；`plan_s` 是 route 的原始估计，`elapsed_s` 是已经走了多久 |
| `fight_s_per_100yd` / `fight_learn_n` / `fight_learn_min_yd` | 8 / 5 / 300 | 状态里的 `fight_eta_s`：步行段的码数 × 每码的战斗秒数。每码战斗秒数从同一张地图最近 `fight_learn_n` 段走完的步行里学（从战斗 / 撤退暂停到继续走，含战后休息；记在 `data/longmove/fights.json`），这几段加起来不到 `fight_learn_min_yd` 码时用 `fight_s_per_100yd`。同一天杜斯伍德的步行每 100 码 0–15 秒，平均 9.4。状态里的 `fight_rate` 说明用了哪张地图的几段。中途停下的那段不学。每段结束的 `segment_done` 事件带 `planned_s`、`after_s` 和 `paused_s` |
| `max_replans` | 3 | 有人缺这一跳的航点时，避开它重新规划的次数上限（0 = 直接停下） |
| `load_max_s` | 45 | 坐车 / 坐船时读不到人（读图）最多等多久 |
| `tram_map` / `tram_exits` / `tram_platforms` | 369 / 两个出口 / 两个站台 | 地铁地图、出口（AreaTrigger 2166 铁炉堡一侧、2171 暴风城一侧）、车停靠的站台点 |
| `enter_max_s` / `station_max_s` / `ride_max_s` / `leave_max_s` / `exit_max_s` | 60 / 240 / 300 / 20 / 60 | 地铁各步的超时 |
| `car_near_yd` / `board_yd` / `min_board_s` / `tram_far_yd` | 80 / 12 / 6 / 500 | 认哪辆车、离车多近才上、离开前至少还剩几秒、多远算到了另一站 |
| `ship_near_yd` / `ship_board_yd` / `min_board_ship_s` / `boat_wait_max_s` / `ship_far_yd` / `ship_wait_yd` | 60 / 38 / 10 / 900 / 80 / 40 | 认哪条船、离甲板多近、至少还剩几秒、最多等多久、多近算到了目的码头、有人提前上了甲板时全员在岸上等的点离码头点多远 |
| `ship_dock_s` / `ship_dock_default_s` | 表（见上）/ 30 | 每条船在每一站停靠几秒（`[{"path", "at": [x, y], "s", "name"}]`，码头点 `ship_near_yd` 内的那一站）、表里没有的站按几秒算：等船点在水里时，最后一个岸上的检查点走回码头点要少于它的一半才改到那里等 |
| `orca_exe` / `orca_from` / `orca_cc` / `notify_timeout_s` | Orca 自带的 orca.exe / 蜥蜴脑的终端 / Supervisor 的终端 / 10 | start 的 `notify`：Orca CLI 的路径（文件不在时用 PATH 里的 orca）、发送人、`cc: true` 抄送给谁、一次调用最多几秒 |
| `notify_retry_s` / `notify_tries` / `notify_outbox_max_s` / `outbox_beat_s` / `tick_stall_s` | 60 / 6 / 7200 / 15 / 120 | 通知的 outbox：失败后多久重发（之后加倍，最多 15 分钟）、一共发几次、多旧的记录不再发、移动中多久写一次最后状态、一轮多久没完成就发卡住通知 |
| `loot` / `loot_yd` / `loot_enemy_yd` / `loot_enemy_retreat_yd` / `loot_reach_yd` / `loot_corpse_s` / `loot_max_s` | 1 / 30 / 20 / 40 / 4 / 10 / 30 | 战后拾取（见上）：开关、离主力多远的尸体、尸体多近有敌人就不去（大撤退后的距离）、离尸体多近才 loot、每具最多几秒、一场战斗一共最多几秒 |
| `danger_guards_all` / `danger_npc_yd` / `danger_sightings_moving_s` | 1 / 80 / 3 | 敌对 NPC 守卫（见上）：1 = 守卫不论等级都算、主力还在这么远以外时守卫用的范围（和平常的取大；进到里面用平常的）、移动中多久读一次视野缓存 |
| `danger_levels` / `danger_levels_elite` / `danger_end_yd` / `danger_path_yd` / `danger_ahead_yd` / `danger_merge_yd` / `danger_points_max` | 7 / 3 / 60 / 40 / 100 / 25 / 20 | 高等级怪（见上）：普通怪比主力高几级算、精英 / 稀有 / 首领 / 敌对 NPC 高几级算（各自 0 = 这一类不算，和 `danger_guards_all` 都 0 = 关）、终点多近有就不出发、路线多近有就不出发或停下、走的时候看前方多远的路线、记忆里同一只怪的两个位置至少隔多远、每只最多记几个位置 |
| `danger_capital_yd` / `danger_capitals` | 15 / ["Stormwind City", "Ironforge", "Darnassus"] | 友方主城（见上）：在这些 zone 里看到的稀有 / 精英 / 首领生物只在这么近时算（终点、步行、规划路线、前方都是，和平常的半径取小的；敌对 NPC、守卫、普通怪不变）；0 或 `[]` = 关 |
| `danger_fresh_s` / `danger_seen_yd` | 120 / 60 | W-D（见上）：记忆里的位置见过多少秒以内才拒绝出发 / 让规划的路线停下（更旧的只进简报；守卫和种子名录里的精英 / 稀有怪不限；0 = 每个位置都算）；这一轮 look 读到、没满 40 的活着的队员离一个位置多近（三维，最多 100）而记录的 `mobs` 里没有那个名字，就删掉这个位置（敌对 NPC 30 秒内见过的不删；0 = 不删，学习时也不看 `gone`）。**两项都设 0 才是 W-D 之前的做法**（见上"回滚"） |

每个数字都有范围（见 `longmove/config.py`），超出范围或类型不对就用默认值，并在启动时报出来。

## 日志

`logs/longmove.jsonl`，一行一个事件：serve / start（路线各段）/ segment / path（path_plan 的结果）/ step（每个 move_to）/ pause / calm / resume / wait / stuck / halt / fly_master / fly / landed / board（上车：谁上了、谁失败、还有几秒开；船靠岸时带上去的人 `carried`）/ ship_wait（走到码头的步行停在哪个等船点、等船点在水里时改到哪，small-3）/ docked_around（船靠岸时把人带上了船，等它停稳）/ deck_fix / deck_ok（开船前船上有人在水下或甲板下：再 board_transport、走到主力那里；好了）/ deck_breath（开船后船上有人在水下掉气，每人每趟一条，也在控制台）/ deck_leave（开船前还有人在甲板下，五个人一起下船等下一班，每趟最多一次，也在控制台）/ ride_stage（station / leave / exit / done）/ replan / segment_done / end（到达）/ stop（原因，split）/ notify / notify_failed（start 的通知：how 是 reply / handoff / cc，message_id 或 error）/ notify_retry / notify_gave_up / notify_dropped / notify_recover（服务启动时补发）/ outbox_bad（放到一边的坏记录，原样存进 notify_outbox.bad.json）/ outbox_save_failed / outbox_error / outbox_command（outbox 命令做了什么或为什么没做）；一轮卡住的通知记成 notify，how 是 stall / stall_forward / stall_skipped / loot_scan / loot / loot_done（战后拾取，见上）/ danger_refused（高等级怪，没有出发）/ danger_old（规划的路线经过太旧、不再拦路的位置，W-D）/ danger_dropped（看得到却不在，删掉一个位置，W-D；同一位置离上次删点不到 300 秒的不记）/ danger_error / call_failed / call_busy（游戏服务器以忙为由拒绝了一次调用，见上面"怎么走"里的"服务器忙"）/ backoff（开始或不再跟着采集器的退避，见"跟着采集器退避"）/ fly_recheck（flight_map 等过服务器，下一轮再起飞）/ error（带 traceback：这一轮出错，移动停止，服务照常）/ exit。和其他模块日志一样按天、按大小归档。fly 的回答丢了不会重发（可能已经起飞）。

## 已知限制（v1）

- 不走电梯和传送门、不用炉石；不能从副本里出发（地铁地图 369 也算副本）。
- 地铁和船的流程只在模拟里测过：站台点、上车距离、停靠时间、车在 look 里能看多远，都要实地测试确认。
- 一开始不知道每个人开过哪些航点：只能靠 `avoid` 和在飞行管理员旁边学到的（见上），第一次走某条航线时可能要到飞行管理员旁边才发现飞不了，然后重新规划。
- 看不到的怪躲不了：视野外没有数据，路上靠赶路不还手和守护。高等级怪只认见过的（`danger.json`）和视野里的，而且不会绕路，只会拒绝或停下（见上面"高等级怪"）。
- 吃喝由守护自己做：法师守护脱战蓝低于 40% 时喝水 / 造水（`decide/trees/mage.py`），长途移动战后和出发前都等它（见上面 `rest_mage_mana_pct`）；别人的休息只是等自然恢复，最多 2 分钟。
- path_plan 能走的路，实际不一定能走（水里、陡坡）：卡住 3 次就停下交回。

## 测试

    python -m unittest discover -s longmove/tests -t .
