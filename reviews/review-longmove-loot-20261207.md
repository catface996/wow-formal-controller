# 长途移动战后拾取：每架打完、平静以后，主力 look 一次，按 loot_owner 逐具拾取，再照常停下 / 休息 / 继续走

审查范围：`git show b0deeec`（分支 lm-loot，工作树 `C:\Users\Administrator\Desktop\wow-lm-dev2`），只看这次提交新增的部分；父提交 a186e29（简报、同步、notify）另有审查，不在范围内。严重程度分 必须修 / 建议修 / 小问题；把握程度分 已确认（读代码，或用测试里的模拟世界复现）/ 很可能 / 可能。只读审查：没有改源码、没有提交、没有调用游戏工具，也没有向 8772 发 POST；唯一的在线读取是 `GET http://127.0.0.1:8771/api/sightings?category=corpse`（采集的尸体记录，用来核对 `loot_owner` 的真实形状）。`python -m unittest discover -s longmove/tests -t .`（PYTHONIOENCODING=utf-8）120 个全部通过。另外在 `%TEMP%` 写了两个一次性的探针脚本（不在仓库里，审查完已删除），用 `longmove/tests/test_engine.py` 的 `World` 复现下面的场景（文中 E1–E8）。行号都对应 b0deeec。

这次提交在每次打架或大撤退的暂停平静 `calm_s` 秒以后插入一个拾取阶段：主力 look 一次，`loot_corpses` 列出 30 码内、还没被拾取、20 码内没有活着的敌对怪的队伍尸体，归 `loot_owner` 拾取（没有归属时给最近的、没在吃喝、背包没满的人），每具 10 秒、一场一共 30 秒；拾取者是治疗或法师（follow_skip）时主力也一起走过去，因为他们的守护会把人拉回主力 5 码内。阶段结束后才做原来的撤退停下 / 终点附近停下 / 休息判断。没有可拾取的尸体时只比原来多一次 look，同一轮里发出的命令和原来一样（E1：loot 开但 look 为空，和 `loot: 0` 相比，除 look 外 18 条命令逐条相同）；`loot` 设 0 或 start 带 `"loot": false` 时连 look 也不发。守护里没有重复的拾取：`decide/`、`common/` 里没有任何 loot 调用。

**Watch for:**
- 码头等船时打一架，拾取会让整趟卡死（已确认，E8 复现）：拾取不分段类型，boat 段等船（dock 阶段）从不把主力走回码头；主力为拾取走到内陆后离靠岸的船超过 40 码，上不了船，900 秒后停下。同一场景 `loot: false` 时五人上船并到达。
- 大撤退之后照样派人往回走去拾取（很可能）：安全判断只看扫描那一刻尸体 20 码内有没有活着的敌对怪，不看路线、不看精英；撤退的起因在 20–30 码外时，拾取者（常常连主力一起）会走向它。
- hold（赶路不还手）里拾取照常进行（已确认，E2）：travel 为 hold 时没有暂停，拾取阶段继续给拾取者和主力发 move_to，队伍挨打不还手也不离开，最长 30 秒。
- 测试覆盖了主要需求，但上面三条，以及终点附近停下、拾取中停止 / 死亡、拾取中数据不新鲜，都没有用例。

**Verdict**: NEEDS_CHANGES（码头那条是对现有坐船能力的回归，修法只有一两行；其余可以随后跟进）

## High-level view

平静时置 `post_fight`，有尸体就开 `lt` 阶段并把 wait 设为 loot，阶段结束（拾完、单具超时、30 秒上限）才走原来的撤退停下 / 终点停下 / 休息。新的 fight / retreat / transport 暂停结束阶段并清掉 `post_fight`，下一次平静重新扫描；stale / unread / grace 只让这一轮不发命令，阶段保留下来接着拾；停止和死亡在 `stop` 事件之前记 `loot_done`。撤退停下（测试）和终点附近停下（E6）都发生在拾取之后。

拾取对所有段类型都开着，坐船的 dock 阶段出了问题：它只把其他人拉回主力身边，主力自己留在拾取的地方，而上船要求每人离船 40 码以内。

