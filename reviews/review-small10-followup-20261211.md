# 复审：small-10 跟进，`y3_end_still` 从让位开始算、只算读得到的记录，hold 拿掉待开的重试（5a060db）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-small10`，分支 small-10，`git diff e4f8ede 5a060db`。依据：Supervisor msg_0a2247774d4f，上一份审查 `reviews/review-small10-20261211.md` 的中 1、低 3、低 4。本文行号按 5a060db。

5a060db 改了上一份审查里的三条：`_stood` 只算让位开始那份记录（`yield_["since_ts"]`，记录的 ts）以后的记录；他读不到的记录（`unread_ts`）和相邻两份记录隔了超过 `Y3_GAP_S` 2.5 秒都让 3 秒重新算；`hold()` 清掉待开的重试，开关开着、重试还可能开时 hold 行带 `retry_dropped`。三条都做到了，diff 里没有别的行为改动（`config.py` 只改注释）。复跑全部通过：test_small10 39 个（新测试放到 e4f8ede 的代码上有 7 个失败，和实现者说的一致），lootplus 371 个，mutations_small10 基线 ok、71/71 杀死。开关全关，以及线上现在的组合（`y3_regroup` + `auto_retry_after_yield`），在 7 个回放场景里新旧代码的结果哈希相同。

**Watch for:** 线上 main 还是 e4f8ede，在那份代码上打开 `y3_end_still` 就是中 1 的旧行为（让位只持续一份记录，1 秒后重派同一个人）。要先合并 5a060db、重启 longmove 服务，再打开开关（confirmed）。另有一个测试缺口：连漏两份记录（隔 3 秒）没有测试，`Y3_GAP_S` 改成 3.5 测试照样全过（细节，confirmed）。上一份审查的低 2、低 5 和细节 6、7 不在这次范围内，照旧开着。

**Verdict**: APPROVED

## High-level view

中 1：`_stood`（`runner.py:654-674`）从新到旧走他的 hist，碰到 ts 早于 `since_ts` 的记录就判不成立，所以要有让位开始以后满 3 秒的记录才算站住（`_yield`，`:780`，四个调用点都传了记录的 ts）。同一个人的迹象续期时 `since_ts` 不变，但有新迹象说明他又动了，3 秒窗口里会有离现在超过 1 码的位置，结果不受影响。22:42 回放开着 `y3_end_still` 时，让位从 17 秒持续到 20 秒。E2 探针（两个开关都开，大副每秒把 Owenblade 拉回）的三轮在 13 / 20 / 27 秒开始，每次让位 3 秒，三条 move_to 后停下。

低 3：`unread_ts`（`:602`）记下他读不到（没有位置或者不是 alive）的每一份记录，`_stood` 不用这份和它之前的记录，所以读不到哪怕一份，也从回来的第一份记录重算。`Y3_GAP_S`（`:71`）只管 loot+ 一份记录都没看到的空档。采集器和 loot+ 的 tick 都是每秒一次：漏一份隔 2 秒，连漏两份隔 3 秒，2.5 秒刚好把两种情况分开，还留 0.5 秒抖动。这个值比上一份审查建议的 1.5 秒宽，但漏看一份时谁都没被读到，只少一次观察，2.5 秒合理。判错时偏保守：记录间隔变大只会让 `y3_end_still` 不起作用，让位退回到 `yield_s`（线上是 5 秒），也就是线上现在的行为。

低 4：`hold()`（`:2366-2378`）先用 `_retry_pending`（`:981`）看这次重试还会不会开（开关开着，并且让位没结束或结束不到 `corpse_s`），再无条件清掉 `self.retry`。`hold()` 只有 `POST /api/loot/hold` 一个调用方，所以只有舵手下的 hold 会拿掉重试。开关关着时 `retry_dropped` 是 None，`_log` 会丢掉它，hold 行和以前一样；重试照样被拿掉，之后再打开开关也不会开，README 写明了这一点。

能不能和已开的两个开关一起打开 `y3_end_still`：可以，前提是 5a060db 已经合并、longmove 已经重启。收益不大：线上 `yield_s` 是 5，`y3_end_still` 只把 Y3 从"最后一次迹象后 5 秒"缩短到"让位开始后他站住满 3 秒"。E2 里调用数不变，仍是三条 move_to。`y3_regroup` 不影响 Y3 (b)：三个全开和只开 `y3_end_still` + `auto_retry_after_yield` 在 4 个场景里结果相同。

<details>
<summary>Issues (2)</summary>

