# 设计：游戏调用代理（call broker）＋ loot+ / longmove 拆成独立进程

- 日期：2026-12-13（UTC）
- 来源：wow 指挥官 msg_5788b9f7bc6d（用户观点：loot+ 和 longmove 业务上不相干，不该共用一个进程）。
- 状态：**设计稿，待指挥官审阅**。不改代码、不重启。
- 原则：通用。代理不认识任何任务、地区、副本或模块名，只认识"调用方""角色""工具类别""优先级"。

## 0. 摘要

1. 新进程 `python -m broker serve`：统一持有五个角色的 MCP 连接，负责每人限速、退避和"谁在动角色"的仲裁（移动租约）。
2. 接口：本机 **Unix domain socket**（`run/broker.sock`，目录 0700、文件 0600），上面跑 HTTP/1.1 + JSON。不开 TCP 端口。
3. 所有模块都变成它的客户端：采集、五个守护、longmove、loot+、grind、命令行工具。loot+ 从 longmove 进程里拆出来，成为 `python -m lootplus serve`。以后改哪个模块就只重启哪个。
4. "谁在动角色"从猜变成查：代理知道每一条移动类调用是谁发的、谁持有这个角色的移动租约、服务器 follow 是谁开的。loot+ 不再读守护日志、看位置变化去猜。
5. 迁移分 8 步，每步只重启一个服务。每个客户端都有 `use_broker` 开关，关掉再重启这个服务就回到直连。
6. 代理挂了：客户端立刻收到连接被拒，按"游戏通道不可用"处理（守护不动、longmove 暂停、loot+ 结束本轮、采集标读不到）。控制台 5 秒内把它拉起来，租约过期重建。

## 1. 现状：两样共享基础设施分散在各处

### 1.1 游戏调用通道

| 谁 | 连接 | 限速 / 退避 |
|---|---|---|
| 采集 `collector/runner.py` | 每人 1 个 `mcp.Client`（keep-alive），约 7.7 次/秒 | 自己判断退避（`BACKOFF_ERRORS`：Too many open files、502、server_busy），写进 snapshot 的 `backoff`，别人照着放慢 |
| 守护 `decide/execute.py` | 每个守护 1 个 | 读 snapshot 的退避 |
| longmove `longmove/live.py` | 每人 1 个，另有 route 的 path_plan 会话 | `Live`：每人一把锁、`pace_s`、`call_now` / `call_once` / `call_patient` |
| loot+ | 借用 longmove 的 `Live`（所以只能在同一进程里） | 同上，`call_once`：不等、不重发 |
| grind、工具（reenter、quests、gear、lootmethod、skills_sync） | 各开各的 | 各自处理或不处理 |

同一时刻每个角色有 3 到 5 个会话，全队 15 个以上。12-09 后端 sidecar 曾经因为连接太多报 "Too many open files"，五人全部掉线，keep-alive 就是为这个做的。退避的判断在采集器里，其他模块只能间接跟随。

### 1.2 "谁在动角色"的仲裁（现在靠约定和猜）

- loot+ 让位（Y2 / Y3）：读 `logs/decide_<m>.jsonl` 里守护最近 5 秒的 move / follow，看 `Live.sent_t`，看 `data/grind/pull.json`，再看位置有没有变化去猜"被别人移动"。今天还要补"longmove 刚停下后 8 秒内的 follow 不算"（8103282），这正说明靠猜不可靠。
- 人工控制：`data/manual/<m>.json`，守护的执行器在发 move / follow 前去读这个文件。
- longmove：`follow_skip`（治疗、法师不 follow），守护写在决策记录里的 `shore_wait`，变羊标记，模块 2 的赶路不还手和撤退。
- 撤退：`data/retreat_force.json`，模块 2 的撤退判断。
- 操作会话（领航员等）直接用自己的 MCP 配置调用服务器，所有模块都看不见，只能从位置变化里猜。

## 2. 代理的职责与边界

代理做的：

