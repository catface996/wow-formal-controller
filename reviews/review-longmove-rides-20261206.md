# 长途移动：坐矿道地铁和坐船

这次提交让长途移动自己坐矿道地铁和船。地铁是 `longmove/links.json` 里一条 type 为 tram 的连接，由 `live.make_route` 并进 route 的规划；船沿用 route 已有的 boat 段。`Walker._ride` 分步执行（地铁：enter → station → board → ride → leave → exit；船：dock → board → ride → leave），五人同一轮上车、同一轮下车，有人上去有人没上去时带 `split` 停下。车和船的位置、停靠状态和 `departs_in_sec` 来自采集：collector 把每个人 look 里的 `transports` 写进快照，长途移动不自己调游戏。

Watch for：`live.member_view` 没有带上 `transports`，实机上 walker 永远看不到车和船，每次乘车都会等到超时停下（confirmed）；走进地铁入口时的读图发生在前一个步行段，按步行段的规则 5 秒读不到、或主力一换人就停（likely）；上车那一轮之后马上来的停止请求会给车上的主力发 move_to（confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

walker 的 view 不是快照本身，而是 `live.compose` 用 `member_view` 挑过字段的副本。`member_view` 没有 `transports`，所以 `_cars` 在服务里永远是空的。这和实地测试 1 的 `Live.clock` 是同一类问题：只有模拟世界才有的依赖。

阶段机上车、下车都靠 walker 自己记下的成功调用（`boarded`、`left`），再加上 status 里的 `transport` 标志。缺口在两头：一个人都没上去也会报 split；下车要求每人都有一次成功的 leave_transport，回答丢了的人永远算"没下来"；坐车途中没人核对上了车的人是不是真的在车上，少了人最后只会表现成下车超时，不报 split。

换地图有两处。出站的读图发生在乘车段里，`load_max_s` 和主力换人的容忍都生效。进站的读图却发生在前一个步行段：步行的容差 8 码比入口触发器的半径 10 码小，代码本来就打算靠地图变化结束这一段，所以主力通常是在步行段里读图，按 5 秒读不到、主力一换人就停的规则处理。

"车上的人不收 move_to"靠 `self.aboard`，它在每轮开头用 status 标志算出来。停止请求在它更新之前处理，而上车后的头一两轮它还是 false，这时停下会给车上的主力发 halt。

坐船时，等船阶段把每个人拉到码头点 15 码内，而除了奥伯丁 293:17，码头点都是船在水上的停靠点。同一港口两条船线相距约 200 码，不会认错船；部落飞艇塔只隔 50 到 60 码，会认错。

上车时机用的是快照里原样的 `departs_in_sec`。快照最多 3 秒旧，五个 board 又是一个接一个发的，6 秒的余量会被吃掉大半。

采集这边只加不改，读快照的模块都按字段白名单取值，也没有多调游戏；唯一的出入是读不到的成员 `transports` 是 null，不是 README 写的列表。

模拟里的 status 是即时的，入口触发器和步行容差一样大，车每次都在停靠刚开始时被赶上。所以上面这些路径，加上 `min_board_s` 的门槛，都没有会失败的测试。

<details>
<summary>Issues (18)</summary>

1. **view 里没有 transports（必须修）** — `live.member_view` 加上 `transports`，再加一个"engine 读的成员字段 member_view 都有"的契约测试。
2. **入口读图按步行段处理（必须修）** — 让步行到入口在触发器外结束（`_tol` ≥ 12），或把这一段当 riding；`last_mp` 跨地图时不 halt。
3. **上车后停止会 halt 车上的主力（必须修）** — `_stop` 除了标志，再看 `r["boarded"] - r["left"]`。
4. **没人上车也报 split** — 没人上车就回到 station / dock 等下一班；board 阶段把没上去的人带到车旁。
5. **下车完成条件和途中少人** — 按 leave 之后读到的 status 判断下车；ride 阶段核对 `boarded` 的标志，少人就带 split 停下。
6. **departs_in_sec 没扣快照年龄** — 扣掉 `now - ts`，门槛留出调用时间，board / leave 并发发出。
7. **等船时走进水里** — 站在前一段的终点，不 move_to exact=False 的码头点；`ship_near_yd` 和 `ship_board_yd` 对齐。
8. **暂停算进乘车超时** — `_resumed` 在 enter / station / dock 时重置 `r["t0"]`。
9. **跨地图超时不报 split** — enter / exit 超时时，人分在两张地图就 `split=True`。
10. **飞艇塔会认错船** — 有人规划飞艇之前，按航线或名字匹配船。
11. **谁都没下来时停在车上** — 回到 ride 阶段，等车再停到 `arrived_at` 时下车。
12. **跨大陆后船的 id** — 第一次跨大陆坐船时确认 id 不变；退路是在车上时取离主力最近的船。
13. **乘车时治疗、法师收 move_to** — 在 README"谁在控制角色"里写明，或在站台上让他们的守护自己跟随主力。
14. **主力换人超时的措辞** — 超时原因写成主力换了人，而不是"读不到"。
15. **far 的余量超过游戏上限** — `reach + 2` 按 15 / 40 码截断。
16. **文档、日志噪音和小问题** — 补 README 的 wait_key、`ride_stage`、split 说明和日志事件；减少重复的 leave 和每轮的 board 日志；关掉 `test_http.py:162` 的文件。
17. **测试缺口** — `World` 加 status 延迟、10 码触发器和短停靠的 `Shuttle`，补"测试覆盖"一节列出的用例。
18. **实地确认 look 里的 transports** — 修完第 1 条后，看一次站台上真实快照里的 `transports` 不为空。

