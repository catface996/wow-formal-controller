# 大撤退只算主力所在地图上的怪

审查对象：分支 `retreat-same-map`，提交 f71eec7，对比 8b013c6（`git diff 8b013c6..HEAD`）。

这次改动让 `common/retreat.py` 的威胁分只统计和主力在同一张地图上的怪。起因是 2026-12-08 10:51 影牙城堡：Owentank（主力）被舵手带出副本到了地图 0，另外四人还在地图 33 里打 Rethilgore 那一群，这些怪按原始坐标离主力约 480 码，却被算进了主力的威胁分（10:51:17 是 3.9，10:51:33 是 2.1，主力一个人的门槛 1.8），结果在地图 0 上开始了大撤退。做法是 `Retreat.step` 算出 `on_map`（status 地图等于主力地图的队员）传给 `Retreat.threats`：一只怪的地图取看得见它的队员（记录里的 `seen_by`）和它在打的活着的队员，其中有人在 `on_map` 里才算分；没有主力或主力地图读不到时不过滤，和以前一样。新增的 `SameMap` 测试按日志里的等级和坐标重现了事故，作者列出的六个变异我在临时副本上逐一复现，每个都有新测试失败。

Watch for：
1. 对有坐标、有 `seen_by` 的怪，"在打哪个队员"这条也会把它算到被打者的地图上。一只只有地图 33 的人看得见、但 look 里目标还是主力的怪照样算分。我用探针重现出地图 0 上开始撤退，怪在 483 / 491 码，和事故的形状一样（confirmed，代码行为；游戏里多久出现一次未知）。
2. 队员的地图来自最后一次成功读到的 status，没有年龄限制，而 look 每轮都是新的。非主力队员换图后 status 没读到时，它新地图上看到的怪会被记到旧地图上（confirmed，机制；触发少见）。
3. 非主力队员地图读不到时，只有它看得见的怪和打它的怪全部不算。主力的规则正好相反（读不到就全算），文档里没写（confirmed）。

**结论**：APPROVED（有建议）

## High-level view

死人、灵魂和坐飞行点的人，只要 status 地图等于主力的地图，也算在 `on_map` 里，因为他们的 look 一样只列出自己地图上的单位。"在打"这一条只算活着的队员。主力地图读不到时不过滤；这时开始撤本来就会被"副本或未知地图"挡住，所以不过滤只影响分数、波次记录和撤退中什么时候结束。

两条判据取的是并集。对只在 status 里、没有坐标的怪，被打者的地图是唯一线索。对有坐标的怪，look 是直接证据，而怪的目标 id 可以指向另一张地图上的人，所以在换图的那一轮，并集可能把地图 33 的怪算进地图 0。建议对记录 `mobs` 里有的怪只看 `seen_by`。

位置、`seen_by` 和攻击者每轮从 look 来，地图却来自最后一次成功的 status。主力换图时的滞后已有别的检查兜住，其他队员的滞后没有兜底。地图为 None 的非主力队员被当作不在主力地图上，和 `here` 的处理一致，但没写进文档。

过滤放在 `threats()` 里，所以 start、skip、tick、assess、`blocked()`，还有撤退中"脱离战斗"的判断，现在都只看主力这张地图。别的地图上坐标碰巧重叠、正跑过来的怪不会再挡住来路。撤退中别的地图上还在打的战斗也不会再让撤退继续下去（以前会），README 的"结束"一条没提，也没有测试。

测试覆盖了事故本身、主力地图上的怪（包括只在 status 里的）、两张地图坐标重叠、同地图上主力看不见的怪，以及主力地图未知的情况。没覆盖的有：跨地图目标（第 1 条）、非主力队员地图未知、撤退进行中有队员换图。

<details>
<summary>Issues (4)</summary>