- 持有连接：每个角色每条通道一个 keep-alive MCP 会话（见 3.3），沿用 `collector/mcp.py` 的规则：凭据只在内存里，不跟随重定向，只用 https，发送失败只重发一次，已经发出去就绝不重发。
- 每人限速和全局退避：统一判断，统一执行。
- 工具分类和铁律：按工具名分成 `read` / `act` / `move` / `party` / `forbidden`（4.1），`forbidden` 一律拒绝。
- 移动租约：申请、续期、释放、优先级抢占，以及事件流。
- 记账：每个调用方、每个角色、每类工具的次数、延迟和错误，每分钟写一行汇总。

代理不做的：

- 不做任何决策：不选目标、不判断战斗、不规划路线。它不认识"拾取""长途移动"这些业务概念。
- 不缓存游戏状态，也不替调用方重试非幂等调用。
- 不读其他模块的文件。

## 3. 接口

### 3.1 传输方式：Unix domain socket 上的 HTTP/1.1

- 路径：`<项目>/run/broker.sock`。`run/` 目录权限 0700，socket 文件 0600，属主是运行控制台的用户。用的是操作系统自带的文件权限，不另造鉴权；别的本机用户连不上。代理启动时检查目录和文件权限，不对就拒绝启动。
- 不开 TCP 端口（不监听 0.0.0.0，也不监听 127.0.0.1）。好处：没有端口冲突，不会被别的机器访问，也不会被同机其他用户访问。
- 为什么用 HTTP 而不是自己定的二进制协议：标准库就有（`socketserver.UnixStreamServer` + `http.server`、`http.client` 连 Unix socket 只要十几行），能用 `curl --unix-socket` 手动排查，和现有的 `/api/longmove`、`/api/loot` 风格一致。
- Windows：项目还留着 Windows 时期的路径。Windows 上第一版不支持代理，客户端保持 `use_broker: false` 直连，以后再做命名管道。
- 顺带记一个发现（不在这次改动范围里）：现有的 8771（采集）、8772（longmove / loot+）是 127.0.0.1 上不鉴权的 HTTP，本机任何用户都能让 longmove 出发。迁移第 8 步以后，建议把它们也挪到同一个 0700 目录下的 Unix socket，或者至少只给 GET 留在 TCP 上。

### 3.2 端点

| 方法 路径 | 作用 |
|---|---|
| `POST /call` | 一次游戏调用：`{client, member, tool, args, lane?, deadline_s, wait, lease?}`，返回 `{ok, result \| error, kind, sent, queued_ms, call_ms}` |
| `POST /lease` | 申请或续期：`{client, member, kind:"move", priority, ttl_s, reason}`，返回 `{granted, lease_id, holder?, until}` |
| `DELETE /lease/<id>` | 释放 |
| `GET /events?since=<seq>` | 立即返回 seq 之后的事件（不阻塞，客户端每个 tick 带上次的 seq 来取） |
| `GET /state` | 每人的通道、排队数、限速、退避、租约、服务器 follow 状态；`?brief=1` 精简版 |
| `GET /health` | 存活、版本、启动时间 |

`client` 是调用方自报的名字（`collector`、`guard:Owentank`、`longmove`、`lootplus`、`grind`、`tool:gear` 等），只用于记账和事件，不当作鉴权。权限边界是 socket 文件权限。

### 3.3 通道和排队

- 每个角色三条通道，每条一个 MCP 会话，各自 FIFO，各自同时只有一个请求在途：
  - `rt`（实时）：守护的战斗动作，所有"停下"类调用（原来的 `call_now`：主力原地停、离船）。
  - `read`：采集的 look / status / bags / quest_log 等读取。
  - `bulk`：longmove、loot+、grind、工具的其余调用。
  - 这样每人 3 个会话、全队 15 个，比现在少；读取不会挡住战斗动作。
- 排队规则：
  - `deadline_s`：调用方给，默认 `act` / `move` 2 秒、`read` 3 秒。在队里超过期限的请求不发出去，直接返回 `kind:"expired"`，避免过时的移动被执行。
  - `wait:false`（原来 loot+ 的 `call_once`）：通道正忙或还没到限速时间，立即返回 `kind:"deferred"` 和 `wait_s`，什么都不发。
  - 不会排很久：队列长度上限每通道 4，满了返回 `kind:"busy_local"`。
