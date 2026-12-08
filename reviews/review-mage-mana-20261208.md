# 审查：法师回蓝（喝水 / 造水 / 魔杖）和冰环后撤视线的跟进修复

- 分支 mage-mana（worktree `C:\Users\Administrator\Desktop\wow-mage-mana`）：d1d4545 → fc29852（第一部分：跟进审查的遗留项）→ 74589f3（第二部分：法师回蓝）。736f0d5（`docs/design-water-handoff-20261208.md`）是设计文档，不在这次范围里。
- 范围 `git diff --ignore-cr-at-eol d1d4545 74589f3`：21 个文件，+1506/−114（第一部分 7 个文件 +317/−54，第二部分 20 个文件 +1189/−60）。加不加 `--ignore-cr-at-eol`，`--shortstat` 都一样。
- 规则：第一部分是 Supervisor 替用户定的"退开点必须能看见主力或目标，看不见就少退"。第二部分是 msg_d1a875f0464e（"法师回蓝：脱战时蓝低于 40% 就喝水……喝水时等喝满或进入战斗再停。战斗中蓝不够放任何法术时……有魔杖就 Shoot，没有就站着等……另外法师造水时多造一些，给牧师和骑士也备一份。"）和 msg_91055706efa4（"longmove 出发前和打完架以后，也等法师喝水。手动走的时候，法师留在原地喝。但主力离开 40 码以上、法师的蓝已经到 70% 以上时，就停下不喝了，去跟上，免得在副本里落单被巡逻怪单独抓到。"）。
- 上一轮：`reviews/review-mage-walkoff-sight-followup-20261208.md`（APPROVED，5 条）。

## 概要

第一部分把跟进审查的 5 条都做了，上一轮存活的 4 个变异现在都会被测试杀死。第二部分加了回蓝规则表 `REST`（开始、结束、放掉一口水都在 `prepare` 的 `rest_update` 里）、蓝耗检查 `pays`（法师树里所有施法都经过它）、`C5_wand`、备水 `restock`，以及 longmove 出发前和战后等法师。模拟里没有找到发出付不起的施法、或者喝水 / 造水 / 跟随来回循环的路径（见"核对过的内容"）。

需要注意：longmove 只在法师有喝水光环或蓝低于 40% 时等它（`longmove/engine.py:1202-1216`）。从 40% 以下回满至少要喝两口，两口之间总有一轮记录里没有光环、蓝已经过了 40%，longmove 就在这一轮出发（新问题 1，已确认）。法师守护按规则留在原地接着喝；主力走出 30 码，longmove 停下主力等它，这个距离不到守护放下水的 40 码，法师就一个人在后面喝到满。这正是 Supervisor 要防的"在副本里落单"。另有三条建议修：没读到过包时先试的 3 种水里没有它自己造的水（新问题 2）；回蓝时多造的水把蓝花到只剩 3% 才开始喝（新问题 3）；魔杖够不着时法师只站着，不上前（新问题 4）。

## 高层视图

第一部分的 5 条都按跟进审查的修法做了。新问题只有一条小的：复查中被别的移动接手时，作废的判断把对任何怪的视线拒绝都算上了（新问题 7）。

回蓝：开始、结束和 `rest_go` 的锁存放在 `prepare`，规则表一行一个情况，符合这个仓库的模式。有两条路径会白花蓝：回蓝时多造水那一行在蓝最低时就把给队友的份额造完（新问题 3）；"没水"按 `drink_choice` 为空判断，执行器因为别的原因挡住水时也算没水，于是去造水（新问题 5）。

按蓝耗施法和魔杖：法师树里的 `top()` 换成带 `pays` 的版本后，输出、冰霜新星、变羊、续羊、烈焰风暴、打逃跑的怪、buff、造水都会先比蓝耗，11:30 那种情况现在只发 Shoot。魔杖的缺口是够不着时不上前，而蓝多一点时同样的站位会上前（新问题 4）。

