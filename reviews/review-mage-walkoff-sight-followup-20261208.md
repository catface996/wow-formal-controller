# 复审：法师冰环后撤点视线（C3_walk_off_sight）的修复

- 分支 mage-walkoff-sight（worktree `C:\Users\Administrator\Desktop\wow-mage-sight`）：8b013c6（基线 = main）→ 2cfebff（初版）→ 625d376（按初审修复）
- 修复范围 `git diff --ignore-cr-at-eol 2cfebff 625d376`：7 个文件，+479/−75（含提交进来的初审文件）；回归看整体 `git diff --ignore-cr-at-eol 8b013c6 625d376`：+767/−25
- 规则（Supervisor 替用户定，2026-12-08）："法师退开点：做。退开点必须能看见主力或目标，看不见就少退。"
- 初审：`reviews/review-mage-walkoff-sight-20261208.md`；每条怎么处理的写在 `git show -s 625d376`

## 概要

初审的 9 条都处理了。两条必须修都修对了：`prepare` 里新加的 `walk_off_end` 在赶路不还手、别的移动接手、移动被拒时忘掉这次冰环后撤，不会再在 48 码外按旧状态作废点；"少退"改成量到作废的点和现在站的地方中较近的那个。没采纳的两个条件（`retreat_on`、"选点后发过跟随"）我用模拟核对过，确实多余。没有发现新的必须修。

需要注意：4 秒复查期间，look 只要有一轮既没有主力也没有要打的怪（比如坦克换了目标），这个点就会作废，void 理由却写"在那里施法被视线挡住"，其实一次都没被拒（新问题 1，已确认；今天 23 次冰环后撤到位里有 5 次在 4.5 秒内换过输出目标）。`past_nova` 排除的范围比"另一边"大得多：站在放冰霜新星的地方看，方向和"回到自己这边"偏开 70° 多的点都被排除，同一圈上大约六成的点没了（新问题 2，已确认）。

<details>
<summary>问题清单（5）</summary>

1. **复查期间 look 丢一轮就作废，理由写错**：要么复查只认施法被拒，要么沿用"那里看不到"的理由并写进文档，再补一个测试。
2. **past_nova 排除了两侧的点**：改成检查走过去的直线离在打的怪够不够远，再加一个两侧点的测试。
3. **C4_los 抢先走开，盲点不作废**：`walk_off_end` 丢掉复查中的冰环后撤时，复查开始后有过被拒就先作废这个点。
4. **测试缺口**：给解救目标的队友提示、复查期间记录不知道、4 秒时长、复查期间 look 丢失各补一个用例。
5. **文档、控制台、日志措辞**：写明看得到主力时施法被拒不算；`not_less` 的说法改成"作废的点或现在站的地方"；没有锚点那行 none 的显示；travel hold 接手后站位日志仍记"到位（超时）"。

</details>

## 初审问题的处理