1. **跨地图目标的怪仍然算分**（中；confirmed 代码行为，触发频率未知；`common/retreat.py:141-142`）：对 `mobs` 里有、`seen_by` 全在别的地图上的怪，只要它的目标是主力地图上的活人，就靠 `att_of` 这条留了下来。这会在换图那一轮重现事故（探针：地图 0 上 start，score 1.8 / line 1.8，怪在 483 / 491 码）。修法：`att_of` 这条只用于不在 `rec["mobs"]` 里的攻击者（只在 status 里的，或者离所有看见者都超过 `range_yd` 的），再加一个 `WalkedOut` 的测试，让主力的 attackers 里带上 `w1` / `r`（seen true）。我在临时副本上试过，common 的 93 个测试照样全过，探针的分变成 0。
2. **队员地图可能滞后于 look**（低；confirmed 机制，触发少见；`collector/record.py:255`、`collector/runner.py:327,332`）：地图取最后一次成功的 status，status 读失败时一直停在旧值，而这个队员的 look（也就是 `seen_by` 和它的攻击者）已经是新地图的了。非主力队员刚换图、status 又没读到时，会把新地图的怪记到旧地图上。修法：`status_age_s` 超过约 2 × `poll_s` 的队员，在 `on_map` 里按地图未知处理；或者至少在 README ⑤ 里写明这个限制。
3. **非主力队员地图未知时它的怪不算，没有写进文档**（低；confirmed；`common/retreat.py:205-206`）：地图为 None 的非主力队员不在 `on_map` 里，只有它看得见的怪和打它的怪都被去掉（探针：Owenheal 地图 None，6 只只有他看得见的怪正跑过来，score 0，line 4.2）。主力地图未知时却是全都算。修法：在 README ⑤ 和模块说明里各加一句"其他队员地图读不到时，按不在主力地图上算"，并补一个测试把这个行为固定下来。
4. **撤退结束条件跟着变了，没有文档也没有测试**（低；confirmed；`common/retreat.py:210-214`、`common/README.md:103`）：撤退进行中，别的地图上的战斗不再刷新 `sign_t`，所以有队员换到别的图还在挨打时，撤退 3 秒后就以"out of combat"结束，以前会一直撤。这符合 Supervisor 的决定，但 README"结束"一条写的是"没人在战斗、没人被打"。修法：在那一条里注明只看主力这张地图，再加一个测试：地图 0 上开始撤，一名队员换到地图 33、带着攻击者，3 秒后应以"out of combat"结束。

</details>

<details>
<summary>Details</summary>

### 跨地图目标让地图 33 的怪仍能算进地图 0

新规则在 `common/retreat.py:139-144`：

```python
keep = {k for k, x in mobs.items() if on & set(x.get("seen_by") or ())} | \
    {k for k, ns in att_of.items() if on & ns}
```

`att_of` 来自每个活着的队员在记录里的 `attackers`。按 `collector/record.py:201-217` 的 `attackers_of`，有人看得见的怪算在它 look 目标所指的那个队员头上（第 206 行 `mob["target"]["id"] == member["id"]`），而目标只是一个 id，可以指向另一张地图上的人。一个队员的 look 只列出他自己地图上的单位，所以对有坐标的怪，`seen_by` 是它在哪张地图的直接证据，目标是间接证据。两者冲突时，现在的代码取并集，留下这只怪。

最可能出现冲突的就是这次事故的场景：主力一边被追一边走出副本门（10:51:03 的 travel 行显示主力以 10.5 码/秒移动，队伍身上 3 只怪），换图后的第一轮里，地图 33 那几个人的 look 可能还把怪的目标写成 Owentank。服务器多快把怪的目标从离开地图的人身上换掉，日志里看不出来。我用测试里的 `WalkedOut` 做了探针：主力的 attackers 里加两只只有地图 33 的人看得见的怪（`w1`、`r`，seen true），结果当轮就开始撤退，`start` 行 `map` 0、score 1.8、line 1.8，mobs 是 `w1` 483.3 码、`r` 490.8 码。`common/trail.py` 的 `MapTrails` 让地图 0 的队列从副本门口接着走，所以出副本后的第一轮可能已经有来路；事故里 10:51:17 那一轮正好"没有来路"，不能指望每次都这样。

