# common 某一步出错只关掉那一步，五个守护的文件照常写（复审）

审查对象：工作树 `wow-common-err`，分支 `common-stage-errors`。主要看修正轮 2671e9d（`git diff 6321137..HEAD`）是否解决了首轮审查 `reviews/review-common-stage-errors-20261208.md`（APPROVED（有建议），7 条）的问题，再整体复核 `git diff a3e1ea6..HEAD`，看修正有没有弄坏别的地方。需求不变：Supervisor msg_9e5b77e04755"某一步出错只关掉那一步……不要因为一处出错让五个守护整轮停摆"，以及 a3e1ea6 保留下来的"别的地图上有活着的人在打就解除不还手，日志里写清是谁、在哪张地图"。

修正轮按首轮建议改了 6 条，第 2 条只写进 README。第 1 条：撤退已经结束（`done`）时出错，新的 `Retreat` 直接设成 `done`，这一波打完之前不再撤。第 3 条：stage 行在拼输出之前算好，拼输出出错时由 `runner.step` 先记下再抛出。第 4 条：来路出错的 `members` 改成 `{人: 错误}`。第 5 条：补了测试。第 6 条：两个离线脚本和两份文档跟上。第 7 条：`stage_ok` 不再进关键事件栏。我在 `%TEMP%` 的副本里跑了探针和 34 个 Python 变异、5 个控制台变异，四组测试和 check.js（真实日志）都通过。

Watch for：
1. 第 1 条的修法把"最后一次看到危险"的时间（`sign_t`）设成出错那一轮的时间。撤完以后、危险刚过去的平静期里出错，这一波会被延长；延长期间来的新一群怪算进旧的一波，一直 `done`，不撤（confirmed，探针复现）。
2. 同一处修法让这一波的 `assess` 行只剩出错以后的几轮：`retreated` 是 true，`peak` 却可能只有门槛的三分之一（confirmed，探针复现）。
3. 有几处文字没跟上新行为：控制台对"撤完以后出错"仍写"下一轮从头判断"，README 对第 2 条的说法在怪还没打到队伍时不成立（confirmed）。

**结论**：APPROVED（有建议）

## High-level view

首轮的 3–7 条都已修好。第 1 条修好了首轮复现的情形：在"走不动"的场景里、怪还在打时出错一轮，现在一直是 `done`，整波只有一次 `start`。第 2 条按作者的理由没改，只写进了 README。修正轮没有引入会让五个文件一起不写的新路径。

第 1 条的修法里，重置后的 `Retreat` 设成 `done`，`sign_t`、`ep_start` 都取出错这一轮的 `ts`，`peak` 为空，"这一波"从出错那一轮重新计时。这带出两个小问题：本该结束的一波会再延长最多 3 秒（连续出错时一直往后延），这期间来的新一群怪不撤（第 1 条）；`assess` 行的 `peak`、`ratio`、`episode_s` 只算出错以后的部分（第 2 条）。改成从旧对象沿用 `sign_t`、`ep_start`、`peak`，我在副本里验证过，两个问题都消失，结果和不出错时一样，common 117 个测试照样全过。

拼输出出错的那一轮现在也计入这一步的连续出错轮数，`stage_ok` 也可能记在没写文件的一轮。这一轮里这一步确实跑了、出错（或恢复）了、状态也重置了，所以这样计数是对的。

还有几处文字没跟上：控制台把"撤完以后出错"写成"下一轮从头判断"（第 3 条）；README 说隔轮出错时撤退"一轮开、一轮关"，这只在怪已经打到队伍时成立，怪还在跑过来时撤退一直开不起来（第 4 条）；几个人来路出错时，关键事件栏按人筛选只认第一个人（第 5 条）；流程文档的大撤退状态图没有 `error`（第 6 条）。

<details>
<summary>Issues (6)</summary>

