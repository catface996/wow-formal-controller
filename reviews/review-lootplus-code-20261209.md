# loot+ 代码审查：`lootplus/` 包（纯函数、runner、HTTP、配置）

审查对象是 `git diff 2ffe527 7ef54e5 -- lootplus .gitignore`（分支 `lootplus-run`）。新包 `lootplus/` 按设计正文（`docs/design-loot-plus-20261209.md`）实现：`plan` / `bags` / `gear` / `items` / `config` 是纯函数，`runner.Looter` 在 longmove 服务进程里每个 tick 读记录和本地文件，按 A / B 类停止、按 Y1–Y4 让位，只用 `Live.call_once` 发调用；`http.py` 只改 Looter 的状态，不调游戏。铁律上限在配置、master 分配和清理三层写死，生产路径上走不到 destroy_item。A 类零调用、让位零调用、退避推迟、1.5 秒预算和两组紧接着发的调用都按正文做了。在 `%TEMP%` 的副本里，246 条测试全过，两套变异 141 + 68 条全部被杀。

Watch for：FFA 剩余物品的 bags_full 分支只查 reason 为 bags_full 的物品，同一份回复里 reason 为 unique 的蓝色拾取绑定（或缓存里没有的物品）不查，同一个 tick 派去的"空格够的人"会把它捡走（中，confirmed，探针复现）。主力有一份记录读不到时，每个正在走的拾取人都按"换了地图"丢掉任务，尸体以"没有能拾取的人"关闭，15 分钟内不再捡（中，confirmed，探针复现）。"看到过 can"的基线和 loot+ 的拾取时刻按怪的 id 永久保存，而怪重生后 id 不变（`logs/longmove.jsonl` 里同一个 id 隔 6 分钟捡到两次钱）；loot+ 捡过一次的刷新点，之后 Y4 再也不会成立（中，confirmed，探针复现）。

**Verdict**: NEEDS_CHANGES

## High-level view

铁律上限守在三层。`config.effective` 把 `parts.clear` 和标了 irreversible 的分配压到 dryrun，配置里没有能改它的键。`gear.capped_item` 把蓝色及以上拾取绑定和品质 / 绑定读不到的物品标成 irreversible；`_gear_step` 在看级别之前就把这类物品送去 manual，所以 loot_assign 失败换人、转给 Owentank、for_sale 兜底都绕不过去。destroy_item 只有一个调用点，必须先有 `run["clear"]`，而它只在清理级别为 live 时才建，铁律上限下永远建不出来。HTTP 接口只收 by / why / wait_s / s。漏洞在 FFA 剩余物品的一条旁路上：`_bags_full` 只检查放不下的物品，没检查回复里的全部剩余物品。

运行中的一轮每个 tick 先查 A 类再查 B 类；Y2–Y4 在看出来的同一个 tick、发任何调用之前结束这一轮；B 类收尾前再查一遍 A 类，只停 loot+ 派去走、还没到的非主力。问题出在两处输入处理：拿拾取人的地图去和读不到的主力比，一次读失败就散掉整轮；按 id 记的状态跨过了怪的重生，Y4 基线失效。

tick 不阻塞：所有普通调用都先查预算和 `pace_wait`，`Deferred` / held / over 留到下一个 tick，回答丢了不重发；陪走的一对 move_to 和清理的"核对 + destroy"在组里只查一次预算，退避开始就结束清理。

尸体来源、陪走同步、corpse_request 的写入都照正文实现。剩下三处低项：换第一拾取人时，这份记录里看不到尸体就直接关闭；"不在旁边"只再试一次 loot，不再走一次；视野缓存后备不看条目的年龄。

5.5 的装备规则都实现了，只有平局门槛没有取 2 位小数：正好落在边界上的情况，约 13 % 会被浮点误差排出平局组。

配置读不了时用的是默认值（mode off），不是上次的好值，还会顺带清掉 auto_off。`GET /api/loot` 不拿锁读状态。日志统一用 `loot` 作判别键，和 7.1 比只缺三个字段。变异表可信，但补跑的 7 条变异全部存活，缺"每人每 tick 一个动作"、换地图、bags_full 派人、loot_assign 失败换人这几条测试。

