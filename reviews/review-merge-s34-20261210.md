# 合并复审：small-2 修复 + small-3 + small-4 合成下一次部署（merge-s34，9a2e548..8866109）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-merge34`，分支 merge-s34，`git diff 9a2e548..8866109`：8e10fab（合入 small-4 6e7d36c，含合并时的修正）和合并后的 7472341、8806a5e、cba21aa、3ccfd77、2bb0aac、8866109。9a2e548 = 线上 main f297c2b + small-2 的 ad58008、c5f22bd + small-3（到 b3ee7e1），small-4 批准到 6e7d36c。三批本身不再重审，只看合并有没有丢掉或改变行为。依据：review-small4-followup2-20261210 "合并 small-3 + small-4 时要做的" 1–7；review-small3-followup4-20261210 的合并清单和低 2；review-small2-postapproval4-20261210 的低 1、信息 2；Supervisor 硬规则 msg_314d55adc34e / msg_3cd1b82ea22a（甲板不算干地，在船上不记干点、回气点，含 W5 `main_air`、W6a `main_dry`）和 msg_8cbe952e2525（点带地图，不跨图用）；审查期间的 msg_f15b3db74045（起步阶段交给 `_shore_back`；没有地图的旧点永远不用；船边没有自己来路归 small-9）。行号都按 8866109。严重程度分 中 / 低；把握程度分 confirmed / likely / possible。

合并没有丢东西：两边自 merge-base 8d24529 以来加的行都还在，或者是有意改写的；三批的测试一个没少；small-4 自己的 `test_breath.py` 在合并后的代码上全部通过；small-3 的两个船上探针在 8866109 和 9a2e548 上输出逐字相同。合并清单每一条都做了，硬规则和"点带地图"在守护、长途移动两边都有测试和变异。全套测试、check.js（线上日志副本，209,550 / 0）和 small2 / small3 / small4 / breath / danger 变异都通过、都被杀。唯一的问题是合并带出来的一个行为冲突。

**Watch for:** 起步阶段（small-2 的 D'，前 60 码 / 20 秒）主力在水里、治疗或法师在岸上等它时，D' 把主力按在水里，40 秒后以"Owenheal 掉队 11 码"停下，不记水下记忆（中，confirmed）。这是 small-4 中 2 修过的情形，合并后在起步阶段又回来了。ShoreBack 的 6 个测试是关掉 D'（`START_OFF`）才通过的；把 small-4 自己的 `test_water.py` 放到合并后的代码上跑，正好 ShoreBack 的 5 个测试失败。Supervisor 已定交给 `_shore_back`（msg_f15b3db74045 (1)）：交接放在 `_start_hold` 里、D' 开始等之前，测试在 D' 开着时跑。这个提交进来之前，这棵树不能部署。

**Verdict**: NEEDS_CHANGES

## High-level view

合并的解决方式两边都留。`shared.b_follow` 刚浮上来那一支用 small-4 的 `main_wet` 分支，它包含了 9a2e548 原来的"主力在掉气就不走过去"；small-2 的拒绝、停滞规则、ad58008 的反应余量和 c5f22bd 的 kept window 一字没动。路线检查在 small-3 剪过的路线上同时查危险和水。small-3 的船、甲板函数一行没改。small-3 只给主力加的 transport 规则搬进了 `on_dry_ground`，现在管所有队友，这是硬规则要的范围。

甲板规则在守护这边只是多一道保险：门控在船上本来就不跑决策树。真正改变行为的是长途移动：`_air_track` 在船上也跑，现在船上的读数、和在船上时看到的位置都不再成为 `main_air` / `main_dry`，`_shore_back` 不为船上的主力开始、也不算到了。米奈希尔的回放测试证明到岸后的第一次潜水不再回甲板上的点。回气点带了地图，别的地图或不知道地图的点跳过并记 `map`。

起步阶段的冲突来自两个各自批准的规则。small-4 的 `_shore_back` 只看离主力超过 `group_yd`（30 码）的人，small-2 的 D' 在起步阶段 8 码就停步等人；治疗在岸上 8–30 码等主力出水时，两边互相等到 40 秒。合并时说 ShoreBack 是"和 D' 无关的场景"而关掉 D'，其实测的正是这个交叉。