修法是对 `rec["mobs"]` 里有的怪只看 `seen_by`，`att_of` 这条只给不在 `mobs` 里的攻击者用：只在 status 里、没有坐标的，比如 Deathstalker Adamant；还有离所有看见者都超过 `range_yd` 的，它们进不了 `mobs`（`record.py:265`）。我在临时副本里这样改过：`common/tests` 的 93 个测试全过（包括 `test_mobs_fighting_the_party_count_also_ones_nobody_sees` 和新加的 status-only `u`），上面探针的分变成 0、不撤。代价是：如果看见这只怪的人 status 地图过时了，而被打的人自己又没看见它（look 有视线过滤），这只同地图的怪会少算一轮。这个方向是少撤，和 Supervisor 的决定一致。如果作者想保留并集，至少应在 README ⑤ 里写明，并用测试固定下来；现在没有测试覆盖这种情况。

### status 地图滞后与换图

记录里每个队员的 `map` 取自 `(st or {}).get("map")`（`collector/record.py:255`），`st` 是最后一次成功的 status（`collector/runner.py:327,332`）。status 读失败时 `st` 不变、`status_age_s` 一直变大，地图字段没有年龄限制（只有 `attacker_details` 受 `keep_s` 限制）。位置、`seen_by` 和看得见的攻击者每轮来自 look；`indicators.py:28` 只在 look 读不到时把地图置成 None。

主力的滞后有兜底。走出副本时 status 还写着 33，`on_map` 是四个人加主力，等于没过滤，但开始撤会被"副本或未知地图"跳过。走进副本时还写着 0，主力在地图 0 的轨迹离副本坐标很远，`route_of` 的瞬移检查（`retreat.py:100-101`）返回空，结果是"没有来路"。

非主力队员没有兜底。主力在地图 0 上，某个队员刚走进副本，如果他的 status 在换图后读失败，地图还写着 0，他 look 里副本的怪、打他的怪都会算进主力在地图 0 的分，直到 status 读到为止。要达到门槛，得是副本门口一大群精英，或者滞后持续好几轮；`collector/config.json` 的 `status_s` 是 1，每轮都读 status，所以很少见。成本低的处理有两种：在 `step` 里把 `status_age_s` 超过约 2 × `poll_s` 的队员当成地图未知；或者只在 README ⑤ 里写明"队员地图取最后一次读到的 status，换图后的一两轮可能不准"。

### 地图读不到的队员

主力地图已知时，`on_map`（`retreat.py:205`）不含地图为 None 的队员。look 读不到的队员本来就不在 `seen_by` 里、attackers 也是空的，所以真正受影响的是 look 正常、status 地图为 None 的队员（status 从没读成功过，或者回复里没有 map）：只有他看得见的怪和他的攻击者都被去掉。探针：Owenheal 地图 None、站在主力旁边，6 只只有他看得见的怪跑过来，score 0、line 4.2（他的实力也不算，这是 `here` 原有的规则）。主力地图为 None 时反过来全算。这种不对称有道理（主力地图未知时不知道该和谁比），但 README ⑤ 和模块说明（`retreat.py:17-18`）只写了主力那一半，也没有测试。

### 撤退进行中和波次记录

`threats()` 的结果同时用于 `sign_t`（`retreat.py:210-214`）、`peak` / `assess`、`blocked()` 和 tick，所以改动的影响不只在开始撤这一步。

以前撤退进行中，任何活着的队员的攻击者都会让 `threats` 非空、刷新 `sign_t`，哪张地图都一样，只要有人在打，撤退就继续。现在别的地图上的战斗不算了：撤退中有人换到地图 33 还在挨打，3 秒后撤退以"out of combat"结束，`assess` 的 `peak` 也只记主力地图上的分。这是 Supervisor 决定的直接结果，但 README 第 103 行"结束：脱离战斗（3 秒内没人在战斗、没人被打、没有怪跑过来）"没说只看主力这张地图，也没有测试覆盖撤退进行中地图变化的情况。