<details>
<summary>Issues (14)</summary>

1. **FFA 剩余的 unique 蓝色拾取绑定漏查**（中，confirmed）：`lootplus/runner.py:1434`、`1463-1497`。`_bags_full` 只拿 reason 为 bags_full 的物品查 `capped_left`，"空格够的人"分支同一个 tick 就派人去 loot。改法：先对这份回复的全部 remaining（第一拾取人就是 `cs["remaining"]`）做 `capped_left`，有就关闭尸体、写 manual；缓存里没有的物品先等 item_info（照 `after_looters` 的 pending）；补测试和变异。
2. **主力一份记录读不到，全队按"换了地图"散掉**（中，confirmed）：`lootplus/runner.py:994-995`、`899-907`。改法：只有两边的地图都读得到、又不相同时才算换地图；主力读不到的时间不到 3 秒就等，超过 3 秒按 A 类结束这一轮；之后的人也按 3 秒规则处理，不要一份读不到就丢。
3. **按怪的 id 永久记的 Y4 基线和拾取时刻**（中，confirmed）：`lootplus/runner.py:482`、`1390`、`plan.py:315`。改法：记录的活怪 `mobs` 里出现同一个 id，或者这具尸体消失后，就忘掉 `can_seen` / `loot_t` 里这个 id 的条目，同时给这几张表设上限。`done_ids` 的 15 分钟也受同一根因影响，见第 3 节，请 Supervisor 定。
4. **配置读不了时用默认值并清掉 auto_off**（低，confirmed）：`lootplus/config.py:149-160`、`runner.py:246-259`。改法：load 失败时保留 `self.cfg` 和 `mode_seen`，只写一行 config 问题；读不了不算 mode 改变。
5. **10 % 平局门槛的浮点边界**（低，confirmed）：`lootplus/gear.py:242`。改法：门槛也取 2 位小数（`round(g0 - abs(g0) * tie_pct / 100, 2)`），或者全部换成整数分比较。
6. **bags_full 里缓存没有的物品不等 item_info 就关闭尸体**（低，confirmed）：`lootplus/runner.py:1467-1476`。改法：和 `after_looters` 一样，先把 id 放进 info_q、这具尸体先不派人，item_info 失败再关闭。
7. **换第一拾取人时，这份记录里没有这具尸体就关闭**（低，confirmed）：`lootplus/runner.py:1074-1089`。改法：尸体不在这份记录里时保持打开，把"选第一拾取人"留到下一份有 corpse_view 的记录，`corpse_s` / `run_max_s` 兜底。
8. **"不在旁边"只重试 loot，不再走一次**（低，confirmed）：`lootplus/runner.py:1392-1396` 和 `1013`。改法：第一次被拒后先补发一条到尸体的 move_to，再 loot。
9. **loot_assign 传的是 slot，回复也不核对**（低，confirmed）：`lootplus/runner.py:1598-1605`。改法：传物品 id，或者核对回复的 `item` / `to` 和计划一致，不一致就写 error 和 manual。
10. **`GET /api/loot` 不拿锁**（低，likely）：`lootplus/http.py:44-48`。改法：`with lock: return 200, looter.state()`。
11. **视野缓存后备不按年龄过滤**（低，likely）：`lootplus/runner.py:782-799`。改法：只用 `age_s` 在几秒以内的条目（例如 ≤ 10 秒）。
12. **日志字段缺口**（低，confirmed）：`lootplus/runner.py:824-833`、`1676`、`409`。改法：start 行加推断的拾取方式，summary 的 `escort_hit` 加最长延迟，auto_off 行加结束的轮号和停了谁。
13. **发 destroy_item 前不再查清理级别**（低，confirmed，纵深防御）：`lootplus/runner.py:1111-1114`、`1221`。改法：destroy_item 之前再调一次 `config.effective(self.cfg, "clear")`，不是 live 就结束这次清理。
14. **测试缺口**（低，confirmed）：补跑的 7 条变异全部存活，见"测试和变异"一节。改法：补"每人每 tick 一个动作""换地图停他的队列""bags_full 派空格够的人""loot_assign 失败换下一个人"几条测试，并加进 `mutations_run.py`。

