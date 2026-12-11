# 复审：sheep-only 修复轮（54fa8bd..e0fab4a）

审查范围：worktree `C:\Users\Administrator\wt\sheep-only`，分支 sheep-only，`git diff 54fa8bd e0fab4a`：合并 1840060（skill-fallback d9b693e）和 5 个修复提交 27279c3、54aca4e、cf96773、571b31c、e0fab4a。上一轮是 `reviews/review-sheep-only-20261211.md`（54fa8bd，APPROVED，低 1、低 2，细节 3、4、5）。依据是用户规则和 Supervisor 的决定（"坦克走去羊那里只在 walk_clear 通过时，否则原地等"；有怪被 Gouge 或羊旁边有闲怪时不触发）。行号按 e0fab4a。严重程度分 高 / 中 / 低 / 细节，把握程度分 confirmed / likely / possible。

修复轮把上一轮的两个低和三个细节都做了。坦克远处目标表的 `sheep_only` 行现在每轮自己查 `walk_clear`（`heal_reach` 打开时还查 `healer_far`），走不通由新行 `sheep_blocked` 原地等，`sheep_far` 还要求羊标记仍在。标记文件 busy（正被替换）时，`read_all(busy=True)` 把它记进 `problems`；只有 `Live.sheep` 这样读。合并 1840060 和 `git merge-tree` 的自动合并结果一致，只多了冲突那一处的解决，两边的测试一个没丢。五套单元测试、check.js、`mutations_sheep` 新增和改动的 14 行、`mutations_fallback` 在重叠区的 7 行，我都复跑了，结果和 worker 说的一致。

**Watch for:** 低 2 的修法把 busy 读送进了 G2 已有的"读失败、一只羊都不知道"那条路径，而这条路径不只挡"开始"。正在跑的 loot+ 轮次会按 A 类 `sheep` 结束：自动轮就此用掉，尸体没捡。没有羊时，长途移动也会开一次羊暂停，之后像打完架一样 calm 3 秒、做休息检查、重新规划（低，confirmed，两个探针都复现）。触发条件和原来的低 2 一样，要连续 3 次 PermissionError，但窗口变大了：原来只是"有羊时自动轮能开的那一个 tick"，现在是任何一轮 loot+ 的每个 tick、长途移动的每一步。另外，羊的最后 2 秒里，远处行只重查走路，不重查"只剩羊"本身：有了 Gouge 或新的怪时，副本里照样走向羊（细节，confirmed）。部署时注意 `heal-guard-app/main.js` 也改了，控制台要整个重启。

**Verdict**: APPROVED

## High-level view

低 1 修好了。羊的最后 2 秒里，闲怪靠近、或者坦克的攻击被拒时，`sheep_only` 行先查 `sheep_walk_ok`，不通就落到 `sheep_blocked`，这一轮不发命令。`sheep_blocked` 只会出现在最后 2 秒，因为之前 `update_lock` 用同一组检查就让出了锁定；它最多持续到羊标记到期。标记到期或被法师撤掉，`sheep_far` 不再成立，交给普通的行；法师续了羊，锁定按 `sheep_yield` 让出。探针里没有卡死。剩下的口子很窄：最后 2 秒里"只剩羊"这个前提本身不重判（问题 2）。

低 2 原来的场景修好了：有羊时，busy 读不会再开出自动轮，walker 也不会在文件 busy 期间走下一步。守护和 mobtrace 的读法没变：`decide/runner.py:309`、`:435` 和 `collector/mobtrace.py:62` 都不传 `busy`，`read_all` 对 busy 文件照旧直接跳过、不进 `problems`（`decide/marks.py:117-120`），`test_infra.BadMarks` 两种读法都测了。新问题出在"什么羊都不知道"的那一半（问题 1）：G2 的两个使用方把 `unknown` 当成了"有羊"，会结束已经在跑的事。

细节 3、4、5 都照建议做了：`SWIM_QUIET` 加了 `sheep`；`sheep_read` 进了 `main.js` 的两个白名单，`renderer.js` 的 `sheepRead` 给长途移动和 loot+ 各一套文字；"最近的羊走不过去就选另一只"有了测试和变异行。

合并没有合丢东西，也没有互相打架。`tank.py` 只有 sheep-only 一边改过。`mage.py` 两边改的是不同函数：`sheep_update` 见到 `woken` 撤羊，`sheep_candidate` 跳过执行器标了 `invalid_on` 的怪。执行器的 `invalid_on` 只管技能文件里标了 `type_restricted` 的法术，坦克打羊用的是 attack，不是施法。四张变异表的每一行在 e0fab4a 上都恰好匹配一次。