1. **撤完以后的平静期里出错，下一波怪不撤**（低；confirmed，探针复现；`common/pipeline.py:147-151`、`common/retreat.py:231-250`）：重置时 `sign_t = ts` 把"最后一次看到危险"挪到出错这一轮，即使这一轮其实已经平静；这一波要再过 3 秒没有危险才结束，连续出错时每轮再往后推。这期间出现的新一群怪算在同一波里，状态一直是 `done`。探针：撤完（走不动）后清掉怪，平静的第 2 或第 3 轮出错一次，接着 6 只怪跑过来。不出错的孪生在新一群的第 2 轮开始撤，HEAD 一直 `done`、没有新的 `start`；平静 3 轮加新一群第 1 轮连续出错，结果也一样。修法：从旧对象沿用 `sign_t`、`ep_start`、`peak`，即 `old, self.retreat = self.retreat, retreat.Retreat()`，`r.sign_t, r.ep_start, r.peak = old.sign_t, old.ep_start, old.peak`。副本里这几个探针都和孪生一致，common 117 个测试全过。再补一个测试：平静期出错一次，新来的一群照常撤。现在的测试不管 `sign_t` 设成什么都会通过，把它改成 None 的变异存活。
2. **从 `done` 重置后，这一波的 `assess` 行只算出错以后的部分**（低；confirmed，探针复现；`common/pipeline.py:151`、`common/retreat.py:236-250`）：`peak` 清空，`ep_start` 取出错这一轮，`retreated` 是 true。探针：撤完后出错一次，之后 6 只怪剩 2 只，然后平静。孪生的 `assess` 是 peak 6.0、ratio 1.0、episode_s 15；HEAD 是 peak 2.0、ratio 0.33、episode_s 7。`assess` 行是用来对照门槛的（README ⑤），这一行会让人以为"威胁只有门槛的三分之一就撤了"。修法同第 1 条，副本里 `assess` 行和孪生完全相同。测试里加上 `peak`、`episode_s` 的断言。
3. **控制台对"撤完以后出错"仍写"下一轮从头判断"**（建议；confirmed，读代码；`heal-guard-app/renderer/renderer.js:184-185`、`common/README.md:172`）：⑤ 出错时如果是 `done`，下一轮仍是 `done`，这一波打完之前不撤。控制台却显示「大撤退出错：本轮不撤退，其余照常写给五个守护；下一轮从头判断（出错时这一波撤完了）」。README 172 行说后面几行的 `state` 是"重新开始的 `idle`"，可从 `done` 开始连续出错时，后面几行也是 `done`。修法：`state` 为 `done` 时把"下一轮从头判断"换成"这一波打完之前不再撤"，check.js 加一个用例；README 那句补上 `done` 的情况。
4. **README 对第 2 条的说法，只在怪已经打到队伍时成立**（建议；confirmed，探针复现；`common/README.md:164`）：README 写"隔一轮出错一次时，撤退会一轮开、一轮关"。怪已经在打队伍时确实如此，探针 8 轮里新开了 4 次撤退，每次 `since` 都不同。怪还在跑过来、没打到人时，每次重置都清掉怪的轨迹，下一轮算不出接近速度，这些怪不算"跑过来"，撤退开不起来，再下一轮又出错又清。探针 8 轮都是 error / idle 交替，没有新开撤退。修法：README 那句把两种情况都写上。
5. **几个人来路出错时，关键事件栏按人筛选只认第一个人**（建议；confirmed，读代码；`heal-guard-app/renderer/renderer.js:189,548`）：首轮第 4 条的修法里有一句"控制台的 who 跟着改"。现在正文逐个列出每个人的错误，`who` 仍是第一个人。在关键事件栏选第二个人（例如 Owenfrost）时，这一行不显示。修法任选一种：每个出错的人各记一行；让筛选也匹配这一行列出的其他人（例如加一个 `whos` 数组）；或者不改，在 README 写明按第一个人归类。
6. **流程文档的大撤退状态图没有 `error`**（建议；confirmed；`决策树/通用-数据采集与加工流程.md:190-196`）：赶路的状态说明已经补上 `error`（165 行）。大撤退的状态图还是 idle / retreat / done 三个，也没写撤完以后出错仍是 `done`。修法：图下补一句，指向 `common/README.md`"某一步出错"。