longmove：出发前的等待放在 tick 里战后休息之后、拾取之前，和战后休息共用 `rest_max_s`。它判断"在喝水"只看这一轮的光环，所以两口水之间就放行（新问题 1）；一轮读不到也会清掉出发前的等待（新问题 6）。

采集器和控制台：包裹记录只多一个 `drinks` 字典，`/api/bags` 同步。控制台的新节点名和回蓝行都有格式，check.js 显示 0 行没有格式。`rest_regen` 行在包满、技能没就绪时写错了原因（新问题 8）。

<details>
<summary>问题清单（10）</summary>

1. **longmove 在两口水之间放行**（必须修）：`_mage_low` 加滞回，开始等法师后等到蓝 ≥ 95% 或 `rest_max_s`，光环刚消失的几秒仍算在喝；补一个"两口之间一轮没光环"的测试。
2. **没读到包时不试自己造的水**（建议修）：先试这一级 Conjure Water 造的水，再试其余的；部署时采集器要一起重启；测试改用 28 级。
3. **回蓝时多造水把蓝花光**（建议修）：回蓝里只造这次回满要的瓶数，份额留给蓝 ≥ 90% 时的 `restock`，或者给多造设一个蓝量下限。
4. **魔杖够不着时不上前**（建议修）：`out_of_range` 时像 `hit()` 一样走到 28 码内的真实点，没有点再站着。
5. **执行器挡住的水被当成没水**（小问题）：`conjure` 行只在确实没水时成立；水被挡住时站着等，日志写原因。
6. **出发前的等待被一轮读不到清掉**（小问题）：stale / unread 结束后恢复 `rest_start`，或者每轮重新判断 `_mage_low`。
7. **接手时作废算上了对任何怪的视线拒绝**（小问题）：`walk_off_end` 只数 `fight_targets` 的拒绝。
8. **`rest_regen` 行的原因不对**（小问题）：行里带真正的原因（蓝不够、包满、没就绪、技能文件关了），原因变了再写一行。
9. **测试缺口**（小问题）：给 8 个存活的变异补测试。
10. **起因的数字**（小问题）：把"11:16–11:36、30 轮"改成日志里的数字（45 轮，11:30:43–11:33:27）。

</details>

## 第一部分：跟进审查各条的处理

| # | 跟进审查问题 | 状态 | 依据 |
|---|---|---|---|
| 1 | 复查期间 look 丢一轮就作废，理由写错 | 已修 | `watch_there`（`decide/trees/mage.py:893-917`）每轮用 `sight_now`（`:381-404`）判断：`refused` 才写"在那里施法被视线挡住"，连续 2 轮 `blind` 写"no sight to the main or its target there for 2 rounds"，`None` 不算也不清零，第二遍按 `c.now` 去重。上一轮的 M17（复查只认被拒）和"一轮看不到就作废"现在都被 3 个测试杀死；M2（记录不知道也作废）被 `test_the_record_saying_nothing_during_the_watch_fights_on` 杀死。 |
| 2 | `past_nova` 排除了两侧的点 | 已修 | `save_point` 的 `path_fight`（`:488`、`:506`）用 `seg_dist` 查直线离在打的怪 ≥ 12 码，只算现在离它 ≥ 12 码的怪。关掉这个检查、或把脚边的怪也算上，各有一个测试失败。 |
| 3 | C4_los 抢先走开，盲点不作废 | 已修，但范围宽了（新问题 7） | `walk_off_end`（`:444-470`）：判定后有过视线拒绝、look 里没有主力时先作废。`sight_now(c) != "main"` 去掉后 `test_line_of_sight_walk_during_the_watch_after_a_refusal_voids_the_spot` 失败。 |
| 4 | 测试缺口 | 已修 | 上一轮存活的 M1（提示只看主力目标）、M2、M8（复查 2 秒）、M17 我重跑了，现在都被杀死。 |
| 5 | 文档、控制台、日志措辞 | 已修 | (a) README:213 和决策树 5.2a 写了"look 里有主力时被拒多少轮都不算"；(b) `not_less` 的说法改了（`renderer.js:234`）；(c) 没有锚点时 why 是 `walk off less: no anchor`（`mage.py:980`），控制台不再输出空的候选段（`renderer.js:337`）；(d) `spotlog.end`（`spotlog.py:209`）只在还没到位时写，travel hold 用例检查了这一行。 |

