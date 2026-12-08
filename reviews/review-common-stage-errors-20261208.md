# common 某一步出错只关掉那一步，五个守护的文件照常写

审查对象：工作树 `wow-common-err`，分支 `common-stage-errors`，提交 6321137，对比 a3e1ea6（`git diff a3e1ea6..HEAD`）。需求是 Supervisor msg_9e5b77e04755：某一步出错只关掉那一步，其余照样写文件，出错写进日志和事件；同一条消息还要求保留 a3e1ea6 的"别的地图上有活着的人在打就放开不还手，日志里写清是谁、在哪张地图"。

以前 `Pipeline.process` 里任何一步抛异常，`runner.Common.run` 记一行 `round_error`，这一轮五个 `data/guards/<member>.json` 都不写，守护全部判成 `stale`、什么也不做。现在 ③ 来路、④ 赶路不还手、⑤ 大撤退各自包在 try 里：③ 按人隔离，出错的人这一轮不记点；④ ⑤ 出错时输出 `travel.off()` / `retreat.off()`（`hold: false` / `on: false`、`state: "error"`、`error`），并换一个新的 `Travel` / `Retreat` 从头判断；① 基础指标、② 主力和拼输出出错仍然跳过这一轮。每次失败在 `common.jsonl` 记 `stage_error`（一段连续失败的第一轮记一行，之后每 60 秒最多一行，带 `count`），恢复时记一行 `stage_ok`；控制台把两种行显示为关键事件「错误」，check.js 加了 5 个用例。common 115、decide 581、collector 146、longmove 265 个测试全过，check.js 在真实日志上 102296 项通过、0 失败；6 个新测试里 5 个在 a3e1ea6 上失败（没有文件）。

Watch for：
1. 大撤退已经结束（`done`，比如"走不动"）、危险还在时，⑤ 只要出错一轮，下一轮就会在同一波里重新开始撤退，违反"这一波打完之前不会再撤第二次"（confirmed，探针复现）。
2. ⑤ 隔一轮出错一次时，撤退每轮开关一次，每次都是新的 `since`，守护在打和停手之间来回切换（confirmed，探针复现；这是作者写明的"从头开始"的后果，需要决定要不要收紧）。
3. 出错能看到的地方还有缺口：同一轮拼输出也出错时，④ ⑤ 的出错和重置没有任何日志；`scripts/check_issues.py`、`scripts/observe_logs.py` 只认 `round_error`，以前能列出的这类错误现在列不出来（confirmed）。

**结论**：APPROVED（有建议）

## High-level view

关掉时的值和平时的输出键相同，只多一个 `error`。守护只读 `hold` / `on` 两个布尔值，`/api/party` 的 `pause_moves` 为 false，长途移动把 `error` 当成 `idle`，所以各处都按"没有这一步"照常打。我没找到会让五个文件一起不写的新路径。

④ ⑤ 出错后重置，而不是恢复成出错前的状态。守护对这两步的记忆按 `since` 记，恢复会让同一个 `since` 回来，出错那一轮下的攻击命令就不会再被停掉；重置以后 ④ 这一场按 `fight` 打完，⑤ 重新开始时带新的 `since`，攻击命令会再停一次。所以对 ④ 和正在进行的撤退，重置是对的选择。问题在 ⑤ 的 `done`：重置把"这一波已经撤过"一起丢了（第 1 条），隔轮出错时撤退会反复开关（第 2 条）。

`stage_error` / `stage_ok` 的节流、边界和恢复我都跑过，和 README 一致。缺口是同一轮拼输出也出错时 ④ ⑤ 的失败不留痕迹（第 3 条），几个人同一轮来路出错时只留第一个人的错误（第 4 条）。控制台的关键事件栏把"恢复"行也标成「错误」（第 7 条）；两个离线脚本和流程文档没跟上新的行和新状态（第 6 条）。