安全判断是一次性的：扫描那一刻、尸体周围 20 码、只看 reaction 为 hostile 的活怪。用户规则把大撤退之后也算进来了，撤退的起因往往是精英或高等级怪，仇恨半径大于 20 码，拾取者走过去的路也没检查。hold 里拾取不停，和 README 写的“拾取中又打起来就停止拾取”不一致。

让主力陪 follow_skip 的拾取者一起走是必要的：打完架守护会立刻重新跟随主力，单独给治疗的 move_to 一轮内就被盖掉。采集的尸体记录显示 `loot_owner` 分布在五个人身上，所以约 3/5 的尸体（主力自己、治疗、法师的）会让主力走动。代价是治疗脱战加血的读条会被打断几次；停止时非主力的拾取者不会被叫停。

`looted` 数的是成功的 loot 调用，还剩东西的尸体在重扫时会被再拾一次、再计一次；背包满只写在事件里，简报里看不到；group loot 下掷骰的物品既不在 items 也不在 remaining 里，所以完全没有记录。

测试按需求逐条断言了主路径，删掉对应逻辑会有用例失败。缺的是边界路径：非步行段、终点附近、拾取中停止 / 死亡 / 断流 / hold、look 失败、只靠 note 判断背包满。模拟世界里的守护跟随会让位于任何 move_to，所以“主力一起走”只被断言为发了命令，没被证明是必要的。

README 的新章节有四处和代码对不上：状态的 wait_key 列表没有 loot，`loot_done` 的 how 实际值和文档写法不同，hold 例外没写，`looted` 的含义。

<details open>
<summary>Issues (11)</summary>

**必须修**

1. **码头等船时拾取，主力留在岸上，船上不去**（必须修，已确认：E8）— `engine.py:718-719` 不看段类型；dock 阶段（`:1422-1435`）不移动主力，上船要求离船 40 码内（`:1449-1450`）。修：`_loot_begin` 只在 `seg.get("kind") == "walk"` 时调用，或者 dock 阶段拾取完把主力 move_to 回步行段的终点；加一个码头打架的用例。

**建议修**

2. **撤退后拾取的安全判断太松**（建议修，很可能）— `engine.py:718`（retreat 也拾取）、`:1578-1591`（只看尸体 20 码、只看扫描时）。修：`retreat_seen` 时敌人半径放大到约 40 码，look 里有活着的 elite / rare_elite / boss 时这一轮不拾取。
3. **hold 里拾取不停**（建议修，已确认：E2）— `engine.py:762` 返回 None 后 `:720-722` 继续 `_loot_tick`。修：拾取阶段有人 combat / attacked 就结束阶段（how `interrupted: hold`）并接着走，让 hold 照设计生效。
4. **边界路径没有用例**（建议修）— 加：码头 / 非步行段、终点附近停下、拾取中 stop / 死亡 / stale / hold、look 失败、只靠 note 的背包满、`master_loot` 记录；`test_nothing_to_loot_changes_nothing`（`test_engine.py:1402-1408`）改成和 `loot: 0` 的命令序列逐条比较；模拟守护（`:191`）按 `b_follow` 在脱战时无条件重新跟随，让“主力一起走”的必要性能被测出来。

**小问题**