## 新问题

### 1.【必须修】longmove 在两口水之间放行，主力走了，法师一个人留在后面喝（已确认）

位置：`longmove/engine.py:1202-1216`（`_mage_low` 只看这一轮的 `drinking` 和 `rest_mage_mana_pct` 40）、`:964-968`（出发前）、`:1105-1126`（战后休息和 `rest_start` 的判断）、`:1903`（`group_yd` 30）、`:1930`（`straggle_max_s` 40）；`decide/trees/mage.py:133`（`GO_FOLLOW_YD` 40）、`:1361`。

场景（longmove 测试的 World）：出发时 Owenfrost 蓝 30%，`rest_start` 开始等。它喝下第一口（`drinking: true`，45% 涨到 56%），longmove 照等。光环消失、蓝 56% 的那一轮，`_mage_low` 返回空，`rest_start` 结束（`resume` 行里 `mage_mana: 56`、`mage_drinking: false`），同一轮给 Owentank 发了 `move_to`。下一轮光环又出现，longmove 已经在走。战后休息一样：`rest` 在蓝 56%、没有光环的那一轮结束，并发出 `move_to`。

线上一定有这一轮。守护要看到"光环没了"的记录才会喝下一口（`REST` 的 `drink` 行），新光环要等下一次状态读取（`status_s` 1 秒）才进记录，而 longmove 每秒一个 tick。从 40% 以下喝到满，Conjured Purified Water（835）要两口，Conjured Fresh Water（436）要三口，所以每次回蓝都会碰到。

后果：主力出发后，守护的回蓝还没结束，主力在走，它就按"手动走的时候留在原地喝"留下。主力走出 30 码，longmove 停下主力等它（`group_yd`）。30 码不到守护放下水的 40 码，所以法师一个人在 30 码外喝到满再跟上：Purified 大约 10 秒，Fresh 还要再喝一两口（每口 21 秒），接近 `straggle_max_s` 的 40 秒，超过就整趟停下，报"Owenfrost 掉队"。`MageRest` 的三个等待用例都是从"在喝"一步变成"蓝 100%、不喝"，没有两口之间的那一轮。

修法：`_mage_low` 加滞回。一旦因为法师开始等（`rest` 或 `rest_start`），就等到它的蓝 ≥ 一个"喝完"线（新配置，例如 95，记录里的百分比是四舍五入的）或者到 `rest_max_s`；进战斗照旧让给战斗。也可以让光环消失后的几秒（例如 3 秒，`status_s` 的 2–3 倍）仍算在喝。补一个测试：在喝 55% → 一轮不喝 56% → 又在喝，期间不发 `move_to`。

### 2.【建议修】没读到过包时，先试的 3 种水里没有它自己造的水（已确认）

位置：`decide/trees/mage.py:1256-1263`（`drink_choice`：没读到包时取 `drinks_mod.usable(level)` 的前 `DRINK_TRIES` 种，`:135`）、`:1518-1526`（这几种都"包里没有"，就把所有能喝的都记 0）、`collector/drinks.py:9-17`（按回蓝排序）；测试 `decide/tests/test_mage.py:1473`（Sim 的成员是 22 级，`:44`）。

场景（Sim：28 级，和线上一样；包没读到过；包里只有它自己造的水，别的都回"包里没有"）：28 级能喝的按回蓝排序是 Sweet Nectar、Conjured Spring Water（都要 25 级）、Melon Juice、Conjured Purified Water……前 3 种里没有它自己造的 Purified（Conjure Water 3 级；如果还是 2 级，造的 Fresh Water 排第 6）。第 1 轮 `use_item` Sweet Nectar，fallback 是 Conjured Spring Water 和 Melon Juice，全被拒；`water_zero` 把 8 种能喝的全记 0；第 2 轮走 `rest/conjure`，花 180 蓝造水。包里有水却去造，造完还会接着多造（新问题 3）。现有测试用 22 级，前 3 种碰巧包括 Purified，所以能通过。