Supervisor 的第二点保留了：放开行的 `why` 是 "Owenheal fights on map 33" / "... on map unknown"，现在测试也断言日志行。测试在 a3e1ea6 上能复现"没有文件"，但几个变异存活：④ ⑤ 只用 TypeError 测、时钟和记录 `ts` 相同、来路只有一个人出错（第 5 条）。

<details>
<summary>Issues (7)</summary>

1. **撤完了以后出错，同一波里会再撤一次**（中；confirmed，探针复现；`common/pipeline.py:137-143`、`common/retreat.py:251-252,302`、`common/README.md:106,164`）：`done` 的作用是"这一波打完之前不会再撤第二次"。出错时换成新的 `Retreat()`，状态回到 `idle`，危险还在、分数到线就重新开始。我用 test_retreat 的"走不动"情形（6 只怪在打坦克，主力不动）：不出错时一直是 `done`；出错一轮以后，下一轮新开一次撤退（五人都有来路），走了 6 轮又以 `stuck` 结束，日志是两组 start / tick / end。这 6 秒里没人还手，坦克走不动，其他人沿自己的来路走开。修法：重置后如果 `was == "done"`，把新 `Retreat` 设成 `done`、`sign_t = ts`（可顺带 `retreated = True`，让这一波的 assess 行不写成没撤过），等这一波安静 3 秒后再回到 `idle`。我在临时副本里加了这两行，探针一直是 `done`，common 115 个测试照样全过。另外补一个测试，README "某一步出错"的 ⑤ 那一行写上这条。
2. **隔轮出错时撤退每轮开关**（低；confirmed，探针复现；`common/pipeline.py:137-143`、`common/README.md:164`）：6 只怪在打队伍、⑤ 每隔一轮抛一次异常，10 轮里 on / off 交替，新开了 5 次撤退，每次 `since` 都不同。守护在 off 的那一轮进普通战斗树，可能下攻击命令；on 的那一轮 `r_stop_attack` 按新的 `since` 再停一次，`r_walk` 从第一个点重新算。重新开始是作者写明的选择，这里不要求改。如果要收紧，可以让出错时正在撤或已撤完的这一波都按第 1 条记成 `done`（和 ④ 出错后"这一场打完之前不再不还手"一个规则）；不改的话，README 把这种情况写进去。
3. **同一轮拼输出也出错时，④ ⑤ 的出错不留痕迹**（建议；confirmed，探针复现；`common/pipeline.py:128-143,167`）：`report()` 最后才调用，`for_guard` 一抛异常它就不跑，可重置已经做了。探针：不还手中，④ 和 `for_guard` 同一轮抛异常，五个文件不写，日志只有拼输出的那条 `round_error`，`Travel` 已变回 `idle`、`failing` 为空，下一轮是 `fight`，那次不还手为什么丢了，日志里看不出来。修法：在 ⑥ 之前先算出这一轮的 stage 行放在 pipeline 上（例如 `self.pending`），`runner.run` 的 except 分支里也把它们记下。
4. **同一轮几个人来路出错，只留第一个人的错误**（建议；confirmed，探针复现；`common/pipeline.py:125`）：`setdefault` 只在第一次放进 `failure(e)`，后面的人只往 `members` 里加名字。探针：Owenheal 抛 KeyError、Owenfrost 抛 ValueError，只有一行，`error` 是 "KeyError: 'heal'"，`members` 是两个人，ValueError 哪里都看不到。修法：`members` 改成 `{名字: 错误}`，或者错误不同时各记一行；控制台的 `who` 跟着改。
5. **测试没钉住的几处**（低；confirmed，变异存活；`common/tests/test_stage_errors.py:24-31,50,195-216`）：④ ⑤ 的测试都抛 TypeError，把 `except Exception` 改成 `except TypeError`，两处都存活（对照：改成 `except KeyError` 有 2 个测试失败）。`Module.run` 让模块时钟等于记录的 `ts`，`stage_error` 的 `"ts": ts` 改成 `"ts": now` 也存活。来路测试只有一个人出错，改成只记最后一个人也存活。修法：④ 或 ⑤ 换一种异常（或两种都测）；时钟设成 `ts + 0.4`，断言 `ts` 是记录的、`failing_s` 按模块时钟算；来路测试让两个人出错。
6. **离线脚本和文档没跟上新的行和新状态**（建议；confirmed；`scripts/check_issues.py:123`、`scripts/observe_logs.py:60`、`决策树/通用-数据采集与加工流程.md:165`、`common/README.md:163`）：两个脚本只把 `round_error` / `rule_errors` / `exit` 当错误列出。以前 ④ ⑤ 抛异常会作为 `round_error` 出现在 check_issues 的 [F] 节和 observe_logs 的 common 部分，现在是 `stage_error`，两处都不列。流程文档的赶路状态清单没有 `error`。README ⑤ 那一行写了丢掉的撤退没有 end / assess 行，④ 那一行没写丢掉的不还手同样没有 release / end 行。修法：两个脚本的过滤条件加上 `stage_error`，流程文档补上 `error`，README ④ 补一句。
7. **关键事件栏里"恢复"行标成「错误」**（建议；confirmed；`heal-guard-app/renderer/renderer.js:175,592,151`）：`stage_ok` 的 `key` 是 `error`，关键事件栏显示的标签取 `KEY_LABEL[f.key]`，所以这一行显示为「错误 赶路不还手恢复正常……」，还计入「错误」这一类的计数。采集模块自己的"恢复读取"行 `key` 是 null，不进关键事件。修法：二选一，`stage_ok` 改成 `key: null`（和采集一致，完整日志里照样有「恢复」），或者保留为关键事件，接受这个标签；check.js 只断言了 `f.label`，可以把关键事件栏的显示也测上。

