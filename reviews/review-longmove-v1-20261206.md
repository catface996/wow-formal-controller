# 长途移动 v1：用寻路模块规划路线，带五个人步行、坐飞行点到目的地

审查范围：`git diff fbf0f31 c77d1ed`（2026-12-06），新包 `longmove/` 和控制台的「长途移动」按钮。严重程度分 必须修 / 建议修 / 小问题；把握程度分 已确认（读代码、用测试里的模拟世界或本机小实验复现）/ 很可能 / 可能。只读审查：没有调用游戏工具，没有启动服务，没有改代码；`python -m unittest discover -s longmove/tests -t .`（25 个）和 `node test\check.js`（302912 项）都通过。行号都对应 c77d1ed；审查期间工作区里 `heal-guard-app/main.js`、`longmove/__main__.py`、`longmove/http.py`、`longmove/tests/test_http.py` 出现了别人的未提交改动（plan 的 `--from` 等），不在本次范围内。

这次提交新增 `longmove/`：`engine.Walker` 每秒一轮，按 `route/service.py` 的计划逐段走。步行段由主力沿 path_plan 路点每次 move_to 40 码，其余四人用服务器 follow 跟着；飞行段在视野里找飞行管理员，五人走过去，逐个 flight_map 确认都有目的地航点后逐个 fly；船、连接、炉石停下交回。暂停跟着模块 2 的 travel 状态：hold 时继续走，released / fight 时停，还是 travelling 时给 2 秒宽限；HTTP 服务只收 JSON、只收无 Origin 或本页发来的 POST，控制台第一次点按钮时把它作为子进程启动。每步 40 码让“打起来以后主力还会跑多远”有了上限，这是这版最重要的安全设计。

**Watch for:**
- 一次读失败就结束整个移动（已确认）：采集 look 超时的那一轮，队员的 life 是 None，`engine.py:174-176` 当成“不是活着”直接停。本机采集日志里正常运行时每人每 60 轮有 1–4 次 look 失败，十分钟的路基本走不完。
- 一键停止 / 强制结束全部管不到长途移动（已确认）：它不在控制台的模块表里；数据断了以后它只是无限期等待，采集和守护重新启动后会自己接着往旧目的地走。
- 飞行段在 hold 里照样起飞（代码路径已确认，分队很可能）：模拟里 Owenfrost 在战斗中，五人都收到了 fly。游戏里战斗中不能坐飞行点，排在前面的人飞走，后面的人留在怪旁边。
- 好几条结束 / 等待路径不让主力停下（已确认）：队员死亡、主力换人时主力继续走完手上那一步；等掉队的人时主力和他拉开到 64 码；退出时长途移动最后才收到停止文件，那时采集已经停了，halt 发不出去。
- 暂停的时间算进了掉队和集合计时（已确认）：打完一场 45 秒的架，恢复后第 4 轮就以“等了 40 秒没跟上”停下。

**Verdict**: NEEDS_CHANGES（需要修改）

## High-level view

步行控制给主力的目标有上限：一次最多 40 码，离这一步终点 6 码以内才给下一步；模拟里每人每轮最多 path_plan + move_to 两个调用，没有失控的连续命令。问题在“停”的一侧不一致：只有 stop 请求和进入战斗暂停会发 halt，`_stop` 的其他原因（死亡、换主力、掉队、调用失败）和“等掉队的人”都让主力走完手上那一步。

暂停规则和 `common/travel.py` 的 hold 语义大体一致：hold 里继续走（hold 本来就要求主力一直在走，停满 3 秒就放开），released / fight 时停，模块 2 晚一轮的问题用 2 秒宽限处理。有三处没对上：宽限期里长途移动照常发新的一步和 follow，而守护读的是模块 2 已经更新的判断，可能已经在打；飞行段的集合和起飞也套用了 hold 的“被打不停”；暂停期间掉队计时和集合计时照走，恢复后立刻超时。

数据层面比模块 2 脆：模块 2 对读不到的人有 3–6 秒的容忍，长途移动一轮读不到就停；它又不看 `/api/party` 的 `age_s`，模块 2 停了以后会拿着冻结的 travel 状态继续决策；快照不新鲜时无限期等待，数据回来后自动续走。

飞行段“五个人都有航点才飞”的检查是好设计。剩下的风险集中在起飞这一步：战斗中起飞、`Live.call` 在超时后重发 fly、起飞超时 10 秒没跟采集的 `status_s` 挂钩，三种情况都会让一部分人飞走、另一部分留下，停止提示也不总说谁已经在天上。

