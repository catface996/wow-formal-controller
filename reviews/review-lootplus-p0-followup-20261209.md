# loot+ 第 0 阶段修改轮复审：控制台格式、记录契约、party_items.json 写入、8771 查 Host（719c7a9..b64ff10）

这一轮按上一轮报告 `review-lootplus-p0-20261209.md`（2 中、8 低）改了采集器、控制台和 README。10 条都修好了，修改没有带进新的高或中等问题。我用了五种办法核对：用真实日志和新采集器生成的 24 行日志分别跑 `check.js`；用 1345a3a、719c7a9、b64ff10 三个版本跑同一个 5 人 45 轮的差分场景；让另一个进程真的占着文件，对比新旧两版 `snapshot.write`；在桌面上 7 个项目里 grep 所有访问 8771 的地方；最后跑了 28 个 Python 变异和 6 个 JS 变异。`snapshot.write` 的改动只去掉了最后一次失败之后的睡眠：尝试的次数和时刻都和以前一样，"先写临时文件再改名"也没变。

Watch for：`snapshot.write` 的默认 6 次重试现在没有任何测试管着（低，confirmed：把默认改成 1 次，collector、common、decide、longmove 四套测试全过；这一轮换掉了唯一一个让默认重试碰上 PermissionError 的测试）；任务日志、装备、技能三种读数碰上后端的 "Too many open files" 或 502 时，按"回了错误"等满一个周期，技能就是 6 小时（低，confirmed；今天 9 小时的 `collector.jsonl` 里退避开始了 22 次）。

**Verdict**: APPROVED

## High-level view

上一轮的两条中等都修了。控制台给 `items_error` 和 `items … recovered` 两种行加了自己的分支，统计行、设置行、启动行也显示新开关和新计数。`loot_window_s` 大于 0 时，每份记录的每个队员都有 `corpse_view` 和 `look_full`；为 0 时一个都没有，黄金文件不用动。8 条低也都改了。设计文档那一半（交替规则、死掉的 NPC、记录契约、按修改时间截请求）写在 `lootplus-design` 分支 7b56ab9 的设计 12.5 里，不在这次 diff 里。

`snapshot.write` 改动前后，尝试的次数、时刻和成败都一样，差别只是全部失败时早 0.18 秒返回。用默认 6 次的调用方（snapshot.json、模块 2 的守护文件、守护的输出、标记和交易文件）都不会在失败后马上重写。今天的真实日志里一次写失败都没有。剩下的缺口是默认重试次数没有测试。

8771 现在只回 Host 是 `127.0.0.1:<端口>` 或 `localhost:<端口>` 的请求。控制台的视野缓存窗口、页面里的相对请求、longmove 的 `Live`、经 `Live` 读接口的 loot+ 第一阶段、文档里给 Agent 的 curl，用的都是 `127.0.0.1:<端口>`。7 个项目里没有用计算机名或局域网地址访问 8771 的地方。

控制台：真实日志 27,878 行都能格式化，但里面还没有新格式的行；新采集器生成的 24 行也都通过，没有 `undefined`，恢复显示成普通事件。

四个开关全关时，记录、每人每轮的调用、视野缓存都和 1345a3a 相同。`loot_window_s` 为 90 时，记录去掉四个窗口键后和 1345a3a 相同；和 719c7a9 比，只多了窗口外的 `corpse_view: false` 和每轮的 `look_full`。

新读数没发出去或超时的，`min(周期, 60)` 秒后再试；回了错误的等一个周期，后端过载的错误也算在"回了错误"里。

<details>
<summary>Issues (2)</summary>

