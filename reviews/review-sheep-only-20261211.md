# 审查：只剩羊时坦克马上开打（G1），还有羊时长途移动和 loot+ 不走（G2）（07db346..baa6b03）

审查范围：worktree `C:\Users\Administrator\wt\sheep-only`，分支 sheep-only，`git diff 07db346 baa6b03`（12 个提交；07db346 是批次 1 skill-fallback 的末端，另审，这里不看）。依据是 Supervisor msg_b282b61c5973 的要求和用户规则（经 msg_15b81ba90095）。行号按 baa6b03。严重程度分 高 / 中 / 低 / 细节，把握程度分 confirmed / likely / possible。

G1 给坦克的规则 1 加了最后一档：记录里在打队伍的怪全是羊、哪里都没有 Gouge 标记、也没有能打的只在 status 里的攻击者时，坦克马上锁一只走过去不惊怪的羊（`sheep_left` / `sheep_lock`）。近战距离内由新规则 `C_fight/sheep_only` 去打，远的由 FAR_LOCK 新行 `sheep_only` 打，副本里也一样。打上以后，坦克写一个新的 `woken` 标记，`marks.read_all` 合并时把这只怪从 `sheep` 里拿掉，于是其他守护、采集器的 mobtrace 和长途移动都把它当醒着的怪，法师也撤掉自己的羊标记。G2 让长途移动的 walker 和 loot+ 在 `data/marks` 里还有活着的羊时不出发、不走下一步、不去捡尸体；标记读不到时最多等 3 次读取，然后当作没有羊。五套单元测试、三张变异表和 check.js 我都复跑了，结果和 worker 说的一致。

**Watch for:** 远处目标表的 `sheep_only` 行本身不再检查 `walk_clear`。锁上的羊进了最后 2 秒、坦克的攻击又不在它身上时，副本里会不检查就走过去（低，confirmed，探针复现；要求 G1-1 写的是"不惊怪才走"，这里有一个很窄的口子）。另一个口子：标记文件正被替换（busy）时，`read_all` 不声不响地跳过它，G2 把这次读取当成"读好了、没有羊"。walker 有 3 秒 calm 兜着；loot+ 会因此开出这场战斗的自动轮，下一个 tick 就按 A 类结束，这场战斗的自动轮也就用掉了（低，confirmed，探针复现）。部署前要把这批合到批次 1 最终上线的那一版上：live main 在我审查期间快进到了 fd58c22（07db346 加批次 1 的审查文件），合并没有冲突；如果批次 1 的修复轮（skill-fallback 现在在 d9b693e）先上线，试合并只有坦克决策树文档一处冲突。

**Verdict**: APPROVED

## High-level view

坦克这边，新的一档排在规则 1 的最后，`hidden_lock` 之后（`tank.py:509-511`）。只有"在打队伍的全是羊"时才触发。所以有一只在打队伍、但没有坐标的普通怪，或者有一只能打的只在 status 里的攻击者，都会挡住它，坦克照旧等着。`walk_clear` 用的就是 G2 副本走过去那一行的同一个函数（15 码 `PICK_IDLE_YD`，外加路上的检查）。两只羊时选最近的、能走过去的那只，另一只不碰。坦克打上之前每轮都重新判断：情况不再成立，锁定就以 `sheep_yield` 结束（不算击杀），`drop_sheep` 把自动攻击停掉；打上以后一锁到底。唯一的缺口在远处那一行：它只在羊还睡着时被 `update_lock` 重判过（低 1）。

`woken` 标记只有坦克写，写在它自己的文件里。它和 `focus` 在同一轮写、id 相同、到期时间也相同，所以法师绝不会去羊一只还带着 `woken` 的怪（`focus` 让法师跳过它），这个标记也就不会误把一只新羊"叫醒"。第二只羊、换了锁定、打完架这几种情况，标记都会撤掉。演练守护的标记只写进 `data/marks-dry`，正式守护不读那里。旧版本的读者在 `clean()` 里只认自己 `KINDS` 里有的种类，会把 `woken` 当没看见，羊还是羊，也就是今天的行为。所以分批重启不会出错，只是效果慢一点。

G2 这边，长途移动和 loot+ 共用 `longmove/sheep.py` 的 `SheepWatch`。walker 的羊暂停算打架暂停：不让主力停下，羊没了以后和打完架一样，先 calm 3 秒，再休息、拾取、重新规划。它不叫醒 `GET /api/longmove/wait`，在空中和船上不生效。等待期间不发游戏调用，每个 tick 只读几个本地文件。读取失败最多等 3 次，坏文件算失败；只有 busy 文件被当成了读好（低 2）。