<details>
<summary>Issues (1)</summary>

1. **起步阶段的岸上等待没有交给 `_shore_back`**（中，confirmed）— 在 `_start_hold`（`longmove/engine.py:3222-3252`）算出 `loose` 之后、开始等之前，先调 `self._shore_back(mem.get(self.main) or {}, mp, now, loose)`，接手了就清掉 `w["start_wait"]`、返回 True；`_shore_back` 的 docstring 和 `longmove/README.md` 的 `group_yd` 一行写上"起步阶段是 `start_group_yd`"。ShoreBack 的测试改成 D' 开着跑（关着的留作 subTest），补起步阶段 8–30 码、`_plan_walk` 第一步、主力在船上三条测试，和一行"起步不交接"的变异。

</details>

<details>
<summary>Details</summary>

### 起步阶段：D' 把主力按在水里（实现者的第 (1) 点）

`_walk` 每一轮的顺序（`engine.py`）：W5 等人浮上来（3001–3064）→ `_follow`（3076）→ `_shore_back(mm, mp, now, far)`（3077）→ 掉队等待（3078–3087）→ ……→ 到了该发下一步时 `_start_hold`（3152；`_plan_walk` 的第一步在 3521）。`far` 是离主力超过 `group_yd` 的人；`_start_hold` 自己按 `max(start_group_yd, follow_yd)`（8 码）算 `loose`，有人在 8 码外就不发这一步，`straggle_max_s` 后停下。治疗在 8–30 码之间时，`_shore_back` 不看他，D' 停步等他，他的守护因为主力在游泳不跟随、不走向主力（small-4 B）。

探针（`git archive 8866109` 的副本，ShoreBack 的场景原样，只改 walker 的配置）：

```
场景                                            结果
D' 关（现在的测试）                               9 秒后停下，主力回到 Owenheal 旁边，记水下记忆第 1 处
D' 开（默认配置）                                 43 秒后停下："Owenheal 掉队 11 码，等了 40 秒没跟上"，主力停在 x -15 的水里，
                                                  没有 shore_back，没有水下记忆
D' 开，守护不发布等待（对照）                      同上
behind()：Owenheal / Owenfrost 在 x 5，D' 开       "Owenheal 掉队 20 码"（small-4 的测试要的是 shore_back）
small-4 的 test_water.py（6e7d36c）在 8866109 上   5 个失败，全是 ShoreBack；Duskwood 回放、Memory、Route、Radius、Api 都通过
```

结果回到 small-4 中 2 之前：40 秒后停下，不记水下记忆，在同一个地方重新出发还会走进同一片水。D' 管每次移动的第一段步行和坐车、船、飞以后那段步行的开头；治疗、法师要先上浮过（`A_breath` 接手过）才会发布岸上等待。最可能碰上的是一次在水里停下之后重新出发：主力还在水里或水边，治疗、法师已经在岸上（12-10 杜斯伍德 08:40:21 / 08:41:13 就是这样两次重新出发）。

建议的位置：`_start_hold` 里，`loose` 算完、`start_wait` 开始计时之前：

```python
        if not loose:
            return self._start_resume(now)
        # Supervisor msg_f15b3db74045 (1): one waiting ashore for a swimming main goes to _shore_back, not the start's wait
        if self._shore_back(mem.get(self.main) or {}, mp, now, loose):
            w["start_wait"] = None
            return True
        n, d, p = max(loose, key=lambda x: x[1])
```

`_walk` 里的顺序不用改：`_shore_back` 本来就在 `_start_hold` 之前跑，`w["shore_back"]` 一旦设了，3077 那次调用每一轮都会接着做、不再看 `far`，之后的轮次走不到 `_start_hold`。放在 `_start_hold` 里，行为只在 D' 本来要停步等人的那一刻改变，`_plan_walk` 的第一步也一起管到。另一种做法是在 3077 把起步阶段的 `loose` 并进 `far`：主力走在一步中途时能早一两轮，但要在 `_walk` 里复制一份 `_start_hold` 的过滤。我建议前一种。在内存里打补丁试过：ShoreBack 场景 D' 开时 5 秒停下，主力回到 Owenheal 旁边，记水下记忆第 1 处；不发布等待、或还浮在水面（`ashore` 为 false）时，照旧是 D' 的 43 秒"掉队"；behind() 里 Owenheal、Owenfrost 都按 shore_back 停下，Owenlight、Owenblade 的等待照旧不算（复审 small4-followup 中 1）。

