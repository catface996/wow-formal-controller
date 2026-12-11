# 复审：small-11 修复轮（ea211a4..23ce106）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-small11`，分支 small-11，`git diff ea211a4..23ce106`：4447b57（中）、a2e2f87（低 1）、c591eec（低 2）、f946eca（低 3）、77eaa2a（低 4）、23ce106（低 5）。上一轮是 `reviews/review-small11-20261210.md`（ea211a4，NEEDS_CHANGES，一个中、五个低）。本文行号按 23ce106。严重程度分 中 / 低 / 提示；把握程度分 confirmed / likely / possible。

上一轮的六条都改了，实现者的说法逐条对得上。退避现在按 `snapshot.is_stale` 或长途移动视图的 5 秒判断记录，3–5 秒旧、带 backoff 的记录照样隔 3 秒；记录年龄在 `/api/party` 回答之后再判断一次，walker 这一轮的时钟在拿到视图以后才读；`snapshot_max_age_s` 只能设 2–5 秒，走路再按 `stuck_s - 1` 封顶；下标往后找 `max(40, step_yd)` 码；README 和 docstring 写明了急弯的变化和 C 的代价。复跑 longmove 688、collector 284、`mutations_small11.py` 46/46 都通过，其他变异脚本的匹配行都正好一次。默认设置下 `stuck_s - 1` 的上限什么都不改：28 个场景里 ea211a4 和 23ce106 的 move_to 和事件逐条相同。剩下两条提示，都是说明文字，不阻塞。

**Watch for:** `backoff_fresh` 的 docstring、README 退避一节和 `test_gaps.py` 两处说"loot+ 按 `is_stale` 用记录"，实际上 loot+ 没有视图就不发调用，它用的记录本来就在 `snapshot_max_age_s` 以内（提示，confirmed）；`stuck_s` 设成 3–5 时，走路收的记录上限是 2–4 秒，`stuck_s` 3 时比 small-11 之前的 3 秒还严，README 只写了"不超过 stuck_s 减 1 秒"，没写后果（提示，confirmed，默认 6 不受影响）。

**Verdict**: APPROVED

## High-level view

退避（4447b57）：`backoff_fresh` 取 `is_stale` 和视图标准的并集。walker 拿得到视图的记录（不超过 5 秒、不比现在晚 1 秒以上）在退避中都隔 `pace_s`，拿不到视图的也不算退避，两边一致。loot+ 也在里面：C 以后 loot+ 的拾取会在 3–5 秒旧的记录上继续，ea211a4 上这些调用在退避中同样不隔间隔，这次一起修好了。

`/api/party` 的等待（a2e2f87）：记录年龄在请求前后各判断一次，engine 的 `now` 在 `view()` 之后取。`view()` 之前只有 `tick_t` 的几个用户，各自和自己比，没有两个时钟混用的地方。

`snapshot_max_age_s` 和 `stuck_s - 1`（f946eca）：默认是 `min(5, 5)`，走法不变。`stuck_s` 设小时上限跟着降到 2–4 秒，`stuck_s` 3 比 small-11 之前还严；线上用默认值。

下标往后找的距离（77eaa2a）：`step_yd` 大于 40 时按 `step_yd` 找。88 次 `step_yd` 80 / 140 的回头弯探针全部走到，87 次和 ea211a4 一样或更好，1 次多挨一次 still、慢 1 秒。

急弯和 C 的代价（c591eec、23ce106）只改说明和测试，离线对照和 README 的说法一致。

合并：合到 merge-s34 的 5fabd8c 没有冲突，longmove 693 个通过，变异 46/46；再合到 main c9b7dd7，唯一的冲突仍是 engine.py 顶部的 import 块（merge-s34 自己的），两边都留，longmove 700 个、lootplus 332 个通过。

<details>
<summary>Issues (2)</summary>