并发上，tick 和三个 HTTP 写请求共用一把锁，`make_plan` 不拿锁是安全的（它不碰 walker 的状态，RouteService 有自己的锁）。代价是这把锁里包着一轮 tick 的所有游戏调用和出发时的整次规划：游戏服务卡住时 stop 要排在一轮可能几十秒的 tick 后面，GET 状态也被挡住，控制台会因此误报“服务没起来”。

HTTP 的 JSON-only 加 Origin 白名单挡住了浏览器表单和别的网页，测试也覆盖了。剩下负的 Content-Length、不校验 Host（DNS 重绑定能读到状态）、Windows 上端口可以被重复绑定这类小问题。

控制台把长途移动当成一个不受管理的子进程：不在进程表里，不进一键停止和强制结束，stderr 只留在内存里，退出时最后才通知它。

测试用的模拟世界写得好，覆盖了主流程、hold、宽限、撤退、掉队、卡住、飞行主流程和 CSRF 防护；但上面每一条问题都没有能失败的用例，`live.py`、`__main__` 主循环和控制台按钮完全没测。

<details open>
<summary>Issues (23)</summary>

**必须修**

1. **一轮读失败就结束移动**（必须修，已确认）— `longmove/engine.py:174-176`；`collector/record.py:222-250` 在 look 失败时写 `life: None`。场景：任一队员一次 look 超时（本机日志每人每分钟 1–4 次）→ “Owenfrost（None） 不是活着的状态”，移动结束，飞行途中也一样。修：只有 dead / ghost 停；读不到时整轮不发命令、`_wait("unread")`，连续约 5 秒再停；不要把读不到的人从 `_fly` 的 `alive`（`engine.py:461`）里拿掉。
2. **数据断了无限期等待，一键停止 / 强制结束管不到**（必须修，已确认）— `longmove/engine.py:171-172`、`:359-361`；`heal-guard-app/main.js:284-298`、`:369-370`、`:594-615`。场景：移动中按一键停止，长途移动停在“快照不新鲜”的 moving 状态；之后一键启动，第一轮新快照就 follow + path_plan + move_to 往旧目的地走；强制结束全部看不到也不结束它。修：不新鲜超过 20–30 秒就 `stop`；一键停止先写 `logs/longmove.stop`（或 POST stop）；进程查询加 `-m longmove`。
3. **hold 里起飞，分队**（必须修，很可能）— `longmove/engine.py:224-234`、`:474-511`、`:517-518`。场景：到飞行管理员时模块 2 说 hold、Owenfrost 在战斗中，模拟里五人都收到 fly；游戏里战斗中不能坐飞行点，坦克、骑士、治疗飞走，法师和盗贼留在怪旁边。起飞超时的提示也不说谁已经在天上。修：飞行段集合完成到发完 fly 之间，有人 combat / attacked 就暂停，不管 hold；发 fly 前再读一次快照；两条停止提示写明谁已起飞，`state()` 给 split 标记。

**建议修**

