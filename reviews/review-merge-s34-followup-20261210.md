# 复审：起步阶段在岸上等主力出水的人交给 `_shore_back`（merge-s34，5fabd8c）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-merge34`，分支 merge-s34，`git diff 6669913..5fabd8c`（一个提交，4 个文件：`longmove/engine.py`、`longmove/README.md`、`longmove/tests/test_water.py`、`decide/tests/mutations_small4.py`）。依据：`reviews/review-merge-s34-20261210.md` 唯一的中（起步阶段 D' 把在游泳的主力按在水里，治疗、法师在岸上等它），Supervisor msg_f15b3db74045 (1)（交给 `_shore_back`）。行号按 5fabd8c。

交接放在上次建议的位置（`_start_hold` 里，`loose` 算完、起步等待开始计时之前），谁能交、什么时候不交，全由 `_shore_back` 自己原有的判断决定，D' 其他情况下的等待一行没动。交接那一轮不再发 W6a 的 lift，这个例外只管交接那一轮。测试在 D' 开、关两种配置下都跑，新加 5 个起步阶段的测试，3 行新变异都被杀。复跑全部通过。我没有找到要改的地方。

**Watch for:** 没有阻塞问题。部署前要知道两点，README 都写了：起步阶段碰上这种情况，几秒内就停下并记一处水下记忆，在同一个地方 40 码内重新出发会被拒；起步等待和 `_shore_back` 各有自己的 40 秒，治疗先浮在水面、后来才上岸时，最多约 80 秒才停下。合并到线上 main c9b7dd7 时，试合并只有 `longmove/engine.py` 的 import 块冲突（两边都留）；之前预计会冲突的 `check.js` 396–402 行在试合并里没有冲突。

**Verdict**: APPROVED

## High-level view

交接只在 D' 本来要停步等人的那一刻起作用。`_shore_back` 要求主力在游泳、不在船上，等的人在 `follow_skip` 里，而且他的守护说 `ashore` 为真；这几条有一条不满足，就照旧走 D' 的起步等待。交接以后，每一轮由 `_walk` 3082 那次 `_shore_back` 接着做。

lift 的例外写在起步等待那个分支里面（3162），只管交接那一轮。守护没有发布等待时，起步等待照旧发 lift，测试里有这个对照。

ShoreBack 的 7 个测试现在默认开着 D' 跑，关掉 D' 的作为 subTest；新类 ShoreBackAtTheStart 覆盖起步阶段 11 码、起步结束以后的 8–30 码、`_plan_walk` 的第一步、主力在船上、交接那一轮不发 lift。small-4 自己的 `test_water.py`（6e7d36c）放到这棵树上有 2 个失败，断言的都是 Supervisor 这次改掉的几何条件，可以接受。

合并到 c9b7dd7：两边都改了的文件有 6 个，按文件三方合并只有 `engine.py` 的 import 块冲突。试合并出来的树上，longmove 669、lootplus 332 都通过，check.js 用线上日志的副本跑，11,367 条通过、0 条失败。

<details>
<summary>Issues (0)</summary>

没有要改的。

</details>

<details>
<summary>Details</summary>

### `_start_hold` 交给 `_shore_back`（engine.py 3255–3262）

```python
        if self._shore_back(mem.get(self.main) or {}, mp, now, loose):
            w["start_wait"] = None
            return True
```

`loose` 是起步阶段离主力超过 `max(start_group_yd, follow_yd)`（8 码）、不超过 100 码，活着、在同一张图、不在飞、不在船上的同伴。`_shore_back`（2837–2842）的判断和 small-4 一样：主力的 status 说在游泳、不在交通工具上；等待只认 `follow_skip` 里的人，`ashore` 要为真；有多个时取最远的那个。所以 D' 原来的等待在下面几种情况下都照旧：治疗、法师还浮在水面（`ashore` 为假），守护不发布等待（还没重启的守护），等的人是骑士或盗贼，主力在岸上，主力在船上。主力在船上这一条，测试是直接调 `_start_hold`，因为真实的移动里有人在船上时整个步行会先暂停（`_pause_reason` transport）。

调用顺序我逐个查过：`_plan_walk` 的调用点（3109、3134、`_strike` 里的 3463）和 3157 都在 3082 之后，而 `w["shore_back"]` 一旦设了，3082 每一轮都会返回 True。所以 `_start_hold` 调 `_shore_back` 时 `shore_back` 一定还没有设，不会出现一轮两个走回。

探针（`git archive 5fabd8c` 的副本，ShoreBack 的场景，默认配置）：

```
场景                                       shore_back           停下                          记下的点
从岸上走进水里                              第 3 秒，11 码，x -15   第 5 秒，到了 Owenheal 旁边     [-8,0,0]（下水前最后的干点）、[-15,0,0]（掉头处）
移动开始时主力已在水里（_plan_walk 第一步）   第 0 秒，11 码          第 2 秒，到了                  [-8,0,0]（走回时上岸的点）、[-15,0,0]（出发点）
治疗先浮在水面 15 秒，再上岸                  第 16 秒（起步等了 14 秒） 第 18 秒，到了                同上
```

