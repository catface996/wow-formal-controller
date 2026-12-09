# loot+ 设计复审：修改轮之后（1f515ec..64c2583）

复审对象是 `git diff 1f515ec 64c2583`，只改了 `docs/design-loot-plus-20261209.md`：4eb32f3 按上一轮审查（review-lootplus-design-20261209）的 20 条和"必改"改写正文，64c2583 并入 Supervisor msg_14ef9eec177f 的 5 点（11.6）。上一轮的大部分意见在正文里真正改到了，不只是对照表：停止分成 A / B 两类，pace 挡住的调用留到下一个 tick，记录加了 corpse_view 和 corpse_request.json，清理按售价分档并带 purpose，5.5 有了 upgrade / spare / for_sale / unsure / manual，采集器新读数共用一个跳过集合，日志统一用 `loot` 作判别键。剩下的问题出在新规则互相咬合的地方。代码行号按 wow-formal-control 当前工作树（44402d1）；没有改设计和代码，没有调游戏、`events` 和 8771 / 8772。

Watch for：陪走改成每步 10 码后，主力每 3 秒有约 1.6 秒站在分步点上，Y2 (b) 却拿"离尸体"判断"停在目标外"，两份记录就成立，loot+ 会在第一步走完时对自己让位（中，confirmed）。2.2 说 loot+"从不在调用里等"，但 `Live.call` 自己会重发：回答丢了的 move_to 在退避中会在 `_pace` 里睡 3 秒，再按旧 view 发一次，1.5 秒预算只在调用之前查（中，confirmed）。Y4 没要求 M 之前看到过 can，第一拾取人又不看 can，尸体上只有别人的任务物品时，第一个 tick 就会判成"别人手动捡了"（中，likely）。FFA 下剩余物品里有已知蓝色拾取绑定时，5.2 只说不为它派人；可为了任务份额派去的"之后的人"一 loot，也会把它一起捡走，11.4 的上限从这里漏掉（中，likely）。

**Verdict**: NEEDS_CHANGES

## High-level view

两条高改完后，漏洞留在 `Live` 内部：move_to 在 `RETRY_TOOLS` 里，回答丢了会重发，重发前的 `_pace` 在退避中会睡；一次调用最长要等 5 秒客户端超时，而预算只在发之前查。destroy 和它前面的核对读数在退避中也做不到"同一个 tick 紧接着发"。

10 码分步陪走（11.6 第 2 点）和 4eb32f3 写的 Y2 (b) 冲突，Y2 (b) 要改成对这一步的点来判断。拾取的人照旧直线走到尸体，主力在分步点上等，两人每个循环拉开约 10 码，超过 10 码 Owenheal / Owenfrost 的守护就会重发 follow。8.1 的分步点试验在 1a 演练里走不出任何一步。"最坏约 3 秒"按 travel.py 的速度窗口算接近 5 秒，决定不变，但 Supervisor 应该知道这个数。

corpse_view 已经把"这一轮没看"和"没有了"分开，缺的是"之前看到过"这个基线：第一拾取人应从看到 can 的人里选，Y4 只认"看到过 can、现在没有了"。"尸体不见了"在附近没人有 corpse_view 的轮次也会空成立。

11.4 的上限在 loot_assign / loot_roll 和"为蓝色物品派第二个人"两条路上封住了，漏在 FFA 的"之后的人"：剩余物品里有蓝色拾取绑定的尸体，谁再 loot 都会把它带走。

清理部分已经能照正文写成确定的纯函数（A3 表和 A2 包的售价我对过 orca 缓存）。还要定三件事：之后的人腾格子时 purpose 什么时候算 `quest`；bags_full 第 2 条的"第一拾取人"应该是"回 bags_full 的人"；便宜档按单价还是按整叠排序，请 Supervisor 确认。

5.5 的分配规则基本确定，12.2 的第 4–7、10、11 条都可以接受，只补三处小空：三人以上的平局组、浮点相等、装备绑定后缀对照的人不是候选人时怎么办。master_loot 的名字带不带后缀没验证过，要放进第三阶段的试验。