4. **`_stop` 不让主力停下**（建议修，已确认）— `longmove/engine.py:280-281`。场景：队员死亡、主力换人、掉队超时、调用失败结束后主力继续走完最多 40 码；hold 里有人死亡时全队开打，坦克还在走。修：`_stop` 在主力不在飞行、最后一步没走到时 halt；换主力时 halt 旧主力。
5. **等掉队的人时主力不停**（建议修，已确认）— `longmove/engine.py:351-357`。场景：模拟里盗贼卡住，主力走完手上那一步，拉开到 64 码（`group_yd` 30）。修：进入 group 等待时 halt 一次。
6. **退出时最后才通知长途移动**（建议修，已确认）— `heal-guard-app/main.js:429-438`、`:638-642`；`longmove/engine.py:268-278`。场景：退出时先停采集（最多 8 秒），再写 `longmove.stop`，`_halt_main` 读不到快照，一条 halt 也不发；README 的说法不成立。修：before-quit 一开始写 `longmove.stop` 并等它退出（最多 3 秒），再停采集；`_halt_main` 退回最后已知位置；把它放进退出时的强制结束名单。
7. **暂停期间计时照走**（建议修，已确认）— `longmove/engine.py:352-356`、`:471`、`:487`。场景：盗贼落后时打了 45 秒，恢复后第 4 轮“等了 40 秒没跟上”；在飞行管理员旁集合时被打，恢复后第一轮“30 秒没走到飞行管理员旁边”。修：恢复时（`engine.py:208-212`）清 `far_since`，`f["t0"]` 设为现在，清 `f["sent"]`。
8. **宽限期照发新命令，战斗暂停的 halt 和坦克守护抢**（建议修，很可能）— `longmove/engine.py:236-242`、`:189-190`。场景：守护已按模块 2 新一轮的 fight 在打，长途移动在宽限期里给坦克新的 40 码、给治疗发 follow；travel 已是 released / fight 时的 halt 会把坦克守护刚下的走位或追击取消一轮。修：宽限期只观察不发命令；travel 已是 released / fight 时不 halt。
9. **不看模块 2 输出的新旧**（建议修，已确认）— `longmove/live.py:72-81`。场景：共享信息模块停了、采集还在，长途移动用冻结的 main / travel / retreat；冻结在 hold 时被打永远放行，守护（`decide/gate.py:46-48`）判过期不动作，没有治疗也没人还手。修：`age_s` 超过 `snapshot_max_age_s` 时 `view()` 返回 None。
10. **follow 打断治疗的脱战读条**（建议修，很可能）— `longmove/engine.py:325-342`、`longmove/config.py:24`；`decide/trees/healer.py:5`、`:76`。场景：休息到 60% 就走，60–70% 之间治疗守护读 Lesser Heal，主力走远，8 码外的 follow 把治疗拉走，最多每 5 秒一次。修：follow 只发给 Owenlight、Owenblade，治疗和法师交给守护；或 `rest_hp_pct` 提到 70。
11. **一把锁包住整轮游戏调用和出发规划**（建议修，已确认）— `longmove/__main__.py:66-74`、`longmove/http.py:42`、`:65`、`:72`、`longmove/live.py:93-106`、`heal-guard-app/main.js:600-624`。场景：游戏服务卡住时一次调用最多约 15 秒，stop、停止文件、父进程检查都排在 tick 后面；start 规划（`r6.json` 6.5 秒）期间 GET 状态挂着，控制台误报“服务没起来”。修：stop 设 Event，tick 每次调用前检查；`state()` 读副本不拿锁；start 先在锁外规划再拿锁提交。
12. **fly 超时重发，起飞 / 飞行超时是固定值**（建议修，可能）— `longmove/live.py:93-106`、`longmove/config.py:33-34`、`longmove/engine.py:503-524`。场景：fly 回复超过 5 秒被重发，第二次报“on a flight path”，后面的人都不飞；`status_s` 设到 10 以上时五人都在天上却以“没有起飞”停下；超过 10 分钟的航线在空中停掉。修：fly 不重试（或重试前读 status.flying）；起飞超时 `max(10, 2 × status_s + 2)`，飞行超时按段的 `seconds` 放宽。
13. **崩溃原因丢失**（建议修，已确认）— `heal-guard-app/main.js:613-617`、`longmove/__main__.py:63`、`longmove/live.py:72-75`。场景：启动 6 秒后崩溃，stderr 只在内存里；日志最后写 exit why stopped；`HTTPException` 从 `view()` 抛出 tick。修：stderr 写 `logs/longmove-app.err` 并设 `PYTHONIOENCODING`；主循环捕获 tick 异常，记 traceback 后 `stop()`，why 记 crash。
14. **问题路径没有测试**（建议修，已确认）— `longmove/tests/`、`heal-guard-app/test/check.js`。读失败、不新鲜及其上限、换主力、交通工具暂停、hold 里飞行、暂停中的计时、fly 中途失败和两种超时、`_stop` 与等人时 halt、宽限期命令、`live.py`、`__main__` 循环、控制台按钮都没有用例；“每轮最多两个调用”的断言放过 follower 的 follow + move_to。修：按 1–13 各补一个能失败的用例。

**小问题**