</details>

<details>
<summary>Details</summary>

## 1. 铁律上限漏在 bags_full 派出的"空格够的人"

`_loot` 把第一拾取人回复里的全部 remaining 存进 `cs["remaining"]`，但传给 `_bags_full` 的只有 reason 为 bags_full 的那些：

```python
# runner.py:1434, 1465-1467, 1488-1497
full = [x for x in r["remaining"] if x.get("reason") == "bags_full"]
...
ids = [x["id"] for x in full if x.get("id") is not None]
capped = plan.capped_left(ids, self.items)          # 只看放不下的
...
room = [k for k in MEMBERS if k != n and ...]       # 其余是禁止名单类别：派空格够的人去捡
```

loot 的工具说明写明 remaining 的 reason 只有 `bags_full` 和 `unique`（"you already carry the one allowed"）。触发场景：Owentank 包快满，又已经带着一件 unique 的蓝色拾取绑定。尸体上有 Linen Cloth 和同一件蓝色物品，回复里 Linen Cloth 是 bags_full，蓝色物品是 unique。`_bags_full` 认为没有受限物品，就把 Linen Cloth 派给空格最多的 Owenheal。Owenheal 的 `_member_step` 排在 Owentank 后面，同一个 tick 就 pop 这条任务；他离尸体 4 码以内时，这个 tick 直接 loot，把蓝色物品绑到自己身上。`after_looters` 的关闭检查看的是全部 remaining，但它要等 `ts > first_t` 的下一份记录才跑，那时已经晚了。他不在 4 码以内时，下一份记录的关闭检查会删掉这条任务，前提是那份记录里有"之后的人"带着 corpse_view 看到这具尸体，否则他会一直走到尸体旁边 loot。缓存里没有的物品（按正文要当蓝色拾取绑定算）以 unique 留在尸体上时，也走同一条路。

探针（`%TEMP%` 副本，`tests/world.py`）：remaining 是 `[Linen Cloth bags_full, Emberstone Staff 5201 unique]`，调用顺序是 `[('Owentank', 'loot'), ('Owenheal', 'loot')]`，manual 行在 Owenheal loot 之后才写出来。现有的测试 `test_bags_full_with_a_capped_item_closes_the_corpse` 只覆盖了受限物品本身 bags_full 的情况。

同一个函数里还有一个方向相反的低项：缓存里没有的 bags_full 物品会被 `capped_left` 立刻当成受限，尸体马上关闭，manual 行写"蓝色拾取绑定"，不像 `after_looters` 那样先等 item_info，这具尸体上别人的任务份额就白白放弃了（第 6 条）。

还有两处纵深防御。`_clear_step` 在 `runner.py:1221` 发 destroy_item 之前不再查清理级别，现在全靠 `_room`（`runner.py:1111-1114`）只在 live 时建 `run["clear"]`；以后去掉上限、清理到一半时有人把 `parts.clear` 改低，进行中的清理还会接着删（第 13 条）。master 分配的 loot_assign 传的是 `master_loot` 的 slot（`runner.py:1598`），回复的 `{item, to}` 也不核对；slot 一旦和计划的物品对不上，交出去的可能是受限物品，而且发现不了（第 9 条）。

## 2. 主力读不到一份记录：全队按"换了地图"散掉

`_member_step` 在 `runner.py:994` 拿拾取人的地图和主力的地图比较：

```python
if m.get("map") is not None and m.get("map") != ((members.get(run["main"]) or {}).get("map")):
    return self._drop_member(n, "换了地图")
```

采集器读某个队员失败时，这份记录里他的 `map` / `pos` / `life` 都是 None（`collector/record.py:424-447`）。主力只要有一份读失败，每个正在走或排着队的拾取人都满足 `0 != None`，被当成"换了地图"，丢掉当前和排队的任务。`_refirst` 再选第一拾取人时，陪走要求主力可读，选不出人，尸体就以"没有能拾取的人"关闭，记进 `done_ids`，15 分钟内不再捡。探针：陪走 Owenheal 的第 2 秒让 Owentank 读不到一份，结果是 `没拾取：Bluegill Forager（Owenheal：换了地图）、Bluegill Forager（没有能拾取的人）`。设计 3.3 的规则是读不到 3 秒才停他的队列，整轮读不到才停这一轮。12.5 第 6 条写明，真超时时这个人整轮算超时（记录里 `ok: false`），而一轮拾取要跨 10–20 份记录。

