# loot+ 1b 批准后第二轮：发送层只开放用到的、off 时撤掉"需要卖店"、包满留下的任务物品先给需要的人

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff 007535f..483189e`（一个提交 483189e），对应 `reviews/review-lootplus-1b-neverdestroy-20261210.md` 的四条低。低 1：`NeverDestroy` 改成白名单，三个发送查工具名，读取只开五个名字，`_get` 只开 `/api/sightings`，其余名字一律 `AttributeError`。低 2：loot+ 变 off 或自动变 off 时写一行 `need_vendor`（`end: true`、`why`）把提示撤掉。低 3：`_bags_full` 留下的东西统一由 `_give_left` 派人：先给"需要"里有这件任务物品、有空格的人，have/need 最低的先；没有这样的人就给空格最多的人；改派出去的那份到尸体前空格不够时，按同一规则再换一个人。低 4：补了 X1–X6、X12 的测试，并加了 L1–L3 变异。

Supervisor msg_d067a5bd60f0 点名要查的两条，结论如下。低 1：发送路径全部拒绝 `destroy_item`，按名字拿不到 Live 的其他东西（confirmed）。在真实 `Live` 和 `Walker` 上跑整套宿主，loot+ 用到的东西一个没被挡住（confirmed）。低 3：两档规则、一人一具尸体只捡一次、改派的那份再换一次人，三件都按说明工作（confirmed）。低 2 和低 4 也都做到了：`mutations_run.py` 216 条、`mutations.py` 143 条全部被杀，六套测试和 check.js 全过。和 main 8d24529、small-2 的试合并没有冲突；和 small-3 有一处冲突，是 `longmove/engine.py` 的常量块，两边都保留即可，解决后的树测试全过。

Watch for：四条低，没有阻塞的。第一，`_give_left` 选中的人如果已经排着这具尸体的任务，就不给他加东西；他到尸体前空格不够时，按"自己那份"跳过，留下的东西不会再派出去（confirmed，实现者自己说明过的偏差 3）。第二，`_give_left` 选人时不查"路上 12 码内有活着的敌人"，而第一拾取人和之后的人都查这一条；这个缺口从 `_bags_full` 继承下来，现在改派那条新路径也有（行为 confirmed，会引怪是 likely）。第三，`_give_left` 记账的那几行没有测试钉住：我加的 9 条变异里 7 条存活，其中两条会让同一个人捡两次，或者让两个人来回捡同一具尸体、这一轮停不下来，测试都发现不了（confirmed）。第四，"被包着的 Live 本身拿不到"这句说得太满：`nd.record.__self__`、`nd._NeverDestroy__live` 和 `Looter.walker.deps` 都能拿到原始的 Live，只是要故意写才到得了（confirmed）。

**Verdict**: APPROVED

## High-level view

`NeverDestroy` 现在 fail closed：三个发送不管工具名怎么传都查，读取只开五个名字和 `_get /api/sightings`，别的名字都抛 `AttributeError`。真实宿主探针里，loot+ 用到的正好是这些，没有一次撞到关着的名字。Python 的自省仍能拿到原始 Live，所以文档里"Live 本身拿不到"要改成"按名字拿不到"（Issue 4）。

用 `AttributeError` 而不是 `GameError` 的偏差可以接受：以后的代码误用一个关着的名字时，这个 tick 会报错（写 `error` 行、结束这一轮、计入连续 3 次自动 off），不会被当成一次普通的游戏失败吞掉。工具名被拒仍是 `GameError`（`refused`）。

"需要卖店"在 off / 自动 off 的同一个 tick 撤掉，状态里不再留旧提示。`parts.loot` 改成 off 或 mode 改成 dryrun 时仍读记录，提示等到有人有空格时照常结束。

`_give_left` 的两档规则在探针 A1–A7 里都对：需要它的人先拿，have/need 低的先，有一叠没满的同种物品时不要空格；需要它的人都没空格时给空格最多的人；读不到"需要"的人只进第二档，但他照样作为之后的人去捡自己那份，什么都没丢。服务器让所有人一直看得到 can 时，每人只捡一次（007535f 上 Owenblade 会捡两次）。缺口有三处：排着队的人被选中后，那份东西没有挂到他的任务上（Issue 1）；不查路上的敌人（Issue 2）；防止"一人捡两次"的记账没有测试（Issue 3）。

合并方面：和 main、small-2 都没有冲突；和 small-3 只冲突在 `SWIM_QUIET` 后面的常量块，两边都保留即可（见 Details 第 5 节）。

<details>
<summary>Issues (4)</summary>

1. **排着队的人被选中后，那份剩下的东西没有挂到他的任务上**（低，confirmed）：`_give_left` 选中的 k 如果在 `pending` 里（`lootplus/runner.py:1802-1803`、`:1826`），只是从 `after` 拿掉，不改他已经排着的任务（rule 还是 `can`，没有 `left`）。他到尸体前空格不够时，`_room` 走 `else`，写"包满：跳过他这份"（`:1387-1397`），那份东西不再派出去。探针 Q（`p_pa2_qg.py`）：Owenblade 捡 c1 时包满，留下 Linen Cloth；Owenlight 排在 c1 上、9 格空，被选中；他先去 c2，下一次读背包是 0 格，c1 被跳过，Owenheal（5 格空）没人派。改法：k 已经排着这具尸体时，把 `left` 并到他这具尸体的任务上；`_room` 的改派条件改成只看 `t.get("left")`，或者把 rule 设成 `rest`。在探针里这样改以后，Linen 派给了 Owenheal（"包满：剩下的东西换成 Owenheal"）。把这个场景补成测试。
2. **`_give_left` 不查路上的敌人**（低；选人 confirmed，会引怪是 likely）：`able`（`runner.py:1807-1809`）只查 `member_reason` 和 `reach_reason`，不查 `plan._looter_reason`（`plan.py:343-361`）里的 `line_reason`（直线路上 `line_yd` 12 码内有活着的敌人，精英、刚撤退过时加倍），也不查陪走那个人的路。第一拾取人和之后的人都查这一条。探针 G：一只活着的 Murloc 离 Owenblade 去 c1 的直线 10 码。按 after_looters 他不去；按 `_give_left`（Owentank 包满留下 Linen Cloth）他发了 move_to 去捡。007535f 的 `_bags_full` 也一样，所以这个缺口是继承的，这次又多了一条路径（`_room` 的改派）。改法：`able` 用 `plan._looter_reason(k, dict(x or {}, id=cs["id"], pos=cs["pos"]), rec, run["main"], self._cfg_run(), run["recent"]) is None`。把探针 G 补成测试。
3. **`_give_left` 的记账没有测试**（低，confirmed）：`%TEMP%\kiro-rvpa2\probes\mut_pa2.py` 的 9 条变异里，7 条在 274 条测试下全部存活：Y1（第一档同 have/need 时空格少的先）、Y2（主力陪走的条目算 pending）、Y3（排着队的人再加一个任务）、Y4（选中的人不记进 `planned`）、Y5（正在走过去的人不算 pending）、Y6（任务的 `left` 丢掉）、Y7（`_get` 丢掉查询参数）。`p_y34.py` 把其中两条的后果跑了出来。Y3：Owenlight 捡了 c1 两次。Y4：Owenblade 和 Owenheal 轮流捡 c1，16 秒里捡了 31 次，这一轮一直不结束。Supervisor 要的"一人一具尸体只捡一次"靠的正是 `:1825-1827` 这三行。改法：把 `p_y34.py` 的两个场景补成测试；再补一条之后的人包满留下东西、接手的人又没空格的测试（钉住 Y6：传下去的是 `left` 里的 id）；`NeverDestroy` 的读取测试断言 `_get` 带上了 `category`、`near`、`limit`（Y7）；Y2、Y5 各补一个场景；把 Y1–Y7 加进 `mutations_run.py`。
4. **"Live 本身拿不到"说得太满**（低，confirmed）：放行的读取都是 Live 的绑定方法，所以 `nd.record.__self__` 就是原始 Live；`nd._NeverDestroy__live` 也直接能拿到。探针 D 里经这两条发出的 `call_patient` / `call` 带着 `destroy_item` 到了 stub。另外 `Looter.walker` 是真的 `Walker`，它的 `deps` 就是原始 Live（`longmove/engine.py:294-295`）。loot+ 现在只读 `walker.phase` 和 `walker.recent_loots`（`runner.py:640`、`:826`、`:891`、`:973`），这三条都要故意写才用得上，工具名的字面量扫描也还在。改法：`lootplus/README.md`、设计文档开头的"硬保证"改成"按名字拿不到"；`test_no_source_sends_it`（`test_runner.py:2093`）再扫 `lootplus/*.py`，不许出现 `.deps`、`__self__`、`_NeverDestroy__`、`__closure__`。

</details>

<details>
<summary>Details</summary>

## 1. 低 1：发送层只开放用到的

探针 D（`p_pa2.py`）重跑上一轮的 stub，再加一些边界情况。下面这些名字都抛 `AttributeError`：`call`、`call_patient`、`_send`、`clients`、`client_factory`、`members`、`plan`、`notify`、`_live`、`live`、`backoff`、`route_pace`、`flight_masters`、`close`、`log`、`__wrapped__`。`_get` 走 `/api/party`、`/api/sightings/`、`/api/sightings?x=1`、`/API/SIGHTINGS` 也都被拒。三个发送对下面这些调用都抛 `GameError(refused)`、通知 `on_refuse`、什么都不发：

```
按位置 / tool= / member= 和 tool= 都按关键字 / "Destroy_Item" / "\t destroy_item \n" / "destroy_item\u00a0"
"wow_owenza::destroy_item" / "mcp__wow_owenza__destroy_item" / "x/destroy_item" / None / 缺 tool / b"destroy_item" / 3
str 子类 / 只有 tool=、没有 member
```

放行的是 `destroy_item\u200b`、全角字母、`destroy _item`、`destroy-item`。这些都不是那个工具的名字，服务器按名字找不到工具（假定服务器严格按名字匹配）。007535f 上，大小写、空白、前缀、`None`、bytes 都会发出去。

探针 H（`p_host.py`）是真实宿主：`longmove.live.Live`（假的 MCP `client_factory`、临时 snapshot 文件，`_get` 换成实例上的 stub，`urllib.request.urlopen` 直接抛错）、真的 `Walker`，用 `__main__.tick_both` 驱动，最后调 `__main__.shutdown`。场景有：API 一轮（陪走、`item_info`、包满留下的任务物品）、master loot 加 gear live（`loot_assign`）、带 halt 的 B 停（`call_now`）、战斗后的自动一轮、退避、服务退出（`call_now_once` 带 `limit_s`）、sightings 来源、walker 交出拾取步骤（`start_run("longmove")`）。`NeverDestroy` 被问到的名字只有 `record` 109 次、`view` 108、`sent_t` 408、`pace_wait` 25、`call_once` 18、`mono` 66、`call_now` 1、`call_now_once` 1、`_get /api/sightings` 1；关着的名字和被包着的 Live 上缺的名字都是 0 次；loot+ 没有 `error` 行，服务没有 `error` 事件。

`runner.py:616` 的 `getattr(self.live, "sent_t", {})` 带默认值：哪天 `sent_t` 不在白名单里，这里会悄悄返回 `{}`，不报错。现在 `sent_t` 是开的，删掉它的变异 Y8 也被读取测试杀掉了。

## 2. 低 2："需要卖店"在 off 时撤掉

探针 C：五人都满，提示挂上以后，分别试四种情况。

```
mode off      同一个 tick：status off，need_vendor null；之后 Owenheal 有 8 格也不再写行   need_vendor: [开始, end why=off]
auto_off      连续 3 次出错的那个 tick 撤掉                                         [开始, end why=auto_off]
parts.loot off  仍读记录，提示还在；Owenheal 8 格时照常结束                           [开始, end]
mode dryrun   同上                                                                 [开始, end]
```

007535f 上，off 和 auto_off 时提示一直挂着，也没有结束行。

## 3. 低 3：包满留下的东西给谁

探针 A（`p_pa2.py`，在 c1 上捡的人按先后排；"不需要"的人是任务日志读得到、但"需要"为空的人）：

```
A1 上一轮的探针 A：Owenheal 2/15（3 格），Owenblade 13 格、不需要          Owentank → Owenheal → Owenblade
A2 Owenheal 2/15（1 格）、Owenfrost 10/15（8 格）                        Owentank → Owenheal → Owenfrost → Owenblade
A3 Owenheal 的任务日志 2 小时前、Owenfrost 10/15（1 格）                  Owentank → Owenfrost → Owenheal → Owenblade
A4 需要它的两个人 0 格：第二档                                           Owentank → Owenblade（13）→ Owenlight；两个需要它的人"跳过他这份"
A5 再加一个不需要的 Owenlight（12 格）                                   Owentank → Owenheal → Owenblade（007535f：Owentank → Owenblade → Owenlight → Owenheal）
A6 服务器让 can 一直亮着                                                Owentank → Owenheal → Owenblade（007535f：Owenblade 捡两次）
A7 Owenheal 0 格，但有一叠没满的同种物品                                 Owentank → Owenheal → Owenblade
```

最后那个 Owenblade（A4 里是 Owenlight）去捡，用的是 `plan.after_looters` 的 rest 规则：给"需要"为空、空格最多的之后的人。所以同一份剩下的东西会派两个人去，一个由 `_give_left` 选，一个由 rest 规则选。这一条早就有（007535f 的 A5 派了两个"不需要"的人，这次只派一个），不算这次的问题。

改派的那份每换一次人，都把上一个人算进 `done`，所以最多换四次就到"没人能捡"（`LEFT_NOBODY_WHY`，再问一次 `_vendor`）。

路上的敌人（Issue 2），探针 G（`p_pa2_qg.py`，先等过启动时"刚撤退过"的 60 秒，否则距离加倍、这具尸体会直接被滤掉）：

```
Owenblade 在 (26,0,0)，c1 在 (0,1,0)，活着的 Murloc 在 (24,-10,0)：离他的直线约 10 码、离尸体约 26 码
after_looters 判他：不去                     Owentank 一个人捡
_give_left 给他（Owentank 包满留下 Linen）     Owenblade move_to (0,1,0)，loot
```

## 4. 低 4 和变异

`mutations_run.py` 216 条全部被杀（分五段跑，驱动的步骤不变；"_send: the wait outside the lock"照旧以超时算被杀），其中 X1–X6、X12 各 failures=1，L1–L3 也全被杀。`mutations.py` 143 条全部被杀。

我加的 9 条（`mut_pa2.py`）：

```
Y1 第一档同 have/need 时空格少的先              存活
Y2 主力陪走的条目算 pending                     存活
Y3 排着队的人再加一个任务                        存活   p_y34：Owenlight 捡 c1 两次
Y4 选中的人不记进 planned                        存活   p_y34：Owenblade / Owenheal 来回捡 c1，16 秒 31 次，不结束
Y5 正在走过去的人不算 pending                    存活
Y6 任务的 left 丢掉                             存活
Y7 NeverDestroy._get 丢掉查询参数                存活
Y8 sent_t 不在 READS 里                         被杀
Y9 _vendor_off 写了行但不清提示                  被杀
```

## 5. 合并

`git merge-tree --write-tree` 的结果：

```
lootplus-1b + main 8d24529      退出码 0  2a2b2568ac357684232f00bd6ff4df687508ea3b
lootplus-1b + small-2 c195e20   退出码 0  26e22984d019a773b953eaeb235e1ba648556d1b
lootplus-1b + small-3 e06e328   退出码 1  c051e6945fa1707c4061059f10e162f7ab3e1262  CONFLICT (content) longmove/engine.py
```

small-2 和 small-3 都从 8d24529 分出来。small-3 的冲突只有一处，在 `longmove/engine.py` 的 `SWIM_QUIET` 后面：lootplus-1b 加了 `EXIT_HOWS`、`LOOT_SEEN_KEEP_S` 和它们的注释，small-3 加了 `SHIP_WAIT_TOL_YD, DRY_DZ_YD, DRY_MAX_WAITS` 和 `DECK_LOW_YD, DECK_FIX_S` 和它们的注释。两边都保留，先 lootplus-1b 的、后 small-3 的（`resolve_small3.py`），其他文件自动合并，没有剩下冲突标记。真正合并 small-3 时照这样手工解决即可。

## 6. 测试和 check.js

`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，`TEMP` / `TMP` 指向私有目录 `%TEMP%\kiro-rvpa2\tmp`，六套测试逐个顺序跑：

```
                          lootplus  longmove  collector  decide  common  route
483189e                   274       488       280        1203    160     16     全部 OK
+ main（2a2b2568）         274       498       282        1232    179     16     全部 OK
+ small-2（26e22984）      274       535       282        1273    179     16     全部 OK
+ small-3（解决后）         274       521       282        1234    179     16     全部 OK
```

check.js 在每棵树上用两份拷贝的日志跑（拷贝，不是 junction）。一份是现场 `logs/*.jsonl`，04:50 拷的，19,588 行真实日志；一份是 `logs/archive/*-20261209-*`，85,537 行。483189e 上分别 44,211 和 186,107 条通过；main 合并树 44,216 / 186,112；small-2 合并树 44,223 / 186,119；small-3 合并树 44,227 / 186,123。全部 0 失败，0 行没有格式。

</details>

<details>
<summary>File map</summary>

- `lootplus/runner.py`：`forbidden_tool`；`NeverDestroy` 改成白名单（SENDS、READS、READ_PATHS，其余名字 `AttributeError`）；off / auto_off 时调 `_vendor_off`；`_room` 把 rule 为 rest 的那份再派一次；`_kept`；`_bags_full` 改成调 `_give_left`（两档规则，`pending` / `done` 记账）；`_task` 带 `left`。
- `lootplus/plan.py`：`need_ratio`。
- `lootplus/tests/test_runner.py`：`NeverDestroyFollowup`（`:2152` 起，13 条）。
- `lootplus/tests/mutations_run.py`：X1–X6、X12、L1–L3，4 条旧文字跟着改。
- `heal-guard-app/test/check.js`：off 撤掉提示的行、"剩下的东西换成 X"的 skip 行。
- `lootplus/README.md`、`docs/design-loot-plus-20261209.md`：硬保证、5.3 的 bags_full 第 2 条、需要卖店、日志表。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff 007535f..483189e`。探针和变异在 `%TEMP%\kiro-rvpa2\probes\`：`p_pa2.py`（D、C、A）、`p_pa2_qg.py`（Q、G）、`p_host.py`（H）、`p_y34.py`、`mut_pa2.py`、`apply_mut.py`、`mutslice.py`、`resolve_small3.py`；输出在 `%TEMP%\kiro-rvpa2\out\`。审查期间没有调游戏服务器、MCP wow 工具、`events`，没碰 8771 / 8772（探针 H 里 `urlopen` 直接抛错）。主工作树只读了 `logs/`（拷到临时目录），没有写，也没有动任何工作树。合并树、007535f 的导出和日志拷贝都放在 `%TEMP%\kiro-rvpa2` 下，用完已删。

</details>

VERDICT: APPROVED