15. **HTTP 输入和端口**（小问题，已确认）— `longmove/http.py:56-59`、`:78`、`longmove/__main__.py:52-56`。负的 Content-Length 让 `rfile.read(-1)` 挂住线程；不校验 Host，DNS 重绑定能读状态；`allow_reuse_address` 在 Windows 上允许第二个进程绑同一端口（本机已验证），“端口被占”分支不触发。修：`n < 0` 返回 400；校验 Host；`allow_reuse_address = False`。
16. **落地后一直显示“飞往 X”**（小问题，已确认）— `longmove/engine.py:524`、`:359-361`。修：`_begin_segment` 清 `self.wait`。
17. **配置没有范围**（小问题，已确认）— `longmove/config.py:56-58`、`heal-guard-app/main.js:595-599`。`port: 0` 监听随机端口而控制台连 8772；`step_yd: 0` 主力不动；`tick_s: 0` 每秒 20 轮；`max_strikes: 0` 第一次卡住就停。修：每个键给范围。
18. **文档说每轮一个命令**（小问题，已确认）— `longmove/engine.py:1`、`:493-509`。飞行段同一轮给每人 flight_map + fly。修：文档写明例外。
19. **halt 用旧位置，follow 不撤**（小问题，已确认）— `longmove/engine.py:268-278`。halt 让主力往回走几码；移动结束后骑士和盗贼一直跟着主力。修：README“谁在控制角色”写明。
20. **`arrive_dz` 60 码**（小问题，已确认）— `longmove/config.py:29`、`longmove/engine.py:323`、`:404`。平面 5 码内、上下 60 码内都算到，可能在悬崖下报到达。修：收紧到 10–15 码或单独给最后一段。
21. **卡住次数整段只增不减**（小问题，可能）— `longmove/engine.py:367`。长段里三次不相关的短暂卡住也会结束移动。修：走出 N 码后清零。
22. **页面错误处理和日志面板**（小问题，已确认）— `longmove/page.js:13-16`、`:66`。服务不在时点按钮只留下“规划中…”；停止总显示“已停止”；控制台日志面板不含 `logs/longmove.jsonl`。修：`post()` 捕获错误，停止按回答显示。
23. **一轮最多读三次 view**（小问题，已确认）— `longmove/engine.py:425-428`。`_walk_step_now` 为了 `swimming` 再读快照和 `/api/party`。修：把 `mem` 传进去。

</details>

<details><summary>Details</summary>

### 一次读失败就结束整个移动（必须修，已确认）

`engine.py:174-176` 把 `life != "alive"` 的队员都当成不在了。采集某一轮 look 失败时，`collector/record.py:222-250` 仍然写这个队员，只是 `life`、`pos` 都是 None（`dict.fromkeys(MEMBER_KEYS)`），`live.py:39-46` 原样传过来，长途移动立刻以“Owenfrost（None） 不是活着的状态”停下。用测试里的 `World` 把一个人的 life 设成 None 一轮，复现了这个停止。这不是罕见情况：`logs/collector.jsonl` 最近几条 summary 里，正常运行时每 60 轮每人有 1–4 次 look 失败。模块 2 对同样的情况专门做了容忍（`common/lead.py` 的 `main_hold_s`，`common/travel.py` 的 `UNREAD_S = 3`，注释原话是 “one busy round is no reason”）。飞行途中读失败也一样会停，五个人落地后站在那里等人重新出发。

修法建议：只有 dead / ghost 才停；life 为 None 时这一轮不发任何命令，`_wait("unread", ...)`，连续超过 5 秒左右（和 `UNREAD_S` 同量级）再停。不能只把读不到的人从名单里拿掉：`_fly` 的 `alive`（`engine.py:461`）决定谁会被 flight_map / fly，集合阶段漏掉一个读不到的人就等于把他留在原地。

### 数据断了以后无限期等待，控制台的停止按钮管不到它（必须修，已确认）

快照不新鲜或 `/api/party` 读不到时，`engine.py:171-172` 只是 `_wait("stale")`，`phase` 一直是 moving，没有时长上限；数据回来的第一轮 `_walk` 在 `engine.py:359-361` 清掉等待，接着发 follow、path_plan、move_to。控制台这边，`main.js:284-298` 的一键停止只遍历 `DAEMONS`（采集、共享信息、五个守护），`main.js:369-370` 的进程查询只匹配 `-m collector / common / decide / teamfight`，长途移动的子进程（`main.js:594-615`）也不在 `children` 里。

```
用户：一键停止            → 采集、模块 2、守护退出；长途移动：moving，等待“快照不新鲜”
（几分钟后）一键启动      → 第一轮新快照：长途移动 follow ×4 + path_plan + move_to，往旧目的地走
强制结束全部              → 进程表里看不到长途移动，也不结束它
```