</details>

<details>
<summary>Details</summary>

### 首轮第 1 条：撤完以后出错不再撤第二次（已修，修法带出第 1、2 条）

修法在 `pipeline.py:147-151`：⑤ 抛异常、出错前是 `done` 时，新 `Retreat` 一次设好 `state = "done"`、`sign_t = ep_start = ts`、`retreated = True`，其余字段是初始值，没有做了一半的状态。新对象的 `since`、`why` 是 None，`done` 时输出里这两项变成 null；读者只在 `on` 为 true 时用它们（`decide/trees/shared.py:628-646`、`longmove/live.py:290-291`），没有影响。

我用 test_retreat 的"走不动"场景（6 只怪贴着坦克打，主力不动），经 `Pipeline.process` 跑了几种路径（`%TEMP%\cse2\head\probe_done.py`、`%TEMP%\cse2\probe_streak.py`）：

```
撤完后出错一次，怪还在（首轮的复现，新测试）  error → done ×8，整波一次 start          已修
撤完后连续出错 3 轮，怪还在                    error ×3 → done → 平静后 idle，一次 start  已修
撤退中（还不是 done）出错                       新开一次撤退：start tick start tick end  第 2 条写明的行为
撤完后出错一次，之后剩 2 只怪，再平静
    孪生 assess：peak 6.0  ratio 1.0   episode_s 15
    HEAD assess：peak 2.0  ratio 0.33  episode_s 7     （retreated 都是 true）          第 2 条
撤完后清掉怪，平静第 2（或第 3）轮出错一次，然后 6 只怪跑过来
    孪生：done done idle idle retreat retreat ...      日志 start tick end assess start
    HEAD：done error done done done done ...           日志 start tick end                第 1 条
平静 3 轮加新一群第 1 轮连续出错
    HEAD：error ×4 → done（一直）
    沿用旧值的副本：error ×4 → idle → retreat                                              第 1 条
```

原因在 `retreat.py:231-250`。一波结束的条件是"有一轮没有危险，而且离 `sign_t` 已经 3 秒"。重置把 `sign_t` 设成出错这一轮，即使这一轮已经平静；连续出错时每轮都再设一次。平静期就这样被拉长，这期间新来的怪在 231 行更新 `sign_t`，算在旧的一波里，状态一直是 `done`。`peak` 清空、`ep_start` 取出错这一轮，所以最后的 `assess` 行只剩出错以后的部分。

改成从旧对象沿用 `sign_t`、`ep_start`、`peak`（副本 `%TEMP%\cse2\patch`）以后，上面每一行都和孪生一致，common 117 个测试全过。连续出错的那一行也能恢复正常：恢复后的第一轮，怪的轨迹刚被清掉，新一群还算不出"跑过来"，这一轮看到的是平静，旧的一波在这一轮结束。如果恢复的第一轮新一群已经打到队伍，仍会并进旧的一波；这时中间的平静谁都没看到，只能接受。这三个值在 `step` 里都是整体赋值（`sign_t = ts`、`peak = {...}`），`ep_start` 在 `done` 时不会是 None（`done` 只能在一波进行中达到），沿用不会带进做了一半的值。

测试 `test_a_retreat_that_had_ended_stays_ended_for_the_episode`（`test_stage_errors.py:232`）在 6321137 上失败，在 HEAD 上通过。我补的变异里，`ep_start` 改成 None、`retreated` 改成 False 都被杀，`sign_t` 改成 None 存活：测试在重置后每一轮都有怪在打，`sign_t` 设成什么都不影响结果。

### 首轮第 2 条：隔轮出错时撤退反复开关（没改，README 写了，说法不全）

README 164 行写"隔一轮出错一次时，撤退会一轮开、一轮关，每次重新开始都是新的 `since`"，不收紧的理由是"撤退中一次出错就让这一波不再撤，代价更大"。我接受作者的取舍。探针（`%TEMP%\cse2\head\probe_alt.py`）显示这个说法只在一种情况下准确：