</details>

## 必须修

### 1. 实机上看不到车和船：`transports` 没进 walker 的 view（confirmed）

位置：`longmove/live.py:44-50`（`member_view`）、`longmove/live.py:88-100`（`compose`）、`longmove/engine.py:698-706`（`_cars` 读 `m.get("transports")`）。

`member_view` 只返回 id、pos、map、life、combat、attacked、flying、transport、swimming、hp_pct、mana_pct。`compose` 用它构造每个成员，所以 `_cars` 永远返回 `{}`。地铁会在站台上等到 `station_max_s`（240 秒），停下说"等了 240 秒没有地铁车靠站"；船在码头等 `boat_wait_max_s`（900 秒）后停下。服务里没有一次乘车能成功。

测试没发现，是因为 `World.view`（`longmove/tests/test_engine.py:70-75`）直接交出带 `transports` 的成员字典，而 `compose` 的测试（`longmove/tests/test_http.py:194`）只检查 main、travel、hp、mana。

建议：`member_view` 加上 `"transports": m.get("transports") or []`（第 6 条要用 `read_ts` 的话一起带上）。再加一个契约测试：从 `engine.py` 源码里找出所有成员字段（`.get("…")` 读的键），断言 `member_view` 的输出都有，做法和 `test_http.py:139` 检查 deps 方法的测试一样。

### 2. 地铁入口的读图落在步行段：5 秒读不到或主力换人就停（likely）

位置：`longmove/engine.py:279-293`（`riding` 只在当前段是 boat / link 时为真）、`longmove/engine.py:458-459`（步行到连接前的容差 8 码）、`longmove/engine.py:494-501`（靠地图变化结束步行）。

入口触发器 2175 / 2173 的半径是 10 码（`area_triggers.csv`；`test_http.py:166` 也断言 tol 小于半径，"the walk ends inside the trigger"）。主力离中心 10 码时就被传送，而 `_arrived` 要 8 码以内；快照每秒一次，主力每秒跑 7 码，只有碰巧在 8 到 10 码那一小段被读到，步行段才会先结束。多数情况下主力是在步行段里进入读图的：

- look 读到 level 0，记录里 life 是 None，按 `unread_max_s` 5 秒算，超过就停下："Owentank 连续 5 秒读不到"；
- 读图超过 `main_hold_s` 6 秒（`common/config.json`）时 module 2 把主力交给 Owenlight；坦克读回来后，module 2 晚一轮才换回，第 292 行在 `_walk` 看到地图变化之前就停下："主力从 Owentank 变成了 Owenlight"；
- 停下时 `_halt_main()`（`engine.py:406-417`）用 `last_mp`，那是 0 号地图的坐标，而主力已经在 369 号地图。

作者自己的读图测试用的是 12 秒（`test_engine.py:630-643`），比两个限制都长。

建议：二选一。让步行到地铁入口的这一段在触发器外结束（`_tol` 至少 12 码），由 enter 阶段带大家走进去，enter 阶段已经用 `load_max_s` 和主力换人容忍；或者在 tick 里把"当前是步行段、下一段是 tram 连接、主力最后出现在入口 20 码内"也当作 riding。另外 `last_mp` 记下地图，地图不同就不发 halt。测试：模拟里触发器半径 10 码，主力在入口读图 12 秒。

### 3. 上车后紧接着停止，会给车上的主力发 move_to（confirmed）

位置：`longmove/engine.py:263-265`（停止请求在第 294 行之前处理）、`longmove/engine.py:251-256`（`stop()` 直接调 `_stop`）、`longmove/engine.py:294`（`self.aboard` 只看 status 的 transport 标志）、`longmove/engine.py:419-421`（`_stop` 只在 `self.aboard` 为假时 halt）、`longmove/engine.py:788`（上车）。