- 限速：每人每通道两次调用之间至少 `min_gap_ms`（默认 0，和现在一样）。退避时 `read` 和 `bulk` 通道的间隔拉到 `pace_s`（3 秒），`rt` 不受影响。
- 退避的判断：任一通道收到 `BACKOFF_ERRORS` 里的错误（沿用采集器现在的正则），就记一次；规则和采集器现在一样（多少次进入、多久没错误退出），只是判断挪到代理里。状态在 `/state` 和事件里，采集器照旧把它写进 snapshot，给还没迁移的模块用。
- 调用结果分类（`kind`）：`ok` / `game_error`（游戏回复的错误，比如 "no path"）/ `lost`（已发出但没收到回答，不重发）/ `expired` / `deferred` / `busy_local` / `denied`（工具被禁或租约不允许）/ `backoff`（退避中、调用方要求不等）。

### 3.4 移动租约

对象：`(member, "move")`。拿到租约，就是"这个角色的位置现在由我控制"。

- 字段：`lease_id`、`holder`（client 名）、`priority`（0–100）、`until`（`ttl_s` 最多 5 秒，要不断续期）、`reason`（给人看的文字）。
- 申请：
  - 没人持有，或者持有者已过期：批准。
  - 有人持有：
    - 新申请的优先级严格更高：抢占。原持有者的租约立刻作废，事件流里出一条 `lease_lost{lease_id, by, priority}`；它下一次用旧租约调用时得到 `denied` 和原因。
    - 优先级相同或更低：不批准，返回当前持有者和到期时间。
- 续期：同一个 `lease_id` 再申请一次，到期时间顺延。
- 释放：`DELETE`，或者到期自动释放。
- 移动类工具（4.1）怎样才能发出：
  - 带的租约有效：发出。
  - 不带租约，而这个角色当前没人持有租约：发出（隐式短租约，0.5 秒，优先级取调用方的默认值）。这样可以一步步迁移。
  - 不带租约，而别人持有：`denied`。迁移初期的 `observe` 模式只记录、不拒绝（6.2）。
- 优先级是通用的等级，不写模块名。由调用方按自己当前的意图选择：

| 级别 | 含义 | 例子（只是例子，代理不认识） |
|---|---|---|
| 100 | 保命 | 快淹死了上浮、低血自救、大撤退 |
| 80 | 人工 | 操作会话的手动控制（`decide.manual` 改成申请这个级别） |
| 60 | 战斗站位 | 守护在战斗中走位 |
| 40 | 赶路 | 长途移动带队 |
| 30 | 任务自动化 | 拾取、grind 拉怪 |
| 20 | 闲时跟随 | 守护脱战时跟随主力、远距离跟随 |

- 服务器 follow 也算移动：代理记下"X 在 t 对角色 m 发了 follow，目标是 Y"。直到对 m 的 `stop_follow`、`move_to`、`attack` 成功，或者 m 被别人抢了租约，这个 follow 都记在 X 名下。`/state` 和事件里都有 `follow{member, by, target}`。

### 3.5 事件流

事件只加不改，每条带 `seq`，最多保留 2000 条：

- `call{member, client, tool_class, tool, ok, lease_holder}`：只记 `move` / `party` 类工具，不记读取。
- `lease{member, holder, priority, granted | renewed | released | expired | lost, by?}`
- `follow{member, by, target, on | off}`
- `backoff{on | off, why}`、`channel{member, lane, reopened | failed}`

## 4. 工具分类和铁律

### 4.1 分类（代理里的一张表，未列出的工具一律按 `act` 处理）

- `read`：look、status、inventory、equipment、item_info、skills、quest_log、quest_detail、party、path_plan、events、spellbook 等。
- `move`：move_to、stepback_to、follow、stop_follow、jump、unstuck、board_transport、leave_transport、fly、attack（服务器会追着打，所以算移动）、interact、use_object、loot（走过去）。
- `party`：set_loot_method、invite、party_promote 等。
- `act`：cast、use_item、target、stop_attack、say 等其余工具。
- `forbidden`：delete_character、create_character、recall_to_start、destroy_item（loot+ 的铁律，`NeverDestroy` 上移到代理），以及 leave_world。一律 `denied`，不发出，记一行。以后要放开，只能改代理的配置并重启代理。