风险：

- 起步阶段一个在岸上 8–30 码等着的治疗，现在几秒内就让移动停下并记一处水下记忆；在同一个地方重新出发（40 码内）会被拒，要 `ignore_water: true` 或 `POST /api/longmove/water/forget`。以前是 40 秒后停下、不记。这是 small-4 中 2 定的语义，重启说明里要告诉执行者。
- 主力从一开始就在水里时（在水里停下后重新出发），这一处的点是这张图上的 `main_dry`（有的话）和主力掉头的地方，也就是出发点。
- `_shore_back` 的 `straggle_max_s` 从它开始时算，D' 已经等过的时间不算；所以要清掉 `start_wait`，免得留下一个不会结束的起步等待。
- 交接只对 `follow_skip` 里、`ashore` 为 true 的人，主力在游泳、不在船上；这些都在 `_shore_back` 里判断，`loose` 本来就不收在飞、在船上、在别的地图上的人。

要的测试：

1. ShoreBack 的 6 个测试在 D' 开着时跑（默认 walker，D' 关的留作 subTest）：走回治疗旁边几秒内停下、一处水下记忆、之后的出发被拒；对照（守护不发布 / 还浮在水面 / 主力在岸上）照旧是 D' 的 40 秒"掉队"，没有 shore_back、没有水下记忆；回不去时 `straggle_max_s` 后停下并记下；只点 `follow_skip` 里的人。`behind()` 里 Owenlight / Owenblade 要在主力离开 8 码以后就能动（探针用 8.5 码；现在是 30.5 码，D' 开时主力走不到 30 码，场景会因为别的原因"掉队"）：这样他们到达，治疗、法师照样让主力回岸。
2. 起步阶段专门的一条，用实现者的数字：治疗、法师在岸上 11 码外，主力在 x -15 的水里，几秒内 shore_back；对照：起步阶段结束以后同样 8–30 码，不等，到 30 码才 shore_back（small-4 原样）。
3. `_plan_walk` 的第一步：移动开始时主力已经在游泳、治疗在岸上 8–30 码，第一轮就 shore_back。
4. 主力在船上（transport）时不交接。
5. 变异：`mutations_small4.py` 的 c 组或 `mutations_small2.py` 的 d 组加一行"起步不交接"（去掉 `_start_hold` 里那次 `_shore_back`），应被第 1、2 条杀掉；ShoreBack 改成 D' 开着以后，重跑这两个脚本和 `test_start`。

### 清单对照

