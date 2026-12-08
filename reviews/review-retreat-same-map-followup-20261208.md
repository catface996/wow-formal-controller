# 大撤退只算主力所在地图上的怪：复审

审查对象：分支 `retreat-same-map`，修复提交 7289adf，对比 f71eec7（`git diff f71eec7..7289adf`）；整体改动对比 8b013c6（`git diff 8b013c6..HEAD`）。第一轮审查是 `reviews/review-retreat-same-map-20261208.md`（APPROVED（有建议），4 条）。

7289adf 处理第一轮的四条意见。第 1 条改了代码：记录 `mobs` 里列出的怪只按 `seen_by` 定地图，"被打者的地图"这条只留给记录里没列出的攻击者；新测试让 Rethilgore 和一只狼的 look 目标还写着走出去的主力，分数为 0、不撤。第 2 条只写进文档，第 3、4 条写了文档并各加一个测试。怪轨迹的更新挪回了过滤之前，和 8b013c6 一字不差。common 96、decide 548、collector 113 个测试全过；提交说明里的八个变异我在临时副本上逐个重做，失败数和作者写的完全一致。

Watch for：
1. "被打者"规则实际覆盖记录 `mobs` 里没有的所有攻击者，包括有人看得见、但离所有看见者都超过 `range_yd`（100 码）的怪，文档却写"只在 status 里、没有坐标"。副本里可见距离超过 100 码，第 1 条的跨地图目标在这一小类里还在：探针在地图 0 上开始了撤退（confirmed 代码行为，触发少见）。
2. 撤退结束用的 `fight` 读记录里的 `attacked`，没按地图过滤。地图 33 上一只 look 目标还写着主力的怪，会让地图 0 上的撤退一直不结束（confirmed，探针 6 轮仍在撤，分数 0），和 README 新写的"结束只看主力这张地图"不符。
3. `threats()` 的说明和 `SameMap` 的类说明还是 f71eec7 的并集规则（confirmed）。

**结论**：APPROVED（有建议）

## High-level view

第 1 条对记录列出的怪已经修好，退回并集会让新测试失败。剩下的缺口出在记录本身：离所有看见者超过 100 码的怪不进记录的 `mobs`，`seen_by` 跟着丢了，代码只能按它的目标定地图。第一轮审查的修法建议里本来就把这类怪划给了"被打者"规则，这是那条建议的漏洞，不是作者理解错了。

第 4 条里"别的地图上的队员不会让撤退继续"已由测试固定。结束判断里还有一条没过滤的路径：主力身边的人的 `attacked` 标志直接来自记录，会被别的地图上目标没换掉的怪点亮。这和第 1 条是同一个机制，`threats()` 里修了，`fight` 里没修。

第 3 条已解决。第 2 条写进了 README ⑤ 和模块说明，只有"正常就是下一轮"一句不准：`status_s` 为 1 时 status 每轮紧跟 look 读，正常同一轮就是新地图。另有两处说明还停在 f71eec7 的规则上。

<details>
<summary>Issues (4)</summary>

1. **离所有看见者 100 码外的攻击者仍按目标定地图**（低；confirmed 代码行为，触发少见；`common/retreat.py:150-156`、`collector/record.py:201-206,265`）：记录 `mobs` 没列出、但有人看得见的攻击者走的是被打者规则，目标还写着走出去的主力时就算到主力的地图上（探针：地图 0 上 start，2.0 / 1.8），而 README ⑤、`retreat.py:18`、第 151 行注释都说这条只给 status 里的怪。修法：被打者规则只给 `seen` 为 false 的攻击者，`mem()`（`test_retreat.py:16`）里的 status 攻击者改标 `seen: False`；至少要在三处文档里写明这一类。
2. **主力身边的 `attacked` 让别的地图上的怪拖住撤退**（低；confirmed；`common/retreat.py:217`、`common/README.md:103`、`common/retreat.py:36-38`）：`fight` 读记录里没过滤的 `attacked`，地图 33 上目标还写着主力的怪会让地图 0 上的撤退不结束（探针 6 轮仍在撤，分数 0），和新文档"结束只看主力这张地图"不符。修法：`fight` 只看 `combat`（common 96 个测试照样全过），加一个撤退中只剩这种怪、3 秒后应以"out of combat"结束的测试；或者在"结束"一条里写明例外。
3. **`threats()` 和 `SameMap` 的说明还是并集规则**（低；confirmed；`common/retreat.py:129-130`、`common/tests/test_retreat.py:271-272`）："sees or attacks"已经不是现在的规则。修法：改成"列出的怪看 `seen_by`，只在 status 里的看被打者"。
4. **"正常就是下一轮"不准**（建议；confirmed；`common/README.md:98`、`common/retreat.py:20-22`）：status 每轮紧跟 look 读（`collector/runner.py:178-184,258`），正常同一轮就是新地图，只有 status 那次读失败时才停在旧地图。修法：按 Details 里给的句子改。