5. **重扫重复拾取，looted 重复计数**（小问题，已确认：E5）— `engine.py:865`。修：记下这一趟 loot 过的尸体 id，扫描时跳过；`looted` 按尸体数算。
6. **背包满不进简报，looted 0 总在简报里**（小问题，已确认）— state（`engine.py:420-424`）、`BRIEF_KEYS`（`:91-92`）。修：state / brief 加 `bag_full: [...]`（空时省略）；`looted` 为 0 时省略。
7. **掷骰物品没有记录**（小问题，很可能）— `engine.py:1611-1636`、`README.md:54`。修：README 写明掷骰物品不出现在 loot 事件里、无人掷骰即放弃；有掷骰的可能时在 `loot_done` 里提示执行者查 events。
8. **治疗 / 法师拾取的代价**（小问题，很可能）— `engine.py:847` 的 move_to 和主力走开会打断治疗脱战加血的读条；自由拾取时选中治疗 / 法师也会带动主力（`:1594-1597`）。修：有人需要休息（`_low(mem)` 非空）时把归治疗的尸体排到最后；自由拾取距离相近时优先选主力和非 follow_skip 的人。
9. **停止时非主力的拾取者继续走**（小问题，已确认：E3）— `_stop` 只 halt 主力（`engine.py:912-917`）。修：拾取阶段被停止时，给当前拾取者也发一次原地 move_to。
10. **拾取中断流恢复时提前结束打架计时**（小问题，已确认：E4）— `engine.py:680-681` 的 `_resumed` 关掉 `pause_t0`，之后的拾取和休息不算进学到的打架时间。修：`lt` 或 `post_fight` 还在时，恢复不调 `_pause_close`。
11. **README 出入**（小问题，已确认）— `README.md:21` 的 wait_key 列表加 `loot`；`:52` 写出 how 的实际值（`done`、`loot_max_s 30 s`、`interrupted: <key>`、`the move stopped`）；注明 hold 例外；`looted` 写成“成功的 loot 调用次数”或按第 5 条改成尸体数。

</details>

<details>
<summary>Details</summary>

## 拾取阶段在 tick 里的位置

```
tick ──stale/unread──> _wait（lt 保留，计时照走）
  │
  ├─ _pause_reason → grace ──> _wait("grace")（lt 保留）
  │                → fight/retreat/transport ──> _loot_end("interrupted: <key>"), post_fight=False, pause
  │                → None（含 travel == hold）
  │
  ├─ wait in fight/retreat/transport 且平静 calm_s ──> log calm, post_fight=True
  │        └─ fight/retreat 且 loot 开 ──> _loot_begin: look → loot_corpses → lt, wait=loot（没有尸体：不开阶段）
  ├─ lt ──> _loot_tick：没结束就 return（这一轮最多一个 move_to / 一个 loot）
  ├─ post_fight ──> 撤退停下 / 终点附近停下 / rest（原来的顺序）
  └─ rest → resume(replan) → _walk / _fly / _ride
```

look 失败（`engine.py:801-805`）只记 `loot_scan error` 并接着走，不像其他调用失败那样停下整趟。

拾取阶段里数据不新鲜时（E4），`_wait("stale")` 覆盖 wait，恢复那一轮 `_resumed(replan=False)`（`engine.py:680-681`）关掉了打架暂停的计时（`pause_t0` 变 None），然后拾取接着做完。所以断流之后的拾取和休息时间不算进学到的打架时间，影响很小。

## 码头等船时的拾取把主力留在岸上

`_loot_begin` 在 `engine.py:718-719` 只看暂停的 key，不看当前段。boat 段的 dock 阶段（`engine.py:1422-1435`）的做法是“大家待在步行结束的地方”：只给离主力 12 码以上的其他人补 move_to，主力从不移动（码头坐标在水上，故意不走过去）；上船前要求每个人离船不超过 `min(ship_board_yd + 2, 40)` 码（`engine.py:1449-1450`）。拾取把主力带走以后，没有任何东西把它带回码头。

E8 用 `test_a_boat_waits_at_the_pier...` 的布置：步行到 (75,0,0)，船在别处，等船时主力被打，主力自己的尸体在内陆 28 码。

```
loot True   拾取后主力 [47, 0, 0]；船在 [100, 25, 0] 靠岸，wait 一直是“Owentank、Owenlight 还没到旁边”
            → stopped：等了 900 秒没有船靠站，board_transport 0 次
loot False  主力 [75, 0, 0] → 五人上船 → arrived
```

拾取者是主力自己、治疗或法师时主力都会动，按采集记录里 `loot_owner` 的分布，约五分之三的尸体会这样。码头打架本身少见，但结果是 15 分钟的空等和一次失败的移动。飞行段集合（`engine.py:1286-1301`）每轮把所有人派回飞行管理员，地铁站台也每轮把所有人派回站台，这两种段没有这个问题，所以只在 walk 段拾取不会丢掉实际有用的场景。

