# longmove W6a：主力游泳时步进点按水面高度走（d2526c9，含 28bcfcf）

审查范围：`git diff 3f4d9e6 d2526c9`（W6a）和 `git diff d2526c9 28bcfcf`（W5 停在水面线），worktree `C:\Users\Administrator\Desktop\wow-breath`。W1–W3 / W5 本身（1fc9150）由另一位审查员负责，这里只看它们和 W6a 的交互。行号都按 28bcfcf。

W6a 让主力游泳时发出的步进点 z 不低于水面线，水面线是主力 40 码内游泳、呼吸条没在掉的人的最高 z 减 1 码；还没看到这样的人时，用主力开始游泳那一轮的 z。x、y 照 path_plan 算。28bcfcf 让 W5 停下主力时停到它 x、y 正上方的水面线。主力不游泳时，我把 3f4d9e6 的 242 个引擎测试分别跑在新旧代码上，逐条记录的调用和事件完全一样。按事故日志搭的模拟里，只有 W5 时 400 秒还没过河、每人在水下 310–360 秒，加上 W6a 后 93 秒到对岸。但事故里两次下水都是岸上发出的 40 码那一步直接走进河底，W6a 不管这一步；而且主力第一次读到在游泳时已经在呼吸线以下，所以"开始游泳那一刻的 z"这个兜底在事故里不起作用。

**Watch for:** 从岸上入水仍会把人带到水下约 30 秒，测试从水面起步，没覆盖这一段（confirmed）；水面样本不看状态读了多久，采集器退避时会把下潜中的人当成水面（估低），或把刚上岸的人当成水面（估高）（likely）。

**Verdict**: NEEDS_CHANGES

## High-level view

做法上只改 z。`_send_step` 把低于水面线的步进点抬到水面线，x、y 不动。`_walk_pos` 让路线几何继续在"路线高度"里算：主力浮在 z 19.5、路线在 z 13 时，到点、卡住、前进都按 z 13 判断，所以每一步的 x、y 和以前一样，主力在水面游也不会被误判卡住。step 事件里 `to` 是实际发出的点，抬高时带 `swim_z` 和 `path_z`，`at` 是主力真实位置。

新测试 `test_not_swimming_nothing_changes` 只比了同一份代码里去掉 `_swim_floor` 前后的结果，没有和 3f4d9e6 比。我另外把 3f4d9e6 的 test_engine.py 分别跑在 3f4d9e6 和 28bcfcf 的引擎上，记录每次 World.call 和 World.log：226 个有调用的测试里，224 个逐条一样（notify 的随机 nid 除外），不同的两个本来就在游泳。

"最高呼吸者减 1 码"的余量本身够。日志里浮在水面的人比呼吸线高约 2.4 码：13:06 第一处 19.2 掉气、19.5 能呼吸、21.7 浮着；13:07 第二处 17.8 掉气、17.9 能呼吸、20.3 浮着。所以"浮着的人减 1"比呼吸线高约 1.4 码。问题出在样本上：样本不看状态新旧；"开始游泳那一刻"的兜底在事故两次入水时都在呼吸线以下；"seen"样本一出现就替换 entry，不管它是高是低。

入水那一步仍然是主要的残留风险。事故 seq 1280 和 seq 1331 都是这一步，Supervisor 已决定暂不改（msg_27792d83f292）。模拟里，W6a 加 28bcfcf 后每次入水仍有人在水下约 30 秒，直到守护在剩 30 秒气时上浮，之后整段在水面走。测试从水面起步，README 也没把这两次下水和"还管不到的那一步"对上，实地试验时容易以为入水不会再潜。

28bcfcf 只在 W5 开始等的那一刻停一次：这时水面线已知就有用，等待中才看到有人在水面呼吸时主力不会再上浮。治疗和法师在主力 5 码内时，他们的守护不跟，主力浮上去了他们还在下面，W5 照样等他们约 30 秒。

其余都是低：终点在水面线以下超过 15 码时走不到，会以"卡住了"停下；stuck、path 和停下原因里的位置是路线高度，不是真实位置；状态里的 `swim` 在暂停时是旧值，页面也不显示；还有几个变异存活。README、config、引擎 docstring 和两个提交信息都写明了"还没实地验证"。