| # | 初审问题 | 状态 | 依据 |
|---|---|---|---|
| 1 | 赶路不还手接手后，停火结束按旧状态作废并少退（必须修） | 已修 | `mage.py:362-375` `walk_off_end` 在 `prepare` 的 `walk_state` 之后调用（`mage.py:607`）：travel hold、`memory["move"]` 指向 4 码外的别处、或还没判定时没有移动在走且 `walk_end` 也没结束，都会忘掉 `walk_off_go`，`walk_off_track` 在它之后（`:622`），所以 hold 里也不再记看得到的地方。`test_a_travel_hold_ends_the_walk_off` 去掉 travel 条件就失败（我的变异 M20）。没采纳的两个条件核对过了，确实多余。战斗中唯一的跟随来源是 T_travel（`mage.py:1076`；`:1081` 只在脱战），hold 的第一轮就忘掉，和发不发跟随无关（模拟 E：跟随已开着，第一轮 hold 后 `walk_off_go` 就没了）。R_retreat 期间 C_fight 根本不跑；撤退发的 move 一被学到就忘掉（模拟 D1：1002 发 move，1003 就没了）。撤退一个 move 都不发时，法师照原路走到后撤点，在点上判定，这是正当的判定（模拟 D2、D3：在 (-15,0) 判定、作废）。初审修法里"写一行 spotlog end"没做，见新问题 5(d)。 |
| 2 | 少退量的是现在站的地方（必须修） | 已修 | `mage.py:841` `back = min(到放冰霜新星的地方的距离: 现在站的地方, 作废的点) − 5`。`test_after_a_detour_...`：只量现在站的地方（M21）会失败，只量作废的点（M22）时 `test_stuck_on_the_way_counts_as_there` 失败，两头都守住了。 |
| 3 | 到位那一轮还在走（建议修） | 已修 | `settled`（`mage.py:771-778`：离点 ≤ 1 码，或上一轮移动 < 1 码），最多等 2 秒（`:809`）；超时和卡住不等。3 个新测试；改成永不站定（M4）、等 3 秒（M9）、1 码改 3 码（M16）都会失败。等待期间开始读条的数字见"核对过的内容"。 |
| 4 | 只认 look（建议修） | 已修，但有两处副作用（新问题 1、3） | `mage.py:797-804` 判定看得到之后复查 4 秒；`refused_since`（`:305-307`）按不同轮次计数，复查开始之后 2 轮被拒算看不到。`test_casts_refused_for_sight_there_count_as_not_seen`：`>=` 改成 `>`（M6）、复查不带 since（M24）都会失败。 |
| 5 | 测试缺口（建议修） | 已修 | 初审列的 (a)–(e) 各有用例：`test_the_record_does_not_say_fight_on`、`test_first_pick_near_a_teammate_who_sees_the_target`、`test_the_second_step_still_ranks_the_places_seen_before`、`test_a_refused_walk_off_move_ends_it`、`test_only_the_last_20_places_seen_are_kept`；另有开着第二个动作的回合测试（Sim 加了 `settings`），以及 travel hold、绕路超时、差 2 码还在走的测试。新的缺口见新问题 4。 |
| 6 | 卡住时的作废和理由（小问题） | 已修 | `mage.py:810-814`：卡住一律以 "walk stuck" 作废，记 `voided`，`walk_off_less` 不会再写第二行 void（`:832-834`）。去掉卡住作废（M18）或去掉 `voided` 判断（M19）都有测试失败。 |
| 7 | 去掉 15 码下限后会把怪带到 Owenheal 身上（小问题） | 已修 | 有怪在打法师（`on_me`）时下限 8 码（`mage.py:842`，`anchor_near` `:404-405`）。`test_with_a_mob_on_it_not_back_beside_owenheal` 不是空测：没有下限时 (-5,0)（离 Owenheal 5.1 码）会被选中。 |
| 8 | 解救目标不算"目标"（小问题） | 判定部分已修；提示部分没测试 | `fight_targets`（`mage.py:295-302`）把 `rescue_target` 加进来，`sees_fight`、`sight_hints` 都用它。去掉解救目标（M5）时 `test_the_mob_on_owenheal_counts_as_its_target` 失败；但只把提示改回只看主力目标（M1）没有测试失败，见新问题 4。 |
| 9 | 文档和日志措辞（小问题） | 已修 | 决策树第 1 步不再说"自己站的地方"是第一个点的提示；README:213 列出了跟随和赶路不还手；SPOT_DROP `not_less` 改了（剩一点不准，见新问题 5(b)）；没有锚点时写 none 行（见新问题 5(c)）；check.js 加了少退 none 行和两种新 void 理由的检查。 |

## 新问题

### 1.【建议修】4 秒复查期间 look 一轮看不到（或坦克换目标）就作废，理由却写"在那里施法被视线挡住"（已确认）

位置：`decide/trees/mage.py:797-804`（复查调用 `sees_fight(c, since=...)`，look 里既没有主力也没有要打的怪时它直接返回 False，不需要任何被拒）；理由在 `:804`，控制台 `heal-guard-app/renderer/renderer.js:246`；`decide/README.md:213` 和 `决策树/Owenfrost-法师-决策树.md:82, 109` 只写了"2 轮被视线拒绝也算看不到"。

