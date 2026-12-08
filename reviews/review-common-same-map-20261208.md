# 同一张地图规则：赶路不还手和大撤退共用，读不到主力时撤退不再抛异常

审查对象：工作树 `wow-common-map`，分支 `common-same-map`，提交 1fe8790、e5c66cf，对比 5b11e6b（`git diff 5b11e6b..HEAD`）。前两轮审查是 `reviews/review-retreat-same-map-20261208.md` 和 `reviews/review-retreat-same-map-followup-20261208.md`。

这两个提交处理 Supervisor msg_7bcc777453c9 定下的四条。1fe8790 修第 3 条：撤退超过 6 秒、这一轮又读不到主力时，"走不动"检查拿 None 算距离抛出 TypeError，这一轮五个守护的文件都没写；现在只在读到主力位置的那一轮做这个检查。e5c66cf 把"哪只怪在主力这张地图上"抽成 `common/samemap.py`，大撤退（第 1、2 条）和赶路不还手（第 4 条）共用：记录列出的怪按 `seen_by`，`seen: false` 的攻击者按列出它的队员，`seen: true` 却不在记录 `mobs` 里的不算；赶路不还手另加一条放开：别的地图上（或地图读不到）有活着的人在战斗或被打。common 107、decide 554、collector 146 个测试全过，八个新测试在 5b11e6b 上失败；我的随机记录探针在 5b11e6b 上 300 个种子有 290 个崩在"走不动"那一行，在 HEAD 上 66 万轮没有一次崩溃。

Watch for：
1. 新放开条件只测了一种形状：不还手开始的那一轮就放开，而且那个人被打。不还手进行中才有人被拉上、只有 combat 没有攻击者，这两种形状去掉以后测试照样全过（confirmed，两个变异存活；代码行为是对的，我的探针两种都放开了）。
2. 控制台的 `travelWhy` 不认识新原因 "Owenheal fights on map 33"，会原样显示英文，其他放开原因都有中文（confirmed）。

**结论**：APPROVED（有建议）

## High-level view

对记录列出的怪和 `seen: false` 的攻击者，`samemap.py` 和上一轮（7289adf）`threats()` 的规则一样：撤退原有的测试一个没改照样通过，退回并集的变异有 4 个测试失败。撤退规则真正变的只有第三类攻击者。主力地图读不到时两边都不过滤，赶路不还手这时和 5b11e6b 逐项相同。

第 3 条只改了一个条件。我的探针里，主力读不到时正在撤退的有 2 万多轮、正在不还手的有 500 多轮，没有别处再因为 None 抛异常。一条记录出错就整轮五个文件都不写，这个兜底方式没变，以后别处再出异常还是同样的停摆（范围外）。

`T_travel` 不看守护自己在哪张地图（`decide/trees/shared.py:593-599`），所以过滤以后新的放开条件是必需的。它在同一轮放开，用的是记录里没过滤的 `combat` / `attacked`，地图读不到的人也算在别的地图上，三处都偏向开打。不还手和撤退两边，我都没找到比 5b11e6b 更不安全的情况，缺的只是测试（第 1 条）。

去掉 `seen: true` 却不在记录里的攻击者可以接受。大陆上 look 的可见距离和 `range_yd`（100 码）差不多，这类怪基本是 100 码外的追兵，或者目标还没换掉的别图怪。只有一种情况会少算真在打人的怪：被打的人看不见它，而 100 码外有人看得见。

别的地图上在打时，module 2 现在一直报 `travelling`，长途移动靠它自己的 2 秒兜底停下主力。

<details>
<summary>Issues (2)</summary>

1. **新放开条件的两种形状没有测试**（低；confirmed，变异存活；`common/travel.py:195-197`、`common/tests/test_travel.py:353-368`）：三个情形都是"开始不还手的那一轮就放开，而且 Owenheal 被打"。只在开始那一轮检查（`started and (...)`）、只看 `attacked` 不看 `combat`，这两个变异都存活。前者正是最可能的真实顺序：地图 0 上已经在不还手，里面的人才被怪拉上。修法：再加两个情形。一个是不还手进行两轮后，Owenheal 在地图 33 被打，应在当轮放开；另一个是 Owenheal 在地图 33 只有 `combat`、身上没有攻击者，也应放开。
2. **控制台不翻译新的放开原因**（建议；confirmed；`heal-guard-app/renderer/renderer.js:198-213`、`heal-guard-app/test/check.js:386-391`）：`travelWhy` 没有匹配 `<名字> fights on map 33` / `map unknown` 的规则，会落到最后的 `return s`，控制台显示"恢复开打：Owenheal fights on map 33"。review-travel-hold-20261206 加新原因时，`travelWhy` 和 check.js 都跟着改了。这不是新的行种类或字段，不改也不会出错。修法：加一条规则（几个人时用", "连起来），再在 check.js 的原因表里补一个用例。