验证结果：decide 1530、collector 318、common 179、longmove 715、lootplus 380 全部 OK。`mutations_sheep` 基线通过，65/65 杀死。`mutations_hp0` 整表 77/77 杀死。`mutations_breath` 整表 136/136 杀死。三张表每一行在 baa6b03 上都恰好匹配一次。check.js 713 通过，3 个失败是已知的（没有 logs/ 目录）。worktree 里没有留下 `__pycache__`。

<details>
<summary>Issues (6)</summary>

1. **`sheep_only` 远处行在羊最后 2 秒不查 `walk_clear`**（低，confirmed）— `sheep_far`（`decide/trees/tank.py:1243-1249`）只看"是只剩羊的锁定、还没打上"。`update_lock` 只在锁定还睡着时才用 `sheep_kept` 重判（`:494`）。羊能打以后（最后 2 秒，或法师撤了标记），只要坦克的攻击不在它身上，副本里就会不检查直接 attack 过去。修法：`sheep_far` 加上 `not usable(c, lock(c), asleep(c))`，让能打的羊走普通的行；或者把 `walk_clear(c, lock(c)) and not healer_far(c)` 加回去。再补一个 SheepOnly 测试和一行变异。
2. **busy 的标记文件被当成"读好了、没有羊"**（低，confirmed）— `_read` 连续 3 次 PermissionError 就返回 None，`read_all` 跳过这个文件，`problems` 里什么也不记（`decide/marks.py:78-88`、`:108-109`）。`SheepWatch` 于是把 fails 清零，还用这次不完整的结果覆盖了 `last`（`longmove/sheep.py:41-42`）。loot+ 会因此开出这场战斗的自动轮（`lootplus/runner.py:973`），下一个 tick 按 A 类 `sheep` 结束，`auto_seq` 已经记上（`:1094`），这场战斗的自动轮就用掉了。修法：让 `Live.sheep` 能看出 busy，比如 `read_all` 加一个参数，把 busy 记进 `problems`（守护自己的日志不用跟着变），或者 busy 时再读一次。
3. **`SWIM_QUIET` 里没有 `sheep`**（细节，confirmed）— 羊暂停时如果主力在水里，状态和简报会显示"按水面 z … 游"，可这时根本没在走（`longmove/engine.py:245`）。worker 为了让 `mutations_breath` 的 fu x12 行还能匹配，把它改回去了。修法：把 `sheep` 加进去，同时改那一行的新旧文本。
4. **`sheep_read` 的行到不了控制台**（细节，confirmed）— `heal-guard-app/main.js:522`、`:524` 的白名单里没有 `sheep_read`，标记读不到、放弃等待都只记在 `logs/*.jsonl` 里。想在控制台看到，就加进白名单，再加一个格式。
5. **"最近的羊走不过去就换另一只"没有测试**（细节，confirmed）— 解读 4 的行为是对的（`tank.py:623-624` 先过滤再排序），但 `SheepOnly` 里没有这个场景，变异表也没有对应的行。补一个测试：最近的羊旁边站着没开打的怪，远一点的羊周围是空的。
6. **合到批次 1 最终上线的那一版上**（部署）— 用 `git merge-tree`（只在内存里）试合并：和现在的 live main fd58c22 没有冲突（它只比 07db346 多一个审查文件）。和批次 1 修复轮的 skill-fallback d9b693e（07db346 之后 10 个提交）合并，只在 `决策树/Owentank-坦克-决策树.md` 的 5.4–5.5 行冲突；但 `mage.py`、`test_mage.py`、`test_tank.py`、`renderer.js`、`check.js` 和 README 两边都改了。修复轮先上线的话，合并后要复跑 decide、check.js 和 `mutations_sheep`。

</details>

<details>
<summary>Details</summary>

### 坦克只剩羊的锁定：worker 的 12 条解读

