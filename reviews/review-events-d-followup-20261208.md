# D 修复轮跟进：启动 / 停下后清旧行、读失败退避、失败施法撤回各树的记账

936f32d 处理了首轮审查（`reviews/review-events-d-20261208.md`）的三个中项和四个低项。守护启动后、以及门的每种停下结束后的第一轮，先读一次 events，读到的行一律不算；读失败后 30 秒起、连续失败加倍到 5 分钟不读，events 超时不再丢 MCP 会话；非弹回的失败在法师、骑士、治疗的 prepare 里撤回羊标记、眩晕标记、Forbearance 窗口和 Renew / 盾计时；被打断的读条保留公共冷却。读取次数仍是每个受理的瞬发 1 次、读条 ≥ 1.5 秒的 2 次，另加启动时 1 次、每次停下结束 1 次。`decide` 933 个测试通过，我在仓库外副本里另做的 4 个变异都被抓到。

Watch for：守护重启时，上一个进程还在读条的那次施法被新进程的第一个同名施法打断，这一行落在清旧行之后，仍被认成新施法的失败（低，确认，副本复现）；撤回计时之后，如果服务器对同一目标反复"受理后又失败"，治疗每轮重放同一个盾 / Renew，不再落到 Heal，没有上限（低，代码路径确认并复现，服务器会不会这样回还没证实）；骑士 Lay on Hands 的 `loh_t` 和治疗 Shadow Word: Pain 的 dot 标记不在撤回清单里（低，确认）。

**Verdict**: APPROVED

## High-level view

清旧行由两个状态驱动：`CastWatch` 以 `unclean="start"`、`drain_due=True` 起步，runner 在每次观察结束时调 `stop_ended()`。`gate.py:55-90` 的七种停下都会走到这里（死亡、灵魂、读不到、飞行、船上、旧脚本、没有位置）。这一轮在决策树之前读一次，停下之前那次施法不再等结果。读失败过、或者清旧行读满 30 行之后，下一次本来就要读的那次只清不认，不多调用。清旧行只能清掉已经到了的行。新进程不知道上一个进程放过什么，之后才到的同名失败行仍会配到新施法上（F1）。

读失败后先退避：第一次失败 30 秒不读，连续失败加倍到 300 秒，读成功一次就清零；退避期间到期的读位记一次 `skipped` 并作废。events 超时保留会话，其他传输错误照旧丢掉。超时之后，同一轮施法的回复不会和迟到的 events 回复串在一起。

撤回的链路是 `learn_common` 在 `cast_wait` 里记目标，`undo_failed_cast` 把这次施法交给树（`flags["cast_undo"]`），`failed_cast` 排除弹回，`undo_note` 把撤回的项并进 `cast_failed` 日志的 `cancelled`。羊标记和眩晕标记在认出失败的同一轮写进 data/marks。撤回之后树会马上重放，测试也这样写（"cast again at once"）。一次性的失败需要马上重放；同一个失败反复出现时，现在没有任何节流（F2）。

## 首轮审查各条

1. 启动 / 暂停后的旧行被认成新施法的失败（中）：已修。启动和七种停下结束后各清一次，首轮的复现（`StaleLines`）和 `unreadable` / `paused_legacy` 两种停下都有守护级测试，README 补了"守护运行时别人不要用这个角色施法"。残留一个低项，见 F1。
2. 读失败不退避，超时丢会话（中）：已修。退避、加倍、封顶、清零、跳过的读位都有测试；超时后同一轮的施法用原会话（执行器级和守护级各一个测试）。
3. 失败的 Polymorph 留下羊标记（中）：已修。新羊删标记和 `sheep_info`，续羊退回原来那只羊的真实结束时间（`learn` 记下 `before`），同一轮发布；弹回保留标记。
4. interrupted 也退回公共冷却（低）：已修。树（`undo_failed_cast`）和执行器（`cancel_cast(keep_gcd=True)`）都保留公共冷却，只撤读条等待、技能冷却标记和 `cast_at`。
5. Divine Protection 失败后 60 秒没有自保（低）：已修，弹回时窗口保留。
6. HoJ 失败后的眩晕标记（低）：已修（Supervisor 提前到这一轮），同时清 `stun_pos`。
7. 盗贼建点技能失败后多算连击点（低）：未修，Supervisor msg_5cce61623b71 定"连击点以后再说"。
8. 缺的测试（低）：已修。`test_castwatch` 从 34 个到 62 个，依赖"启动后第一次读即可匹配"的 8 个测试改成先清一次。