长途移动委托时，walker 的 calm 是 3 秒、loot+ 是 5 秒，3.2 哪几条适用于方式 2 没写；walker 等 loot+ 时自己的暂停分支照旧会停主力，3.3 里"longmove 打断拾取时不停人"那句不准。退出时的停人要排在 walker 的停止之后、flush 之前。Y3 的守护动作历史每 tick 读一次只有最新一轮的文件，会漏轮。7.1 / 7.2 的日志和控制台改法和 `renderer.js:813`、`check.js:152-160` 对得上，只缺分步陪走的日志行。第 6 节合计按表重算是 6,095 次/天，和正文一致，但没算分步陪走多出来的 move_to。

<details>
<summary>Issues (15)</summary>

1. **`Live.call` 的重发在退避中睡**（中，confirmed）：设计 0 节第 1 条（doc:10）、2.2（doc:50-52）、5.4 第 4 步（doc:354）、第 6 节"峰值"（doc:427）；`longmove/live.py:593-628`（`_send`）、`:602`（每次发送前 `_pace`，重发也是）、`:540-547`、`:56`（`RETRY_TOOLS` 含 move_to）、`:361`（客户端超时 5 秒）。场景：退避中 loot+ 给 Owenheal 发 move_to，碰上 502 / 断线，5 秒后才知道回答丢了，`_pace` 睡 3 秒，再按 tick 开始时的 view 重发；这期间开打，旧命令照样发出去，tick 拖 10 秒以上。另外 destroy 和它前面的核对读数在退避中隔不到 pace_s，"同一个 tick 紧接着发"做不到。改法：loot+ 用一个不重发、不等的调用（例如 `Live.call(..., resend=False)`，或者传 `cancelled` 让 `_pace` 遇到要等就抛"not sent"），回答丢了就算这次失败，下一个 tick 按新记录重新判断；"一个 tick 不超过约 1.5 秒"改成"1.5 秒加最多一次调用"；退避中不清理（skip `backoff`）；测试：退避开着、第一次 move_to 抛 OSError，tick 不 sleep、不重发。
2. **分步陪走触发 Y2 (b)，loot+ 对自己让位**（中，confirmed）：设计 3.4（doc:107，陪走时目标点是尸体）、Y2 (b)（doc:112）、3.7（doc:174）、12.2 第 11 条。场景：尸体离主力 30 码，第 1 步 10 码约 1.4 秒走完，主力在分步点站到 3 秒补发；第 2、3 份记录他都在分步点上，两份之间移动 < 0.5 码、离尸体 20 码 > 4 码，Y2 (b) 成立，这一轮按 A 类停，30 秒不开自动轮。凡是要走两步以上的陪走都会这样，退避中站得更久。服务器绕障碍时"比上一份远 ≥ 2 码"也会误判。改法：Y2 (b) / Y3 (b) 对这条 move_to 的点判断（陪走时是分步点）；"停在目标外"只在预计走到的时间（距离 ÷ 7 码/秒 + 1 秒）过了、离这个点仍 > `reach_yd`、loot+ 也还没发下一步时才算；测试"30 码陪走三步不触发 Y2"。
3. **Y4 和第一拾取人缺"看到过 can"的基线**（中，likely）：设计 5.2 第一拾取人第 3 条（doc:252）、3.6 筛选（doc:163）、Y4（doc:114）；loot 工具说明（"can:['loot'] only while it holds money or an item you can take now"）。场景：一只不掉钱的野兽，尸体上只有 Owenheal / Owenfrost 的任务物品；筛选因为他们看到 can 把尸体放进计划，第一拾取人按"最近的坦克 / 骑士 / 盗贼"选了 Owentank，他看到的是没有 can；第一个 tick Y4 就成立，停这一轮，120 秒不开自动轮。改法：第一拾取人从最近一份 corpse_view 记录里看到这具尸体 can 的人里选（有 loot_owner 的第 1 条不变）；Y4 只认"M 在之前的 corpse_view 记录里看到过 can，现在没有 can 或 looted，而 loot+ 没让任何人对它调 loot"；加测试。
4. **蓝色拾取绑定经"之后的人"漏过 11.4**（中，likely）：设计 5.2（doc:254-255）、5.3 bags_full 第 3 条（doc:270）、11.4；loot 工具说明（loot "takes its money and all items that fit into your bags"，remaining "still lootable later"）。场景：Owentank 当第一拾取人，快照说 2 格、实际 1 格，钱和他那份拿了，一枚蓝色拾取绑定戒指以 bags_full 留在尸体上；Owenheal 看到 can（他的 Murloc Head），按"之后的人"被派去，一 loot 把头和戒指都拿走，戒指绑给了 loot+ 选的人，这正是 5.2 自己说的"等于 11.4 的分配"。剩余里同时有绿色装备和蓝色拾取绑定时，"派空格最多的人去"也一样。改法：已知剩余物品里有蓝色及以上拾取绑定、或品质 / 绑定读不到的尸体，对所有人关闭：不派之后的人、不为其他剩余派人，写 `manual` 并列出放弃的任务份额；加测试；这样会丢掉那具尸体上的任务份额（野外蓝色多是装备绑定，很少见），请 Supervisor 知道。
5. **陪走时拾取人和主力分开，守护的 follow 把人拉回去**（低，likely；11.6 第 2 点的实现风险）：设计 3.7（doc:174，"拾取的人自己仍直接走到尸体"）、2.2（doc:50-51，按人推迟、按调用查预算）；`decide/trees/shared.py:1659`（`b_follow`）、`:53`、`:58`（FOLLOW_MAX_YD 5、REFOLLOW_S 3、FOLLOW_RESEND_YD 10）、`:1298`（守护只在自己发 move 时清 follow 记忆）；`longmove/engine.py:1329-1336`（walker 同一个 tick 给主力和拾取人发同一个点，退避时一起推迟）。场景：Owenheal 直线跑，主力走 10 码后站着，3 秒时两人相距约 11 码，守护认为 follow 还在、已超过 10 码，重发 follow 把他拉回主力，loot+ 下一次补发又把他派出去，来回拉扯，接近 `corpse_s` 12 秒；退避或预算把这一对拆到两个 tick 时也会这样。改法：陪走时拾取人的 move_to 也去主力当前这一步的点（最后一步才是尸体），这一对在 pace 和预算上一起发或一起推迟。
6. **8.1 的分步点试验不够**（低，confirmed）：设计 8.1（doc:534）、7.1。场景：1a 是 `dryrun`，零调用，没有一步真的走出去，"1a 的演练记下每个分步点的 path 情况"拿不到数据；7.1 没有记分步点的日志行；"偏了多"没有判据；第 5 条的拉扯、第 2 条的误判也不在试验里。改法：试验只放在 1b；加一种日志行（例如 `{"loot": "escort"}`：分步点、之后两份记录里主力的位置、主力和拾取人的距离、守护有没有发 follow、有没有触发 Y2）；写明判据（例如超过 20 % 的分步点 3 秒后主力离点 > 3 码就改用轨迹上的点）。
7. **"最坏约 3 秒"偏乐观**（低，confirmed；11.6 第 2 点，提醒 Supervisor）：设计 3.7（doc:176）、10 第 9 条（doc:561）、附录 B（doc:600）、11.6；`common/travel.py:194`（hold 中 2 秒窗口速度 ≥ 1.5 码/秒就刷新 moving_t）、`:232`（站住超过 stop_s 3 秒才放开）、`:177`（站着时被打直接是 fight）。场景：分步刚开始时有人被打，主力还要走约 1.4 秒，站住后 2 秒速度窗口还要约 1 秒才降到 1.5 码/秒以下，再等 3 秒，合计约 5 秒；站在分步点上时被打则立刻 fight，没有延迟。改法：决定不变，把"约 3 秒"改成"最坏约 5 秒，站着时 0 秒"，`escort_hit` 照统计。
8. **第 6 节没算分步陪走**（低，confirmed）：设计第 6 节（doc:408-431）。场景：30 码陪走以前约 2 条 move_to（首发 + 3 秒补发），现在 3 条；第 1、2 行的"陪走 0.2 / 0.5"没变，变化说明里也没提，估计每天多 300 次左右，0.5 % 的结论不变。改法：按分步重算这两行，变化说明里补一句。
9. **方式 2 的开始条件和 walker 的暂停分支**（低，confirmed）：设计 3.1 第 2 条（doc:66-69）、3.3（doc:103）；`longmove/config.py:30`（walker `calm_s` 3）、`longmove/engine.py:1110-1118`（暂停时 walker 结束拾取，并在 travel 不是 released / fight、主力没被打时 `_halt_main`，走 `call_now`）。场景：walker 战后 3 秒就调 `start_run`，loot+ 的 3.2 第 3 条要 5 秒，没写是拒绝（没有对应的原因码）还是等；3.3 说"longmove 在战斗打断拾取时也不停人"，实际 walker 的暂停分支会停主力，方式 2 下 walker 等 loot+ 时这条分支照旧跑；walker 被停止 / abort 时 loot+ 这一轮怎么结束也没写。改法：写明方式 2 适用 3.2 的哪几条（建议第 2、7、8 条，calm 和 travel 以 walker 的判断为准）；3.3 那句改成"walker 在战斗暂停时只停主力，不停拾取人"；"战斗开始那个 tick loot+ 零调用"只数 loot+ 的调用，walker 的 halt 另写测试；walker 停止 / abort 时 loot+ 按 A 类结束。
10. **"尸体不见了"在没人有 corpse_view 的轮次空成立**（低，confirmed）：设计 3.6（doc:157）、7.4。场景：某轮离尸体 ≤ `loot_yd` 的队员都没有 corpse_view（交替撞在一起、或者人都走远了），"所有 corpse_view 为 true 的队员都没看到它"空成立，连续 3 轮就放弃这具；同一段"corpse_view 为 false 不算尸体不见了"是按人说的，整份记录没人符合时两种读法都说得通。改法：只有至少一个离尸体 ≤ `loot_yd`、corpse_view 为 true 的队员时，这一份记录才计数；没有的不计数、也不清零。
11. **purpose、bags_full 第 2 条的主语、便宜档的排序**（低，confirmed）：设计 5.3（doc:266、269）、5.4 分档表（doc:309）、12.2 第 11 条。场景：之后的人只知道"看到 can、需要非空或不知道"，不知道他那份是不是任务物品（can 也可能来自第一拾取人留下的剩余）；按 `quest` 算会为一具只剩灰色物品的尸体删掉 Raptor Hide（208 铜）这类可以卖档的东西。bags_full 第 2 条写"只让第一拾取人自己腾格子"，回 bags_full 的也可能是之后的人。便宜档按单价排，一叠 20 个 Light Leather 2318（每个 15 铜，共 3 银）会排在一个 Fist-sized Spinneret 878（56 铜）前面，和 11.1 第 7 条"金币紧"的理由相反。改法：`quest` 只在掉落表里这个 entry 掉过他需要的物品、或第一拾取人的 remaining 里有他的任务物品时用，"需要"不知道时用 `other`；第 2 条改成"回 bags_full 的那个人"；单价分档不变，档内按单价还是整叠总价排请 Supervisor 确认。
12. **5.5 的三处小空**（低，confirmed；12.2 第 4、5 条）：设计 5.5 第 4 条（doc:381）、第 7 条（doc:388）。场景：布甲五个人都是候选人，"两人的提升之差"没说三人以上怎么分组；"完全相等"在浮点上不稳定；装备绑定后缀按类型给 Owenheal，他没有空格或等级不够时没有下一步。改法：平局组 = 提升 ≥ 最大提升 − |最大提升| × 10 % 的所有候选人，再按现分数低、再按优先顺序；比较前把提升取到 2 位小数；后缀对照的人不是候选人时，按拾取绑定后缀的规则在候选人里选。
13. **master_loot 的名字带不带后缀没验证**（低，confirmed：设计依赖未验证的假设）：设计 5.5 第 7 条（doc:386）；loot 工具说明（master_loot 是 `{slot, id, name, count}`，只有 `items` 里的物品带 `suffix`）。场景：如果 master_loot 的 `name` 是底子的名字，后缀物品就被当成底子打分（没有属性），落到 spare 或 for_sale。改法：放进 8.1 第三阶段的试验：一件带后缀的掉落，比 master_loot 的名字和 item_info 的底子名字；对不上就改成用后缀 id（如果回复里有）或全部按后缀处理。
14. **退出时的停人顺序**（低，confirmed）：设计 2.2（doc:47）、附录 A；`longmove/__main__.py:197-205`（finally 里 `stop_or_abort`、`flush_danger`、`flush_notify`，最后一项最多 3 × notify_timeout_s + 5 秒）；`heal-guard-app/main.js:440-442`（写 stop 文件后约 3 秒 kill）。场景：`looter.stop("exit", halt=True)` 放在 flush 之后，控制台退出时进程已经被杀；放在 walker 停止之前，又会推迟主力的 halt。改法：写明放在 `stop_or_abort` 之后、flush 之前，并说明它是尽力而为（一次 `call_now` 可能等 5 秒）。
15. **Y3 的动作历史会漏轮**（低，likely）：设计 3.4（doc:107）、2.2（doc:48）；`data/decisions/Owenheal.json`（只有最新一轮的 seq，守护约 1 秒重写一次）；`logs/decide_<m>.jsonl`（每个动作都有一行）。场景：loot+ 约 1 秒读一次，tick 抖动或被第 1 条的慢调用拖长时漏读了守护发 follow 的那一轮，看到人在动、历史里没有 follow，Y3 误判，让位 30 秒。改法：从 `logs/decide_<m>.jsonl` 读上次位置之后的新行来记动作历史（本地文件），或者发现 seq 跳号时先读日志补上。