1. **"在打队伍的全是羊"**：没问题。`sheep_left` 的 `fighting` 包括没有坐标的怪（`tank.py:619-620`），所以一只没坐标的普通怪会挡住触发。规则 1 本来也锁不了它（`cands` 要求有坐标），等着就是今天的行为。能打的只在 status 里的攻击者在 `update_lock` 里会先被 `hidden_lock` 拿走（`:510`），所以这条检查只在 `sheep_kept` 里起作用：还没打上的羊锁定让位给它（`test_not_opened_yet_an_attacker_only_a_status_lists_takes_its_place`）。
2. **哪里有 Gouge 标记都不触发**：没问题，Supervisor 原话就是"任何怪被 Gouge"。Gouge 最多几秒，代价是晚开打这么一会儿（`:617`）。
3. **没开打的怪按 15 码算，近战距离内的羊也算**：没问题。这个半径和 `pick_lock` 的 `stirs`、G2 副本走过去用的是同一个；`walk_clear`（`:1213-1217`）对坦克已经站在旁边的怪也照算，和 G2 一样。对近战距离内的羊来说，这条不会防止拉怪（坦克根本不动），只会让它照旧等。不过这正是 Supervisor 写的"羊旁边有没开打的怪就不触发"。
4. **最近的羊走不过去，就选另一只走得过去的**：没问题，`ok` 列表先过滤、后排序。到第二只羊的路上也有检查（`stirs_on_the_way`）。缺测试（问题 5）。
5. **打上之前，另一只羊进了最后 2 秒就接手；打上以后一锁到底**：没问题，有测试（`..._the_other_sheep_in_its_last_2_s_takes_its_place`、`test_opened_on_it_is_kept_a_new_mob_does_not_take_it`）。G1 的换锁定（`outrank`）照样能换掉已经打上的羊锁定，和其他锁定一样。
6. **开关 `heal_reach` 打开时也受 30 码限制**：没问题。`healer_far_at`（`:1131-1145`）就是 `healer_far` 换成任意终点，开关今天是关的，有测试。
7. **打上的羊走"先平 A、再嘲讽"**：没问题。羊一直显示它最后打的那个队员，所以平 A 被受理 0.8 秒后，嘲讽规则基本都会嘲讽它。它醒来以后，仇恨本来就在那个队员身上，这一下嘲讽不算浪费。
8. **`woken` 标记**：没问题，细节核对如下。
   - 写的人只有坦克：`sheep_woken`（`:656-670`）在 `prepare` 里被调用（`:861`），写在 `data/marks/Owentank.json`，一个文件仍然只有一个写的人。
   - 读的人都经过 `read_all`：五个守护（`decide/runner.py:306`、`:432`）、mobtrace（`collector/mobtrace.py:56-66`）、`Live.sheep`。
   - 演练守护写 `marks-dry`，正式守护只读 `data/marks`（`decide/runner.py:104-108`）。
   - 到期：4 秒，每轮刷新。打完架、换锁定、第二只羊被锁上的那一轮都会撤掉；锁定被柱子挡住时和 `focus` 一样留着。
   - 不会误伤别的羊：标记的 id 就是打上的那只锁定，每次写都和 `focus` 同 id、同到期时间。法师的 `sheep_candidate` 跳过 `focus`（`mage.py:284-290`），所以不会去羊一只带着 `woken` 的怪，被拿掉的永远是坦克正在打的那只。
   - 只有一个例外，两个开关都打开才会出现：`take_near` 在规则阶段换锁定，比 `prepare` 晚，所以有一次写文件时旧锁定带着 `woken`、新锁定带着 `focus`。`heal_reach` 和 `near_mob_over_far_lock` 今天都是关的。
   - 骑士和盗贼：`rescue_target` 和 C3 保护只管打 Owenheal 的怪，而法师从不羊打 Owenheal 的怪（`mage.py:1171`）。所以醒来的羊一般走协助那条路，带各自的等仇恨（README 的说法是对的）。
   - mobtrace 里，被打上的羊显示成 `{focus, woken}`、没有 `sheep`。以后查日志数"只剩羊"时要把 `woken` 也算上。
9. **G2 把所有没到期的羊标记都算上，谁都看不见的也算**：没问题，Supervisor 写的就是"只要有活着的羊标记"。等待有上限，就是标记自己的到期时间：法师对看不见的羊保留标记到期（`mage.py:734-736`），只剩羊时不续。代价是，一只在所有人视野外死掉的羊会让长途移动等到它的变羊本来结束的时候。
10. **长途移动的羊暂停算打架暂停**：没问题。`FIGHT_KEYS`（`engine.py:220`）让它算进打架时间，也会做终点附近的检查。之后的 calm、休息、拾取、重新规划（`:1770-1802`）和打完架一样。只有 `fight` 才让主力停下（`:1753-1757`），羊暂停不会。`wakes()`（`:5039-5045`）只认 fight / retreat / transport。飞在空中和坐船的阶段在 `_pause_reason` 之前就返回了（`:1736-1739`）。只有一个细节：`SWIM_QUIET`（问题 3）。
11. **读失败最多等 3 次，坏文件算失败**：基本没问题。异常和 `problems` 里的任何文件都算失败；上一次读好时的羊照算到期；连续 3 次失败以后当作没有羊，`failed` 和 `gave_up` 各记一行（`sheep.py:26-50`）。busy 文件是漏网的（问题 2，下面细说）。
12. **变异表的改动**：没问题。f3 和 f3y 两行改成了 `update_lock` 现在的新写法，变的东西和原来一样（不锁隐藏的攻击者；让位算成击杀），两行都被 StatusOnly 杀死，整表 77/77。`SWIM_QUIET` 改回原样后，`mutations_breath` 的 fu x12 还能匹配，也被杀死，整表 136/136。