<details>
<summary>Issues (11)</summary>

1. **入水那一步没有测试，README 没对上事故**（中，confirmed）：`engine.py:2184-2185`、`2220-2221`，`tests/test_engine.py:848-851`，`README.md:138`。事故两次下水（seq 1280、1331）都由岸上 40 码那一步引起，entry 兜底在两次入水时都已在呼吸线以下。加一个从岸上入水的测试锁住现状（第一步到河底、W5 等待、halt 在水面线、之后不低于水面线）；README"来由"写明 W6a 不改变这两次下水。"entry 改用最后一次不在游泳时的 z 减 1"和"游泳开始那一轮按抬高的点重发"交 Supervisor 决定。
2. **水面样本不看状态新旧**（中，likely）：`live.py:217-227`、`engine.py:2211-2217`。退避时状态最多旧 3 秒，下潜中的人被当成水面（估低，水面线落到呼吸线以下），刚上岸的人被当成水面（估高，步进点在水面上方）。`member_view` 带上 `status_age_s`，`_swim_floor` 只用不超过约 1.5 秒的样本；主力自己在游泳又能呼吸时，不用比它高 3 码以上的样本。
3. **W5 只停一次**（低，confirmed）：`engine.py:2100-2103`。等待中水面线变得已知，或比上次停下时高 0.5 码以上、且高于主力时，按 `_at_floor` 再停一次。
4. **治疗、法师在主力 5 码内不跟着上来**（低，跨范围，likely）：`decide/trees/shared.py:53`、`decide/trees/breath.py` W3。转给 W1–W3 审查员和 Supervisor：主力已在水面、自己在水下时，守护要不要提前上浮。
5. **其他停下仍停在原地**（低，confirmed）：`engine.py:1146`、`1522`、`1872`。打架暂停、`_stop`、`abort` 的停下是否也用 `_at_floor`，由 Supervisor 定。
6. **水下终点会以"卡住了"停下**（低，confirmed）：`engine.py:2029-2038`。终点在水面线以下超过 `arrive_dz`（15 码）时，用"终点在水面下 N 码，按水面走到不了"停下交回，或至少写进 README。
7. **日志里的位置是路线高度**（低，confirmed）：`engine.py:2279`、`2283`、`2331`。stuck 事件、strike 之后的 path 事件、停下原因改记 `self.last_mp`，和 step 一样。
8. **seen 替换 entry 不论高低**（低，confirmed）：`engine.py:2218`。替换时取两者较高的，或者 seen 比 entry 低时等它再出现一轮再换。
9. **1.5 码确认让 150 码遗忘几乎不触发**（低，confirmed）：`engine.py:2222-2224`。这偏离了 Supervisor 的原规则，请 Supervisor 明确认可；实地留意浅水边成对出现的 `end` / `set`。
10. **`swim` 文字暂停时是旧值，页面不显示**（低，confirmed）：`engine.py:2255-2262`、`page.js:40`。fight / retreat / rest / loot 暂停时不输出 `swim`，页面加一行。
11. **变异存活**（低，confirmed）：M16、M10、M13、M21。补测试：重新规划后第一步的 x、y 与没有水面线时一致、step 的 `at` 是真实位置、暂停和结束后不输出 `swim`、0.5 码日志阈值。

</details>

## 实地试验清单（给 Supervisor）

地点要求：一条浅、静的河或池塘，最深处在水面下 4–8 码（比呼吸线深，旧行为会潜下去，但守护上浮一次只要 1–2 秒），横渡 40–80 码；两岸坡缓、能走，没有桥、悬崖、水下洞、瀑布或上下两层水面；60 码内没有敌对怪；不在副本。出发前用 `POST /api/longmove/plan` 从岸上起点规划到对岸，确认 walk 段在水里的检查点 z 比岸边低 4 码以上；检查点如果就在水面上，这次试验测不出差别，要换地方。