什么时候走这条路：线上采集器现在写的 `bags` 没有 `drinks`（`data\guards\Owenfrost.json` 里是 `{"free": 5, "total": 54, "level": "ok", "age_s": 47.0}`），`bag_read` 返回 None。如果只重启守护、不重启采集器，法师每次回蓝都走这条路；采集器重启后、第一次读到包之前也是。

修法：没读到包时，先试这一级 Conjure Water 造的水（`conjure_makes(c, c.spell(CONJURE))[0]`），再试最好的两种。部署说明写上采集器要一起重启。回蓝的测试改用 28 级。

### 3.【建议修】回蓝时多造水，把蓝花到只剩 3% 才开始喝（已确认）

位置：`decide/trees/mage.py:1390-1394`（`rest_conjure_more`：只要付得起、不到 12 瓶就接着造）、`:1424`（这一行排在 `drink` 前面）、`:1539`（回蓝中造水一被受理就打开 `conjure_more`）；`test_no_water_conjures_then_more_then_drinks`（`test_mage.py:1435`）把这个行为固定成了预期。

场景（Sim）：蓝 35%（595/1701）、包里没水。Conjure Water 3 级（180）时造 3 次，剩 55 蓝（3%）才喝第一口；2 级（105）时造 5 次，剩 70 蓝（4%）。这次回满要的只是 2 瓶 Purified（从 415 回到 1701 要 1286，两瓶是 1670）或 3 瓶 Fresh。多出的 2–4 次读条让回蓝多 7–14 秒；这段时间加上第一口水的前几秒，法师只有 3–4% 的蓝。巡逻怪这时过来，它付得起的只有一次冰霜新星（55），一个输出技能都放不了。Supervisor 说"造水本身也要蓝，蓝太少时先坐下回"，又说"免得在副本里落单被巡逻怪单独抓到"；在蓝最低的时候把份额造完，和这两句的方向相反。给牧师和骑士的份，`restock` 在蓝 ≥ 90% 时本来就会补。

修法：回蓝里只造这次回满要的瓶数（`ceil((max − cur) / 这种水的回蓝)`，`collector/drinks.py` 里有回蓝数），份额留给 `restock`。或者要求多造时蓝 ≥ 一个下限（例如够一次冰霜新星加一次输出）。

### 4.【建议修】魔杖够不着时只站着，不上前（已确认）

位置：`decide/trees/mage.py:1492-1503`（`c5_wand`：`out_of_range` 时返回 HOLD）、`:611-617`（`hit()` 对付得起的技能会上前）、`:555`（`step_in_spot`，28 码以内）。

场景（Sim）：A 在 33 码外，法师蓝 40。6 轮都是 `C5_wand` HOLD，没有任何动作，只有一行 `mana_short`（`wand: out_of_range`）。蓝 60 时（Scorch / Frostbolt 50 付得起，射程 30），同样的站位 `C4_nuke` 会上前（`test_what_it_can_pay_out_of_range_it_steps_in`）。蓝越少反而越不动。魔杖射程 30 码，`step_in_spot` 找的是 28 码以内的真实点，正好够。冰环后撤点、保命点都可能让法师离目标 30 码以上，这时它会一直站到蓝够放一个技能。

修法：`state == "out_of_range"` 时调用 `step_in_spot(c, x)` 上前（规则名可以叫 `C5_wand/step_in`，写 spotlog），找不到点再站着。Supervisor 的"没有就站着等"说的是没有魔杖的情况。

### 5.【小问题】执行器挡住的水被当成"没水"，于是去造水（已确认）

