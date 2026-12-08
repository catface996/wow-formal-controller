# 复审：法师回蓝（喝水 / 造水 / 魔杖）的修复

- 分支 mage-mana（worktree `C:\Users\Administrator\Desktop\wow-mage-mana`）：74589f3（初版）→ 736f0d5（只加了设计文档 `docs/design-water-handoff-20261208.md`，不在这次范围）→ 514f752（按初审修复）
- 修复范围 `git diff 736f0d5 514f752`：12 个文件，+525/−64（含提交进来的初审文件）；回归看整体 `git diff d1d4545 514f752 -- . ':!docs'`：22 个文件，+1973/−120。两段加不加 `--ignore-cr-at-eol`，`--shortstat` 都一样。
- 规则：Supervisor 替用户定，2026-12-08，msg_d1a875f0464e（"法师回蓝：脱战时蓝低于 40% 就喝水……喝水时等喝满或进入战斗再停。战斗中蓝不够放任何法术时……有魔杖就 Shoot，没有就站着等……法师造水时多造一些，给牧师和骑士也备一份。"）和 msg_91055706efa4（"longmove 出发前和打完架以后，也等法师喝水。手动走的时候，法师留在原地喝。但主力离开 40 码以上、法师的蓝已经到 70% 以上时，就停下不喝了，去跟上，免得在副本里落单被巡逻怪单独抓到。"）
- 初审：`reviews/review-mage-mana-20261208.md`（NEEDS_CHANGES，10 条）；每条怎么处理的写在 `git show -s 514f752`

## 概要

初审的 10 条都处理了：9 条已修，第 9 条（测试缺口）部分修了。必须修的那条修对了：longmove 开始等法师以后，等到它的蓝 ≥ `rest_mage_full_pct`（95）或到 `rest_max_s`，两口水之间那一轮不再放行。三条建议修都按初审的修法做了，多造水用的是第二种修法（造完要留下冰霜新星加最便宜输出的蓝）。

需要注意：新加的锁存 `mage_wait` 在休息被下一场战斗打断、或到了 `rest_max_s` 时不清（`longmove/engine.py:1228`；新问题 1，已确认）。下一次战后休息时法师只要在 40%–94%，longmove 就以"Owenfrost 喝水中（蓝 50%，等到 95%）"让全队站着，而法师守护在 40% 以上不会开始回蓝，模拟里站满了 120 秒。另外，采集器是旧的时候（包裹记录没有 `drinks`，线上现在就是），守护 15 分钟后会忘掉自己造的水，之后每次回蓝都重新造（新问题 2，第一轮就有）。没有新的必须修。

<details>
<summary>问题清单（3）</summary>

1. **longmove 的 `mage_wait` 不清**（建议修）：一次休息开始时、被战斗打断时、结束时都清掉 `mage_wait`；补一个"等法师时被一场战斗打断，打完法师 50%、不喝水，不为它等"的测试。
2. **旧采集器下忘掉自己造的水**（小问题）：照部署说明一起重启采集器；守护在包裹记录没有 `drinks` 时写一行提示，或者包没读到过时不按 900 秒删造水和喝水的记录。
3. **测试缺口**（小问题）：给 N2、N5、N6、N9/N10、N14、N18、N23 和初审剩下的 M7（移动、跟随）、M10（满 20 瓶那叠）补测试。

</details>

## 初审问题的处理

