# 审查：队友轨迹要接得上（C）和怪物目标追踪（D）（301d393..37d4f11）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-spotcd`，分支 spot-trail-cd，`git diff 301d393 37d4f11`：a2f353c（C 过滤和 path_plan 兜底）、3892738（D 追踪）、adcaaae（文档）、37d4f11（变异和测试）。依据是 Supervisor msg_3430340156c4 / msg_bcbdb7827062 的批示。行号按 37d4f11。严重程度分 中 / 低 / 细节；把握程度分 confirmed / likely / possible。

C 在 `realspots.choose` 里给每个队友轨迹点加了一道判断：这条轨迹要在平面 4 码、高度 3 码内碰到走的人"自己走过的路"（现在站的地方，接着自己的轨迹从新到旧），沿走过的线估算的路程不能超过 max(直线 × 1.5, 直线 + 10 码)，否则淘汰为 `not_joined` / `detour`，目的地仍是真实点。后退（`retreat=True`）被过滤得一个不剩时，开关 `spot_path_check`（默认关）打开才问一次 `path_plan`。D 在采集器写完快照后，战斗轮每轮往 `logs/mobtrace.jsonl` 写一行，另有读取脚本，不改行为。事故场景在 301d393 上确实走去下层小路，在新代码上原地不动。decide 1464、collector 301、common 179 全过，`mutations_spotcd` 89/89 杀死。

**Watch for:** 过滤不只加在后退上，也加在 approach / step-in（治疗 C2_danger/approach、C4_heal/approach，法师 C4_step_in、C3_rescue/step_in、C5_wand/step_in），超出批示的"后退 / 安全点"范围。这些规则没有 path_plan 兜底，过滤删光就"不走"。把被改写的三个 approach 旧测试的原轨迹放回去（空地，没有墙）：治疗不去给 50 码外 55% 血的 Owenblade 治疗，法师不走进射程（中，confirmed，探针）。这些规则里队友"现在站的位置"不判，过滤在那里只挡了一半（confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

连通判断按"走过的线"做：两条轨迹都在相邻点之间每 2 码取一个位置，路程 = 沿自己的路退回到交汇处 + 交汇处的间隙 + 沿队友轨迹走过去。空地上这个路程偏长，所以误判只会多删，不会多放。把 live 的守护文件复制出来离线跑（08:09 和 08:18 UTC，队伍在丹莫罗和铁炉堡赶路，没有战斗）：队伍里的人当走的人，40 码内 84 个队友轨迹点一个没删；全部点里删掉 38–48%，几乎都在 40 码外。战斗中的比例这次没有样本。

范围是这次唯一挡上线的问题。后退删光时可以问 path_plan（开关开着），站着也能治疗、能打；approach 删光就够不到人，也没有兜底。三个被改写轨迹的旧测试（`test_healer.py:898`、`test_party.py:214`、`:230`）恰好都是 approach，原轨迹在新代码上都"不走"。最小的修法是只在 `retreat=True` 时过滤，盗贼和 approach 回到 301d393。

path_plan 兜底一轮最多一次真调用：限频按这一轮的 now0，第二遍决策用同一个 now0（探针确认）。代价是这一轮的动作要等它，而"1 秒超时"是每个 socket 操作的超时，换连接时会更久。

D 的写入失败和改名失败都兜住，不影响快照；读者开着旧文件时改名报 WinError 32，下一行再试，这一行照写。它记的是记录里的字段，而两条闪烁的规则还排除有 sheep / gouge 标记的怪，标记不在追踪里。最多留两份 20 MB，高峰时约 1.8 小时。

事故测试把 Owenheal 放在下层小路，日志说它在坡道上；换成日志的位置，新旧代码的结果都不变。

<details>
<summary>Issues (8)</summary>