第 T 轮：第 294 行算出 `aboard = False`（这时还没人上车），然后 `_board` 让五人上车。T+1 轮之前，控制台的一键停止、强制结束或退出到达（README：这些都先停长途移动），`_stop` 看到的还是 T 轮的 false，于是 `_halt_main()` 给已经在车上的主力发 move_to。就算到了 T+1、T+2 轮，只要上车之后的 status 还没读到（`status_s` 1 秒；status 读失败时记录会一直保留上一次成功的 status），第 294 行算出来的也还是 false。游戏工具明确说在车上不要 move_to。

建议：`_stop` 判断"有人在车上"时，除了标志，再看 `self.r`：`self.r and (self.r["boarded"] - self.r["left"])` 非空就不 halt。测试：上车那一轮之后立刻 `request_stop()`，断言主力没收到 move_to。

## 应该修

### 4. 一个人都没上去也报 split，而且直接停下（confirmed）

位置：`longmove/engine.py:728-729`（全部失败也设置 `r["car"]`）、`longmove/engine.py:789`、`longmove/engine.py:792-800`。

和实地测试里错过车是同一种情况：车在快照和调用之间开走了，或者大家都"太远"，五个 board 全部失败，进入 board 阶段。车一开走，第 798 行停下："Owentank、……没上去，已经在车上走了，队伍分开了"，`split` 为 true，"已经在车上"的名单是空的。其实谁都没上车，等下一班就行。

另外 board 阶段只重发 board，不让没上去的人往车那边走；因为"太远"失败的人会一直失败到车开走。

建议：`boarded` 为空、也没人的标志是 true 时，回到 station / dock（`car`、`origin` 清空）等下一班；只有有人在车上时才报 split。board 阶段给没上车的人（他们不在车上，可以 move_to）发往车旁走的命令。

### 5. 下车完成要求每人一次成功的 leave_transport；车上少了人发现不了（confirmed）

位置：`longmove/engine.py:819-826`（完成条件）、`longmove/engine.py:829-836`（只有调用成功才进 `left`）、`longmove/engine.py:803-817`（ride 阶段）、`longmove/live.py:33`（leave_transport 不重试）。

下车阶段要等所有人的标志都是 false，并且 `left` 包含所有人；`left` 只收调用成功的人。两种情况会卡住：

- leave_transport 的回答丢了：人已经下来了，但没进 `left`；下一轮再发，游戏回答不在车上，又失败。20 秒后停下，"有人 20 秒没下来"，`split` 为 false，而五个人都站在站台上。
- ride 阶段从不核对上了车的人是不是还在车上（标志或位置）。如果有人其实没被带走，他留在 2500 码外的起点站；到站时他的 leave 失败，结果同上：20 秒超时，原因写成"有人没下来"，`split` 为 false，队伍分开这件事没有报出来。

建议：成员在晚于 leave 调用读到的 status 里标志为 false，就算下来了（需要 `compose` 带上 `status_age_s`，或者按快照 ts 加一个 status_s 判断）。ride 阶段在上车后过了 2 × status_s + 1 秒之后，要求 `boarded` 里每个人的标志都是 true（或者离车 30 码内）；不满足就停下，`split` 为 true，写出是谁。

### 6. `departs_in_sec` 没扣快照的年龄，五个 board 是串行的（likely）

位置：`longmove/engine.py:781-782`、`longmove/engine.py:717-727`、`longmove/config.py:46`。

第 782 行拿快照里原样的 `departs_in_sec` 和 `min_board_s`（6 秒）比。快照最多 3 秒旧（`collector/snapshot.py` 的 `is_stale`：max(3, 2.5 × poll_s)），`_board` 又是一个服务器接一个服务器地发，每次一个 MCP 往返。例子：快照 2.5 秒旧，读到还剩 7 秒，实际只剩 4.5 秒；五次调用如果各要 0.5 到 1 秒，最后一两个人在车开走后才发出，于是进入 board 阶段，然后 split（或者第 4 条的情况）。

建议：用 `left - (now - v["ts"])`（或者成员的 `read_ts`，现在 `compose` 把它丢了），门槛再加上调用的时间（例如 `min_board_s + 0.5 × 人数`）。五个 board 并发发出：`Live.call` 每个成员有自己的服务器和锁。leave 同理。

### 7. 坐船时把人往水上的停船点拉（likely）

位置：`longmove/engine.py:757-766`；`route/world.py:129-140`（HEAD）；`route/config.json` 的 `dock_points`。