<details>
<summary>Issues (3)</summary>

1. **F1 重启时上一个进程的读条**（低，确认）：`decide/castwatch.py:113-122`、`258-262`。启动时在 `casts` 里放一个匹配任何技能名的占位施法（`t` 取构造时间，`bar_s` 取最长读条 3.5 秒），启动后约 4 秒内的同名失败行判 ambiguous；补"清旧行之后才到的同名行"测试。
2. **F2 失败后重放没有节流**（低，代码路径确认，触发未证实）：`decide/trees/healer.py:388-401`、`500-503`。同一技能对同一目标 10 秒内第二次非弹回失败时，不再撤计时，改成几秒后到期（治疗的盾 / Renew 至少要这样），让 C2 落到 Heal；日志带 `repeat`。
3. **F3 撤回清单外的同类记账**（低，确认）：`decide/trees/paladin.py:323-324`、`494`；`decide/trees/healer.py:385`。失败的 Lay on Hands 退回 `loh_t`，失败的 Shadow Word: Pain 撤 dot 标记；不在 Supervisor 的清单里，交 Supervisor 定。

</details>

<details><summary>Details</summary>

### 清旧行和"只清不认"

```
CastWatch.unclean:  start ──清旧行读成功(<30 行)──► None ──读失败──► read_error ─┐
                      ▲          │读满 30 行                                      │下一次到期的读
   stop_ended() ──► stop         └──────► full ──下一次到期的读──────────────────────┴─► 只清不认
drain_due=True（start / stop）：这一轮不管有没有施法都读；False（full / read_error）：只借施法本来就有的读位
```

`check()`（`castwatch.py:174-236`）按"有没有到期的读 → 是否在退避中 → 调 events"的顺序走。我推过的边界：清旧行失败后在退避结束时重试；退避期间的读位作废，每次施法仍至多 2 次读；清旧行占了施法的读位后，读条 ≥ 1.5 秒的中途读照常可以认；停下前还没读完条的自己的施法留在 `casts` 里，之后同名的行判 ambiguous。超出"施法后读 + 启动 / 停下各 1 次"的调用只有一种：失败的清旧行在每个退避窗口末尾重试一次。events 一直失败时（比如服务器没有这个工具），每个角色一天至多约 288 次，README 没写这一点。

### F1：重启时上一个进程还在读的条

**[低，确认，副本复现] 清旧行之后才到的、上一个进程的同名失败行** · `decide/castwatch.py:113-122`（`casts` 空着起步）、`258-262`（`_other_cast` 只认这次运行的施法）；`decide/runner.py:263`（清旧行在决策树之前，新进程的第一个施法在它之后）

场景：治疗守护在战斗中被重启（按提交说明里的日志统计，全队一天启动 20-85 次），上一个进程最后一轮放的 Heal（2.5 秒）还在读。新进程第一轮先清旧行，这时队列是空的；同一轮决策树放 Heal，服务器上它打断了上一个进程的读条（首轮实测："自己在读条时再发一个施法，会打断这个读条"），"cast failed: Heal (interrupted)" 在清旧行之后才到。下一轮第一次读，`casts` 里只有新 Heal，这一行就被认成它的失败。上一个进程的读条在读完时才失败（出射程、出视线），行同样落在清旧行之后。

副本复现（`decide/tests/test_healer.Sim`，治疗读条表）：1000 受理 Heal（读条到 1002.5），队列里放上一个进程那条被打断的行；1001 第一次读认成新 Heal 的失败，`cancelled: ["cast_bar"]`，没有 drained 行；1002 公共冷却一过又放 Heal，在服务器上打断自己正在读的那条。每次这样的重启丢一个读条，汇总的 `matched.interrupted` 多一条假的；法师的 Fireball / Frostbolt（3-3.5 秒）、骑士的 Holy Light 同理。停下（`stop_ended`）没有这个问题，因为同一进程的 `casts` 还在。

修法：`CastWatch.__init__` 在 `casts` 里放一个占位施法 `{"spell": None, "t": clock(), "bar_s": 3.5}`，`_other_cast` 把 `spell is None` 当作任何技能名；它按现有的 `_trim` 规则在约 4 秒后自然去掉。旧进程退出后新进程才构造，构造时间不早于旧进程的最后一次施法，所以能盖住那次读条。代价是启动后约 4 秒内第一个施法的失败用不上，等待照旧（和 D 之前一样）。另一种做法是从 `data/decisions/<name>.json` 里上一个进程最后的动作记录（`action`、`result`、`ts`）补进 `casts`，更准但代码多。测试：`StaleLines` 加一条"清旧行时队列为空，第一个 Heal 受理后才出现 Heal (interrupted)"，期望读条照旧（C0_casting）。