</details>

<details>
<summary>Details</summary>

### 关掉时的值和它的读者

我查过的读者：守护的 `travel_hold` / `retreat_on`（`decide/trees/shared.py:571-572,617-619`，`t_stop_attack`、`r_stop_attack`、`r_walk` 都只在这两组里跑），骑士的救人条件（`decide/trees/paladin.py:569`），法师的走位收尾（`decide/trees/mage.py:373`），`/api/party`（`collector/runner.py:471-486`，`routes` 为空，`pause_moves` 为 false），长途移动（`longmove/live.py:289`、`engine.py:1132-1153`）。它们只看 `hold` / `on` 或 `state`，没有谁把 off 值里的 None 当数字用。

长途移动对 `error` 的处理和 `idle` 相同：有人被打就按战斗暂停，不等 `hold_grace_s`；主力自己没被打时，`engine.py:1064-1065` 还会让主力停下。和以前不同的是，本来不还手、长途移动继续走的那一轮，出错以后主力被叫停；下一轮新的 `Travel` 也判成 `fight`，两边一致，方向是开打。

① ② 和拼输出出错照旧跳过这一轮，是作者的决定。按 `decide/gate.py:46-68`，跳过一轮是 `stale`，记忆保留；文件里没有基础指标才是 `unreadable`，6 秒后清空，README 的理由成立。新加的路径（`off()`、`failure()` 里的 `where()`、`pipeline.py:158-165` 用空 `MapTrails` 补的输出）只产生能 JSON 序列化的普通值，`snapshot.write` 不带 `default` 也写得出去，新行也不会让 `runner.step` 的日志抛异常。③ 的 try 在每个人的循环里面，一个人出错不影响别人；第一轮就出错、还没有队列的人，自己和别人看到的都是空列表。

### 重置还是恢复：④ 对，⑤ 在 `done` 时不对

