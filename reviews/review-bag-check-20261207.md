# 采集模块的只读包裹空位检查

97c630f（父提交 ca6a52b，分支 bags-check）让采集模块每人每 `bags_s`（默认 300）秒读一次 `inventory`。一轮最多读一个人，排在这个人的 look 之后；上一份记录里在战斗或被打的人跳过。回复里只留 `slots_free` / `slots_total`，空位 ≤ `bags_low_free`（默认 4）为 `low`。结果写进快照每个队员的 `bags`，也可以从 8771 端口的 `GET /api/bags` 查；等级变化时写一行日志，控制台显示成"包裹"事件。整条路径是只读的：工具没有参数，物品清单不进记录、视野缓存或日志，也不发 Orca 消息。四个 Python 套件（collector 103、common 88、decide 442、longmove 174）和 `node test\check.js`（189115 项）都通过。

Watch for: inventory 和这个人的 look 在同一串调用里，一次慢的 inventory 会让这个人整轮记为超时（`ok: false`，pos / hp 为空），可能连着两轮，读数也丢掉，300 秒后才再试（**confirmed** 机制；按昨天的轮次耗时看 **likely** 很少发生）；战斗状态不知道时按"没在打"处理，启动后第一轮和上一轮读取失败的人都可能在战斗中被读（**confirmed**，影响小）；运行中改 `bags_low_free` 后，等级要等这个人下次读包裹（最多 300 秒）才按新阈值算，这期间 `/api/bags` 给出的是新阈值和旧等级（**confirmed**）；`bags_s` 改成 0 时控制台写"包裹每 0 秒"（**confirmed**）；"战斗中不读"那条测试断言是空的，去掉战斗判断、去掉忙碌判断、不把被打算作战斗，测试都照样通过（**confirmed**，变异实验）。

**Verdict**: APPROVED with suggestions

## High-level view

新增的游戏调用只有一个 `inventory`，参数是 `{}`。这个工具的 schema 没有任何参数（`additionalProperties: false`），描述就是列出背包。`learn_bags` 只留两个整数，回复本身只在这一轮的 `res` 里，`feed_sightings` 只取 look 和宽视野，所以物品清单不进快照、视野缓存或日志。`/api/bags` 和其他接口一样只绑 127.0.0.1。代码里没有卖、扔、挪的调用，也没有新的外发通道。

inventory 和这个人的 look 用的是同一个 future，平时这一轮只慢 100–300 ms。服务器慢时，inventory 拖过 2 秒的截止时间，这个人整轮记为超时，已经回来的 look 也作废。宽视野一直是这样串在后面的，昨天 1433 分钟里没有一次超时，所以这种情况少见，但在服务器慢的那几分钟里可能发生。

`bags_state` 从 HTTP 线程读取时没有竞争：它只用 `.get` 读整个替换的 `self.bags[name]` 和 `self.tun`，遍历的是固定不变的 `self.members`。

到期和轮转的缺口在战斗判断。它用上一份记录，而 `combat` / `attacked` 为空（启动后第一轮，或这个人上一轮读取失败）时算作"没在打"。运行中改 `bags_s` 下一轮就生效，"一轮最多一个人"给额外负载封了顶。

等级日志和控制台文字有三处缺口：改阈值后等级是旧的；`bags_s` 为 0 时控制台文字不对；每分钟统计里的 `包裹 N` 数的是尝试次数，失败和"回复里没有空位数"都不留痕迹。

`bags` 是加在每个队员上的新字段，`schema` 仍是 1。common/、decide/、longmove/ 的读者都按字段名取值，没有一个校验键集合，所以不会被弄坏。README 和 `record.MEMBER_KEYS` 没跟上。

测试覆盖了轮转节奏、记录和接口的形状、等级变化日志、失败保留旧读数、`bags_s` 为 0。战斗跳过、忙碌跳过、被打算作战斗、超时的包裹读取、运行中改配置、"排在 look 后面"和接口接线都没有测到。

<details>
<summary>Issues (9)</summary>

