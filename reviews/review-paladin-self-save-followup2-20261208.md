# 骑士自救二次复审：自救接在救治疗的施法后面、赶路不让位、状态攻击者按距离（5585b0e）

5585b0e 修了上一轮复审（review-paladin-self-save-followup-20261208，NEEDS_CHANGES）的第 1-6 条。第 1 条的改法是让 `save_healer` 的施法在 Owenheal 的保命技能之后、Hammer of Justice 之前，接上骑士自己的保命（`self_save_opts`：Divine Protection，再对自己 Lay on Hands），`r_self_save` 用同一个函数。第 2 条：赶路不还手里也不让位。第 3 条：状态里的攻击者按它自己的距离算。第 4、5 条补了测试，第 6 条改了文档。在提交的 HEAD 上，544 个 Python 测试和 check.js（73774 项）都通过；上一轮表里三种被拒的情况，现在第 1 轮都放出 Divine Protection（模拟）。

**Watch for：** 接上去的除了 Divine Protection，还有对自己的 Lay on Hands。Divine Protection 在冷却时，Owenheal 的 Lay on Hands 只要被拒一次（视线或射程），同一个施法就退到对自己的 Lay on Hands；Owenheal 下一轮回到视线里，只剩 Blessing of Protection，Lay on Hands 要等一小时（确认，模拟）。第一轮审查第 1 条标为阻塞的就是这个结果，b7ccfda 按"先救治疗"的规则把它排除了；上一轮复审也建议对自己的 Lay on Hands 不进这条链。提交说明没有解释为什么放了进去。另外，水下气剩 10-20 秒时，自救照样让给救治疗，可 `A_breath` 每轮都在发上浮移动或 HOLD，救治疗组跑不到，两个人都拿不到保命技能（确认，模拟）。

**Verdict**: NEEDS_CHANGES

## High-level view

第 1 条的修法靠执行器的回退链：视线、射程、目标无效的拒绝不标不可用，执行器接着试下一个，于是同一轮就退到骑士自己的 Divine Protection。一个施法里可以有两个 Lay on Hands（先对 2137，后对 2135），执行器能处理：被拒为目标问题时不标记，第二个照试；被拒为冷却、蓝不够或其他原因时 Lay on Hands 被标为不可用，第二个记为 `not_ready` 跳过；公共冷却直接结束整条链。骑士不危险时 `self_save_opts` 返回空，`save_healer` 的施法和改动前一样（模拟；在链里无条件加 Divine Protection，有 3 个 Rescue 测试失败）。记账按受理的那个技能走：经 `save_healer` 放出的 Divine Protection 同样记 `gcd_until` 和 `forbearance_until`，之后 60 秒不再带自己的保命；对自己的 Lay on Hands 记 `loh_t`。

问题出在链尾那个对自己的 Lay on Hands。b7ccfda 定的是"两人同时濒危，Lay on Hands 先给 Owenheal，他的放完或在冷却后再放自己的"。现在 Owenheal 的 Lay on Hands 既没放出去也不在冷却，只是被拒了一次，骑士就把它用在了自己身上。反过来，把它拿出这条链，Divine Protection 冷却期间 Owenheal 一直够不到时，骑士又会一直等，也就是上一轮第 1 条在更窄条件下的样子。这需要 Supervisor 选一种，并用测试固定下来。

`self_save_now` 让位时默认救治疗组接着就会跑。5585b0e 为赶路不还手补了这个例外，但 `A_breath` 在第 3 级（气剩 20 秒以内）每轮都占着，10 秒以上又不算紧急，自救照样让位。`drop_controlled` 和 `stop_chase` 也会占掉一轮，只晚一轮。

其余几条的核对结果：第 2、3、4、5 条的测试，把对应的改动去掉都会失败；第 6 条的文档改了。没有测试覆盖的有两处：自己的保命排在 Hammer of Justice 前面（测试里的怪在 12 码外，超出 10 码，链里本来就没有 Hammer of Justice），以及链里对自己的 Lay on Hands。第 1、2 条的新行为也没写进模块说明、README 1b 和角色文档。

<details>
<summary>Issues (4)</summary>