准备：服务跑的是 28bcfcf（Supervisor 重启后，看 `GET /api/longmove` 的 service pid 是新的）；采集器不在退避（status_s 1，状态里没有 `busy_retries`，采集器日志里没有 backoff）；五人满血满蓝、不在战斗，五个守护都开着（A_breath W1–W3）；舵手在旁，随时可以 `POST /api/longmove/stop`，也可以对任何人 move_to 他自己的 x、y、z+30。

步骤：

0. 先量呼吸线。五人浮在水面，记下浮着时的 z（"漂浮 z"）。舵手对盗贼 move_to 他自己的 x、y、z−1、z−2、z−3，每次停 3 秒，看 `decide_Owenblade.jsonl` 在哪一步出现 `breath: notice`，那就是呼吸线，然后 z+30 浮回。后面判断水面线够不够高就用这两个数。
1. 试验 A（W6a 本身，从水里出发）：五人都浮在水面、没有呼吸条（或在回）时，`start` 到对岸（`brief: true`）。
2. 试验 B（28bcfcf）：试验 A 走到水中间时，舵手对主力 move_to 它自己的 x、y、z−6，压到呼吸线以下。应该看到 W5 `wait key water`；`halt` 的 `at.z` 等于当时 step 的 `swim_z`（±0.2）；主力 2 秒内回到水面线，`decide_Owentank` 出现 `breath ok`；随后 `resume key water`，之后的 step 继续带 `swim_z`。
3. 试验 C（入水那一步，已知没覆盖，量实际代价）：从离水 30 码的岸上出发，让第一步 40 码直接走进水里。预期是第一步的 `to` 在河底、没有 `swim_z`，主力开始游泳后出现 `swim_surface set`（`how` 为 entry 或 seen），很可能接着 W5 `wait water`、`halt` 停在 entry 或 seen 给出的高度，然后守护在剩 30 秒气时上浮。记录每人最长 `no_air_s`、最少剩气、W5 等了多久。这一项不算 W6a 通过与否，只给 Supervisor 决定"入水那一步要不要改"用。
4. 试验 D（可选，估高的点服务器怎么走）：不在 longmove 中、五人浮在水面不动时，舵手对盗贼 move_to (x+8, y, 漂浮 z+3)；再在离岸 5 码处朝岸的方向做一次。记下回复和 3 秒后的位置。游到 x+8 附近、仍在水面，算通过；回 ERR、不动、或往岸上和别的方向走，算不通过，说明估高不是无害的，报给 Supervisor。

要看的字段：`logs/longmove.jsonl` 的 `swim_surface`（state、how、who、z、floor_z、at）、`step`（to、at、swim_z、path_z、again）、`halt`（at）、`wait` / `resume`（key water、after_s）、`stuck`（how、at；注意 at 是路线高度）、`path`、`end` / `stop`（why）；`GET /api/longmove?brief=1` 的 `swim`、`wait_key`、`wait`；五人 `logs/decide_<名字>.jsonl` 的 `breath` 行（notice / important / warning / surface / ok：left_s、no_air_s、at）和 A_breath 的动作、unfollow；采集器有没有退避。

试验 A 的通过标准：第一条 `swim_surface set` 的 `how` 是 seen，z 和第 0 步的漂浮 z 相差不超过 0.5，`floor_z` 至少比呼吸线高 0.5；主力游泳期间每条 step 的 `to.z` ≥ `floor_z`，抬高的都带 `swim_z`，`to` 的 x、y 离 /plan 检查点连线不到 1 码；`swim_surface set` 之后到上岸前，五人的 decide 日志里没有任何 `breath notice`；没有 `stuck`，没有 `wait water` 或 `group`，以 `end` 到达；上岸时有一条 `swim_surface end`（why ashore），之后岸上的 step 不带 `swim_z`；主力在水里时 `step.at.z` 与 `swim_z` 相差不超过 0.5。试验 B 的通过标准：`halt.at.z` 等于水面线，主力掉气不超过 5 秒。

