# 坦克远处目标决策表 FAR_LOCK，群殴中接着打下一只

c34e6df（父提交 1b99369，分支 tank-far-lock-table）把坦克"锁定在 6 码外、攻击还没挂上"时的三条规则 `wait_coming` / `wait_for_member` / `step_out` 改写成一张五行的表 `FAR_LOCK`，挂在 `Group("far_lock", when=far)` 下，第一条成立的行决定这一轮，日志节点变成 `Owentank/C_fight/far_lock/<情形>`。新增的 `next_in_fight` 排第二：这场战斗里已经有锁定死掉（`end_lock` 在 why == "dead" 时给 `memory["kills"]` 加一，战斗时钟结束时清掉），这只在打队员，`stirs()` 在它 15 码内找不到没开打的敌对怪，就马上 attack 过去。其余四行和旧路径对得上。按 15:53 的实战场景重放，旧代码站 6 轮才走，新代码第一轮就 attack。438 个测试和 `node test\check.js` 都通过；删掉任何一行、调换任意相邻两行，都会被测试抓到。

Watch for: `next_in_fight` 排在 `coming` 前面，今天日志里大约 26 次"上一只死后，下一只自己走到了坦克身边"，新代码会迎上去（**likely**，影响小）；`stirs()` 只看终点，不看路上，也不管离坦克 15 码内的怪（**confirmed**，旧 `step_out` 等 4 秒后也是这样走，没有任何检查）；副本里 `next_in_fight` 永远轮不到，Stockade 里 22–30 秒的站桩不变，这是用户还没定的 G2（**confirmed**）；决策树文档第 5 节的控制台标签还是旧的（**confirmed**）；有三处语义没有测试：停下后又走过来时 4 秒重新计、fled / gone / not_fighting 不算击杀、`idle_hostiles` 排除被控和逃跑的怪（**confirmed**，对应的变异都没被测试发现）。

**Verdict**: APPROVED with suggestions

## High-level view

表本身是纯重排。大陆上、这场还没有击杀时，顺序仍是 coming > on_healer > other_wait，和旧的 wait_coming > wait_for_member（打治疗的 0 秒）> step_out 一样，4 秒（实际 3.5 秒）的等待、走过来时重置计时、`step out to ...` 的动作文字都没变。副本那一行提到最前，只改了日志节点名。唯一的行为差别是 on_healer 不再给停顿计时打点，只有坦克的攻击没挂上、怪又换了目标时才看得出来，最多晚几秒。

击杀计数只在锁定以 `dead` 结束时加一，变羊、逃跑放弃、看不见消失、脱战回家都不算（有一个逃跑的边角例外，见详情）；战斗时钟一停（3 秒没动静）就清零。记忆只在进程里，重启、角色死亡都会清掉，清掉后回到旧规则，偏向"等"。3 秒内接上的下一拨怪会继承上一拨的击杀。

`next_in_fight` 排在 `coming` 前，所以群殴里坦克也会迎向正在走过来的怪。今天日志里，上一只锁定结束后，大陆上有 47 次坦克等完才走（新代码会立刻走，这是想要的效果），另有 26 次怪自己走到了（新代码会迎上去，其中一半怪 1.2 秒内就到了）。换成 coming 在前，15:53 那种情况还会白站 2 秒（刚看到的怪按"在走过来"算），所以现在的顺序说得通，只是要知道代价。

"不多拉怪"靠的是 `stirs()`，它只问锁定 15 码内有没有没开打、离坦克 15 码以外的敌对怪。它是为在 10 码内选新锁定设计的；`next_in_fight` 没有距离上限，路上的怪和坦克身边 15 码内的怪都不看。旧代码 4 秒后照样走这条路，所以不算退步，但文档里"走过去不会惊动"的说法比代码宽。

副本里 `in_instance` 在最前，群殴里接着打下一只在副本里不生效。Stockade 复盘的 G2 就是这一条，用户还没定；要改只需把一行往上挪，但得由用户决定。

和赶路、撤退、嘲讽、focus 标记、法师变羊、其他守护协助坦克的交互都没有变化：坦克只是更早对已有的锁定发 attack，选谁当锁定没变。

表、注释、README、决策树文档和每行一条的测试基本达到了用户"简单易懂，容易扩展，容易维护"的要求。剩下的问题是：击杀计数的维护散在表外面，一个 then 返回 None 会悄悄落到下一行，文档有几处没跟上。重启守护就能部署，不用迁移数据；控制台要重新加载才显示新标签。

<details>
<summary>Issues (14)</summary>

