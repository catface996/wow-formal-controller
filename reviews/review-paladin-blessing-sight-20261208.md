# 骑士补 buff 被拒时按人翻倍退避，10 秒起到 60 秒（99596a7）

99596a7 把骑士补 buff 的"目标被拒就跳过这个人 10 秒"改成按人翻倍退避。`learn` 在 `memory["buff_skip_n"]` 里给每个被拒的队员记连续被拒的次数 n，跳过 `min(60, 10 × 2^(n-1))` 秒；对他的 buff 被受理一次，n 就清掉（`decide/trees/paladin.py:294-302`）。起因是今天影牙城堡里 Owenfrost 的 Blessing of Wisdom 因为视线被拒了 15 次，Supervisor 替用户定了"按人退避，和 buff 没生效那条一样，10 秒起，翻倍到 60 秒"。实现符合这个决定：id 的写法前后一致；第一个选项被拒、回退给另一个人受理时，只清受理的那个人；救治疗和应急治疗既不读也不写这两个键，`buff_wait` 和没生效的退避也没被碰。550 个测试通过，去掉翻倍、封顶或重置，都有测试失败。

**Watch for：** 回退给另一个人受理的情况没有测试。把重置改成"清掉所有人"或"清第一个选项的人"，550 个测试照样通过（确认，变异）；今天 11:39:44 就出现过一次这样的动作。n 没有上限：连续第 1025 次被拒时，`2 ** 1024` 转浮点会抛 OverflowError，骑士整个 `prepare` 中断，那一轮救治疗和应急治疗都看不到人（确认，模拟；前提是对同一个人连续被拒约 17 小时，实际几乎碰不到）。角色文档第 1 节第 1 步还写着"这个人 10 秒内跳过"（确认）。

**Verdict**: APPROVED with suggestions

## High-level view

被拒次数记在动作里的目标 id 下（字符串），和 `buff_skip`、`r_buffs` 的过滤、受理时的 `tid` 是同一种写法。`prepare` 只清到期的 `buff_skip`，`buff_skip_n` 一直留着，直到对他有一次 buff 被受理；受理了但没生效也算，之后由没生效那条自己的翻倍接手。按现在的 buff 表，一个动作里同一个人不会出现两次。

拿今天的日志套新规则：11:30:38–11:33:10 那段，按旧规则每 11 秒左右被拒一次，共 15 次；按新规则只会被拒 5 次，Owenfrost 的 Blessing of Wisdom 大约晚 27–32 秒上身。08:08–08:10 Owentank 的那段从 12 次降到 4 次，Blessing of Might 晚 5–10 秒。

执行器把视线、距离、朝向、目标无效四种拒绝都归成 `why == "target"`，这四种现在都会翻倍。README 写的是"距离、视线"，Supervisor 的决定只说了视线。今天日志里 buff 的目标被拒全是视线。

n 不随时间过期，也没有上限。骑士死亡、守护重启、长时间读不到时，记忆整个清空，n 也跟着清掉。队员死了、走远了、骑士蓝不够时，n 都留着，过很久以后第一次被拒，可能直接等 60 秒。没生效那条的 `buff_misses` 也是这样，算和决定说的"一样"。没有上限的问题在 1025 次时会变成异常。

翻倍、封顶、重置这三处被改动时，测试都会失败。测试抓不住的是：回退选项受理时的重置、只有 buff 动作才计数的条件、视线以外的拒绝也翻倍。文档只漏了角色文档第 1 节"记账"那一步，README 里有两处用词不准。牧师的队伍 buff（`shared.PARTY_BUFF_SKIP_S`）还是固定 10 秒，决定只说了骑士，不在这次范围里。

<details>
<summary>Issues (7)</summary>

