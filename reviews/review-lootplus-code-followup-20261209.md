# loot+ 修改轮复审：剩余物品全查上限、主力读不到按 3 秒、重生清基线、服务退出按 B 类

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-run diff e248d84 526e762`（677821d 是修改轮，526e762 补了一条测试、修正了一条变异），另加补充提交 `95f5663`（服务退出改用上一个 tick 的 view，单列在第 8 节）。行号按 95f5663。上一轮两份报告一共 24 条，逐条核对的结果是：代码审查的 3 条中、11 条低都修好了，宿主审查的 10 条低修好了 9 条。铁律上限在剩余物品的每条路上都守住了。探针把 7 种剩余物品各跑了一遍：reason 为 bags_full、unique、round_robin 或没见过的值，缓存里没有（item_info 回蓝色拾取绑定，或 item_info 失败），没有 id。每种都只有第一拾取人发过一次 loot，写了 manual，尸体关闭。主力读不到不满 3 秒时，那个 tick 零调用；等待中开打，照样按 A 类零调用。`Live.call_now_once` 遇到卡住的服务器，每人约 `limit_s` 就放弃。mode off 时的退出和没有 loot+ 时逐个调用、逐个事件相同。在 95f5663 上，五套测试、route 和 check.js 全过；两张变异表全部重跑，124 + 145 条全部被杀。

Watch for：方式 2（`longmove_delegate`）下从控制台退出，loot+ 仍按 A 类结束、不停人（中，confirmed）。控制台退出时先 `POST /api/longmove/stop`，walker 在下一个 tick 自己停下，把委托轮按 `longmove stop` 结束。等 stop 文件让 `shutdown` 调 `looter.stop("exit", halt=True)` 时，已经没有在跑的一轮了。上一轮宿主第 3 条说的正是"这时控制台退出"。Supervisor 定的"服务退出按 B 类"在这个场景里没有落实，只在不经过控制台的退出上成立：直接写 stop 文件、父进程没了、Ctrl+C、崩溃。另有 3 条低：等 item_info 时这一轮结束，剩下的物品不写 manual，尸体照样进 15 分钟的已完成集合（低，confirmed）；几条新规则没有测试（低，confirmed）；README 写的退出最坏耗时没算重连（低，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

剩余物品的上限检查集中到了 `_leftover_check` 一处。它拿每份 loot 回复的全部 remaining，不看 reason，在派任何人之前先查上限。缓存里没有的物品先进 item_info 队列，这期间 `_loot` 对这具尸体谁都不发；item_info 失败和没有 id 的物品都按受限算。只要有一件受限，尸体就对所有人关闭，每件写一行 manual。之后的人那一步（`after_looters`）的检查留作第二道。缺口在等待的另一头：item_info 还没回来、这一轮就结束时，剩下的物品既不写 manual，也不会再有人看。

读不到改成按时间判断。主力这份记录读不到时，这个 tick 在 A 类检查之后直接返回，不发调用、不丢任务；满 3 秒按 A 类结束。"换了地图"要两边的地图都读得到；之后的人一份读不到，也照等 3 秒。A 类检查排在等待之前，所以战斗在等待中开始，照样零调用。

重生只在 `_respawned` 一处处理：记录的活怪里出现某个 id，就忘掉这个 id 的已完成记录、"看到过 can"的基线和 loot+ 的拾取时刻；本轮里这具尸体结束时，也不记进已完成集合。两张基线表和已完成集合一样，只留 15 分钟。这是 Supervisor msg_3dd6f82ec015 的写法。

服务退出（`shutdown`）的顺序改成：loot+ 的 B 类停人，再 walker 的停止，最后 flush。停人对每人发一次 `call_now_once`：不受间隔限制，不重发，不开新会话，等锁和会话超时都压到剩下的时间。总共 1 秒，超时的人记进 `halt_late`。95f5663 起，位置和模块 2 的状态用上一个 tick 的 view，记录照样现读。问题出在入口：控制台退出先走 walker 的请求停止，委托轮在 `shutdown` 之前就按 A 类结束了。

宿主的其他几条都有测试守着。`_enter` 在 `pace_wait` 抛异常时会放锁。回忙后的等待在锁外（X1）、进锁后再看一眼（X2），这两条测试是确定性的；在变异跑满机器的时候，各连跑 200 次，0 次失败。`lootplus.http` 导入失败时，只有 `/api/loot*` 回 503。loot+ 捡的尸体算进这趟移动的 `looted`。

lootplus 和 longmove 的测试从 246 / 352 条涨到 272 / 364 条。两张变异表在 95f5663 上全部重跑，没有一条是靠语法错误被杀的。我另做的 13 条变异里有 5 条存活，对应几条没有测试的规则：没有 id 的剩余物品；"再走一次"被推迟；等着的 summary 在退出、mode off 或第二次陪走被打时要先写出。

<details>
<summary>Issues (4)</summary>

1. **方式 2 下从控制台退出仍按 A 类**（中，confirmed）：控制台的退出顺序在 `heal-guard-app/main.js:438-442` 和 `:643-656`：先 `longmoveStop()`（`POST /api/longmove/stop`，回 stopping 后等 1.5 秒），再写 stop 文件。walker 在下一个 tick 走 `longmove/engine.py:1059-1061` → `_stop` → `_end`（`:1596-1601`）→ `_lp_end(…, "longmove stop")`，loot+ 按 A 类结束。等 `longmove/__main__.py:98-108` 的 `shutdown` 调 `looter.stop("exit", halt=True)` 时，已经没有在跑的一轮。场景：委托轮里 loot+ 派 Owenheal 去 20 码外的尸体，用户关控制台，Owenheal 会一直走到尸体，没人看着。改法：让控制台退出时的停止带一个退出标记，例如 `POST /api/longmove/stop` 的 body 带 `{"exit": true}`，由 `request_stop` 记下；walker 处理这个请求时先调 `looter.stop("exit", halt=True)`，再 `_stop`，顺序和 `shutdown` 一样。另一种是请 Supervisor 明确"控制台退出 = walker 请求停止 = A 类"，再改两份 README 和 `test_the_exit_during_a_handed_over_run_is_b_for_lootplus` 的说明。无论选哪种，都补一条按控制台顺序走的测试：`request_stop` → 一个 tick → `shutdown`。
2. **等 item_info 时这一轮结束，剩下的物品没人知道**（低，confirmed）：`lootplus/runner.py:1544-1556` 的 `rem_wait` 只在运行中的 tick 里判断；`:1847-1849` 的 `_end` 把 `first_done` 的尸体记进已完成集合。场景：Owentank 的 loot 留下缓存里没有的 Odd Stone（unique）和 Linen Cloth（bags_full），下一个 tick 有人被打（A 类）或这一轮超时（B 类），item_info 还没发出去。结果是没有 manual 行，尸体进 15 分钟的已完成集合，Linen Cloth 也没再派人去捡（探针 p1）。铁律不受影响，因为没人再捡；只是舵手不知道尸体上可能有一件蓝色拾取绑定。改法：`_end` 里对还在 `rem_wait` 的尸体，把没查到的 id 按"品质 / 绑定读不到"写 manual；或者这种尸体不记进已完成集合，留给下一轮。
3. **几条新规则没有测试守着**（低，confirmed）：我另做的变异里，下面 5 条都让 272 条测试全过。E1：`runner.py:1565` 没有 id 的剩余物品不再算受限。E11：`:1111-1112` "再走一次"的 move_to 被推迟时也清掉 `again`。E18 / E19 / E20：`:1784`、`:412`、`:676` 在退出、mode off、新的一次陪走被打时，不先写出等着的 summary。E1 是铁律的一条路，代码本身是对的（探针 p5），只是没有测试。改法：补对应的测试，并加进 `mutations_run.py`。95f5663 的"改回现读 view"变异也没进表，可以照我的 E13、E3 加进去。
4. **README 写的退出最坏耗时没算重连**（低，confirmed）：`lootplus/README.md:75` 写"最坏比 1 秒略长（一次发送加一次读）"，`longmove/README.md:67` 写"一共约 1 秒"。保持的连接闲了 4 秒以上（`collector/mcp.py:59` 的 `IDLE_REOPEN_S`）时，第一个人要先重连；connect 和 TLS 握手也各按压低后的超时算，最坏约为剩下时间的 3–4 倍。实测卡住的服务器每人约 `limit_s`（探针 p6：`limit_s` 为 0.4 时，用时 0.39 / 0.41 秒），所以这只是文字问题。改法：README 写成"每次 socket 操作（重连时含 connect / TLS 握手）各不超过剩下的时间"。

</details>

<details>
<summary>Details</summary>

## 1. 逐条核对：代码审查（3 条中、11 条低）

第 1 条（FFA 剩余物品的 unique 蓝色拾取绑定漏查）已修。`_loot` 有剩余物品时设 `rem_wait` 并调 `_leftover_check`（`runner.py:1543-1546`、`:1549-1585`）；原来 `_bags_full` 里的关闭分支删掉了，`_bags_full` 只处理已经查过上限的 bags_full 物品。上一轮的探针场景（Linen Cloth bags_full 加 Emberstone Staff unique）现在是测试 `test_a_unique_rare_bop_left_beside_a_bags_full_item_closes_the_corpse_at_once`。另有 4 条测试守着：缓存没有的物品等 item_info；等待期间没人 loot；`after_looters` 的第二道检查；bags_full 派给空格最多的人。`mutations_run.py` 里 "1: …" 的 4 条变异都被杀。各条路的探针见第 4 节。

第 2 条（主力一份记录读不到，全队按"换了地图"散掉）已修。`_member_step` 只在两边地图都读得到、又不相同时才算换地图（`:1086-1088`）。主力读不到不满 3 秒时，`_tick` 在 `:467-468` 直接返回；满 3 秒时，`_a_reason` 在 `:690-692` 按 A 类结束。之后的人一份读不到也照等 3 秒（`:983-986`）。有 4 条测试（读不到一份时陪走照常、3 秒 A 类、之后的人照拿自己那份、另一张地图），对应的变异都被杀。战斗开始时的情况见第 5 节。

第 3 条（按怪的 id 永久记的 Y4 基线和拾取时刻）已修。`_note_record` 对记录里每个活怪调 `_respawned`（`:506-508`、`:618-631`）；`_close` 和 `_end` 经 `_mark_done` 跳过本轮里已经重生的尸体；`_expire` 把 `can_seen` / `loot_t` 也按 15 分钟清掉（`:613-616`）。`done_ids` 的处理按 Supervisor msg_3dd6f82ec015。采集器的 `mobs` 只收 `alive` 不为 false 的实体（`collector/record.py:179`），同一轮里一个人看到怪还活着、另一个人看到尸体时，`_respawned` 先清基线，紧接着 `saw_can` 又按这份记录的时刻写回去，所以不会误清。

低项第 4 条（配置读不了）已修：`config.read` 对读不了或不是 JSON 对象的文件回 None，`_reload` 写一行 `kept: true` 的 config，保留上次的好值，auto_off 不解开（`config.py:150-171`、`runner.py:256-262`）。上一轮的探针现在是测试 `test_an_unreadable_config_keeps_the_last_good_values`。第 5 条（平局门槛的浮点边界）已修：门槛也取 2 位小数（`gear.py:242`），测试枚举了 ±200 以内全部 4000 个边界。第 6 条（bags_full 里缓存没有的物品）并进了第 1 条的修法。第 7 条（换第一拾取人时记录里没有这具尸体）已修：`_pick_first` 记下 `refirst_t`，等下一份看得到它的记录，`corpse_s` 兜底（`:1170-1196`）。第 8 条（"不在旁边"只重试 loot）已修：先补一条 move_to，再 loot（`:1106-1112`、`:1503`）；推迟时的分支没有测试（Issue 3 的 E11）。第 9 条：loot_assign 传物品 id，回复的 `item` / `to` 和计划不一致时，写 error 和 manual（`:1737-1751`）。第 10 条：`GET /api/loot` 在锁里读（`lootplus/http.py:44-50`）。第 11 条：视野缓存后备只用 `age_s` ≤ 10 秒的条目，没有 `age_s` 的不用（`:857-859`）。第 12 条：start 行有 `method`，summary 的 `escort_hit` 有 `max_s`，auto_off 行有 `runs` / `halted`。第 13 条：destroy_item 之前再查一次清理级别（`:1327-1328`）。第 14 条：补了"每人每 tick 一个动作""另一张地图""bags_full 派空格够的人""loot_assign 失败换下一个人"4 条测试，都进了 `mutations_run.py`（14a–14d），都被杀。

## 2. 逐条核对：宿主审查（10 条低）

第 1 条（锁外等待的两条新规则没有测试）已修：`test_a_busy_refusal_s_pause_holds_no_lock`（X1）和 `test_a_mark_between_the_wait_and_the_lock_is_waited_for`（X2）。X2 是单线程，在第一次 `pace_wait` 里注入别的线程的 mark，结果是确定的。X1 用真线程，但等待都有上限（`entered.wait(5)`、`halt.join(2)`、finally 里放开）。代码正确时，只有机器 2 秒内跑不完一次假调用才会失败；代码错误（等待放回锁里）时，halt 一定被挡住。两条测试各连跑 200 次，0 次失败，单次最慢 0.07 秒；当时两张变异表正在跑，机器满载。X1、X2 两条变异都被杀。

第 2 条（`_enter` 的裸 `acquire`）已修：`pace_wait` 抛任何异常都先放锁再抛（`live.py:731-749`）。有测试 `test_a_pace_wait_that_raises_lets_go_of_the_lock`。526e762 把这条变异改成替换整行，之前它是靠语法错误"被杀"的；重跑时它是被这条测试杀的。

第 3 条（方式 2 下服务退出不停人）只修了一半。`shutdown` 现在先停 loot+，`main()` 的 finally 也改成调 `shutdown`，所以不经过控制台的退出是 B 类；控制台退出仍是 A 类，见第 3 节。第 4 条（退出停人最坏耗时）已修：`call_now_once` 加 `EXIT_HALT_S`，见第 6 节。第 5 条（几条宿主路径没有测试）已修：retreat / transport 的暂停（X9）、等待中读数断了（X3）、拒绝而且没有尸体（X8）、`main()` 的 finally 是 `shutdown`，各有测试和变异。第 6 条：自己和自己比的断言改成比拾取人的 move_to 次数。第 7 条：`lootplus.http` 的导入包了 try，失败时 `/api/loot*` 回 503（有真服务器测试）；`start_run` / `run_done` 回的不是 dict 时，按拒绝 / error 处理，这趟移动照常到达。第 8 条：理由含"包满"的 skip 行可以通过 `LOOT_ONLY`（`main.js:509-512`），check.js 补了这条用例。第 9 条：`run_done` 带回 `looted` 的 id，算进这趟移动的 `looted`（`engine.py:1354-1362`）；停止时也会去取结果（`:1373-1385`）。第 10 条：采集器的两处说明补了过载错误。

## 3. 控制台退出：委托轮在 `shutdown` 之前已经按 A 类结束

```
控制台 before-quit（heal-guard-app/main.js:438-442）
  longmoveStop()：POST /api/longmove/stop ──→ walker.request_stop()：phase 是 moving → stop_req
  （回 stopping，等 1.5 秒）                    下一个 tick（tick_s 1 秒）：_stop → _halt_main（停主力）
                                                 → _end → _lp_end(now, "longmove stop")
                                                 → looter.stop("longmove stop")：halt=False，A 类，不停人
  写 logs/longmove.stop ──────────────────→ 主循环 break → shutdown(walker, looter, …)
                                                 → looter.stop("exit", halt=True)：self.run 是 None，什么都不发
                                                 → stop_or_abort(walker)：已经停了
  每 0.5 秒看一次，3 秒后还在就 taskkill