第二行的结果和 README 新加的重启说明一致：主力一开始就在水里时，记下的是它走回时站过的干点和出发点，之后从岸边重新出发会被拒。第三行说明 `_shore_back` 的 40 秒从交接那一刻开始算，起步已经等过的时间不算，最坏情况是 40 + 40 秒，README 的 `group_yd` 一行和"出发这一段也一样"都写了。第一、三行都有一条 `wait key start`，然后直接是 `wait key shore_back`，中间没有 `resume key start`；W5 的等水在 3015 清掉起步等待时也是这样，控制台逐条显示事件、不配对。下面的重启检查里提了一句。

### 交接那一轮不发 lift（engine.py 3157–3166）

上面已经说明：跑到 3157 时，`w["shore_back"]` 只可能是这一轮 `_start_hold` 刚设的，所以 `if w.get("shore_back"): return` 只在交接那一轮起作用；`_shore_back` 立刻判成"到了"、停下的那一轮也一样，这时也不该在停下之后再发一步。如果不加这个例外，主力这一轮会收到两个 `move_to`，lift 在后，主力会朝水面上的下一步走，5 秒后 `_shore_back` 才重发走回。`test_the_handover_tick_sends_no_lift` 两边都测了：守护发布了等待时，主力这一轮只收到一个走回的 `move_to`，没有 lift；没发布时照旧 1 个 lift、1 个命令（`test_start.TheLiftAtTheStart` 的场景）。去掉这个例外的变异被杀。

### 测试，以及 small-4 自己的两个旧测试

ShoreBack 的三个对照（守护不发布、还浮在水面、主力在岸上）在 D' 开着时照旧是 D' 的 40 秒"掉队"（`wait key start`），没有 shore_back，这守住了"其他情况照旧"。去掉交接的变异（等于 8866109）被 `test_only_follow_skip_members_among_the_others_named` 等测试杀掉。

small-4 自己的 `test_water.py`（6e7d36c）在这棵树上是 45 / 47，和实现者说的一样：

- `test_the_main_walks_back_beside_the_healer_and_the_move_stops`：`11.0 not greater than 30.0`。它断言走回在 30 码外才开始，现在起步阶段是 11 码，这正是这次决定改的。
- `test_a_wait_of_a_member_longmove_follows_itself_does_not_count`：`'Owenlight 掉队 20 码，等了 40 秒没跟上'`。场景把 Owenlight 固定在岸上，直到主力离他 30.5 码才放开；D' 开着时，主力离任何同伴超过 8 码就停步，停在 x -15，离他 20 码，永远到不了 30.5 码。这是场景自己造成的死等：真实的移动里，长途移动会给骑士、盗贼发 follow 把他们带过来。这个测试要守住的行为是"骑士、盗贼的等待不算、不走回、不记水下记忆"，合并后的副本里 D' 开（8.5 码放开）和 D' 关（30.5 码）两种都检查了。

这两个失败可以接受，不要把 small-4 原来的文件搬回来。

### 复跑

都在私有目录 `C:\Users\Administrator\AppData\Local\Temp\m34rev2\` 里跑，一次一个进程，Idle 优先级，`PYTHONDONTWRITEBYTECODE=1`，TEMP / TMP 指向私有目录。

```
git archive 5fabd8c 的副本
  longmove（discover）                       662 OK（42 秒）
  test_water + test_start                    94 OK
  small-4 的 test_water.py（6e7d36c）          47 个里 2 个失败（就是上面两个）
mutations_small4.py（worktree 的脚本，自己复制一份，分三段依次跑，每段先跑自己的基线）
  第 0–55 行     基线通过（test_breath），55 / 55 被杀，1,266 秒
  第 55–110 行   基线通过（test_breath、test_shared_follow、test_follow_resend、test_water），55 / 55，757 秒
  第 110–153 行  基线通过（test_water、test_breath），43 / 43，373 秒
  共 153 / 153，没有 NOT APPLIED，副本里 0 个 __pycache__
  新的 3 行：不交接 → ShoreBack.test_only_follow_skip_members_among_the_others_named 失败；
             交接时不清 start_wait → test_no_handover_for_a_main_aboard；不发 lift 的例外去掉 → test_the_handover_tick_sends_no_lift