1. **决策树文档第 5 节控制台标签过时**：表里仍是"上前接怪 / 等队友带怪"和"战斗 › 等怪过来"。改成 far_lock 的新路径和五个标签；顺手更新第 0 部分标题里的日期，并在 prepare 第 4 步和锁定结束表里写上击杀计数。
2. **"不惊动"的说法比代码宽**：docstring 和 README 说走过去不会惊动没开打的怪，`stirs()` 实际只查锁定 15 码内、离坦克 15 码外的怪。README 补上"离坦克 15 码以外"，docstring 写明只看终点。
3. **next_in_fight 没有距离上限，也不查路上**：锁定很远时（测试里 35 码），路上的怪和坦克身边 15 码内的怪都不检查。考虑加距离上限（例如 20 码），或用 `seg_dist` 查坦克到锁定的线段。
4. **群殴中迎向走过来的怪**：今天约 26 次怪 2 秒左右自己就到了，新代码会迎上去。告诉用户这是排在 coming 前面的预期效果；用户不想要的话，把 next_in_fight 挪到 coming 后面，代价是 15:53 那种情况多站 2 秒。
5. **副本里不接着打下一只（G2）**：`in_instance` 在最前，Stockade 里 22–30 秒的站桩不变。问用户群殴开始后副本规则是否还适用，同意就把 next_in_fight 挪到 in_instance 上面。
6. **连着拉的怪继承击杀**：战斗时钟 3 秒内没停，下一拨的第一只锁定就走 next_in_fight。在文档里写明"这场战斗"按战斗时钟算。
7. **逃跑锁定跑出视野按 dead 计**：血量 ≤ 20% 的逃跑锁定消失后会计入击杀，文档"逃跑放弃不算"只覆盖 `fled`。把文档写准。
8. **停下后重新计时没有测试**：wait_coming 不清 stall 的变异没被发现。补一条"走近、停、再走近、再停"的测试，断言 4 秒从第二次停下算起。
9. **fled / gone 不算击杀没有测试**：测试名写的是 sheeped_or_fled，实际只测了变羊。补上 fled 和 gone 两种结束原因。
10. **idle_hostiles 的排除项没有测试**：不排除被控或逃跑的怪的变异没被发现。补一条"锁定旁边只有羊或逃跑的怪时仍走 next_in_fight"。
11. **击杀计数的维护离表太远**：next_in_fight 的 docstring 没说 kills 在 end_lock 里加、在 prepare 里清。写一句指向，或包成 `kills_this_fight(c)`。
12. **then 返回 None 会落到下一行**：现在没有这样的 then，但表上方写的是"第一条成立的决定"。在图例里写明 then 必须返回 HOLD 或动作，或加一条测试检查。
13. **SimpleNamespace 测试依赖内部细节**：`test_a_mob_fighting_nobody_is_not_next_in_fight` 手搭上下文，`shared` 改实现时可能误过。有空改用 Sim 构造（可选）。
14. **"在走过来"一个概念四个名字**：情形 coming、条件 is_coming、做法 wait_coming（也是旧节点名）、跟踪函数 coming()。可以把做法改名，和旧节点名分开（可选）。

</details>

<details>
<summary>Details</summary>

### 旧路径逐条对照

旧代码三条规则共用 `when=far`。`wait_coming` 在 `coming()` 为真时清掉 `stall[锁定]` 并 HOLD；`wait_for_member` 在副本里一直 HOLD，在大陆上用 `stall.setdefault(id, now)` 算停了多久，阈值 `max(0, patience - TICK_SLACK_S)`，打 Owenheal 时 patience 为 0，否则为 4；然后由 `step_out` 发 attack。新表（`tank.py:607-615`）的 coming（`wait_coming`，同样清 `stall`）> on_healer（`go`）> other_wait（`wait_then_go`，阈值 `TANK_WAIT_S - TICK_SLACK_S` = 3.5 秒）是同样的判断、同样的顺序，on_healer 仍在 coming 之后。`go()` 的动作和 `step_out()` 一字不差，`coming()` 没改。旧测试的序列（6 轮 coming、4 轮等待、1 次 attack、3 轮 chase、4 秒后再 attack）原样保留，只换了节点名。

差别有两处。第一处：旧 `wait_for_member` 放行打治疗的怪之前也执行了 `stall.setdefault`，新的 on_healer 直接 `go`，不打点（**confirmed**）。只有坦克对这只怪的 attack 没挂上（服务器拒绝，或后来被 stop_attack），怪又转去打别人并停着不动时才看得出来：旧代码从打治疗那一轮算 4 秒，新代码从第一轮 other_wait 算，最多晚几秒。第二处：副本里不再调用 `coming()`，`track` / `first_seen` 不再记录，而它们只在大陆上用得到。