等船阶段把每个离 `seg.from.pos` 超过 15 码的人 move_to 过去。route 里没有实测码头点的码头，坐标就是"the ship's own stop, out on the water"（exact=False，容差 40）；`dock_points` 只有 293:17（奥伯丁）一个。前一个步行段在 40 码内就结束（`engine.py:456-457`）。于是在米奈希尔、藏宝海湾、棘齿城、塞拉摩、鲁瑟兰村，站在栈桥上离停船点超过 15 码的人会被一直往停船点（`coords.json` 里 z 为 0.0）走，走下栈桥进水。在水里能不能 board（甲板"上下 15 码内"）不知道，游泳还会触发守护的呼吸判断。

建议：站在前一个步行段结束的地方（等船阶段开始时主力的位置，或那一段验证过的 actual_end），只要求离停好的船 `ship_board_yd` 以内；不要 move_to 一个 exact=False 的码头点。另外让 `ship_near_yd` 不大于 `ship_board_yd` 加站位的余量，认下的船一定从站的地方够得着。

### 8. 暂停的时间算进了乘车各步的超时（confirmed）

位置：`longmove/engine.py:371-381`（`_resumed`）、`longmove/engine.py:305-318`。

enter、station、dock 三步会因为战斗暂停，打完还可能休息最多 120 秒（`rest_max_s`）。`_resumed` 会重置飞行集合的计时和步行的历史，但不动 `r["t0"]`。在铁炉堡入口打一架再休息，一恢复就会停下："X 60 秒没走进地铁入口"；在站台上同理："等了 240 秒没有地铁车靠站"。README 说暂停的时间不算进计时。

建议：`_resumed` 里，`self.r` 在 enter / station / dock 时把 `r["t0"]` 设成 now、`r["sent"]` 清空。

### 9. 进站、出站超时停下时人分在两张地图，`split` 却是 false（confirmed）

位置：`longmove/engine.py:748-749`、`longmove/engine.py:845-846`。

有人一直走不进入口（卡住，或被别的命令拉走）时，停下时四个人在 369 号地图、一个人在 0 号地图，页面不显示分开。出口同理。

建议：这两处停下时，有人在 `tram_map`、有人不在，就 `split=True`。

## 备注

### 采集的改动（问题 5）

`MEMBER_KEYS` 多了 `transports`：读得到的成员写 `transports_of(lk)`，读不到的成员是 None（`dict.fromkeys`），README 写的是列表，要么改文档，要么写 `[]`。读快照的模块都按字段白名单取值（`common/indicators.member`、`longmove/live.member_view`；decide 通过 indicators 读；sightings 用 look 原文），所以不受影响。代价是每个成员在看得到交通工具时多几百字节，没有多调游戏。

修完第 1 条后要实地确认一次：采集的 look 带 `kinds: ["creature", "player"]`（`collector/runner.py:35`）。工具说明里 `transports` 是单独的列表，应该不受 kinds 影响，但要看一次站台上真实的 `data/snapshot.json`，`transports` 不为空。

### 两条船线同一个港口（问题 4）

用 `coords.json` 里交通工具的停靠点量过。联盟的船：同一港口两条线的停靠点相距约 196 码（米奈希尔 292:8 和 295:7）和 198 码（奥伯丁 293:17 和 295:24），`ship_near_yd` 60 码不会认到另一条线的船。部落飞艇塔：奥格瑞玛 285:20 和 302:7 相距 50.4 码，幽暗城 301:21 和 302:28 相距 57.8 码，格罗姆高 285:4 和 301:5 相距 60.4 码；60 码会认错，`_cars` 也不按名字或航线匹配。这支联盟队伍走不到，但在有人规划飞艇之前，要按航线匹配船。

### 其他