1. **[低｜确认｜变异] 回退给别人受理时的重置没有测试**：`decide/trees/paladin.py:301-302`。把 `refused.pop(str(tid), None)` 改成 `refused.clear()`、改成清第一个选项的人、或者只在第一个选项受理时才清，550 个测试都通过。改法：加一个测试，预置 `buff_skip_n = {"2137": 3}`，让 Owentank 的 Might 因视线被拒、回退给 Owenheal 的 Wisdom 被受理，断言结果是 `{"2136": 1}`，Owentank 下一次被拒等 20 秒。
2. **[低｜确认｜模拟] n 没有上限，第 1025 次时抛 OverflowError**：`paladin.py:299-300`。预置 n = 1024 再被拒一次，`d["errors"]` 里是 `Owenlight:prepare OverflowError`，`buff_skip` 没写进去，下一轮又会去放、又被拒。`prepare` 后面的 `rescue_target` / `emergency_target` 都跳过了，救治疗组和应急治疗组的 `when` 都看到 None。改法：存的次数封顶（例如 `refused[k] = min(n, 7)`），或者指数封顶（`2 ** min(n - 1, 6)`），再加一个预置大 n 的测试。
3. **[低｜确认] 角色文档第 1 节第 1 步过时**：`决策树/Owenlight-圣骑士-决策树.md:21` 还写"补 buff 的动作因目标问题（距离、视线）失败：这个人 10 秒内跳过（`buff_skip`）"。改法：写成 10 秒起翻倍到 60 秒、`buff_skip_n` 记连续次数、被受理清零；第 5 步（`:25`）可以补一句 `buff_skip_n` 不随跳过期清掉。
4. **[低｜确认｜模拟｜Supervisor 确认] 距离、朝向、目标无效的拒绝也翻倍**：`decide/execute.py` 的 `classify` 和 `paladin.py:298`。模拟 "target out of range"，Owentank 的 Might 在第 0、10、30、70 秒发出，n = 4。决定只说了视线。改法：请 Supervisor 确认。保留的话，README:265 和角色文档 `:119` 写全四种原因，再加一个距离被拒的测试（现在把计数收窄到 `detail == "sight"`，550 个测试都通过）；不保留就按 `detail == "sight"` 收窄，其余原因还是固定 10 秒。
5. **[很低｜确认｜推理] 连续被拒的次数不随时间过期**：`paladin.py:295`。只有对他的 buff 被受理、或者整个记忆被清空时，n 才会清掉。他死了、走出 30 码、骑士蓝不到 15% 的那段时间里 n 都留着，回来以后第一次被拒，就按旧的 n 等（最多 60 秒，不是 10 秒）。改法（可选）：最后一次被拒超过例如 2 × `BUFF_LOS_MAX_S` 就忘掉 n；或者在 README 写明"连着"指的是中间没被受理过，不管隔了多久。
6. **[很低｜确认｜变异] "只有 buff 动作才计数"没有测试**：`paladin.py:294`。去掉 `startswith("buff")` 这个条件，550 个测试都通过。代码本身是对的：模拟一次应急治疗因视线被拒之后，`buff_skip_n` 和 `buff_skip` 里都没有记录。改法：加一个测试，Owenheal 的 Lay on Hands 或 Holy Light 因视线被拒，断言他的 Wisdom 下一轮照常放出去。
7. **[很低｜确认] README 和角色文档的两处用词**：`decide/README.md:265` 写"20 分钟被视线拒了 15 次"，日志里这 15 次都在 11:30:38–11:33:10 这 152 秒里，大约每 11 秒一次。README:265 和角色文档 `:119` 写"对他放成功一次"，代码按"被受理"算（没生效也清零），建议写成"对他的 buff 被受理一次（没生效也算）"。

</details>

<details>
<summary>Details</summary>

## `buff_skip_n` 的记账：键、重置时机、回退选项

```
上一轮的 buff 动作 + 执行结果 (learn, why 以 "buff" 开头)
  ├─ tried 里每个 ok=False, why="target" 的选项
  │     k = str(tr["target"])                    ← 动作选项里的目标，cast() 已转成 str
  │     buff_skip_n[k] += 1
  │     buff_skip[k] = t + min(60, 10·2^(n-1))
  └─ 受理 (ok) 且有 tid
        buff_skip_n.pop(str(tid))                ← tid = 执行器 args["target"]，_target() 也是 str
prepare：只清到期的 buff_skip / buff_wait，buff_skip_n 留着
r_buffs：str(member id) in buff_skip → 这个人所有 buff 本轮不补
```