停止规则：任何人出现 `breath important`（剩气 ≤ 30 秒）或 W5 `wait water` 超过 20 秒，舵手 `POST /api/longmove/stop`，对还在掉气的人 move_to 他自己的 x、y、z+30（守护也会做），确认出现 `ok` 行。已经有 `swim_surface set` 之后，任何一条 step 的 `to.z` 低于第 0 步量到的呼吸线，立刻停，这说明 W6a 失效。主力离开路线（离 /plan 检查点连线超过 10 码）或朝两岸以外的方向走，停。出现 `stuck`，第一次就停，同时记下事件里的 at 和主力真实位置。开打或采集器开始退避，停，这一轮不算。试验 C 里任何人出现 `important`，停。

<details>
<summary>Details</summary>

### 入水那一步：事故的两次下水不在 W6a 覆盖范围内（中，confirmed）

位置：`engine.py:2184-2185`（`_step` 按主力此刻的游泳标志选 40 码或 8 码），`engine.py:2220-2221`（entry 兜底：`s is None and was is False` 时用主力当时的 z），`tests/test_engine.py:848-851`（`DK_SWIM` 从水面 z 20.5 起步），`README.md:138`。

事故日志里，两次下水都先有一步从岸上发出：

```
seq 1280 13:05:34  at (-10965.7, 533.2, 29.2)  ->  to (-10999.8, 531.5, 16.1)   岸上发出的 40 码一步
         13:05:39  decide_Owentank breath notice at z 16.9（第一次读到 swimming，已在掉气）
seq 1331 13:07:00  at (-11186.0, 287.0, 30.6)  ->  to (-11208.6, 291.5, 10.2)
         13:07:05  decide_Owentank breath notice at z 17.2（这里的呼吸线约 17.9）
```

主力还没在游泳时，这一步是普通的 40 码步行步，W6a 不改；开始游泳后这一步也不重发。README 已把这两点列为"还管不到的"，Supervisor msg_27792d83f292 定了暂不改。这里要补的是日志给出的新信息：两次入水时，主力第一次读到在游泳就已经在呼吸线以下（16.9 对约 19.3，17.2 对约 17.9），所以 entry 兜底给出的水面线本身就在水下；最先出现的 seen 样本还会替换它，见下一节。

我在 `%TEMP%\2\w6a-review\replay.py` 用日志里的河床、岸边 z 29.2、呼吸线 19.3、漂浮 z 21.7 搭了一个模拟：服务器把水里的人限制在漂浮 z 以下；守护的 A_breath 按 W3 做，剩 30 秒且 10 秒没动，或剩 20 秒，就 z+30。结果：

```
3f4d9e6（只有 W5）      400 秒还在河里；每人在水下 310-360 秒，最少剩 20-30 秒气
28bcfcf，状态不滞后     第一步到 z 16.2；后面入水的法师在 z 20.5 被看到 -> 水面线 19.5，W5 停在 19.5，
                        主力只掉气 1 秒；治疗、法师在主力 2-3 码处没动，各在水下 30 秒；93 秒到对岸
28bcfcf，状态滞后一轮   最先看到的是正在下潜的法师（z 18.1，呼吸条还没进状态）-> 水面线 17.1，
                        在呼吸线下；W5 停在 17.2，五人各在水下 28-30 秒；之后在水面走，93 秒到对岸
```

W6a 消掉了"沿河底一步步走、浮上来又被带下去"这一大段（seq 1281-1323、1332-1339 和 13:06:2x 的再次下潜），入水那一步的代价还在：每次入水约 30 秒在水下。现有测试只证明了前一半。`test_duskwood_the_steps_swim_at_the_surface` 让主力一开始就浮在 z 20.5 呼吸，第一轮就看到水面。`WaterDuskwood`（W5 的测试）倒是从岸上 z 29.2 出发，但它只断言 W5 停下，不看水面线；在 28bcfcf 上跑，它的轨迹正是"状态滞后"那种情况（水面线 17.5，低于测试自己的掉气线 19）。

