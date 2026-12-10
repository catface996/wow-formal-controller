# loot+ small-5（拾取日志 / 汇总文字）和 small-6（FFA 第一拾取人、之后的人）

审查范围：small-5 = `99042c1`，small-6 = `b917000`（分支 `small-5`，worktree `wow-small5`），基准 `951bb00`（loot+ 1b）。对照 live main `f297c2b`。

small-5 只改文字：汇总里每拾一具尸体一段，"谁 拾 怪名 (L等级)：钱、物品 x数量"，装备名前加品质标签（`[灰]`…`[紫]`），`corpse` 行加 `level`、`items[].quality` / `class`，控制台和 check.js 同步。small-6 只改 free for all 下的挑人：第一拾取人从"最近的坦克一侧"改成"离尸体 15 码内、不用陪走的人里空格最多"，主力空格 ≤ 4 不当第一拾取人（任务物品除外），每次挑人写 `why`；之后的人只在掉落表记着"按人掉"且他需要、或这种怪还在 3 具尸体的学习期时才派。显示部分和 worker 说的一致，`NeverDestroy` 没动，五个测试套件、check.js 和两份 mutation 都过，和 `f297c2b` 合并没有冲突。主要问题是"主力保留 4 格"只做成了挑第一拾取人时的一道门槛：排名仍按原始空格，主力 5 格时照样被选上，一次 loot 就能拿到 0 格（测试里的 `MAIN_LAST` 就是 5 → 0），`rest`、包满转交、学习期派人都不看这 4 格。

Watch for：主力 4 格只在挑第一拾取人时看，并且只看拾取前的空格（medium，confirmed）；`near_free` 和 `nearest` 两组之间丢了"空格读得到的人优先"（low，confirmed）；学习期关了就不会再开（low，confirmed）；只有被保留的主力有空格时不提示卖店（low，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

small-5 是纯显示改动。等级在计划时从记录的 `corpses[].level`（视野缓存来源时是 `state.level`）记进 `run["levels"]`，品质只从 loot 回复或物品缓存 `data/lootplus/items.json` 取，没有为文字多发调用；长途移动委托给 loot+ 的拾取走同一条路，也带等级。

small-6 的 15 码从尸体量（`plan.py:463`）。Owenheal / Owenfrost 只有在尸体离主力 ≤ `escort_yd`（4 码）时才进 `near_free`，所以这条规则不会选出一个要离队远走的人；15 码内没人时退回原来的 `nearest`（必要时陪走）。按 12-10 的 live 数据（`#2`–`#14`，主力 8 → 0、Owenheal 23），第一拾取人会换成 Owenheal 或 Owenblade，defect 3 的主要原因（主力总是最近）没了。

"主力保留 4 格"是最需要用户定的地方。现在只有"拾取前 ≤ 4 不当第一拾取人"这一道门槛，全队快满时主力的 4 格仍会被第一拾取、`rest`、包满转交或学习期派人拿掉。

之后的人只看证据：掉落表记着按人掉且他需要（have < need），或者这种怪还在学习期、他有没完成的收集任务。学习期每轮结束才计数，连续 3 具没学到就永久关闭。任务日志读不到的人不再派，这是有意的改动。

FFA 下的装备规则做不到，文档写明要等 small-7。配置是大陆 FFA、副本 master，所以 small-7 做完后野外的装备规则仍不生效，除非大陆也改成 master。

<details>
<summary>Issues (7)</summary>