## 尸体安全判断：一次性、20 码、只看尸体周围

`loot_corpses` 的敌人列表（`engine.py:1578`）是同一次 look 里 reaction 为 hostile 的活着的生物，判断（`engine.py:1591`）是尸体 20 码内有没有它们。这个判断只做一次（扫描时），不看拾取者从哪里走过去，也不看 rank。

大撤退之后也会拾取（`engine.py:718` 用的是 `FIGHT_KEYS`，包括 retreat），这是用户规则要求的，测试 `test_after_a_retreat_it_loots_then_stops_as_before` 也固定了它。风险在于撤退的起因：实地报告 6 的 Mor'Ladim 是 35 级精英，比队伍高几级，仇恨半径大于 20 码；它在尸体 21–30 码外时，拾取者（主力、治疗、法师的尸体还会带上主力）照样走过去，正是 `_stop_retreat` 想避免的“走回刚跑开的地方”。建议保留撤退后拾取，但在 `retreat_seen` 时收紧：敌人半径放大（例如 40 码），并且 look 里只要有活着的 elite / rare_elite / boss 就整轮不拾取（look 的实体带 `rank`）。

hold 里拾取不停：travel 为 hold 时 `_pause_reason` 直接返回 None（`engine.py:762`），拾取阶段照常推进。E2：拾取中 Owenlight 被打，travel 先是 travelling（grace，一轮不发命令），然后变成 hold；之后 4 轮 wait 仍是 loot，Owenblade 又收到 2 次 move_to。common/travel.py 的 hold 只在主力在走时成立，拾取时主力在尸体之间走动，正好维持了 hold：队伍挨打不还手，又不离开，直到 30 秒上限或 module 2 的其他放开条件（有人低于 50% 等）。修法是拾取阶段有人 combat / attacked 时结束阶段（how `interrupted: hold`）并接着走，hold 照设计生效。

## 谁去拾取，以及 follow_skip

`engine.py:847` 给 follow_skip 的拾取者发 move_to 时，也给主力发同一个点。对照 `decide/trees/shared.py:788-811`：打架时守护执行 `stop_follow`（`:814-816`），记忆里没有跟随，脱战后 `b_follow` 立刻发 follow，单独给治疗的 move_to 一轮内就被盖掉；主力走向同一具尸体时，跟随就把治疗带到尸体旁。主力停在尸体上以后，治疗如果还在 4 码外，长途移动每 `resend_s`（2 秒）补一次 move_to，这时守护记忆里跟随还开着、离主力不到 5 码，`b_follow` 不动它。

模拟世界的守护跟随（`test_engine.py:191`）只在角色没有 move_to 目标时才跟随，比 `b_follow` 温和：即使主力不动，测试里的治疗也能拾到。所以 `test_each_owner...` 里对主力 move_to 的断言（`:1395-1397`）固定了设计，但证明不了它是必要的。

代价有两个。引擎头注释（`engine.py:8-9`）说 follow_skip 本来就是为了不打断治疗、法师脱战时的读条；拾取在休息之前，这时治疗常在给 70% 以下的人加血（`decide/trees/healer.py:5`），拾取的 move_to 和主力走开都会打断它（被打断的读条不耗蓝，损失是几秒）。另一个是停止：`_stop` 只 halt 主力（`engine.py:912-917`），E3 里停止之后 Owenblade 的目标仍是 30 码外的尸体，执行者醒来时队伍可能分开二三十码。

自由拾取时“最近的人”包括治疗和法师，选中他们也会带动主力；只有没有 `loot_owner` 时才走这条路，按采集记录现在的拾取方式不常见。

## 计数、背包满、掷骰和队长分配

`_loot_one` 每次 loot 调用成功就 `self.looted += 1`（`engine.py:865`），不管拿到了什么。还剩东西的尸体（remaining 里是 unique、背包满以后换了人、掷骰或队长分配还没完）`looted` 仍是 false，被新架打断后的重扫会再排进队列。E5：一具只剩 unique 物品的尸体（loot 文档说这种“再拾也永远不会成功”）被拾了 2 次，`looted` 为 2，还占掉了第二轮的时间预算。