建议：一、加一个从岸上入水的测试（用 `DK_RIVER` 的起点），把现状锁住：第一步到河底、W5 等待、halt 在已知的水面线、之后每一步不低于水面线。以后改入水那一步时有对照，实地试验也知道该看到什么。二、README 的"来由"直接写明：13:05:34 和 13:07:00 两次下水都由岸上那一步引起，W6a 不改变它们；W6a 消掉的是之后沿河底的步进和上浮后的再次下潜。三、给 Supervisor 两个选项：把 entry 兜底换成主力最后一次不在游泳时的 z 减 1 码（这时它在水边，高于水面线；估高时服务器大概率把人停在水面，见下一节）；或者在游泳从否变是的那一轮，当前步进点低于水面线时立刻按抬高后的点重发一次。

### 水面样本不看状态读了多久：估低和估高（中，likely）

位置：`live.py:217-227`（`member_view` 没带 `status_age_s`），`engine.py:2211-2217`（样本：swimming 为真、不是 `short_of_air`、离主力 40 码内）。

采集器每轮读位置（成员自己的 look），游泳标志和呼吸条来自 status。正常时 status_s 是 1，两者同一轮读；退避时 status 每 3 秒读一次（`collector/runner.py` 的 `BACKOFF_POLL_S = 3`），位置照样每轮更新。`record.py` 给每人记了 `status_age_s`，但 `live.member_view` 没传给 longmove，`_swim_floor` 分不出新旧。这会造成两种错。

估低：一个人正在下潜，位置是新的，状态还是"游泳、没有呼吸条"，于是被当成在水面呼吸。入水时其他人要么还在岸上（不算游泳），要么在更深处，他往往就是最高的样本。模拟里滞后一轮就出现了：水面线 17.1，比呼吸线低 2.2 码；28bcfcf 的 W5 停下也停在这个高度，五人都在水下等。

估高：一个人刚爬上岸，位置已经在岸上（例如 13:06:31 重新规划后路线经过的 z 26），状态还说在游泳，于是水面线变成 25。这个值只升不降；主力在 20 左右，确认条件（≥ z − 1.5）不满足，所以要等离开那个点 150 码或主力上岸才会忘掉，这期间每一步都发到水面上方 3–5 码。40 码内另有一层更高的水面（瀑布上面的池子）也会这样。服务器怎么处理没验证过：杜斯伍德 A_breath 的 z+30 上浮（13:06:19–22、13:07:45–49）都被服务器停在水面、x、y 不变，开阔水面上大概率只是"在水面游"；但希尔斯布莱德 12:10 十次直上回了 "OK queued" 却升了 0.0 码，靠岸的地方会不会按项目里已知的"网格外的点朝最近可达点走 partial"把人带往别处，不知道。飞行和交通工具不会造成估高：有人在天上或船上时整个步行暂停，`_walk` 不跑，不取样。

建议：`member_view` 带上 `status_age_s`；`_swim_floor` 只用状态不超过约 1.5 秒的样本（W5 的 `short_of_air` 要不要也看，留给 W5 的审查员）。再加一个上限：主力自己在游泳又能呼吸时，比主力高 3 码以上的样本不用；日志里漂浮和呼吸线差 2.4 码，3 码的上限不会挡掉真的水面。实地试验 D 可以弄清估高的真实代价。

### 路线高度里的到点和卡住判断

`_walk_pos`（`engine.py:2243-2253`）把主力位置的 z 换成它附近检查点的 z（不高于它自己），到点、`still` / `no_progress`、`_carrot`、`_route_left` 都用这个位置。按问题 4 查过：主力在水面游时 x、y 在变，判断和贴着河底走时一样；W5 期间 `_wait` 清掉历史，竖直上浮不会被算成"6 秒没走 2 码"。这个设计还挡住了一种误判：守护把人往上拉、x、y 不动时，旧代码会把 z 的变化当成前进，现在不会。它带来三处低风险。

终点在水面线以下超过 `arrive_dz`（15 码）就到不了（低，confirmed）。`_arrived`（`engine.py:2029-2038`）的第三个条件要求 |dz| ≤ 15。模拟（`%TEMP%\2\w6a-review\deep.py`）：终点 z 2、水面线 19.5，主力浮在终点正上方，每 6 秒一次 `still`，54 秒后以"Owentank 卡住了：6 秒走不到 2 码，已经重新规划 2 次"停下；终点 z 8 能到。按 Supervisor 的规则这是应有的结果，但停下原因会误导执行者。建议终点在水面线以下时直接用"终点在水面下 N 码，按水面走到不了，交回执行者"停下，或者至少写进 README。