| # | 初审问题 | 状态 | 依据 |
|---|---|---|---|
| 1 | longmove 在两口水之间放行（必须修） | 已修，但锁存不清（新问题 1） | `_mage_low`（`longmove/engine.py:1210-1229`）：`mage_wait` 为真、蓝 < `rest_mage_full_pct`（`longmove/config.py:39`，95）时照等；法师在战斗中、被打、不在时不等，进战斗照旧让给战斗。`test_between_two_drinks_it_keeps_waiting`（`longmove/tests/test_engine.py:804`）出发前和战后各走一遍初审写的 45 → 55 → 56（没光环）→ 60 → 80 → 90（没光环），期间不发 `move_to`，96% 以后才走。去掉滞回（N1）或把线改成 57（N3）都会让它失败；锁存永远不清（N2）不会，见新问题 1。 |
| 2 | 没读到包时不试自己造的水（建议修） | 已修 | `drink_choice`（`decide/trees/mage.py:1260-1272`）先放它会的各级 Conjure Water 造的水（高等级在前，`:1270`），再放表里最好的，取前 3 种。Rest 的用例改成 28 级；`test_bags_never_read_one_round_of_tries_then_conjure`（`decide/tests/test_mage.py:1523`）现在要求 (Purified, [Fresh, Sweet Nectar])，另有 `test_bags_never_read_its_own_water_is_drunk`（`:1532`）。去掉"自己的水在前"（N20）或改成低等级在前（N21）都有两个测试失败。提交说明和 README 写了部署时采集器要一起重启；线上 `data\guards\Owenfrost.json`（15:46）里法师的 `bags` 仍没有 `drinks`，这一步确实需要（另见新问题 2）。 |
| 3 | 回蓝时多造水把蓝花光（建议修） | 已修（初审的第二种修法） | `rest_conjure_more`（`mage.py:1407-1418`）造完要剩 `conjure_reserve`（`:1421-1427`：技能书里冰霜新星加最便宜输出的蓝耗，查不到用 105）。35%（595）时造 2 次、剩 235 才喝（`test_no_water_conjures_then_more_then_drinks`，`test_mage.py:1484`）；去掉下限（N8）或不算冰霜新星（N11）都失败。下限跟着技能书变：按测试书的 105，从 39%（663）会造 3 次、剩 123（7%）才喝（模拟），这是初审给的那个下限。测试书里冰霜新星 55 + Frostbolt 50 正好等于缺省的 105，所以"只用缺省值"（N9）、"取最贵的输出"（N10）都不会失败，见新问题 3。 |
| 4 | 魔杖够不着时不上前（建议修） | 已修 | `c5_wand` 在 `out_of_range` 时调用 `wand_step_in`（`mage.py:1565-1566`、`:1526-1537`）：`step_in_spot` 找离怪 28 码内的真实点，站位日志规则名 `C5_wand/step_in`；没有点就 HOLD，fallback 写 `stay`（控制台"原地不动"）。`test_the_wand_steps_in_when_out_of_reach`（`test_mage.py:1334`）；去掉上前（N12）就失败。模拟：怪在 33 码、蓝 40，第 1 轮走到 (5,0,0)（离怪 28 码），第 2 轮开始 Shoot，之后每 3 秒一次，不来回走。 |
| 5 | 执行器挡住的水被当成没水（小问题） | 已修 | `water_held`（`mage.py:1275-1280`）：记得身上有水，或包没读到过、还有没被排除的，`conjure` 行（`rest_can_conjure`，`:1430-1433`）就不成立，走 `regen`，原因 `held`。`test_water_held_back_is_not_conjured_over`（`test_mage.py:1537`）用初审的场景（4 瓶 Purified、游泳时被拒）：只站着，只写一行 `held`。N15、N16、N17、N25 都会让它失败；"包没读到过"那一半（N14）没有测试，见新问题 3。 |
| 6 | 一轮读不到就清掉出发前的等待（小问题） | 已修 | `_wait`（`engine.py:1336-1338`）在 `rest` / `rest_start` 中遇到 stale / unread 时存下原来的等待，数据回来后恢复（`:1058-1063`），`rest_since` 不变，所以 `rest_max_s` 照旧算。`test_one_unread_round_does_not_end_the_wait`（`test_engine.py:828`）只测了出发前 + unread（N4 失败）。战后休息（N5）和 stale（N6）没有测试；我用 World 模拟过，两种都接着休息、不发 `move_to`。`:1076` 战斗时清 `rest_saved` 那一行走不到：恢复总在同一轮的暂停判断之前做完（N7 等价）。 |
| 7 | 接手时作废算上了对任何怪的视线拒绝（小问题） | 已修 | 判定时记下 `watch_ids`（`mage.py:963`，当时的 `fight_targets`），复查每轮补上新的目标（`:908-909`）；`walk_off_end` 只数这些怪的拒绝（`:468`）。`test_a_refusal_on_another_mob_does_not_void_on_takeover`（`test_mage.py:816`）；改回数 `memory["los"]` 里所有的怪（N22）就失败。 |
| 8 | `rest_regen` 的原因不对（小问题） | 已修 | `regen_why`（`mage.py:1436-1448`）给出 held / no_spell / not_ready / mana / bags_full，原因变了再写一行（`:1455-1460`）；控制台 `REGEN_WHY`（`heal-guard-app/renderer/renderer.js`），check.js 查了 5 种文字。`test_regen_says_why_and_again_when_it_changes`（`test_mage.py:1547`）走了 mana → bags_full → not_ready；改回只写一行（N19）就失败。`no_spell` 在 Python 里没有测试（N18）。`other` 走不到：`regen` 行只在 `conjure` 不成立时才到，而 `regen_why` 前五个条件都不成立时 `rest_can_conjure` 一定成立。 |
| 9 | 8 个存活的变异（小问题） | 部分 | 原样重跑：M17、M24、M26、M27、M31 和作者的 A12（迟到的光环结束等待）都被新测试杀死；M12 那段计数代码删了，删得对（包没读到过时，喝一口就把自己的水记成 0，下次不再试它）。还剩两处。M7：`test_a_follow_or_a_move_stops_the_wand_it_shoots_again`（`test_mage.py:1347`）只发了 `stop_follow`，把 `move` 或 `follow` 从清 `wand` 的条件（`mage.py:1614`）里去掉都不失败；C5 现在会上前（第 4 条），"走完马上重新 Shoot"是实际会走的路径。M10：`bag_room` 把满 20 瓶的那叠也算有地方（`k > 0`）仍存活；新测试 `test_restock_into_a_stack_not_full_with_no_free_slot`（`:1638`）只测了 5 瓶那叠有地方，没测满 20 瓶、没空格时不造。 |
| 10 | 起因的数字（小问题） | 已修 | `mage.py:129`、`:622`、`:1664` 的注释，`decide/README.md:236, 263`，决策树 5.9a，`DryMana` 的 docstring（`test_mage.py:1227`）都改成 11:30:43–11:33:27、45 轮（39 轮全部被拒）、107 次。我重数了 `logs\decide_Owenfrost.jsonl`：45 行（45 个 src），11:30:43.42–11:33:27.68，39 行全部被拒，107 次 power 拒绝，都对得上。`git grep` 在 reviews、docs 以外找不到 "11:16"、"30 rounds"、"30 轮"。 |

