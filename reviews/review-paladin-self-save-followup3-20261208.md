# 骑士自救三次复审：救治疗的施法只带 Divine Protection、上浮时不让位（01d652b）

01d652b 修了上一轮复审（review-paladin-self-save-followup2-20261208，NEEDS_CHANGES）的第 1-4 条。第 1 条按改法 (a)：`save_healer` 的施法在 Owenheal 的保命技能之后只接骑士自己的 Divine Protection，对自己的 Lay on Hands 不进去。第 2 条：气剩 `breath.WARN_S`（20 秒）以内、`A_breath` 会出手时，`self_save` 不让位。第 3 条补了两个测试，第 4 条改了模块说明、README 1b 和角色文档。在提交的 HEAD 上，546 个 Python 测试和 check.js（75094 项）都通过；去掉第 1、2 条的任何一处改动，都有测试失败。

**Watch for：** 第 2 条不让位之后，放的是完整的自救（Divine Protection，回退对自己 Lay on Hands）。气剩 10-20 秒、两人都濒危、Divine Protection 在冷却时，骑士第 1 轮就对自己放 Lay on Hands，浮上来以后 Owenheal 只拿到 Blessing of Protection（确认，模拟）。第 1 条改法 (a) 要避免的就是这个结果，这里只是换了个场合；要不要同样只放 Divine Protection，需要 Supervisor 定。另外，改法 (a) 留下的等待（Divine Protection 冷却、Owenheal 一直够不到时骑士什么都不放）在 Owenheal 只差 Blessing of Protection 时也成立，那时他的 Lay on Hands 还没到用的时候（确认，模拟）。提交说明没有引用 Supervisor 对改法 (a) 的决定。

**Verdict**: APPROVED with suggestions

## High-level view

第 1 条：`r_save` 只从 `self_save_opts` 取 Divine Protection（`paladin.py:378`）。Divine Protection 在冷却、Owenheal 每轮都够不到时，骑士一直等，这是改法 (a) 写明接受的代价。上一轮没写到的是，这个等待也包括 Owenheal 在 15-25%、只差 Blessing of Protection 的时候：`self_save_now` 只看 `healer_saves` 是否为空，不管他的 Lay on Hands 到没到 15% 的线。

第 2 条：不让位之后跑的是 `r_self_save` 的完整选项。大撤退里对自己放 Lay on Hands 是用户原话（"没有或者冷却中，就对自己放 Lay on Hands"），赶路不还手时救治疗一直不会跑。上浮只挡几轮，浮上来以后救治疗照常跑，可这时 Owenheal 要的 Lay on Hands 已经用掉了。

测试：两个新测试在第 1、2 条的改动被去掉时都会失败。没抓住的是 `breath_acting` 门槛的上沿：门槛提到 30 秒、去掉门槛、去掉"在掉气"的条件，546 个测试都通过。这几种改法下，气还多或者已经在回气时骑士也不让位，Divine Protection 在冷却时就会把 Lay on Hands 用在自己身上。

文档：第 4 条列的位置都改了。角色文档流程图里 `save_healer` 的结果节点、README 第 2 条的顺序还没提 Divine Protection，`self_save_now` 的 docstring 还只写了大撤退。

<details>
<summary>Issues (4)</summary>

1. **[低｜确认｜模拟｜Supervisor 定] 上浮时把 Lay on Hands 用在自己身上** — `decide/trees/paladin.py:555`（`breath_acting` 时不让位）、`:520-543`（`r_self_save` / `self_save_opts` 的完整选项）。场景：气剩 15 秒、两人濒危、Divine Protection 冷却，r1 Lay on Hands → 2135，浮上来后 Owenheal 只拿到 Blessing of Protection。改法：Supervisor 选 (i) 只因 `breath_acting` 没让位时只放 Divine Protection，或 (ii) 保留并写进 README 1b、角色文档 0a；选 (i) 就加一个 Divine Protection 冷却的上浮测试。
2. **[很低｜确认｜模拟｜Supervisor 确认] 改法 (a) 的等待也包括只差 Blessing of Protection 的时候** — `paladin.py:555`、`:378`、`:342-353`（`healer_saves`）。场景：Divine Protection 冷却，Owenheal 20%，Blessing of Protection 每轮被拒为视线，骑士 4 轮自救 0 次。改法：Supervisor 确认；或者 `saves` 里没有他的 Lay on Hands 时，把对自己的 Lay on Hands 接在链尾。不管哪种，都在 README 1b 和角色文档 0a 写明这时骑士在等。
3. **[很低｜确认｜变异] `breath_acting` 门槛的上沿没有测试** — `paladin.py:478-481`、`decide/tests/test_paladin.py:974`。门槛改成 30 秒、去掉门槛、去掉 `draining`，546 个测试都通过。改法：加气 25 秒在掉气、气 15 秒在回气两个场景（Divine Protection 冷却、两人濒危），断言 `save_healer` 放 Lay on Hands → 2137。
4. **[很低｜确认] 三处文档没跟上** — `决策树/Owenlight-圣骑士-决策树.md:49`（流程图 `RS1Y`："Lay on Hands 或 Blessing of Protection，回退 Hammer of Justice、Judgement"）、`decide/README.md:256`（第 2 条的顺序）、`paladin.py:546-551`（`self_save_now` 的 docstring 只写大撤退）。改法：写上 Divine Protection 接在 Owenheal 的保命技能后面，赶路不还手和上浮时不让位。