</details>

<details>
<summary>上一轮 20 条和"必改"的核对</summary>

正文里完全改好的：第 1 条（3.3 的 A / B 分类、B 类只停非主力和 `call_now`，3.5、7.4、第 9 节都跟着改了）；第 4 条（0 节第 6 条、5.3 的 purpose、5.4 的分档表和 A3 售价表；A3 的 27 个 id 和 A2 的包我按 orca 缓存逐个对过，4461 / 3182 / 5785 和所有已知的包都在可以卖档）；第 5 条（N9 永远带 from / slot，第 1–6 步，交水不清理；destroy 试验按 11.6 第 4 点推迟）；第 6 条（第 2 步 fail closed，演练的 `ages_s` / `stale_inputs` 和 `dryrun_fresh_s` 600 秒）；第 8 条（5.5 第 3–8 条、带夹具的验证表，Gold-flecked Gloves → Owenlight、Cruel Barb → spare，`min_gain_bop` 已删）；第 9 条（第 4 节新读数段：键名、`EXTRA_READS` / `read_one` / `backoff_hits` / 超时占位、跳过集合和先后）；第 12–20 条；必改 1–10 和"审查正文"那条（`usable_by_you`）。

部分改好的：第 2 条，pace 推迟和预算写进了 2.2，但 `Live` 内部的重发还会睡，destroy 组和 pace 冲突（本次第 1 条）。第 3 条，corpse_view 和 corpse_request.json 写全了，缺"看到过"的基线（本次第 3、10 条）。第 7 条，被锁住的分配和"为蓝色派第二个人"都收住了，漏在之后的人（本次第 4 条）。第 10 条，目标点和 Y2 (b) / Y3 (b) 写进了 3.4，但和 11.6 的分步陪走冲突（本次第 2 条）。第 11 条，握手、拒绝原因、walker 自己的超时都有了，方式 2 的开始条件没写（本次第 9 条）。