```
6 只怪在打队伍：  error, retreat(1015), error, retreat(1017), error, retreat(1019), error, retreat(1021)
6 只怪还在跑来：  error, idle, error, idle, error, idle, error, idle      （之后没有新的 start）
```

"跑过来"要靠怪的轨迹算接近速度（`retreat.py` `threats()`，至少要有一个 0.5 秒前的点）。重置清掉轨迹以后，下一轮正常也只有一个点，算不出速度，撤退开不起来，再下一轮又出错又清。这种情况下撤退一直不开，守护照常打，也就是关掉这一步时的安全值，但 README 只写了前一种情况（第 4 条）。

### 首轮第 3 条：拼输出也出错时的 stage 行（已修）

`process` 第一句清空 `self.stage_lines`（`pipeline.py:94`），⑤ 之后马上由 `report()` 算好（154 行），正常返回的也是同一个列表（178 行）。`runner.step` 只在 `process` 抛异常时记 `self.pipe.stage_lines`，然后抛出（`runner.py:103-106`）。同一轮只走正常路径或异常路径中的一条，所以不会重复记；① ② 出错时 `report()` 没跑，列表是刚清空的，不会带上一轮的旧行。探针（`%TEMP%\cse2\head\probe_log.py`，经 `runner.Common.run`）：

```
赶路和拼输出连续 70 轮都出错，再恢复：            stage_error count 1（0 秒）、count 61（60 秒）、stage_ok count 70（70 秒）
赶路出错 3 轮（有文件），恢复的那一轮拼输出出错：  stage_error、stage_ok（count 3）、round_error，顺序如此
赶路出错，一轮 ① 出错，再赶路出错，再正常：        stage_error、round_error、stage_ok（count 2）；① 那一轮不计数也不算恢复
```

拼输出失败的那一轮现在计入连续出错的轮数（6321137 不计），`stage_ok` 也可能记在没写文件的一轮。这一轮里这一步跑了、出错（或恢复）了，状态也跟着重置了，记账和实际发生的事一致，我认为是对的；README 172 行"这些行照样先记下"也对得上。我补的"异常路径记两遍"变异被 `test_a_round_that_breaks_off_later_still_logs_the_stage` 杀掉；这个测试在 6321137 上失败（`[] != [('travel', 'hold')]`）。

### 首轮第 4 条：几个人来路出错（已修，控制台筛选没跟上）

`pipeline.py:129` 把每个人的错误放进 `members[name]`，`error` 和 `at` 是第一个人的；控制台在两个人以上时逐个列出。6321137 没上线过，`wow-formal-control\logs` 下所有 common 日志（含 archive）里都没有 `stage_error` 行，不用兼容数组形式的 `members`。剩下的问题是 `who` 只取第一个人（`renderer.js:189`），关键事件栏按人筛选（548 行）时第二个人看不到这一行（第 5 条）。

### 首轮第 5 条：测试（已修）

把 HEAD 的 `test_stage_errors.py` 放到 6321137 的副本里跑，3 个失败：撤完以后出错（`(True, 'retreat') != (False, 'done')`）、两个人来路出错（日志是数组）、拼输出也出错（没有 stage 行）。作者的 29 个变异我在副本里重跑（`%TEMP%\cse2\mut_followup.py`，`PYTHONDONTWRITEBYTECODE=1`，跑前清掉 `__pycache__`），29 个都被杀，包括首轮存活的 4 个：④ / ⑤ 只接 TypeError、`ts` 用模块时钟、来路只记最后一个人。我另加 5 个，4 个被杀，`sign_t` 改成 None 存活（见第 1 条）。

### 首轮第 6 条：离线脚本和文档（已修，大撤退状态图漏了）