1. **[中｜确认｜模拟｜阻塞] 救治疗的施法里带着对自己的 Lay on Hands** — `decide/trees/paladin.py:374`（`own = self_save_opts(c)`）、`:533`（Lay on Hands 对自己的 id）、`decide/execute.py:299-318`（目标问题不标记）。场景：骑士 15% 被打，Divine Protection 冷却中，Owenheal 10% 在柱子后面，第 1 轮 Lay on Hands → 2137 被拒为视线，同一个施法里 Lay on Hands → 2135 被受理；第 2 轮 Owenheal 已回到视线里，第 3 轮只拿到 Blessing of Protection。Owenheal 在 38 码、被拒为射程时一样。改法（Supervisor 选）：(a) 链里只接 Divine Protection（`own = [o for o in self_save_opts(c) if o[1] is None]`），Divine Protection 冷却又够不到 Owenheal 时骑士等；(b) 只有 Owenheal 的保命在更早一轮也被拒过（`learn` 记下对他的 Lay on Hands / Blessing of Protection 被拒为目标问题的时间，4 秒内），才接对自己的 Lay on Hands，Owenheal 多一轮机会；(c) 保留现状，Supervisor 认可后写进 README 1b 和角色文档第 0a 行。不管选哪种，都加一个 Divine Protection 冷却的测试。
2. **[低｜确认｜模拟] 水下第 3 级，自救让给跑不到的救治疗** — `paladin.py:544`（`self_save_now`）、`:718-719`（`SELF_SAVE`、`breath.RULE` 在 `rescue` 前面）、`decide/trees/breath.py:44`（`WARN_S`）。场景：骑士 15% 被打、气剩 15 秒，Owenheal 10% 被打，4 轮都是 `A_breath`（上浮移动或 HOLD），Divine Protection 和 Lay on Hands 都没放；Owenheal 满血时第 1 轮就放 Divine Protection，第 2 轮上浮。改法：`self_save_now` 在 `A_breath` 会出手时（`breath.reading(c)` 在掉气、`left_s <= breath.WARN_S`）不让位，和大撤退、赶路一样；加测试。`drop_controlled` / `stop_chase` 发 `stop_attack` 的那一轮也让位了，只晚一轮，可以不管。
3. **[低｜确认｜变异] 两处修复去掉后测试照样通过** — `decide/tests/test_paladin.py:920-931`、`decide/tests/test_decide.py:210`。把自己的保命挪到 Hammer of Justice 后面，或从链里去掉对自己的 Lay on Hands，544 个测试都通过。原因：测试里的 W 在 `(-11, 5, 0)`，离骑士 12 码，超出 `HOJ_YD` 10 码，链里没有 Hammer of Justice；Divine Protection 可用时，对自己的 Lay on Hands 永远轮不到。`FakeGame.fail` 按 `(tool, spell)` 拒绝，同一个 Lay on Hands 对自己也会被拒，第 1 条的测试要先让它能按目标拒绝。改法：把 W 放进 10 码，断言 Divine Protection 在 Hammer of Justice 前面；按第 1 条的决定加 Divine Protection 冷却的测试。
4. **[很低｜确认] 第 1、2 条没写进文档** — `paladin.py:17-18`、`:21-22`（模块说明：`self_save` 还写着"不在大撤退时让位"，`save_healer` 一行没有自己的保命）、`decide/README.md:255`（1b）、`决策树/Owenlight-圣骑士-决策树.md:35`（流程图）、`:84`（第 0a 行）、`:91`（第 6.1 行"保命技能，Hammer of Justice、Judgement 作回退"）。改法：写明赶路不还手里也不让位，`save_healer` 的施法在 Owenheal 的保命之后、Hammer of Justice 之前带上自己的保命（内容按第 1 条的决定）。

</details>

<details>
<summary>Details</summary>

## 一个施法里的两个 Lay on Hands

骑士 15% 被 1 码内的 M 打，Owenheal 10% 被 W 打时，`save_healer` 发出的施法是：

```
W 在 10 码内，DP 可用：   LoH→2137, BoP→2137, DP, LoH→2135, HoJ→W
W 在 10 码内，DP 冷却：   LoH→2137, BoP→2137,     LoH→2135, HoJ→W
骑士 80%：               LoH→2137, BoP→2137,               HoJ→W   （和改动前一样）
```

执行器按顺序试（`execute.py:258-319`）。下面的模拟用的是让假游戏按目标拒绝的版本（只在临时脚本里改，没动仓库），每轮间隔 1 秒：

```
                                              r1                              r2          r3
A  DP 冷却，只有 r1 被拒（视线）               LoH→2137 ✗  BoP ✗  LoH→2135 ✓   attack W    BoP→2137
B  DP 可用，只有 r1 被拒（视线）               LoH→2137 ✗  BoP ✗  DP ✓         attack W    LoH→2137
C  DP 冷却，Owenheal 38 码（射程）             LoH→2137 ✗  LoH→2135 ✓          attack W    hold
G  DP 可用，每轮都被拒（视线）                 LoH ✗  BoP ✗  DP ✓              attack W    LoH ✗ BoP ✗（之后每轮一样）
```

