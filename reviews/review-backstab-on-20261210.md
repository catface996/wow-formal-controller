# Owenblade 重新打开 Backstab（主手换成匕首 Meteor Shard）

依据：提交 2175f0e（分支 blade-backstab）对 main 951bb00（`git diff 951bb00 2175f0e`）；Supervisor msg_7293164b55d9。严重程度分 高 / 中 / 低 / 极低；把握程度分 已确认 / 很可能 / 可能。

2175f0e 把 `decide/skills/Owenblade.json` 里 Backstab 的 `enabled` 改回 `true`，注释写明 2026-12-10 主手换成 Meteor Shard（6220，item_info subclass 15，匕首），主手再换成非匕首时改回 `false` 并重启守护。产品代码没有改：树仍然只在碰巧站在怪正后方 60° 内时把 Backstab 排在 Sinister Strike 前面，执行器只放技能文件打开的技能。测试类 `BackstabOff` 改成 `BackstabOn`，关着的路径改成从集合里拿掉 Backstab 来测；README、`rogue.py` 文档串和盗贼决策树同步改了。decide 1234 个测试通过，4 个变异全部被杀掉，文件按字节还原。

**Watch for:**
- 失败的 Backstab 也加连击点（低，已确认；旧问题，这次多了一个失败来源）：`learn()` 受理就 +1，盗贼的 `prepare` 不读 `failed_cast` 减回。MCP 预检不查"在不在背后"，角度不对的 Backstab 会回 "OK queued"，Sinister Strike 兜底接不上，连击点多算 1，Eviscerate 提前。
- 日志里 Backstab 从没真正生效过（低，很可能）：12-04 至 12-08 受理的 757 次 Backstab 按扣 60 能量算，有 75 个时间窗超出能量上限加回复，按不扣能量算一个也没有。`is_behind` 和怪朝向读数从没和服务器的背后判定对过，重启后的头几场是第一次检验。

**Verdict**：APPROVED

## High-level view

改动只有一个开关和几处文字。JSON 能解析；README 和技能文件仍是 CRLF（628 / 128 行，无裸 LF），`test_rogue.py`、`rogue.py`、决策树文档仍是 LF；`git diff --check` 只报 CRLF 文件新行末尾的 CR；5 个文件 +44 / -17，都是说明里列的行。

打开之后，`combo()` 在背后时列 `(Backstab, Sinister Strike)`，不在背后只列 Sinister Strike，再按上次读到的能量过滤：≥ 60 发 Backstab 带 Sinister Strike 兜底，45–59 只发 Sinister Strike，不足 45 不放。`learn()` 的连击点计数没动。decide 里其他读技能文件的地方（`__main__.py:45-47`、`tests/party.py:129-131`、`skills_sync.py`）都没有假设它关着；party 测试的盗贼从这次起带着 Backstab 跑。盗贼没有读条，castbar 不受影响；`pairing.py` 不看技能。

风险在连击点。受理即 +1、失败不减，`reviews/review-trees-20261204.md` 第 21 条和 `reviews/review-events-d-20261208.md:114` 提过，定为以后在 `prepare` 里减回。Backstab 带来一个 Sinister Strike 没有的服务器端失败：不在背后，主要出在怪转身而朝向读数还没跟上的时候。

12-04 到 12-08 Backstab 一直被受理却没扣能量，那几天主手早就不是匕首，这次是它第一次真正上场。castwatch 从 12-09 起才写 `cast_failed` 行，那时 Backstab 已经关了，没有"不在背后"失败的记录可以估频率。

<details>
<summary>Issues (3)</summary>

1. **失败的建点技能不减连击点**（低，已确认）— 重启后看 `logs/decide_Owenblade.jsonl` 的 `"cast_failed": "Backstab"` 行；出现"不在背后"一类失败，就按 events-d 审查排好的修法在 `prepare` 里用 `failed_cast(c, BACKSTAB, SS)` 减回 1 点，也可以在怪的目标是盗贼时不放 Backstab。
2. **Backstab 从没在实战里生效过**（低，很可能）— 重启后的头几场核对：Backstab 受理后能量掉了 60（之后约 2 秒内的建点技能被能量拒绝或不发），没有 `cast_failed` 的 Backstab；还是不扣能量就改回 `false`，查装备。
3. **文档串断行**（极低，已确认）— `rogue.py:36` 只剩 `with Meteor Shard, a dagger), Sinister`，下次碰这段时重排。

</details>

<details>
<summary>Details</summary>

## 失败的 Backstab 和连击点

`decide/trees/rogue.py:325-345` 的 `learn()` 只看受理（已确认）：

```python
elif do == "cast" and ok:
    name = entry.get("name")
    if name in BUILDERS:
        ...
        m["cp"] = min(MAX_CP, m.get("cp", 0) + 1)
```