</details>

<details>
<summary>Details</summary>

### `samemap.py` 和之前规则的对照

5b11e6b 的 `threats()` 把记录没列出的攻击者一律按被它打的活着的队员定地图，`seen: false` 的和 `seen: true` 但超出 `range_yd` 的都一样。现在只有 `seen: false` 的走这条（`samemap.py:51-52`），后一类不算。原来按每只怪合并被打的人（`att_of`），现在按每个人筛自己的攻击者；两处调用都只取活着的队员，结果相同。

判断第三类靠 `a.get("seen") is False`。`collector/record.py:201-217` 的 `attackers_of` 每条都写 `seen`（从基线 cebc6a2 起就这样）。没有 `seen` 字段的条目会被当成第三类，不算，现在的记录里不会出现。

赶路不还手原来完全不看地图。主力地图读不到时，`members_on` 返回 None，`attackers_on` 原样返回所有条目，`away` 为空，`att`、`attacked`、战斗迹象和 5b11e6b 的算法逐项相同：原来的 `attacked` 标志就是 `bool(attackers)`，被打的人的攻击者本来就在 `att` 里。

### 读不到主力时的"走不动"检查（第 3 条）

修法在 `common/retreat.py:286`：`elif mpos and ...`。主力读不到的那几轮不往 `main_seen` 里加点，下一次读到时 6 秒前的点照常丢掉，不会因为中间缺了几轮就误判成走不动。`test_a_round_without_the_main_writes_all_five_files` 经 `runner.Common.run` 走完整一轮，在 5b11e6b 上失败；`test_read_again_and_standing_it_is_stuck` 在 5b11e6b 上也能过（出错的那轮被跳过，后面照常），只固定修好以后的行为。

我在 `%TEMP%` 下的副本里写了探针，把随机记录喂给 `Pipeline.process`：五个人各有 5-15% 读不到；坐标可能为 None、没有 z 或只有两维；地图、血量、combat、等级可能为 None；攻击者的 `seen` 为 true、false 或缺失，id 可能为 None；怪的 `seen_by` 可能是 dict、list、None 或缺失，坐标可能为 None；偶尔坐飞行点或交通工具；`poll_s` 取 None、0、1、2；时间步长 0.5-3 秒，走路、打架交替。

5b11e6b 上跑 300 个种子 × 300 轮，290 个种子崩溃，全在 `retreat.py:289`：284 次是 `len()`；另外 6 次是 "'NoneType' object is not subscriptable"，因为主力的旧点只有两维时 `len(a) > 2` 先短路，接着去取 None 的下标。HEAD 上跑 1000 个种子 × 500 轮，没有崩溃：撤退 106385 轮（其中主力读不到 17875 轮），不还手 4897 轮（主力读不到 423 轮）。把 `retreat_in_instances` 和 `travel_hold_in_instances` 都打开再跑 400 个种子 × 400 轮，也没有崩溃：撤退 31124 轮（主力读不到 5159 轮），不还手 1619 轮（主力读不到 143 轮）。打开前一个设置后，主力地图为 None 也能开始撤，`MapTrails.queue(None)` 会取最后一张地图的队列。

### 赶路不还手的过滤和"别的地图上在打"放开（第 4 条）

过滤以后，别的地图上的人的战斗既不让不还手开始，也不让它放开；而 `T_travel` 一组只看 `travel.hold`，所以没有新的放开条件，那边的人就只能挨打不还手。新条件在 `common/travel.py:140,195-197,207`：主力地图已知时，`away` 是不在 `on` 里的活人（包括地图读不到的），其中有人 `combat` 或 `attacked` 就放开，原因写 `Owenheal fights on map 33`。它排在"有人死了 / 读不到"之后、"血量读不到 / 低于 50%"之前。