三处的 id 都是 `cast()` 转出来的 `str`：执行器失败记录里的 `target` 就是选项里的值，受理时的 `args["target"]` 也经过 `_target()` 转成 `str`。今天日志里也都是 `'2138'` 这种写法。

第一个选项被拒、回退给另一个人受理，今天真的出现过：11:39:44 的动作里，Wisdom → 2137（Owenheal）被视线拒，回退 Might → 2139（Owenblade）被受理。代码只清受理的那个人。用 Sim 模拟：预置 `{"2137": 3}`，Might → 2136 被拒、Wisdom → 2137 被受理，下一轮学到的是 `{"2136": 1}`。不过没有测试固定这个行为，见"测试"一节。

一个动作对同一个人试两次，按现在的 `BUFF_ORDER` / `BLESSING_FOR` 不会发生：每人只有一个祝福带目标，Devotion Aura 不带目标。以后如果给同一个人加了第二个带目标的 buff 作回退，一个动作会让 n 涨 2，第一次就等 20 秒。

重置看的是"被受理"，不看"生效"。没生效的走 `verify_buffs` 的 `buff_wait` 翻倍，键是 `名字|技能`，和按 id 的 `buff_skip` 分开。计数只在 buff 动作里做，所以对他受理的 Holy Light（应急治疗、救治疗）不会清他的 buff 次数；这些动作因视线被拒也不加次数（模拟：拒绝后 `buff_skip_n` 不存在，`buff_skip` 是空的）。救治疗和应急治疗都不读 `buff_skip`。

## 影牙城堡那一段按新规则会怎样

`logs/decide_Owenlight.jsonl`（正式目录，到 11:44）里，buff 动作的目标被拒一共 47 次，全是视线：Owenfrost（2138）28 次、Owentank（2136）13 次、Owenheal（2137）4 次、Owenblade（2139）2 次。11:16–11:36 那 15 次全是 Wisdom → 2138，集中在 11:30:38–11:33:10，间隔 10.0–12.1 秒，11:33:21 被受理。

```
旧（每次 10 s）：+0 +11 +22 … +152 共 15 次被拒，+163（11:33:21）受理
新（10/20/40/60/60）：+0 +10 +30 +70 +130 被拒（+130 = 11:32:48，旧规则 11:32:47 也被拒）
                      +190（约 11:33:48–53，每步对齐轮次多 0–2 秒）受理
```

被拒的次数从 15 次降到 5 次，代价是 Owenfrost 的 Wisdom 大约晚 27–32 秒上身。08:08:52–08:10:47 Owentank 那段旧规则被拒 12 次、+125 秒受理，新规则在 +0、+10、+30、+70 被拒，+130 受理，Blessing of Might 只晚 5–10 秒。正式目录现在跑的还是旧代码，写这份审查时，从 11:42:23 起又是 Wisdom → 2138 每 10 秒左右被拒一次（到 11:44:11 已经 11 次）。

## 视线以外的 target 拒绝也翻倍

`execute.classify` 把含 "sight" 的回复算作 `target/sight`，含 "range" 的算 `target/range`，含 "facing" 的算 `target/facing`，含 "invalid target / no such target / target is dead / no target" 的算 `target/invalid`。`learn` 只看 `why == "target"`，不看 `detail`，所以这四种都会翻倍。模拟 "ERR target out of range"：Might → Owentank 在 +0、+10、+30、+70 发出，n = 4。

距离被拒通常发生在边界上：采集到的位置还在 30 码内，服务器那边他已经走远了。这时翻倍到 60 秒，他走回来以后可能要多等将近一分钟。好处是少浪费几轮。旧规则对四种原因一视同仁，各等 10 秒；README 第 265 行和角色文档第 119 行写的是"距离、视线"，朝向和目标无效没写；Supervisor 的原话只说了视线。今天的日志里没有距离被拒的记录，所以这是要 Supervisor 确认的范围问题，不是已经出现的问题。

