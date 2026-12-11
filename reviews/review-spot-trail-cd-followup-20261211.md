# 跟进审查：连通过滤收回到后退，追踪加标记和行过滤（8b47868..0c433c9）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-spotcd`，分支 spot-trail-cd，`git diff 8b47868 0c433c9` 的七个修复提交（425b86e、4b33b42、5366a54、d168007、a6305d8、25a137b、0c433c9），对照第一轮审查 `reviews/review-spot-trail-cd-20261211.md`（8b47868，NEEDS_CHANGES）和 Supervisor 接受的修复方案 msg_d3df9b7fd952。行号按 0c433c9。严重程度分 中 / 低 / 细节；把握程度分 confirmed / likely / possible。这是唯一的一轮跟进。

这七个提交把队友轨迹的连通过滤收回到后退（`realspots.choose` 只在 `retreat=True` 时判 `joined`），三个 approach 旧测试原样放回；事故测试的 Owenheal 改到日志算出的坡道位置；path_plan 的超时只改文档；追踪行加上守护的标记、只写有关的怪、上限改成 50 MB。第一轮的中 1 修好了：非后退的选点在整个 decide 测试里逐次和 301d393 的 `choose` 对比，74 次全同；12 个端到端场景在两棵树上的输出逐字节相同；后退仍然丢掉事故那个点。第一轮的四个低、三个细节都已处理。decide 1468、collector 318、common 179 全过，`mutations_spotcd` 122/122 杀死。

**Watch for:** 追踪的行过滤让远处（50 码外、没有标记）的怪在目标消失的那一轮整行不写，读的人看不出它是"还在记录里、只是目标没了"，还是"已经不在记录里"；盗贼和骑士的规则对盯着治疗的怪不看距离，这种怪也会让它们换目标（低，confirmed，探针）。`spot_path_check` 改配置文件就当场生效，打开前要把最坏等待交给 Supervisor 确认（低，confirmed）。其余是细节。

**Verdict**: APPROVED

## High-level view

连通过滤和 path_plan 兜底现在只属于后退（治疗 C3 安全点，法师 C2_survive、C3_walk_off 和"少退"）。治疗 C2_danger/approach、C4_heal/approach，法师 C4_step_in、C3_rescue/step_in、C5_wand/step_in，盗贼 C4_threat 的选点和站位日志与 301d393 相同，测试里逐次对比和自造场景的两棵树对比都没有差别。`trail_ways` 缓存只有后退会建、会读，每遍决策又是新的 Context，带不到 approach。

事故锚点 (-705.2, 533.9, -281.6) 和 07:05:14.92 的 pick 行对得上；新的事故测试在 301d393 副本上仍然失败（走去 (-678.0, 542.0, -286.3)），在新代码上通过。

path_plan 文档写的最坏等待算得对，开关默认关，只改文档可以接受。约 15 秒的"新开会话"不是开关带来的，没有这次查询，这一轮的动作也要付；开关真正多出来的是查询本身，最坏约 5 秒，失败时还让同一轮的动作重连。设置文件改了就重读，所以这些数字要现在交给 Supervisor，不能等有人打开开关时才说。

追踪读标记用守护自己的 `decide/marks.py` `read_all`，导入写在函数里：采集器启动不导入 decide，decide 坏了只在这一行加 `marks_error`，只读 `data/marks`，过期的按这一轮的 ts 去掉。这个依赖应该留着，不要复制一份。缺口是没有测试钉住"启动不导入 decide"，以及标记文件正被替换时被静默跳过。

`attacking` 是记录从同一份 look 的目标算出来的，目标没了它也没了，在行过滤里不起额外作用。所以远处的怪目标闪掉的那一轮，只有标记能让它留在追踪里。闪烁本身看得出来，看不出的是它当时还在不在记录里。

读脚本的改名竞态、控制台的寻路长度、40.9 码的文案都改好了。被删掉的变异行"c2 every walk, not only retreats"确实等价，单独跑也活下来。

<details>
<summary>Issues (6)</summary>