1. **主力 4 格只是挑人门槛（medium）**：`plan.py:474` 只在拾取前空格 ≤ 4 时排除主力，排名用原始空格（`plan.py:478-480`），之后的人 / `rest` / `_give_left` 都不看。建议把主力的可用空格算成 `free − 4`，所有 loot+ 派给他的拾取都用这个数（第一拾取人要 ≥ `min_free`，自己那份 / rest / 转交要 ≥ 1）；任务物品例外是否保留由用户定。
2. **两组之间丢了空格层级（low）**：`plan.py:489` `best = min(picks) if picks else min(late)`，15 码内空格读不到的人会压过 15 码外或要陪走、空格读得到的人，和 docstring、用户已接受的"读不到的排在所有读得到的后面"不符。把 `late` 也按 tier 放进同一个比较（tier 0 的 `late` 排在 tier 1 的 `picks` 前面）。
3. **学习期永久关闭（low）**：`plan.learning`（`plan.py:254-257`）在 `misses ≥ 3` 后永远为 False，`misses` 只在之后的人拾到按人掉的东西时清零（`runner.py:1797-1811`），关闭后又不再派人，所以永远清不了零。请用户决定成员接了新的收集任务时要不要重开（按 entry 或按物品）。
4. **一轮多具都派（low）**：学习期只在 `_end`（`runner.py:2087`）计数，一轮 5 具同种新怪会派 5 次学习期之后的人。设计文档 `:294`、README `:44` 的"第 4 具起不再出现"在一轮内不成立；改文档，或在一轮内按已派的具数提前停。
5. **主力被保留时不提示卖店（low）**：`_vendor`（`runner.py:1432`）用主力的原始空格判断"有人有空间"，别人都满、只剩主力 3–4 格时，尸体以"主力不拾；包满"跳过，但不写 `need_vendor`。主力按 `free − 4` 算。
6. **长途移动自己拾取的退路（low，不在 diff 里）**：loot+ 拒绝时（今天 2 次，都是 `yielding`）`longmove/engine.py:3617` 仍选最近的人（常是主力），不看 4 格，`longmove.jsonl` 的 `loot` 行也没有等级和品质。请用户定这条退路算不算在这两条规则里。
7. **野外的装备规则（用户决定，不是代码缺陷）**：`lootplus/config.json` 的 `loot_method` 是 `continent: free_for_all`，small-7 的 master 只在副本里生效。请用户定野外要不要也改成 master。

</details>

<details>
<summary>Details</summary>

### 用户规则逐条

| 规则 | 结论 | 位置 |
|---|---|---|
| msg_beb3531da368：谁拾、哪具（带等级）、物品和数量、装备品质颜色 | 满足（loot+ 的路径）；长途移动自己拾取的退路不满足（issue 6） | `plan.py:796-905`，`runner.py:1000-1005, 1628-1655, 2088-2100`，`renderer.js:818-823, 851-857` |
| msg_06691eefe720：15 码内空格最多的当第一拾取人 | 满足；从尸体量，Owenheal / Owenfrost 限在离主力 4 码内的尸体；读不到空格的排序有缺陷（issue 2） | `plan.py:461-489` |
| msg_06691eefe720：主力保留 4 格 | 部分满足（issue 1、5） | `plan.py:474-476` |
| msg_06691eefe720：写为什么选他 | 满足：`start` 行 `tasks[].why`、汇总里第一拾取人那一段的末尾；换人（`_pick_first`）带新的 why | `runner.py:1023-1024, 1327-1335, 1637-1638` |
| msg_adabd22f49ee 1、2，msg_787a15d541d6：拾取绑定 / 装备只给能用的人，用不上的留在尸体上 | FFA 下做不到，属于 small-7；small-7 只覆盖副本（issue 7） | 设计 `:295`，README `:45` |
| msg_adabd22f49ee 3：任务物品只给需要的人，进度低的先 | 满足：第一拾取人的任务规则只看 have < need（`plan.py:467`），之后的人只按按人掉的证据或学习期；学习期关闭后的缺口见 issue 3 | `plan.py:254-272, 621-662` |
| msg_adabd22f49ee 4：其余给空格最多的人 | 满足（在 15 码的限制内；剩下的东西 `rest` 给不派的人里空格最多的） | `plan.py:478, 653-658` |
| loot-never-destroy | 满足：`NeverDestroy`、`FORBIDDEN_TOOLS`（`runner.py:85-300`）没有改动，两个提交在 runner.py 的第一个 hunk 从 `:921` 开始；diff 里没有新的 `destroy_item` 发送，测试还加了"没有发 destroy_item"的断言 | `runner.py:85-300` |
| defect 3（msg_4b3314949630） | 主要原因已修；全队快满时主力仍可能被拿空（issue 1） | `plan.py:474-489` |

### "主力保留 4 格"只在挑第一拾取人时看

```python
if n == main and f is not None and f <= MAIN_KEEP_FREE:          # plan.py:474
    kept = f"{n} 空格 {f} ≤ {MAIN_KEEP_FREE}，主力不拾"
    continue
...
picks.append((tier, 1, -f if f is not None else 0, ...))           # plan.py:479：排名用原始的 f
```

这道门槛只看主力拾取前的空格。`min_free` 是 2（`config.py:63`），FFA 的 loot 会拿走尸体上能放下的所有东西，拾之前不知道有几件，所以主力 5 格时被选上，拾完可以是 0。测试 `test_runner.py:923` 的 "nobody" 和 `:2470` 的 X1 就是主力 5 格拿 5 件新物品到 0（`MAIN_LAST`，`test_runner.py:28`）。排名也用原始空格：主力 6 格、Owenblade 5 格时选主力；如果读成"4 格不给 loot 用"，主力能用的只有 2 格，应当选 Owenblade。