```

方式 2 的委托轮只在 walker 移动中才会有，这时 `request_stop` 一定回 `stopping`。所以在用户关控制台这个最常见的退出里，委托轮总是先按 A 类结束。探针 p2 用 `test_lootplus_host` 的假 looter 走了一遍这个顺序，loot+ 收到的停止依次是 `('stop', 'longmove stop', False)`、`('stop', 'exit', True)`。然后用真 `Looter` 重放这两次停止：Owenheal 正走向 20 码外的尸体，exit 那次 `stop` 回 False，`now_calls` 为空，stop 行只有一条 `('longmove', 'A', None)`。

新测试 `test_the_exit_during_a_handed_over_run_is_b_for_lootplus` 直接调 `service.shutdown`，没有走控制台那一步，所以测不到这一点。不经委托的 loot+ 轮（`/api/loot/run`、自动）在 walker 空闲时跑，`request_stop` 回的不是 stopping，控制台不等就写 stop 文件，这时 `shutdown` 的 B 类停人会发生。缺口只在方式 2。改法见 Issue 1。按"退出标记"改时，loot+ 这一步走 exit 的 1 秒上限，所以主力的停下最多推迟 1 秒左右，和 `shutdown` 里一样。

## 4. 铁律上限：剩余物品的每一条路

```python
# runner.py:1549-1566
w = cs["rem_wait"]
ids = [x["id"] for x in w["left"] if x.get("id") is not None]
todo = [i for i in ids if info_of(self.items, i) is None and i not in self.info_failed]
if todo:                       # 缓存没有：等 item_info；这期间 _loot 对这具尸体谁都不发（:1492-1493）
    ...
    return False