### 超时之后的会话：不会串回复

`collector/mcp.py:90-121` 每次调用是一次独立的 urllib 请求（带 `Connection: close`，不复用连接），超时那次请求的套接字随异常关闭，迟到的回复无处可去。`_rpc` 每次调用前 `_id += 1`，id 不符的回复直接报错（`mcp.py:112-115`），SSE 回复也只取 id 相同的那条（`mcp.py:106`），所以同一轮施法拿到的一定是自己的回复。服务器那边，迟到的 events 调用可能照样执行、拿走队列里的行，这由 `unclean="read_error"` 和退避处理；如果服务器按会话串行处理请求，同一轮的施法会排在它后面多等，超过 2.5 秒就按传输失败处理（`gcd_kept`，丢会话），和以前一样。`_timed_out`（`execute.py:191-194`）只认 `TimeoutError` 和包着它的 `URLError`（Python 3.12 里 `socket.timeout` 和 ssl 读超时都是 `TimeoutError`）。其他传输错误（连接重置、HTTP 404 会话过期、回复不可用）照旧丢会话：会话过期时只能丢，有了退避，每个窗口最多一次重新握手。如果 Supervisor 的"读失败不丢施法会话"指的是所有失败，这里与字面不同，我建议保留现在的做法。

### 撤回：法师、骑士、治疗，以及发布到 data/marks

发布路径：法师 `sheep_failed`（`mage.py:655-675`）在 prepare 里排在 `sheep_update` 之前（`753`、`765`），后者的 `publish_sheep`（`743`）更新 `marks["sheep"]`；骑士直接删 `memory["marks"]["stun"]` 里的项；两者都由 runner 在决策后 `publish_marks`（`runner.py:284`，和上次写入的副本比较，变了才写），测试读的是 marks 文件本身。实现者因为两个等价变异删掉了 `sheep_failed` / `hot_failed` 里的时间比较，理由是"失败的施法总是同一个 prepare 刚学到的"。Polymorph 读条 1.5 秒，在半秒一轮时可能由中途读认出，这时不在同一个 prepare 里，但删掉比较仍然安全：读条期间法师被 C0 挡住不会再选羊，新受理的施法会替换 `pending`，羊在此期间被打醒时 `drop_sheep` 会删掉 `sheep_info`，`sheep_failed` 直接返回。

### F2：失败 → 重放没有节流

**[低，代码路径确认并复现；服务器会不会这样回未证实] 同一个失败反复出现时，治疗每轮重放盾 / Renew** · `decide/trees/healer.py:388-401`（`hot_failed`）、`458-503`（C2：盾在前，Heal 只是被拒时的后备）、`170-175`（`weakened`）；`decide/trees/paladin.py:282-298`；`decide/trees/mage.py:655-675`

非弹回的失败撤回等待、执行器的技能冷却标记（盾的 4 秒）和这次撤回的计时之后，同一条规则下一轮选中同一个人、同一个技能。服务器若每次都先回 "OK queued"、再在 events 里报失败，循环就每轮一次：一个被受理的施法加一次 events 读。副本里每次施法后都给一条失败行：坦克 15% 血、盾 "out of range"，15 轮放了 15 次盾、15 次读，一次 Heal 也没放；ef43e2e 上同一场景放 1 次盾，之后每 3 轮一个 Heal。坦克 85% 血、Renew "line of sight"，15 轮 15 次 Renew，ef43e2e 上 1 次。弹回不受影响（15 轮 1 次）。

能打断循环的只有服务器的前置检查：射程和视线一般在受理前就被拒（`execute.py:55`、`160-175`），拒绝走原来的路径（试下一个技能、`los` 计数、看不到就跟随）。所以要成环，需要一个前置检查放过、施法时又失败的原因，并且它持续存在；Southshore 实测只见过弹回和被打断。盾对已有虚弱灵魂的人失败时，`weakened()` 还会看他最近一次 status 的光环，只有 status 里看不到这个 debuff 才会成环。骑士 HoJ、法师 Polymorph 是同样的结构，但它们不会让治疗停止加血。