<details>
<summary>Issues (3)</summary>

1. **读失败（包括 busy）在一只羊都不知道时，会结束正在跑的 loot+ 轮次，也会让长途移动新开一次羊暂停**（低，confirmed，探针）：`lootplus/runner.py:884-886` 对 `_sheep_why` 的任何文字都按 A 类结束，`unknown` 的文字也算（`:918`）；`longmove/engine.py:1864-1865` 让 `unknown` 变成 `sheep` 暂停，暂停会结束 walker 自己的拾取和 loot+（`:1747-1750`），恢复时走打完架那一套（`:1782` 起）。54aca4e 以前 busy 读算"读好了、没羊"，两边都不受影响。修法：`unknown` 只挡还没开始的事（自动轮、请求、walker 离开一个已有的暂停），不结束正在跑的一轮，也不在走路途中新开暂停。比如 `_a_reason` 只在 `got["sheep"]` 非空时结束；`_sheep_reason` 只在 `self.wait` 已经是 `FIGHT_KEYS` 里的暂停时才返回 `unknown` 的文字。再补两条测试：loot+ 轮次中途 busy 一个 tick；walker 没有羊时 busy 一个 tick。
2. **最后 2 秒里远处行只重查走路，不重查"只剩羊"**（细节，confirmed，探针）：`sheep_far`（`decide/trees/tank.py:1251-1257`）不看 Gouge 标记，也不看有没有别的可打的怪在打队伍。羊进了最后 2 秒、坦克的攻击又没挂上时，出现一只被 Gouge 的怪或一只新的醒着的怪在打 Owenheal，副本里 `sheep_only` 行照样 attack B；普通锁定这时会在 `in_instance` 先看 2 秒。要完全照"有 Gouge 不触发"做，就给 `sheep_far` 加上 `not c.marked("gouge")` 和"没有别的可打的怪在打队伍"，再补一个测试；不改的话，在 README 3b 里写明这个例外。
3. **控制台主进程改了**（部署）：`heal-guard-app/main.js:525`、`:527` 的白名单在主进程里，只重新加载窗口看不到 `sheep_read` 行，要整个重启控制台应用（它的子进程守护会跟着重启，正好和守护的重启一起做）。

</details>

<details>
<summary>Details</summary>

### 低 1：`sheep_walk_ok` 和 `sheep_blocked`

`sheep_go`（`tank.py:1268`）是 `sheep_far`（`:1251-1257`）加 `sheep_walk_ok`（`:1260`），`sheep_blocked`（`:1274`）是它的反面，表里紧跟在 `sheep_only` 后面（`:1410-1413`）。`sheep_walk_ok` 和 `sheep_left` 用的是同一组检查（`walk_clear`；`healer_far` 就是用锁定坐标的 `healer_far_at`），所以羊还剩 2 秒以上时，走不通的锁定在 `update_lock`（`:502`）就以 `sheep_yield` 结束了，碰不到 `sheep_blocked`。

探针用测试里的 Sim：羊 B 在 20 码外，还剩 3 秒；坦克的攻击每轮都不受理；下一轮 B 身后 10 码出现一只闲怪 I，之后一直站着。

```
            副本 map 34                         大陆 map 0
t=1001   far_lock/sheep_only   attack B        far_lock/sheep_only   attack B
t=1002   far_lock/sheep_blocked  不发命令       far_lock/sheep_blocked  不发命令      （剩 2 秒）
t=1003   far_lock/sheep_blocked  不发命令       far_lock/sheep_blocked  不发命令      （剩 1 秒）
t=1004-  far_lock/in_instance    不动           far_lock/coming 两轮，然后 other_wait  （标记到期，普通的怪）
法师在 sheep_blocked 那一轮续羊 10 秒：下一轮 lock=None，ended 加一条 sheep_yield，no_target
```

走不通时最多等到羊标记到期，羊醒了以后不会停在 `sheep_blocked`。大陆上标记到期后，`other_wait` 等满 4 秒会不查路走过去，这是普通醒着的怪本来的规则，不在这次 diff 里。

问题 2 和低 1 同根：最后 2 秒里 `update_lock` 不再调 `sheep_kept`，所以 `sheep_left` 里"哪里都没有 Gouge""在打队伍的全是羊"这两条也不再重判。探针，同样是副本、剩 2 秒、坦克的攻击没挂上：

