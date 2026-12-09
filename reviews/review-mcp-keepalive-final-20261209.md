# MCP 复用连接、采集退避（b+c）、长途移动跟着退避：最终审查（0aa2fcb..4642acc）

审查范围是落到 main 时的整个改动：`git diff 0aa2fcb 7d49552`（32649dd 复用连接、ab1685d 退避、6b27dfc 长途移动跟着共享的退避状态、fe86a8c 修正轮"选 b+c"，再合入 main），加上 Supervisor msg_931eb11493bf 第 1 条要求的 4642acc（停下主力不受 3 秒间隔限制）。复用连接部分不会把一个请求执行两次，也不会让调用无限期挂住（DNS 和慢吐字节的服务器除外，README 已照实写明）。退避现在只放慢脱战时的额外读取，每轮的 look、截止时间和过期线都回到配置值，第一次审查的 7 条全部修好。长途移动按每个角色 3 秒的间隔发调用，停下主力的那次立刻发。剩下的问题都是 low：退避期间"主力卡住"的判断会被压住的重发清掉、route 验证路线时的调用不受间隔限制、4642acc 之后有几处文档没跟上。行号按 4642acc（`C:\Users\Administrator\Desktop\wow-keepalive3`；collector、decide、heal-guard-app 两棵树相同）。

Watch for：退避期间主力真的卡住时，`_walk` 每次把重发的步进压到下一轮，都会清空卡住历史（`longmove/engine.py:2102`）。按项目自己的 World 模型，300 秒里一次卡住也判不出来，主力每 3 秒收一个 `move_to`；不退避时 21 秒就停下（confirmed，副本回放）。模拟 live 的时间抖动后，默认 `resend_s` 2 秒时只是晚判，第一次判卡住的中位数 9 秒，最慢 21 秒；`resend_s` 设成 1 时一直判不出来（confirmed，副本回放）。所以定为 low，改法是一行。

**Verdict**: APPROVED

## High-level view

复用连接的部分：每个 `mcp.Client` 一个会话只开一条 HTTPS 连接。只有在保留下来的连接上**发送**就失败时，才在新连接上重发一次；请求发出以后的任何失败，连回答的第一个字节都没收到的也算，都不重发。每次请求都按当时的 `timeout` 给套接字设超时，所以执行器给单次调用改的超时照样生效。一把 RLock 护住连接，`close()` 也拿这把锁。`closed_mid_request` 只记"保持的连接上一个字节都没回"的那种失败，并带上当时空闲了几秒，超时、新连接上的失败、回答读到一半断掉都不算。

采集退避（b+c）：一轮的间隔、每个人每轮的 look、截止时间（2 秒）、记录里的 `poll_s`（过期线 3 秒）都按配置走。只有 status、宽视野、只看 NPC 的 look、包裹这些额外读取，在上一条记录里没人战斗或被打时，才放慢到最多 3 秒一轮。`combat` 来自每轮都读的 look，开打后的下一轮额外读取就恢复。依赖 status 新鲜度的地方都对过，都能承受 3 秒一次的 status：breath.py、定身 / 昏迷判断（只在战斗中用，战斗中不放慢）、法师喝水和增益的落地检查、长途移动的飞行 / 交通工具标志。记录里的 `status_s` 在放慢时写 3，`status_age_s` 写真实年龄。迟到读取里的 502 / Too many open files 也会触发退避。

长途移动按记录里的 `backoff` 放慢，记录一过期就当作没有退避。间隔按角色算：每个角色两次调用之间至少隔 `pace_s`，能放到下一轮的调用就放到下一轮。上车、起飞、下车都是五个人在同一轮一起发。服务器以忙拒绝时只在 3 秒后重发一次。4642acc 让停下主力走 `call_now`：不等间隔，但照样记成这个角色的上一次调用。Supervisor 已经接受拾取的时限不变，也接受战斗中长途移动照样按间隔走。剩下的缺口有两处：压住的步进重发会清掉卡住历史；route 规划时的验证调用走它自己的会话，不经过 `Live._pace`。