1. **过滤加到了 approach / step-in**（中，confirmed）— `choose` 对所有调用都判 `joined`（`decide/trees/realspots.py:284-293`），approach（`healer.py:299`）、step-in（`mage.py:590`）删光就"不走"（`healer.py:610`、`:623`、`:760`、`:769`，`mage.py:630`），没有兜底；member 点不判（`realspots.py:234`），同一条不通的路仍可经队友站位选中。修法：只在 `retreat=True` 时过滤（或对非后退把 `joined` 当排序键），把 `test_healer.py:898`、`test_party.py:214`、`:230` 的原轨迹放回去当回归用例；要保留扩展，先请 Supervisor 明确接受"不走"的代价。
2. **事故测试的 Owenheal 位置和日志不符**（低，confirmed）— `test_spot_trails.py:76` 把锚点放在下层小路 (-700, 551, -294)，日志算出来它在坡道上约 (-705.2, 533.9, -281.6)。修法：改成这个位置（探针：结果不变），注释写明怎么算的。
3. **path_plan 的"1 秒超时"不是整次调用**（低，confirmed）— `PATH_TIMEOUT_S`（`decide/execute.py:136`）作用于每个 socket 操作（`collector/mcp.py:7-10`），重连时这一轮的动作等得更久；`decide/README.md:76` 写"超时 1 秒"。修法：文档写清，或给这一次调用加墙钟上限。
4. **追踪看不到 sheep / gouge 标记**（低，confirmed）— 盗贼 `protect_plan`（`rogue.py:406`）和骑士 `rescue_target`（`paladin.py:394`）都排除 `S.asleep(c)`，追踪只写记录字段。修法：`collector/README.md` 写明"追踪不闪时查标记"；需要时另批把标记写进追踪行。
5. **追踪保留时间短**（低，likely）— 20 MB 加一份旧文件（`collector/mobtrace.py:27`、`:72-82`），高峰约 1.8 小时，其他日志经 `logfile.py` 留 30 天。修法：用 `logfile` 的归档方案，或调大上限 / 份数。
6. **读脚本和改名的竞态**（细节，confirmed）— `scripts/mobtrace.py:40-44` 先读 `.1` 再读当前文件，两次之间改名会漏掉刚改名的那份。修法：读完再看一眼 `.1` 的大小 / 修改时间，变了就重读。
7. **path_check 采用的点显示两个路程**（细节，confirmed）— `realspots.py:314` 也给它写 `way_yd`，`renderer.js:592` 显示"沿走过的路约 90.6 码"，旁边是 path_plan 的 45 码。修法：path_check 采用时不写 `way_yd`，或标明是走过的线的估算。
8. **realspots 文档的距离**（细节，confirmed）— `realspots.py:19` 写"15 yd away in a straight line"，日志和 README 是直线 40.9 码。修法：改成 40.9。

</details>

<details>
<summary>Details</summary>

## 过滤的范围：approach / step-in 变成"不走"

批示说的是"后退 / 安全点只用接得上的队友轨迹"。实现里 `choose` 对每个通过规则自身条件的队友轨迹点都调 `joined`（`decide/trees/realspots.py:284-293`），所以 approach、step-in、盗贼 C4_threat 也被过滤，而 path_plan 兜底只给 `retreat=True`（`:297`）。

后退和 approach 删光以后的处境不一样（confirmed）。治疗安全点删光，原地治疗；法师冰环后撤删光，原地打。approach 删光是"no walk"：治疗 C2_danger/approach 交给后面的规则（`healer.py:610`、`:623`），C4_heal/approach 跳到下一个人（`healer.py:760`、`:769`），40 码外的人一直没人治；法师 step-in 返回 `nothing`（`mage.py:630`），C5_wand/step_in 返回 HOLD。对 approach 来说，走一条长路仍是在靠近要治的人，"不走"更糟。

探针把三个被改写的旧测试换回 301d393 的轨迹，在新代码上跑（脚本只在私有 TEMP）：

```
治疗 approach（test_healer Fixes20261204.test_5，旧轨迹）
  none C4_heal/approach  dropped {..., not_joined: 1}  fallback "no walk"  -> by C6_nothing
  给治疗补一条从西边沿 y=0 走来的自己的轨迹：结果一样（队友轨迹的起点离它 5 码，JOIN_YD 是 4）
法师 step-in（test_party S5IdleMobs.test_mage_step_in_spot，旧轨迹）
  none C4_step_in  dropped {..., detour: 2}  fallback "no walk"  -> by C4_nuke
```

两个场景都是空地。北边那条路直走就到，旧代码走过去；新代码里坦克的轨迹先到东头再折回北边，按走过的线算是绕路。worker 改写了轨迹让它们接得上，断言没动，行为变化就被藏起来了。

approach 的候选里还有队友现在站的位置，`joined` 不判（`realspots.py:234`）。事故那种"旁边另一条不通的路"，在 step-in 里仍会经 Owenlight / Owenheal 站的位置被选中（confirmed，代码）。

