# 基础设施审查：采集 / 共享信息 / 守护进程 / 控制台进程管理（2026-12-04）

这套管线把读游戏、算共享信息、决策执行拆成三类进程，靠 `data/` 下的 JSON 文件交换数据。文件交换在 Windows 上是稳的（压力测试零失败），执行器白名单和 MCP 凭据处理也干净。问题集中在两处。一是"数据到底多旧"：快照时间戳记的是本轮结束时刻，一个成员慢会让另外四人的旧数据被当成新鲜的。二是"失败怎么归类"：一次读不到就清空守护记忆、撤掉共享标记；公共冷却被当成技能冷却，Taunt、Kick 这类技能会被锁 5 到 15 秒。另外，控制台的"强制结束全部"会连带杀掉旧控制台（PID 43080）正在实战的 teamfight 守护。

Watch for：第 1 到 3 条严重问题（都已复现）会直接影响实战中的决策；第 7 条在旧控制台还带着实战守护时最危险；第 5、6、8 条会让角色多放法术、按演练结果行动，或在停止后继续跟随。

**Verdict**: NEEDS_CHANGES

## High-level view

采集每轮并行读五个人，但要等最慢的那个回来才写一条记录，记录的 `ts` 是写的时刻（已确认）。一个成员的 MCP 服务器卡住时，全队这一轮都在等；等到了，另外四人几秒前的数据又被盖上"刚读的"时间戳，共享信息和守护照常按它执行。

守护把"读不到"（一次 look 失败）和"死了"同样处理：清空树的记忆，并把空标记写到 `data/marks`（已确认）。法师的羊、盗贼的凿击、坦克的锁定标记会在其他四个守护眼里瞬间消失；恢复后树会以为战斗刚开始，施法者再后撤一次。

执行器的白名单很严，弱点在失败分类。对自带冷却的技能，公共冷却的"not ready"被当成真冷却，技能被锁住，后面的 fallback 也被拖下水（已确认）。传输错误（超时、断线）被当成"其他原因"，接着在新会话上放下一个技能，可能一轮放出两个法术（已确认）。

`data/marks` 是五个守护共享的，但写入不区分演练和真实执行：dry-run 的法师照样发布"羊"，真实执行的队友就不去打那只其实没被羊的怪（已确认）。读取端对单个坏文件也没有隔离，一个结构不对的文件就能让五个守护每轮都出错。

进程生命周期方面，`--parent-pid` 和 pid 文件只看"这个 PID 有没有活进程"，PID 复用时会误判（很可能，概率低）。守护退出时不撤销服务器端的跟随；旧 guardkit 有这一步，这次丢了（已确认）。新守护也不认识旧系统的团队锁和 SOLO_MODE，跑旧脚本或手动接管时会抢操作（很可能）。

控制台只结束它识别出来的进程，但"识别出来"包括旧 teamfight 守护和别的窗口的子进程。`kill()` 不带 pid、或者 pid 无效时，会全部杀掉（已确认）。设置写入在读不到 `decide/config.json` 时会用空对象重写整个文件。进程查询失败时，启动会当作什么都没在跑而放行。

<details>
<summary>Issues (20)</summary>