</details>

## 需要 Supervisor 定的

1. **上浮时对自己的 Lay on Hands（Issues 第 1 条）。** 气剩 10-20 秒、两人都濒危、Divine Protection 在冷却时，Lay on Hands 给谁。(i) 和改法 (a) 一样只放 Divine Protection，Lay on Hands 等浮上来后按"先救治疗"给 Owenheal，骑士在水下多挨几轮；(ii) 保留现状，像大撤退一样给自己。我倾向 (i)，因为它和第 1 条的理由一致。
2. **改法 (a) 的等待（Issues 第 2 条）。** 确认 Divine Protection 在冷却、Owenheal 的保命技能每轮都被拒时，骑士不放任何自救，包括 Owenheal 在 15-25%、只差 Blessing of Protection 的时候。另一个选择是 Owenheal 不低于 15% 时，把对自己的 Lay on Hands 接在链尾；代价是他随后掉到 15% 以下时没有 Lay on Hands 可用。

<details>
<summary>Details</summary>

## 上浮时对自己的 Lay on Hands

下面的模拟用测试里的 `Sim`（在 `git archive` 导出的 HEAD 上，没动仓库），骑士 15% 被 1 码内的 M 打，Owenheal 10% 被 W 打，Divine Protection 在冷却：

```
                              r1                           r2              r3          浮上来后 r1
气 15 秒，在掉气（现在）        self_save  LoH→2135 ✓        A_breath 上浮   HOLD        save_healer BoP→2137（LoH 还要冷却 3596 秒）
气 25 秒，在掉气               save_healer LoH→2137 ✓       attack W
气 15 秒，在回气               save_healer LoH→2137 ✓       attack W
```

5585b0e 和 01d652b 加的三种不让位，理由都是"救治疗组跑不到"。大撤退和赶路不还手时一直跑不到；`A_breath` 只在气剩 20 秒以内占着，每 3 秒发一次上浮，回气后救治疗照常跑。上浮这几轮里放出去的对自己的 Lay on Hands，就是浮上来后 Owenheal 拿不到的那一个。

选 (i) 的话，改动在 `r_self_save`（`paladin.py:520-529`）：只因为 `breath_acting` 而没让位时（不在大撤退、不在赶路不还手，`rescue` 有目标且 `healer_saves` 不为空），选项只留 Divine Protection，用 `r_save` 同样的过滤。反过来的理由是：骑士在水下 20% 以下挨打，再等几轮可能先死，那样 Owenheal 什么都拿不到。

## 改法 (a) 的等待

```
DP 冷却，Owenheal 10%，LoH / BoP 每轮被拒（视线）    r1-r5  save_healer LoH→2137 ✗ BoP→2137 ✗      骑士自己 0 次
DP 冷却，Owenheal 20%，BoP 每轮被拒（视线）          r1-r4  save_healer BoP→2137 ✗                骑士自己 0 次
  回到视线                                           r1 BoP→2137 ✓   r2 attack W   r3 self_save LoH→2135 ✓
```

第二种情况下 Owenheal 不低于 `LOH_HP`（15），他的 Lay on Hands 不在 `saves` 里，可 `self_save_now`（`paladin.py:555`）只要 `healer_saves` 里有 Blessing of Protection 就让位，改法 (a) 又把骑士的 Lay on Hands 挡在链外。Divine Protection 冷却 5 分钟，Forbearance 挡 60 秒，所以这个窗口在上一次 Divine Protection 之后 1 到 5 分钟。

## 测试

我在 `%TEMP%` 下 `git archive` 导出的 HEAD 上做了 10 处单点改动，每次跑全部 546 个测试。有测试失败的：链里放回对自己的 Lay on Hands、Divine Protection 挪到 Hammer of Justice 后面、链里去掉 Divine Protection、链里只留 Lay on Hands、`self_save_now` 去掉 `breath_acting`、`breath_acting` 门槛降到 10 秒、去掉 `S.travel_hold`。全部通过的：`breath_acting` 门槛改成 `breath.IMPORTANT_S`（30 秒）、门槛去掉（在掉气就算）、去掉 `draining` 条件。上面第一张表的第 2、3 行可以直接做成测试，把这三处固定下来。

</details>

<details>
<summary>文件</summary>

- `decide/trees/paladin.py` — `r_save` 只从 `self_save_opts` 取 Divine Protection（`:378`）；新的 `breath_acting`（`:478-481`）；`self_save_now` 在它为真时不让位（`:555`）；模块说明（`:11-24`）。
- `decide/tests/test_paladin.py` — `:955` W 在 10 码内，Divine Protection 在 Hammer of Justice 前面、链里没有对自己的 Lay on Hands（Divine Protection 冷却时也没有）；`:974` 气 15 秒、两人濒危：`self_save`。
- `decide/README.md` — 1b（`:255`）。
- `决策树/Owenlight-圣骑士-决策树.md` — 流程图 `:35`、0a `:84`、6.1 `:91`。
- `reviews/review-paladin-self-save-followup2-20261208.md` — 上一轮复审。

整个功能：`git diff 5fab511..HEAD`；这一轮：`git show 01d652b`。

</details>

**Verdict**: APPROVED with suggestions