1. **远处怪闪烁时整行不写**（低，confirmed）— `collector/mobtrace.py:104` 对 50 码外、没有标记、这一轮没有目标的怪不写行，只加 `far_mobs`；`decide/trees/rogue.py:407`、`decide/trees/paladin.py:395` 对盯着治疗的怪没有距离限制。修法：一只怪写过行之后 10 秒内照写（`Trace` 记 `{id: 上次写行的 ts}`），或把没写的怪的 id 列出来。
2. **打开 `spot_path_check` 之前**（低，confirmed）— 设置改了就生效（`decide/settings.py:15`），查询最坏约 5 秒，因传输错误失败时同一轮的动作还要重建会话（`decide/execute.py:727`、`_call`）。修法：本批不改代码；打开前由 Supervisor 确认这些数字，打开时同时给这次调用加整次墙钟上限，或先看 `decide_ms_max`。
3. **标记文件正被替换时静默跳过**（细节，confirmed）— `decide/marks.py:82-84` 三次 PermissionError 后返回 None，`:103` 直接跳过，不进 `problems`，追踪行既没有那个守护的标记也没有 `marks_error`；每个忙的文件让采集器这一轮多等约 60 毫秒（探针：五个都忙 307 毫秒）。修法：`problems` 给了时记一条 "busy"。
4. **"启动不导入 decide"没有测试**（细节，confirmed）— 把 `collector/mobtrace.py:60` 的导入挪到文件顶上，现有测试和变异都发现不了，那时 decide 一出错采集器就起不来。修法：子进程里 `import collector.runner` 后断言 `decide` 不在 `sys.modules`，或加一行变异。
5. **path_plan 文档字符串有歧义**（细节，confirmed）— `decide/execute.py:709` 的"how long the round can wait is at PATH_TIMEOUT_S"容易读成"最多等 PATH_TIMEOUT_S"。修法：改成"见 PATH_TIMEOUT_S 上面的说明"。
6. **行过滤里的 `attacking` 条件多余**（细节，confirmed）— `collector/record.py:238` 的 `attacking` 由同一个目标算出，`collector/mobtrace.py:104` 的这一项从不单独留下一行；变异行"d5 attacking does not keep a far mob"只被记录产生不了的手造行（有 attacking、没有目标）杀死。修法：去掉这一项和那行变异，或注明只是防御性写法。

</details>

## 部署说明

分支以 301d393 为祖先，可以快进到 live。本批不碰 live 里本地改过的 `common/config.json`、`lootplus/config.json`；`decide/config.json` 给 Owenheal、Owenfrost 各加一个 `"spot_path_check": false`，live 的这个文件没有本地改动。

采集器要重启（`collector/runner.py`、新的 `collector/mobtrace.py`：追踪和标记）。common 不用重启，`common/` 在 301d393..0c433c9 没有改动。守护里 Owenheal、Owenfrost 必须重启（后退过滤在 `realspots.py`、`healer.py`、`mage.py`，path_plan 在 `execute.py`、`context.py`）；另外三个加载的改动文件不改变它们的行为（盗贼的 `tank_spot` 和 301d393 相同），可以不重启，一起重启能让五个进程是同一版代码。`decide/config.json` 改了会重读，不用为它重启。控制台只改了 `renderer/renderer.js`，重新加载窗口即可，不用重启应用。`scripts/mobtrace.py` 手动运行。以后改了 `decide/marks.py`，采集器要重启才会用上。重启放在脱战时做，采集器重启那几秒快照不更新。

<details>
<summary>Details</summary>

## 只在后退时过滤：approach / step-in / C4_threat 和 301d393 逐项相同

`choose`（`decide/trees/realspots.py:280`）只在两处看 `retreat`：`:292-295` 的 `if not bad and retreat:` 才判 `joined`、才往 `held` 里放；`:319` 才写 `way_yd`。path_plan 的条件（`:303`）要 `held` 非空。`retreat` 为假时，剩下的代码和 301d393 的 `choose` 相同，也不读写 `c.flags`。传 `retreat=True` 的只有治疗 `safe_candidates`（`healer.py:664`）和法师 `save_point`（`mage.py:533`，用于 C2_survive `:871`、C3_walk_off `:918`、"少退" `:1044`）；approach（`healer.py:299`）、step-in（`mage.py:590`）、`c4_los`（`mage.py:1236`）、盗贼靠向坦克（`rogue.py:198`）都不传。

三种对比都在私有 TEMP 里做（confirmed）：