按严重程度排序。"已复现"指用 `%TEMP%\infra_review\` 下的离线脚本验证过：脚本只用假的 MCP 客户端和临时目录，替换了 taskkill / PowerShell / spawn，没有调用游戏、没有启动或结束任何进程。

**严重**

1. **快照时间戳掩盖数据年龄**（已确认，已复现）
   - 位置：`collector/runner.py:152-155, 177`，`collector/snapshot.py:60-69`，`decide/runner.py:91`
   - 出事场景：某个成员的 look/status 变慢（服务器卡顿、8 秒超时、重连）时，整轮都在等它。`ts` 取的是本轮结束时刻，另外四人的数据其实已经旧了 `round_ms`，`is_stale` 仍然判为新鲜，守护按几秒前的血量和位置治疗、移动、控怪。实测：一人慢 6 秒，数据旧 8.9 秒时 `is_stale` 还是 False。
   - 改法：`ts` 用本轮开始时刻 `t0`，或者每个成员记自己的 `read_ts`、记录里放最旧的那个，`is_stale` 按它判断。守护同时检查 `source.ts`，不只看 guards 文件自己的 `ts`。和第 4 条一起改。

2. **一次读不到就清空守护记忆、撤掉共享标记**（已确认，已复现）
   - 位置：`decide/runner.py:99-106`
   - 出事场景：任意一个角色一次 look 失败，就会被记成 `unreadable`，守护进入观察：`memory.clear()`，再把空标记写到 `data/marks`。这个角色自己发布的 sheep / gouge / stun / focus / dot 标记对全队立即消失，队友可能打醒羊、叠控；坦克读失败时 focus 标记消失，法师可能去羊坦克的目标。恢复后 `fight_clock`（`trees/shared.py:112-129`）发现 `in_fight` 没了，会再判一次"开打"，治疗和法师中途再沿来路后撤；`memory["follow"]` 也丢了，开打时的 `stop_follow`（`shared.py:282-284`）不会再发。
   - 改法：只有 dead / ghost 才清空记忆。`unreadable` 只观察，不清记忆，不重写标记（标记本身有到期时间）。或者仿照 `main_hold_s`，连续读不到超过几秒再清。

3. **公共冷却被当成技能冷却，关键技能被锁 5 到 15 秒**（已确认，已复现）
   - 位置：`decide/execute.py:220-231`
   - 出事场景：上一个动作刚施法成功，公共冷却还没过，树又要放一个自带冷却的技能（Taunt、Shield Bash、Kick、Gouge、Hammer of Justice、Mocking Blow、Desperate Prayer……）。服务器回 "not ready"，代码只在 `own_cd == 0` 时才认作公共冷却，于是按冷却锁住 `min(15, max(2, cd/2))` 秒：Taunt 5 秒，Shield Bash 6 秒，HoJ 15 秒，而它半秒后就能用。这时也不停下，fallback 里的技能同样失败、同样被锁，一个动作发出多次施法。只有骑士树（`paladin.py:99-100`）自己避开公共冷却。
   - 改法：执行器记住上次服务器接受施法的时间。"not ready" 且距那次不到 1.5 秒，或者这个技能不在执行器自己记的冷却里，就按公共冷却处理：标记 1 秒并停止 fallback。只有执行器记过它的冷却、或者离上次施法已超过公共冷却时，才按技能冷却标记。

**中**

4. **一个成员慢，全队每一轮都被拖住**（已确认，已复现）
   - 位置：`collector/runner.py:154`，`collector/mcp.py:40, 48-51`
   - 出事场景：`pool.map` 要等五个人都回来。单次调用超时 8 秒，重连还要多发 initialize 和 initialized 两个请求。只有一个人的服务器挂着时，全队每轮也要 8 秒以上；这期间没有新快照，五个守护都不动。实测 round_ms=6001。
   - 改法：每轮设截止时间（比如 max(1.5×poll_s, 2 秒)），到点就用已经回来的成员写记录，迟到的记为 timeout（ok=false）。它的调用在后台跑完之前，不再给它发新调用。超时降到 2 到 3 秒。

5. **施法遇到传输错误时，继续在新会话上放下一个技能**（已确认，已复现）
   - 位置：`decide/execute.py:108-118, 220-233`
   - 出事场景：cast 请求超时或连接被重置，服务器可能已经执行了。这类错误被归为 "other"，标记 2 秒后，fallback 里的下一个技能立即在新会话上发出，同一轮可能真的放出两个法术。每个 fallback 都可能再等 8 秒超时加重连，一个动作能阻塞几十秒，期间不检查停止文件和父进程。实测：一个动作发出了 2 个 cast 请求。
   - 改法：`_call` 把 ToolError 和传输错误分开。遇到传输错误就结束整个 fallback，返回 `why="transport"`，不标记技能，下一轮让树按新数据重新决定。

6. **dry-run 守护往共享标记里写东西**（已确认，已复现）
   - 位置：`decide/runner.py:118, 157-163`
   - 出事场景：控制台允许守护以演练模式启动。演练中的法师决定羊一只怪后，sheep 标记照样写进 `data/marks`（实测：结果 `ok: None`，`read_all` 却读到了这只羊），真实执行的坦克、盗贼、骑士读到后就不去打那只怪，而它根本没被羊。
   - 改法：dry-run 时不写共享标记（只记在决策文件里），或者写到单独目录，`read_all` 不读它。

7. **"强制结束全部"会杀掉旧控制台正在实战的守护**（已确认，已复现）
   - 位置：`heal-guard-app/main.js:311-318, 459`
   - 出事场景：`kill()` 不带 pid，或者 pid 是 0、"abc" 这类无效值（`Number` 之后为 0 或 NaN）时，`forceKill` 会结束 `listProcesses` 识别出的所有进程，包括 legacy 的旧 teamfight 守护，以及 other_app / external 的模块。本机现在 6 个旧进程（38996、41068、36216、39460、1876、39536）都在识别范围内。确认框里列的是渲染进程最多 4 秒前缓存的 PID，main.js 实际杀的是确认之后重新查询的列表，两份可能不一样。
   - 改法：kill 必须带确认框里的那份 PID 列表，main.js 只结束"这份列表 ∩ 新查询结果 ∩ 非 legacy"的进程。pid 不是正整数就拒绝。legacy 进程只能逐个按 PID 结束。

8. **守护退出时不撤销服务器端跟随**（已确认，读代码）
   - 位置：`decide/runner.py:220-224`；旧版做法见 `teamfight/lib/guardkit.py:246-255, 397`
   - 出事场景：服务器端跟随在守护退出后还会继续，所以旧 guardkit 退出时会发一次 `stop_follow`。新 runner 只关闭会话，而新的树发 follow 很频繁（今天的 dry-run 日志里，治疗和法师大约每 3 秒一次）。一键停止、强杀或父进程退出后，治疗和法师会继续跟着坦克走；接着手动操作、跑脚本或切回旧系统时，角色会被拖走。
   - 改法：`run()` 的 finally 里，如果当前有跟随（`memory["follow"]`，或执行器记录过成功的 follow）且不是 dry-run，就用短超时发一次 `stop_follow`，失败只记日志。

9. **新守护不认识团队锁和暂停开关**（很可能，取决于旧脚本还用不用）
   - 位置：`decide/runner.py:96-125`，`heal-guard-app/main.js:340`；旧版做法见 `guardkit.py:202-234, 425`
   - 出事场景：team_fight、dungeon_fight、farm、quest_run 等脚本持有 `teamfight/.lock` 时，或者有 SOLO_MODE 时，旧守护会让路，新守护不会；控制台也只认 LEGACY 列表里的 6 个守护脚本名。新守护运行时再跑这些脚本，或者模型直接用 MCP 操作角色，就是两边同时操作同一个角色。
   - 改法：守护每轮检查一个暂停文件（新的 `data/pause`，或沿用 SOLO_MODE / 活着的 `.lock` 持有者），存在时只观察。控制台把活着的 `.lock` 持有者也当作 legacy，拒绝启动。

**低**

10. **`--parent-pid` 和 pid 文件只看 PID 有没有活进程**（很可能，设计上分不出来，发生概率低）
    - 位置：`collector/runner.py:286-322, 325-344`，`collector/__main__.py:29-42`，`decide/__main__.py:38-44`
    - 出事场景：控制台崩溃后，子进程在下次检查前（最多 1 秒；卡在执行器 fallback 或一轮 8 秒以上的采集时更久）这个 PID 被别的进程用了，子进程会以为父进程还在，继续在游戏里行动（新开的控制台会把它们列为 external，还能停掉）。另一种情况：硬杀或断电留下的 pid 文件，PID 被复用后，模块会报 already running、拒绝启动。
    - 改法：父进程检查改为启动时 `OpenProcess(SYNCHRONIZE)` 并一直持有句柄，用 `WaitForSingleObject(h, 0)` 判断；句柄没关时这个 PID 不会被复用。单实例检测改为进程生命周期内持有的文件锁（`msvcrt.locking` 或独占打开），进程一死锁就释放，同时消除"检查和写 pid 文件之间"的竞态。

11. **一个结构不对的标记文件让五个守护都停**（已确认，已复现）
    - 位置：`decide/marks.py:39, 53-70`
    - 出事场景：`data/marks` 下有一个合法 JSON、但结构不对的文件（`{"marks": [1]}`，或 `{"marks": {"gouge": ["x"]}}`），`clean()` 会抛 AttributeError，`read_all` 跟着抛，五个守护每轮都 round_error、不行动。守护自己写的文件都经过 `clean()`，只有手改或别的程序写进来才会触发，但一旦触发就是全队。
    - 改法：`read_all` 对每个文件单独 try，坏文件跳过并记一次日志；`clean()` 遇到非 dict 返回空。

12. **改轮询设置会冲掉 `decide/config.json` 的其他内容**（已确认，已复现）
    - 位置：`heal-guard-app/main.js:126-131, 465`
    - 出事场景：`writeRetreat` 读不到或解析失败（编辑器保存到一半、手改出了语法错）时用 `{}` 起头，整个文件被重写成只剩两个 `retreat_yd`。另外每次 `poll:set` 都把 Owenheal 和 Owenfrost 写成同一个值；不传退后码数时用 Owenheal 的值，手动给法师设的不同值会被覆盖。现在文件里只有 `retreat_yd`，眼下损失不大。
    - 改法：解析失败就返回错误、不写；值没变就不写；两个角色分开写。

13. **进程查询失败时，启动当作什么都没在跑**（已确认，已复现）
    - 位置：`heal-guard-app/main.js:330, 251, 264`
    - 出事场景：PowerShell / CIM 出错且没有输出时，`rows = []`，start / startAll 会认为旧守护和本模块都没在运行，照常拉起进程。目前靠采集的 `exclusive_with`（旧 poller 的 pid 文件，38996 在跑）以退出码 3 兜住，守护随之中止；但旧守护自己的 pid 文件不在 `exclusive_with` 里。
    - 改法：fresh 查询失败时，start / startAll / stop / kill 直接返回错误。`exclusive_with` 加上旧守护的 pid 文件，decide 启动时也检查。

14. **启动、停止、强杀没有串行化**（很可能）
    - 位置：`heal-guard-app/main.js:229-272, 274-288`
    - 出事场景：渲染进程只禁用被点的那个按钮。先后点两个守护的启动，或者一键启动和单个启动重叠时，每次操作都要先等约 1.5 秒的进程查询才 spawn，两边看到的都是"采集和共享没在跑"，各拉一份；后一个采集因为 pid 文件退出，被报成"采集进程立即退出"，并中止它带的守护。
    - 改法：main.js 用一个 promise 队列让 start / startAll / stop / kill 依次执行。

15. **IPC 用 `DAEMONS[id]` 判断模块名合法**（已确认，已复现）
    - 位置：`heal-guard-app/main.js:249, 278`
    - 出事场景："constructor" 这类原型属性名能通过检查。没有其他守护在跑时，`stop("constructor")` 会把采集和共享停掉。渲染进程是本地可信界面，风险小。
    - 改法：用 `Object.hasOwn(DAEMONS, id)`；`opts` 只取 `dryRun` 布尔值；`config:save` 检查 python 路径存在。

16. **时钟回拨后，记录永远不算过期**（已确认，已复现）
    - 位置：`collector/snapshot.py:52-69`
    - 出事场景：`age` 为负时 `is_stale` 返回 False。因为有 (pid, seq) 去重，影响限于一条旧记录被当作新记录处理一次。
    - 改法：`age < -1` 也判为过期。

17. **断线重连时不关闭旧会话**（很可能）
    - 位置：`collector/runner.py:142`，`decide/execute.py:117`，`decide/skills_sync.py:76`
    - 出事场景：每次失败都开一个新会话，旧会话留在服务器上。长时间不稳定时，服务器端会话越积越多（后果取决于服务器的会话上限和回收策略）。
    - 改法：丢弃客户端前尽力 `close()`（短超时，可以放到后台）。

18. **进程表查询开销偏大**（已确认，已测量）
    - 位置：`heal-guard-app/main.js:323-349`
    - 出事场景：旧控制台在 PowerShell 端按命令行过滤，新版不过滤。本机 34 个 python 进程，返回 150 KB JSON；一次查询耗时 1.5 秒、CPU 0.4 秒，渲染进程每 4 秒查一次，而且没有并发去重，系统忙时会叠起多个 PowerShell。
    - 改法：在 `-Filter` 里加 CommandLine 条件；同一时刻只跑一个查询，其他调用复用同一个 promise；空闲时缓存时间拉长。

19. **日志不轮转，round_error 不记出错位置**（已确认，读代码）
    - 位置：各模块的 `log()`，`heal-guard-app/main.js:206-207`，`decide/runner.py:213`
    - 出事场景：`*.jsonl` 和 `*-app.out/err` 只增不减（旧 heal_guard.jsonl 约 9 MB/天），控制台首次加载时每个文件读 2 MB。decide 的 round_error 每次都记，但不记出错位置；旧 guardkit（`guardkit.py:438`）会记 traceback 的最后三帧。
    - 改法：按天或按大小轮转。round_error 加上 traceback 帧，并像 collector 那样限频。

20. **同名技能升级后不会用新等级**（已确认，读代码）
    - 位置：`decide/execute.py:120-138, 189-191`
    - 出事场景：技能书只在树用到不认识的名字时才重读。训练出 Heal Rank 2 后，`spells["Heal"]` 还指向 Rank 1，直到重启。
    - 改法：定期（比如脱战时或每 10 分钟）强制重读一次。

</details>

<details>
<summary>Details</summary>

### 快照 `ts` 是本轮结束时刻，最慢的成员决定全队的节奏和数据年龄

采集一轮的骨架是 `t0 = clock()`，`pool.map(read_one, members)`，`now = clock()`，最后写 `"ts": round(now, 3)`。五个人的 look 是并行发的，四个快的人几百毫秒就有结果，但要等最慢的那个回来才落盘，落盘的时间戳又是"等完的那一刻"。

```
t0        t0+0.2s                          t0+6s = ts          ts+2.9s
|-- 4 人的 look 已返回 --|... 等 Owenfrost ...|-- 写 snapshot --|-- 仍判为新鲜 --|
                                              common -> guards -> 守护按 8.9 秒前的数据执行