第一拾取人之外的路径完全不看这 4 格。探针（`plan.after_looters`，主力 3 格、别人 1–2 格）：剩下值得捡的东西 `rest` 派给主力（`plan.py:655`，"派 Owentank：剩下的东西值得捡，他空格最多"）；学习期里主力有没完成的收集任务也会被派（`plan.py:635`）。包满转交 `_give_left` 按空格最多挑，主力也在候选里（`runner.py:1878`）。任务物品例外（`plan.py:467-471` 在主力检查之前）让主力当第一拾取人时，他拿走的是整具尸体，不只是任务物品。长途移动自己拾取的退路（`longmove/engine.py:3617`，这次没改）选最近的人。

这些情况都要"别人比主力还满"才会发生，所以 defect 3 的主要原因确实修好了；守不住的是全队快满时主力的 4 格，而那正是保留 4 格要防的时候。

### `near_free` 和 `nearest` 两组之间的空格层级

```python
best = min(picks) if picks else min(late)                          # plan.py:489
```

以前所有候选在一个列表里，tier 0（空格读得到且够）一定排在 tier 1（读不到）前面。现在只要 15 码内有一个候选，哪怕他的空格读不到，也会压过 `late` 里空格读得到的人。探针：尸体在 (14,0,0)，Owenlight 12 码、背包读数 900 秒前，Owenblade 26 码 19 格，Owenheal / Owenfrost 22 / 21 格但要陪走，结果选 Owenlight（"空格读不到（15 码内）"）。docstring（`plan.py:431-432` "each rule tried in tier order"）和用户接受的"读不到的排在所有读得到的后面"都不该是这个结果。背包读数过期不常见，读不到的人真满时 loot 回 `bags_full`，剩下的走包满转交，影响小。

### 学习期：一轮内的计数和永久关闭

`_learn_end` 在每轮结束时给每具派过学习期之后的人的尸体计一次（`runner.py:1797-1811`）。一轮内的判断用的是这一轮开始时的 `misses`，所以一轮打 5 只同种新怪，5 具都会派（探针 5 次都是 `learn`），文档说的"第 4 具起不再出现"只在跨轮时成立。

关闭不可逆：`misses ≥ 3` 后 `learning()` 永远为 False，`misses` 只在 `pp_found`（两个人从同一具尸体拿到同一件）时归零，而关闭后不再派之后的人，所以永远归不了零。探针：`drops = {"100": {"878": ..., "_learn": {"misses": 3}}}`，Owenheal 新接了要物品 5555 的任务，之后的人得到"不派：这种怪没有按人掉的东西（连续 3 具没人拾到，学习期已过）"；5555 从没进过掉落表，第一拾取人的任务规则也用不上，按空格选了 Owenblade。live 的 `drops.json` 现在有 21 种怪，没有一件按人掉，部署后每种怪各自的前 3 具一过就关；如果这个服务器上任务物品都是单掉（像 Q1387 的 Centaur Ear），影响很小。学习期的 3 具已经由 Supervisor 定了，这里要用户定的是重开条件。

### 主力被保留时的卖店提示

主力被保留、别人都满时，`first_looter` 返回 `full: True`（`test_plan.py` 的 `test_the_main_kept_and_the_others_full`），`_plan` 调 `_vendor("first", ...)`。`_vendor` 用的是主力的原始空格（`runner.py:1432`），主力 3–4 格 ≥ `min_free` 2，于是不写 `need_vendor`，控制台的"需要卖店"不亮。汇总里仍有"没拾取：…（Owentank 空格 3 ≤ 4，主力不拾；包满：没有空格够的人能捡）"，缺的只是状态提示。

### small-5 显示核对

`QUALITY_TAG`（`plan.py:799`）和 `LOOT_QUALITY`（`renderer.js:820`）都是 0 灰、1 白、2 绿、3 蓝、4 紫，`quality_of` 优先用缓存的 `quality_id`；只给 `class` 为 armor / weapon 的加标签，5（传说）/ 6 不加。汇总按 (id, name) 合并数量（`merged_items`，`plan.py:847`），任务物品合并后 have→have+count 也对；控制台的 `corpse` 行不合并，live 的 312 条 `corpse` 行里没有重复 id。`corpse_text` 和 `lootCorpse` 对等级的判断一致（大于 0 的整数，bool 不算），没有 `(L?)` / `[?]`。等级来源：record 来源取 collector 的 `corpses[].level`（`collector/record.py:392-393`），视野缓存来源取 `state.level`（`runner.py:970`）；长途移动委托的拾取也走 `_plan`。新物品第一次见时 `corpse` 行没有品质、汇总可能有，README 写了。