日志和停下原因里的位置是路线高度（低，confirmed）。step 的 `at` 改成了真实位置（`engine.py:2316`），但 `_strike` 收到的是换算后的 mp，所以 `stuck.at`（`engine.py:2279`）、strike 之后重新规划的 `path.at`（`engine.py:2331`）、停下原因"停在 …"（`engine.py:2283`）都是河底的 z。模拟里 stuck 事件写 z 2.0，主力实际在 19.5，实地看日志时容易误读。建议这些地方记录 `self.last_mp`，和 step 一样。

重新规划后第一步的 x、y 没有测试守护，见"测试和变异"一节的 M16。

### 28bcfcf：W5 停在水面线（`_at_floor`）

`engine.py:2100-2103` 在 W5 开始等的那一轮用 `_at_floor(mp, w)`（`engine.py:2235-2241`）停主力：有水面线且主力在它下面，就停到 (x, y, 水面线)，否则停在原地。新测试 `test_w5_halts_the_main_on_the_floor_not_under_water` 把主力压到 z 12，再看 halt 的 z 是否为 19.5、x、y 是否在原处；"改回停在原地"（M19）和"`_at_floor` 原样返回"（M11）两个变异都被抓住。它和 A_breath 不抢：W5 在第一次读到掉气就开始，那时守护还在第 1 阶段，不上浮；守护后来上浮时，longmove 不再发停下。

只停一次（低，confirmed）：`_halt_main` 只在 `water_since is None` 那一轮发。等待中 `_swim_floor` 每轮还在更新；如果这时才第一次看到有人在水面呼吸，或者水面线升高了（后面的人从水面进来，或者 entry 被 seen 替换），主力仍停在原来的高度。按事故的样子（五人同时下水，同一秒被守护浮上去），再停一次省不了几秒；模拟的"状态滞后"情况下也没用，因为升高后的水面线（18.0）还在呼吸线下。这个补充很便宜：等待中水面线比主力高 0.5 码以上、且比上次停下时高，就按 `_at_floor` 再停一次。

治疗和法师不跟着上来（低，跨范围，likely）：主力被抬到水面线时，治疗和法师如果离它不到 5 码，守护不跟（`decide/trees/shared.py:53` 的 `FOLLOW_MAX_YD = 5.0`），他们留在原处继续掉气，W3 要等 10 秒不动且剩 30 秒气才上浮。W5 就等他们这约 30 秒，模拟里两人各 30 秒。骑士和盗贼由服务器跟随，会跟着主力上去。要不要在"主力已在水面、自己在水下"时让守护提前上浮，属于 W1–W3，转给另一位审查员和 Supervisor。实地试验 B、C 里要看治疗和法师的 `no_air_s`。

另外转给 W5 的审查员：W5 等待期间 longmove 照样给离主力 8 码以外、还在呼吸的骑士和盗贼发 follow（`_follow` 只跳过缺氧的人），主力在水下时会把在水面呼吸的人拉下去。这是 1fc9150 的行为；28bcfcf 在水面线已知时把主力停在水面，顺带缓解了它。

其他停下仍停在原地（低，confirmed）：打架暂停时的停下（`engine.py:1146`）、`_stop` 和 `abort` 的停下（`engine.py:1522`、`1872`）都不用 `_at_floor`。只有主力在水面线下时才有差别，例如入水那一步刚走完就开打，或者 `water_max_s` 到时主力还在 entry 高度。是否统一，由 Supervisor 定。

### 水面的记忆：40 码、150 码、1.5 码确认、0.5 码日志

40 码同片水的风险已并入上面的估高。0.5 码才记日志：每次和刚更新过的值比，所以一串 0.4 码的小升高不会留下 `swim_surface` 行（M21 存活）；step 行里有 `swim_z`，看日志时以它为准。