用户按一键停止，多半就是想让所有东西停手，结果长途移动在后台挂着，等模块回来自己继续动角色。修法建议：快照或模块 2 不新鲜超过 20–30 秒就 `stop("数据断了 N 秒")`；控制台的一键停止先写 `logs/longmove.stop`（或 POST `/api/longmove/stop`），进程查询加上 `-m longmove`，让它出现在进程表里、能被强制结束。

### 飞行段：hold 里照样起飞，失败时队伍会分开（必须修，很可能）

`_pause_reason` 在 `travel == "hold"` 时对被打的人一律放行（`engine.py:231-234`），飞行段的 find / gather 阶段也走这条判断。模拟：五人到了飞行管理员旁边，模块 2 说 hold、Owenfrost 在战斗中，结果 flight_map 和 fly 都发给了五个人。游戏里战斗中不能坐飞行点，fly 按快照里的顺序（Owentank、Owenlight、Owenheal、Owenfrost、Owenblade）一个个发，`engine.py:503-509` 在 Owenfrost 失败时停下：坦克、骑士、治疗已经在天上，法师和盗贼留在怪旁边，治疗走了。赶路不还手是走路时的规则，用在“站到 NPC 旁边读飞行图”上不成立。

同一段代码还有一个分队出口：`engine.py:517-518` 起飞超时只说“X 没有起飞”，不说其他人已经在天上。

修法建议：飞行段从集合完成到发完 fly，只要有人 combat / attacked 就当战斗暂停，不管 travel 是不是 hold；发 fly 之前再看一眼最新快照。两条停止提示都写明谁已经起飞、落在哪里，`state()` 里给一个 split 标记，页面上醒目显示。

### 停下、等人和退出时主力停不停（建议修，已确认）

只有 `stop()`（`engine.py:158-163`）和进入战斗暂停（`engine.py:189-190`）会 halt。`_stop`（`engine.py:280-281`）不发 halt，所以队员死亡、主力换人、掉队超时、move_to / path_plan 失败结束时，主力手上那一步还在走：模拟里治疗死亡那一轮之后没有任何调用，坦克的目标仍是 40 码外的点。hold 里有人死亡时模块 2 放开、全队开打，坦克却还要再走几秒，直到坦克守护自己的命令把它盖掉。主力换人时被停的是旧主力，更不会有人管它。

等掉队的人也一样：`engine.py:351-357` 只是 `_wait("group")`，不停主力。模拟里盗贼卡住后，页面显示“等 Owenblade（离主力 64 码）”，`group_yd` 是 30。

退出时的顺序也让 halt 落空：`main.js:429-438` 的 before-quit 先给采集、模块 2、守护写停止文件，等最多 8 秒、杀掉剩下的，然后 `main.js:638-642` 的 will-quit 才写 `longmove.stop`。长途移动这时 `_halt_main` 里的 `view()` 返回 None（采集已停，快照不新鲜），一条 halt 都发不出去；README 里“让正在进行的移动先把主力停下”并没有实现。

```
before-quit:  写 collector/common/decide 的 .stop ──最多等 8 s──> taskkill 剩下的
                                                              │
will-quit:                                                   写 longmove.stop
longmove:     采集停了 → 等“快照不新鲜”，主力走完手上那一步 → stop() → view()=None → 不发 halt
```

修法建议：`_stop` 在主力不在飞行、而且长途移动的最后一步还没走到时也 halt；换主力时 halt 旧主力；进入 group 等待时 halt 一次；`_halt_main` 在读不到新快照时用最后一次已知位置。控制台在 before-quit 一开始就写 `longmove.stop`，等它退出（最多 3 秒）再停采集，并把它放进退出时的强制结束名单。

### 暂停期间计时照走，恢复后立刻超时（建议修，已确认）

掉队计时 `far_since`（`engine.py:352-356`）只在 `_begin_segment` 和“没人掉队”时清零，集合计时 `f["t0"]`（`engine.py:471`、`:487`）只在找到飞行管理员时设一次，暂停（战斗、撤退、休息）都不动它们。两个模拟：盗贼落后时打起来，打了 45 秒，恢复后他仍在 35 码外，第 4 轮就以“Owenblade 掉队 35 码，等了 40 秒没跟上”停下；在飞行管理员旁边集合时被打，治疗风筝出去，打完恢复后第一轮就以“30 秒没走到飞行管理员旁边”停下。两种都偏安全（停下），但打完架人散开是常态，这会让很多次正常的战斗变成交回。