1. **慢 inventory 让整个人超时**（**confirmed** 机制，**likely** 少见）：服务器慢时，包裹读取会让这个人的 look 作废 1–2 轮。建议上一轮 `round_ms` 超过截止时间一半时这轮不读包裹，并且不选这一轮做宽视野的人。
2. **战斗状态未知时照读**（**confirmed**）：`self.fighting` 只收 `combat` / `attacked` 为真的人，启动后第一轮和上一轮读取失败的人会被选中。把 `ok: false` 的人当作"在打"（或沿用他上一次已知的状态），并且等第一份记录写出后再开始读包裹。
3. **改阈值后等级不更新**（**confirmed**）：`level` 在读包裹时算好存起来，改 `bags_low_free` 后最多 `bags_s` 秒内是旧等级，而接口已经报新阈值。在 `bags_view` 里按当前阈值现算 `level`，或者在 README 写明要等下一次读取。
4. **`bags_s` 为 0 时的控制台文字**（**confirmed**）：设置变化行写成"包裹每 0 秒、≤ 4 格提醒"。0 时改写"不看包裹"，并在 check.js 加一条。
5. **包裹读取失败看不出来**（**confirmed**）：`stats["bags"]` 在提交时就加一，出错、超时、回复里没有 `slots_free` / `slots_total` 都不计数也不记日志。加一个 `bags_failed` 计数；无法识别的回复按人限频记一行。上线后按设计稿检查 `/api/bags` 五个人都有读数。
6. **统计文字含糊**（**confirmed**）：`包裹 1` 容易看成"1 个包裹"，改成"看包裹 1 次"。另外 `calls_per_s` 没算包裹读取，要么算进去，要么在 README 注明。
7. **"战斗中不读"的测试是空的**（**confirmed**）：`test_nobody_fighting_is_read_and_a_failed_read_keeps_the_last_one` 第二轮本来就轮到 Owenheal，第三轮也没断言谁被读了。改成 Owentank 已到期且轮到它时断言它没被读、Owenheal 被读。
8. **其他没测到的路径**（**confirmed**，变异都没被发现）：加上这些测试：只被打不在战斗、读取还在进行的人、超时的包裹读取（`bags_tried` 设上、读数不变）、运行中改 `bags_s` / `bags_low_free`、inventory 排在 look 之后，以及 `start_sightings_http` 把 `bags_state` 接到 `/api/bags`。
9. **文档和键表**（**confirmed**）：README 第 99 行说 `ok: false` 的角色其他字段都是 `null`，但 `bags` 会保留上次读数。改这句话；`bags` 也加进 `record.MEMBER_KEYS`（`build_record` 先给 `null`，runner 再填），让键表保持完整。

</details>

<details>
<summary>Details</summary>

### 一次慢的 inventory 会把这个人整轮拖成超时

`read_one` 按顺序发 look、status、宽视野（轮到时）、inventory（runner.py 234–236 行）。`round()` 等的是整个 future，截止时间是 `max(2 s, 1.5 × poll_s)`。到点 future 还没完成的人整轮记为 `timeout`，已经到手的 look 也一起作废（runner.py 281–292 行）。`mcp.Client` 的单次请求超时是 2.5 秒（mcp.py 16 行），比 1 秒一轮时 2 秒的截止时间长：

```
第 N 轮    t0 ─look─status─(wide)─inventory··························
           t0+2.0 s 截止：future 没完成 → 这个人 ok:false "timeout"，已到的 look 作废
第 N+1 轮  约 t0+2.3 s 开始：inflight 还没结束 → 再记一轮 ok:false
           约 t0+2.8 s inventory 请求超时 → 异常 → 丢弃会话（runner.py 244 行）
第 N+2 轮  重新连接后读到；bags_tried 在第 N 轮已经设上 → 这个人的包裹 300 秒后再试
```

在临时导出的副本里，用一个卡住 inventory 的假客户端（截止 0.3 秒）复现过：第 1 轮 Owentank `ok=False`、`pos=None`、`hp=None`，Owenheal 正常；第 2 轮 Owentank 仍在 `waiting`；放行后第 3 轮 Owentank 恢复，`bags` 为 `None`，`bags_tried` 已设上。日志里出现 `{"member": "Owentank", "state": "timeout: ..."}`，控制台会把它显示成"读取失败"错误事件，可原因只是一次包裹读取。common/indicators.py 把 `ok: false` 的人当作 unreadable，这一两秒里守护拿不到他的 hp、位置和战斗状态。