它用记录里没过滤的标志：别的地图上有怪的目标指着这个人，还没打到他也会放开；地图读不到的人一进战斗也会放开。这几处都偏向开打，代价只是那几次不还手提前结束。判断在同一轮做，开始那一轮就满足时只写一行 `held_s` 为 0、带 `hold_why` 的 release。

我用 `test_travel.py` 的 `Party` 做了两个探针。p1：坦克和骑士在地图 0 上不还手两轮，第三轮 Owenheal 在地图 33 被打，当轮放开。p2：Owenheal 在地图 33 只有 combat、身上没有攻击者，坦克被打，当轮放开。两种形状都没有测试，对应的变异存活（第 1 条）。

有没有比以前更不安全的地方，我按会变的三样东西看了。开始不还手：以前地图 0 上 1 只怪、加上里面 2 只目标还写着坦克的怪，会以"3 只怪"当场放开，现在会不还手；这时里面的人不在战斗、也没被打（否则当轮就放开），里面的怪一转向他们中的一个，那一轮就放开。"被打的人血量低"现在只看主力这张地图上的攻击者：只被别图怪"指着"的人并没有挨打；这个人自己要是在别的地图上，`away` 已经先放开了。第三类攻击者见下一节。撤退那边，开始撤只会更少（Supervisor 的决定），结束只会更早（第 2 条的要求）。

### `seen: true` 却不在记录里的攻击者

这类攻击者有人的 look 看得见，目标是某个队员，但离所有看见它的人都超过 `range_yd`，进不了记录的 `mobs`（`record.py:265`），也就没有 `seen_by`。被打的人的 status 里即使有它，`attackers_of` 也会因为有人看得见而跳过那条（`record.py:212-213`）。

不还手和开始撤都只在大陆上（地图 0、1）发生。按上一轮审查引用的 look 工具说明，大陆上可见距离约 100 码，和 `range_yd` 差不多，所以这类怪离最近的看见者也就 100 码出头：要么是落在后面的追兵（追到 100 码内就会进记录，带着类型算分），要么是第 1 条那种目标没换掉的别图怪。以前赶路时它们会以"not seen, rank unknown"当场放开，现在不算，我认为是对的。

只有一种情况会少算（confirmed 代码行为；我找不到现实里的触发路径）：怪真在打一个队员，这个队员的 look 看不见它，而另一个 100 码外的人看得见。这时它哪张地图都不算：撤退不给它算分；不还手时，这个人血量再低也不会因此放开。他自己的 `combat` 还在，战斗不会被当成已经结束。要触发，近战或施法距离内必须没有视线；look 每次只取最近的 40 个（`collector/runner.py:64`），打人的怪一般就在近处，被截掉的可能也很小。

今天 `logs/common.jsonl` 里有 3 行"not seen, rank unknown"的 release（02:35 Defias Enchanter、03:37 Samantha Swifthoof、05:43 Skeletal Healer），记录没留 `seen`，分不出是哪一类。提交说明写的是 6 次，另外 3 行其实是 end 行的 `released` 字段。

### 大撤退结束的等价变异（第 2 条）

`fight`（`retreat.py:221-222`）现在用 `attackers_on` 代替记录的 `attacked` 标志；`test_a_mob_on_another_map_naming_the_main_does_not_keep_the_retreat_going` 是复审第 2 条探针的形状，在 5b11e6b 上失败。

作者报告的等价变异（`fight` 只看 `combat`）我也认为等价：`here` 里都是活人，他们在 `on_att` 里的每一条都会经 `att` 以 fighting 进 `threats`，`threats` 不为空同样刷新 `sign_t`。`or on_att.get(n)` 只是把意图写明白；`attackers_on` 因此每轮算两遍（`threats()` 一次、`step()` 一次），开销可以忽略。

### 与长途移动的关系

`longmove/engine.py:1112-1134` 的 `_pause_reason` 先看有没有人在战斗（`combat` 或 `attacked`，不分地图）。module 2 报 `hold` 时继续走，报 `released` / `fight` 时暂停，还报 `travelling` 就先等 `hold_grace_s`（2 秒），再按战斗暂停并让主力停在原地（`_halt_main`）。以前地图 33 上的战斗会让 module 2 判成 hold（1-2 只普通怪时，长途移动继续走，里面的人不还手）或 released。现在它一直报 `travelling`，长途移动等 2 秒后停下主力，等那边打完。这是 `longmove/README.md:124` 写好的兜底，方向安全，不用改；只是那里"module 2 晚一轮"的注释已经不是唯一的原因。