### 4.2 进出世界的铁律

`list_characters`、`enter_world` 归 `act`，但只有 `client` 以 `operator:` 开头的调用方能用。这只是防误用，不是安全边界。

## 5. loot+ 怎么不再猜

现在的做法（读守护日志、`sent_t`、grind 的标记、位置变化）换成：

1. loot+ 要带谁走（派去捡尸体、陪走），先给他申请租约（优先级 30），每个 tick 续期，走完释放。
2. 被抢（`lease_lost`，比如守护上浮 100、人工 80、longmove 出发 40）：这就是让位，原因精确到"被谁、因为什么"，不需要从位置变化里推断。
3. 开新一轮之前看 `/state`：五人里有人被优先级不低于 30 的租约占着，或者有别人开的服务器 follow，就不开，并写明原因（"Owenblade 被 longmove 的 follow 带着"）。
4. 位置变化的判断（Y2 / Y3 (a)）只留给代理看不见的情况：操作会话没走代理、直接调用服务器。第 8 步把操作会话也接到代理以后，这部分可以删掉。
5. 今天的特例（longmove 停下后 8 秒、读 decide 日志、grind 标记）在第 7 步删除，由租约和 follow 记录取代。

守护、longmove、grind 同样受益：比如治疗、法师的守护在长途移动时就能看到"主力被 longmove 以 40 级租约带着"，不需要 `follow_skip` 这种约定。这些可以在后续逐步改，不在本设计的必做范围。

## 6. 迁移步骤（每步只重启一个服务，都能回滚）

每个客户端加配置 `use_broker`（默认 false）和 `broker_mode`（`observe` / `enforce`）。回滚：把这个服务的 `use_broker` 改回 false，再重启这个服务。

| 步 | 做什么 | 重启谁 | 回滚 |
|---|---|---|---|
| 0 | 新进程 broker，先没有客户端。控制台的 DAEMONS 里加上它（infra，最先启动、最后停止）。在这之前可以和现在的守护一样，用 `--parent-pid` 手动挂到控制台下面 | 只启动 broker（控制台下次重启时才会自动管理它） | 停掉 broker |
| 1 | 命令行工具（gear、reenter、quests 的 party 读取、lootmethod、skills_sync）走代理 | 不重启 | 关开关 |
| 2 | grind 走代理（拉怪时申请 30 级租约） | grind | 同上 |
| 3 | 采集的读取走代理（`read` 通道），退避改由代理判断，采集照旧写进 snapshot | collector | 同上 |
| 4 | 五个守护逐个走代理。先用 `observe`：移动类调用带上租约，冲突只记录不拒绝。`decide.manual` 改成申请 80 级租约，同时兼容旧文件 | 每次一个守护 | 同上 |
| 5 | loot+ 拆成独立进程 `python -m lootplus serve`（自己的 Unix socket）。longmove 设 `host_lootplus: false`，`/api/loot*` 暂时转发给新进程，旧的调用方照样能用 | 先启动 loot+，再重启 longmove | longmove 设回 `host_lootplus: true` 再重启，停掉 loot+ |
| 6 | longmove 走代理（带队时申请 40 级租约，停下类调用走 `rt` 通道） | longmove | 关开关 |
| 7 | loot+ 改用租约和事件来判断让位，删掉读守护日志等猜测逻辑（5 节） | loot+ | loot+ 设 `yield_by: "signs"` |
| 8（可选） | 代理提供一个 MCP 接口，操作会话的 mcp.json 指向它，所有调用都经过代理；之后考虑 `enforce` | 不重启服务，操作会话重新加载配置 | mcp.json 改回去 |

每一步都要先通过测试（第 9 节），在游戏里跑满一段时间（比如 1 小时，没有新的错误类型），才进入下一步。

## 7. 代理挂了怎么办