盗贼 C4_threat 的候选是坦克的轨迹点和坦克站的位置，都要在坦克 3.5 码内（`rogue.py:185-198`）。轨迹点被删时回落到坦克站的位置，和被删的点在同一块地上；两份 live 样本里坦克 3.5 码内一个坦克轨迹点都没有。

只在 `retreat=True` 时过滤是一行改动，三个旧测试可以原样放回当回归用例。如果 Supervisor 要 approach 也用连通判断，建议当排序（接得上的先选），删光时仍用接不上的点。

## 连通估算和它在 live 轨迹上的代价

拐角处 10 码的一段直线最多切进去约 3.5 码，墙后 4 码内、高差 3 码内的平行路可能被判成交汇（possible），这条轨迹就按旧行为放行，不会比 301d393 差。多删的情况有两种：走的人自己刚绕过路（`test_mage.py:653` 的注释：坦克的轨迹只在冰霜新星的地方接上，沿绕的路退回 39 码，成了 detour），或者队友轨迹起点离它超过 4 码而它自己的轨迹不经过那里（上面的 approach 探针）。

离线估计：把 live 的 `data/guards/<五人>.json` 复制到私有 TEMP，对每个人当走的人用新的 `realspots.joined` 判每个队友轨迹点。08:09 的样本在丹莫罗，每人 28 点：452 个队友轨迹点删 173 个（38%），40 码内 36 个一个没删。08:18 的样本在铁炉堡，每人 64–66 点：1296 个删 628 个（48%），40 码内 52 个删 4 个，这 4 个都是离队、独自在丹莫罗的 Owenblade 当走的人。远处被删的点有两类：传送之前的旧点（自己的路在第一个断开处截止），和盘山路回头处的 detour（Owenheal 当走的人，坦克第 15–17、27–28 点，直线 124–213 码，估算 195–369 码）。战斗中、队员散开时的比例没有样本，这是这份估计的缺口。

## 事故测试

把 301d393 用 `git archive` 解到私有 TEMP，放进新的 `test_spot_trails.py` 跑：`Incident.test_the_walk_off_no_longer_goes_to_the_lower_path` 失败，动作是走去 `[-678.0, 542.0, -286.3]`；`HealerSafeSpot.test_a_point_of_a_trail_that_does_not_join_is_logged_not_joined` 也失败。

测试把 Owenheal 放在下层小路 (-700, 551, -294)（`test_spot_trails.py:76`），离法师 24.4 码、离选中的点 25.0 码（confirmed）。日志 `decide_Owenfrost.jsonl` 07:05:14.92 的 pick 行写的是 `yd_now` 14.6、`yd_from_spot` 28.8；07:05:19.77 卡住时法师在 (-705.1, 534.7, -281.4)，Owenheal 离它 1.4 码。两者都指向坡道上约 (-705.2, 533.9, -281.6)。探针把锚点换成这个位置：旧代码（`joined` 打桩成全放行）仍走去 (-678.0, 542.0, -286.3)、walk_yd 40.9、合格 2 个；新代码仍原地不动、`detour` 2。结论不变，只是场景和日志对不上。

## path_plan 兜底：一轮最多一次，但会让这一轮等

`Executor.path_plan` 的限频用 `ctx.now`，第一遍和第二遍决策都是 now0（`runner.py:304`、`:431`），第一遍问过后第二遍只能拿缓存或 None。探针（治疗 Sim，`spot_path_check` 和 `second_action` 都开）：回答太长、抛 TimeoutError、0.8 秒后回答可用，三种情况三轮里都只调用一次；0.8 秒那次这一轮用了 810 ms，动作仍只有一个。

等待时间比文档写的长（confirmed，代码和 mcp.py 文档）。`PATH_TIMEOUT_S` 1 秒（`execute.py:136`）设在 `client.timeout` 上，而 `collector/mcp.py:7-10` 说这个超时作用于每个 socket 操作；连接被丢之后重连时，连接、握手、读各自最多 1 秒。README 写的是"超时 1 秒"（`decide/README.md:76`）。开关默认关；开之前要知道，最需要快的法师低血量 C2_survive 正是会问的规则之一。

## 怪物目标追踪：改名冲突、能看出什么、留多久

