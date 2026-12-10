# loot+ 1b 永不销毁：清理整个删掉、背包满时改派、五人都满时提示"需要卖店"

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff 8eb39fb..3e5eab9`。0f5e79d 把 main b14080a（W6a）合进 lootplus-1b；3e5eab9 按用户的决定（Supervisor msg_6391c15f140f，本体规则 `wow:team:owen-five:rule:loot-never-destroy:v1`）和 msg_9dfc03ceb94a 的三条确认改：清理的计划、表、读取、计数、配置键都删了，旧配置里的 `parts.clear` 和清理键各报一条"已删除"；loot+ 的每个发送都经过 `runner.NeverDestroy`，`destroy_item` 在那里被拒绝；空格读得到又不够的人不派，第一拾取人换成有空格的人，自己那份跳过，bags_full 留下的值得捡的东西给看得到 can、空格最多的人；五个人的空格都读到又都不够时写一行 `need_vendor`，状态和汇总里提示"需要卖店"，直到某份记录里有人空格够了。上一轮的低 3 补了 Z9、Z13 的测试，低 1 随清理删除，中 1 按 Supervisor 的决定留给 1b 实测，这里不再重提。

要求查的几项结果：全仓没有任何代码路径能发出 `destroy_item`（confirmed）；改派在 FFA、master、group、round robin 和陪走下都按确认的规则走（代码和探针 confirmed）；`need_vendor` 的开始、结束都对，读数不变时不会来回跳（confirmed）；旧日志里的 81 行 `destroy`、带 `clear` 的旧 `config` 行照样有格式；Z9、Z13 的测试能杀掉对应变异；0f5e79d 的冲突解决正确；合进 main 8d24529 没有冲突，合并后六套测试和 check.js 全过。

Watch for：四条低，没有阻塞的。第一，`NeverDestroy` 只拦它列出的四个方法名，`Live.call_patient`、`Live._send`、`clients` 原样放过（confirmed）；loot+ 现在一个都不用，源码扫描也钉住了工具名，所以这是潜在缺口，不是现有路径。第二，loot+ 处于 off 或 auto_off 时"需要卖店"会冻住：有人卖空了背包，状态还是这句提示（confirmed）。第三，bags_full 留下的任务物品只按空格最多改派，不看谁需要它（confirmed）。第四，`need_vendor` 的测试偏薄，我加的 9 条变异里有 7 条存活，其中一条正是 Supervisor 明确要的"有一个人读不到就不提示"（confirmed）。

**Verdict**: APPROVED

## High-level view

清理是真删掉了，不是用开关挡着：任何模式下 loot+ 都不发 `inventory` / `quest_log` / `destroy_item`，测试里把铁律上限拿掉也一样。没有只为清理留着的读取、计数或配置键；控制台里清理相关的格式只在旧日志行上出现。

`NeverDestroy` 是第二道保险。loot+ 用到的三种发送都经过它，被拒的调用不计数、写一行 `error`。它的写法是"列出来的四个方法拦，别的属性原样转"，所以 `call_patient` 和 `_send` 不经检查就能到游戏（Issue 1）。

改派按用户的规则走：空格不够的人从不被选成第一拾取人；到尸体前才发现不够时，FFA 换人（陪走跟着换），master / group / round robin 的尸体放弃；自己那份跳过，不转给别人。bags_full 留下的任务物品也按空格最多选人，不看谁接了任务（Issue 3）。

"需要卖店"只在因为空格放弃一次拾取、五个人都读得到又都不够时出现，提示还在时不写第二行，有人空格够了写结束行，有人读不到时不提示。缺口是 off / auto_off 时 tick 不读记录，提示一直留在状态里（Issue 2），测试也没钉住几条边界和两条触发路径（Issue 4）。

0f5e79d 的常量块两边都留了，`_stop` 用 main 的签名和 `floor`，`exit_req` 那两行在最前。和 8d24529 的试合并没有冲突，合并后的 `lootplus/` 和 lootplus-1b 完全一样，`lootplus/config.json` 里不再有 `parts.clear`。

<details>
<summary>Issues (4)</summary>

1. **`NeverDestroy` 只拦四个方法名**（低，confirmed）：`lootplus/runner.py:141`、`:147-150` 只包 `call` / `call_once` / `call_now` / `call_now_once`，其余属性原样转发；`longmove/live.py:720` 的 `call_patient` 和 `:762` 的 `_send` 都能发游戏调用，探针 D 里 `NeverDestroy(stub).call_patient("Owenlight", "destroy_item")` 和 `._send(...)` 都到了 stub。现在 loot+ 不用它们，`test_no_source_sends_it`（`lootplus/tests/test_runner.py:2092`）又钉住了工具名字面量，所以没有现成路径。改法：让这一层 fail closed：凡是名字以 `call` 开头或叫 `_send` 的可调用属性都先查 `tool`（位置参数第 2 个或 `tool=`），`clients` / `client_factory` 直接抛 `AttributeError`；补测试：`call_patient` / `_send` 送 `destroy_item` 抛 `GameError`，`lp.live.clients` 拿不到。
2. **off / auto_off 时"需要卖店"冻住**（低，confirmed）：`_vendor_end` 只在 `_note_record` 里跑（`runner.py:573`），`tick()` 在 off / auto_off 时直接返回（`:471`），`state()` 照样给出 `need_vendor`（`:2004`）。探针 C：提示出现后改成 off，Owenheal 有了 8 格，状态是 `off`，`need_vendor` 还是"需要卖店：…都不够"，没有结束行；改回 live 的下一份记录才写"不再需要卖店"。改法：off 不能读记录，所以 loot+ 变 off / auto_off 时把提示清掉（写一行 `need_vendor`，`end: true`，`why: "off"`），或者 `state()` 在 status 为 off 时给 null；补"提示、改 off、状态没有提示；改回 live、还都满、下一次放弃时重新提示"的测试。
3. **bags_full 留下的任务物品不按"谁需要"改派**（低；选人 confirmed，后果 likely）：`runner.py:1719-1724` 对 `kept` 里的任务物品（N2 / N8）也只按看得到 can、空格最多选人。探针 A：Owentank 包满留下一件任务物品，只有 Owenheal（3 格）的任务要它，Owenblade（13 格）不要，改派给了 Owenblade；Owenheal 只是作为之后的人照常去捡自己那份时才可能拿到。设计 5.3（`docs/design-loot-plus-20261209.md:314`）写的是"别人接了任务也能捡"。同一处还有一个小口子：改派出去的 `rest` 任务到尸体前空格不够时，`_room` 按"自己那份"跳过（`runner.py:1355`，文字是"包满：跳过他这份"），剩下的东西不再给别人。改法：任务物品只给"需要"里有这个 id 的人（"需要"不知道的人也可以），have/need 最低的先；没有这样的人就不派；`rest` 任务空格不够时回到 `_bags_full` 的选法，skip 文字写"剩下的东西"。补测试：上面的探针 A 作为用例，应该派 Owenheal。
4. **`need_vendor` 的测试偏薄**（低，confirmed）：我加的变异（`%TEMP%\kiro-rvnd\probes\mut_nd.py`）9 条里 7 条在全量 262 条测试下存活：X1 有人读不到也算满（Supervisor msg_9dfc03ceb94a 明确要求不提示）、X2 / X3 `>=` 改成 `>`（刚好够的人算不够 / 结束不了）、X4 `_pick_first` 找不到有空格的人时不问 `_vendor`（`runner.py:1292`）、X5 `_room` 跳过时不问 `_vendor`（`:1356`）、X6 到尸体前 master / round robin 的 skip 文字变成 FFA 的、X12 提示已在时后来那一轮的汇总不带这句。代码本身是对的（探针 B、E），缺的是测试。改法：给这几条各补一条测试（四人满一人读不到的自己那份跳过：没有提示；某人刚好 2 格 / 1 格：不提示、能结束；第一拾取人 loot 出错换人时都满；之后的人自己那份跳过时都满；到尸体前 master / round robin 的文字；提示已在时第二轮汇总的末句），把 X1–X6、X12 加进 `lootplus/tests/mutations_run.py`。

</details>

<details>
<summary>Details</summary>

## 1. 没有路能发出 destroy_item

全仓搜 `destroy_item` / `destroy_`（`git grep` 3e5eab9，不含 reviews / docs），出现的地方只有：`lootplus/runner.py:85` 的 `FORBIDDEN_TOOLS`；`lootplus/config.py:39` 的 `REMOVED_KEYS`（键名）；`lootplus/README.md`；测试（`lootplus/tests/test_runner.py:2090` 起的 `NeverDestroy` 一组、`test_config.py` 的旧配置、`longmove/tests/test_engine.py:5112` 断言 walker 包满时不调它、`decide/tests/test_decide.py:523` 断言 decide 把它当非法动作）；`heal-guard-app/test/check.js:385` 的格式用例。longmove 的 walker 包满时只跳过那个人的尸体（`longmove/engine.py:1731`）；宿主（`longmove/__main__.py:74-75`）只构造 `Looter(live, walker)`，不替 loot+ 发调用；控制台只走 HTTP。loot+ 的发送是 `_call` 的 `call_once`（`runner.py:426`）和 `_halt` 的 `call_now` / `call_now_once`（`:457`、`:459`），都经过 `Looter.live = NeverDestroy(...)`（`:169`）。

缺口在这一层的写法（Issue 1）：

```python
SENDS = ("call", "call_once", "call_now", "call_now_once")
def __getattr__(self, name):
    attr = getattr(self._live, name)
    if name not in self.SENDS:
        return attr          # call_patient、_send、clients、client_factory 都从这里原样出去