```
1. 整个 decide 测试（1468 个）跑新代码，每次非后退的 choose 再交给 301d393 的 choose（从 git archive 副本加载，
   spotlog / shared 两边相同）算一遍：
   非后退 74 次（approach_spot 47、step_in_spot 12、c4_los 9、tank_spot 4、其他 2），不同 0 次；
   其中 48 次选中队友轨迹点，7 次那个点后退会删掉；后退 185 次。
2. 同样的 12 个场景分别在 301d393 副本和 worktree 上跑，动作、规则、站位日志（去掉时间）写成 JSON：
   两份 15269 字节，哈希相同。场景：治疗 C4_heal/approach 和 C2_danger/approach（test_5 的旧轨迹、接不上的轨迹各一），
   test_party S5IdleMobs 的治疗和法师，法师 C5_wand/step_in（两种）、C4_step_in、C3_rescue/step_in（轨迹接不上），
   盗贼 C4_threat（坦克的一个轨迹点比坦克站的位置近、接不上；原测试）。
   10 个场景选中的点后退会删掉（9 个 not_joined、1 个 detour），另外 2 个是原测试，作对照。
3. 同一个 Context 先跑后退（建了 trail_ways；开关开着时还问了一次 path_plan），再跑非后退：结果和旧 choose 相同。
```

第二遍决策用新的 Context（`decide/runner.py:304`、`:431`）；`realspots` 不写 memory，执行器里的 path_plan 缓存和限频只有 `path_check` 用。

`git diff 301d393 HEAD -- decide/tests/test_party.py` 是空的，`test_healer.py:895` 的轨迹和 301d393 相同；测试里相对 301d393 还改着的轨迹只剩后退的三个（`test_healer.py:348`、`test_mage.py:653`、`:733`），第一轮已经认可。新的 `ApproachNotFiltered`（`test_spot_trails.py:380`）每个场景同时断言"approach 走过去了"和"同一个点后退会删掉"，过滤再漏进 approach 时它一定失败。第一轮说的"member 点不判"已经无关：后退的来源只有自己的和队友的轨迹（`RS.RETREAT`）。

## path_plan 的等待：哪些算在开关头上

按 `collector/mcp.py` 核对，文档的数字没错（confirmed）。服务器完全不回时读取 1 秒超时，`path_plan` 用 `keep_on_timeout=True`（`decide/execute.py:727`），会话保留。保留的连接上发送 + 读取约 2 秒；空闲 4 秒以上要重开时，连接、TLS 握手、发送、读取约 4 秒；只有发送时连接被重置（`STALE_SEND`，`mcp.py:62`）才换新连接重发一次（`:295`），约 5 秒。没有会话时，`mcp.Client` 先用 2.5 秒（`mcp.py:57`）做 initialize（新连接，4 个操作）和通知（2 个操作），最多约 15 秒，然后才换成 1 秒。

约 15 秒那部分不该算在开关头上：会话是之前失败的调用丢掉的，不问 path_plan，这一轮的动作照样先建会话。开关多出来的是查询本身（通常约 100 毫秒，最坏约 5 秒，慢慢回字节的服务器不受限）；查询因为传输错误失败时还会丢掉会话（`execute.py` 的 `_call`），同一轮的动作要先重建，这和其他调用失败时一样。

`decide/settings.py:15` 写着设置文件改了就重读、不用重启，打开开关就是改一行配置，当场生效。所以这段等待要随这份审查交给 Supervisor，打开前确认；要打开，最好同时给这一次调用加整次墙钟上限，或先看每分钟统计里的 `decide_ms_max`（查询的等待算在决策时间里）。最需要快的法师低血量 C2_survive 正是会问的规则之一。

## 追踪里的标记：采集器读 decide/marks.py

`collector/mobtrace.py:55-70` 在函数里 `from decide import marks`。`decide/__init__.py` 只有说明文字，`decide/marks.py` 只导入标准库和采集器早已加载的 `collector.snapshot`，没有循环，导入时不读文件。探针（confirmed）：`import collector.runner` 之后 `sys.modules` 里没有 decide，第一行战斗轮写完才有 `decide.marks`；让 `decide.marks` 导入失败，这一行照样写成，带 `marks_error: "ModuleNotFoundError: ..."`，`Trace.error` 仍是 None。`read_all` 抛错、单个文件坏掉各有测试（`collector/tests/test_mobtrace.py:232`、`:239`、`:327`），`decide/marks.py` 改出语法错误时也只是 `marks_error`。控制台以项目根目录为 cwd 用 `-m collector` 启动采集器，decide 能导入。