1. **loot+ 的理由写错**（提示，confirmed）— `live.py:430-431`、`longmove/README.md:205`、`test_gaps.py:610` 和 :629-630 说 loot+ 按 `is_stale` 用记录、所以保留那个标准；loot+ 没有视图不发调用（`lootplus/runner.py:769`、:825、:873），它用的记录都在 `snapshot_max_age_s` 内。改正这几处的理由（`is_stale` 那一支只是多一层保守），代码不用动。
2. **`stuck_s` 设小时走路收的记录上限**（提示，confirmed）— `engine.py:1658` 的 `min(snapshot_max_age_s, stuck_s - 1)` 在 `stuck_s` 3 时只有 2 秒，比 small-11 之前的 3 秒还严，采集一轮读完要 2 秒以上时整趟一直 stale、25 秒后停下。在 README:281 补一句这个后果；默认 `stuck_s` 6 不受影响。

</details>

<details>
<summary>Details</summary>

### 退避按视图的标准判断记录（4447b57）

`backoff_fresh`（`longmove/live.py:425-435`）先看 `snapshot.is_stale`，不新鲜时再看年龄是否在 `[-FUTURE_S, max_age_s]` 内；`Live.backoff`（:719-725）把 `snapshot_max_age_s` 传给 `backoff_of`（:438）。`backoff_of` 只在这一处被调用，`pace_wait`、`_busy_waits`、route 验证的 `route_pace` 和 engine 的 `_follow_backoff` 都经过它，没有绕过去的路。复查探针（`%TEMP%\s11rev2\probe_live.py`，假时钟，带 `backoff.on` 的记录，主力 0.5 秒前调用过）：

```
默认（snapshot_max_age_s 5）
记录年龄      view   backoff().on   pace_wait(Owentank)
1.0 秒        有     True           2.5 秒
2.9 / 3.2     有     True           2.5 秒
4.5 / 4.9     有     True           2.5 秒
5.2 秒        无     False          0
未来 0.5 秒   有     True           2.5 秒
未来 1.5 秒   无     False          0

snapshot_max_age_s 3：2.5 / 2.9 秒有视图、在退避；3.2 / 4.0 秒没有视图、不算退避
/api/party 超时 1.5 秒后沿用：开始时 3.4 秒（拿到时 4.9）有视图、在退避，pace_wait 1.0；3.6（5.1）、4.9（6.4）都没有
```

`test_gaps.py:613` 钉住了第一张表，:640 在 4 秒旧的视图上走完 LONG（每人的调用至少隔 3 秒、没有一轮干等、没有按发步之前的读数重发），变异 f1–f4 都被杀。

loot+ 那边（`lootplus/runner.py`）：一次拾取进行中，记录不超过 `STALE_S` 5 秒（:59、:548）而且有视图才继续，没有视图就以 stale 结束（:769）；自动开始和 `start_run` 要求不超过 `FRESH_S` 3 秒并且有视图（:825、:873）。所以 loot+ 发调用时记录一定不超过 `snapshot_max_age_s`，在 `backoff_fresh` 的范围内。C 让视图收 3–5 秒旧的记录以后，loot+ 的拾取也在这样的记录上继续（以前视图的 3 秒先把它截住）；ea211a4 上这些调用在退避中不隔间隔（`_held` / `call_once` 看的 `pace_wait` 是 0），这次的修改同样覆盖。

说明文字的理由不对（提示，confirmed）：`backoff_fresh` 的 docstring（`live.py:430-431`）、README 退避一节（`longmove/README.md:205`："loot+ 按 `is_stale` 用记录"）、`test_gaps.py:610` 和 `test_is_stale_s_standard_still_counts` 的 docstring（:629-630："a 2.5 s old record is no view for the walker, but loot+ (Live.record) acts on it"）都拿 loot+ 当保留 `is_stale` 的理由。loot+ 没有视图不发调用，`snapshot_max_age_s` 设到 2 时 2.5 秒的记录 loot+ 也不会用。保留 `is_stale` 那一支的效果只是在 `snapshot_max_age_s` 小于 3 秒时，让没人用来走路的记录多隔一次间隔（route 验证、卡住后的重新规划），偏保守。