"有人在水面线下 1.5 码内能呼吸，就把记下水面的点移到他那里"（`engine.py:2222-2224`）偏离了 Supervisor 的原话"离记下水面的点 > 150 码就忘掉"（低，confirmed）。主力浮在水面线上时一直能呼吸，确认条件每轮都满足，所以连续游泳时 150 码遗忘实际上从不触发。顺流而下水面降低超过约 0.5 码时确认才会断，150 码后才忘掉，这期间步进点比水面高最多约 1.5 码。README 写了理由（不然每 150 码水面线低 1 码），但这是对 Supervisor 规则的改动，请 Supervisor 明确认可。另外，浅水边游泳标志来回跳时，每跳一次就记一条 `end` 和一条 `set`，水面线也重新取样；实地试验时留意岸边成对出现的 end / set。

seen 一出现就替换 entry，不管高低（低，confirmed，`engine.py:2218`）：entry 估得不准时替换是对的，但上一节那种滞后的下潜样本会把水面线拉得更低。建议替换时取两者较高的那个，或者 seen 比 entry 低时等它再出现一轮再换。

### 状态和简报的 `swim`（低，confirmed）

`_swim_text`（`engine.py:2255-2262`）只看 phase 是不是 moving，不看这一轮步行有没有跑。打架、拾取、休息时 `_walk` 不跑，`swim` 还是暂停前的值；主力在岸上打完架之前，状态和简报都会写"按水面 z … 游"。页面（`page.js:40`）只显示 wait 和 why，没有 swim，舵手看页面时看不到这一条。建议 fight / retreat / rest / loot 暂停时不输出 swim，页面加一行。

### 测试和变异

三个版本的完整测试都在 `%TEMP%` 副本里通过：3f4d9e6 344 个，d2526c9 354 个，28bcfcf 355 个。副本用 `git archive` 导出，包括 longmove、collector、route、common 和 `data/coords-1.12.1/coords/out`。

我在 28bcfcf 上做了 22 个变异（`%TEMP%\2\w6a-review\mutate.py`，结果在 `mut.json`），每个都跑完整的 longmove 测试，17 个被抓住。存活的 5 个里有 4 个值得补测试。M16：重新规划时 `_plan_walk` 不换算位置，第一步从水面算 x、y，会离原来的点几码；现有测试只断言点在路线折线上，不和"没有水面线时从同一位置发的点"比。M10：step 的 `at` 改回换算后的位置。M13：`_swim_text` 不看 phase。M21：日志阈值改成 0。M14（把 `min(mp.z, near.z)` 改成 `near.z`）只在主力比路线还深时才有差别，可以不补。

问题 5"测试是否复现 13:05–13:07"：水里那几段步进（seq 1281-1323、1332-1339，断言游泳时发出的 z ≥ 19）复现了；两次入水的那一步（seq 1280、1331）没有复现，见第一节。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`_swim_floor`（每轮算水面线、记 `swim_surface`）、`_walk_pos`（路线高度里的主力位置）、`_swim_text`（状态和简报的 `swim`）、`_send_step` 只抬 z 并在 step 里记 `swim_z` / `path_z` / 真实 `at`；28bcfcf 加 `_at_floor`，W5 停在水面线。
- `longmove/config.py`：`surface_margin_yd` 1、`surface_near_yd` 40、`surface_forget_yd` 150。
- `longmove/README.md`：W6a 一段（标明还没实地验证）、状态里的 `swim`、配置表、流程图；28bcfcf 改写"还管不到的"。
- `longmove/tests/test_engine.py`：`SwimSurface` 类 11 个测试（杜斯伍德河床、去掉 W6a 的复现、状态与简报、不游泳不变、水面取样规则、只改 z、W5 停在水面线）。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-breath diff 3f4d9e6 28bcfcf`。审查用的脚本和结果都在 `C:\Users\Administrator\AppData\Local\Temp\2\w6a-review\`：`trace.py` / `cmp2.py`（新旧逐条比对）、`mutate.py` / `mut.json`（变异）、`replay.py`（岸上入水模拟）、`deep.py`（水下终点模拟）。

</details>

VERDICT: NEEDS_CHANGES