### `sheep_only` 远处行：羊能打以后的空档（问题 1）

4834a4c 删掉了这一行自己的 `walk_clear` / `healer_far` 检查，理由是"`update_lock` 这一轮已经判断过"。这只在羊还睡着时成立。`update_lock` 只有在锁定不可打的那条分支里才调用 `sheep_kept`（`tank.py:494`）。羊进了最后 `SHEEP_REENGAGE_S`，或者法师因为它自己醒了而撤了标记，锁定就是可打的，直接按 `kept` 保留。这时 `sheep_far` 仍然为真（它只看 `sheep_only` 和 `opened`），FAR_LOCK 就排在 `instance_on_member` / `in_instance` 前面放行。

探针（`%TEMP%\rv_g12`，用的是测试里的 Sim 和 `SheepOnly.only`）：副本 map 34，羊 B 在 20 码外，坦克的 attack 没被受理（`attacking` 为空，模拟被拒），这一轮在 B 身后 10 码出现一只没开打的怪 I。

```
羊还剩 9 秒：  lock=None ended=['sheep_yield'] by=C_fight/no_target             （重判生效，照旧等）
羊还剩 2 秒：  lock=B by=C_fight/far_lock/sheep_only  attack B
               "step out to Mob B 20 yd (only sheep left: its sheep 2 s more)"
同一轮的普通锁定：lock=B by=C_fight/far_lock/in_instance  不动
```

能走到这一步的情况很窄：坦克的攻击已经挂在锁定上时，坦克处于 `engaged`，根本不进远处目标表；普通锁定这时也一样会追过去。所以只有"攻击没被受理"或"攻击命令已过期"时才会出现。不过 G1-1 写的是"只在 `walk_clear` 通过时走过去，绝不拉别的怪"，副本的例外也应该只给睡着的羊。修法见问题 1。改完以后，羊在最后 2 秒就照普通的锁定处理（`instance_on_member` 会检查 `walk_clear`），这和改动前一样。

### busy 的标记文件（问题 2）

`_read` 遇到 Windows 正在替换文件（PermissionError）会重试 3 次，然后返回 None，`read_all` 就跳过这个文件（`marks.py:108-109`），不往 `problems` 里写。守护下一轮就会重读，问题不大；可 G2 用的是同一个 `read_all`。探针用 patch 让 `Owenfrost.json` 连续 busy，结果 `read_all` 返回 `sheep: None, problems: {}`。`SheepWatch` 对这次读取的结论是 `{'sheep': {}, 'error': None, 'fails': 0}`，`last` 也被清空了。

两边的后果不一样。walker 要连续 `calm_s`（3 秒）没有暂停理由才会走，下一次读到羊就重新暂停，`calm_since` 清零，所以这一次漏读不会让它出发。loot+ 的 `_auto_ok` 只看这一次读取（`runner.py:973`），会开出自动轮，`_begin` 写下窗口请求，并把 `auto_seq = fight_seq` 记上（`:1094`）。下一个 tick，`_a_reason` 读到羊，A 类零调用结束（`_plan` 不发命令，所以没人被派走）。可这场战斗的自动轮已经用掉了，和 loot+ README 说的"这场战斗的自动轮不会因此用掉"相反。羊后来被打（又是一场战斗）时，`fight_seq` 会加一，问题不大。如果羊到期后脱离了（没再打起来），这场的尸体就没有自动轮了。要撞上这个文件被替换的瞬间，概率很低。

### 长途移动和 loot+ 的等待、恢复

没有新的循环，等待期间也不发游戏调用：羊暂停走的是原来打架暂停的分支，在任何发送之前就返回；loot+ 的 A 类结束是零调用。额外的开销只是本地读文件：walker 只在 `_fight_reason` 为空时读（`engine.py:1839-1843`），`SheepWatch` 同一个 `now` 只读一次，loot+ 在副本里根本不读（`_auto_ok` 里 `_main_reason` 排在前面）。

### 文档和控制台文字