位置：`decide/trees/mage.py:1426-1428`（`drink` 行看 `drink_choice` 是否为空，`conjure` 行接在它后面）、`:1256-1263`（`drink_choice` 按 `item_ready` 过滤）、`decide/execute.py:367`（"包里没有"和冷却以外的拒绝：这个物品 300 秒内不再试）。

场景（Sim）：包里读到 4 瓶 Purified、蓝 35%，服务器回 "ERR you can't do that while swimming"。第 1 轮喝水被拒，Purified 被挡 300 秒；`drink_choice` 为空，第 2 轮按"没水"造水，接着多造，3 次读条花掉 540 蓝。造水的 `makes` 解除了阻挡，第 11 轮再喝又被拒，这时只剩 55 蓝，`rest_regen` 记着"水 10 瓶"。触发条件少见（深水里、服务器别的拒绝），但结果是把蓝花在造暂时喝不了的水上。

修法：`conjure` 行改成只在确实没水时成立（`stock(c) == 0`，而且没有不知道数量的种类）；有水但被执行器挡住时走 `regen` 站着等，日志写原因。

### 6.【小问题】出发前的等待被一轮读不到清掉（已确认）

位置：`longmove/engine.py:1015-1020`（数据不新鲜）、`:1039-1053`（读不到）、`:1055-1056`（恢复时 `_resumed` 清空 `self.wait`）、`:1118-1126`。

场景（longmove 测试的 World）：Owenfrost 蓝 25%，`rest_start` 在等。Owenblade 有一轮 `life: unreadable`（look 超时），`wait` 变成 `unread`；下一轮读到了，`_resumed` 把等待清空，同一轮就发了 `move_to`，这时法师还是 25%。线上 longmove 日志里 198 次出发出现过 13 次 `unread` 等待。战后休息 `rest` 也有同样的行为，那是 base 里就有的，不在这次范围；新加的 `rest_start` 照搬了这个模式。

修法：读不到或数据不新鲜结束后，如果之前在 `rest_start`（可以连 `rest` 一起），恢复原来的 `wait` 和 `rest_since`；或者每轮重新判断 `_mage_low`。

### 7.【小问题】复查中被接手时，作废的判断算上了对任何怪的视线拒绝（已确认）

位置：`decide/trees/mage.py:463-467`（`any(refused_since(c, mid, since) for mid in memory["los"])`）；对比 `:893-917`（`watch_there` 只看 `fight_targets`）。

场景（Sim，用 `WalkOffSight.setup`）：在 (-15,0) 判定看得到 A（目标），复查开始。下一轮对另一只怪 Z 的施法（例如变羊）因视线被拒；再下一轮别的移动接手（保命、上前）。`walk_off_end` 以"在那里施法被视线挡住"作废 (-15,0)，加进 `save_void`；可是法师一直看得到 A，对 A 一次都没被拒。同样的情况 `watch_there` 不会作废（`sight_now` 返回 "target"）。群体模式里，冰环后撤之后紧接着就是变羊，羊的候选常在别处。

修法：只数正在打的怪的拒绝：`any(refused_since(c, x["id"], since) for x in fight_targets(c))`。

### 8.【小问题】`rest_regen` 行在包满、技能没就绪时写的原因不对（已确认）

位置：`decide/trees/mage.py:1402-1413`（`rest_regen` 只在第一次写一行，内容是蓝和 Conjure Water 的蓝耗）、`heal-guard-app/renderer/renderer.js:416`（`known` 为真就写"蓝 N 不够造水"）。

场景（Sim）：包满（`free: 0`）、蓝 595，这一行是 `{"mana": 595, "conjure_cost": 180, "known": true}`，控制台显示"没有水，蓝 595 不够造水（Conjure Water 要 180）"。Conjure Water 刚被执行器标成不可用（例如 2 秒）时，`conjure_cost` 是 null，显示"要 ?"。技能文件关掉 Conjure Water 时也写"蓝不够"。这一行每次回蓝只写一次，原因变了也不再写。

修法：行里带 `why`（`mana` / `bags_full` / `not_ready` / `disabled`），控制台按它写；原因变了再写一行。