1. **`snapshot.write` 的默认重试没有测试**（低，confirmed）：`collector/snapshot.py:17`、`collector/tests/test_party_items.py:509-519`。新测试只测 `tries=1` 和 `tries=3`；719c7a9 的 `test_temp_file_and_rename_retried_while_the_file_is_held`（当时的 `test_party_items.py:389`）是唯一一个让默认重试碰上 PermissionError 的测试，这一轮换成了 `tries=1` 的版本。场景：以后有人把默认改小，或者给 `runner.py:835` 写 snapshot.json 的调用也传了 `tries=1`，守护、模块 2 正开着 snapshot.json 时，这一轮的记录就写不进去（读的一方多用一轮旧记录），没有测试会发现。改法：在这个测试里加默认的情况（6 次尝试，睡 0.03、0.06、0.09、0.12、0.15），再断言写 snapshot.json 的那次调用用的是默认次数。
2. **后端过载的错误也等满一个周期**（低，confirmed）：`collector/runner.py:597-605`。只有 `reply is None` 才进 `items_lost`；"Too many open files" 是 `ToolError`（`collector/mcp.py:390-391`），502 是 `HTTPError`（`read_one` 的通用分支），回复都是 `{"_error": …}`，按整周期再试：`skills_s` 21600 就是 6 小时，`equip_s` 1800 是 30 分钟。场景：采集刚启动，技能读数正好赶上一阵 "Too many open files"，这个人的 `skills` 一节 6 小时都是 `{t: null, err_t, error}`。设计 12.5 第 6 条写的是"回了错误或回复不能用，等一个周期"，字面上包括这种情况，所以可改可不改；要改的话，把匹配 `BACKOFF_ERRORS`（`runner.py:155`）的错误也按 `min(周期, ITEMS_LOST_S)` 算（退避期间额外读取本来就压着，退避结束后很快就会重读）。

</details>

<details>
<summary>Details</summary>

## 上一轮 10 条逐条核对

1. **控制台新行显示成"读取失败：undefined"（中）**：修好。`renderer.js:244-247` 在通用成员分支前加了两个分支，`EXTRA_ZH`（`:178`）补了 `qlog` / `equip` / `skills`，`ITEMS_ZH`（`:182`）按工具名翻译，`lootplusTun`（`:184-193`）给启动行和设置行加四个开关，`lootplusSummary`（`:196-202`）给统计行加 `items` 和 `loot_window`。`check.js:307-358` 补了这些用例，还有视野缓存窗口的 URL。核对见下面"控制台"一节。
2. **窗口外的记录没有 `corpse_view`（中）**：修好。`runner.py:796-803`：`loot_window_s` 大于 0 时每份记录给每人 `setdefault("corpse_view", False)`，再写 `look_full`；为 0 时什么都不加。`Contract` 测试（`test_loot_window.py:475`）和 `WindowOn` 测试都断言了；变异 N01（去掉 setdefault）、N02（`loot_window_s` 为 0 也加）都被发现。设计那边，lootplus-design 7b56ab9 的 12.5 第 3 条写明"没有 `corpse_view` 键只表示旧版本采集器或 `loot_window_s` 为 0"。
3. **`party_items.json` 被占着时每轮多 0.635 秒（低）**：修好。`write_items`（`runner.py:616-630`）用 `tries=1`，失败后 30 秒（`ITEMS_HOLD_S`）内不再试。我用上一轮的 `held.py` 重量了一遍：719c7a9 每轮 0.635 秒，b64ff10 每轮 1–3 ms；40 轮里只试了两次（第 1001 秒和第 1031 秒），snapshot.json 每轮都写了。
4. **文件里没有 `err_t` / `error`（低）**：修好。`items_failed`（`runner.py:578-583`）保留上次的读数和 `t`，另加 `err_t` / `error`；从没读成功过的一节是 `{t: null, err_t, error}`；包裹读数失败也走这里（`:429`）；`view` 对 `t` 为 null 的一节给 `age_s: null`（`party_items.py:125`）。变异 N13–N16、N27 都被发现。
5. **没发出去或超时的读数要等满一个周期（低）**：修好，只管没发出去和超时这两种（回了错误的见 Issues 第 2 条）。`learn_items` 在 `reply is None` 时记进 `items_lost`，`items_due` 对这种读数按 `min(周期, 60)` 算（`runner.py:564`），日志行的 `again_s` 也跟着变；之后回了错误或读成功就从 `items_lost` 里拿掉。变异 N07–N12 都被发现。
6. **README 说读失败时 look 不受影响（低）**：修好。`collector/README.md:314-318` 分开写了"回了错误"和"没发出去 / 超时"两种，写明超时那一轮这个人整轮算超时，耗时数据也写进去了。
7. **记录里没有这一轮谁的 look 满 40（低）**：修好。`full_look`（`runner.py:184-188`）给每人的 `look_full`，带不带 `alive` 都算，第一次满 40 的那一轮就是 true。变异 N03、N04 都被发现。
8. **请求的 120 秒从第一次读到算起（低）**：修好。`corpse_request` 存文件的 `st_mtime_ns`（`runner.py:487-488`），上限是修改时间 + 120 秒（`:492`）；采集器重启后再读同一个文件，不会重新多给 120 秒。变异 N05（改回第一次读到的那一轮）被 `test_a_request_read_late_counts_from_its_mtime`（`test_loot_window.py:262`）发现。交替规则和死掉的 NPC 写进了 lootplus-design 7b56ab9 的设计 12.5 第 1、2 条。
9. **读请求时碰上替换的路径没有测试（低）**：修好。`test_a_request_caught_mid_replace_keeps_the_last_one`（`test_loot_window.py:281`）。上一轮存活的 M30（这次的 N06）现在被发现，另一个存活的 M25（这次的 N28，`sent` 把还在读的人也算进去）被新的 `Contract.test_a_member_still_reading_is_no_corpse_look` 发现。
10. **8771 不查 Host（低）**：修好，见下面"8771 的 Host 检查"一节。