之后的人也有同样的问题：`_corpses_seen`（`runner.py:899-907`）里，`member_reason` 只要返回"读不到"，就立刻把他从 `cs["after"]` 里去掉，他那份任务物品就放弃了。Supervisor 批准的偏离是连续 3 份看不到 / 死 / 太远才不等，不包括一份读不到就放弃。

## 3. 按怪的 id 记的状态跨过了重生

尸体的 id 就是怪的 id（`collector/sightings.py:6`："a corpse keeps the id of the living mob"），怪重生后 id 不变。`logs/longmove.jsonl`（只读）里，Cursed Sailor `17379390981433992889` 在 02:36:13 和 02:41:56 各被 Owenblade 捡到一次钱（92 铜、121 铜），是两具不同的尸体。

`can_seen` 用 `setdefault` 只记第一次看到 can 的时刻（`runner.py:482`），`loot_t` 记 loot+ 最后一次让人 loot 的时刻（`runner.py:1390`），两张表都从不清理。`hand_looted` 要求 `our_loot_t < seen_can_t`（`plan.py:315`）。所以 loot+ 捡过一次的刷新点，之后每一具新尸体都满足 `loot_t`（上一具的）≥ `can_seen`（第一具的），Y4 再也不成立：舵手手动捡了，loot+ 不让位、不停这一轮、也不进 120 秒的 hand_yield。探针：新的 Looter 上 Y4 触发，这一轮以 `yield` 结束；同一个 id 16 分钟前被 loot+ 捡过一次后，同样的手动拾取没有 Y4 行，这一轮还在跑。反复打同一批刷新点做任务正是 loot+ 的主要用途。这两张表加上 `info_failed`、`drops` 在服务进程里只增不减，也是一个小的内存问题。

同一根因也落在 `done_ids` 上：它按 id 记 15 分钟（`runner.py:585-586`），刷新时间短于 15 分钟的怪，重生后的新尸体会被当成"已捡过"跳过。正文 3.2 写的就是"尸体 id 记 15 分钟"，所以这部分算设计层面的观察，不计入结论，请 Supervisor 定。代码上可以用同一个改法：记录的活怪 `mobs` 里出现某个 id，就把它从 `done_ids` / `can_seen` / `loot_t` 里删掉。

## 4. 换第一拾取人、"不在旁边"和视野缓存

`_refirst`（`runner.py:1066-1089`）重新读一次记录，在 `corpses` 里找这具尸体，找不到就 `_close(cs, "没有能拾取的人")`。可是尸体只出现在 corpse_view 为 true 的 look 里：交替轮、窗口刚关、附近的人这一轮读不到时，它就不在记录里。正文 3.6 说"这一轮没看不等于没有了"，这里把"没看到"当成了"没人能捡"，尸体进 15 分钟的已完成集合（第 7 条）。

loot 回"不在旁边"时，`_loot` 把 `order` / `sent` 清掉（`runner.py:1392-1396`）。下一个 tick 如果记录里他仍在 4 码以内，`_member_step` 走 `runner.py:1013` 直接再 loot，不发 move_to；再失败就放弃。正文 7.4 的写法是"再走一次（最多一次）"（第 8 条）。

视野缓存后备（`runner.py:782-799`）把 `/api/sightings?category=corpse` 的条目直接当成尸体，不看 `age_s`。缓存保留 10 分钟，里面有已经被捡过或已经消失的尸体，只是最后一个看见的人当时还看到 can。loot+ 会派人走过去，loot 回"没有这具尸体"。这条路只在旧采集器或 `loot_window_s` 为 0 时用（第 11 条）。

## 5. 装备平局的浮点边界