README、两份决策树、longmove 和 lootplus 的 README 和代码对得上，只有两处要跟着修：`sheep_far` 的 docstring（`tank.py:1244-1248`）和 4834a4c 说远处行的重判是多余的，问题 1 改完后这句要改；lootplus README 里"自动轮不会因此用掉"在 busy 读取那种情况下不成立（问题 2）。控制台新加了 `NODE.sheep_only`（两个节点共用"只剩被变羊的怪：开打"）、`NO_TARGET_WHY.sheep_yield`，以及 `LOOT_REFUSE` / `LOOT_HOW` 的 `sheep`，check.js 有对应的检查。`sheep_read` 行到不了控制台（问题 4）。

### 验证经过

所有测试和变异都在 worktree 里跑，一次只跑一个进程，Idle 优先级，`PYTHONDONTWRITEBYTECODE=1`。TEMP / TMP 设在 `%TEMP%\rv_g12\tmp_*`，每次跑完就删。每次开跑前都先等，直到没有别的命令行里带 `unittest` 或 `mutations_` 的 python 进程。第一次跑 `mutations_breath` 整表时，跑到第 100 行（都杀死），我的工具 30 分钟超时把它断了。临时副本是我删的。剩下的 36 行用同一个 harness 另起一次跑完：基线通过，36/36 杀死，所以整表是 136/136。另写了一个只读脚本，确认三张变异表每一行在 baa6b03 上都恰好匹配一次。最后 worktree `git status` 干净，没有 `__pycache__`。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py`：`sheep_left` / `sheep_lock` / `sheep_kept` / `sheep_lock_on` / `sheep_woken` / `sheep_why`、规则 `sheep_only`、FAR_LOCK 行 `sheep_only`、`healer_far_at`、`drop_sheep` 对只剩羊锁定的例外、`sheep_yield` 结束
- `decide/marks.py`：`woken` 种类，`read_all` 返回 `awake()` 处理后的结果
- `decide/trees/mage.py`：看到 `woken` 就撤掉自己的羊（`broken_at`）
- `longmove/sheep.py`（新）：`SheepWatch`
- `longmove/live.py`：`Live.sheep`（只读 `data/marks`）
- `longmove/engine.py`：羊暂停（`_sheep_reason`、`FIGHT_KEYS`、calm / 简报的 key）；`SWIM_QUIET` 改回原样
- `lootplus/runner.py`：拒绝 / 自动轮 / A 类结束 `sheep`，`NeverDestroy.READS` 加 `sheep`
- `heal-guard-app/renderer/renderer.js`、`test/check.js`：节点名、`sheep_yield`、loot 的 `sheep`
- 测试：`decide/tests/test_tank.py`（SheepOnly 21 个、表顺序）、`test_party.py`（SheepOnlyParty 2 个）、`test_mage.py`（3 个）、`longmove/tests/test_sheep.py`（14 个）、`lootplus/tests/test_sheep.py`（9 个）、`decide/tests/mutations_sheep.py`（65 行，新）、`mutations_hp0.py`（f3 / f3y 两行的目标文本）
- 文档：`decide/README.md`、`longmove/README.md`、`lootplus/README.md`、`决策树/Owentank-坦克-决策树.md`、`决策树/Owenfrost-法师-决策树.md`
- 完整 diff：`git diff 07db346 baa6b03`

</details>

live 工作树 `C:\Users\Administrator\Desktop\wow-formal-control`：开始时 HEAD 是 4ddba5c，结束时是 fd58c22。reflog 显示 `main@{0}: merge fd58c22: Fast-forward`，是别人在我审查期间把批次 1 和它的审查文件快进进去的，不是我。2 个已修改：`common/config.json`、`lootplus/config.json`。15 个未跟踪：`decide/skills/*.json.bak` 5 个，`r1.json`–`r10.json` 10 个，和预期一致。我只用 `git --no-optional-locks` 读过它。

部署（排在批次 1 之后）：先把 sheep-only 合到批次 1 最终上线的那一版上（问题 6）。如果那一版是现在的 fd58c22，直接合并；如果是修复轮，先解决文档冲突，再复跑 decide、check.js 和 `mutations_sheep`。然后在两场战斗之间一起重启五个守护：`marks.py`、`tank.py`、`mage.py` 五个守护都会加载。真要分批也安全，旧版本会忽略 `woken`。长途移动服务要重启（walker 和 loot+ 在同一个进程里），挑没有移动、没有拾取的时候。collector 可以不重启：mobtrace 只在进程启动时导入一次 `decide.marks`，不重启的话，trace 里被打上的羊照旧显示为 `sheep`，也看不到 `woken`，只影响以后查日志。控制台只改了 `renderer.js`，重新加载控制台窗口就行；如果整个重启控制台应用，它的子进程守护也会跟着重启。`heal_reach` 保持关闭，这批没有新开关。

VERDICT: APPROVED