```
small4-followup2 第 1 条 b_follow          做了。shared.py 2008-2017（small-4 的 main_wet 分支）；small-2 的规则不变；http.py、
                                          mutations_danger.py 两边的行都在
第 2 条 路线检查用剪过的路线                 做了。engine.py 3515-3516，_ship_wait_cut 在前
第 3 条 守护的甲板规则                      做了。aboard() breath.py 512；_keep_dry 507；_keep_main_dry 548；shore_wait.ashore 593；
                                          回气点 595；on_dry_ground 682。测试 DeckNoDryLand（test_breath.py 2668）
第 4 条 长途移动的甲板规则                  做了。_air_track engine.py 2901-2913；_shore_back 2832、2846-2847；第一次潜水不回甲板：
                                          DeckIsNoPoint（test_water.py 518），ShoreBackAboard（598）
第 5 条 第 5 组测试                         做了。BesideTheShip（test_breath.py 2824）：剩 30 秒卡住 10 秒 / 剩 20 秒走自己的来路，
                                          不走向甲板；上岸后主力在甲板上不等；跟随恢复不回水里
第 6 条 日志清单、控制台                    做了。breath.py docstring、decide/README.md、runner.py 的 gate_note 和 shore_wait、
                                          renderer.js 的 KEY_TIP / BREATH_CLS / breathText 两边都留
第 7 条 重跑                               见"复跑"
small3-followup4 合并清单                  同上；_keep_dry 的显式条件 breath.py 507；DeckCheck、BesideAub 在 test_engine 里原样通过
small3-followup4 低 2 deck_handoff_back    做了。main.js 524、renderer.js 319、check.js
small2-postapproval4 低 1                  做了。test_follow_stalled.py 816；b50 mutations_small2.py 303
small2-postapproval4 信息 2 README         做了。decide/README.md 143
硬规则 甲板（W5 / W6a）                     做了，见上第 3、4 条
msg_8cbe952e2525 点带地图                   做了。回气点 breath.py 596；_target 791-794（skipped map）；_trail 691；测试 AirPointMap
                                          （test_breath.py 2975）；长途移动的 main_air / main_dry 本来就按地图用
三批的 Supervisor 决定                      shared.py 的跟随规则、small-3 的船上逻辑、small-4 的 8 码按来源和只认治疗 / 法师都没动
```

### 合并有没有丢行为

逐行扫描（`git diff 8d24529..9a2e548` 和 `8d24529..6e7d36c` 加的每一行，在 8866109 里找）：找不到的行都是有意改写的，包括 small-3 的 `shore_main`（连 docstring、测试、两行变异，搬到 `on_dry_ground`），`_shore_back`、`_air_track`、`prepare` 加了 transport 判断的几行和对应的变异匹配文字，ShoreBack 的 `walker(wd)` 换成 `walker(wd, **START_OFF)`，以及控制台和 README 清单里加的 `deck_handoff_back`、F3 的代价。`shared.py`、`runner.py`、`config.py`、`http.py`、`mutations_danger.py`、`通用-决策流程.md` 两边的行全部都在。

测试清单（按 AST 列出所有 `test*` 方法）：8866109 有 2,804 个。9a2e548 有而这里没有的 14 个都在 `test_breath.py`：13 个是 small-4 自己删的（`Shore` 类、W2 的轮换，8d24529 有、6e7d36c 没有），1 个是 small-3 的 `test_a_main_aboard_a_ship_is_no_shore`，改写后在 `Dry` 里（1256 行）。6e7d36c 有而这里没有的 72 个（lootplus、`test_healer.RegularHeal` 4 个、`test_rogue.BackstabOff` 2 个），在 9a2e548 和线上 f297c2b 里都没有，是合并前 integrate 上已批准的改动删的。

各批的测试和探针放到合并后的代码上：small-4 的 `test_breath.py`（6e7d36c）全部通过，`test_water.py`（6e7d36c）只有上面那 5 个 ShoreBack 失败。small-2 的头 c5f22bd 的测试文件在这棵树里原样都在（`test_follow_stalled.py` 只多了 816 行那一个测试；`test_engine.py` 多的是 small-3、loot+ 的测试，另外改了一行 import 和 small-3 的一段 docstring），small-3 的 `test_engine.py` 是 9a2e548 合并时调过的那一份，这次没有改。small-3 的 `probe_exp.py` 和 BesideAub `sweep.py`（review-small3-followup4 留下的，复制到私有目录）在 b3ee7e1、9a2e548、8866109 上各跑一遍：8866109 和 9a2e548 逐字相同；和 small-3 单独比，结果一样（probe_exp 9 / 2 / 4，扫描 20 次到达、6 次分开，最低的气都相同），只是到达晚 1 秒、最后的位置差几码，这是 D' 的短步，9a2e548 里就有。small-2 的 `cycle_sweep` 没有重跑：`shared.py` 对 9a2e548 只差刚浮上来那一支，那个扫描里没有水。

`on_dry_ground` 接 small-3 的规则是等价的，范围更大：small-3 只在 `shore_main`（主力的位置）上查指示器和 status 的 transport；small-4 的 `dry_member` 取所有站在干地上的队友，主力也在其中，现在每个队友都查这两个标志。small-3 的测试保留九种标志组合，改问 `on_dry_ground` 和 `dry_member`。