场景（test_mage 的 Sim，只剩 A，用公共冷却挡住施法）：法师在 (-15,0) 的 look 里只有 A（主力不在），1002 判定看得到，开始复查。1003 A 离开它的 look，这一轮就把 (-15,0) 作废，理由 "casts refused for sight there"，`memory["los"]` 是空的，然后少退 15 码回到放冰霜新星的地方 (0,0)。把"A 离开 look"换成"坦克 1003 改打 Z，Z 不在法师的 look 里"，结果一样。同样的情况放在到位那一轮，作废的理由是"那里看不到主力，也看不到目标"，所以作废本身和到位时的检查一致，错的是理由，文档里也没写。实战会碰到：今天 23 次 C3_walk_off 到位里，有 5 次法师在之后 4.5 秒内的输出打了不止一个目标（08:15:31、10:40:03、11:00:46、11:29:40、11:42:09，用来近似"复查期间换了目标"）。这几次只要法师看不到主力，就会以"施法被视线挡住"作废点。另外，复查让单轮 look 判定从 1 次变成最多 5 次（到位那一轮加之后 4 轮），look 闪一下就作废的机会也多了。没有测试管这条路径：我把复查改成"只有被拒才作废"（M17），所有测试照样通过。

修法：先定下要哪种行为。(a) 复查只认施法被拒（初审第 4 条的本意）：look 丢了但没有 `LOS_FAILS` 轮被拒时不作废，等复查结束或被拒够数；(b) 保留 look 复查，但被拒不够数时用"那里看不到主力，也看不到目标"作理由，并在 README、决策树写明"之后 4 秒里 look 有一轮看不到也作废"。两种都要加一个测试。

### 2.【建议修】`past_nova` 把放冰霜新星的地方两侧的点也当成"另一边"排除（已确认）

位置：`decide/trees/mage.py:408-409`（`dist(pos, here) > dist(less["from"], here)` → `past_nova`）；说明在 `决策树/Owenfrost-法师-决策树.md:110`、README:213（"不在放冰霜新星的地方另一边（走过去要穿过战斗）"）。

记 D = 现在站的地方到放冰霜新星的地方 F 的距离，r = 候选点到 F 的距离，θ = 在 F 处候选点方向和"F 到自己"方向的夹角。这个判断等价于 cos θ < r / (2D) 时排除。D = 25、r = 15 时 θ > 72.5° 就排除；D = 15、r = 10 时 θ > 70.5°。所以同一圈上大约 60% 的点没了，而不只是另一边的那一半。

场景（Sim）：冰环后撤点 (-25,0)，F = (0,0)，Owenheal (0,1)，X、Y 冻在 (2,2)、(3,-1)、目标是法师。Owenblade 走过并站在 P = (0,15)，看得到坦克。法师在 (-25,0) 看不到，开始少退：P 离 F 15 码（≤ back 20），离 X、Y 13.2 / 16.3 码（≥ 12），离 Owenheal 14 码（≥ 8），从 (-25,0) 直线走过去离 F 最近 12.9 码，根本不穿过战斗，却因为 29.2 > 25 被判 `past_nova`（淘汰：past_nova 2、anchor_near 5、not_less 3、anchor_out 3）。结果选了 (-20,0)，`sight_hint` 0，只是沿原路往回走 5 码，附近没有任何看得到的提示。现有的 `test_never_past_the_frost_nova_spot`（`decide/tests/test_mage.py:701`）用的点 (0,9) 正好偏 90°：X、Y 已死，路线离 F 7.7 码、离唯一在打的怪 A 15.8 码。也就是说，这个测试守住的正是这种过宽的判断。

修法：直接查"走过去要穿过战斗"：从现在站的地方到候选点的直线，离每只在打的怪不小于 `SAVE_FIGHT_CLEAR_YD`（12 码）或 `NOVA_YD`（10 码）（`shared.seg_dist` 现成，`shared.py:94`）。最少也要改成只排除 θ > 90° 的点（dist(P,here)² > dist(P,F)² + dist(F,here)²）。补一个"两侧点可选、穿过冻住的怪的点不可选"的测试，`test_never_past` 按新判断调整。

### 3.【小问题】C4_los 抢在复查前走开时，看不到的后撤点不作废（已确认）