背包满时只跳过、不丢弃（`engine.py:864`、`:1632`；测试断言了没有丢弃 / 出售调用）。但 `bag_full` 只出现在事件里，state 和简报里没有；执行者被 notify 叫醒时只拿到简报，看不出谁背包满了、后面多少尸体因此被跳过。另外 `_has(0)` 为真，所以每个简报（包括 `loot: false` 的移动）都多了 `"looted": 0`。

group loot 下阈值以上的物品按 loot 文档是给每个人发 `loot roll` 事件，不进 `items`（只列真正进了背包的），也不进 `remaining`（原因只有 bags_full / unique），所以 `loot_result`（`engine.py:1611-1636`）对它们一个字都记不下。README:54 说明了不替人选，但执行者醒来也无从知道发生过掷骰，没人掷骰就等于放弃。队长分配时 `master_loot` 会被记下（没有用例覆盖），不分配，文档写了。

## 测试覆盖

`Loot` 类（`test_engine.py:1351-1513`）和 `test_http.py` 的新用例覆盖：拾取者按归属，30 码，外人，已拾取，没有拾取权，20 码敌人，背包满跳过且无丢弃调用，单具 10 秒超时，总上限（只用 `loot_max_s=5` 测了），调用失败后下一具，新架打断后重扫，撤退后 loot → loot_done → stop 的顺序，config 和 start 两种关法，HTTP 拒绝非布尔值。删掉对应逻辑时这些用例会失败。

没测：非步行段（码头那条）；终点附近停下前先拾取（E6 确认顺序是 loot → loot_done → stop）；拾取中停止 / 死亡（`loot_done` 的 `the move stopped`）；拾取中 stale / unread / grace（E4 确认阶段能保留）；hold 中拾取；look 失败时记 `loot_scan error` 并继续走；只靠 note 判断背包满；`master_loot` 的记录；`test_nothing_to_loot_changes_nothing`（`:1402-1408`）只断言到达和一次 look，没有和 loot 关闭时的命令序列逐条比较（E1 的比较可以直接搬进去）。

## README

`longmove/README.md:44-54` 的新章节有四处和代码对不上。状态那一行（`README.md:21`）的 wait / wait_key 列表没有加 `loot`，按 wait_key 分支的调用方不知道有这个值。`loot_done` 的 how（`README.md:52`）写的是“done / loot_max_s / 被打断 / 移动结束”，实际值是 `done`、`loot_max_s 30 s`、`interrupted: fight`（或 retreat / transport）、`the move stopped`，agent 按字符串判断时会对不上。“拾取中又打起来就停止拾取”在 hold 里不成立。`looted` 写作“这一趟拾取了几具”，实际是成功的 loot 调用次数。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`post_fight` 和拾取阶段接进 tick（`:688-729`），`_loot_begin` / `_loot_tick` / `_loot_one` / `_loot_log` / `_loot_end`（`:798-883`），`_end` 收尾（`:919-921`），`start(loot=)`、state 的 `looted` / `loot`、简报的 `looted`，模块函数 `loot_corpses` / `loot_result`（`:1570-1636`），头注释。
- `longmove/config.py`：`loot`、`loot_yd`、`loot_enemy_yd`、`loot_reach_yd`、`loot_corpse_s`、`loot_max_s`（`:76-82`）。
- `longmove/live.py`：`member_view` 加 `drinking`（`DRINK_AURAS`，`:42`、`:98`）。
- `longmove/http.py`：start 的 `loot` 布尔校验和转交（`:261-263`、`:286`），头注释。
- `longmove/README.md`：start 参数、简报字段、“战后拾取”一节、配置表、日志事件。
- `longmove/tests/test_engine.py`：`World` 支持 look / loot，`Loot` 类 10 个用例。
- `longmove/tests/test_http.py`：`loot` 参数的转交和拒绝。

完整 diff：在 `C:\Users\Administrator\Desktop\wow-lm-dev2` 里 `git show b0deeec`。

</details>