</details>

<details>
<summary>Details</summary>

### "被打者"规则覆盖的不只是 status 里的怪

过滤在 `common/retreat.py:150-156`。`seen` 从记录的 `mobs` 建出来，而 `collector/record.py:265` 只把离最近的看见者在 `range_yd`（`collector/config.json` 里是 100）以内的怪放进 `mobs`。`attackers_of`（`record.py:201-206`）拿 look 目标去比的却是 `merge_mobs` 合并出的全部怪，没有距离限制。所以一只被人在 100 码外看见、目标写着某个队员的怪，会以 `seen: true`、带坐标的形式出现在这个队员的攻击者里，却不在记录的 `mobs` 里；到了 `threats()`，它满足 `k not in seen`，按被打者的地图算。

look 工具的说明写着可见距离"大陆上约 100 码，副本里更远"。事故正是副本里的形状：主力带着怪走出副本门，怪停在门里（地图 33），里面四个人如果离门超过 100 码又看得见它，这只怪就按目标定地图，目标还写着主力时算到地图 0 上。探针用 `sfk_record(on_tank=("w1", "r"))`，把 `w1`、`r` 从记录 `mobs` 里拿掉，攻击者等级改成 29：主力往外走时记一行 skip（没有来路），站定后在地图 0 上开始撤，score 2.0、line 1.8，mobs 是 `r`、`w1`（fighting，pos 为空）。用日志里的等级 18 / 20 时，没有 `mobs` 条目、类型丢了（按普通算），每只只有 0.3，分数 0.6，不撤。所以要凑够分，得有好几只这样的怪，或者等级和队伍相当。

文档和代码说法不一致：README ⑤（第 98 行）写"只在 status 里、谁都看不见、没有坐标的怪"，`retreat.py:18` 写"one only a status lists (no sighting, no position)"，第 151 行的注释也一样。

修法有两种。一是改代码：被打者规则只给 `seen` 为 false 的攻击者；有人看见、但记录里没列出的攻击者，不知道看见者是谁，按地图未知处理、不算，这和"地图读不到的队员算不在主力的地图上"是同一个原则。我在临时副本上试过，只有 `test_mobs_fighting_the_party_count_also_ones_nobody_sees` 失败，因为测试的 `mem()`（`test_retreat.py:16`）把所有攻击者都标成 `seen: True`，连第 148 行注明"status only"的 `d`、`e`、`f` 也是；夹具里的 status 攻击者改成 `seen: False` 即可。代价是：一只怪只有 100 码外的人看得见、被它打的人自己又看不见它（视线被挡）时会少算，方向是少撤。二是只改文档，写成"记录里没列出的攻击者（只在 status 里的，以及离所有看见者都超过 `range_yd` 的）"，并写明后一类仍按目标定地图。我建议第一种。

### 主力身边的 `attacked` 让撤退不结束

`retreat.py:217`：

```python
fight = any(members[n].get("combat") or members[n].get("attacked") for n in here)
```

`attacked` 是记录里的 `bool(attackers)`（`record.py:258`），经 `common/indicators.py:26` 原样传过来，包括 look 目标写着这个队员、却在别的地图上的怪。`threats()` 把这类怪过滤掉了，`fight` 又把它们带了回来。探针：`started()` 开始撤以后，Owenheal 换到地图 33，只有他看得见一只怪 `z`，`z` 的目标是 Owentank，主力自己的 `combat` 为 false。连续 6 轮 `on` 一直为 true，score 0，没有 end 行。把 `or members[n].get("attacked")` 去掉以后，第 3 轮以"out of combat"结束，common 的 96 个测试照样全过。