守护对这两步的记忆都按 `since` 记：`t_stop_attack` 的 `travel_stopped`、`r_stop_attack` 的 `retreat_stopped`、`r_walk` 的 `retreat_walk`（`shared.py:580-590,626-648`）。出错那一轮守护进普通的战斗树，可能下了攻击命令。如果下一轮恢复成出错前的状态，`since` 没变，两个 stop_attack 都认为这次已经停过，新的攻击命令不会被停掉；撤退时服务器会把近战拖回怪身边。重置以后，④ 在打的时候新 `Travel` 第一轮就看到战斗迹象，从 `idle` 直接到 `fight`（`travel.py:175`），这一场打完之前不会再不还手；没在打时要再有两条读数才回到 `travelling`，README 对 ④ 的描述准确。⑤ 正在撤时重置，重新开始会带新的 `since`，攻击命令再停一次，`r_walk` 从新来路的第一个点起算。这一步每轮都出错时，每轮都是关掉的值，一直不撤，也没有问题。

⑤ 的 `done` 不一样。它表示这一波已经撤过、撤不下去了（走不动、来路用完、没有主力），规则是"结束后照常打，这一波打完之前不会再撤第二次"（`README.md:106`，`retreat.py:48`）。重置把这个状态也丢了：新 `Retreat` 是 `idle`，正在打队伍的怪立刻算分（"跑过来的"要等轨迹，"在打的"不用），到线就在 `retreat.py:252` 重新开始。

探针（`%TEMP%\cse\head\probe_retreat.py`，经 `Pipeline.process`）：test_retreat 的 `test_stuck` 情形，6 只怪贴着坦克打、主力不动，撤退以 `stuck` 结束，状态 `done`。

```
不出错：      done(since 1013) × 10 轮
出错一轮：    error → retreat(since 1022，五人都有来路) × 6 轮 → done
日志：        start, tick, end/stuck, start, tick, end/stuck
```

这 6 秒五个守护都在 R_retreat 里：不攻击，治疗只放瞬发，坦克走不动，其他人沿自己的来路走开。"来路用完"和"没有主力"两种结束，重新开始多半会被"没有来路"/"没有主力"挡住，实际受影响的主要是"走不动"。修法见第 1 条；我在副本里试过（重置后 `if was == "done": state, sign_t = "done", ts`），探针一直是 `done`，115 个测试照样全过。

### 隔轮出错时撤退每轮开关

同一个探针，6 只怪在打队伍，⑤ 每隔一轮抛一次异常：

```
error, retreat(1015), error, retreat(1017), error, retreat(1019), error, retreat(1021), error, retreat(1023)
```

每次重新开始都是新的 `since`，守护在 off 的那一轮按普通战斗树出手，在 on 的那一轮再停一次攻击、按新来路重新算第几个点。依赖数据的 bug 往往每轮都触发，隔轮触发要靠某个字段时有时无，所以这条是低。作者在 README 和提交说明里写明了危险还在时可以重新开始，我不把它算成必须改；可选的收紧办法是让出错时正在撤的这一波也按 `done` 处理，和 ④ 出错后"这一场打完之前不再不还手"一个规则，代价是一次偶发的错误会让这一波不再撤。

### `stage_error` / `stage_ok` 的记账

`report()`（`pipeline.py:169-190`）按模块的 `now` 节流，`ts` / `seq` 取采集记录的。我让 ⑤ 连续出错 125 轮：第 1、61、121 轮各记一行（0、60、120 秒），恢复那一轮记 `stage_ok`，`count` 125。连续失败中间夹一轮 ① 出错时，那一轮 ⑤ 没跑，不计数也不算恢复，之后 `stage_ok` 的 `count` 是 2。重复行的 `state` 总是 `idle`（每轮出错后都是新对象），README 写了，控制台在 `count > 1` 时不显示它。

`report()` 放在最后，是为了让没出文件的一轮不计数（docstring 写了），但 ④ ⑤ 的重置在它之前就做了。拼输出和 ④ 同一轮出错时（`probe_log.py` 第 1 项），日志里只有拼输出的那条 `round_error`，那次不还手为什么丢了看不出来（第 3 条）。两处同时出错很少见，所以只是建议。来路那一行把出错的人都放进 `members`，`error` 和 `at` 却只取第一个人的（第 4 条）。

### 控制台、check.js 和其他读日志的地方