### 9.【小问题】测试缺口（我自己的变异，每个只改一处，清掉 `__pycache__`，跑对应的测试模块）

下面这些变异没有让任何测试失败：

- M7：移动、跟随被受理后不清 `wand`（`mage.py:1549`）。效果是走完 3 秒内不会重发 Shoot。
- M10：`bag_room` 把满了 20 瓶的那叠也算有地方（`:1290`）。
- M12：去掉"包没读到过、但自己造过或喝过"的计数起点（`:1242`）。
- M17：喝水没生效不等状态读取就判（`:1348`）。Sim 每轮的 `status_age_s` 都是 0.2，状态读取晚到的情况没有测。
- M24：复查期间"记录不知道"的一轮把连续看不到的计数清零（`:907`）。文档写了"不算也不清零"，没有测试管。
- M26：`main_walking` 去掉"主力速度 ≥ 1.5 码/秒"（`:1216`）。测试里 module 2 的 travelling 状态已经盖住了。
- M27：光环没了以后不清 `rest_go`（`:1355`）。
- M31：`restock` 去掉"离主力 5 码内"（`:1442`）。主力站在 20 码外时法师会停下跟随去造水，没有测试。

M4（`>=` 改 `>`）和 M18（满蓝线 100 改 99）是边界，M35（`mana_short` 不看 usable）和 E1（出发前不看 phase）是等价的，不算缺口。另外，新问题 2 说明回蓝测试用 22 级的法师会得出和线上 28 级不同的结果。

### 10.【小问题】起因的数字和日志对不上

位置：`decide/trees/mage.py:129`、`decide/README.md:236, 263`、`决策树/Owenfrost-法师-决策树.md:98`、两处提交说明。

这些地方都写"11:16–11:36 UTC，30 轮 not enough power，每轮试 Fire Blast / Scorch / Fireball / Frostbolt"。我只读查看了 `logs\decide_Owenfrost.jsonl`：11:16–11:36 之间带 "not enough power" 的动作行有 45 行（45 个不同的 src），全部在 11:30:43–11:33:27 之间；其中 39 行全部被拒，6 行最后一个技能被受理。被拒的尝试 107 次，这一项对得上。第一行试的是 Scorch / Fireball / Frostbolt，Fire Blast 当时在冷却。把时间和轮数改成实际的数字。

## 核对过的内容

- 测试（`$env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s <dir>/tests -t .`，先清 `__pycache__`）：decide 623 个 OK，longmove 270 个 OK，common 96 个 OK，collector 147 个 OK。
- 控制台：`node test\check.js`（在 heal-guard-app 下）：115638 passed，0 failed（49120 行实战日志，0 行没有格式）。比提交说明里的 113725 多，因为实战日志在变长。
- 行尾：加不加 `--ignore-cr-at-eol`，`--shortstat` 都是 21 个文件 +1506/−114。逐个文件数过两个版本：`decide/trees/mage.py` CRLF 1105 → 1604、纯 LF 0；`decide/README.md` CRLF 456 → 473；`decide/skills/Owenfrost.json` CRLF 209 → 223；`决策树/通用-决策流程.md` 两个版本都是 242 CRLF + 40 LF，没有新的混用；其余文件全是 LF。
- 变异：一共 36 个，24 个被杀死，12 个存活（见新问题 9）。被杀死的覆盖了第一部分上一轮存活的 4 个和 `path_fight` 的两处，以及第二部分回蓝的开始 / 结束 / 锁存、蓝耗和上前、魔杖的重发 / 走路 / 没有魔杖、备水的条件、执行器的 `makes`、pairing 里的 Shoot、longmove 等法师和 `resume` 的字段、采集器的累加。作者报告的 47/47 我没有逐个重跑。每次都原样恢复，最后 `git status` 是干净的。
- 模拟（从 stdin 跑 Python，用 test_mage 的 Sim 和 test_engine 的 World，不写仓库文件）：
  - 第二个动作：回蓝流程开和关 `second_action`，动作序列一样；`stop_follow` 之后的喝水和造水分别被 pairing 拒绝（`nothing`、`moving_breaks_cast_bar`），记忆复原，水的计数没有重复记。Shoot 和移动不配对（测试覆盖）。
  - 演练模式：造水不扣蓝，造到 12 瓶停；喝水没有光环，按 4、8、16 秒退避，不会每轮都发。
  - 喝水没生效：按 4、8、16、32 秒退避，每次计数减 1，减到 0 就换下一种或去造。
  - 备水：主力站着、法师满蓝、0 瓶时，90 秒里 6 次"停跟随 → 造水 → 跟随"，一共 18 个动作，到 12 瓶就停。次数有上限；每次造完都重发跟随，可以考虑主力站着时连着造完再跟。
  - 跟随：回蓝期间 `rest` 组总有一行返回（`regen` 兜底），不会跟随。`rest_go` 放掉那口水后下一轮就跟随，光环没了才清锁，所以不会马上又开始回蓝。T_travel 和撤退都在战斗里，回蓝在进战斗时以 `combat` 结束，喝水的计时也一起清掉。
  - `hit()` 的上前：按真实蓝耗，最便宜的是 Frostbolt（50，30 码），只付得起它时走到 28 码以内就够得着，不会在点之间来回走。