位置：`decide/trees/mage.py:964`（`S.los_fails` 按条数计，`shared.py:928-929`）；`shared.py:836-837`（每个被拒的尝试记一条）；`decide/execute.py:31`（视线被拒时接着试下一个后备技能）；`mage.py:797-804`、`:362-375`。

场景（Sim）：look 里有 A，火球、寒冰箭、火焰冲击都因视线被拒。1002 判定看得到，这一轮的施法带着后备，一轮就在 `memory["los"]["A"]` 里留下两条 [1002.0, 1002.0]。1003 复查只数到 1 轮，C4_los 已经够 `LOS_FAILS`，走到 Owenlight 看得到 A 的位置 (-6,-14)；1004 `walk_off_end` 因为有别的移动忘掉这次冰环后撤，`save_void` 仍是空的。提交说明说"一轮被拒留给 C4_los"，这个说法成立。由此带来的结果没写：只要有看得到的队友，这个盲点和它 4 码内的点在这一场里仍会被 C2_survive 和下一次冰环后撤选中。只有 C4_los 找不到点时（像 10:42），复查才会在判定后第 2 轮作废。

修法：`walk_off_end` 忘掉一次已判定、正在复查的冰环后撤时，如果复查开始后已经有被拒（`refused_since(...) >= 1`），先把这个点作废（"casts refused for sight there"）。加一个有看得到的队友的测试。

### 4.【小问题】测试缺口（我自己的变异，每个只改一处，跑 `decide.tests.test_mage`）

下面这些变异没有让任何测试失败：

- M1：`sight_hints` 只用主力的目标（`mage.py:341-342` 不遍历 `fight_targets`）。看得到解救目标的队友作为提示，这一半没有测试。
- M2：复查里 `is not False` 改成 `is True`（`mage.py:800`），记录不知道时也作废。`test_the_record_does_not_say_fight_on`（`test_mage.py:484`）只跑到位那一轮，没跑复查。
- M8：`WALK_OFF_WATCH_S` 4 改成 2。没有测试需要判定后第 2 轮以后的被拒。
- M17：复查只认被拒（见新问题 1）。

M3（`walk_off_end` 去掉 `judged_t is None`）也存活，但它是等价的：复查期间 `move_done` 一直留着，卡住的 `stuck_on` 有 6 秒，比复查的 4 秒长，所以不算缺口。另外 13 个变异都被杀死：M4、M5、M6、M9、M12（别的移动不结束冰环后撤）、M16、M18–M24。新测试里没有空测。`test_first_pick_near_a_teammate_who_sees_the_target` 只靠 `setup` 里的断言，但那个断言要求第一个点是 (-25,0)，只有提示才会选它。`test_never_past` 守的是过宽的判断，见新问题 2。

### 5.【小问题】文档、控制台和日志

- (a) look 里有主力时，施法被拒多少轮都不算看不到（`mage.py:317-322` 先返回 True）。提交说明写了这一点，README:213 和决策树 `:82`、`:109` 只写"对那只怪的施法 2 轮被视线拒绝也算看不到"，容易读成看得到主力时也会作废。补一句。
- (b) SPOT_DROP `not_less`（`renderer.js:234`）和 README:424 写"没比作废的点近 5 码"，实际的界限是作废的点和现在站的地方中较近的那个（`mage.py:841`）。卡住时差得最多：15 码的点，在离 F 8 码处卡住，界限是 3 码，按文字读是 10 码。改成"没比作废的点（或现在站的地方，取近的）近 5 码"。
- (c) 没有锚点的那行 none（`mage.py:838`）提交说明说到不了，其实到得了：后撤途中 Owenheal 死了、主力是法师自己时（`sees_fight` 在 `mage.py:317` 专门跳过了这种主力），`heal_anchor`（`:284-292`）返回空，而 `sees_fight` 仍然看法师自己挑的目标，可能判成看不到。这行没有 candidates 和 anchor，控制台按 `renderer.js:329` 会显示成"没有合格的真实点位（那里看不到主力和目标，少退一点；…），在 …；；改为：原地继续打"：多一个分号，而且其实没找过点。check.js 没检查这种行。可以给它单独的文字，或者至少去掉空的候选段。
- (d) 初审第 1 条修法里的"写一行 spotlog end"没做，`walk_off_end` 忘掉时不写日志。用 travel hold 跟随 14 轮模拟，站位日志是 pick → away → 12 秒后"arrived（how=timeout）"，那时法师离后撤点 50 多码，控制台显示"到位（超时）"。跟随不改 `memory["move"]`，spotlog 对所有被跟随接手的走位都会这样记，属于已有行为，可以不在这次改。