修法建议：恢复（`engine.py:208-212`）时把 `far_since` 清零、`f["t0"]` 设为现在、`f["sent"]` 清空。

### 赶路不还手的宽限期和战斗暂停的 halt（建议修，很可能）

宽限期（`engine.py:236-242`）返回 None 以后，tick 照常进 `_walk`：主力离这一步终点 6 码以内就会拿到新的 40 码，掉在 8 码外的人会收到 follow。宽限存在的原因是长途移动读到的模块 2 结果可能比快照晚一轮，而守护读的是模块 2 这一轮的新结果，所以宽限期里守护可能已经按 fight 在打：坦克守护刚下了 attack，长途移动又给它一个 move_to，坦克转身走开；治疗刚 stop_follow，又被 follow 拉走。主力手上那一步本来就还有最多 40 码，宽限期里不发新命令也不会让模块 2 误判“主力停了”。

进入战斗暂停的 halt 有类似的竞争：travel 已经是 released / fight 时，坦克守护在同一秒里接管坦克，halt 是一条发给坦克的 move_to，用的是约 1 秒前快照里的位置，排在守护命令后面时会把坦克的走位或追击取消一轮。

修法建议：宽限期内只观察、不发新的一步和 follow；travel 已经是 released / fight 时不发 halt（坦克归守护），只有长途移动自己先看到被打、模块 2 还没判的时候才 halt。

### 模块 2 停了以后拿着冻结的状态决策（建议修，已确认）

`live.py:72-81` 只看 `/api/party` 的 `ok`，不看它返回的 `age_s`（`collector/runner.py:302`）。共享信息模块停了而采集还在跑时，guard 文件停在最后一次写的样子，长途移动就一直用那时的 main、travel、retreat。冻结在 hold 最危险：被打永远放行，主力一直走；守护那边 `decide/gate.py:46-48` 判这份文件过期、整轮不动作，没有人治疗、也没有人还手，直到有人死了长途移动才停。冻结在 released / fight 时则永远暂停。

修法建议：`age_s` 超过 `snapshot_max_age_s`（或 3 秒）时 `view()` 返回 None，并入上面“数据断了”的计时。

### 跟随和治疗守护抢同一个人（建议修，很可能）

`_follow`（`engine.py:325-342`）给除主力以外所有离主力 8 码以上的人发 follow，包括治疗和法师。它们的守护本来就在脱战时跟随主力（`decide/trees/shared.py:788-811` 的 `b_follow`），而治疗树的优先级是“有人低于 70% 先读条治疗，再跟随”（`decide/trees/healer.py:5`、`:76` 的 `OOC_HEAL_HP = 70`）。长途移动在休息到 `rest_hp_pct = 60` 就恢复行走（`config.py:24`），血量在 60–70% 之间时，治疗站着读 Lesser Heal、主力走远，8 码一过长途移动的 follow 就把治疗拉走，读条被打断，最多每 5 秒一次。

修法建议：follow 只发给脱战时守护不动的人（Owenlight、Owenblade），治疗和法师交给它们自己的守护；或者至少把 `rest_hp_pct` 提到 70，和治疗的脱战线一致。

### 一把锁包住一轮 tick 的所有游戏调用（建议修，已确认）

```
tick 线程           ──lock──> view() + follow×4 + path_plan + move_to   （一次 MCP 最多约 15 s）
GET  /api/longmove  ──lock──> state()                                   ← 排在 tick 后面
POST /stop          ──lock──> stop() → view() + halt                    ← 排在 tick 后面
POST /start         ──lock──> make_plan() → RouteService.route          ← 规划期间 GET 也被挡住
POST /plan          ──无锁──> make_plan() → RouteService.route（自己的锁）
```

`__main__.py:66-68` 在锁里跑整轮 tick，`http.py:42`、`:65`、`:72` 的 GET 状态、stop、start 都要这把锁。`live.py:93-106` 的一次调用是 5 秒超时、断开后重连（initialize 也是 5 秒）再试一次，最坏约 15 秒；一轮 tick 里四个 follow 加主力的命令，游戏服务卡住时能把锁占几十秒，stop 请求就排在后面。停止文件和父进程检查在 tick 之后（`__main__.py:69-74`），也一起等。start 在锁里规划：第一次规划要加载 RouteService 的数据，仓库根目录的 `r6.json` 显示一次规划 6.5 秒，这期间页面的状态请求挂着。控制台的 `httpOk` 超时 800 毫秒（`main.js:600-606`），这时点控制台的按钮会得到“长途移动服务没起来：等了 6 秒没有回应”（实际最多等约 25 秒，服务也在）。