- 下车时所有人的 leave 都失败、车又开走（`engine.py:827`、`837-838`）：一直发到 `leave_max_s`，然后在五个人都在车上往回走时停下。队伍在一起，不算 split；可以改成回到 ride 阶段，等车再停到 `arrived_at` 附近时再下。
- ride 阶段按 id 找车（`engine.py:791`、`807-808`）。如果船跨大陆换地图后 id 变了，walker 会一直等"看不到它"到 `ride_max`。第一次跨大陆坐船时确认一下；简单的退路是在车上时取离主力最近的船。
- 乘车各步也给 Owenheal、Owenfrost 发 move_to（`engine.py:750-751`、`772-775`、`848-849`，没用 `follow_skip`），可能打断他们打完之后的读条。README"谁在控制角色"里写一句。
- 乘车时主力换人当成读不到（`engine.py:283-284`），超过 `load_max_s` 后停下的原因写成"Owentank 连续 45 秒读不到"，即使坦克读得到。改一下措辞。
- `far` 用的是 `reach + 2`（`engine.py:780`）：`board_yd` 最大可配到 15（`config.py:45`），就成了 17 码，超过游戏的 15 码；船 38 + 2 正好 40。按游戏的上限截一下。
- 日志噪音：下车阶段对已经下来、但标志还没更新的人重发 leave_transport（`engine.py:829-836`），每次留下一条 call_failed；board 阶段每轮记一条 board。
- 文档：README 接口表里的 wait_key 没有 enter / car / ride / exit，也没写 `ride_stage`；split 的说明还是"有人已经在天上"；日志一节没有 board / ride_stage；engine 文档字符串里"Every stop outside the air stops the main"现在多了乘车这个例外。
- `test_http.py:162` 打开 CSV 没关（ResourceWarning）。

### 测试覆盖（问题 6）

下面这些行为，实现坏了也没有测试会失败：

- 第 1 条：没有测试检查 `compose` / `member_view` 带上 `transports`；`World.view` 绕过了 Live。
- 第 2 条：模拟里触发器是 8 码，和步行容差一样，而且 `advance` 先查触发器再移动（`test_engine.py:134-137`），walker 总会先在 0 号地图上看到主力在 8 码内，`_walk` 里靠地图变化结束的分支（`engine.py:498-501`）从来没跑过。入口没有读图；乘车时主力换人的容忍（`engine.py:283-284`）也没有测试。
- 第 3 条：模拟里 status 标志是即时的；`World.call` 对车上的人发 move_to 也照收（`test_engine.py:95-97`，`advance` 里车上的人忽略 goal，`test_engine.py:131`），不会报错。只有顺利那一趟断言了上车到下车之间没有 move_to（`test_engine.py:616-617`），没有"上车后立刻停止"的测试。
- `min_board_s` / `min_board_ship_s`：推算过，地铁那一趟在车停靠的第一轮就上车，还剩约 14 秒；船那一趟还剩约 16 秒。删掉第 782 行的时间判断，两个测试照样通过；`test_engine.py:662` 的 `>= 10` 区分不了。
- board 阶段：全部失败（第 4 条）、重试成功、"太远"，都没有测试。
- 下车：部分人下来后车开走（`engine.py:827-828` 的 split）、回答丢失（第 5 条）、谁都没下来，都没有测试。
- ride 阶段：看不到车、有人没被带走，没有测试。
- 出口只测了铁炉堡到暴风城；把出口写死成暴风城那个也能通过。
- enter / station 期间暂停（第 8 条）、进站出站超时时人分在两张地图（第 9 条），没有测试。
- 船：码头点在水上（第 7 条）、两条船，没有测试。

建议给 `World` 加三样东西：status 延迟一轮（map、transport 用上一次 advance 的值）；触发器半径 10 码，大于步行容差；停靠时间短（6 到 8 秒）、队伍在停靠中途才到的 `Shuttle`。

### 跑过的测试

`python -m unittest discover -s longmove/tests -t .`：50 个，OK。`python -m unittest discover -s collector/tests -t .`：97 个，OK。只有 ResourceWarning。工作区的 `route/` 有不属于这次提交的未提交改动；`make_route` 只用到 HEAD 里就有的 `route.config.path_of` 和 `RouteService(cfg, links)`。

<details><summary>文件</summary>

- `longmove/engine.py`：`_ride` 阶段机、`_cars`、`_board`、`_resend`；tick 里乘车时的读不到 / 主力换人容忍、跳过暂停；`_stop` 在车上不 halt；步行段靠地图变化结束；`state()` 加 `ride_stage`
- `longmove/config.py`：乘车的超时、距离、门槛；`tram_exits`、`tram_platforms` 和它们的校验
- `longmove/links.json`：矿道地铁连接（两头是入口触发器 2175 / 2173）
- `longmove/live.py`：`make_route` 把 route 的连接和 longmove 的连接合在一起
- `longmove/README.md`：坐地铁和坐船一节、流程图、配置表
- `longmove/tests/test_engine.py`：`Shuttle` 模拟和 `Riding` 测试；删掉"坐船交回"的测试
- `longmove/tests/test_http.py`：地铁连接坐标、规划器拿到连接
- `collector/record.py`：`transports_of`、`MEMBER_KEYS` 加 `transports`
- `collector/tests/test_record.py`、`collector/README.md`：对应的测试和说明

完整 diff：`git diff d4336f3 8c92e88`
</details>

NEEDS_CHANGES