## 新问题

### 1.【建议修】longmove 的 `mage_wait` 在休息被打断或到时后不清，下一次休息法师在 40%–94%、没在喝水也要等（已确认）

位置：`longmove/engine.py:1228`（`mage_wait` 只在 `_mage_low` 里改，此外只有 `start` 的 `:944` 清它）；`:1074-1076`（暂停时清了 `rest_saved`，没清 `mage_wait`）；`:1113-1134`（`rest`、`rest_start` 结束时也不清）。守护那边：`decide/trees/mage.py:1384`（只在蓝 < 40% 或身上有喝水光环时开始回蓝）、`:1483-1497`（不在回蓝时，蓝 ≥ 90% 就 `restock` 造水）。

场景（longmove 测试的 World，从 stdin 跑）：战后休息在等法师（30%），两口水之间法师 56%、没有光环，`mage_wait` 为真。这时法师被巡逻怪打，进入 `fight` 暂停。暂停期间不调用 `_mage_low`，锁存留着。打完法师 50%、没有光环；calm 之后的休息里 `_mage_low` 看到 `mage_wait` 还在、50 < 95，写"休息：Owenfrost 喝水中（蓝 50%，等到 95%）"，一直等到 `rest_max_s`：120 秒后才发 `move_to`，`resume` 行是 `still_low: ["Owenfrost 喝水中（蓝 50%，等到 95%）"]`、`mage_drinking: false`。到时结束的休息也一样：出发前休息在法师 70%、还在喝时到了 `rest_max_s`（模拟用 20 秒），队伍出发，锁存留着；下一场战斗后法师 65%，又以"喝水中"等它。