### 测试和变异复核

八个新测试在 5b11e6b 上失败，四条各至少有一个。我在临时副本上做了 21 个变异（每个单独改、跑完还原，`PYTHONDONTWRITEBYTECODE=1`），14 个有测试失败，包括去掉 `mpos and`、第三类按被打者的地图算、退回并集、别图人的 combat 算战斗迹象、去掉新放开条件、撤退结束用记录标志。存活的 7 个：

- 新放开条件只在开始那一轮检查、只看 `attacked`：第 1 条。
- `fight` 只看 `combat`：等价，见上。
- 赶路的战斗迹象只看攻击者（`if att:`）或只看 combat：前一个在 5b11e6b 上同样存活（96 个测试全过），主力这张地图上"只有 combat"也算战斗迹象这一点一直没有测试。
- 新放开排到血量判断之后：只改 `why` 的文字。
- 撤退的 `att` 也收死人的攻击者：原来就只收活人，这次没变。

`git diff --shortstat` 和加 `--ignore-cr-at-eol` 的结果一样（7 个文件，+397 / -80）；`decide/README.md` 仍是 `i/crlf w/crlf`，其余六个是 `i/lf w/lf`；`git -c core.whitespace=cr-at-eol diff --check` 没有输出（不加这个设置时，`decide/README.md` 第 84 行的 CR 会被报成行尾空白）。日志没有新的行种类或字段。README ④ ⑤、文件清单、三个模块的说明和 `decide/README.md` 与代码一致，上一轮的"复审第 1、2 条，待定"都已改掉。

### 范围外的观察（不计入结论）

`common/runner.py:126` 接住一条记录的异常以后，这一轮五个守护的文件都不写。第 3 条修掉的是这次唯一能触发它的地方，但"一处出错、五个守护一起停摆"的方式还在。可以考虑出错时把 travel / retreat 的输出关掉（`hold: false`、`on: false`）照样写五个文件，再记一行 round_error；要不要做需要另外决定。

不还手开始时，`t_stop_attack`（`decide/trees/shared.py:580-590`）会取消守护身上不属于这场战斗的攻击命令，别的地图上的人也一样：里面有人被子 agent 下了 `attack`、正走向一只还没开打的怪，这条命令会被取消一次。5b11e6b 上也是这样。

</details>

<details>
<summary>文件清单</summary>

- `common/samemap.py`（新）：`members_on`、`mob_on`、`attackers_on`，④ 和 ⑤ 共用的同一张地图规则，纯函数。
- `common/retreat.py`：`threats()` 改用 `samemap`，第三类攻击者不再按目标定地图；结束判断的 `fight` 只看主力这张地图上的攻击者；走不动检查加 `mpos and`；模块说明和 `threats()` 的说明。
- `common/travel.py`：打队伍的怪、被打的人、战斗迹象只算主力这张地图；新的放开条件"别的地图上有人在打"；模块说明。
- `common/tests/test_retreat.py`：`mem()` 按记录的规则写 `seen`，支持读不到的队员；`Party` 拆出 `record()` / `processed()`，加 `combat`；`sfk_record` 加 `far`；`SameMap` 新增三个测试，新增 `MainUnreadable` 两个测试。
- `common/tests/test_travel.py`：`mem()` 按记录写 `seen`，`Party` 加每人地图、`combat`、`far`，怪带 `seen_by`；新增 `SameMap` 六个测试；`Logged` 的夹具补 `seen` / `seen_by`。
- `common/README.md`：④ 新增"只算主力这张地图上的"一条、新的放开条件和战斗结束的说法，补上"状态"前漏掉的换行；⑤ 的三类攻击者和结束条件，第 1、2 条不再待定；文件清单加 `samemap.py`。
- `decide/README.md`（CRLF）：`T_travel` 的放开条件加"有人在别的地图上打仗"。

完整改动：`git diff 5b11e6b..HEAD`。

</details>

结论：APPROVED（有建议）
