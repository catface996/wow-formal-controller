# 小批次 2 批准后第四次复审：被拒过以后，对同一主力的重发保留第一次发送的时间（fd6a4a1..c5f22bd）

审查范围：`git diff fd6a4a1 c5f22bd`，worktree `C:\Users\Administrator\Desktop\wow-small2`，分支 small-2，一个提交 c5f22bd。它实现 review-small2-postapproval3-20261210 的 F3（Supervisor msg_745ff8f29122）。行号都按 c5f22bd。

c5f22bd 改了 `learn_common`（`shared.py:1339-1344`）：被拒的记录还在、follow 被受理、而且它替换的是对同一目标的 follow 时，新 follow 记下 `window` = 旧的 `window`，没有就取旧的 `sent`。`follow_stalled`（1850 行）和 `_stall_goes_on`（1885 行）的窗口条件改用 `f.get("window", f["sent"])`。diff 里除此之外只有测试、变异和三份文档，行尾都没变，Supervisor 的规则也都没动。新测试在 fd6a4a1 上失败、在 c5f22bd 上通过；decide 1313 个、longmove 526 个测试通过，变异 117 / 117 杀掉。

**Watch for:** `_stall_goes_on` 那一半没有测试（低，confirmed）。把 1885 行改回 `f["sent"]`，decide 和 longmove 全部通过，但在闭环里，主力站在 10 码外、角色在跟随下走完上一段 move_to 的余程时，走过去会晚一轮，回到 fd6a4a1 的时间。问题 2 的答案是：只有重发让一个悄悄断掉的跟随恢复、而它到第 2 轮才带动人时，F3 才会走得太早（信息，confirmed）。这是上次评审写明的 F3 代价。

**Verdict**: APPROVED

## High-level view

diff 只做了 F3。被拒过以后直接走过去（msg_7336a6783da6，`refused_before` / `refollow` 没改）、C2_danger 走向主力的 20 秒上限，主力不例外（msg_d6664e7c59d6，`healer.py` 不在 diff 里）、B 要求主力 1 秒前就走了 2 码、被拒从站住 2 秒的地方算（`follow_moved_again` 没改）、5 码内不发，这几条都没变。ad58008 的反应余量也还在：`RefusedBefore` 的测试 a 没改，照样通过。

问题 2：kept window 最早在重发后一轮判断，主力也至少要在 1 秒（`FOLLOW_REACT_S`）前就走了，这和一个从第一次发送起就没重发过的跟随一样。只有重发确实让一个已经断掉的服务器跟随恢复、而它到第 2 轮才带动人时，F3 才走得早，代价是一次走过去和 10 秒 move_to。换主力、长时间脱战、换地图都不会让 window 被用到别的跟随上。

F3 在 `_stall_goes_on` 里那一半（主力站着、离它超过 5 码）会改变闭环里的时间，但没有测试和变异盯着它。

<details>
<summary>Issues (2)</summary>

1. **`_stall_goes_on` 的 kept window 没有测试**（低，confirmed）：`shared.py:1885` 改回 `f["sent"]` 后，decide 1313 个、longmove 526 个测试全部通过。可是在 `main_stands_beyond_5_yd` 的场景里（主力 9–14 码/轮、角色 4–12 码/轮），每个角色 36 种组合有 9 种回到 fd6a4a1 的时间，晚一轮。建议加一个测试，例如主力 12 码/轮、角色 10 码/轮：第 16、19 轮发 follow，c5f22bd 第 20 轮走过去，改回以后第 21 轮；再在 `mutations_small2.py` 加一个变异 b50。
2. **重发让断掉的跟随恢复、第 2 轮才带动人时，F3 会走过去**（信息，confirmed）：这是 review-small2-postapproval3-20261210 写明的 F3 代价，Supervisor 选 F3 时已经知道。代价有上限：一次走过去、再记一次被拒、10 秒 move_to，然后用新的发送时间再跟随。不用改代码；可以在 README 讲 F3 的那句后面补上这个代价。

</details>

<details>
<summary>Details</summary>

### 复测

diff 改了 6 个文件（+156 / −33）。`shared.py` 的代码只改了 1339-1344 行和两个窗口条件。行尾按 blob 逐个核对过：README 两边都是 628 行 CRLF，`通用-决策流程.md` 都是 321 行 CRLF，`Owenheal-治疗-决策树.md` 都是 636 行 LF，其余三个文件都是 LF，都没有 BOM。

在 fd6a4a1 的副本上换上 c5f22bd 的 `test_follow_stalled.py`：55 个测试，5 个失败、1 个错误。`TheKeptWindow` 的第一个测试报 `KeyError: 'window'`；b' 是 `[6, 26]`，预期 `[6, 25]`；长站的三个 subTest 第 41 轮都是 `follow_main`，不是 `follow_stalled`；`group_yd=24` 是 107 秒。`test_the_kept_window_goes_with_the_refusal` 在 fd6a4a1 上也通过，因为它测的是 window 被清掉以后的行为，这本来就是 fd6a4a1 的行为。