```

没有重跑：decide 全套、mutations_small2（这个提交没有改 decide 的代码；变异基线里跑过 test_breath、test_shared_follow、test_follow_resend）。

### 线上目录

`git -C C:\Users\Administrator\Desktop\wow-formal-control --no-optional-locks`：HEAD 是 c9b7dd7（2026-12-10 22:34:57 +0000，"Merge branch 'small-5' into deploy-56"，即 f297c2b + small-5 / small-6）。审查开始和结束时 status 都是 11 个修改（route/ 下 9 个、`lootplus/config.json`、`common/config.json`）和 15 个未跟踪（5 个 `decide/skills/*.json.bak`、`r1.json`–`r10.json`），和预期一致。我没有在线上目录建文件，`logs/*.jsonl` 是复制到私有目录读的。

### 合并到线上 main c9b7dd7

merge-base 只有一个，就是 f297c2b。c9b7dd7 比它多 15 个提交，改了 21 个文件；merge-s34 比它改了 39 个文件。两边都改了的文件有 6 个。我在私有目录里用 `git merge-file` 逐个文件做了三方合并（base 是 f297c2b），再用"5fabd8c + 这 6 个合并结果 + c9b7dd7 单独改的 15 个文件"拼出一棵树来跑测试。worktree 和线上的仓库都没有动。

`longmove/engine.py` 只有一处冲突，在 import 块，紧跟在 `from longmove import danger as danger_mod` 后面：我们这边加了 `from longmove import water as water_mod`，线上加了 lootplus 的 try 块。两边都留，`water_mod` 一行在前：

```python
from longmove import danger as danger_mod
from longmove import water as water_mod
try:            # pure: loot+'s first-looter rule for the walker's own looting (B); loot+'s trouble never stops the move
    from lootplus import bags as lp_bags
    from lootplus import config as lp_config
    from lootplus import plan as lp_plan
    LP_RULES_ERROR = None
except Exception as _e:  # noqa: BLE001  review-small5-small6-followup-20261210 low 3: the old pick, said once
    lp_bags = lp_config = lp_plan = None
    LP_RULES_ERROR = f"{type(_e).__name__}: {_e}"[:160]
```

线上对 `engine.py` 的其他改动都是拾取相关的（模块 docstring 80–82、`__init__` 358–373、Walker 的拾取 1613–1877、`loot_corpses` 3710 以后），不碰 `_walk`、`_start_hold`、`_shore_back`、`_air_track`。没有哪个变异脚本的匹配文字落在 import 块里。

`heal-guard-app/test/check.js` 在试合并里没有冲突。线上改的是 f297c2b 的第 396 行（loot+ 的 bare kinds 列表里加了 `'after'`），我们改的是第 400 行和 402–408 行（longmove 日志源的注释、样例行和 deck_* 的检查），中间隔着 3 行没改的，合并结果两边的改动都在。如果合并时 git 还是在这里报冲突（比如配了别的 diff 算法），两边都留。其余 4 个文件自动合并：`live.py`（线上在 `member_view` 247 行加了 `bags`，我们改的是 `Live` 的别处）、`README.md`（线上只改了第 71 行 loot+ 方式 2）、`tests/test_engine.py`（线上在 5362 行给 `Loot` 加了 100 行）、`renderer.js`（线上改的是 `formatLoot` 831–869）。

试合并的树上：longmove 669 OK（按 AST 数：我们 662 + 线上新加 7，两边都没删测试），lootplus 332 OK（和线上一样），check.js 用线上 `logs/*.jsonl` 的副本（22:36 重启以后的 4,524 行真实日志）跑，11,367 条通过、0 条失败、0 行没有格式（只有 merge-s34 的话是 11,349 / 0）。真正合并以后，在合并结果上再跑一遍 longmove、lootplus、check.js 和 `mutations_small4.py` 的 c 组。

部署（线上 c9b7dd7 换成合并后的头）：要重启五个守护（decide）、长途移动服务（longmove；它从 c9b7dd7 起也加载 lootplus 的规则）、控制台（`heal-guard-app/main.js` 改了）。merge-s34 没有改 collector、common、lootplus、route 的代码，也没有改任何 `config.json`，和线上目录的本地修改不重叠。上次复审"部署清单"里的说明和重启后检查都还适用，第 4 条补一句：起步阶段碰上时，`shore_back` 前面可能有一条 `wait key start`（通常 1 秒；治疗先浮在水面时会更久），之后没有 `resume key start`，几秒内 `shore_back_end` 并停下，而不是 40 秒后"掉队"。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`_start_hold` 在开始等之前先交给 `_shore_back`，交接了就清掉 `start_wait`（3255–3262）；`_walk` 交接那一轮不发 lift（3162–3163）；模块 docstring、`_shore_back`、`_start_hold` 的 docstring。
- `longmove/README.md`：D' 段末尾一句；`_shore_back` 段下的"出发这一段也一样"和重启说明；`group_yd` 一行。
- `longmove/tests/test_water.py`：ShoreBack 默认开 D'，关 D' 作为 subTest（`DOFF` 345），`behind()` 的放开距离按配置（466）；新类 ShoreBackAtTheStart（538–711）。
- `decide/tests/mutations_small4.py`：c 组新加 3 行（362–369）。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-merge34 diff 6669913..5fabd8c`。

</details>

VERDICT: APPROVED
