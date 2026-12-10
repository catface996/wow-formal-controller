# 小批次 1 文字轮复审：来回跳提示加「刚进出副本可忽略」，5 秒理由改正（92b3cd2..523539f）

审查范围：`git diff 92b3cd2..523539f`，worktree `C:\Users\Administrator\Desktop\wow-small1`，分支 small-1，一个提交，6 个文件。行号都按 523539f。

这一轮处理 review-small1-followup-20261210 第 1 条：提示文字改成「位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）」（Supervisor msg_41b8035e4b9a 选 b），三处文档里"过传送门要读图"的错误理由改成了实际情况。代码只改了两个字符串：`common/flips.py:32` 的 `TEXT`，和 `renderer.js:291` 在日志行缺 text 时用的默认文字。新文字在定义和断言它的 13 处逐字相同。旧日志行照旧显示旧文字。除了 text，行为没有变化。新测试固定住了"第 10 秒进门、第 13 秒出来要报，并带这半句"。common 179 个测试、check.js（线上日志副本）、`mutations_small1.py`（基线通过，46 个变异全部被杀）都通过。

**Watch for:** 没有要改的。控制台上两段全角括号连在一起：「…建议炉石（刚进出副本可忽略）（1 秒内地图换了 2 次：90 ↔ 0；…）」（confirmed，`check.js:1208` 断言的就是这一串）。没有歧义，文字是 Supervisor 选定的，不建议改。

**Verdict**: APPROVED

## High-level view

文字：写进日志的只有 `flips.TEXT`（`flips.py:70`），渲染器的默认值只在日志行缺 text 时才用。两处定义和测试、check.js、README、决策树文档里的断言和说明是同一串字，括号都是全角。check.js 保留了带旧文字的那条检查（`check.js:1202-1204`），旧日志行原样显示，不会被换成新文字。

理由：三处文档现在写的是上一轮查到的事实：过传送门没有读图，采集器只在登录时记过 2–4 秒的 loading；真的出副本再进去一般要走回门口，停得超过 5 秒；进门马上退出来的仍会报。

行为和测试：新旧 `MapFlips` 在随机输入上除 text 外逐行相同。把 `flips.py` 换回旧版本，新测试会失败。

<details>
<summary>Issues (0)</summary>

没有需要改的问题。

</details>

<details>
<summary>Details</summary>

### 文字逐处核对

探针 `%TEMP%\2\s1tx\probe_text.py` 在六个文件里找所有以「位置在两地来回跳，像传送没走完，建议炉石」开头的字符串，和 `flips.TEXT` 逐字比较。下面 13 处全部等于新 `TEXT`（旧文字加「（刚进出副本可忽略）」，U+FF08 / U+FF09）：`flips.py:6, 32`，`test_flips.py:2, 37, 62, 125`，`renderer.js:291`，`check.js:1206, 1208, 1210`，`common/README.md:74, 78`，`决策树/通用-数据采集与加工流程.md:151`。只有 `check.js:1202`（旧文字）和 `check.js:1204`（旧文字接渲染器后缀）不同，这是有意保留的旧行检查。整棵树里（不算 reviews/）`git grep` 没有找到别的地方定义或比较这串字，`main.js` 里也没有。

线上日志里一行 `map_flip` 都没有（这个功能还没上线），所以"旧行照旧显示"只靠 `check.js:1202-1204` 这一条合成行来测。渲染器用的是 `r.text || 默认值`，所以测这一条就够了。

### 行为没变

在 diff 里，`flips.py` 只改了 `TEXT` 和 docstring，`renderer.js` 只改了一个默认字符串，其余是测试和文档。探针把 92b3cd2 和 523539f 的 `flips.py` 都加载进来，跑了 3,000 组随机输入，共 130,445 轮。每组五个人，地图从 0、1、90 和读不到里随机取，间隔从 0.3 秒到 61 秒，包括 4.9、5.0、5.1 秒。两边各出 23,786 行，去掉 text 后逐行相同，每行的 text 都是各自版本的 `TEXT`。

### 新测试

`test_a_quick_step_into_an_instance_and_out_alerts_with_the_hint`（`test_flips.py:56-62`）的输入是：在地图 1，第 10 秒进 90，第 13 秒回 1。测试断言第 13 秒出一行，`maps` 是 [1, 90]，text 以「（刚进出副本可忽略）」结尾。把副本里的 `flips.py` 换成 92b3cd2 的版本，`test_flips` 有 3 个测试失败：这个新测试、`test_limits` 和 `test_there_and_back_is_one_line`。所以这个测试除了文字，也固定住了 Supervisor 接受的行为：快进快出要报。

### 测试和数字

副本 `%TEMP%\2\s1tx\old`（`git archive 92b3cd2`）和 `new`（`git archive 523539f`）里，各放了一份线上 `logs/*.jsonl` 的副本（00:00 轮换后的 9 个文件）。命令都带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`。tar 解出来的中文目录名是乱码，所以决策树文档改从 worktree 读。worktree 是干净的，内容和 523539f 相同。审查完 old、new 两个副本已删，只留下探针脚本；要重跑，先按上面的方法重建这两个副本。

common（`python -m unittest discover -s common/tests -t .`）：旧版本 178 个测试，新版本 179 个，全部通过。check.js：旧版本 4,803 项通过，新版本 4,805 项（多了 2 个 `check`），都是 0 项失败；真实日志 1,838 行，0 行缺格式。`decide/tests/mutations_small1.py` 在 wow-small1 里运行：基线 5 组测试模块通过，46 个变异全部被杀，退出码 0。harness 自己的副本里 0 个 `__pycache__`，跑完已经删掉。这个脚本这一轮没改，它的 f2、i3 变异匹配的都是 `flips.py` 里没改过的代码行。

</details>

<details>
<summary>File map</summary>

- `common/flips.py`：`TEXT` 加上「（刚进出副本可忽略）」；docstring 里的 5 秒理由改正，并写明进门马上退出来仍会报。
- `heal-guard-app/renderer/renderer.js`：`map_flip` 行缺 text 时的默认文字换成新文字（291）。
- `heal-guard-app/test/check.js`：新文字的检查和缺 text 的检查（1205-1210），旧文字的检查保留（1202-1204）。
- `common/tests/test_flips.py`：说明和两处断言换成新文字，新增快进快出的测试（56-62）。
- `common/README.md`、`决策树/通用-数据采集与加工流程.md`：文字和 5 秒理由。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small1 diff 92b3cd2..523539f`。

</details>

VERDICT: APPROVED