`prepare`（`rogue.py:307-322`）调了 `S.undo_failed_cast(c)`，它只还公共冷却和读条，`shared.py:1347` 写明各树要自己从 `failed_cast` 取回别的东西；治疗、法师、骑士都这么做了，盗贼没有。服务器事件报告 Backstab 失败后，盗贼下一轮能马上出手，但连击点多了 1。

MCP 预检不查背后（已确认）：12-04 到 12-08 Backstab 的 251 次预检拒绝是能量 78、目标无效 74、冷却 54、射程 24、视线 21，没有一条和背后有关；锤子的 Backstab 也一直回 "OK queued"。执行器的兜底只在预检拒绝时接下一个技能（`execute.py:351` 的 `_cast`），服务器端失败时 Sinister Strike 不会补上，这一轮白费一个公共冷却。

失败频率取决于朝向读数（很可能）。`BEHIND_DEG = 60`（`rogue.py:99`），cmangos 的背后判定很可能是怪正面 180° 以外，即正后方 ±90°（没有服务器源码可查），留了 30° 余量。最容易出错的是怪刚转向盗贼的时候：`is_behind`（`rogue.py:174-181`）只看记录里的 `facing`，不看怪的目标是不是盗贼，朝向读数晚一拍就会在怪的正面放 Backstab。只用 Sinister Strike 时这个计数已经在漂：12-09、12-10 受理后失败的 Sinister Strike 有 36 次（code 141 29 次，bad_target 7 次），12-09 Eviscerate 因 `no_combo_points` 失败 7 次。

后果只在输出：Eviscerate 在实际 3 点时放出，不影响生存或走位。

## 12-04 至 12-08 日志里的 Backstab

日志不记能量，只能从受理时间反推（`logs/archive/decide_Owenblade-2026120{6,7,8,9}-*.jsonl`，只读）。从每次受理的 Backstab 起取 6 秒内受理的 Backstab、Sinister Strike、Eviscerate、Kick、Gouge、Feint，累计花费超过 100（上限）加每 2 秒 20 点回复，就说明其中至少一次没扣能量。Slice and Dice 不算，它那几天不带目标，本来就没生效。

逐日结果（受理的 Backstab / 按扣 60 算不可能的窗 / 按扣 0 算不可能的窗）：12-04 302 / 54 / 0，12-05 144 / 9 / 0，12-06 114 / 3 / 0，12-07 162 / 9 / 0，12-08 35 / 0 / 0。757 次里的 75 个窗只有"Backstab 不扣能量"能解释，其他技能按真扣能量全部说得通。12-04 起主手就不是匕首，这个守护从没放出过一次生效的 Backstab（很可能）。所以 `is_behind` 用的朝向约定（`facing` 弧度、0 朝 +x，`collector/record.py:240` 记录）和服务器的背后判定从没在实战里对上过；出问题会表现为 `cast_failed` 行，或者 Backstab 受理后能量没掉。

## 测试和变异

`BackstabOn` 覆盖文件里 Backstab 打开、在背后按文件集合发 Backstab 带 `[Sinister Strike]` 兜底、在侧面（偏背后 90°）不发 Backstab 也不 `move_to`、从集合拿掉 Backstab 时 4 次 Sinister Strike 后 Eviscerate。能量门由原有的 `ComboPoints.test_a_combo_spell_the_energy_cannot_pay_is_not_sent`（40 不放，50 只放 Sinister Strike 无兜底）覆盖。

在工作树里跑 `python -m unittest discover -s decide/tests -t .`：1234 个测试，OK（135 秒）。变异脚本基线 OK；M1 文件改回 false、M2 `BUILDERS` 去掉 Backstab、M3 忽略背后、M4 执行器忽略打开集合分别被 2 / 1 / 1 / 1 个测试杀掉；还原后 OK，`git status` 干净。

没测：60° 边界附近的角度；Backstab 受理后服务器报失败时连击点的去向（上面那个旧缺口）。

</details>

<details>
<summary>File map</summary>

- `decide/skills/Owenblade.json`：Backstab `enabled` 改回 `true`，注释加 2026-12-10 换匕首。
- `decide/tests/test_rogue.py`：`BackstabOff` 改成 `BackstabOn`，关着的路径改用拿掉 Backstab 的集合。
- `decide/trees/rogue.py`：模块文档串里 Backstab 的说明。
- `decide/README.md`：盗贼施法顺序里 Backstab 那一条。
- `决策树/Owenblade-盗贼-决策树.md`：施法表第 3 行的条件。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-backstab diff 951bb00 2175f0e`。

</details>

发现：1. 失败的建点技能不减连击点（低）；2. Backstab 从没在实战里生效过，重启后核对（低）；3. `rogue.py:36` 文档串断行（极低）。没有阻塞项。

VERDICT: APPROVED