## snapshot.write：只少了最后一次失败之后的睡眠

改动只有 `snapshot.py:30-31` 一处：`if i + 1 < tries` 才睡。我让一个子进程用 Python 的 `open()`（不带 FILE_SHARE_DELETE，和守护、模块 2 读文件的方式一样）真的占着目标文件，占不同的时长，看新旧两版各发生了什么（`%TEMP%\2\lp0-followup\hold_real.py`）：

```
占用 ms  版本  写进去  返回用时 s  尝试次数  尝试时刻 s
100      旧    是      0.183       4         0, .031, .092, .183
100      新    是      0.185       4         0, .032, .093, .184
420      旧    是      0.455       6         0, .031, .092, .183, .304, .455
420      新    是      0.455       6         0, .031, .092, .183, .304, .454
480      旧    否      0.636       6         0, .031, .092, .183, .304, .455
480      新    否      0.456       6         0, .032, .092, .184, .304, .455
700      旧    否      0.636       6         (同上)
700      新    否      0.456       6         (同上)
```

两版的尝试次数、尝试时刻、成败都一样。写不进去时，目标文件还是上一份完整的内容，临时文件都删了，读的一方不会读到半个文件。以前最后那 0.18 秒睡完以后不再尝试，所以去掉它不会多出写失败。

用默认 6 次的调用方有这几个：采集器写 snapshot.json（`runner.py:835`）、模块 2 写守护文件（`common/runner.py:117`）、守护写自己的输出（`decide/runner.py:327`）、标记（`decide/marks.py:70`）、交易（`decide/trade.py:81`）。传 `tries=1` 的只有 `party_items.json`（`runner.py:624`）。这些调用方在写失败后都不会马上再写同一个文件：采集器下一轮在 1 秒后，模块 2 一轮给每个守护写一次，守护每一轮写一次。早 0.18 秒返回，只是让下一轮按时开始。

重试是为了真实存在的情况。这个模块在 cebc6a2（2026-12-05 的基线）时就有了，模块注释写着："Windows: replacing a file another process has open fails (PermissionError) …The writer retries"，说的是读的一方正好开着文件的那几毫秒。今天的 `collector.jsonl`（00:00–09:00，539 条统计、32,261 轮）里 `write_failed` 全是 0，`common.jsonl` 也是 0：0.45 秒的重试窗口一直够用，被去掉的那段睡眠今天一次都没有发生，这个改动不会让那种情况变多。

缺口是测试（Issues 第 1 条）。把默认改成 `tries=1`（变异 N23），collector 的 279 个、common 的 160 个、decide 的 1,133 个、longmove 的 326 个测试全过。

## 8771 的 Host 检查和它的调用方

`_host_ok`（`sightings_http.py:175-181`）拿 Host 头和 `127.0.0.1:<实际端口>`、`localhost:<实际端口>` 逐字比较；`do_GET` 在分派任何路径之前先查（`:185-186`），不对就回 403 `{"error": "unexpected Host"}`，写法和 8772（`longmove/http.py:149`）一样。`HostHeader` 测试（`test_sightings.py:886`）把 14 个路径和 8 种错误的 Host（别的域名、端口不对、没有端口、`localhost:<端口>.evil.example`、`[::1]`、空、没有 Host 头）都试过一遍。变异 N24（不查）、N25（不管端口）、N26（只比前缀）都被发现。

线上的调用方和它们发出的 Host：