```
另有一只 X 在打 Owenheal，被 Owenblade Gouge：   far_lock/sheep_only  attack B
另有一只醒着的 X 在打 Owenheal：                  far_lock/sheep_only  attack B
```

能走到这里的条件和低 1 一样窄：坦克的攻击挂上了的话，它处于 `engaged`，本来就在追 B。后果也小：B 两秒内就醒，坦克只是早一点走向本来就锁着的怪，离开了 X；普通锁定这时会在 `in_instance` 先看 2 秒。

### 低 2：busy 读和"一只羊都不知道"

读失败、又没有已知的羊时，`SheepWatch.check` 给出 `unknown`（`longmove/sheep.py:48`），最多 3 次。两个使用方对它的处理比"先别开始"更重。loot+ 的 `_a_reason`（`lootplus/runner.py:884-886`）只要 `_sheep_why` 有文字，就把正在跑的一轮按 A 类 `sheep` 结束。walker 的 `_sheep_reason`（`engine.py:1864`）返回一个 `sheep` 暂停：暂停当轮结束 walker 自己的拾取和委托出去的 loot+（`:1747-1750`），下一次读好以后照打完架处理，calm 3 秒、`loot_due`（`sheep` 在 `FIGHT_KEYS` 里，`:1782`）、休息检查，再 `_resumed(replan=True)`。

两个探针，哪里都没有羊，只让 `Owentank.json` busy 一个 tick：

```
loot+ 自动轮正在跑（尸体在 25 码外，Owenlight 在走）
  不 busy：stop A done "都捡完了"，loot 调用 1 次
  busy：   stop A sheep "读不到变羊标记（第 1/3 次），先不去捡"，loot 调用 0 次；之后 25 个 tick 没有再开
长途移动正在走
  不 busy：move_to 在第 0、2、7 秒
  busy：   pause key sheep "读不到变羊标记（第 1/3 次）：先等一下"，第 0-3 秒没有 move_to
           → calm → resume（休息检查）→ 重新规划，第 4 秒才接着走
```

54aca4e 以前，这次 busy 读算"读好了、没羊"，两边都照常。读出异常、文件坏了，从 G2 起就走这条路；上一轮我只看了开始的那道门，漏了它也会结束正在跑的事。实际中坏文件几乎不会出现（写的人整文件替换），busy 是唯一会偶尔发生的读失败，所以这次修法让这条路真的走得到。后果和原来的低 2 一样（这场战斗的自动轮用掉），只是窗口变大了。walker 那边多一次 3-4 秒的停顿和一次重新规划；如果有人蓝或血低，还会在路上休息。

### 合并 1840060

`git merge-tree --write-tree 54fa8bd d9b693e`（只在内存里合并）得到的树和 1840060 只差 `决策树/Owentank-坦克-决策树.md`，差的就是冲突那 5 行。解决的结果是：5.4 用 sheep-only 的说法（"又不满足只剩羊那一条"），保留新的 5.4a `sheep_only` 行，5.5 用修复轮的嘲讽文字（"视线或目标无效被拒时……Taunt 没有类型限制"）。其余 7 个两边都改过的文件全是自动合并。`decide/tests` 里的测试方法数：07db346 是 1504 个，sheep-only 加 26 个，skill-fallback 加 27 个，合并后 1557 个，修复轮再加 6 个，正好是实际跑出来的 1563 个。

批次 1 和变羊逻辑的交互：Kidney Shot 的 `stun` 标记不在 `asleep` 里，被晕的怪在打队伍、又没睡着，`sheep_left` 不会触发，坦克照常把它当可打的锁定。打上的羊再嘲讽时，走执行器的 A2 同目标跳过，和其他锁定一样。`mutations_fallback` 里落在 `mage.py`、`context.py`、坦克嘲讽和 A2 上的 7 行在 e0fab4a 上全部杀死，基线也通过。

### 新测试和变异行

新测试对得上修的点：`SheepOnly` 加了 5 个（探针的副本和大陆、最后 2 秒的 30 码、标记没了、细节 5、打上后 `woken` 丢失），`BadMarks`、`LiveSheep`、`Walk`、`AutoRun` 各加了 busy 的场景，`Walk` 还加了游泳文字，check.js 加了 `sheep_blocked` 节点和 `sheep_read` 的文字、白名单。我挑了 `mutations_sheep` 里新增的 10 行和跟着改的 4 行（远处行两行、`Live` 两行），基线通过，14/14 杀死。