- 只读查看实战数据：`data\guards\Owenfrost.json`（28 级，蓝 1701，`bags` 没有 `drinks`）；`logs\decide_Owenfrost.jsonl`（新问题 10 的数字；07:27 以后的 started 行里技能名从 21 个变成 25 个，Scorch 已经学会，说明 05:50 审计之后训练过，Conjure Water 是 2 级还是 3 级没法从日志确认，所以新问题 2、3 两种等级都算了）；`logs\longmove.jsonl`（198 次出发、13 次 `unread` 等待）。线上跑的是 main，这次改动还没有实战数据。
- 没有核实、上线后要看的：Shoot 一次是否连射，每 3 秒重发会不会打断节奏；技能书 `power` 字段的实际取值（`pays` 对 None 和 "mana" 以外的值一律放行，等于不检查）；inventory 回复里物品字段是不是 `name` / `count`（`collector/drinks.py:27-37`，没有 `count` 时按 1 瓶算）；每个被受理的 Shoot 都会开 1.5 秒公共冷却（`learn_common`），蓝回来后的第一个技能最多晚 1.5 秒。

<details>
<summary>文件清单</summary>

- `decide/trees/mage.py`：复查按轮判断、`path_fight`、接手时作废和 `end`；回蓝规则表 `REST`、`rest_update`、`restock`、水的计数、`pays` / `top`、`nuke_options`、`C5_wand`、`mana_learn`。
- `decide/trees/spotlog.py`：新的 `end()`。
- `decide/trees/shared.py`：`b_follow(drink_hold=False)`。
- `decide/execute.py`：施法动作的 `makes`。
- `decide/pairing.py`：`BAR_NAMES` 加 Conjure Water、Shoot。
- `decide/skills.py`、`decide/skills/Owenfrost.json`：启用 Conjure Water（`makes` / `count`）和 Shoot（`use: wand`）。
- `collector/drinks.py`（新）、`collector/runner.py`：读包时记下每种水的瓶数。
- `longmove/engine.py`、`longmove/config.py`：战后和出发前等法师（`rest_start`、`rest_mage_mana_pct`、`mage`）。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：新节点名、回蓝行、少退和 travel hold 的文字。
- 测试：`decide/tests/test_mage.py`（DryMana、Rest，以及冰环后撤的新用例）、`longmove/tests/test_engine.py`（MageRest）、`collector/tests/test_runner.py`。
- 文档：`decide/README.md`、`决策树/Owenfrost-法师-决策树.md`、`决策树/通用-决策流程.md`、`longmove/README.md`、`collector/README.md`。

完整改动：`git diff --ignore-cr-at-eol d1d4545 74589f3`。

</details>

结论：NEEDS_CHANGES