B 和 G 里 Divine Protection 在 r1 放出，之后 60 秒链里不再带自己的保命。A 和 C 是新问题：Divine Protection 冷却时，链尾的对自己的 Lay on Hands 在 Owenheal 被拒的同一轮就放了，执行器把 Lay on Hands 标为一小时不可用（A 结束时还剩 3595 秒）。A 的 r2 里 Owenheal 已经回到视线里，没有这一项的话，他在 r2 或 r3 就能拿到 Lay on Hands（B 的 r3 就是这样）。Divine Protection 冷却 5 分钟，Forbearance 只挡 60 秒，所以"Divine Protection 用过 1 到 5 分钟、两人又同时濒危"是会出现的窗口。

治疗被打时按用户规则往坦克那边跑，过门框、绕柱子时断一下视线很常见，一次视线拒绝不能说明他够不到；可他一直够不到时，不带这一项骑士就什么都放不了。第 1 条的改法 (b) 折中：Owenheal 被拒过一轮之后才给自己，骑士多等一轮（大约 1 秒）。`S.los_fails` 只记视线，射程被拒没有记录，选 (b) 要在 `learn` 里自己记。

## 水下第 3 级的让位

`self_save_now` 在 `breath_urgent`（气 ≤ 10 秒）时不出手，在大撤退和赶路不还手时不让位，其余时候 Owenheal 需要保命技能就让位。让位的前提是救治疗组接着会跑，可 `SELF_SAVE` 和 `rescue` 之间还有 `A_breath`。第 3 级（气 ≤ 20 秒）时，`A_breath` 每 3 秒发一次上浮移动，中间每轮 HOLD（`breath.py:160-185`）：

```
气 15 秒，两人濒危：    r1 A_breath move   r2 HOLD   r3 HOLD   r4 move     （没有任何保命）
气 25 秒，两人濒危：    r1 save_healer LoH→2137   r2 attack W   r3 BoP→2137
气 15 秒，Owenheal 满血：r1 self_save DP   r2 A_breath move
```

从气剩 20 秒到 10 秒，骑士在 20% 以下挨打，自己的 Divine Protection 一直不放；到 10 秒以下又轮到 `breath_urgent`，还是不放。Owenheal 的保命在第 3 级被 `A_breath` 挡住，这是改动前就有的；新的是骑士自己的保命也跟着被挡。和第 2 条同样的改法：`A_breath` 会出手时不让位，Divine Protection 瞬发，上浮移动作为第二个动作同一轮发，或者下一轮发。

`drop_controlled` 也排在 `rescue` 前面：攻击目标是只羊时，r1 让位、发 `stop_attack`，r2 才放 Lay on Hands 给 Owenheal；Owenheal 满血时 r1 就是 Divine Protection（模拟）。只晚一轮。

## 测试

我在 `%TEMP%` 下用 `git archive` 导出的 HEAD 上做了 14 处单点改动，每次跑 `test_paladin`、`test_retreat`、`test_travel`、`test_breath`。下面这些都有测试失败：去掉链里自己的保命、把它放到 Owenheal 的前面、在链里无条件加 Divine Protection、赶路里恢复让位、大撤退里恢复让位、去掉状态攻击者按距离、距离改成 100 码、`HP_FALL_S` 改成 1 或 3、不看 `forbearance_until`、不记 `forbearance_until`、完全不让位。没被抓住的是把自己的保命挪到 Hammer of Justice 后面，以及链里去掉对自己的 Lay on Hands；这两处改完再跑全部 544 个测试也都通过，原因见第 3 条。

</details>

<details>
<summary>文件</summary>

- `decide/trees/paladin.py` — `self_save_opts`（从 `r_self_save` 拆出来），`r_save` 在 Owenheal 的保命之后、`stun_opts` 之前接上它；`being_hit` 先看状态攻击者自己的 `distance`；`self_save_now` 在 `S.travel_hold` 时不让位。
- `decide/tests/test_paladin.py` — Owenheal 的保命被拒为视线时同一个施法放 Divine Protection；状态攻击者 4 码算、25 码不算；掉血窗口 1.5 秒算、2.5 秒不算。
- `decide/tests/test_retreat.py` — 大撤退中 Owenheal 低血时不让位。
- `decide/tests/test_travel.py` — `travel_hold_hp_pct` 10、两人濒危时赶路里自救。
- `decide/README.md`、`decide/trees/breath.py`、`决策树/README.md` — 骑士的 `self_save` 排在 `A_breath` 前面。
- `reviews/review-paladin-self-save-followup-20261208.md` — 上一轮复审。

整个功能：`git diff 5fab511..HEAD`；这一轮：`git show 5585b0e`。

</details>

**Verdict**: NEEDS_CHANGES