`make_plan` 不拿锁没有问题：它只读 `deps.view()` 和调 `deps.plan()`，不改 walker 的状态；`RouteService.route` 有自己的锁，`Live.plan` 的懒加载有 `route_lock`。`Live` 的每人一把锁因为所有调用都已经在全局锁里，实际上用不到。

修法建议：stop 设一个 `threading.Event`，tick 在每次游戏调用前看一眼，看到就不再发新命令、直接结束；`state()` 读一份在 tick 末尾更新的副本，不拿锁；start 先在锁外规划，拿锁后再检查一次 phase 再提交。

### 飞行命令的重试和超时（建议修，可能）

`live.py:93-106` 对 OSError（读超时也是）一律断开重连再发一次。move_to、follow 重发没有关系，fly 不一样：第一次其实已经起飞、只是回复超过 5 秒，第二次会得到“you're on a flight path”一类的错误，`engine.py:503-509` 在这个人这里停下，排在后面的人都不飞。

起飞超时 `takeoff_max_s = 10`（`config.py:33`）靠的是快照里的 `flying`，而这个字段来自 status，采集每 `status_s` 秒才读一次（`collector/runner.py:159-165`）；控制台允许把 `status_s` 设到 1–600。现在是 1；设到 10 以上时，五个人都在天上，长途移动也会以“没有起飞”停下。`flight_max_s = 600` 是固定值，计划里每个飞行段有 `seconds`，比 10 分钟长的航线会在空中停掉（无害，只是要重新出发）。

修法建议：fly 不重试（或者重试前先读 status.flying，把“on a flight path”当成功）；起飞超时取 `max(takeoff_max_s, 2 × status_s + 2)`，飞行超时取 `max(flight_max_s, 1.5 × 段的 seconds + 60)`。

### 进程崩溃时看不到原因（建议修，已确认）

控制台启动子进程时 stdout 丢弃、stderr 只在内存里留最后 600 个字符（`main.js:613-617`），只有在点按钮后的 6 秒内退出才会显示；其他模块的 stderr 写进 `logs/<base>-app.err`（`main.js:199-206`），这里没有，也没设 `PYTHONIOENCODING=utf-8`。`__main__.py:63` 的 `why = "stopped"` 在 tick 抛出异常时不会改，`logs/longmove.jsonl` 最后一行写的是 exit why stopped，看起来像正常停止。`live.py:72-75` 只接 `OSError / ValueError`，`http.client.IncompleteRead`、`BadStatusLine` 这类 `HTTPException` 会从 `view()` 一路抛出 tick。

修法建议：stderr 照其他模块写 `logs/longmove-app.err`，环境里加 `PYTHONIOENCODING`；主循环里捕获 tick 的异常，记一条带 traceback 的 `error` 事件，然后 `stop()`，`why` 记成 `crash`。

### HTTP 接口：CSRF 挡住了，剩下输入和端口的小问题（小问题，已确认）

`Content-Length` 是负数时 `rfile.read(-1)`（`http.py:56-59`）会一直读到对方断开，占住一个线程。不校验 Host，DNS 重绑定的页面能读 `GET /api/longmove`，里面有目的地和事件里的坐标；POST 仍然被 Origin 挡住（`http.py:50-55`，别的网页发 JSON 要过 CORS 预检，服务器没有 `do_OPTIONS`）。`http.py:78` 的 `ThreadingHTTPServer` 开着 `allow_reuse_address`，Windows 上 SO_REUSEADDR 允许第二个进程绑同一个端口（本机用两个 socket 试过，第二次 bind 成功），所以 `__main__.py:52-56` 的“端口被占”分支对另一个监听者不会触发；两个同时启动的实例都会绑上，请求随机落到其中一个，stop 可能落到空闲的那个。

修法建议：`n < 0` 返回 400；Host 只接受 `127.0.0.1:<port>` 和 `localhost:<port>`；服务器类设 `allow_reuse_address = False`。

### 页面、配置和文档里的小问题

落地以后页面一直显示“等待：飞往 Ironforge”（已确认，模拟）：`engine.py:524` 设的 air 等待在 `_next` 时不清，`_walk` 只清 group / stale（`engine.py:359-361`）。