`gear.pick`（`gear.py:242`）对提升取了 2 位小数，门槛 `g0 - abs(g0) * tie_pct / 100.0` 却按浮点算。正文 5.5 第 3 条要求"10 % 以内"按取过的数比，边界算在内。我枚举了 ±200 以内门槛本身只有 2 位小数的所有 g0，共 4000 个，其中 541 个在边界上被排出平局组。例如第一名 5.9、另一人 5.31：门槛算出来是 5.3100000000000005，不算平局；第一名 3.3、另一人 2.97：门槛是 2.9699999999999998，算平局。影响只在边界上的收方（第 5 条）。

## 6. 配置、HTTP 和日志

`config.load` 遇到 OSError / ValueError 时返回 `parse({})` 的默认值（`config.py:156-160`），也就是 mode off。正文 3.5 要求"读不了用上次的好值"。`_reload` 把这次读取当成 mode 改变（`runner.py:252`），于是清掉 auto_off；下一次读到好文件，mode 变回 live，loot+ 又开起来了。探针：连续 3 次出错进入 auto_off，写一个只写了一半的 config.json，再写回只改了 `auto` 的完整文件，结果是 `mode live auto_off False loot level live`。Supervisor 编辑文件时打错一次 JSON 再改回来，就会解开"只有 mode 改变或重启才恢复"这道闩；读到坏文件的那一下还会按 B 类停掉正在跑的一轮（第 4 条）。

`lootplus/http.py:44-48` 的 `get` 收了 `lock` 参数却没用。`state()` 在 HTTP 线程里执行 `dict(self.day_calls)`、`sorted(run["cur"])`，tick 线程同时改这些字典时，可能抛 "dictionary changed size during iteration"，接口回 500；`held()` 还会在 HTTP 线程里把过期的 `hold_` 写成 None（第 10 条）。

日志行都以 `loot` 作判别键，`started` / `stopped` / `exit` / `interrupted` / `round_error` / `summary` 都没有用作字段名，有测试覆盖。和 7.1 比还缺三个字段：start 行没有"推断的拾取方式"；summary 的 `escort_hit` 只有次数 `{"n"}`，没有最长延迟（延迟写在 escort 行和 stats 行里）；auto_off 行没有结束的轮号和停了谁（写在它前面的 stop 行里）。尸体来源的键叫 `corpses_from`，因为 `corpses` 已经用来放尸体表，正文里两者共用一个键（第 12 条）。

</details>

<details>
<summary>逐条核对：铁律、停止 / 让位、tick、复审 15 条、12.4、批准的偏离</summary>

铁律上限的三层：`config.effective`（`config.py:167`）把 `IRREVERSIBLE_PARTS`（clear）和 irreversible 的分配压到 `IRREVERSIBLE_CAP`，`parse` 不认识的键只报问题；`gear.capped_item`（`gear.py:289`）在品质或绑定读不到时也返回 True；`_gear_step` 在 `runner.py:1584` 先判断 `r["irreversible"] or r["to"] is None`，成立就写 manual 并出队，然后才看 `assign_level`，`to_tank` 的改写（`runner.py:1580`）也只对非受限物品生效。`mode: off` 时只做 stat 文件和启动时那一行 config 日志，测试断言 `live.reads == 0`；dryrun 的一轮在 `_plan` 里就结束，没有调用。

A 类停止：`_tick` 在运行中的一轮里先跑 `_a_reason`（`runner.py:618`），其中包括战斗 / 被打 / 怪以队员为目标、大撤退、travel 不是 idle / travelling、Y4、Y2 / Y3、整轮读不到、记录或模块 2 不新鲜、主力换人，都以 `halt=False` 结束。hold 在 `hold()` 里直接按 A 类结束；walker 的 `stop("longmove …")` 都按 A 类结束。B 类停止（超时、开关改低、mode off、退出）走 `_end(halt=True)`（`runner.py:1641-1661`）：先重读 view / record，`_a_now` 成立就不发调用；然后只停发过目标点、还没到、不是主力的人，走 `call_now`。让位期间零调用，包括 item_info：`_infos` 只在运行中的 tick 里调用，而让位会先结束这一轮。

tick 不阻塞：除了 `_halt`，所有调用都经过 `_call`（`runner.py:348`）：先查预算，再查 `pace_wait`，再 `call_once`。陪走的一对在 `_pair`（`runner.py:1334`）里一起看 pace、只查一次预算，主力那条不成功就不发另一条，另一条没发出去就下一个 tick 单独补。清理的核对 inventory 查预算，destroy 用 `budget=False` 紧接着发；destroy 被 deferred / held 时以 backoff 结束；记录进入退避就结束清理。