发生的概率要看服务器慢的程度。`logs/archive/collector-20261207-000002.jsonl` 里有 1433 条每分钟统计：没有一次超时，平均每轮 219 ms。有 23 分钟最慢一轮超过 1 s，最慢 1831 ms，那几分钟的平均轮次是 470–790 ms。在那样的轮次里给最慢的人再加一次 inventory（10 KB 左右的回复），就可能超过 2 秒。bag 读和宽视野各自轮转，大约五分之一的包裹读取会和宽视野落在同一个人身上，这个人一轮要连发四个调用。

这个代价和宽视野一样，是为了守住"同一个服务器不并发调用"而接受的（`bags_due` 跳过还在读的人，这一点做对了）。最便宜的缓解办法是在 `bags_due` 里多加两个条件：上一轮 `round_ms` 超过截止时间的一半时这轮不读，不选这一轮做宽视野的人。这样不改并发模型，只是把包裹读取挪到下一个空闲的轮次。把 inventory 拆成单独的任务、下一轮再取结果，会和 look 并发打同一个服务器，违背上面那条规则，不建议这样做。

### 战斗状态未知时按"没在打"处理

`self.fighting` 在每轮末尾由 `m.get("combat") or m.get("attacked")` 算出（runner.py 319 行），下一轮的 `bags_due` 用它。`ok: false` 的人这两个字段都是 `None`，进不了这个集合；进程刚启动时这个集合是空的。所以有两种情况会在战斗中给这个人多发一次 inventory。一是控制台在战斗中重启：计划内的部署选在不打的时候，但父进程退出、崩溃后的重启不挑时机。二是这个人在战斗中有一轮读取失败（ToolError，比如服务器忙）。后一种更值得避免，因为这个人的服务器刚出过问题。调用是只读的，影响只是多一次调用的延迟，所以不阻塞合入。

用户问到的其他情形都和描述一致：启动后前五轮依次读五个人，之后每人错开一秒；还在读的人被跳过，轮到下一个已到期的人；`bags_s` 从 300 改成 60，已到期的人每轮补读一个；从 0 改回来，从没读过的人立刻到期。`bags_s` 改成 0 后停读，但已有读数留在快照和接口里，`age_s` 一直涨，接口的 `every_s` 为 0，读者要看 `age_s` 才知道读数是旧的。

### 阈值、日志和控制台文字

`learn_bags` 在读到时就算好 `level` 存进 `self.bags`，`bags_view` 和 `bags_state` 直接拿来用（runner.py 196–220 行）。在副本里先读到 5 格空位（阈值 4，`ok`），再把 `bags_low_free` 改成 6：`/api/bags` 给出 `low_free 6`，Owentank 却还是 `{"free": 5, "level": "ok"}`，要到下一次读包裹（最多 300 秒后）才变成 `low` 并记日志。在 `bags_view` 里按当前阈值现算 `level` 就能消除这种不一致；等级变化的日志可以留在 `learn_bags` 里，或在阈值变化时补记。

控制台的设置行（renderer.js 134 行）只要有 `bags_s` 字段就拼出包裹部分：

```js
r.config.bags_s != null ? `，包裹每 ${r.config.bags_s} 秒、≤ ${r.config.bags_low_free} 格提醒（原来 …）` : ''
```

`bags_s` 为 0 时显示"包裹每 0 秒、≤ 4 格提醒"。启动行用的是 `r.bags_s ? … : ''`，0 时不显示，两行不一致。

每分钟统计里的 `bags` 在提交读取时就加一（runner.py 278–279 行），出错、超时、回复里找不到两个整数都照样算一次；`learn_bags` 遇到这些情况直接返回，不记日志（runner.py 199–203 行）。如果真实的 inventory 回复把空位数放在别的层级，或者某个人一直出错，统计里每分钟照样是"包裹 1"，只有 `/api/bags` 一直是 `null`。设计稿第 6 节的上线检查（启动几秒内五个人都有读数）能在部署时发现这个问题，这一步要保留。`calls_per_s` 只算 look + status + 宽视野，没有算包裹读取。