在 worktree 里，`PYTHONDONTWRITEBYTECODE=1`，TMP / TEMP 指向私有临时目录：decide 1313 个测试通过（323 秒），longmove 526 个测试通过（`python -m unittest discover -s longmove/tests -t .`）。`mutations_small2.py` 的基线通过（7 个模块），117 / 117 杀掉，副本里 0 个 `__pycache__`。check.js 没有重跑。

### 问题 2：重发让跟随恢复时（探针）

`probe_new.py` / `probe_old.py` 用 `RefusedBefore.far_away()`：被拒的记录还在，第 16 轮发出的 follow 开着，治疗站在它下面；主力在 2 码外站第 20–39 轮。第 40 轮（J）主力有三种动法：setoff 是每轮走 7 码；jump 是一下子到 40 码外然后站着，相当于同一张地图里的传送；band 是走到 8 码外然后站着。b_follow 在 J 那一轮重发。k 表示恢复的跟随从第 J+k 轮起带动治疗。表里是 follow_stalled 在 J 之后第几轮走过去（c5f22bd / fd6a4a1）：

```
           k=1           k=2         k=3      一直不动
setoff     不走 / 不走    1 / 不走     1 / 2    1 / 2
jump       不走 / 不走    1 / 不走     1 / 2    1 / 2
band       不走 / 不走    1 / 不走     1 / 2    1 / 2
```

F3 不会在重发那一轮就走过去，k=1 时也不走。走得早只发生在 k=2：重发确实让跟随恢复了，只是要两轮才带动人。

其他几种情况看代码就够了。主力链换主力：1343 行只给同一目标保留 window，对别人的 follow 一受理就重新起算（b49 盯着）；1850-1851 行和 1885 行还要求采样 a、b 的主力 id 是现在的主力，所以刚回来当主力的人要在窗口里待满才会被判断，和 fd6a4a1 一样。长时间脱战：第一次发送 2 秒以后，window 多老都不影响判断。换地图：主力没有位置，b_follow 发 stop_follow，跟随记忆被清掉（stop_follow 被拒时最多两轮）。

### `_stall_goes_on` 那一半

私有副本上补了三个变异，跑 `test_follow_stalled`、`test_follow_resend`、`test_shared_follow`、`test_healer`、`test_mage`。m1 是不管有没有被拒都保留 window，被杀掉（32 处失败）。m2 是 1850 行改回 `f["sent"]`，被杀掉。m3 是 1885 行改回 `f["sent"]`，没被杀掉，再跑 decide 全套 1313 个和 longmove 526 个测试，也全部通过。

m3 在闭环里有影响。`main_stands_beyond_5_yd`（测试文件 640 行）的场景是：被拒以后主力继续走、然后站着，治疗在跟随下走完最后一段 move_to 的余程。主力走得快时（11–14 码/轮），余程的终点离他超过 10 码，b_follow 每 3 秒重发一次。治疗刚好在重发前一轮停下时，c5f22bd 的 `_stall_goes_on` 从第一次发送算起，下一轮就走过去；m3 和 fd6a4a1 要再等一轮：

```
主力 码/轮  角色 码/轮   follow 发送       走过去：c5f22bd   m3 = fd6a4a1
12          10           16, 19            20                21
11           9           16, 19            20                21
12           8           16, 19, 22        23                24
11           4           16, 19, 22, 25    35                场景结束（36 轮）前没走
```

扫了主力 9 / 11 / 12 / 14 码/轮、角色 4–12 码/轮，每个角色 36 种组合，有 9 种不同（9 码/轮的都相同），治疗和法师一样。m3 和 fd6a4a1 在这 72 行上完全一样，所以这一半的效果现在没有任何测试盯着。

### 线上目录和清理

`git -C C:\Users\Administrator\Desktop\wow-formal-control --no-optional-locks status --short`：11 个修改（route/ 下 9 个、lootplus/config.json、common/config.json），15 个未跟踪（decide/skills/ 下 5 个 `.bak`、r1–r10.json），和预期一致。没有在线上工作区创建文件，也没有以它为 cwd 或 discover 根目录跑测试。wow-small2 的 git 元数据在线上仓库的 `.git/worktrees/wow-small2` 下，这次提交会写到那里。wow-small2 里 0 个 `__pycache__`，除了这份评审没有别的改动。副本、探针和变异副本都放在 `C:\Users\Administrator\AppData\Local\Temp\s2pa4\`，结束时删除。

</details>

<details>
<summary>文件</summary>

- `decide/trees/shared.py`：`learn_common` 的 `window`（1339-1344 行）；`follow_stalled`（1850 行）和 `_stall_goes_on`（1885 行）的窗口条件；docstring。
- `decide/tests/test_follow_stalled.py`：`TheKeptWindow`（297 行，4 个测试）、b'（785 行，改成第 25 轮）、长站后起步（797 行，3 个 subTest）、window 随被拒的记录清掉（816 行）、`group_yd=24` 改成 102 秒（928 行）、`far_away(sim)`。
- `decide/tests/mutations_small2.py`：b48、b49；b14、b22、b30 的上下文。
- 文档：`decide/README.md`（CRLF）、`决策树/通用-决策流程.md`（CRLF）、`决策树/Owenheal-治疗-决策树.md`（LF），各加了一句"对同一主力重发不重新起算"。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small2 diff fd6a4a1 c5f22bd`。

</details>

VERDICT: APPROVED