`collector/runner.py:214` 传的是快照旁边的 `data/marks`，`read_all` 只读这一个目录，不读 `marks-dry`（测试 `:202`、`:314`，变异 d4）。过期按这一轮的 ts 判断（`mobtrace.py:49`），到期时间正好等于 ts 的也去掉（探针）。

依赖方向：保留比复制好。追踪要回答的是"守护眼里这只怪有没有标记"，用守护自己的 `read_all`（同样的种类、最晚到期优先、过期丢掉）才对得上；复制一份，以后改了守护的合并规则，追踪会悄悄不一样。decide 本来就依赖 collector（`snapshot`、`mcp`），这边是懒加载，出错只影响一个字段。

两个缺口（细节，confirmed）。一是"启动不导入 decide"只靠代码写法，没有测试：把导入挪到文件顶上，所有测试和变异照过，而那时 decide 里一个错误就会让采集器起不来。二是 `decide/marks.py:82-84` 遇到 PermissionError（Windows 上文件正被替换）重试三次共约 60 毫秒，仍失败就返回 None，`:103` 跳过，也不记进 `problems`：那一行既没有这个守护的标记，也没有 `marks_error`，读的人会以为没有标记。探针里五个文件都忙时采集器这一轮多等 307 毫秒；文件是整个替换的，实际很少遇到。

## 追踪的行过滤：远处的闪烁

过滤在 `collector/mobtrace.py:104`：有目标、`attacking`、有标记、或 `near_party`（看到它的人报的距离或队员的位置 ≤ 50 码，`:77`）。`fight_round`（`:43`）仍按记录里所有的怪判断（测试 `:172`）。

`attacking` 是在目标之后、从目标算出来的：`collector/record.py:238` 是 `"attacking": member_of.get(target["id"]) if target else None`，和目标出自同一份 look（`nearest` 那个人的）。目标一闪掉，`attacking` 同时变成 None，过滤里这一项从不单独留下一行（细节）。闪烁那一轮，一只怪能留在追踪里只靠标记或 50 码。

盗贼 `protect_plan`（`rogue.py:407`）和骑士 `rescue_target`（`paladin.py:395`）对盯着治疗、有位置的怪都不看距离，记录里有 100 码内的怪，所以 50 码外盯着治疗的怪（远处的施法怪、跑回去的怪、治疗后撤时）也会让它们换目标。探针（confirmed）：

```
seq 1  M1 70 码外，目标 Owenheal            -> 有行
seq 2  M1 70 码外，目标没了                 -> 没有行，far_mobs 1
seq 3  M1 70 码外，目标 Owenheal            -> 有行
seq 4  M1 40 码外，目标没了                 -> 有行，target=- *
脚本：00:16:42.00  (not in this round's line)
```

闪烁本身还看得出来（有行、没行、有行），`far_mobs` 也多了 1。缺的是那一轮的 `pos`、`seen_by`、`nearest`：分不清是"还在记录里、目标闪掉"（看它的人换了，或 look 没给目标），还是"整个从记录里掉了"（超出范围、谁都看不到）。两种的修法不同，前者在记录合并，后者在 look 范围（低）。最省事的修法是让 `Trace` 记住每只怪上次写行的 ts，10 秒内照写，一行只多几只怪。

上限 50 MB 加一份旧文件（`mobtrace.py:39`）。按 README 的样本（一行平均 0.86 KB、约 2.9 MB / 战斗小时）能留约 17–34 小时战斗，一大群都在 50 码内时约 2.2–4.5 小时。

## 读脚本、控制台和被删的变异行

`scripts/mobtrace.py:59-91` 读当前文件之前和读完 `.1` 之后各看一次 `.1` 的 (inode, 大小, 修改时间)，变了就重读，最多三次，`(ts, seq)` 重复的只留一份。改名无论发生在哪一步，`.1` 都会变，触发重读，不漏文件。控制台 `renderer.js:594-598` 在 `path_check.ok` 且有 `total_yd` 时只显示"（寻路 45 码）"，`realspots.py:319` 也不再给这种点写 `way_yd`，`check.js:784`、`:791`、`:795` 覆盖三种情况。