</details>

<details>
<summary>12.2 第 4–7、10、11 条的确认</summary>

第 4 条（装备绑定后缀沿用类型对照，对照里没有的类型按拾取绑定后缀的规则）可以，补"对照的人不是候选人"的去向（第 12 条）。第 5 条（提升都 ≤ 0 时以较大提升的绝对值为基数，较大提升为 0 时只有相等才算平）可以，补三人以上的分组和小数位（第 12 条）。第 6 条（改成 dryrun 也按 B 类停人）可以：live 那一轮需要收尾，之后 dryrun 零调用。第 7 条（`run` 的 by 和 hold 的 by 相同就同时解除，不同或没写 by 就拒绝）可以。第 10 条（非拾取绑定提升都不过 `min_gain` 也给提升最大的人，`min_gain` 只决定标 upgrade 还是 spare）可以，但这样 `min_gain` 不改变收方，5.5 第 5 条应直接写出这一点，免得实现时以为它会挡掉分配。第 11 条的 `corpse_wait_s` 5 秒、`until` 最多到文件修改时间 + 120 秒、便宜档同价时的次序都可以；"两份记录之间移动 < 0.5 码"的问题在它和分步陪走的目标点（第 2 条）。

</details>

<details>
<summary>Details</summary>

## 退避和时间预算：Live 内部还会睡