改过匹配文字的变异测的还是同一件事。`mutations_small4.py` 合并时改了 4 行：游泳的队友算干地、旧 status 算数、别的地图的队友算数（原句被 transport 判断挤开），"路线不查"改到剪过的路线 `w["path"]`。合并后又改了 3 行："主力在岸上也 shore_back"去掉游泳判断、保留 transport 判断；"马上就算到了"把距离判断换成 True、transport 判断留着；"浮着也说在岸上"把整句换成 True。`mutations_breath.py` 的 s3 两行改指 `on_dry_ground` 的 transport 那一行，fix8 和 fu x4 的句尾多了 aboard 判断。每一行破坏的部分和原来一样。

### 复跑

都在 `git archive 8866109` 解出的私有副本里（`C:\Users\Administrator\AppData\Local\Temp\m34rev\`，`PYTHONDONTWRITEBYTECODE=1`，TEMP / TMP 指向私有目录）：decide 1,386 个（701 秒，机器上有别的负载）、longmove 657、collector 282、common 179、lootplus 284、route 16，全部 OK。

check.js：私有副本加线上 `logs/*.jsonl` 21:2x 的副本，209,550 通过，0 失败（94,541 行真实日志，0 行没有格式；实现者报的 202,931 是更早的日志）。线上跑的还是 f297c2b，日志里没有 small-3 / small-4 的新行，新格式只由 check.js 自己的样例覆盖。

变异（worktree 里的脚本，每份自己的副本、先跑自己的基线，BelowNormal 优先级）：small2 118 / 118（3 份），small3 197 / 197（4 份），small4 150 / 150（3 份），breath 136 / 136（4 份，其中 deck、map 两组 20 行），danger 108 / 108；每份基线都通过，没有 NOT APPLIED，副本里 0 个 `__pycache__`。lootplus 的两个变异脚本跑到一半我停掉了：这次合并没有改 lootplus，机器负载到了 85%，其中 Defender 扫描临时文件占了约 3.6 个核。

线上目录 `git -C C:\Users\Administrator\Desktop\wow-formal-control --no-optional-locks status --short`：审查前后都是 11 个修改（route/ 下 9 个、`lootplus/config.json`、`common/config.json`）和 15 个未跟踪（5 个 `decide/skills/*.json.bak`、`r1.json`–`r10.json`），和预期一致。部署要改的文件和这些本地改动没有重叠。我没有在线上目录建文件，日志是复制出来读的。副本（`git archive` 解出的六棵树、check.js 用的副本、变异和测试的临时目录）结束时删了；探针和扫描脚本留在 `m34rev\`（`probe_start.py`、`probe_start2.py`、`lost.py`、`testnames.py`、`probes\`），要重跑先把 `git archive 8866109` 解到 `m34rev\new`。

### 部署清单

重启说明要写的（部署 = 线上 f297c2b 换成 merge-s34 的头，含起步阶段的交接提交）：

- 要重启的：五个守护（decide）、长途移动服务（longmove）、控制台（heal-guard-app 的 `main.js` 改了，只刷新页面不够）。collector、common、lootplus、route 的代码没变，也没有改配置文件。`data/longmove/water.json` 第一次因为水停下时才出现。
- small-2 修复：跟随没带动的判断给 1 秒反应时间（ad58008）；被拒过以后对同一主力重发不重新起算（c5f22bd；代价：一个刚恢复、第 2 轮才带动人的跟随会被当成被拒，走过去一次）。
- small-3：走到码头停在离船 `ship_wait_yd` 的等船点，等船点在水里时改到最后一个干的路点；开船前检查船上的人（`deck_fix` / `deck_leave` / `deck_all_off` / `deck_handoff` / `deck_handoff_back`）；开船后有人在甲板下掉气记 `deck_breath`；守护在船上掉气记 `aboard`。最后一招用过、他又被交出时按分开停下，船上四个人到对岸要手动下船。
- small-4：上浮先去水平 8 码外游得到的干地（自己的来路 / 站在干地上的队友 / 主力的来路），往上最多一次；治疗、法师浮上来后主力还在水里就不跟随，先上岸等；长途移动这时让主力走回他旁边再停下（"…在岸上等主力出水，这段是水路（这个队伍不游泳过河）…"）。W5 的"这段路线在水下"和这种停下都记进水下记忆，之后离那里 40 码内出发、或路线经过 15 码内会被拒（`water_refused`），要 `ignore_water: true`，或按停下文字里的 id `POST /api/longmove/water/forget`；`GET /api/longmove/water` 列出。
- 合并后：甲板不算干地，长途移动在船上不记回气点和干点；回气点带地图，不跨图用。
- 已知没修的：到岸下船落进深水（17:36 米奈希尔，small-9）；船边水里的人没有自己的来路时，上船前主力的来路对他不可用（small-9）；治疗喝水、法师休息的那几轮不发布岸上等待，长途移动这时退回 40 秒的掉队等待；骑士、盗贼的控制台可能出现假的"等主力出水"关键事件（small-4 第二轮复审的低 1、低 2）。

重启后先看：

1. 线上 `git log -1` 是部署的头，`git status --short` 还是 11 个修改、15 个未跟踪。
2. 五个 `decide_*.jsonl` 和 `longmove.jsonl` 开头没有 `log_error`、traceback；`GET /api/longmove/water` 回 `places: []`。
3. 第一次步行：起步阶段有 `start_end`；有人在 8 码外时才有 `wait key start`；治疗、法师不在岸上等时没有 `shore_back`。
4. 第一次过水：守护 `surface` 行的 `how` 先是 `dry_own` / `dry_member` / `dry_main`，`up` 每次憋气最多一次；治疗、法师的 `ashore` / `shore_wait`；长途移动的 `shore_back` / `water_learned` 文字里有水下记忆的 id 和 forget 的写法。起步阶段碰上时应该几秒内 `shore_back`，不是 40 秒"掉队"。
5. 第一次坐船：码头的 `ship_wait`，开船前的 `deck_ok` / `deck_fix`；到岸后有人落水时，`dive` 行的 `air` 不应是甲板上的点（为空，或者是这张图上船外的点）；守护 `surface` 行的 `skipped` 可能出现 `map`。
6. 跑一天以后，在线上日志的副本上再跑一次 check.js，看 `ashore`、`shore_wait`、`main_wait`、`aboard`、`deck_handoff_back`、`air_far`、`map` 这些新行都有格式。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：路线检查用剪过的路线查危险和水；`_shore_back` 不为船上的主力开始、船上不算到了；`_air_track` 不记船上的读数和位置；文档。
- `decide/trees/breath.py`：日志清单两边都留；small-3 的 transport 规则进 `on_dry_ground`；`aboard()`；`_keep_dry`、`_keep_main_dry`、回气点、`shore_wait.ashore` 不在船上记；回气点带地图，`_target` 的 `map`；`_trail` 不知道地图时不用。
- `decide/trees/shared.py`：`b_follow` 用 small-4 的刚浮上来分支。
- `heal-guard-app/main.js`、`renderer/renderer.js`、`test/check.js`、`README.md`：`KEY_TIP.breath`、`BREATH_CLS`、`breathText` 两边合起来；`deck_handoff_back` 进控制台；`map` 的跳过原因。
- 测试：`decide/tests/test_breath.py`（`DeckNoDryLand`、`BesideTheShip`、`AirPointMap`，small-3 的甲板测试改写）、`decide/tests/test_follow_stalled.py`（F3 的 `_stall_goes_on`）、`longmove/tests/test_water.py`（`DeckIsNoPoint`、`ShoreBackAboard`，ShoreBack 关 D'）。
- 变异：`decide/tests/mutations_breath.py`（deck、map 两组，s3 改指向）、`mutations_small4.py`（7 行改匹配文字）、`mutations_small2.py`（b50）。
- 文档：`decide/README.md`、`longmove/README.md`。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-merge34 diff 9a2e548..8866109`；合并时的解决：`git show --cc 8e10fab`。

</details>

VERDICT: NEEDS_CHANGES