`next_in_fight` 先看 `kills > 0`，为 0 时直接短路，不调用 `idle_hostiles`；条件为假时读到的 `fleeing` 已在 `prepare` 里缓存，不留副作用。所以没有击杀时，大陆上的每一轮都和旧代码一样。用新旧代码各跑一遍 15:53 的场景（A 在坦克身边死掉，B 在 14 码外打 Owenlight）：

```
新: [('far_lock/next_in_fight', 'attack')]
旧: [wait_coming, wait_coming, wait_for_member x4, ('step_out', 'attack')]
B 从 20 码每轮走近 3 码 —— 新: [('far_lock/next_in_fight', 'attack')]；旧: [wait_coming x5, ('attack', 'attack')]
```

### 击杀计数 kills 从哪来、什么时候清

只有 `update_lock`（`tank.py:296-299`）会以 `dead` 调用 `end_lock`：锁定从记录里消失，而且最后一次看到时血量 ≤ `DEAD_HP`（20%），或离坦克 ≤ `DEAD_NEAR_YD`（8 码），或在 `flags["dead"]` 里（`drop_dead` 放进去的血量为 0 或服务器说已死的怪）。`controlled`、`fled`、`gone`、`not_fighting`、`fight_over` 都不加一。有一个边角（**confirmed**，影响小）：前方没怪、仍在被追的逃跑锁定，血量跌到 20% 以下后跑出所有人的视野，会按 `dead` 计入。这时战斗还在，还有别的怪在打队员，算作群殴也说得过去；但决策树文档写的"逃跑放弃不算"只覆盖了 `fled`。

清零写在 `prepare` 的 `if not on:` 分支里（`tank.py:369`），战斗时钟为假的每一轮都会清。战斗时钟要 `FIGHT_CALM_S` = 3 秒完全没有战斗迹象才会停（`shared.fight_clock`），所以 3 秒内接着拉的下一拨，第一只锁定就会走 `next_in_fight`（**confirmed**）。这个边界不宜收紧成"没有怪在打队伍"：15:53:36 A 死后有一轮 `no_target`，B 下一轮才成为锁定，收紧后正好会丢掉这次改动要救的情况。在文档里写明"这场战斗"按战斗时钟算、连着拉的怪算同一场就够了。

`Guard.memory` 只在进程里（`runner.py:95`）。闸门判定死亡或灵魂状态时立刻清空记忆，连续读不到 6 秒（`UNREADABLE_FORGET_S`）也会清空。战斗中途重启时 kills 是 0，要等下一只锁定死掉才启用新行，在那之前偏向"等"。第二个动作（`second_pass`）在第一遍改过的记忆上再跑一次，旧锁定在第一遍就已结束，不会重复计数；第二个动作不发时，记忆用深拷贝恢复。

### next_in_fight 在 coming 前面：坦克会迎上去

用今天的 `logs\decide_Owentank.jsonl` 粗略分了一下远处锁定的情况（以 `B_out_of_combat` 划分战斗，用"这场已经有过锁定"近似 kills > 0）。上一只锁定结束后的远处锁定里，47 次是等完才 `step_out`，全在大陆上，新代码会在第一轮就走（前提是 `stirs` 放行），这正是用户要的。另有 34 次怪自己走进了 6 码（节点 `attack`，why 是 `lock ... N yd`），其中 8 次在 Stockade（Defias、Kam Deepfury、Bazil Thredd），新代码不变；其余 26 次在大陆上，新代码会迎上去，其中 12 次怪 1.2 秒内就到了，中位数约 2 秒（**likely**，影响小）。怪本来就在朝坦克走，坦克迎上去大约只走一半的距离；治疗的安全点以主力为锚点，会跟着移动。

另一种排法是 coming 在前、`next_in_fight` 在后，但 `coming()` 把刚看到不到 `PULL_WATCH_S`（2 秒）的锁定也算作"在走过来"，15:53 的情况还会白站 2 秒。现在的顺序更贴近用户"快速去攻击下一个"的说法，告诉用户这是预期效果即可。

### "不多拉怪"：stirs() 只看终点