`config.py:56-58` 对数字只要求 ≥ 0：`port: 0` 会让服务监听随机端口，而控制台（`main.js:595-599`）去连 8772；`step_yd: 0` 时 `_carrot` 返回主力自己的位置，主力原地不动直到卡住停下；`tick_s: 0` 让主循环每秒跑 20 轮；`max_strikes: 0` 第一次卡住就停。

`engine.py:1` 写“每人每轮最多一个命令”，飞行段 `engine.py:493-509` 在同一轮给每个人发 flight_map 和 fly。

halt 用的是快照里的位置（`engine.py:268-278`），快照比实际晚约 1 秒，主力会往回走几码。移动结束后 follow 命令不撤，骑士和盗贼会一直跟着主力，直到别的命令把它们盖掉。

`arrive_dz = 60`（`config.py:29`，用在 `engine.py:323`、`:404`）：path_plan 的终点平面距离 5 码以内、上下差 60 码以内都算到了，最后一段可能在悬崖下面报“到达目的地”。

`engine.py:367` 的卡住次数在整段里只增不减，一段很长的步行里三次互不相关的短暂卡住（比如 hold 里被晕）也会结束移动。

`page.js:13-16` 的 `post()` 不处理网络错误，服务不在时点按钮只会留下“规划中…”；`page.js:66` 的停止按钮不看回答，总是显示“已停止”。控制台的日志面板只合并 `DAEMONS` 的日志，`logs/longmove.jsonl` 只在长途移动自己的页面上能看到。

`_walk_step_now`（`engine.py:425-428`）为了读 `swimming` 再读一次快照和 `/api/party`，一轮最多读三次。

### 测试：模拟世界覆盖了主流程，问题路径都没有用例（建议修，已确认）

`test_engine.py` 的模拟世界（move_to 按跑速走、follow 跟 2 码、飞行按时落地）是这次最有价值的部分。没有能失败的用例：一轮读失败（life None）；快照 / 模块 2 不新鲜和它的上限、数据回来后续走；主力换人；飞行 / 交通工具暂停；hold 里到飞行管理员；集合或掉队途中打起来；fly 中途失败、起飞超时、飞行超时；`_stop` 和等掉队时主力是否停下；宽限期里有没有新命令；follow 的 5 秒限频；`rest_max_s`；path_plan 的 portal、too_long、shortcut、partial 但够近。“每人每轮最多两个调用”的断言只在第一个步行用例里，统计的是任意两个调用，follower 收到 follow + move_to 也能通过。`test_http.py` 只用 start 测了 403，`/plan`、`/stop` 的 Origin、`localhost` 来源、超长 body、负的 Content-Length 都没测。`live.py`（GameError 的三种来源、重连、`view()` 返回 None 的条件）、`__main__.py`（停止文件、父进程、退出时 halt）、控制台的 `longmove:open`（`check.js` 里没有 longmove）都没有测试。

</details>

<details><summary>File map</summary>

- `longmove/engine.py`：Walker，tick、暂停 / 休息 / 恢复、步行（path_plan + 40 码一步、follow、掉队、卡住）、飞行（找飞行管理员、集合、flight_map、fly、落地）。
- `longmove/live.py`：真实依赖，快照加 `/api/party` 拼成 view、每人一个 MCP 会话的 call、RouteService 懒加载、飞行管理员查询、日志。
- `longmove/http.py`：127.0.0.1 的页面和 API，JSON-only、Origin 白名单、共用锁。
- `longmove/__main__.py`：serve / plan 命令，pid 文件、停止文件、父进程监视、每秒一轮的主循环。
- `longmove/config.py`：默认值和 `config.json` 的读取校验。
- `longmove/page.html`、`longmove/page.js`：目的地输入、规划 / 出发 / 停止、状态、各段、事件。
- `longmove/README.md`：用法、接口、流程图、配置、已知限制。
- `longmove/tests/test_engine.py`、`longmove/tests/test_http.py`：模拟世界里的 Walker 用例，API 防护用例。
- `heal-guard-app/main.js`：「长途移动」的子进程启动、端口轮询、窗口、退出时写停止文件。
- `heal-guard-app/preload.js`、`renderer/index.html`、`renderer/renderer.js`、`README.md`：按钮和 IPC。

完整 diff：`git diff fbf0f31 c77d1ed`。

</details>

Verdict: NEEDS_CHANGES