控制台另外读 `logs/longmove.jsonl`，只放进来 `event: "backoff"` 的那几行（`heal-guard-app/main.js:507-529`）。文件不存在时什么都不读，换了新文件（变小）时从头读，和其他日志一样。live 里这份日志 176 KB，每 0.7 秒只读新增的字节。四套测试、check.js 全过；我在副本里另做的 16 个变异，被测试抓住 14 个，没抓住的 2 个影响很小。

<details>
<summary>Issues (5)</summary>

1. **退避期间主力卡住判得晚或判不出**（low，confirmed）：`longmove/engine.py:2097-2103`（被压住的重发清空 `w["hist"]`，下一轮因此也清掉 `w["prog"]`，见 `:2067-2071`）。改法：只在被压住的是**新的一步**（`new`，主力已到步进点、在等下一步）时清空历史，被压住的重发不清（副本里试过，World 回放 27 秒停下，longmove 326 个测试全过）；补一个"退避中真卡住也会停下"的测试，`resend_s` 取 1 和 2 各跑一次。
2. **route 验证路线的调用不受退避间隔限制**（low，confirmed）：`longmove/live.py:636`（`make_route()`）、`route/verify.py:136`（Prober 自己开 `collector.mcp.Client` 会话）。场景：退避中出发或重新规划时，route 对每段步行跑 `path_plan`（记录过期时还读 `status`），这些调用不经过 `Live._pace`，紧接着 walker 自己的 `path_plan` 也不用等（`sent_t` 里没有它们）。longmove/README.md:144 却写着规划时的 `path_plan` 在 `Live` 里等。改法：给 RouteService 的 Prober 传一个走 `Live._send` 的 client_factory（或一个 `pace` 钩子）；不改的话就把 README 那句改成"route 验证调用不放慢（每次规划几次）"。
3. **4642acc 之后文档没跟上**（low，confirmed）：`longmove/README.md:144` 还写着"停下主力……退避时停下最多晚 3 秒，主力最多再往上一个步进点走约 20 码"；`longmove/engine.py:99`、`:1447` 的说明还把 halts 列在"在 deps 里等"的调用里；`longmove/live.py` 开头的接口列表没有 `call_now`。另外 `collector/README.md` 写"战斗中守护要的 status……照常每轮"，实际是照常每 `status_s` 一次（默认每两轮一次）。改法：照 4642acc 改这几句。
4. **拾取结束时停下拾取人仍要等间隔**（low，需要 Supervisor 确认）：`longmove/engine.py:1368-1373`。场景：一趟移动在拾取中途结束（停下、出错）时，正在走向尸体的拾取人（不是主力）收到的那次停下 `move_to` 最多晚 3 秒，等的时候整个 tick 停着，拾取人多走约 20 码。msg_931eb11493bf 只豁免了主力，所以这是照规定办的。改法：问 Supervisor 这一次停下要不要也走 `call_now`；不要就保持现状。
5. **没被测试抓住的变异**（low，confirmed）：U，船上车时把已经站在甲板上的人也算进"被压住的人"（`longmove/engine.py` 上船处 `held = self._held_of([...])` 改成 `self._held_of(alive)`），影响是最多晚 3 秒上船；W，`call_now` 丢了回答以后不再重发，这个行为没有测试钉住，代码和以前一样。longmove 退避测试的 World 视图把 `status_s` 写死为 1，交通工具标志在 `status_s` 3 下的 8 秒稳定时间没有被这组测试走到（这个公式是原来就有的）。改法：U 加一个"甲板上的人刚有过调用，其余人照样这一轮上船"的用例；其余可以不改。

</details>

<details>
<summary>Details</summary>

### 第一次审查的 7 条