## 核对过的内容

- 测试：`$env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s decide/tests -t .`：575 个测试 OK（12.6 秒）。
- 控制台：`node test/check.js`（在 heal-guard-app 下，经 junction 只读实战日志）：93842 passed，0 failed（39913 行实战日志，0 行没有格式）。
- 行尾：两段范围加不加 `--ignore-cr-at-eol` 的 `git diff --stat` 一样（2cfebff→625d376：7 个文件 +479/−75；8b013c6→625d376：+767/−25）。逐个文件数过三个版本：`decide/trees/mage.py` CRLF 879 → 1011 → 1105、纯 LF 0；`decide/README.md` CRLF 453 → 456 → 456、纯 LF 0；test_mage.py（996 行）、renderer.js（1004）、check.js（788）、决策树文档（604）、提交进来的初审文件（108）全是 LF，没有 CRLF。
- 变异：用 `mutate.py` 跑了 18 个（M1–M6、M8、M9、M12、M16–M24），结果见新问题 4。每次都原样恢复，最后 `git status` 是干净的。作者报告的 48/48 我没有逐个重跑；抽查的部分都对得上。
- 模拟（从 stdin 跑 Python，用 test_mage 的 Sim，不写仓库文件）：
  - 等站定期间的读条：差 2 码、这一轮走了 5 码，1003 判到位但没站定，下面的规则开始 3 秒的火球（3140）；C0_casting 在 1004、1005 挡住，1006 判定，比 2cfebff 晚 3 秒。火球被受理说明服务器认为看得到目标，之后复查也通过，所以不算问题。没有读条时，最多在判到位后 2 秒判定，停下的那一轮就判。
  - 复查的节奏：判定那一轮（J）的施法在 J+1 学到，J+1 的施法在 J+2 学到，所以最早 J+2 作废；1 秒一轮时 J+1 到 J+4 都会查（now − J ≤ 4.0），J+5 结束。施法被受理的轮次会被 C0_casting 挡住、不查，没有影响。
  - `walk_off_end` 每一遍都跑：第二遍先学第一个动作（`runner.py:251-253, 311-349`），所以选点那一轮、少退那一轮、判定那一轮都不会误删。只有选中的点在脚下 3 码内、而且这个 move 是第一个动作时，第二遍会误删（`move_done` 的时间等于 t0）。少退的点按构造离脚下 ≥ 5 码；冰环后撤的第一个点要离冰霜新星打到的怪 ≥ 12 码，这些怪多半在近战里，开着第二个动作时这个 move 也通常是冰霜新星之后的第二个动作，所以实际碰不到，碰到了法师也只是站在冰环点 3 码内不判定。开打和战斗结束时 `walk_off_go` 在它之前就清掉了（`mage.py:603-605`），脱战时它什么也不做。
  - 8 码下限：常见布局是 Owenheal 站在冰环点、冻住的怪离他 3 码内，这时"离在打的怪 ≥ 12 码"已经让候选点离 Owenheal ≥ 9 码，下限不起作用。只有追法师的怪不在 Owenheal 身边时下限才起作用，测试的布局就是这样：X、Y 在 (-20,±2)，(-5,0) 离 Owenheal 5.1 码，被排除。
  - 其余模拟（travel hold 和撤退 D1–D3、E，复查时 look 丢失、坦克换目标、C4_los 抢先，`past_nova`）的数字写在表格第 1 行和新问题 1–3 里。
- 只读查看实战日志 `logs\decide_Owenfrost.jsonl`：今天 25 次 C3_walk_off 选点、23 次到位，其中 5 次在 4.5 秒内输出打了不止一个目标（新问题 1）。线上跑的是 main，这次修改还没有实战数据。

结论：APPROVED