复审 review-lootplus-design-followup-20261209 的 4 条中：

1. `Live.call` 的重发在退避中睡：已做到。runner 只用 `call_once`，`call_now` 只用于 B 类停人；回答丢了不重发，`_move` 记下 `sent`，等 `resend_s` 后按新记录判断。有测试 `test_a_lost_move_to_is_not_sent_again_in_the_tick` 和 `test_a_tick_never_waits_and_a_held_call_is_judged_again`。
2. 分步陪走触发 Y2 (b)：已做到。`plan.deviation` 按这一条 move_to 的目标点判断，每发一条新的就换一个新的 order；"停在目标外"要等预计到达时间过了、离点 > `reach_yd`。有"30 码三步不触发 Y2"的测试。
3. "看到过 can"的基线：做到了一半。第一拾取人只从 can 里选；Y4 要求看到过 can、之后 loot+ 没让人 loot、他自己的 corpse_view 记录里没有 can 或 looted。但基线按怪的 id 永久记，跨过了重生（本审查第 3 条）。
4. 蓝色拾取绑定经"之后的人"漏过 11.4：做到了一半。`after_looters` 看全部 remaining，等 item_info、关闭尸体，写带建议收方和放弃份额的 manual；`_bags_full` 的 bags_full 物品也会关闭尸体。漏在 `_bags_full` 派"空格够的人"那一支（本审查第 1 条）。

11 条低：第 5 条（陪走同步：同一个分步点、一起发、两人都到点才走下一步、3 秒只补没到的人、离主力 > 10 码先等）已做到；第 6 条（escort 行，stats 的步数 / 补发 / 偏离）已做到；第 7、8 条只涉及文档；第 9 条（方式 2 只看 3.2 第 1、2、6、7 条，拒绝原因 main / fighting / retreat / travel / backoff / yielding，walker 暂停 / 停止 / 开始按 A 类）lootplus 一侧已做到，walker 一侧由另一位审查员看；第 10 条（`gone_count` 只在附近有 corpse_view 为 true 的人时计数）已做到；第 11 条（purpose 要有证据才算 quest，"回 bags_full 的那个人"，便宜档先按单价、再按整叠总价、再按 id）已做到；第 12 条（三人以上平局组、2 位小数、后缀对照的人不是候选人时用 `lower_slot`）已做到，只剩门槛的浮点边界（本审查第 5 条）；第 13 条（后缀按名字不同判断，等实地验证）已做到；第 14 条（退出顺序：`after_stop` 在 `stop_or_abort` 之后、flush 之前调 `looter.stop("exit", halt=True)`）接口已对上；第 15 条（Y3 读 `logs/decide_<m>.jsonl`：启动时从文件尾读，只读完整行，文件变短就从头读）已做到。

12.4 的纯函数改动都已做到：for_sale 覆盖所有没人能用的装备；`pick` 取 2 位小数，去掉了 1e-9；装备绑定和不绑定统一用 `tie_pct`，`min_gain` 只决定标签；后缀不按名字猜属性；`first_looter` 只从 can 里选；`after_looters` 有建议收方、放弃份额、等 item_info 和 purpose 的证据；`PURPOSES` 用 `other`；`_key` 是 `(单价, 单价 × 数量, id, 容器, 格子)`；config 的键名和新键都齐了；`step_point` / `at_point` / `deviation` / `gone_count` 都有测试和变异。

清理：N1–N12 按 id 和物品缓存的字段先查（`bags.keep_rule`，`bags.py:197`），名字只写日志，N1 还额外看背包里那一格自己的品质；destroy 永远带 from / slot（`destroy_args` 缺了就抛错）；每一叠删之前，都在同一个 tick 用刚读的背包和刚读的任务日志复查（`recheck`，`bags.py:450`），回复的 item 也核对。A3 表的 27 个 id 和 bag_sizes 表和正文一致。