2.2 的规则是：给 M 发任何调用前 `Live.pace_wait(M) > 0` 就留到下一个 tick，不用 `call_patient`，每个调用前查 1.5 秒预算。没挡住的是 `Live._send` 自己的重发（`live.py:593-628`）：普通 `call` 遇到 `McpError` / `OSError` / `HTTPException` 时，工具在 `RETRY_TOOLS`（`:56`，含 move_to、look、status）里就回到 `:602` 再调一次 `_pace`。`sent_t[m]` 刚在上一次 `_pace` 里设过（`:547`），退避中 `pace_wait` 约等于 pace_s，于是在 longmove 的锁里睡。客户端超时是每次 socket 操作 5 秒（`:361`）。

```
t=0     loot+ 发 move_to(Owenheal → 尸体)，view 是 t=0 的
t≈5     回答丢了（502 / 断线）            ← 502 本身就是采集器退避的触发条件之一
t≈5-8   _pace 在 longmove 的锁里睡 pace_s
t≈8     同一条 move_to 再发一次           ← t=2 已经开打，坦克守护刚下的 attack 被顶掉
t≈13    第二次也超时，GameError
```

这是上一轮第 2 条的场景，只是窗口窄了。预算"每个调用之前看"管不到正在进行的这一次，所以 0 节第 1 条和第 6 节"峰值"里"一个 tick 里发调用不超过约 1.5 秒"不成立，真实上限是 1.5 秒加一次调用（重发时两次）。改用 `call_now` 不行，它跳过 pace，违背"统一一个退避状态"；loot+ 需要的是一个不重发、不等的调用。