```
控制台视野缓存窗口  heal-guard-app/main.js:584-598           loadURL("http://127.0.0.1:<port>/")   Host 127.0.0.1:<port>
视野缓存页面        collector/sightings.html:114             fetch(相对路径)                      同源，同上
longmove Live       longmove/live.py:60, :408, :550          urllib "http://127.0.0.1:<port>"      Host 127.0.0.1:<port>
loot+ 第一阶段      wow-lootplus-run lootplus/runner.py:790  经 Live._get                          同上
子 agent / Agent    common/README.md:116、sightings_http.py:30  curl http://127.0.0.1:8771/…       同上
```

`decide/`、`common/`、`scripts/` 的代码里没有访问 8771 的地方；控制台的 main.js 也不从 HTTP 读采集器，只读文件。我在 orca、wow、wow-lootplus、wow-lootplus-core、wow-lootplus-run、wow-formal-control、onto-mcp 里 grep 了所有带 `:8771` 的地址（不含 node_modules 和日志），全是 `127.0.0.1:8771`。会被拒的只有：不带端口的 `127.0.0.1`、`[::1]:8771`（服务本来也不听 IPv6）、解析到 127.0.0.1 的别的域名。计算机名和局域网 IP 本来就连不上，因为服务只绑 127.0.0.1。`HostHeader.test_the_consoles_window_and_longmoves_live_are_answered` 用 urllib 和 `live.Live._get` 实际请求过一遍。

## 控制台：真实日志和新采集器的日志行

在副本里给 `heal-guard-app\node_modules` 和 `logs` 建了指向主工作树的 junction，跑完已删。真实日志：57,531 passed、0 failed（27,878 行，0 行没有格式）。真实的 `collector.jsonl` 里还没有一行 `items_error`、`recovered`、`loot_window_s`、`qlog`，所以真实日志只能说明旧行没被改坏。

新行我用 b64ff10 的采集器在假世界里生成（`gen_lines2.py`）：先全关跑两轮（启动行、统计行），再把四个开关打开，制造任务日志回错误、"Too many open files"、技能超时、包裹读不到、`party_items.json` 被占，然后恢复，最后再改一次设置，一共 24 行。把它们放进副本的 `logs/collector.jsonl` 跑 `check.js`：526 passed、0 failed、0 行没有格式。控制台上显示成这样（节选）：

```
[启动] …包裹每人每 60 秒看一次（≤ 4 格提醒），尸体窗口关，不读任务日志，不读装备，不读技能
[设置] …尸体窗口 90 秒（原来关），任务日志每 600 秒（原来不读），装备每 1800 秒（原来不读），技能每 21600 秒（原来不读）
[队员物品|fail|非关键] Owenheal 读不了任务日志：quest_log: server busy（600 秒后再试，沿用上次的读数）
[队员物品|fail|非关键] Owenblade 读不了技能：timeout: no reply within 2 s（60 秒后再试，沿用上次的读数）
[退避] …采集的额外读取（status、宽视野、只看 NPC 的 look、包裹、任务日志、装备、技能）放慢到每 3 秒一次…：Owenfrost qlog 出错：…
[队员物品|event|非关键] Owenheal 又能读任务日志了
[统计] …看包裹 10 次（失败 2），读任务日志 / 装备 / 技能 18 次（失败 3），party_items.json 写入失败 1 次（文件被别的程序占着，30 秒后再试），尸体窗口开了 3 轮（…）…
```

恢复是普通事件，不进"错误"；`items_error` 也不算关键事件，和 README 写的一致。JS 变异 6 个（去掉恢复分支、把 `items_error` 改成关键事件、`EXTRA_ZH` 少 `qlog`、旧设置行缺键不当作关、统计行不显示 `items`、启动行不显示开关）都被 `check.js` 发现。

## 开关全关和窗口开着：和 1345a3a、719c7a9 对比

用上一轮的差分场景 `diff_run.py`：5 人、45 轮、`sightings_port` 8999、`quest_look_s` 2、`bags_s` 60、`status_s` 2，中间有 status 回 "Too many open files"（触发退避）、一次 look 失败、第二场战斗、请求文件。

四个开关全关时，b64ff10 和 1345a3a 的 45 份记录（去掉时间）、每人每轮的调用（连参数和顺序）、视野缓存都相同，没有一份记录带 `corpse_view` 或 `look_full`。日志只是统计行多 `loot_window_s` / `quests_s` / `equip_s` / `skills_s` 四个键，目录里多一个 `party_items.json`，和上一轮看到的一样。黄金文件测试（`WindowOff.test_the_record_is_byte_for_byte_as_before`）照样通过。