`g1 low 1: no row sheep_blocked` 只靠节点名杀死。没有这一行，那 2 秒里普通的行也是不动：副本里是 `in_instance`，大陆上是 `coming` 头 2 秒的观察。所以测试钉住的是走哪一行，不是"走没走"；这一行是兜底，现在的行为不依赖它。

没测到：问题 1 的两个场景（loot+ 轮次中途 busy、walker 没有羊时 busy），问题 2 的 Gouge 和新怪场景。

### 验证经过

都在 worktree 里跑，一次只跑一个进程，Idle 优先级，`PYTHONDONTWRITEBYTECODE=1`，TEMP / TMP 设在 `%TEMP%\rv-sheep2\tmp_*`，每次跑完就删。每次开跑前都确认没有别的命令行里带 `unittest` 或 `mutations_` 的 python 进程。decide 1563、longmove 718、lootplus 381、collector 318、common 179 全部 OK；`node heal-guard-app/test/check.js` 724 通过，3 个失败是已知的（没有 logs/）。`mutations_sheep` 选 14 行，基线通过，14/14 杀死；`mutations_fallback` 选 7 行，基线通过，7/7 杀死；两份副本里都是 0 个 `__pycache__`。另写了一个只读脚本，确认 `mutations_sheep`（75 行）、`mutations_fallback`（104 行）、`mutations_hp0`（77 行）、`mutations_breath`（136 行）每一行在 e0fab4a 上都恰好匹配一次。探针只用测试里的 Sim、SheepWorld 和 loot+ 的假世界，标记写在临时目录。live 工作树我没有碰，只在 worktree 里用 `git --no-optional-locks` 看了 `main` 指向 d9b693e。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py`：`sheep_far` 要求羊标记还在，新的 `sheep_walk_ok` / `sheep_go` / `sheep_blocked`，FAR_LOCK 加 `sheep_blocked` 行
- `decide/marks.py`：`BUSY`、`READ_TRIES`，`read_all(busy=True)` 把 busy 文件记进 `problems`
- `longmove/live.py`：`Live.sheep` 用 `busy=True`
- `longmove/sheep.py`：docstring（busy 算读失败）
- `longmove/engine.py`：`SWIM_QUIET` 加 `sheep`
- `heal-guard-app/main.js`：`LONGMOVE_ONLY`、`LOOT_ONLY` 加 `sheep_read`
- `heal-guard-app/renderer/renderer.js`：`NODE.sheep_blocked`，`sheepRead`
- 测试：`decide/tests/test_tank.py`（SheepOnly 5 个、表顺序）、`test_infra.py`（BadMarks 1 个）、`longmove/tests/test_sheep.py`（3 个）、`lootplus/tests/test_sheep.py`（1 个）、`heal-guard-app/test/check.js`、`decide/tests/mutations_sheep.py`（新增 10 行，改 4 行）、`mutations_breath.py`（fu x12 的目标文本）
- 文档：`decide/README.md` 3b / 11.2a / 11.2b，`决策树/Owentank-坦克-决策树.md` 第 1 节和 2a / 2b 行，`longmove/README.md`、`lootplus/README.md`、`heal-guard-app/README.md`
- 合并 1840060 带进来的 skill-fallback（d9b693e，已另审、已上线）：`decide/execute.py`、`rogue.py`、`skills.py`、技能文件等，这里只看了和 sheep-only 的交互
- 完整 diff：`git diff 54fa8bd e0fab4a`

</details>

部署：live 的 `main` 是 d9b693e，是 e0fab4a 的祖先，可以直接快进。和 d9b693e 比，运行时改了的文件是 `decide/marks.py`、`decide/trees/tank.py`、`decide/trees/mage.py`、`longmove/engine.py`、`longmove/live.py`、`longmove/sheep.py`、`lootplus/runner.py`、`heal-guard-app/main.js`、`heal-guard-app/renderer/renderer.js`。五个守护要在两场战斗之间一起重启（真要分批也安全：旧版本会忽略 `woken`）。长途移动服务要重启，walker 和 loot+ 在同一个进程里，挑没有移动、没有拾取的时候。collector 可以不重启，不重启的话 mobtrace 看不到 `woken`，只影响以后查日志。控制台要整个重启应用，因为 `main.js` 改了（问题 3）；它的子进程守护会跟着重启，可以和守护的重启合成一次。`heal_reach` 保持关闭，这批没有新开关。

VERDICT: APPROVED