`formatCommon` 在 `retreat` / `travel` 之前先认 `stage_error` / `stage_ok`，行里没有 `started`，也没有同时带 `main` 和 `was`，不会被前面的分支截走；文字和 README 第 175 行一致。我在临时副本里去掉 `stageText` 那一行，check.js 的 5 个新用例全部失败。

关键事件栏显示的标签取 `KEY_LABEL[f.key]`（`renderer.js:592`），所以 `stage_ok` 在那里显示为「错误」，还计入「错误」这一类的计数；采集模块自己的"恢复读取"不进关键事件（`renderer.js:151`，第 7 条）。离线脚本 `scripts/check_issues.py` 的 [F] 节和 `scripts/observe_logs.py` 的 common 部分只认 `round_error`：以前 ④ ⑤ 抛异常会在那里列出来，现在变成 `stage_error`，就列不出来了（第 6 条）。

### 放开行写清是谁、在哪张地图（Supervisor 第二点）

`travel.py` 的 `elsewhere` 原因没改：`<名字> fights on map <id>`，地图读不到时是 `map unknown`，几个人用", "连起来。`test_a_member_fighting_on_another_map_releases_the_hold` 现在对三种情形（地图 33、地图读不到、地图 33 但 combat 还是 false）都断言日志行的 `why`，不只断言输出；控制台 `travelWhy` 在 a3e1ea6 已经翻成「有人在别的地图上打仗：Owenheal（地图 33）」。

### 测试和变异复核

6 个新测试在 a3e1ea6 上：5 个失败（4 个 "unexpectedly None"，1 个日志里没有 `stage_error`），只有 ① ② 出错跳过这一轮的那个通过。测试经 `runner.Common.run` 走完整一轮，旁边有一个喂同样记录、不出错的孪生模块，"其余照常"用"除这一项外和孪生的文件相同"来断言，比逐个字段检查更能抓到回归；`half()` 先改一半状态再抛异常，钉住了"重置"和"记出错前的状态"。

我另做了 5 个变异（临时副本，`PYTHONDONTWRITEBYTECODE=1`，跑完还原），全部存活：④ 只接 TypeError、⑤ 只接 TypeError、`stage_error` 的 `ts` 改成模块时钟、来路只记最后一个出错的人（第 5 条），以及 `travel.off` 的 `main` 改成 None（没有读者用它，不列为问题）。对照的 `except KeyError` 有 2 个失败，`REPEAT_S` 改成 30 有 1 个失败，说明变异确实生效。

`git diff --shortstat` 加不加 `--ignore-cr-at-eol` 都是 9 个文件、+452 / -31；九个文件都是 `i/lf w/lf`，`decide/README.md`（CRLF）这次没动；`git diff --check` 没有输出。

</details>

<details>
<summary>文件清单</summary>

- `common/pipeline.py`：③ 按人 try，④ ⑤ 各自 try，出错用 `off()` 并换新对象；`failure()`、`STAGES`、`REPEAT_S`、`report()`（`stage_error` / `stage_ok` 和节流）；拼输出时补上没有队列的人；模块说明写了整套规则。
- `common/travel.py`：新增 `off(main, cfg, error)`。
- `common/retreat.py`：新增 `off(error)`。
- `common/runner.py`：先记 `stage_lines`，再记其他行；说明更新。
- `common/tests/test_stage_errors.py`（新）：④ ⑤ ③ 出错各自的测试（孪生模块对照）、节流和恢复、没有队列的人、① ② 出错仍跳过这一轮。
- `common/tests/test_travel.py`：放开行的日志也断言 `why`（Supervisor 第二点）。
- `common/README.md`：新增"某一步出错"一节，④ 的状态加 `error`，输出说明加关掉时的值，文件清单。
- `heal-guard-app/renderer/renderer.js`：`stageText`，`formatCommon` 先认两种新行，「错误」的提示加上这一类。
- `heal-guard-app/test/check.js`：5 个用例（④ 第一行、一分钟后带计数、⑤、③ 带名字、恢复）。

完整改动：`git diff a3e1ea6..HEAD`。

</details>

结论：APPROVED（有建议）