- 客户端收到连接被拒或超时，一律按"这次调用没发出去"（`kind:"unavailable"`）处理。只有连接在请求发出后才断开时算 `lost`：服务器可能已经执行了，绝不重发。
- 各模块现有的"读不到 / 数据过期"路径就是降级方案：守护不出手（和读不到数据时一样），longmove 暂停，超过 `stale_max_s` 停下交回，loot+ 结束本轮，采集把五人标成读不到。
- 不自动切回直连：同时有直连和代理两条路，会让仲裁失效、连接数翻倍。切回直连只能人工改 `use_broker` 并重启那个服务。
- 控制台：broker 在 DAEMONS 里属于 infra，`pulse` 是 `data/broker/state.json`（每秒更新）。退出就自动拉起，间隔 1、2、5 秒递增，最多 5 秒。连续失败 5 次后不再拉起，界面标红，并发 notify。
- 重启后：所有租约和 follow 记录清空（只保存在内存里），客户端在下一个 tick 重新申请。MCP 会话重新建立。代理第一次连接服务器前不知道角色在不在世界里，由采集器照旧判断。
- 停止：`logs/broker.stop`，和其他模块一样。代理先拒绝新调用，等在途的调用完成（最多 2 秒），再关闭会话。

## 8. 容量和延迟

- 调用量：现在全队约 8–9 次/秒（采集 7.7 + 守护 + longmove / loot+），代理是单进程线程池，15 条通道各一个工作线程，没有压力。
- 多出来的延迟：一次本机 Unix socket 往返约 0.1–0.5 毫秒，相对 70–150 毫秒的游戏调用可以忽略。验收标准：p99 增加 ≤ 5 毫秒。
- 连接数：从现在每人 3–5 个降到固定 3 个，全队 15 个，后端压力只会变小。

## 9. 测试方案

1. 单元测试（代理自己，用进程内的假 MCP 服务器）：
   - 工具分类表；forbidden 一律拒绝且不发出。
   - 通道：同一角色的 `read` 堵住时，`rt` 照样发出；队列上限；`deadline` 过期不发；`wait:false` 返回 deferred 且不发。
   - 发出后连接断开算 `lost`、不重发；发送失败只重发一次（沿用 `mcp.py` 现有测试）。
   - 退避：按错误正则进入和退出；退避时 `rt` 不受影响。
   - 租约：批准、续期、到期、释放、更高优先级抢占并产生 `lease_lost`；相同优先级不能抢；`observe` 和 `enforce` 两种模式；隐式短租约。
   - follow 记录：follow 之后，move_to / stop_follow / attack 都会结束它；被抢租约时结束。
   - 事件流：seq 连续，`since` 取到的正好是之后的事件，超过上限后丢掉最旧的。
   - socket 权限：目录或文件权限不对时拒绝启动。
2. 客户端兼容测试：每个客户端用同一个测试场景分别跑 `use_broker: false` 和 `true`（true 时后面接一个转发给同一个假服务器的代理），发出的游戏调用序列要完全一致（工具、参数、顺序）。现有的 longmove、loot+、守护测试世界都可以复用。
3. 故障演练：假服务器注入 502、Too many open files、server_busy、长时间无响应、发出后断开；代理被 kill、被重启。检查每个客户端都走降级路径，不卡住、不重发移动，代理恢复后自己接上。
4. 仲裁回放：用今天的日志事件（05:11、05:18、05:24、06:54 的 Y2 / Y3）构造场景，验证租约方案能给出准确的让位原因，并且长途移动刚结束时不会误让位。
5. 游戏内验证：每一步迁移后，先让守护 dry_run 跑 10 分钟，对比 broker 记账和原来各模块的调用统计；再切换到实战。

## 10. 待指挥官决定

1. 是否同意用 Unix socket、不开 TCP 端口（Windows 第一版不支持代理）。
2. 优先级表（3.4）的级别和含义。
3. 第 4 步守护是否长期保持 `observe`，等第 8 步操作会话也接入代理后才考虑 `enforce`。
4. 实施顺序：建议先做 0–3 和 5（拆出 loot+ 是用户最在意的），再做 4、6、7。