1. **上线顺序**（上线，confirmed）— 线上是 e4f8ede，现在打开 `y3_end_still` 会得到中 1 的旧行为。先合并 5a060db、重启 longmove 服务，再改线上 `lootplus/config.json` 的 `y3_end_still`。打开以后看 `logs/lootplus.jsonl` 里 Y3 让位有没有 `end: true`、`still_s: 3` 的行；一直没有就说明记录间隔常超过 2.5 秒，开关不起作用但无害。
2. **连漏两份记录没有测试**（细节，confirmed）— `test_records_not_seen`（`test_small10.py:208`）只测了隔 2 秒和隔 4 秒，把 `Y3_GAP_S` 改成 3.5，39 个测试全过。补一个 `dt=3.0` 的情况，并在 `mutations_small10.py` 加一个 3.5 的变异。

</details>

<details>
<summary>Details</summary>

## 开关关着时和 e4f8ede 相同

开关关着时，新代码只多做三件事：记下 `unread_ts`、记下 `since_ts`、hold 时清掉 `self.retry`。前两样只在 `_stood` 里读，而 `_stood` 只在 `y3_end_still` 开着时调用；`self.retry` 只经过 `_retry_due` 用来开轮，那里先看开关。为了独立验证，我用新测试文件里的 `replay_2242`，在 e4f8ede（`git archive` 到临时目录）和 5a060db 上各跑 7 个场景，比较完整日志行（含时间）、调用和每个 tick 状态的哈希。场景是全关的 22:42 回放、E2、带拾取的重试，以及线上组合下同样三个场景外加"大副每 2 秒拉一次"的 E2，7 个全部相同。没有覆盖的是线上组合下的 hold：那里本来就该不同（`retry_dropped`，hold 到期后不再重试）。

## 变异的等价说明

实现者把三个变异列为等价，我逐个核对过，都成立。`t <= lo` 改成 `t < lo` 等价，因为读不到的那份记录不会进 hist，hist 里不会有 ts 等于 `lo` 的记录。去掉 `h[-1][0] != ts`（原来的 a6）也等价：他不在这份记录里时 `unread_ts` 就是这份的 ts，hist 里每一份记录都不晚于它，第一步就判不成立。`>` 改成 `>=` 测不出来，因为假世界的记录间隔都是整秒。测试也分不出 2.5 和 3.5，因为没有隔 3 秒的情况，见 Issues 第 2 条。

## 复跑和现场状态

每个 shell 都先设成 Idle 优先级，TEMP / TMP 指向 `C:\Users\Administrator\AppData\Local\Temp\s10rev2`，`PYTHONDONTWRITEBYTECODE=1`，一次只跑一个进程。test_small10 39 个 OK（1.2 秒）；`discover -s lootplus/tests` 371 个 OK（10 秒）；`mutations_small10.py` 基线 ok（39 个），71 个变异全部杀死（1 分 49 秒，副本里没有 `__pycache__`）。longmove 这次没跑：diff 没碰 longmove，loot+ 的宿主接口也没变。

现场 `C:\Users\Administrator\Desktop\wow-formal-control`（用 `git --no-optional-locks` 只读）：main 在 e4f8ede；11 个已修改（route/ 下 9 个，加 `lootplus/config.json`、`common/config.json`），15 个未跟踪，和预期一致。线上 `lootplus/config.json` 是 `yield_s` 5、`auto_retry_after_yield` true、`y3_regroup` true，没有 `y3_end_still` 键（默认关）。

</details>

<details>
<summary>File map</summary>

- `lootplus/runner.py`：`Y3_GAP_S`、`unread_ts`、`_stood` 加 `since`、读不到和空档的判断，`_yield` 收记录 ts 存 `since_ts`，`_retry_pending`，`hold()` 清掉重试并写 `retry_dropped`。
- `lootplus/config.py`：两个开关的注释。
- `lootplus/tests/test_small10.py`：6 个新测试（读不到 1 / 3 / 5 份、没看到记录、记录晚 1.5 秒、E2 每次让位 3 秒、hold 拿掉重试、hold 行），2 个测试的时间从 18 改为 20 秒。
- `lootplus/tests/mutations_small10.py`：新增 a9–a17、h1–h5，a6 移到等价说明，a7 跟着代码改。
- `lootplus/README.md`、`docs/design-loot-plus-20261209.md`：3.4、日志表、附录 B 的说明。

完整 diff：`git diff e4f8ede 5a060db`。

</details>

VERDICT: APPROVED