```

用假客户端让 Owenfrost 的 look 慢 6 秒（`verify_py.py` 第 1 段）：

```
round_ms=6001  Owentank look read 6.00 s before the record's ts
is_stale right after the write: False
is_stale 2.9 s later (Owentank's hp is then 8.9 s old): False
```

common 写 guards 文件时用的是自己的 `now`，守护的 `new_info` 只按 guards 文件的 `ts` 判断过期（`decide/runner.py:91`），看不到源头有多旧，所以下游没有任何一层能发现这个问题。

旧 party_poller 也是这个写法（`with ThreadPoolExecutor` 等全部，`"ts": now`），所以这不是这次合并引入的，但"会不会按旧数据执行"正是这次接管实战要回答的问题。截止时间和真实读取时间要一起改：只把 `ts` 改成 `t0` 的话，慢的那轮会整条被判为过期，四个人的好数据也一起扔掉。

### 一轮 `unreadable` 就清空记忆和标记

`Guard.step` 里只要状态不是 alive，就在状态变化的那一轮执行 `memory.clear()`，紧接着 `publish_marks()` 把空标记写出去。`unreadable` 来自 `indicators.member`：`ok` 为 False 就是 unreadable，而 look 失败一次 `ok` 就是 False。`verify_observe.py` 依次给法师守护喂 alive、unreadable、alive 三轮：

```
alive      action={"do": "cast", ...}  memory=['in_fight', 'marks', 'sheeped']  marks seen by the others={'sheep': {'777': ...}}
unreadable action=null                 memory=['marks']                         marks seen by the others={}
alive      action={"do": "cast", ...}  memory=['in_fight', 'marks', 'sheeped']  marks seen by the others={'sheep': {'777': ...}}
```

第二轮其他守护读到的标记是空的；第三轮树已经忘了自己羊过，重新来一遍。真实的树也一样：`fight_clock` 靠 `memory["in_fight"]` 判断战斗开始，记忆清空后会再判一次开打、再规划一次后撤；`memory["follow"]` 没了，开打时的 `stop_follow` 不会发，服务器端跟随会把治疗带进近战、打断读条（decide/README.md 第 135 行写过这个原因）。docstring 的意图是"死亡或中断之后重新开始"，这对死亡合理，对一次读取失败不合理。旧 guardkit 的 `observe()` 只清跟随 id，羊的标记在共享文件里按到期时间自然失效。

### 施法 fallback 的失败分类：公共冷却和传输错误

`_cast` 拿到失败后调用 `classify()`，然后：

```python
own_cd = float(s.get("cooldown_ms") or 0) / 1000.0
if why == "cooldown" and own_cd == 0:     # 只有无自身冷却的技能才算公共冷却
    self.unavailable[name] = now + GCD_WAIT_S
    ...; break
if why == "cooldown":                      # 有自身冷却的技能：一律按真冷却锁
    self.unavailable[name] = now + min(COOLDOWN_MAX_S, max(COOLDOWN_MIN_S, own_cd / 2))
```

服务器对公共冷却和技能冷却回的是同一类 "not ready"（README 第 105 行和 `test_global_cooldown_stops_the_round` 都是这么假设的）。所以自带冷却的技能撞上公共冷却时，会被当成真冷却锁住，循环也不 break。用真实的战士技能书（`decide/tests/spellbooks.py`）复现：

```
tried: [('Taunt', 'cooldown'), ('Shield Bash', 'cooldown')]
unavailable for: {'Taunt': 5.0, 'Shield Bash': 6.0}
casts sent in one action: 2
```

执行器在施法成功时已经记录了自身冷却（`own_cd > GCD_SPELL_S` 时设置 `unavailable`），所以它其实知道"这个技能我最近没放过"。再加上上次成功施法的时间，就能把公共冷却和真冷却分开。

传输错误走的是另一条路：`_call` 把 ToolError 以外的异常都变成 `"ConnectionError: ..."`、`"TimeoutError: ..."` 这样的文本，`classify` 归为 other，于是标记 2 秒、继续试下一个：

```
ok: True tried: [('Heal', 'other', False), ('Renew', None, True)]
cast requests sent: 2  new sessions: 1  Heal marked unavailable for 2.0 s
```

超时不等于没执行。第一次 cast 可能已经在服务器上排队，第二次又放了一个；而且每次重连都可能再等满超时，这期间守护不看停止文件。

### 控制台：强制结束、设置写入和进程查询

用 vm 加载 `main.js`，把 `child_process` 和 `process.kill` 换成桩（`verify_main.js`），结果如下：

```
A guard:kill(undefined) -> taskkill [101,102,103,201,202]   # 201/202 是旧 teamfight 守护（--parent-pid 43080）
A guard:kill(0)         -> taskkill [101,102,103,201,202]
A guard:kill("abc")     -> taskkill [101,102,103,201,202]
B CIM query failed -> start(heal) spawned: ["collector --quiet","common --quiet","decide Owenheal"]
C poll:set ok=true; decide/config.json now: { "Owenheal": { "retreat_yd": 3 }, "Owenfrost": { "retreat_yd": 3 } }   # heal_pct 和 Owentank 段没了
C2 poll:set(retreat undefined) -> Owenfrost 的 12 被改成 Owenheal 的 3
D stop("constructor") -> stop files: collector.stop,common.stop
```

当前渲染进程的"强制结束全部"按钮调用的就是不带 pid 的 `kill()`。旧控制台的 `forceKill` 写法一样，但它的进程表里只有它自己的守护；新控制台的进程表里多了 legacy 一类，同一段代码的杀伤范围就扩大到了另一个控制台的实战进程。

### 已核对、没发现问题的部分

这些是任务里点名要查的项，列出来避免重复检查。

- 文件原子性：一个写进程（100 Hz）加五个读进程，各自独立，持续 15 秒（`contention.py`）。694 次写入 0 次失败，约 18,500 次读取 0 次读空，最慢一次读 27 毫秒。每个文件只有一个写者（快照归采集，guards 归 common，decisions / marks 归各自的守护，配置归控制台或人）。
- CHECK_S = 0.02 的轮询：一个空闲守护跑 10 秒，CPU 少于 0.02 秒（低于计时精度）。
- 一轮出错不退出：三个主循环都捕获了异常；MCP 掉线后下一轮重连（采集和执行器都是）。
- 执行器白名单：只有 cast / attack / stop_attack / move / follow / stop_follow，参数逐项重建，cast 只发技能书里的 id，未知动作在调用前就拒绝。dry-run 不发任何动作，只读 spellbook。
- MCP 凭据：只放在请求头里，`__repr__` 不显示，拒绝重定向，只接受 https，错误文本里不带请求头。
- 命令行匹配：把本机 34 个真实 python 进程（大多是 KiroCrew 的 `-m kiro_crew ...`）交给 `main.js` 的识别逻辑，只认出 6 个旧守护，没有误认。
- `writeCollectorConfig`：正则替换后用 JSON.parse 核对两个值，不对就整体重写，不会写出坏文件。
- 日志 tail：文件变小会从头读，名字缓存上限 5000。采集和共享信息的配置热重载有类型和范围校验，读到半个文件时保持旧值。

### 测试缺口

现有测试全部通过（collector 39、common 30、decide 166、`node test/check.js` 186）。没有测到的情况：一个成员慢或超时时记录怎么写、`ts` 代表什么；守护在 unreadable 一轮后记忆和标记是否保留；自带冷却的技能撞上公共冷却；fallback 中途遇到传输错误；dry-run 守护不写共享标记；marks 目录里有坏文件；守护退出时撤销跟随。`check.js` 没有覆盖 `forceKill` 的范围、进程查询失败、`writeRetreat` 读失败、模块名校验和并发启动。

</details>

## 总评与结论

文件交换、单写者布局、执行器白名单和凭据处理都经得起检查。但按"马上接管真实战斗"的标准，**现在还不能上实战**。

上实战前必须修：第 1 条（慢成员导致按旧数据执行）、第 2 条（一次读失败就清空记忆、撤掉控制标记）、第 3 条（公共冷却锁住 Taunt、Kick、HoJ 这类关键技能）。这三条在战斗里会反复出现，后果是打醒羊、中途乱退、该嘲讽时嘲讽不了。改动集中在 `collector/runner.py`、`decide/runner.py`、`decide/execute.py` 的几十行里。

强烈建议同时修：第 4、5 条（一个服务器卡顿就让全队断档或重复施法）；第 7 条（新旧控制台同时运行期间，"强制结束全部"会杀掉旧系统的实战守护，修好之前不要点这个按钮）；第 8 条（停止后角色还跟着走）。第 6 条只在混合演练时出现，修好之前不要让演练守护和真实守护同时跑。第 9 条要看旧脚本还用不用。低优先级的问题可以上线后再处理。

<details>
<summary>文件清单</summary>

审查范围内的文件和这次合并（对比 `wow-formal-control-backup-20261204-merge`）的变化：

- `collector/runner.py`：加了 ParentWatch / stopping()，look 同时读取玩家（用于队友视线和目标）；主循环、`ts` 语义、超时处理没变。
- `collector/__main__.py`：加 `--parent-pid`。
- `collector/record.py`：加队友视线和目标、脚下的地面 AOE、怪的朝向。
- `collector/mcp.py`、`config.py`、`snapshot.py`：未改。
- `common/runner.py`、`common/__main__.py`：加 `--parent-pid`；`pipeline.py`、`lead.py`、`trail.py`、`indicators.py`、`config.py` 未改。
- `decide/runner.py`：加共享标记的读写、技能文件报告、`--parent-pid`。
- `decide/execute.py`：加技能文件白名单（`allowed`）。
- `decide/__main__.py`：加载技能文件，加 `--parent-pid`。
- `decide/marks.py`、`skills.py`、`skills_sync.py`：新增。
- `decide/context.py`：加 skills / marks 访问；`settings.py`、`tree.py` 未改。
- `heal-guard-app/main.js`、`preload.js`：新控制台（进程管理、设置写入、日志 tail），对照旧版 `heal-guard-app-teamfight-112910/main.js`。

验证脚本（只用临时目录和桩，可以重跑）：`%TEMP%\infra_review\verify_py.py`、`verify_observe.py`、`contention.py`、`verify_main.js`。在项目根目录运行 `python <脚本>`，或在任意目录运行 `node verify_main.js`。

</details>