`loot_window_s` 90：窗口开的轮和上一轮一样是 6–15、17–22、27–44。记录去掉 `corpses`、`loot_window` 和每人的 `corpse_view`、`look_full` 后，和 1345a3a 相同；调用除了 `alive` 也相同；视野缓存相同。每份记录的每个队员都有这两个键，`corpse_view` 为 true 的只出现在窗口轮。和 719c7a9 比，记录只多了窗口外的 `corpse_view: false` 和 `look_full`，调用完全相同。

三种新读数打开、窗口关着时，记录和 1345a3a 只差退避里的 `slowed` 多了三项（上一轮已经认可）；和 719c7a9 的记录、调用完全相同。

## 新读数失败后的重试：回了错误的仍等一个周期

`learn_items`（`runner.py:585-614`）把失败分成两种：`reply is None`（没发出去、前面的调用断了会话、连不上、超时）进 `items_lost`，`min(周期, 60)` 秒后再试；其余的（回复是 `{"_error": …}` 或者不是工具给的那个列表）按整周期。后端过载的错误落在第二种里，生成的日志里正好有一行"Owenfrost 读不了任务日志：…Too many open files…（600 秒后再试…）"。

这种错误不少见：今天 9 小时的 `collector.jsonl` 里退避开始了 22 次，触发它们的调用有 look、status、只看 NPC 的 look。技能读数一个人 6 小时才一次，赶上的概率不大，但一旦赶上，这个人的武器技能就有 6 小时是空的或者旧的（第三阶段主拾取分装备要用）。设计 12.5 第 6 条把"回了错误"写成等一个周期，所以这是可选的改进（Issues 第 2 条）。

## 测试和变异

在 `%TEMP%\2\lp0-followup` 下的副本里跑（`PYTHONDONTWRITEBYTECODE=1`）。b64ff10：collector 279、decide 1,133、common 160、longmove 326、route 16，全过。和线上 02c0624 合并（`git merge-tree` 无冲突，树 1354ee3）后：collector 279、decide 1,142、common 160、longmove 337、route 16，全过。

Python 变异 28 个，针对这一轮改的地方：窗口外的 `corpse_view`、`look_full`、`full_look` 的边界、请求的修改时间、PermissionError、`items_lost` 的加入 / 拿掉 / 等待时间 / 日志、`err_t` / `error`、`tries=1`、30 秒的等待、`snapshot.write` 的睡眠、Host 检查、`age_s`，外加上一轮存活的 M25。27 个被发现，存活的只有 N23（默认 `tries` 改成 1，Issues 第 1 条）；我又拿 common、decide、longmove 三套测试跑了一遍 N23，也全过。

审查脚本：`hold_real.py`（真实句柄）、`held.py` / `held40.py`（文件被占时每轮的耗时）、`diff_run.py` + `cmp2.py` / `cmp3.py`（差分）、`gen_lines2.py` + `fmt.js`（控制台）、`mutate2.py` / `mutate_js.ps1`（变异）、`wf.py`（真实日志里的写失败）。

</details>

<details>
<summary>改动的文件</summary>

- `collector/runner.py`：`full_look`；每份记录的 `corpse_view` / `look_full`（`loot_window_s` 大于 0 时）；请求按文件修改时间截；`items_lost` / `ITEMS_LOST_S`；`items_failed`（文件里的 `err_t` / `error`，包裹读数也算）；`write_items` 只试一次、`ITEMS_HOLD_S`。
- `collector/snapshot.py`：最后一次失败后不睡。
- `collector/sightings_http.py`：所有路径查 Host。
- `collector/party_items.py`：注释；`view` 对从没读成功过的一节给 `age_s: null`。
- `collector/record.py`：注释。
- `collector/README.md`：记录契约、请求、`party_items.json` 的写入和读失败、新读数的重试和耗时、8771 查 Host、控制台的显示。
- `heal-guard-app/renderer/renderer.js`：`items_error` / 恢复的分支，`EXTRA_ZH`、`ITEMS_ZH`，启动行 / 设置行 / 统计行的新字段。
- `heal-guard-app/test/check.js`：上面这些行的用例，视野缓存窗口的 URL。
- `collector/tests/loot_world.py`、`test_loot_window.py`、`test_party_items.py`、`test_sightings.py`：对应的测试。

完整的改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-p0 diff 719c7a9 b64ff10`。

</details>

VERDICT: APPROVED