### `/api/party` 之后再判断记录，walker 的时钟在视图之后读（a2e2f87）

`Live._record_age`（`live.py:678-684`）在 `view()`（:653）里请求前后各用一次。engine 的 `now` 在 `self.deps.view()` 之后取（`engine.py:1656`），`view_age_s`、`stale_since`、`_learn_danger`、走路历史、`again` 的 `now - sent_t` 都按它。`view()` 之前的 `self.tick_t`（:1632）只给 `_follow_backoff`、`_outbox_retry`、`_outbox_beat`、空闲时的危险记忆和看门狗（:2653-2683）用，各自只和自己比，`tick_t` 和 `now` 没有互相比较的地方。`w["sent_t"]` 是发步那一刻的时钟（:3528），所以 `/api/party` 超时的那一轮，不在退避时的 `again` 重发比以前早最多 1.5 秒，现在按实际经过的时间算。`test_gaps.py:680-729` 的三个测试和变异 f5、f6 钉住了这一条。

### `snapshot_max_age_s` 2–5 秒和 `stuck_s - 1`（f946eca）

`config.py:103` 的范围是 2–5，超出时 `config.load` 回到默认 5，启动时报 bad value。engine 的判断是 `min(snapshot_max_age_s, stuck_s - 1)`（`engine.py:1658`），`stuck_s` 的范围 3–30、默认 6（`config.py:20`）。`live.view` 和退避仍按 `snapshot_max_age_s`，范围包住 walker 的。

默认不变的探针（`%TEMP%\s11rev2\probe_eq.py`，同一份脚本分别跑 `git archive ea211a4` 解出的树和 23ce106）：22:11 回放 250 轮；400 码直线上同一条记录冻 1–9 轮；4 轮冻住后接 1–6 轮 stale；视图一直 4.8 秒旧；0.3–5.3 秒旧轮换；之字坡 6 / 9 码层距、螺旋 5 / 8 码，各带不带断档。28 个场景的 move_to 和事件逐条相同。

`stuck_s` 设小时（同一探针）：

```
stuck_s   视图一直这么旧    ea211a4        23ce106
3         2.5 秒           59 秒到达      第 26 秒停下（stale_max_s 25 秒）
4         3.5 秒           59 秒到达      第 26 秒停下
5         4.5 秒           59 秒到达      第 26 秒停下
3         1.5 秒           59 秒到达      相同
3 / 4     冻住 2–4 轮       相同           相同
```

`stuck_s` 4 时上限 3 秒，和 small-11 之前 `is_stale` 的 3 秒一样；`stuck_s` 3 时只有 2 秒，按代码比 small-11 之前还严，采集一轮读完要 2 秒以上时（22:11 那几分钟记录 3.0–3.7 秒旧）这一趟会一直 stale、25 秒后停下（提示，confirmed）。这是防假 still 的取舍，README:281 只写了"`stuck_s` 设得更小时，走路只用不超过 `stuck_s` 减 1 秒旧的记录"，没写这个后果。另外变异脚本把"上限取 `stuck_s` 本身"列为测试世界里的等价变异（冻住之前那一轮还在历史里、离一步远），`- 1` 这一秒的余量没有测试压住。

### 下标往后找 `max(40, step_yd)`（77eaa2a）

`_carrot`（`engine.py:3579-3582`）传 `max(CARROT_AHEAD_YD, self.cfg["step_yd"])`，按设置里的 `step_yd`，不按这一轮的步长（游泳 8 码、出发 15 码时也一样，变异 f12 杀了按这一轮步长的写法）。`test_gaps.py:221` 的 40 码边界在 `step_yd` 40 和 20 下各跑一遍，:243 测 80 / 140 码的窗口，:254 测 80 / 120 码步长下断档后不往回走、不挨 strike。