等级日志的规则（第一次 `low` 记、第一次 `ok` 不记、`low` → `ok` 记）和控制台分支的顺序都对。等级状态只在进程内存里，每次重启后仍然快满的人会再提醒一次。

### 快照里的 bags 字段

`bags` 是 runner 在 `build_record` 之后加上的（runner.py 320–321 行）。读者都按字段名取值：common/indicators.py、travel.py、retreat.py，longmove/live.py 的 `member_view`。common/pipeline.py 109 行把整个 `members` 抄进 `data/guards/<角色>.json` 的 `collected`，所以 decide 也会看到 `bags`，但没有代码用它。

有两处文档对不上。README 第 99 行说 `ok: false` 的角色"只有 `error` 字段，其他字段为 `null`"，可超时的人仍带着上次的 `bags`。保留读数是对的，因为包裹读数和这一轮的读取无关，但这句话要改。`record.MEMBER_KEYS` 被当作队员键的清单使用（`build_record` 的 `dict.fromkeys`，longmove/tests/test_http.py 581 行的样例），现在缺 `bags`。

### 测试

在 `git archive 97c630f` 导出的临时副本里（工作区没动）逐个改 runner.py，再跑 collector 的测试。下面这些变异都没被发现：删掉 `n in self.fighting`；删掉 `n in busy`；`fighting` 只看 `combat`、不看 `attacked`；去掉半周期余量；把 inventory 挪到 look 前面；`start_sightings_http` 不传 `bags=self.bags_state`。"第一次读到 `ok` 也记日志"和"只在成功时设 `bags_tried`"这两个变异被抓到了。

第一个变异活下来的原因在 `test_nobody_fighting_is_read_and_a_failed_read_keeps_the_last_one`（test_runner.py 310–321 行）。第二轮本来就轮到 Owenheal，Owentank 两秒前刚读过、还没到期，所以"in combat: its bags wait"这条断言不管有没有战斗判断都成立。第三轮 Owentank 已到期，战斗判断才真正起作用，但测试只断言 Owenheal 的读数还是 4。不跳过 Owentank 的话，Owenheal 这一轮不会被读，读数照样是 4。在第三轮补一句 `self.assertEqual(self.calls("inventory"), ["wow_owenzc"])` 就能钉住。

接口测试（test_sightings.py 393 行）用的是一个桩 lambda，没有经过 `Collector.bags_state`。控制台的 check.js 没有覆盖 `bags_s` 为 0 的设置行。

</details>

<details>
<summary>File map</summary>

- `collector/runner.py`：`bags_due` / `learn_bags` / `bags_view` / `bags_state`；`read_one` 末尾的 inventory 调用；`round()` 里的选人、计数、`fighting` 和每个队员的 `bags`；HTTP 接线；统计加 `bags`；模块说明。
- `collector/config.py`：可调参数 `bags_s`（300，0–3600）和 `bags_low_free`（4，0–100）。
- `collector/sightings_http.py`：`GET /api/bags` 和 `start(..., bags=)`。
- `collector/README.md`：参数表、读取说明、记录格式里的 `bags`、新的"包裹空位"一节。
- `collector/tests/test_runner.py`：`Bags` 测试类，既有配置测试补上新参数，`FakeClient` 允许没有登记过的工具。
- `collector/tests/test_sightings.py`：`/api/bags` 的 HTTP 测试（桩）。
- `heal-guard-app/renderer/renderer.js`：关键事件类别"包裹"，包裹事件行，启动、统计、设置行的文字。
- `heal-guard-app/renderer/styles.css`：`kc-bags` 颜色。
- `heal-guard-app/test/check.js`：包裹 low / ok、统计、启动、设置变化五条检查。
- `reviews/design-bag-check-20261207.md`：按实现更新的设计稿。

完整 diff：`git diff ca6a52b 97c630f`（在 `C:\Users\Administrator\Desktop\wow-bags-dev1`）。

</details>

**Verdict**: APPROVED with suggestions