5.4 第 4 步要求核对用的 inventory 和 destroy 在同一个 tick 紧接着发，2.2 的例外只免了预算。退避中同一个人两次调用至少隔 pace_s：按 2.2 推迟 destroy，下一个 tick 核对已经过期，又要先读 inventory，永远走不到 destroy；照 5.4 紧接着发，`_pace` 睡 3 秒。第 2 步读清理人自己的任务日志、第 3 步读他的背包，也是同一个人连着两次。现在被 11.4 锁在演练，live 路径不会执行，但代码是现在写的，"退避中不清理"一句话就能定。

## 分步陪走和让位判断

3.4 记下的目标点"陪走时主力的目标也是尸体的位置"（doc:107），Y2 (b) 的"停在目标外"是"两份之间移动 < 0.5 码、离目标 > 4 码"（doc:112）。11.6 第 2 点之后，3.7 让主力每条 move_to 最多走 10 码、3 秒补发（doc:174）。主力约 7 码/秒，10 码约 1.4 秒走完，然后站到下一次补发：

```
t=0    主力 move_to 第 1 步（10 码），Owenheal move_to 尸体（30 码外）
t≈1.4  主力到分步点，站着，离尸体 20 码
t≈2    记录：主力在分步点
t≈3    记录：主力还在分步点（两份之间 < 0.5 码，离尸体 > 4 码）
       → tick 先查 3.4：Y2 (b) 成立 → A 类停这一轮，yield_s 30 秒不开自动轮
       → 本来这个 tick 要发的第 2 步发不出去
```

需要两步以上的陪走都会撞上，也就是 Owenheal / Owenfrost 离主力 10 码以外的那份任务物品（7.1 汇总例子里的那种）。退避中补发被 pace 推迟，站得更久。服务器绕开障碍物走时，到尸体的直线距离会先变大，"比上一份远 ≥ 2 码"连续两份也会误判，频率低一些。