### 改过的旧测试

抽查改动最大的几处，没有发现放松。`test_x8_the_switch_counts_what_loot_plus_made_the_candidate_take`（`test_runner.py:1828`）改成主力 5 / Owenlight 4 / Owenheal 3，换人时如果不看 runner 的计数会选 Owenlight（4 > 3），比原来更严。`test_the_room_gone_at_the_corpse_another_one_with_room_loots_it`（`:1570`）现在换去的 Owenblade 空格读不到，"换给空格读得到的人"由 X8 覆盖。`test_the_first_looter_s_nothing_to_loot_is_an_empty_reply`（`:1886`）和 `test_can_and_needs` 把"任务日志读不到也派"改成"不派"，是 msg_adabd22f49ee 的新语义，同时加了"有没完成的任务才派"的分支。其余大多是把 Owentank 的空格调到最多，保住原来"主力当第一拾取人"的场景。

### 复跑结果

全部在 worktree 里跑（`PYTHONDONTWRITEBYTECODE=1`，TEMP 指向私有临时目录）：lootplus 317 OK，collector 282 OK，longmove 498 OK，common 179 OK，decide 1232 OK。check.js 用 live `logs/*.jsonl` 的私有拷贝（9 个文件，73,776 行）：166,998 通过、0 失败、0 行没有格式。`mutations.py`：基线 OK，143 条全部被杀。`mutations_run.py`：四个 target 的基线都 OK，294 条全部被杀（分成 4 份并行跑，每份各自的临时拷贝；其中 `_send: the wait outside the lock` 是超时，脚本按被杀计）。

和 live main `f297c2b` 合并：`git merge-tree` 无冲突；合并后的树 lootplus 317 OK、longmove 535 OK、check.js 167,008 通过 / 0 失败。main 的 small-2 改了 `longmove/engine.py` 和 renderer.js / check.js，没有碰拾取相关的行，renderer 的 hunk 也不重叠。

live 树状态和预期一致：11 个修改（route/ 下 9 个、`lootplus/config.json`、`common/config.json`），15 个未跟踪（5 个 `decide/skills/*.json.bak`、`r1.json`–`r10.json`）。

### 需要用户决定的问题

1. "主力保留 4 格"是"主力空格 ≤ 4 时不当第一拾取人"（现在的实现），还是"主力有 4 格不给 loot+ 用"（可用空格 = free − 4，排名和所有派给他的拾取都用这个数）？
2. 主力空格 ≤ 4 时，任务物品还让他当第一拾取人吗？他会拿走整具尸体。
3. 学习期关闭后，成员接了新的收集任务时要不要重开？
4. loot+ 拒绝时长途移动自己拾取（选最近的人，日志没有等级 / 品质）算不算在这两条规则里？
5. 野外（大陆）要不要也用 master，让 small-7 的装备规则在野外生效？
6. 品质只给装备加标签、传说不加，用文字标签而不是控制台着色，这样可以吗？

</details>

<details>
<summary>File map</summary>

- `lootplus/plan.py`：small-5 的 `level_of` / `corpse_text` / `item_marks` / `quality_tag` / `merged_items` 和新的汇总格式；small-6 的 `NEAR_YD` / `MAIN_KEEP_FREE`、`first_looter` 的 `near_free` / `why`、`per_person_ids` / `learning` / `open_need(s)`、`after_looters` 的 `per_person` / `learn` / `not_sent`。
- `lootplus/runner.py`：`run["levels"]`、`corpse` 行的 `level` / `quality` / `class`、每人每具一段的 `got`、汇总的 `pick`、`after` 行、`learn_tried` / `pp_found` / `_learn_end`。
- `heal-guard-app/renderer/renderer.js`：`corpse` 行带等级和品质，新的 `after` 行。
- `heal-guard-app/test/check.js`：新格式和 `after` 行的例子。
- `lootplus/README.md`、`docs/design-loot-plus-20261209.md`：5.2、7.1、FFA 下做不到的部分。
- `lootplus/tests/*`：新增和调整的测试、mutation。

完整 diff：`git diff 951bb00 b917000`。

</details>

VERDICT: NEEDS_CHANGES