去掉的变异行"c2 every walk, not only retreats"（删掉 `realspots.py:303` 的 `and retreat`）是等价的：`held` 只在 `:292` 的 `retreat` 分支里追加，`retreat` 为假时 `held` 一定是空的，条件照样不成立。用同一个框架单独跑这一行，测试换成 test_spot_trails、test_healer、test_mage、test_party、test_rogue 五个完整文件：基线通过，SURVIVED。以后谁让非后退也往 `held` 里放点，"c1r every walk filtered"那一行会先抓住。

## 验证

所有进程一次一个、Idle 优先级、`PYTHONDONTWRITEBYTECODE=1`，TEMP/TMP 指向 `C:\Users\Administrator\AppData\Local\Temp\rv_spotcd2\` 下的私有目录，每次跑完删除；301d393 用 `git archive` 解到同一个目录。

- `python -m unittest discover -s decide/tests -t .`：1468 OK（130 s）。
- `python -m unittest discover -s collector/tests -t .`：318 OK。
- `python -m unittest discover -s common/tests -t .`：179 OK。
- `python decide/tests/mutations_spotcd.py`：基线通过，122/122 杀死，副本里 `__pycache__` 0 个（145 s）。
- `node heal-guard-app/test/check.js`：702 通过，3 个失败都是 worktree 没有 `logs/`，和已知一致。
- 新的 `test_spot_trails.Incident` 放进 301d393 副本：`test_the_walk_off_no_longer_goes_to_the_lower_path` 失败（走去 [-678.0, 542.0, -286.3]），锚点测试通过；在 worktree 上 8 个全过。复制的日志里 07:05:14.92 的 pick 行是 `yd_now` 14.6、`yd_from_spot` 28.8。
- 探针（脚本都在私有 TEMP）：整个 decide 测试中非后退 `choose` 的新旧对比；12 个场景的两棵树对比；同一 Context 先后退后 approach；c2 那一行变异单独跑；追踪的导入、导入失败、标记合并、远处闪烁、标记文件忙。
- worktree 的 `git status --short --ignored` 是空的，没有新的 `__pycache__`。

</details>

<details>
<summary>File map</summary>

- `decide/trees/realspots.py`：`choose` 只在 `retreat` 时判 `joined`、写 `way_yd`，寻路采用的点不写 `way_yd`；文档改成"只用于后退"、40.9 码。
- `decide/tests/test_healer.py`、`decide/tests/test_party.py`：三个 approach 测试的轨迹回到 301d393。
- `decide/tests/test_spot_trails.py`：事故锚点、锚点测试、`ApproachNotFiltered`、寻路采用的点没有 `way_yd`。
- `decide/execute.py`、`decide/README.md`：`PATH_TIMEOUT_S` 是每个套接字操作的超时，列出最坏等待。
- `collector/mobtrace.py`：每只怪的 `marks`、`marks_error`，行过滤（`NEAR_YD`、`far_mobs`），上限 50 MB。
- `collector/runner.py`：`Trace` 带上快照旁边的 `data/marks`。
- `collector/tests/test_mobtrace.py`：标记、行过滤、上限、读脚本改名的测试。
- `scripts/mobtrace.py`：先读当前文件、重读、去重，显示标记，"(not in this round's line)"。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：寻路采用的点只显示寻路长度。
- `collector/README.md`、`决策树/通用-决策流程.md`：文档。
- `decide/tests/mutations_spotcd.py`：c1r、d4、d5、d6、c6 各行，去掉等价的 c2 一行，共 122 行。

完整 diff：`git diff 8b47868 0c433c9`；本批相对 live：`git diff 301d393 0c433c9`。

</details>

发现：
- 低：远处（50 码外、无标记）的怪目标闪掉的那一轮整行不写，看不出它当时在不在记录里 — `collector/mobtrace.py:104`；`decide/trees/rogue.py:407`、`decide/trees/paladin.py:395`
- 低：`spot_path_check` 改配置即生效，打开前要 Supervisor 确认最坏等待 — `decide/settings.py:15`、`decide/execute.py:129-144`、`:727`
- 细节：标记文件正被替换时静默跳过 — `decide/marks.py:82-84`、`:103`
- 细节："采集器启动不导入 decide"没有测试 — `collector/mobtrace.py:60`
- 细节：path_plan 文档字符串有歧义 — `decide/execute.py:709`
- 细节：行过滤里的 `attacking` 条件多余 — `collector/mobtrace.py:104`、`collector/record.py:238`

VERDICT: APPROVED