修法：`shared.failed_cast` 记下最近一次非弹回失败的（技能，目标，时间），同一技能对同一目标 10 秒内第二次失败时，给返回值加 `repeat`。治疗在 `repeat` 时不删计时，改成约 4 秒后到期（`m[key][tid] = c.now - (EVERY_S - 4)`），这一轮 C2 落到 Heal；日志的 `cast_failed` 行带上 `repeat`，上线后能从日志看出它有没有发生。法师、骑士可以照做，不是必须。测试：连续三轮同一条盾失败行，第二次失败后这一轮放 Heal。

### F3：撤回清单外的同类记账

**[低，确认；交 Supervisor 定] Lay on Hands 的 `loh_t`、Shadow Word: Pain 的 dot 标记** · `decide/trees/paladin.py:323-324`、`436-444`、`482-506`；`decide/trees/healer.py:385`、`751`；`decide/trees/mage.py:276`

Lay on Hands 受理就写 `loh_t = t`。失败后 D 撤了执行器的冷却标记，`top(c, LOH)` 仍然给出这个技能，但 `loh_cooling()` 在法术书冷却（约 1 小时）里一直为真，`r_heal_healer` 按"Lay on Hands 在冷却"处理：Owenheal 低于 50% 就给他读 Holy Light / Flash of Light，而用户规则是 Lay on Hands 可用时留给最后 15%。这个读条可能正好卡在需要 Lay on Hands 的时候。治疗的 Shadow Word: Pain 受理就发布 18 秒的 dot 标记，失败后标记留着：法师 18 秒内不羊这只怪（`mage.py:276`），治疗自己也不再给它上（`healer.py:751`）。两处都是 D 之前就有的旧问题，触发概率都小（瞬发，前置检查已过）。修法：骑士 `learn` 记下施法前的 `loh_t`，`cast_failed_marks` 在它仍等于这次的 `t` 时退回；治疗在 `hot_failed` 旁边撤 `marks.dot[tid]`，各加一个 `undo_note` 和控制台标签。这两项不在 msg_5cce61623b71 / msg_47c5b9dc2542 的清单里，由 Supervisor 定。

### 测试和验证

`$env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s decide/tests -t .`：933 个，OK。`node heal-guard-app/test/check.js` 在工作树里 372 通过、3 失败，失败的 3 项是"真实日志行 0 条"（工作树没有 logs，和首轮相同）；在仓库外副本里放进 `wow-formal-control/logs` 现在的日志（00:00 UTC 轮转后只有 240 行），873 通过、0 失败。

仓库外副本补的 4 个变异全部被抓到：新羊失败时不把 `accepted` 置 False（1 个失败）；`_timed_out` 对所有错误返回 True（2 个）；`failed_cast` 不排除弹回（5 个）；有施法在等时清旧行不占它的读位（6 个）。没有测到：F1（清旧行之后才到的同名行）、F2（同一个失败连续出现）。复现脚本在 `%TEMP%\2\evd-fu`（`repro_fu.py`、`mut.py`），不在仓库里。

</details>

<details><summary>文件</summary>

- `decide/castwatch.py`：`unclean` / `drain_due` 和 `stop_ended`（清旧行）、`_drained` / `_trim`、退避（`READ_BACKOFF_S` / `READ_BACKOFF_MAX_S`、`fails`、`backoff_until`）、interrupted 传 `keep_gcd`、汇总的 drains / skipped。
- `decide/execute.py`：`_timed_out`、`_call(keep_on_timeout)`、`read_events` 超时保留会话、`cancel_cast(keep_gcd)`。
- `decide/runner.py`：观察结束时调 `stop_ended`。
- `decide/trees/shared.py`：`cast_wait` 记目标、`undo_failed_cast` 对 interrupted 保留公共冷却并写 `flags["cast_undo"]`、`failed_cast`、`undo_note`。
- `decide/trees/mage.py`：`sheep_back`（从 learn 里提出来）、`sheep_failed`、learn 记 `before`。
- `decide/trees/paladin.py`：`cast_failed_marks`（HoJ 眩晕标记、Divine Protection 的 Forbearance 窗口）。
- `decide/trees/healer.py`：`hot_failed`（Renew / 盾计时）。
- `decide/README.md`：先清旧行、退避、超时保留会话、interrupted、各树的撤回。
- `decide/tests/test_castwatch.py`（34 → 62）、`decide/tests/test_decide.py`（`FakeGame.stall`）。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：drained 行、退避文字、汇总、撤回标签。

完整 diff：`git diff ef43e2e 936f32d`。

</details>

Verdict: APPROVED