线上的法师守护在 50%、65% 时不开始回蓝，只跟着主力站着。就算 120 秒内自然回到 90% 以上，只要水不到 12 瓶、主力站着，它就会 `restock` 造一次水（180 蓝，约 11%），蓝又回到 95% 以下（很可能），所以这种等待多半站满 120 秒。法师不会因此掉队，但全队白站，控制台还说法师在喝水，超出了"等法师喝水"的意思。实战 longmove 日志里 106 次战斗结束，休息被下一场战斗打断 1 次、到 `rest_max_s` 0 次。加了等法师以后休息会更长（要喝两口水），次数会多一些，但仍不常见。`test_between_two_drinks_it_keeps_waiting` 每遍都用新的 Walker，没有"一次休息结束后的下一次休息"；把锁存改成永远不清（N2），所有测试照样通过。

修法：一次休息开始时清掉 `mage_wait`（`:1112` 设 `("rest", ...)` 的地方；`start` 已经清了），暂停时（`:1075` 旁边）和休息结束时（设 `rested` 的地方、`rest_start` 的 `_resumed`）也清。补上问题清单里那个测试，它也会杀死 N2。

### 2.【小问题】旧采集器下，15 分钟后守护忘掉自己造的水，每次回蓝都重新造（已确认；第一轮就有）

位置：`decide/trees/mage.py:1225-1233`（`bag_read`：记录里没有 `drinks` 就当包没读到过）、`:1236-1252`（`water`：这时的基数是"包里没有"那一刻的 0，再加 `water_log`）、`:146` 和 `:1616`（`water_log` 只留 `WATER_LOG_S` 900 秒）。

场景（Sim，包裹记录是旧采集器的格式 `{"free": 5, "total": 54, "level": "ok", "age_s": 10}`，没有 `drinks`）：第一次回蓝先试 3 种水，都回"包里没有"，于是能喝的全部记 0，接着造了 3 次水，记进 `water_log`。1000 秒后蓝又低于 40%：900 秒前的记录已经删了，Purified 又算 0，`water_held` 为假，`drink_choice` 为空，它走 `conjure` 再造，而包里还有上次造的水。每次相隔 15 分钟以上的回蓝都多花一次 180 蓝和 3 秒读条。如果旧记录里 `free` 是 0，`bag_room` 按 0 瓶判断没有地方，它会以 `bags_full` 站着回蓝，不喝包里的水。

线上 `data\guards\Owenfrost.json`（15:46）里法师的 `bags` 还是旧格式。提交说明和 README 写了部署时采集器要和守护一起重启，照做的话只有启动后第一次读包之前会走这条路，所以算小问题。

修法：照部署说明做；守护在包裹记录没有 `drinks` 时写一行提示，控制台能看出采集器是旧的。或者包没读到过时，"包里没有"之后的造水、喝水记录不按 900 秒删。

### 3.【小问题】测试缺口（我自己的变异，每个只改一处，先清 `__pycache__`，跑整个 decide 或 longmove 测试）

下面这些变异没有让任何测试失败：