拾取的人"仍直接走到尸体"。Owenheal 和主力同时出发，主力在分步点上等，他继续跑，3 秒时相距约 11 码。`b_follow`（`shared.py:1659`）在守护记得 follow 还开着时：距离 ≤ 5 码不管，follow 发出不到 3 秒不管，走动中且 ≤ 10 码不管，超过 10 码就重发 follow（`:53`、`:58`）。loot+ 的 move_to 打断了服务器的 follow，但守护的记忆只在它自己发 move 时清掉（`:1298`），所以它照旧按"follow 开着"走这段逻辑，把他拉回主力，loot+ 3 秒后又把他派出去。longmove 拾取时给主力和拾取人发同一个点、退避时一起推迟（`engine.py:1329-1336`），两人一直在一起；2.2 按人推迟、按调用查预算，也会把这一对拆开。让拾取人也走主力这一步的点、最后一步再到尸体，就保持了 11.6 的 10 码一步，两人也不会分开。

8.1 的试验写"1a 的演练记下每个分步点的 path 情况"，可 1a 是零调用，没有一步真的走出去；7.1 也没有记分步点的行。试验只能在 1b（约 20 场），所以日志行和判据要先定。

"最坏约 3 秒"按 `common/travel.py` 算偏乐观。hold 中只要 2 秒窗口的速度 ≥ 1.5 码/秒就刷新 `moving_t`（`:194`），站住超过 `stop_s` 3 秒才放开（`:232`）。分步刚开始时被打，主力还要走约 1.4 秒，站住后窗口速度约 1 秒才降下来，再等 3 秒，合计约 5 秒（原来 30 码直走约 8 秒）；站在分步点上时被打，`step_v` < 1.5，直接 fight（`:177`），没有延迟。

## can 的基线和 FFA 剩余物品

5.2 第一拾取人的第 3 条（doc:252）选"Owentank、Owenlight、Owenblade 里最近的"，不看他有没有 can；3.6 的筛选（doc:163）只要有队员看到 can 就把尸体放进计划；Y4（doc:114）不要求 M 之前看到过 can。设计自己的前提是"还看到 can 的人才有自己那份"，按这个前提，看不到 can 的人本来就没东西可拿，被选成第一拾取人只会让 Y4 在第一个 tick 误判。

5.2 对已知蓝色拾取绑定剩余物品的理由是"他一 loot 就绑在他身上，等于 11.4 的分配"（doc:255）。之后的人（doc:254）一 loot 同样拿走尸体上所有放得下的东西。这和第一拾取人的情况不同：选第一拾取人时谁都不知道尸体里有什么，按 5.2 算正常拾取；之后的人出发时，loot+ 已经从 remaining 里知道那件蓝色在尸体上，再派人就是有意把它绑给这个人。

</details>

<details>
<summary>File map</summary>

复审的文件：`docs/design-loot-plus-20261209.md`（`git diff 1f515ec 64c2583`，416 行增、179 行删；4eb32f3 是修改轮，64c2583 并入 11.6）。

对照读过的代码和数据（只读，wow-formal-control 44402d1）：`longmove/live.py`（RETRY_TOOLS :56、客户端超时 :361、compose :314、pace_wait :531、_pace :540、call / call_now / call_patient :561-577、_send :593-628）、`longmove/engine.py`（暂停分支 :1105-1130、_loot_begin :1274、_loot_tick :1292、拾取的一对 :1329-1336、_loot_end :1360、_held :1443、_halt_main :1473）、`longmove/__main__.py:174-205`、`longmove/config.py`、`common/travel.py`（常量 :49-57、step :124-240）、`decide/trees/shared.py`（follow 常量 :53、:58，learn 的 move / follow :1291-1318，b_follow :1659）、`decide/trade.py`（GIVE_ACTIVE / TAKE_ACTIVE :56-57）、`collector/runner.py`（LOOK_ARGS :93、EXTRA_READS :124、bags_due :288、quest_due :308、read_one :391、round :424-556、party_state :572、backoff_hits :622）、`collector/record.py`（is_mob :152、party_sightings :246、build_record :331）、`heal-guard-app/main.js`（退出 :429-450、EXTRA_LOGS :507）、`heal-guard-app/renderer/renderer.js:813`、`heal-guard-app/test/check.js:145-170`、`data/decisions/Owenheal.json`、`logs/decide_Owenheal.jsonl`、orca `item_info_cache.json`（A2 / A3 售价）、工具说明 `loot_tool_help.json`（look、loot、loot_assign、destroy_item、inventory、equipment、item_info、quest_log）。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus diff 1f515ec 64c2583`。

</details>

VERDICT: NEEDS_CHANGES