`blocked()` 只拿 `how == "coming"` 的威胁去比来路，现在另一张地图上坐标碰巧落在来路旁边的怪不会再触发"mobs on the way back"跳过；`test_raw_coordinates_near_on_another_map_are_not_coming` 只断言了分数，没有断言这一点。轨迹更新挪到了过滤之后（`retreat.py:145-149`），别的地图上的怪不再记轨迹，主力换图后新进入同一地图的怪要多等一轮才有接近速度；把更新挪回过滤之前，所有测试照样通过，这个顺序没有测试固定，对行为影响很小。

### 影牙城堡回归测试对事故的还原程度

`sfk_record`（`common/tests/test_retreat.py:227-245`）用了日志里的四只精英（等级 18-20，坐标和 10:51:17 的 skip 行一致），加上只在 Owenheal 的 status 里、没有坐标的 Deathstalker Adamant；主力在地图 0 的 `TANK_OUT`、等级 29，所以每只精英 0.9、Adamant 0.3，不过滤时正好是日志里的 3.9 和门槛 1.8。`WalkedOut` 让主力在地图 0 上先走 9 轮、有了来路，所以不过滤就一定开始撤。日志没记每只怪在打谁，测试假设四只怪各打一个副本里的人；如果当时有怪的目标还是 Owentank，就是第 1 条的情况，测试覆盖不到。

作者列的六个变异我在临时副本上逐个做了（工作树没动），失败的测试数分别是：去掉整个过滤 3 个，去掉 `seen_by` 那条 15 个，去掉被打者那条 2 个（status-only 的 `u` 和原有的 `test_mobs_fighting_the_party_count_also_ones_nobody_sees`），去掉对 `att` 的过滤 2 个，去掉对 `mobs` 的过滤 1 个（坐标重叠那个），去掉"主力地图未知"的保护 1 个。

其他核对结果：`common/tests` 93 个、`decide/tests` 548 个、`collector/tests` 113 个测试全部通过；`git ls-files --eol` 显示三个文件都是 `i/lf w/lf`，`git diff --check` 没有输出；日志字段和行的种类都没变。README ⑤ 第 98 行、`retreat.py:12-18` 的模块说明和 `threats` 的说明（第 124-126 行）与代码一致，只缺第 3、4 条提到的两句。

### 范围外的观察（不计入结论）

`retreat.py:275` 的"走不动"检查里，`max(_d3(p, mpos) ...)` 在撤退超过 6 秒、主力这一轮读不到（`mpos` 为 None）时会抛 `TypeError: object of type 'NoneType' has no len()`。我在临时副本上复现过；8b013c6 里这一行完全相同，不是这次引入的。`common/runner.py:126` 会接住异常，但这一轮五个守护的文件都不会写。建议另开一个修复。

`common/travel.py:121-127`（赶路不还手）统计的也是所有活着的队员的攻击者，不看地图，和这次修的是同一类跨地图混算。Supervisor 这次的决定只说了撤退，要不要一起改需要他另外决定。

</details>

<details>
<summary>文件清单</summary>

- `common/retreat.py`：`threats()` 加 `on_map` 参数和按地图过滤（`seen_by` 或被打的活着的队员），轨迹更新挪到过滤之后；`step()` 由主力地图算出 `on_map`；模块说明加上这条规则和事故经过。
- `common/tests/test_retreat.py`：`mob()` 默认带五个人的 `seen_by`；`Party` 支持每个人单独设地图；新增 `sfk_record`、`WalkedOut` 和 `SameMap` 五个测试。
- `common/README.md`：⑤ 大撤退加"只算主力这张地图上的怪"一条。

完整改动：`git diff 8b013c6..HEAD`。

</details>

结论：APPROVED（有建议）