探针在私有 TEMP 实测：40 只怪一行 5.3 KB、每行 0.31 ms，对 300 ms 的一轮可以忽略。读者开着当前文件时改名成功；读者开着 `mobtrace.1.jsonl` 时 `os.replace` 报 PermissionError（WinError 32），被兜住，这一行照写，文件超过上限，读者关掉后下一行改名成功。追加写不受读者影响。读脚本先读 `.1` 再读当前文件（`scripts/mobtrace.py:40-44`），两次读之间正好改名，会漏掉刚改名的那一份（confirmed，代码）。

追踪写的是记录里的 target / attacking / pos / seen_by / nearest 和队员的 attackers / unseen，正是两条规则读的记录字段。两条规则还排除 `S.asleep(c)`，即 `data/marks` 里的 sheep / gouge 标记（`rogue.py:406`、`paladin.py:394`），这部分追踪看不到（confirmed）。追踪里不闪时，下一个嫌疑是标记，应在 README 里写明。

保留：20 MB 加一份旧文件（`collector/mobtrace.py:27`、`:72-82`），按 README 自己的高峰估计 22 MB/小时约 1.8 小时；其他日志经 `logfile.py` 归档留 30 天。几小时后才查的闪烁，数据可能已经没了（likely）。

## 对十条解读的判断

1. 按线每 2 码判交汇：合理。live 和守护文件的 `same_yd` 都是 10，点对点判会在同一条走廊漏掉交汇；`choose` 返回的仍是 `gather` 的真实点。
2. JOIN_YD 4、JOIN_DZ 3、ROUTE_FACTOR 1.5、ROUTE_SLACK_YD 10，等号算通过，直线按 3D：对后退合理。JOIN_DZ 3 小于记录的 CLIMB_YD 5 和 LEVEL_YD 6；等号和 3D 都有变异钉住。JOIN_YD 4 偏紧，旧 fixture 里队友轨迹起点离治疗 5 码就整条接不上；live 的长轨迹基本盖得住（40 码内 0/84 被删）。
3. 所有用到 "trail" 的规则都过滤：后退合理；approach / step-in 有风险（中：删光即不走，没有兜底，member 点不判）；盗贼 C4_threat 无害也没用（回落到坦克站的位置）。
4. 只算一跳：合理。误差方向是多删，自己的轨迹通常已经盖住队伍走过的路。
5. 代价：live 赶路样本里 40 码内不删（84 个里 0 个，离队的 Owenblade 另算）；真正咬人的是 approach（探针）和"自己刚绕过路"的后退（`test_mage.py:653`）。战斗中的频率没测到。
6. 六个旧测试改了轨迹、断言不变：三个后退的（`test_healer.py:348`、`test_mage.py:653`、`:733`）合理，新规则本来就要删那些点；三个 approach 的（`test_healer.py:898`、`test_party.py:214`、`:230`）不对，改写藏住了行为变化。FakeGame 的 `plan`、healer Sim 的 `settings` 只是测试接口。
7. 事故测试里 Owenheal 的位置：和日志不符，结果不受影响（低）。
8. path_plan 兜底：照批示实现。只在后退、删光、开关为 `true`；限频 10 秒、缓存 60 秒 / 3 码、出错不缓存、演练不问；门停着时不跑决策；它是查询不是动作；两遍决策一轮最多一次真调用。`decide/config.json` 和 `git show 301d393:decide/config.json`、live 文件逐键比较，只多两个 `false`，换行 LF 不变。缺点只有等待时间（低）。
9. 战斗轮多算"任一怪有目标"、attackers 加 unseen 子集、加 `nearest`：合理，`nearest` 能看出目标是不是因为换了看它的人而闪。缺口是标记（低）。
10. 量和改名：写入不拖慢一轮，失败不影响快照；改名和读者在 Windows 上会冲突（WinError 32），兜住、重试、不丢行。读脚本的竞态是细节，保留时间短是低。

其他要求核对的几项：过滤开销在 live 样本每人每遍 2.6–4.7 ms（85–260 个点），worker 的计时用例在 Idle 优先级下 6.8 ms；人造的极端密集轨迹（五人各 100 点挤在 20×20 码）要 99 ms，但记录会删掉回到 5 码内的往返（`common/trail.py:33` `RETURN_YD`），live 到不了这个密度。`c.flags` 的缓存每遍决策新建（新 Context，`runner.py:304`、`:431`），不串到第二遍。控制台文案和 check.js 与代码一致，只有 Issues 7；三份文档与代码一致，只有 Issues 3 和 8。