del cs["rem_wait"]
capped = plan.capped_left(ids, self.items) + [None for x in w["left"] if x.get("id") is None]
```

探针 p5 让 Owenheal 有 12 格空、离尸体 3 码，这正是上一轮会被派去捡的人；Owentank 的 loot 回复带一件 Linen Cloth（bags_full）和下面一件物品：

```
cached rare BoP, reason bags_full        loots ['Owentank']  manual [5201]    how done
cached rare BoP, reason unique           loots ['Owentank']  manual [5201]    how done
cached rare BoP, reason round_robin      loots ['Owentank']  manual [5201]    how done
cached rare BoP, reason something_new    loots ['Owentank']  manual [5201]    how done
not cached, item_info says rare BoP      loots ['Owentank']  manual [990555]  how done
not cached, item_info fails              loots ['Owentank']  manual [990555]  how done
no id                                    loots ['Owentank']  manual [None]    how done
```

item_info 只在运行中的 tick 里发（`_infos` 在 `_run_tick` 里），让位、A 类、主力读不到的等待都排在它前面，所以等待期间不会多出调用。之后的人留下的物品也走同一个函数（测试 `test_nobody_loots_a_corpse_while_what_was_left_waits_for_its_item_info`）。master 分配那条路没动，仍由 `gear.capped_item` 和 `_gear_step` 守着。

缺口在等待没等到头的时候（Issue 2）。探针 p1 在 Owentank loot 之后的下一个 tick 让 Owenblade 被打，或者让这一轮超时：

```
A stop (attacked): how fighting | calls [('Owentank','loot')] | manual [] | c1 in done_ids True | info_q [990777]
timeout (B):       how timeout  | calls [('Owentank','loot')] | manual [] | c1 in done_ids True | info_q [990777]
```

下一轮会把 990777 的 item_info 发出去，但 c1 已经在已完成集合里，15 分钟内没人再看这具尸体；summary 写的是"没捡到东西"。

## 5. 主力读不到的 3 秒和战斗开始

等待写在 `_tick` 的 A 类检查之后（`:459-468`）：先 `_a_reason`（战斗、撤退、travel、让位、整轮读不到、主力换人、主力读不到满 3 秒），再查超时和开关改低（B 类），最后才是"主力读不到就这个 tick 什么都不做"。探针 p4 用一个陪走场景（Owenheal 去 25 码外，主力跟着走）跑了三种情况：主力读不到的同一个 tick 有人被打；晚一个 tick 才被打；只有读不到的主力自己在打（他那份记录里没有 combat，等恢复后才看得到）。三种都是 `how fighting`、A 类，新的 `calls` 和 `now_calls` 都是空的。A 类零调用仍然成立。等待期间读不到的主力不会多发命令，只是那两三秒里陪走的补发和下一步都停着。

## 6. 服务退出：`call_now_once`、1 秒和顺序

`shutdown`（`__main__.py:98-112`）先 `looter.stop("exit", halt=True)`，再 `stop_or_abort(walker, why)`，再 `flush_danger` / `flush_notify`；`main()` 的 finally 调它（`:243`）。loot+ 的 `_end` 在 exit 时算 `t_end = mono + 1`，每个正在走、还没到的非主力，用剩下的时间调 `_halt(n, view, limit=left)` → `call_now_once(limit_s=left)`；剩下的时间不到 0 的人记进 `halt_late`。`call_now_once`（`live.py:665-707`）的锁最多等 `limit_s`，拿不到抛 `Deferred("lock")`；没有会话就不发；会话超时在这一次调用里压到 `limit_s`，调用后恢复；丢了回答扔掉会话，抛 `lost=True`，不重发；照样记 `sent_t`。每条都有测试和变异。

探针 p6 用真 `collector.mcp.Client` 接一个本机的假 MCP 服务器，它回 initialize，但 tools/call 永远不回。`limit_s` 为 0.4 时：

```
kept connection                    0.39 s  GameError lost=True: Owenheal move_to: timed out
idle: a new connection first       0.41 s  GameError lost=True: Owenheal move_to: timed out
no session (the exit opens none)   0.00 s  GameError lost=False: … not sent: no session open
```

一个人卡住会用掉剩下的全部时间，后面的人都记 `halt_late`，这是"总共 1 秒"的规定带来的。最坏情况的文字说明见 Issue 4。

至于"`shutdown` 能不能在控制台约 3 秒结束进程之前做完"：控制台写 stop 文件后，主循环最多睡完这一轮（≤ 1 秒）、再跑一个 tick，就进 `shutdown`。loot+ 这一步正常时远小于 1 秒，卡住时约 1 秒。walker 的停止在控制台路径里已经提前做了（第 3 节）。`flush_notify` 本身的上限（3 次 orca × `notify_timeout_s`）原来就超过 3 秒，这是原有的情况，不是这次引入的。

mode off 时，探针 p7 在一趟移动中途调 `shutdown`：真 `Looter`（off）和没有 loot+ 时，退出发出的调用（2 次）和事件（`halt`、`loot_done`、`stop`）逐个相同，`logs/lootplus.jsonl` 没有多一行。walker 自己的停止对 loot+ 仍是 A 类：`_lp_end` 照旧 `looter.stop(why)`（halt=False），只是之后多取一次 `run_done` 的结果。

## 7. 实现者提的几点

退出的 1 秒从读 view 开始算，慢了就放弃全部停人：526e762 确实是这样。`/api/party` 慢到 1 秒以上时，所有人都记进 `halt_late`；view 读不到时（None），连 `halt_late` 都不记，按"A、B 同时成立按 A"处理，不发调用。用上一个 tick 的 view 更好，95f5663 已经这样改了，见第 8 节。

陪走中有人被打的那一轮，summary 行要等模块 2 放开（最多 15 秒）才写：Supervisor 已经接受。`run_done` 立刻就有结果，`/api/loot/run` 的 wait_s 不受影响。退出、mode off、auto_off、15 秒内的第二次被打，都会先把等着的那行写出来。这几处的代码是对的，但都没有测试（Issue 3 的 E18–E20）。进程被杀或崩溃时，这一行会丢。

尸体关闭时 round_robin 原因的受限物品也算，没有 id 的剩余物品按受限算：合理，和 Supervisor"剩余物品全部查上限"的决定一致。round_robin 留下的物品是轮到别人的那份，但派人去捡就等于 loot+ 决定这件蓝色拾取绑定现在归谁，按 11.4 应该只演练。没有 id 时读不到品质和绑定，按 11.4"读不到按蓝色拾取绑定算"处理。代价是这具尸体上别人的任务份额放弃了，manual 行里写了放弃的份额。没有 id 的那条没有测试（Issue 3 的 E1）。

loot+ 捡过的尸体 id 记进 walker 以后，这趟移动之后的战后拾取也跳过它们：Supervisor 已经接受。walker 对自己捡过的尸体原本就是这样（`engine.py:1445`、`loot_corpses` 的 `done_ids`），id 都是字符串，对得上。实际的差别只在 loot+ 部分捡过的尸体：留下 bags_full 的东西，或者因为受限物品而关闭。这些 walker 不会再捡；后一种正好不该再捡。

`GET /api/loot` 拿锁后最多等一个 tick 才回答：可以接受。POST 的三个接口原来就在锁里，仓库里没有轮询这个接口的客户端。要注意的是一个 tick 可能比 1 秒长得多：walker 的 `call_patient` 回忙后的等待（1 + 2 + 3 秒）和停主力的 `call_now`（5 秒超时、重发一次）都发生在 tick 里、锁里。调用方的超时应该按 10 秒左右设。测试 `test_state_is_read_under_the_lock` 只在代码错误时可能因为负载漏报，不会误报（连跑 200 次 0 失败）。

## 8. 补充提交 95f5663：退出用上一个 tick 的 view

`_tick` 每次把读到的 view 存进 `self.last_view`（`runner.py:447`）。`_end` 在 exit 时用 `view = self.last_view`、`rec = self.live.record()`（`:1800-1801`），其他 B 类停止照旧现读两样。记录还是现读，所以上一个 tick 之后才开打的照样按 A 类处理：我把这次读记录改成 None（E3），`test_a_and_b_at_once_is_a` 的"exit while someone fights: A"就失败了。把它改回现读 view（E13），新测试 `test_the_exit_reads_no_view_and_stops_them_at_the_last_tick_s_positions` 失败；去掉 `self.last_view = view`（E5），3 条测试失败。`last_view` 只在不是 off 的 tick 里更新。mode off / auto_off 时，正在跑的一轮在 off 那个 tick 就按 B 类结束了，用的是现读的 view，所以退出时不会拿到很旧的 view。上一个 tick 的 view 是 None 时，退出不停人，也不记 `halt_late`。这和其他 B 类停止"view 读不到就不发"一样，属于失败时什么都不做。

一个取舍记在这里，不算问题。view 里的位置本来就来自采集器的记录（`longmove/live.py` 的 `compose`），而退出时记录已经现读了，可位置和"到了没有"仍用上一个 tick 的。停人点因此最多旧一个采集轮（约 1 秒，跑动约 7 码），他会往回走这一段。Supervisor msg_da4ee6e50882 定的是位置也用上一个 tick 的 view，新测试也按这个写。如果以后想让他停在当时的位置，可以只把模块 2 的状态（main / travel / retreat）取自 `last_view`，位置取自现读的 `rec["members"]`。

95f5663 的 README 改了"一共 1 秒"的起点，补了"退出时不再读 view"。变异"改回现读 view"在提交说明里说被抓住，但没写进 `mutations_run.py`（Issue 3）。

## 9. 测试和变异

副本是 `%TEMP%\2\lpfu\` 下的 `git archive`：`526e762`、`95f5663`，以及 `95route`（95f5663 加主工作树未提交的 `route/`，只读拷贝）。环境变量设 `PYTHONIOENCODING=utf-8`、`PYTHONDONTWRITEBYTECODE=1`。95f5663 上：lootplus 272、longmove 364、collector 280、common 160、decide 1142，全部 OK；`95route` 上 longmove 364、route 30，全部 OK；526e762 上 lootplus 271、longmove 364，全部 OK。check.js 在 95f5663 副本里跑，`heal-guard-app\node_modules` 和 `logs` 用 junction 指向主工作树同名目录，跑完用 `rmdir` 删掉了 junction：79,756 条通过，0 失败，真实日志 38,375 行，0 行没有格式。

两张表不能直接在副本里跑，因为它们自己会从 `git archive HEAD` 建副本，而 `%TEMP%` 不是 git 仓库。所以我写了 `mutdrive.py`：从 95f5663 副本导入两张表的 `MUTATIONS`，在另一个可以随便改的副本上逐条替换（每段原文要正好出现一次），子进程设 `PYTHONDONTWRITEBYTECODE=1`，每次运行前删 `__pycache__`，finally 里写回原字节，`TARGETS` 和表里的相同。结果：`mutations_run.py` 124 条全部被杀，0 条原文对不上，用时 1312 秒；`mutations.py` 145 条全部被杀，0 条原文对不上，用时 946 秒。为了查有没有假杀，我比对了每条被杀变异的测试条数：除了 "_send: the wait outside the lock"（MW），其余都是在跑满全部测试（lp 272、host 23、live 23）后断言失败，没有一条靠语法错误或导入失败。MW 是让测试挂住、等 600 秒超时被杀的，上一轮已经记过。实现者说 526e762 之后只重跑了改过的两条，这一说法成立：526e762 只加了一条测试、改了一条变异的原文，不会让别的变异活过来；95f5663 之后的全表重跑也没有存活。

我另做的 13 条变异：E2（item_info 失败的物品再等一次）、E3、E5、E8（看到尸体的记录不结束换第一拾取人的等待）、E13、E21（`loot_t` 不清）、E34（没有 `age_s` 的视野缓存条目也用）、E35（主力读不到时这个 tick 照样往下走）被杀；E1、E11、E18、E19、E20 存活（Issue 3）。

探针脚本在 `%TEMP%\2\lpfu\probes\`：`p1_remwait_a_stop.py`、`p2_console_quit.py`、`p4_main_unread_fight.py`、`p5_cap_paths.py`、`p6_call_now_once_timing.py`、`p7_off_exit.py`、`p8_flaky.py`；输出在 `tests-*.txt`、`mut-run.txt`、`mut-unit.txt`、`mut-extra.txt`。

审查开始后，worktree 里出现过未提交的 `lootplus/runner.py`、`test_runner.py` 修改，后来作为 95f5663 提交了。我只读过它们，没有改动。

</details>

<details>
<summary>File map</summary>

- `lootplus/runner.py`：`_leftover_check` / `rem_wait`（剩余物品全查上限）；`_unread`、主力读不到的等待和 3 秒 A 类；两边地图都读到才算换地图；`_respawned` / `_mark_done`、基线表按 15 分钟清；`_pick_first`（`refirst_t`）；"再走一次"（`again`）；loot_assign 传 id、核对回复；视野缓存按年龄过滤；start 行的 `method`、summary 等模块 2 放开再写（`escort_watch["summary"]`）、auto_off 的 `runs` / `halted`；destroy 前再查级别；`_halt(limit)` / exit 的 1 秒和 `halt_failed` / `halt_late`；`run_done` 的 `looted`；95f5663 起 exit 用 `last_view`。
- `lootplus/config.py`：`read()`（读不了回 None）和 `load()`。
- `lootplus/gear.py`：平局门槛取 2 位小数。
- `lootplus/http.py`：`GET /api/loot` 在锁里读。
- `lootplus/README.md`：上面这些的说明。
- `lootplus/tests/*`：`CodeReview` 类（23 条）、config / gear / http 各一条、假 Live 的 `call_now_once`；两张变异表扩到 145 / 124 条。
- `longmove/live.py`：`call_now_once`；`_enter` 在 `pace_wait` 抛异常时放锁。
- `longmove/__main__.py`：`shutdown` 先停 loot+ 再停 walker，`main()` 的 finally 调它；删掉 `after_stop`。
- `longmove/engine.py`：`start_run` / `run_done` 回的不是 dict 时的兜底；`_lp_looted`（loot+ 捡的尸体算进 `looted`）。
- `longmove/http.py`：`lootplus.http` 的导入包 try，失败时回 503。
- `longmove/README.md`、`longmove/tests/test_http.py`、`test_lootplus_host.py`、`test_engine.py`：说明和测试（X1、X2、`_enter`、`call_now_once`、X3 / X8 / X9、退出顺序、`main()` 的 finally、503、looted）。
- `collector/runner.py`：两处说明补了过载错误。
- `heal-guard-app/main.js`、`test/check.js`：包满的 skip 行通过 `LOOT_ONLY`，加一条用例。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-run diff e248d84 95f5663`。审查期间没有调游戏服务器、`events` 和 8771 / 8772，没有重启进程；没有写主工作树，只在 junction 存在期间通过它读了主工作树的 `logs` 和 `node_modules`。

</details>

VERDICT: NEEDS_CHANGES