| 条目 | 状态 | 依据 |
|---|---|---|
| 1 战斗中守护也每 3 秒决策 | 修好 | 周期不变；`extras_held`（`collector/runner.py:637-644`）只在退避中、上一条记录没人战斗时压住额外读取；`self.combat`（`:530`）来自每轮的 look |
| 2 截止时间 4.5 秒 | 修好 | `deadline_s`（`:205`）、记录的 `poll_s` 都按配置；守护拿到的数据最老 2 秒，和平时一样 |
| 3 迟到读取不进退避 | 修好 | 上一轮没赶上截止时间、这一轮开始前已经读完的那次（`:463`）交给 `backoff_hits`（`:495`），开始那行带 `late: true` |
| 4 读失败不单独计数 | 修好 | `closed_mid_request` + `mid_idle_s`（`collector/mcp.py:313-321`） |
| 5 测试没钉住的几处 | 修好 | 副本里重做 S4、S5、S6（TLS 空闲被关）、S7（`IDLE_REOPEN_S` 400）和 Keep-Alive 被忽略，都被抓住 |
| 6 README"不会卡住" | 修好 | 改成"每个套接字操作有上限，DNS 和慢吐字节的服务器没有总上限" |
| 7 每分钟统计看不出退避 | 修好 | summary 的 `backoff`，控制台"退避中（已 N 秒……）" |

### 为什么发送失败的那次可以重发

`_exchange`（`collector/mcp.py:285-334`）只在 `conn.request()` 于保留的连接上第一次抛 `ConnectionError` / `ssl.SSLError` 时重发。http.client 把请求头和请求体分两次 `sendall`，抛错就说明这次的字节没有全部交给内核，服务器凑不齐 `Content-Length`，拿不到能执行的 JSON-RPC。发送超时（`TimeoutError`，`:306`）不在这一类，不重发。调用方那一层，执行器不重发；longmove 对 `RETRY_TOOLS` 丢了回答时重发一次，这是原来就有的，`fly` 不在其中。`close()` 和调用共用一把锁，所以 `discard()` 的后台线程会等手头的调用答完、再在同一条连接上发 DELETE，不会读到别人的回答。

### 退避期间 status 的新鲜度

1 秒一轮时，每三轮里有一轮读额外的；在被压住的轮里，status 最老约 2 秒，再加上这一轮本身的年龄。各处的余量：breath.py 只在 status 老于 10 秒（`STALE_S`）时不用，倒计时按 `status_age_s` 扣；`HELD_FRESH_S` 3 秒只在战斗中有意义，而战斗中额外读取不放慢；法师喝水要施法后至少 3.5 秒的那次 status（`DRINK_SEEN_S − TICK_SLACK_S`），自身增益要 1.5 秒后的（`SELF_BUFF_MISS_S`），队伍增益和骑士 buff 等的是"施法之后的下一次 status"，所以只会晚判，不会误判；长途移动的起飞判断（`2 × status_s + 2` = 8 秒，和 15 秒取大）、交通工具标志的稳定时间（`2 + 2 × status_s` = 8 秒）、下车的 `off_ticks` 都按记录里的 `status_s` 3 来算。"死了还是灵魂"的区分最多晚 3 秒（死亡本身从 look 的 hp 就能看到）。读不到的人不算在战斗：单独拉怪的人读取全部失败、其余人都没在打时，其余人的 status 照样 3 秒一次；加血用的血量来自 look，不受影响。

### 退避期间主力卡住（Issue 1）

`_walk` 在主力停在步进点前 `resend_s`（2 秒）时重发这一步。退避中这次重发要等到上一次调用满 3 秒，被压住的那一轮执行 `w["hist"] = []`（`engine.py:2102`），下一轮 `fresh` 为真，又把 `w["prog"]` 清掉（`:2067-2071`）。卡住判断要历史跨满 `stuck_s`（6 秒），来回走的判断要 `noprog_s`（15 秒）；只要每个重发周期都被压住一次，两个都永远判不出来。

```
副本回放（longmove/tests/test_engine.py 的 World + backing_off，主力 stuck=True）：
  不退避          7 / 14 / 21 秒三次判卡住，21 秒停下
  退避，视图每轮   300 秒 0 次判卡住，98 次重发步进，还在 moving
  来回走，退避     300 秒判了 1 次（不退避时 62 秒停下）
模拟 live 的时间（tick 间隔 1 s + 0.5–3 ms，判断点在 tick 里 0–50 ms 处，记录年龄 0.3–1.1 s，每种 40 次）：
  resend_s 2（默认）  第一次判卡住中位数 9.0 s，最慢 21 s
  resend_s 3          9.0 s
  resend_s 1          记录年龄 ≤ 0.8 s 时 40/40 次 240 秒都判不出
```