`stirs(c, x, idle)`（`tank.py:259-264`）只问一件事：锁定 x 的 15 码内，有没有离坦克现在超过 15 码、还没开打的敌对怪。`pick_lock` 用它时候选都在坦克 10 码内，路很短，这个近似够用。`next_in_fight` 没有距离限制，测试里就有一个 35 码外的施法怪。由此有两处盲区（代码确实如此，**confirmed**；实际多拉到怪的风险 **possible**）：一是从坦克到锁定这一路上、离两端都超过 15 码的怪不检查；二是离坦克 15 码内、又在锁定附近的怪被直接排除，坦克走过去会从离它近得多的地方经过。`idle_hostiles` 排除中立怪（靠近不会引来仇恨）、被控的怪（靠近不会把羊弄醒）和逃跑的怪，这几项是对的。

这不是退步：旧 other_wait 等满 4 秒后走的是同一条路，而且没有任何检查。但 docstring 写的是 "walking there stirs no hostile mob that has not started"，README 写的是"它 15 码内没有还没开打的敌对怪"，都比代码实际检查的宽。有两种低成本的改法：给 `next_in_fight` 加距离上限（例如锁定在 20 码内，15:53 是 14 码），超过就退回原来的规则；或者像 `shared.fleeing` 用 `seg_dist` 那样检查坦克到锁定的线段，并且线段检查里不排除离坦克 15 码内的怪。

### 副本里仍然一直等

`in_instance` 在第一行，`next_in_fight` 在副本里永远轮不到（**confirmed**，`test_in_instance_the_tank_waits_for_the_pull_to_come` 锁住了这一点）。今天 Stockade 里上一只锁定结束后的长时间站桩（09:22 Kam Deepfury 30 秒、09:53 Bazil Thredd 24 秒），新代码一样会站。`review-stockade-wipe-20261207.md` 的 G2 是"副本里，锁定在打队员、不过来、周围没有没开打的怪时就走过去"，和 `next_in_fight` 的条件几乎一样，用户还没决定。用户 2026-12-06 的原话是"拉怪的时候"等怪过来，群殴开始后是否也适用，应该问用户。用户同意的话，把 `next_in_fight` 挪到 `in_instance` 上面，再改两条测试（instance 测试里的击杀分支和 `test_the_table_order`）。

### 和其他规则、其他守护的关系

`T_travel` 和 `R_retreat` 两组在 `C_fight` 上面，暂停期间 far_lock 不跑；`prepare` 照常计数，但那时没人在打，基本不会有击杀。attack 被接受后下一轮就是 `on_lock`，走 chase、4 秒补 attack、先平 A 再嘲讽的老路；attack 被拒绝时每轮重发，和旧 `step_out` 等完之后一样。`stop_chase` 和 `drop_sheep` 让锁定以 `fled` / `controlled` 结束，不计入击杀。骑士、盗贼、法师的"等坦克仇恨"从怪成为坦克目标时开始算，坦克早到几秒，他们也早开始。

### 表本身：好读，有三处容易踩坑

表的形状很直接：五行（情形，条件，做法），每行后面有中文理由和规则日期，表上方说明了四种做法和"第一条成立的决定"。`idle_hostiles` 从 `pick_lock` 里抽出来共用，避免两处各写一份"没开打的怪"。

第一，`kills` 在 `end_lock`（`tank.py:248-249`）和 `prepare`（`tank.py:369`）里维护，离表 300 多行，`next_in_fight` 的 docstring 没说它从哪来；建议加一句"kills: end_lock 'dead' 加一，prepare 在战斗时钟结束时清"，或者包成 `kills_this_fight(c)`。第二，引擎规定 then 返回 None 就落到下一行。现在四个 then 都不返回 None，"第一条成立的决定"成立；以后新加的一行如果 then 返回 None，会悄悄落到下一行，和表上方的说法矛盾。建议在图例里写明"then 必须返回 HOLD 或动作"，或者加一条测试遍历 `FAR_LOCK`，断言每个 then 都返回 HOLD 或 dict。第三，"在走过来"这一个概念有四个名字：情形 `coming`、条件 `is_coming`、做法 `wait_coming`（也是旧节点名）、跟踪函数 `coming()`。可以接受；要改的话，把做法改名成 `hold_restart_wait` 之类，和旧节点名分开。

文档上（**confirmed**）：`决策树\Owentank-坦克-决策树.md` 第 5 节"日志行和控制台"的表还列着旧标签，动作写"上前接怪"，等待写"等队友带怪"，路径示例是"战斗 › 等怪过来"；现在应是"战斗 › 远处的目标 › 先等 4 秒再上前 / 接着打下一只 / 去救治疗 / 副本里等怪过来 / 等怪过来"。第 0 部分标题还写着"按 2026-12-06 代码整理"。第 1 节 prepare 第 4 步和锁定结束表都没提击杀计数。README 第 11 条第 2 小条漏了"离坦克 15 码以外"这个限定。新表末尾的"逃跑放弃不算"不包括上面那个按 dead 计的逃跑边角。README 第 42 行只改了空白。