## 验证

所有进程一次一个、Idle 优先级、`PYTHONDONTWRITEBYTECODE=1`、TEMP/TMP 指向 `C:\Users\Administrator\AppData\Local\Temp\rv_spotcd\` 下的私有目录，每次跑完删除。

- `python -m unittest discover -s decide/tests -t .`：1464 OK（119 s）。
- `python -m unittest discover -s collector/tests -t .`：301 OK。
- `python -m unittest discover -s common/tests -t .`：179 OK。
- `python decide/tests/mutations_spotcd.py`：基线通过，89/89 杀死，副本里 `__pycache__` 0 个。
- `node heal-guard-app/test/check.js`：700 通过，3 个失败都是 worktree 没有 `logs/`，和已知一致。
- 301d393 副本（`git archive` 到私有 TEMP）上跑新的事故测试和治疗 not_joined 测试：都失败。
- 探针：旧 approach 轨迹、事故锚点、两遍决策的 path_plan 调用次数、过滤开销、追踪改名，脚本都在私有 TEMP。
- live 只读：`data/guards/*.json` 复制三次（08:12 那份五人站在同一点，没用）、`logs/decide_*.jsonl` 复制一次到私有 TEMP，`decide/config.json` 读取比较。

</details>

<details>
<summary>File map</summary>

- `decide/trees/realspots.py`：连通判断（`_stations` / `_pieces` / `_walker` / `_ways` / `joined`）、`path_check`、`choose` 加 `retreat` 和 `way_yd`。
- `decide/trees/healer.py`、`decide/trees/mage.py`：安全点、保命 / 冰环后撤的 `choose` 加 `retreat=True`。
- `decide/execute.py`：`Executor.path_plan`，限频、缓存、超时常量。
- `decide/context.py`：`Context.path_plan`，异常变成失败的回答。
- `decide/settings.py`、`decide/config.json`：开关 `spot_path_check` 的说明和两个 `false`。
- `collector/mobtrace.py`：追踪行、战斗轮判断、改名。
- `collector/runner.py`：快照后写追踪，每分钟统计加 `mobtrace`。
- `scripts/mobtrace.py`：按怪 / 队员列出每轮的时间线。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：淘汰原因、寻路核对、`way_yd`、追踪统计的文案和检查。
- `decide/README.md`、`collector/README.md`、`决策树/通用-决策流程.md`：文档。
- `decide/tests/test_spot_trails.py`、`collector/tests/test_mobtrace.py`、`decide/tests/mutations_spotcd.py`：新测试和变异。
- `decide/tests/test_healer.py`、`test_mage.py`、`test_party.py`、`test_decide.py`：六个旧测试改轨迹，FakeGame 加 `plan`，healer Sim 加 `settings`。

完整 diff：`git diff 301d393 37d4f11`。

</details>

发现：
- 中：过滤加到了 approach / step-in，删光即"不走"，没有兜底，member 点不判 — `decide/trees/realspots.py:284-293`、`:234`；`decide/trees/healer.py:299`、`:610`、`:623`、`:760`、`:769`；`decide/trees/mage.py:590`、`:630`；被改写的 `decide/tests/test_healer.py:898`、`decide/tests/test_party.py:214`、`:230`
- 低：事故测试的 Owenheal 位置和日志不符（结果不变）— `decide/tests/test_spot_trails.py:76`
- 低：path_plan 的 1 秒是每个 socket 操作的超时，这一轮可能等更久 — `decide/execute.py:136`、`collector/mcp.py:7-10`、`decide/README.md:76`
- 低：追踪看不到 sheep / gouge 标记 — `decide/trees/rogue.py:406`、`decide/trees/paladin.py:394`
- 低：追踪最多约 1.8 小时（高峰）— `collector/mobtrace.py:27`、`:72-82`
- 细节：读脚本和改名的竞态 — `scripts/mobtrace.py:40-44`
- 细节：path_check 采用的点显示两个路程 — `decide/trees/realspots.py:314`、`heal-guard-app/renderer/renderer.js:592`
- 细节：`decide/trees/realspots.py:19` 的"15 yd"应为 40.9 码

VERDICT: NEEDS_CHANGES