去掉它不会漏掉同一张地图上的战斗：过滤后留下的每个攻击者都已经以 fighting 进了 `threats`，`threats` 非空同样刷新 `sign_t`；主力地图未知时不过滤，两者也一样。`attacked` 在这里多出来的只有被过滤掉的那些。

这一行从 8b013c6 起没变，但第 4 条的新文档（README 第 103 行、`retreat.py:36-38`）写的是结束只看主力这张地图。影响时长是怪的目标没换掉的那段时间（服务器把离开地图的人从怪的仇恨里去掉后目标就会变），这期间撤退不结束，`assess` 行也跟着推迟。`test_the_mobs_inside_still_naming_the_tank_that_walked_out_do_not_count` 里其实就是这个形状：主力的 `attacked` 一直为 true、分数为 0，只是那里没有撤退在进行。修法：`fight` 只看 `combat`，再加一个测试（撤退中，主力的攻击者里只剩一只别的地图上的人看得见的怪，3 秒后应以"out of combat"结束）；作者想保留的话，就在 README"结束"一条里写明这个例外。

### 文档：过时的说明和第 2 条的措辞

`threats()` 的说明（`retreat.py:129-130`）还是"only the mobs one of them sees or that attack one of them count"，这是 f71eec7 的并集规则；`SameMap` 的类说明（`test_retreat.py:271-272`）"a mob is on the maps of the members that see it and of the living members it attacks"也一样。7289adf 以后，记录列出的怪即使在打主力地图上的人，只要看见它的人都在别的地图上，就不算。两处应改成"列出的怪看 `seen_by`，只在 status 里的看被打者"。

第 2 条的说明（README 第 98 行末尾、`retreat.py:20-22`）写"刚换了地图的人，在 status 再读到之前还算在原来的地图上（status_s 是 1，正常就是下一轮，除非那次读失败）"。实际上 `collector/runner.py:258` 的 `read_one` 在同一次读里先读 look 再读 status，`status_due`（`runner.py:178-184`）在 `status_s` 为 1 时每轮都读，失败的下一轮再读。所以正常情况下记录里的地图和 look 在同一轮一起换过来，只有 look 读到了、status 那次失败时，地图才停在旧值上，直到下一次读到。建议改成："status 每轮紧跟 look 读，正常同一轮就换过来；只有那次 status 读失败（look 读到了）时，才还算在原来的地图上，直到下一次读到。"

### 变异复核

八个变异的失败数和提交说明一致：去掉整个过滤 6 个，去掉 `seen_by` 那条 13 个失败加 5 个错误，去掉 status 攻击者那条 2 个，不过滤 `att` 4 个（含第 4 条的 `test_a_fight_on_another_map_does_not_keep_the_retreat_going`），不过滤 `mobs` 2 个，主力地图未知也过滤 1 个，退回并集 1 个（第 1 条的新测试，它先断言主力在地图 0 上有来路，不靠"没有来路"挡住），地图未知的队员算在主力地图上 1 个（第 3 条的新测试）。把轨迹更新挪到过滤之后，96 个测试照样全过，这个顺序仍没有测试固定，但现在的代码和 8b013c6 相同，行为没变。`git ls-files --eol` 显示四个文件都是 `i/lf w/lf`，`git diff --check f71eec7..7289adf` 没有输出。

</details>

<details>
<summary>文件清单</summary>

- `common/retreat.py`：记录列出的怪只按 `seen_by` 定地图，被打者规则只给没列出的攻击者；轨迹更新挪回过滤之前；模块说明加上地图未知的队员、地图滞后、结束条件只看主力这张地图。
- `common/tests/test_retreat.py`：`sfk_record` 加 `on_tank`，`WalkedOut` 接收每轮的参数；`SameMap` 新增三个测试（目标还写着主力的怪、地图未知的队员、别的地图上的战斗不让撤退继续）。
- `common/README.md`：⑤ 大撤退的"只算主力这张地图上的怪"和"结束"两条。
- `reviews/review-retreat-same-map-20261208.md`：第一轮审查随提交入库。

修复改动：`git diff f71eec7..7289adf`；整体改动：`git diff 8b013c6..HEAD`。

</details>

结论：APPROVED（有建议）