### 测试

在临时副本里对 `tank.py` 做了变异，每次跑 `decide.tests.test_tank`：

```
被抓到   删 in_instance / next_in_fight / coming / on_healer / other_wait 任一行
被抓到   调换 in_instance↔next_in_fight、next_in_fight↔coming、coming↔on_healer、on_healer↔other_wait；in_instance 挪到倒数第二
被抓到   任何结束原因都计击杀；从不清零；去掉 stirs / victim / kills 条件；等 0 秒 / 等 5 秒；on_healer 恒假；改 why 文字
没抓到   wait_coming 不清 stall（停下 → 又走过来 → 再停下，4 秒没有重新计）
没抓到   fled、gone、not_fighting 也计击杀（各自单独试过）
没抓到   idle_hostiles 不排除逃跑的怪；不排除被控的怪
```

删行和调换都有对应的行为测试失败，不只是 `test_the_table_order`，所以顺序测试是额外的一层保险。`next_in_fight` 的测试在旧代码上会失败：不只节点名不同，旧代码那一轮也没发 attack（见上面的重放）。Sim 的用法正确：`kill_one` 让 A 在坦克 2 码处消失，走 `DEAD_NEAR_YD` 判死；`Sim.round` 遇到规则报错直接抛出，条件函数出错不会悄悄退回旧行为。

没抓到的三组里，第一组是旧测试就有的空白，但这次图例和两份文档都明确写了"停下后才开始算 4 秒"，值得补一条：怪走近、停 2 秒、再走近、再停，断言 4 秒从第二次停下算起。第二组和测试名 `test_a_lock_that_was_sheeped_or_fled_is_no_kill` 对不上，测试里只有变羊；应补一个前方有怪的逃跑锁定（`fled`）和一个消失超过 3 秒的锁定（`gone`），断言 kills 仍为空。第三组从 `pick_lock` 搬过来时就没有测试；补一条"锁定旁边只有一只羊（或一只逃跑的怪）时仍走 `next_in_fight`"即可。`test_a_mob_fighting_nobody_is_not_next_in_fight` 用 `SimpleNamespace` 手搭上下文，依赖 `flags["fleeing"]` 缓存、`c.marked`、`c.collected` 这些内部细节，`shared` 改实现时可能坏掉或误过；能用 Sim 构造（锁定被晕、失去目标）更稳，不强求。

还没有测试的：3 秒内连着拉的下一拨继承击杀（行为是有意的，写进文档即可），以及 `next_in_fight` 对很远的锁定怎么走（取决于是否加距离上限）。

### 部署

重启守护即可，不需要清理数据：记忆不落盘，重启后 kills 从 0 开始，在这场战斗死掉第一只锁定之前都是旧行为；副本里的行为完全不变，队伍在副本里时重启也不受影响。旧节点名在仓库里没有别的使用者（`git grep` 只找到 `renderer.js` 和决策树文档第二部分的旧版说明）。控制台 `NODE` 保留了旧标签，旧日志照样显示中文；新标签要控制台重新加载 renderer 才生效，没重新加载时只显示英文节点名，不影响守护。

</details>

<details>
<summary>文件清单</summary>

`decide/trees/tank.py`：`FAR_LOCK` 表和 `far_lock` 组替换三条旧规则；新增 `next_in_fight`、`on_healer`、`is_coming`、`go`、`wait_then_go`、`hold`；`end_lock` 计数，`prepare` 清零；抽出 `idle_hostiles`；开头流程说明更新。

`decide/tests/test_tank.py`：`FarLock` 重写，每个 case 一条测试，另有击杀计数、stirs、顺序测试，以及 `run_rounds` / `kill_one` 两个辅助函数。

`heal-guard-app/renderer/renderer.js`：`NODE` 加了 far_lock 和五个 case 的中文标签。

`heal-guard-app/test/check.js`：两条新检查（other_wait 的等待行、next_in_fight 的动作行）。

`decide/README.md`：第 11 条改成表的说明；第 42 行只改了空白。

`决策树/Owentank-坦克-决策树.md`：流程图和节点表换成 far_lock，新增远处目标决策表，`TANK_WAIT_S` 说明更新。

完整 diff：`git diff 1b99369 c34e6df`（在 `C:\Users\Administrator\Desktop\wow-tank-dev1`）。

</details>

**Verdict**: APPROVED with suggestions