```

探针 D（`p_nd.py`）用一个有 `call_patient` / `_send` 的 stub：两个调用都带着 `destroy_item` 到了 stub，`on_refuse` 没被调用。今天的保证靠两件事一起：loot+ 只用那三种发送，以及 `test_no_source_sends_it` 扫 `lootplus/*.py`、`longmove/*.py`，工具名字面量只能出现在 `FORBIDDEN_TOOLS` 那一行。工具名要是来自变量（比如以后从配置或回复里拿），这两道都拦不住。

## 2. 背包满时改派

到尸体前才不够时（`_room`，`runner.py:1326`），探针 E 的结果（尸体在 12 码外，计划后把第一拾取人的空格改成 0）：

```
free_for_all  计划 Owenheal（nearest，要陪走）→ skip "包满：换成 Owenfrost"；主力陪 Owenfrost 走，Owenfrost loot
master        计划 Owentank（master）→ skip "包满：尸体归 Owentank"，零调用
round robin   计划 Owenheal（owner，要陪走）→ skip "包满：尸体归 Owenheal"，零调用，主力没被派去陪走
```

group 和 round robin 走同一条路（`plan.corpse_owner`，`plan.py:414-426`，两者都返回 loot_owner）。计划时空格不够的人在 `plan.first_looter` 里直接跳过（`plan.py:395-398`）；自己那份不够时 `_task_skip(..., done=False)`（`runner.py:1355`），不转给别人。

bags_full 的改派（`_bags_full`，`:1703`）以前只对非任务物品走"给看得到 can、空格最多的人"，任务物品是给他本人腾格子再捡一次；腾格子删了以后任务物品也走这条路。探针 A：

```
留下 Linen Cloth（N4）              Owentank loot → Owenblade（13 格，rest）loot → Owenheal（之后的人）loot，结束 done
留下一件任务物品（只有 Owenheal 要）  同上：改派给了不要它的 Owenblade；Owenheal 是因为"需要"非空作为之后的人去的
```

被派去的人如果没接这个任务，他的拾取窗口里看不到这件物品，这一趟就白走（后果按 likely 算：伪世界不模拟按任务可见）。现在五个人的"需要"都非空，真正要它的人通常也会作为之后的人去，物品一般丢不了，浪费的是一次走路和一次 loot（Issue 3）。

## 3. "需要卖店"的开始和结束

`_vendor`（`runner.py:1359`）在四个地方被问：计划时的 full 尸体（`:993`）、换第一拾取人找不到有空格的人（`:1292`）、`_room` 放弃（`:1356`）、bags_full 没人能捡（`:1733`）。`_vendor_end`（`:1377`）在每份新记录上看有没有人够 `vendor["need"]`。开始和结束用同一个 `need` 和同一种 `_free_now`（记录的读数减去 loot+ 之后让他新拿的 id），所以只有读数真的变了才会开始或结束，不会每个 tick 来回。`need` 不同的两次放弃最多多一对开始 / 结束（提示在自己那份 1 格时挂上，有人有了 1 格就结束，之后第一拾取人要 2 格、都不够时再挂一次），每次都对应读数的真实变化。读不到的人既挡住开始，也不算结束；探针 B（四人 0 格、Owenheal 的读数 900 秒前、Owenlight 自己那份跳过）没有提示。

缺口是 off（Issue 2）。探针 C：

```
五人 0 格，一具尸体               需要卖店：五个人的空格都不够这次拾取（要 2 格；…）
改成 off，Owenheal 有了 8 格      status off，need_vendor 还是上面那句，没有结束行
改回 live 的下一份记录            不再需要卖店：Owenheal 8 格空
```

off 时 loot+ 不读记录（`test_off_is_zero_calls_and_no_reads` 断言读数为 0），所以不能靠读记录来结束，只能在变 off 时清掉提示，或在状态里不给它。

## 4. 只为清理存在的东西、旧日志

`lootplus/*.py`、`longmove/*.py` 里 `clear_plan`、`destroy_args`、`_clear_*`、`dry_counted`、`dry_reads`、`qlog`、`day_destroyed`、`skip_ids`、`purpose`、`BUSY_RE` 都没有引用了；`config.DEFAULTS` 里没有只给清理用的键；`bags.py` 剩下的函数都有调用方。控制台里 `destroy`、`plan_diff`、`LOOT_RULE`、`stats.dry_counted`、`config` 行的"清理"只在旧行带这些字段时出现。12-09 的归档（`lootplus-20261209-000025.jsonl`，81 行 `destroy`）和今天的现场日志各拷一份跑 check.js，0 行没有格式；`config`、`plan_diff` 不在 `LOOT_ONLY` 里，旧格式靠 check.js 的手写用例。

## 5. Z9 / Z13 和变异

`FixRound1b`（`test_runner.py:2043`）用 `World.can_stays`（`lootplus/tests/world.py:57`、`:173-175`）让 can 在 loot 之后一直亮，断言五人各一次、轮正常结束；sightings 来源时断言第一拾取人回"没东西"后轮当场结束。Z9、Z13 在 `mutations_run.py` 里都被杀（各 failures=1）。两张表都全量跑了：`mutations_run.py` 195 条全部被杀（分三段跑，驱动的步骤不变；"_send: the wait outside the lock"照旧以超时算被杀），`mutations.py` 143 条全部被杀。

我自己的 9 条（`mut_nd.py`）：

```
X1  _vendor：读不到的人算满                       存活
X2  _vendor：f >= need → f > need                存活
X3  _vendor_end：f >= need → f > need            存活
X4  _pick_first 找不到有空格的人时不问 _vendor     存活
X5  _room 放弃时不问 _vendor                      存活
X6  到尸体前的 owner 文字变成 FULL_WHY             存活
X8  bags_full 的改派可以选回包满的那个人            被杀
X10 NeverDestroy 不包 call_now_once               被杀
X12 提示已在时后来那一轮的汇总不带它               存活
```

`Space` 一组（`test_runner.py:807`）里提示真正出现的用例只走了计划时的 full 和 bags_full 两条路，空格数都离门槛很远，也没有"一人读不到"的用例（Issue 4）。

## 6. 合并

0f5e79d：`git merge-tree --write-tree 8eb39fb b14080a` 退出码 1，只有 `longmove/engine.py` 冲突，那棵树和 0f5e79d 只差冲突那两处。常量块保留 b14080a 的整个 W6a 常量（`SURFACE_LOG_YD` … `SWIM_QUIET`），后面接 lootplus-1b 的 `EXIT_HOWS`、`LOOT_SEEN_KEEP_S`；`_stop` 用 b14080a 的签名 `_stop(self, why, split=False, halt_at=None, air_from=None, floor=False)` 和 docstring，函数体保留 `self._halt_main(halt_at, air_from=..., floor=bool(halt_at) and floor)`，`if self.exit_req: self._lp_exit()` 在最前。和 commit 说明一致。

8d24529：`git merge-tree --write-tree 8d24529 lootplus-1b` 退出码 0，树 `3ac75b9e91103c0fd001cb28d54f63f031336dba`，没有冲突。两边都改过的六个文件（`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/engine.py`、`longmove/http.py`、`longmove/tests/test_http.py`）改的地方不重叠：main 是 W-D 的 `/plan` `would_stop`（`_danger_first_walk`、`main_walk`）、map flip、cast-bar 的 `lag_s`，lootplus-1b 是宿主和 loot+ 的格式。main 从 b14080a 以后没碰 `lootplus/`，合并后的 `lootplus/`、`docs/design-loot-plus-20261209.md` 和 lootplus-1b 一字不差，`lootplus/config.json` 的 `parts` 是 `{"loot": "live", "gear": "dryrun"}`。main 现在是 `"clear": "dryrun"`，主工作树的 `lootplus/` 没有本地改动，所以现场配置的 `parts.clear` 随合并走掉，符合确认的第三条。

不用手工解决。以后重做这次合并，必须保住：`lootplus/` 整个取 lootplus-1b 的（main 那份还是带清理的旧代码，272 条测试）；`longmove/engine.py` 里 main 的 `_danger_first_walk` / `main_walk` 和 `_with_danger_brief` 的 `would_stop`，同时保住 lootplus-1b 的 `EXIT_HOWS`、`LOOT_SEEN_KEEP_S`、`recent_loots` 和上面那种 `_stop`（`exit_req` 在 `_halt_main` 之前）；`renderer.js` 里 main 的 `map_flip`、`STAGE_ZH.map_flip`、`lag_s`，和 lootplus-1b 的 `need_vendor`、只在旧行显示的"清理"、`refused`；`check.js` 两边加的用例；`longmove/http.py` 的 would_stop 说明和 loot+ 的路由。

## 7. 测试和 check.js

`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，`TEMP` / `TMP` 指向私有目录 `%TEMP%\kiro-rvnd\tmp`（共享 `%TEMP%` 里有好几个 `longmove-notify-*`），六套逐个顺序跑：

```
            lootplus  longmove  collector  decide  common  route
3e5eab9     262       488       280        1203    160     16     全部 OK
3ac75b9e    262       498       282        1232    179     16     全部 OK
8d24529     272       489       282        1232    179     16     全部 OK（对照）
```

合并后的 longmove 498 = main 489 + lootplus-1b 自己的 9 条。check.js（日志是拷贝，不是 junction）：3e5eab9 上 12-09 的日志 186,105 条通过、0 失败（85,537 行真实日志，0 行没有格式），今天的日志 8,537 条通过、0 失败（3,509 行）；合并树上分别是 186,110 和 8,542，0 失败。

</details>

<details>
<summary>File map</summary>

- `lootplus/runner.py`：清理状态和步骤删除；`NeverDestroy`、`FORBIDDEN_TOOLS`、`_refused`；`_room` 改成换人 / 放弃 / 跳过；`_pick_first` 的 `switch`；`_vendor` / `_vendor_end`；`_bags_full` 任务物品也改派；汇总、状态、stats 的字段。
- `lootplus/plan.py`：`first_looter` 不选空格不够的人、`FULL_WHY` / `full`；`_task_head` 去掉 `clear` / `purpose`、带 `partial`；`summary_text` 去掉清理和可以卖、加需要卖店。
- `lootplus/bags.py`：只剩空格计算、`kept_kind`、背包 / 任务日志解析；`materials.json`、`bag_sizes.json` 删除。
- `lootplus/config.py`、`lootplus/config.json`：`parts.clear` 和清理键删除，`REMOVED_PARTS` / `REMOVED_KEYS` / `NEVER_DESTROY_RULE`；铁律上限只管蓝色拾取绑定的分配。
- `heal-guard-app/main.js`、`renderer/renderer.js`、`test/check.js`：`need_vendor` 进 `LOOT_ONLY` 和格式；清理只在旧行显示；`refused`；新旧用例。
- `lootplus/tests/*`：清理测试删除；`Space`、`FixRound1b`、`NeverDestroy` 三组；`World.can_stays`；两张变异表的清理条目换成 V1–V3、Z9、Z13 和"never destroy"几条。
- `lootplus/README.md`、`docs/design-loot-plus-20261209.md`：开头"设计变化"，5.3 重写，5.4 / 7.5 / 第 2 阶段标删除。
- 0f5e79d：合并 b14080a，`longmove/engine.py` 两处冲突。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff 8eb39fb..3e5eab9`（只看永不销毁：`0f5e79d..3e5eab9`）。探针和变异在 `%TEMP%\kiro-rvnd\probes\`（`p_nd.py` 的 A–E，`mut_nd.py`，分段驱动 `mutslice.py`），输出在 `%TEMP%\kiro-rvnd\out\`。审查期间没有调游戏服务器、MCP wow 工具、`events`，没碰 8771 / 8772；主工作树只读了 `logs/`（拷到临时目录），没有写，也没有动任何工作树。

</details>

VERDICT: APPROVED