在副本里放一个假的 `logs/common.jsonl`（一条两人的来路 `stage_error`、一条 `stage_ok`、一条 `round_error`）：`check_issues.py` 的 [F] 节列出 `stage_error` 和 `round_error`；`observe_logs.py` 的 common 部分三条都列。README ④ 补了"丢掉的那次不还手没有 `release` / `end` 行"，流程文档赶路的状态说明补了 `error`。同一份流程文档的大撤退状态图（190-196 行）没有 `error`（第 6 条）。

### 首轮第 7 条：`stage_ok` 不进关键事件（已修）

`stage_ok` 的 `key` 改成 null（`renderer.js:176`）：关键事件栏只收、只数 `f.key` 非空的行（768、747 行），恢复行只在完整日志里，和采集模块的"恢复读取"一样。控制台变异（`%TEMP%\cse2\mut_js.py`，在副本里改 `renderer.js` 后跑 check.js）：`key` 改回 `'error'`、几个人时只写一个错误、`members` 当数组读、`who` 取最后一个人、去掉 stage 格式化，5 个都有 check.js 用例失败。

### 整体复核 a3e1ea6..HEAD

修正轮新加的代码没有会让五个文件一起不写的路径：重置成 `done` 只是给新对象设字段；来路的 `failure(e)` 多调用一次，仍在 except 里，`where()` 只读 traceback；`report()` 只是挪到 ⑤ 之后；`runner.step` 的 except 分支只调用接住 `OSError` 的 `log()`（`json.dumps` 带 `default=str`），然后抛出原来的异常。Supervisor 第二点（放开行的 `why` 写清是谁、在哪张地图）没动，"放开行没有 why"的变异仍被三个 test_travel 用例杀掉。

common 117、decide 581、collector 146、longmove 265 个测试全过（HEAD 副本，`PYTHONDONTWRITEBYTECODE=1`）。check.js 在工作树里用真实日志跑：110592 项通过、0 失败（47012 行真实日志，0 行没有格式）。`git diff a3e1ea6..HEAD --shortstat` 加不加 `--ignore-cr-at-eol` 都是 13 个文件、+664 / -36；修正轮都是 10 个文件、+293 / -86。13 个文件都是 `i/lf w/lf`，`git diff --check` 没有输出。工作树 `git status` 干净，探针和变异都在 `%TEMP%\cse2` 的副本里跑。

</details>

<details>
<summary>文件清单</summary>

修正轮（`git diff 6321137..HEAD`）：

- `common/pipeline.py`：⑤ 从 `done` 重置时新对象仍是 `done`；`stage_lines` 放在 pipeline 上，第一句清空，⑤ 之后由 `report()` 算好；来路 `members` 改成 `{人: 错误}`；说明更新。
- `common/runner.py`：`process` 抛异常时先记 `self.pipe.stage_lines` 再抛出。
- `common/tests/test_stage_errors.py`：模块时钟比记录晚 0.5 秒；④ ⑤ 测两种异常；两个人来路出错、各自的错误；拼输出也出错；撤完以后出错。
- `common/README.md`：④ ⑤ 两行补上丢掉的行、`done` 规则和第 2 条；日志说明补上按模块时钟、`members` 的格式、拼文件出错时照样记、`stage_ok` 不进关键事件、两个脚本。
- `heal-guard-app/renderer/renderer.js`：`stage_ok` 的 `key` 为 null；`members` 按对象读，几个人时逐个列出错误；「错误」的提示文字。
- `heal-guard-app/test/check.js`：来路用例改成对象，加两人用例；`stage_ok` 断言 `key` 为 null。
- `scripts/check_issues.py`、`scripts/observe_logs.py`：列出 `stage_error`（后者也列 `stage_ok`）。
- `决策树/通用-数据采集与加工流程.md`：赶路状态补上 `error`。
- `reviews/review-common-stage-errors-20261208.md`（新）：首轮审查。

完整改动：`git diff a3e1ea6..HEAD`（13 个文件，另有 `common/travel.py`、`common/retreat.py`、`common/tests/test_travel.py` 在 6321137 里改过，修正轮没动）。

</details>

结论：APPROVED（有建议）