回头弯探针（同一份 `probe_eq.py`）：`step_yd` 80 / 140，三个回头弯，弯宽 4 / 8 码、腿长 30 / 60 码，无断档一次加 10 个断档起点（冻 4 轮 + stale 3 轮），共 88 次。新旧都全部走到，strike 总数从 44 次降到 13 次：34 次逐条相同，52 次新版更快或少挨 strike，1 次时间和 strike 都一样、步点不同，1 次更差。更差的那次是 `step_yd` 140、弯宽 4、腿长 60、第 3 轮开始断档：ea211a4 17 秒 0 次 strike，23ce106 18 秒 1 次 still。第 2 轮下标按 140 码窗口挪到路线顺序上第一段 6 码内的段（前一个弯的回程，离主力 3.8 码；主力其实离后面一段只有 0.2 码）；断档里主力走到步点站住，恢复后离 `path[i]` 后面那段 5.7 码，下标不动，算出的步点离上一步 0.9 码，不发新的一步，6 秒后 still，从脚下重新规划。测试世界里主力直线穿过弯，新版的"更快"有一部分来自这个假设；只在 140 码步长、4 码宽的折返上出现一次，所以没有列为问题。

### 急弯说明和 C 的代价（c591eec、23ce106）

c591eec 只改 README:175、`_caught_up` 的 docstring，加 `test_gaps.py:299`（层距 6 码、腿长 30 码的之字坡：以前 34 秒 1 次 still，现在 20 秒 0 次）。复查探针（`%TEMP%\s11rev2\probe_zz.py`，23ce106 上，`old_carrot` 对照，无断档）：

```
形状                                   old_carrot（6669913）     23ce106
之字坡 层距 6，腿 20，稀 / 每 8 码      18 / 18 秒，各 1 次 still   13 / 13 秒，0 次
之字坡 层距 6，腿 30，稀 / 每 8 码      34 / 28 秒，各 1 次 still   20 / 20 秒，0 次
之字坡 层距 9，腿 20，稀 / 每 8 码      23 / 19 秒，各 1 次 still   15 / 15 秒，0 次
之字坡 层距 9，腿 30，稀 / 每 8 码      32 / 25 秒，各 1 次 still   20 / 20 秒，0 次
螺旋 半径 5，每圈升 4                   23 秒，1 次 still           16 秒，0 次
螺旋 半径 8，每圈升 5                   20 秒，1 次 still           14 秒，0 次
```

新版每种都快 4–14 秒、都不挨 strike，和 README 的说法一致（README 写快 2–14 秒，实现者的螺旋几何和这里不同）。23ce106 的代价一段（README:177）把上一轮第 6 条列的各项都写了：断档开头 2–3 秒不发命令，按 5 秒旧的位置停下（往回最多约 35 码）和判断打架，沿用 party 回答时换主力、撤退、released 晚约 4 秒，"C 要先有 A"。

### 复跑和核对

全部 Idle 优先级、一次一个进程、`PYTHONDONTWRITEBYTECODE=1`、TEMP / TMP 指向 `%TEMP%\s11rev2\tmp`，每次跑完清空。试合在 `%TEMP%\s11rev2\clone`（`git clone --shared`，没有加 worktree）里做：

```
longmove（23ce106）                    688 个，OK，41 秒
collector（23ce106）                   284 个，OK，24 秒
mutations_small11.py（23ce106）        基线通过（test_gaps、RoundTiming），46 / 46 被杀，37 秒
变异匹配行（23ce106，每条正好 1 次）    small1 46、small2 118、small3 197、small4 150、danger 108、breath 136、
                                       small11 46、lootplus mutations_run 231，全部匹配
试合 t1 = 5fabd8c + small-11           无冲突；longmove 693 个 OK；mutations_small11 46 / 46；匹配行全部 1 次（small4 153）
试合 t2 = c9b7dd7 + t1                 1 个冲突（engine.py 顶部 import，merge-s34 自己的，两边都留）；
                                       longmove 700 个 OK，lootplus 332 个 OK；匹配行全部 1 次（mutations_run 402）
```