## 计数不过期，也没有上限

`buff_skip_n` 只在两种情况下清掉：对他有一次 buff 被受理，或者守护把整个记忆清空（骑士死亡或变成鬼魂时 gate 给 `"now"`，长时间读不到给 `"after"`，还有守护重启）。所以"连着"的意思是"中间没有被受理过"，和隔了多久无关。只要还需要补，骑士最多隔 60 秒就会再试，所以一段连续被拒通常以一次受理结束。例外是还没受理、补 buff 的需要就先没了：他死了（`skip_dead`）、走出 30 码、骑士蓝低于 15%、状态读不到，或者上面的规则占住了每一轮。这时 n 留着，下一次被拒直接按旧的 n 等，最多 60 秒。没生效那条的 `buff_misses` 也只在生效时清掉，行为一样，所以这一条只是"可以改"。

没有上限的后果更具体：

```python
n = refused[k] = refused.get(k, 0) + 1
m.setdefault("buff_skip", {})[k] = t + min(BUFF_LOS_MAX_S, BUFF_LOS_SKIP_S * 2 ** (n - 1))
#                                              n = 1025: 2 ** 1024 → float → OverflowError
```

`min` 在乘法之后才起作用。预置 n = 1024、再被拒一次，模拟结果是 `[{'node': 'Owenlight:prepare', 'error': 'OverflowError: int too large to convert to float'}]`，`buff_skip` 是空的，n = 1025。因为跳过没写进去，下一轮又会放、又被拒、又抛异常。`learn` 是 `prepare` 的第一步，异常让 `verify_buffs`、`rescue_target`、`emergency_target` 等后面的步骤那一轮都不跑；救治疗组和应急治疗组靠 `c.flags.get(...)` 判断，看到的是 None，就会跳过。按 n ≥ 4 以后每 60 秒最多被拒一次算，要对同一个人连续被拒约 17 小时，中间骑士不死、守护不重启，实际几乎碰不到。改起来只要一行，而且这条路径会碰到救治疗，所以建议加上限。

## 测试：变异结果

两个新测试固定了 10/20/40/60/60 的节奏（`decide/tests/test_paladin.py:316`），也固定了"受理一次从 10 秒重新算"，中间夹了一次没生效（`:324`）。我在临时副本里跑了 11 个变异，每次都清掉 pyc、不写新的 pyc，跑全部 550 个测试。去掉翻倍、去掉封顶、去掉重置、指数从 n-1 改成 n、上限改成 80 秒、跳过期一结束就忘掉次数，这 6 个都有 1–3 个测试失败。

活下来的有三组。第一组是回退选项受理时的重置：改成 `refused.clear()`、改成清第一个选项的人、或者只在第一个选项受理时才清，都通过。现有测试里只有 Owentank 缺 buff，受理的人总是第一个选项的人，这三种写法分不出来。第二组是去掉 `startswith("buff")` 条件，让救治疗、应急治疗因视线被拒也计数，测试照样通过。这个条件旧代码里就有，但新的计数也挂在它下面，"救治疗、应急治疗不受影响"这一点现在没有测试固定。第三组是只让 `detail == "sight"` 计数，也通过，说明距离被拒也翻倍这件事没有测试。

</details>

<details>
<summary>File map</summary>

- `decide/trees/paladin.py`：新增 `BUFF_LOS_MAX_S`；`learn` 按人记 `buff_skip_n`，跳过时长翻倍封顶，受理时清零；模块说明第 49 行。
- `decide/tests/test_paladin.py`：两个新测试，翻倍到 60 秒（`:316`）和受理后重新算（`:324`）。
- `decide/README.md`：第 265 行改写跳过规则。
- `决策树/Owenlight-圣骑士-决策树.md`：不补的人（`:119`）、常量表（`:135`、`:467`）、流程图节点（`:436`）。

完整 diff：`git diff da47a0d 99596a7`（在 `C:\Users\Administrator\Desktop\wow-pal-blessing`）。

</details>