Supervisor 批准的 6 处偏离和便宜档按单价排序，都按批准的写法实现，没有当问题报：Y3 (a) 加"主力这 3 秒没走动"（`main_still`）；Y2 (a) 加"主力两份记录之间走了 ≥ 1 码"（`MAIN_MOVED_YD`）；tick 出错按 B 类结束；之后的人连续 3 份看不到 / 死 / 太远就不等；dryrun 每场战斗后都算计划；set_loot_method / roll_answer 不实现，只写 method 警告行。

</details>

<details>
<summary>测试和变异</summary>

在 `%TEMP%` 下的副本（`git archive 7ef54e5`）里，环境变量设 `PYTHONIOENCODING=utf-8`、`PYTHONDONTWRITEBYTECODE=1`：`python -m unittest discover -s lootplus/tests -t .` 跑了 246 条，全部 OK；`longmove.tests.test_lootplus_host`、`lootplus.tests.test_http`、`longmove.tests.test_http.Backoff` 跑了 33 条，全部 OK。`lootplus/tests/mutations.py` 的 141 条变异全部被杀；`lootplus/tests/mutations_run.py` 的 68 条变异（runner、walker 宿主、`Live.call_once` 和锁外等待）全部被杀，用时约 15 分钟。

两套变异表都可信：子进程的环境是 `dict(os.environ, PYTHONDONTWRITEBYTECODE="1", ...)`，每次运行前删掉 `__pycache__`；每条要替换的文本必须正好出现一次，否则按存活算；在 finally 里按原字节写回；只在 `git archive HEAD` 解出来的临时副本上改。`mutations.py` 的子进程没有超时，`mutations_run.py` 有 600 秒超时。

两张表覆盖不到的规则，我在同一个副本里补跑了 7 条单行变异，测试全部通过，也就是全部存活：

- `_member_step` 去掉 `if n in self.acted: return`（每人每 tick 最多一个动作，2.2）
- 换地图检查改成 `if False:`（3.3 A 类：被移动的人换了地图就停他的队列）
- `_bags_full` 的"派空格够的人"分支改成 `if False:`（5.3 bags_full 第 3 条）
- `_gear_step` 不再把失败过的收方标成 not eligible（5.5 第 8 条：换下一个人一次）
- 陪走补发时去掉 `_budget_ok()` 前置检查
- 陪走补发时去掉 pace 前置检查
- item_info 选人时不再跳过 held 的人

后三条基本是等价变异（`_call` 自己还会查预算和 pace），存活可以接受。前四条是真实的测试缺口，其中第三条正好是本审查第 1 条所在的分支（第 14 条）。

</details>

<details>
<summary>File map</summary>

- `lootplus/config.py`：配置解析，off < dryrun < live，`effective` / `assign_level` 的铁律上限。
- `lootplus/items.py`：物品缓存（导入 orca 缓存，item_info 回复的基础字段）。
- `lootplus/bags.py`：空格、禁止名单 N1–N12、允许名单 A1–A3、按售价分档、`clear_plan`、`recheck`、`destroy_args`。
- `lootplus/plan.py`：尸体筛选、第一拾取人、之后的人和尸体关闭、分步点、偏离、尸体不见了、Y4 判断、汇总文本。
- `lootplus/gear.py`：能不能用、打分、平局组、upgrade / spare / for_sale / unsure / manual、后缀。
- `lootplus/runner.py`：Looter（tick、start_run、run_done、stop、hold、release、state、清理、陪走、master 分配、日志）。
- `lootplus/http.py`：`/api/loot*` 的处理函数。
- `lootplus/config.json`、`materials.json`、`bag_sizes.json`、`README.md`、`__init__.py`：开关默认值、A3 表、包格数表、说明。
- `lootplus/tests/*`：假世界 `world.py`、夹具、各模块测试、两张变异表。
- `.gitignore`：加了 `data/lootplus/`。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-run diff 2ffe527 7ef54e5 -- lootplus .gitignore`。审查过程中只读了这个 worktree 和主工作树的 `logs/longmove.jsonl`，没有调游戏、`events`、8771 / 8772；测试、变异和探针脚本都只在 `%TEMP%` 下我自己的副本里跑。

</details>

VERDICT: NEEDS_CHANGES