collector 在 merge-s34 和 main 上都没有改动，t2 的 collector 和 23ce106 相同，没有再跑；check.js 没跑，这一轮没有动 heal-guard-app。实现者承认有一次 collector 和 longmove 两套同时跑；上面的数字都是按顺序单独复跑的，和汇报一致。

### 合并说明

先合到 merge-s34。现在的头仍是 5fabd8c，它的复审还在 wow-merge34 进行，没有新提交。这一轮改的 `live.py` 的 `backoff_fresh` / `backoff_of` / `Live.backoff` / `view`、engine 的 `Walker.tick` 开头、`_carrot` / `_caught_up`、`config.py` 的一行和 README 都不碰 5fabd8c，`git merge` 自动合并。merge-s34 的复审如果有修复提交改 `Walker.tick` 拿视图、判断 stale 的那几行，`_walk` 里 shore_back 附近的退避分支，或 `config.py` 的 `DEFAULTS_RANGED` 相邻几行，要重新试合。合并后在 merge-s34 上跑 longmove 全套、`mutations_small11.py` 和 `mutations_small4.py`。

再合到 main c9b7dd7。唯一的冲突和上一轮相同：engine.py 顶部 merge-s34 的 `from longmove import water as water_mod` 和 main 的 `try: from lootplus import bags / config / plan ... LP_RULES_ERROR` 块，两边都留（water import 在前、loot+ 块在后）。main 对 `live.py` 的改动只在 `member_view`，不碰这一轮的函数。合并后跑 longmove、collector、lootplus 全套和 check.js（线上日志副本）。

部署：重启 longmove（A / B / C 和这一轮的修改）和采集器（上一轮 D 的统计键），控制台重新加载。不用改配置：线上没有 `longmove/config.json`；谁的配置里 `snapshot_max_age_s` 大于 5，启动时会回到 5 并报 bad value。`route/config.json` 的 `snapshot_max_age_s` 10 是 route 自己的设置（`live.py:297` 给 route 的 Prober），不受影响。

### 线上树

开始和结束时 `git -C C:\Users\Administrator\Desktop\wow-formal-control --no-optional-locks status --short`：11 个修改（route/ 9 个、lootplus/config.json、common/config.json），15 个未跟踪（decide/skills/*.json.bak 5 个、r1..r10.json 10 个），HEAD c9b7dd7，和预期一致。线上树里没有写任何文件、没有在那里跑测试，没有调用 MCP 或 longmove 的 HTTP 接口。

</details>

<details>
<summary>File map</summary>

- `longmove/live.py` — `backoff_fresh`，`backoff_of` / `Live.backoff` 带 `max_age_s`（中）；`Live._record_age`，`view()` 在 `/api/party` 之后再判断一次（低 1）；模块 docstring。
- `longmove/engine.py` — `Walker.tick` 的 `now` 在 `view()` 之后取（低 1），stale 判断 `min(snapshot_max_age_s, stuck_s - 1)`（低 3）；`_carrot` 传 `max(CARROT_AHEAD_YD, step_yd)`、`_caught_up(ahead=)`（低 4）；`CARROT_AHEAD_YD` 注释、`_caught_up` docstring（低 2）。
- `longmove/config.py` — `snapshot_max_age_s` 范围 2–5 和注释（低 3）。
- `longmove/README.md` — A 一段的急弯说明（低 2）、C 一段的二次判断和代价（低 1、低 5）、退避一节的两个标准（中）、`step_yd` 和 `snapshot_max_age_s` 两行表格（低 3、低 4）。
- `longmove/tests/test_gaps.py` — `LiveCase` 拆出；退避、`/api/party` 等待、`snapshot_max_age_s` 范围和冻住记录、80 / 120 码步长、之字坡的新测试。
- `longmove/tests/mutations_small11.py` — f1–f12，a1 / a4 / a9 的匹配行跟着改。

完整 diff：`git diff ea211a4..23ce106`。

</details>

VERDICT: APPROVED