- N2：`mage_wait` 永远不清（`engine.py:1228` 改成 `= True`）。见新问题 1。
- N5、N6：`_wait` 只为 `rest_start` 存下等待，或只在 unread 时存（`engine.py:1337`）。战后休息、数据不新鲜都没有测试；现在的代码两种都对（见表格第 6 行）。
- N9、N10：`conjure_reserve` 不看技能书（总用 105），或取最贵的输出。测试书冰霜新星 55 + Frostbolt 50 正好是 105；取最贵的 Fireball 95 时下限是 150，35% 的用例结果也一样。
- N14：`water_held` 去掉"包没读到过、还有没排除的"那一半（`mage.py:1280`）。
- N18：`regen_why` 把 `no_spell` 写成 `mana`（`mage.py:1443`）。check.js 只查了控制台文字。
- N23：复查期间不补新目标的 id（`mage.py:909`）。坦克换目标以后，对新目标的视线拒绝在接手时不算。
- 初审的 M7（移动、跟随）和 M10（满 20 瓶那叠），见表格第 9 行。

N7（`engine.py:1076` 走不到）、N13（没找到点时返回 None，下面的 C6_nothing 一样 HOLD）、N24（判定时不记 id，下一轮复查会补上；只有那一轮 C3 没跑时才不同）是等价或接近等价的，不算缺口。

## 核对过的内容

- 测试（`$env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s <dir>/tests -t .`，先清 `__pycache__`）：decide 636 个 OK，longmove 272 个 OK，common 96 个 OK，collector 147 个 OK，和提交说明一致。
- 控制台：`node test\check.js`（在 heal-guard-app 下）：121403 passed，0 failed（51567 行实战日志，0 行没有格式）。比提交说明的 120123 多，因为实战日志在变长。
- 行尾：两段范围加不加 `--ignore-cr-at-eol`，`--shortstat` 一样（12 个文件 +525/−64；22 个文件 +1973/−120）。逐个文件数过 d1d4545、736f0d5、514f752 三个版本：`decide/trees/mage.py` CRLF 1105 → 1604 → 1669、纯 LF 0；`decide/README.md` CRLF 456 → 473 → 473；`decide/skills/Owenfrost.json` CRLF 209 → 223 → 223；`决策树/通用-决策流程.md` 三个版本都是 242 CRLF + 40 LF，这次没改；其余文件（包括 test_mage.py 1696 行、engine.py 2734 行、renderer.js 1039 行、提交进来的初审文件 180 行）全是 LF。
- 变异：初审第 9 条的 8 个按原样重跑（M12 的代码已删），加上 M7、M10 各两个变体，共 12 次：9 个杀死，3 个存活（M7 去掉 move、M7 只留 stop_follow、M10 原样）。新代码上我自己跑了 25 个（N1–N25）：14 个杀死，11 个存活（见新问题 3，其中 3 个等价）。一共 37 次。作者报告的 15/15 和 61/61 没有逐个重跑。每次都原样恢复，最后 `git status` 是干净的（这份审查文件除外）。
- 模拟（从 stdin 跑 Python，用 test_mage 的 Sim 和 test_engine 的 World，不写仓库文件）：
  - longmove：新问题 1 的两个场景；战后休息中有一轮 unread、一轮 stale：事件依次是 wait（unread / stale）→ resume → wait rest，之后接着等法师，不发 `move_to`。
  - 95 和守护的 100：一口水在 95%–99% 结束、没有光环时，longmove 放行，守护还在回蓝，会再喝一口，满了才跟上。只差最后几个百分点，主力多半走不出 `group_yd` 30 码（很可能；没有量过喝水的回蓝节奏）。
  - 魔杖上前、39% 造水 3 次剩 123、旧采集器忘掉水：数字写在表格第 3、4 行和新问题 2。
- 只读查看实战数据：`data\guards\Owenfrost.json`（15:46，28 级，The Deadmines，`bags` 是 `{"free": 5, "total": 54, "level": "ok", "age_s": 74.3}`，没有 `drinks`）；`logs\decide_Owenfrost.jsonl`（表格第 10 行的数字）；`logs\longmove.jsonl`（106 次战斗结束，1 次休息被打断，0 次到 `rest_max_s`）。线上跑的是 main，这次改动还没有实战数据。

结论：APPROVED