World 模型里视图的 `ts` 就是当前时刻，重发在第 2 秒就满足条件，所以每次都被压住。live 里记录有零点几秒的年龄，默认配置下重发要到第 3 秒才满足条件，这时距上一次调用正好约 3 秒，压不压住只看几毫秒的先后。所以现在线上是晚判，不是判不出，按 low 记。改法是只在 `new`（主力已到步进点、等下一步）被压住时清空历史；"在步进点等间隔不算卡住"（`test_standing_for_the_spacing_is_not_stuck`）照样成立。

### 不经过间隔的调用

4642acc 之后，`_halt_main` 走 `call_now`（`engine.py:1481`，`live.py:599-602`）：不等间隔，但照样写进 `sent_t`，下一步从它算起 3 秒；丢了回答时的那次重发也不等（W）。拾取结束时停下非主力的拾取人仍按间隔等（Issue 4）。

route 的 Prober（`route/verify.py:115-147`）有自己的会话。出发、`POST /plan`、缺航点时的重新规划都会让它对每段步行跑 `path_plan`（live 的 start 行里是 `"check": "verified"`），这几次调用不受间隔限制，也不写进 `sent_t`（Issue 2）。次数不多，每次规划几次。

### 测试和变异

`collector` 221、`decide` 1120、`common` 160、`longmove` 324（7d49552）/ 326（4642acc）全过。check.js 在副本里接上 live 日志的拷贝，25215 passed、0 failed，11745 行真实日志没有一行落到"其他"；它没有覆盖日志文件不存在和换了新文件的情况（这两段代码原来就有）。

副本（`%TEMP%\2\kar-mut`）里另做的变异，被抓住的有：A，记录里的 `status_s` 战斗中也写 3；D，额外读取 2 秒一次；R，被压住的轮也推进 `extra_t`；T，`fly` 被压住时不记 `mapped`，于是再发一轮 `flight_map`；V，`call_now` 也等间隔；X，`backoff_of` 不看记录过期；Y，读不到的人算作在战斗；Z，忽略 Keep-Alive；Z2，新连接上也记 `closed_mid_request`；Z3，`close()` 不关连接；S4、S5、S6、S7。没被抓住的是 U 和 W，见 Issue 5。

</details>

<details>
<summary>File map</summary>

- `collector/mcp.py`：一条保持的 HTTPS 连接、发送前检查、只在发送失败时重发一次、每次请求设套接字超时、代理时走老办法、`COUNTS` / `conn_summary()` 和 `closed_mid_request`。
- `collector/runner.py`：`EXTRA_READS` 只在脱战时放慢（`extras_held`），迟到读取也触发退避，记录里的 `backoff` / `status_s`，开始 / 结束日志行，每分钟统计的 `backoff` 和 `mcp_conn`。
- `decide/runner.py`、`decide/execute.py`：守护每分钟统计的 `mcp_conn`，`_call` 的说明。
- `longmove/live.py`：`backoff_of`、`backoff()`、`pace_wait` / `_pace`、退避中的一次重发、`call_now`（4642acc）。
- `longmove/engine.py`：`_follow_backoff`（日志行，最多一分钟一行）、`_held` 在各处压到下一轮、按读数时刻判断是否重发步进、停下主力走 `call_now`（4642acc）。
- `heal-guard-app/main.js`、`renderer/renderer.js`、`renderer/styles.css`、`test/check.js`：读 longmove 日志里的 backoff 行，退避和连接计数的文案。
- 测试：`collector/tests/test_mcp.py`（新）、`collector/tests/test_runner.py`、`decide/tests/test_mcp_keepalive.py`（新）、`longmove/tests/test_engine.py`、`longmove/tests/test_http.py`。
- 文档：`collector/README.md`、`decide/README.md`（CRLF，保留）、`heal-guard-app/README.md`（CRLF，保留）、`longmove/README.md`。

完整改动：`git diff 0aa2fcb 7d49552` 加 `git diff 7d49552 4642acc`。

</details>

Verdict: APPROVED
