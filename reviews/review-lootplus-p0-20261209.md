# loot+ 第 0 阶段：采集器的尸体窗口、队员物品文件和 /api/party_items（审查 1345a3a..2aabd65）

这次改动给采集器加了三样东西，全部默认关：战后的尸体窗口（`loot_window_s`：全队脱战时每轮的 look 去掉 `alive: true`，记录里多 `corpses`、`loot_window` 和每人的 `corpse_view`，loot+ 还能写 `data/lootplus/corpse_request.json` 开窗）；`data/party_items.json`（包裹读数的同一次回复多留物品清单，另加 `quest_log` / `equipment` / `skills` 三种按周期的读数）；8771 上只读的 `GET /api/party_items`。守护这一侧我用三种办法核对过：用 1345a3a 的采集器重新生成黄金文件，9 行完全一样；另写了一个 5 人、45 轮的场景（宽视野、只看 NPC 的 look、包裹、退避、读失败、第二场战斗、请求文件），新旧采集器对比，四个开关为 0 时记录、每人每次调用的参数和视野缓存完全相同；窗口开着、look 不满 40 时，记录去掉三个新键后也完全相同。问题集中在守护以外：控制台的格式和留给 loot+ 的记录契约。

Watch for：控制台把 `items_error` 和 `items … recovered` 两种新日志行都显示成"<角色> 读取失败：undefined"，恢复也显示成失败（中，confirmed；这种行一进真实日志，`check.js` 就失败）；记录只在窗口开着的轮才有 `corpse_view`，按设计 3.6 的写法，loot+ 会把窗口外的每一份记录当成旧版本采集器、改用视野缓存（中，confirmed）；`party_items.json` 被别的进程占着时，之后每一轮都多 0.635 秒，四个开关全关时也一样（低，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

四个开关都是 0 时，守护看到的东西和以前一样：黄金文件可信，差分场景补上了黄金文件没覆盖的宽视野、只看 NPC 的 look、退避和读失败。和以前不同的只有日志里多四个配置键，以及包裹读数成功时多写一个 `data/party_items.json`；这个文件被占着时，写入的重试睡在采集的主循环里。

窗口开着时，记录除了三个新键都由去掉尸体的 look 算，守护看到的 `mobs`、`seen_by`、攻击者不变，剩下的影响只是尸体占 40 个名额、挤掉远处的活怪。开战第一轮还是去掉 `alive` 的 look（11.1 第 2 条 a 接受的"最多一轮"），下一轮一定恢复，不会再晚一轮。满 40 后的交替规则和设计写法不同，但最坏情况一样。

留给 loot+ 的记录契约有两处缺口：`corpse_view` 只在窗口轮出现，和设计 3.6 判断"旧版本采集器"的规则冲突；记录不说这一轮谁的 look 满了 40，loot+ 不知道哪一份 `mobs` 可能缺怪。按请求开窗的 120 秒从第一次读到算起，设计写的是文件修改时间。

三种新读数和其他额外读取共用一个跳过集合，"一人一轮最多一个额外读取"处处成立；退避时跟着放慢，它们的错误也开始退避；旧日志里这三种调用最慢 401 ms，撞上 2 秒截止时间的风险很小。缺口在读失败以后：README 说 look 不受影响，超时时不成立；没发出去或超时的读数要等满一个周期，`skills` 是 6 小时。

`party_items.json` 只有采集器写、先写临时文件再改名、只在有新读数时写，内容只比设计第 4 节少了 `err_t` / `error`。`GET /api/party_items` 只听 127.0.0.1，但 8771 上所有接口都不查 Host，查 Host 的只有 8772。

控制台这次没改，两种新的成员行显示错，统计行和设置行看不到新东西。控制台要整台重启才能换代码，所以这些格式要在第 0 阶段这次重启之前合进去。

<details>
<summary>Issues (10)</summary>

1. **新成员日志行显示成"读取失败：undefined"**（中，confirmed）：`renderer.js:217` 的通用成员分支接住了 `items_error` 和 `items … recovered` 两种行。在它前面加两个分支（错误：哪种读数、原因、几秒后再试、沿用上次的读数；恢复：event），`EXTRA_ZH` 加三个键，统计行显示 `items` / `loot_window`，设置行和启动行显示四个新开关，`check.js` 补这几种行的用例；要在第 0 阶段重启控制台之前合进去。
2. **窗口外的记录没有 `corpse_view`**（中，confirmed）：`runner.py:755`、`record.py:451-455`。`loot_window_s` > 0 时每份记录都给每人写 `corpse_view`（窗口关着时是 false），`loot_window_s` 为 0 时保持现在的样子（黄金文件不受影响）；不改代码的话，就要改设计 3.6 / 第 4 节判断旧版本的写法。
3. **`party_items.json` 被占着时每轮多 0.635 秒**（低，confirmed）：`runner.py:580-590`、`snapshot.py:17-29`。这个文件写入只试一次（`tries=1`，不睡），失败的下一轮再试，或者至少隔几秒再试；也可以像 atlas 那样放到后台线程写。
4. **文件里没有 `err_t` / `error`**（低，confirmed）：`runner.py:559-578`、`party_items.py:108`。读失败时在那一节记 `err_t` / `error`（`t` 不动），或者改设计第 4 节。
5. **没发出去或超时的读数要等满一个周期**（低，confirmed）：`runner.py:704`、`:733`。调用根本没发出去（会话在 look 时断了）或者超时被丢掉时，用一个短的重试间隔（例如 60 秒），不按 `skills_s` 6 小时 / `equip_s` 30 分钟算。
6. **README 说读失败时 look 不受影响**（低，confirmed）：`collector/README.md:312`。改成"超时的那一轮这个人整轮算超时"，把下面的耗时数据写进第 0 阶段的材料（设计 8.1），或者实地再量一次。
7. **这一轮谁的 look 满了 40 不在记录里**（低，confirmed）：`runner.py:785`（`alternating` 是这一轮开始前的状态）。窗口轮里给每人加一个"这一轮的 look 满 40"的标记（如 `corpse_full`），loot+ 3.7 的活怪检查才知道哪一份 `mobs` 可能缺东西。
8. **请求的 120 秒从第一次读到算起**（低，confirmed）：`runner.py:472`。按设计改用文件修改时间 + 120 秒（`st_mtime`），或者把实现的规则写进设计 3.6、第 9 节和 12.2 第 11 条；交替规则（不满 40 就恢复每轮）和死掉的 NPC 进 `corpses` 也要补进设计 3.6。
9. **读请求时碰上替换的路径没有测试**（低，confirmed）：`runner.py:459-460`。把这里改成丢掉请求的变异没有测试能发现；补一个测试：读时抛 PermissionError，这一轮沿用上次的请求，下一轮重新读到。
10. **8771 不查 Host**（低，confirmed）：`sightings_http.py:173`。新接口把背包、任务、装备也放到了一个任何网页都能用 DNS rebinding 读到的地方；如果要求和 8772 一样，就照 `longmove/http.py:149` 在 `do_GET` 开头查 Host（会影响 8771 所有接口，单独审查）。

</details>

<details>
<summary>Details</summary>

## 开关全关时和 1345a3a 的对比

黄金文件 `collector/tests/window_off_records.jsonl` 的生成方法可信：我把 `loot_world.py` 拷进 1345a3a 的副本，用同一个 `run_scenario` 跑，得到的 9 行和文件逐字节相同。但它覆盖得窄：3 个人、`sightings_port` 0（没有宽视野、没有只看 NPC 的 look、没有视野缓存）、`status_s` 1、没有退避、没有读失败，而且只比记录，不比调用。

所以我另写了一个差分场景（`%TEMP%\lp0-review\diff_run.py`）：5 人、45 轮、`sightings_port` 8999、`quest_look_s` 2、`bags_s` 60、`status_s` 2；第 10 轮 Owenlight 的 status 回 "Too many open files"（退避一直到结束）、第 15 轮 Owenblade 的 look 失败、第 22–26 轮第二场战斗、第 30 轮出现请求文件。四个开关为 0 时，45 份记录去掉时间后完全相同，每个人每一轮的调用序列连参数都相同，视野缓存相同，退避开始行的 `slowed` 还是四个。日志只有每分钟统计多了 `loot_window_s` / `quests_s` / `equip_s` / `skills_s` 四个键（启动行也会多，来自 `**self.tun`）；目录里多一个 `party_items.json`。时序上唯一的差别是这个文件的写入（见下面"party_items.json 的写入"）。

## 尸体窗口对守护的影响

窗口在每轮开始时由 `window_state`（`runner.py:475-497`）按上一份记录定。`self.fighting` 在每一轮写完记录后更新，下一轮开始时就用：

```
轮 N-1 记录：没人在打        → 轮 N 的 look 去掉 alive（开战发生在轮 N 里）
轮 N   记录：有人 combat/被打 → 轮 N+1 的 look 带 alive（窗口关）
```

差分场景里窗口开着的轮是 6–15、17–22、27–44：第 15 轮 Owenblade 读不到，第 16 轮就关了；第 22 轮是第二场战斗的第一轮，还是去掉 `alive` 的 look，23–26 轮关着。窗口开着、look 不满 40 时，这 45 份记录去掉三个新键后和旧采集器的完全相同，视野缓存也相同。

开战那一轮真正的风险只在 look 满 40 时：远处的活怪被尸体挤掉，这一轮的 `mobs` 少了它们。攻击者被挤出所有人的 look 也不会让窗口晚关：被打的人自己 look 里的 `combat`（`record.py:438`，来自 `look.self`，不占实体名额）照样把这一轮标成在打，下一轮就恢复 `alive`。

满 40 后的交替（`runner.py:495`、`:499-517`）：某人去掉 `alive` 的 look 回来 40 个，他下一轮带 `alive`，之后一轮去掉一轮带上；交替中某一轮去掉 `alive` 回来不满 40，就恢复每轮去掉。设计 3.6 写的是"交替到这个窗口结束"。两种写法里满 40 的那一轮之后都一定是一轮带 `alive` 的，可能被挤掉的轮最多占一半，对守护的最坏情况一样，实现的写法尸体数据更多。这个差别要写进设计 3.6。

被挤掉的远处活怪，守护在脱战时基本不用；用它们的是 longmove 的危险记忆和第一阶段 loot+ 的"尸体 20 码内没有活的敌对怪"（设计 3.7，读记录的 `mobs`）。记录没有说这一轮谁的 look 满了：`loot_window.alternating` 是这一轮开始前的 `self.crowded`（`runner.py:785`），第一次满 40 的那一轮 `alternating` 还是空的、`corpse_view` 是 true，loot+ 无法知道这份 `mobs` 可能少了尸体旁边的怪（低，confirmed）。在窗口轮里给每人加一个"这一轮满 40"的标记就够了。

`self.fighting` 把读不到的人算在打（设计定的），所以有人长时间掉线时整队都没有窗口，loot+ 只能等 `corpse_wait_s` 后写"采集器没有给尸体数据"。

## 记录契约：`corpse_view` 只在窗口轮出现

`build_record` 只在 `corpses is not None` 时写 `corpse_view`（`record.py:451-455`），`round()` 只在窗口开着时传（`runner.py:755`）。README 第 157、260 行把这写成有意的："窗口关着时一样都没有，记录和以前逐字节相同"。

设计 3.6 的写法是另一回事："`members[m].corpse_view`：这一轮 m 的 look 去掉了 alive 并且成功回来就是 true，否则 false（旧版本采集器没有这个键）"；后备视野缓存"只在采集器是旧版本（记录的 members 里没有 `corpse_view` 键）或者 `loot_window_s` 为 0 时用"。按这个实现，`loot_window_s` 为 90 时，窗口外的每一份记录都没有这个键，第一阶段照正文写出来的 loot+ 会把它们当成旧版本采集器（中，confirmed）。场景：舵手在战斗结束 90 秒后调 `POST /api/loot/run`，loot+ 看到的记录没有 `corpse_view`，判成旧版本，走视野缓存：每具尸体只派一个人，任务物品的份额不派第二个人。本该走的路是"先写请求、等出现 `corpse_view` 为 true 的记录"。

改法：`loot_window_s` > 0 时每份记录都给每人写 `corpse_view`（窗口关着时 false），为 0 时保持现在的样子。这样开关全关时记录仍和以前逐字节相同，黄金文件不用改。另一种办法是改设计 3.6 / 第 4 节判断旧版本的写法，比如看 `loot_window` 键，或者读 `collector/config.json` 的 `loot_window_s`。

## 按请求开窗

上限是 `min(until, 第一次读到的那一轮 + 120)`（`runner.py:472`），设计 3.6、第 9 节和 12.2 第 11 条写的是"文件修改时间 + 120 秒"。loot+ 照设计写的 `until` 本来就不超过写入时 + 120 秒，正常使用下两者没有差别。会不一样的情况有两种：文件里的 `until` 很远（loot+ 写错、或者手写的文件），采集器每次重启都重新给它 120 秒；请求是在战斗中写的，脱战后才读到，窗口会比修改时间 + 120 秒晚结束（低，confirmed）。二选一：按设计改成 `st_mtime + REQUEST_MAX_S`，或者把实现的规则写进设计。

读文件时碰上 loot+ 正在替换（PermissionError）时，`raw, key = None, None`，这一轮沿用上次的请求，下一轮重读（`runner.py:459-460`）。我把它改成 `raw = None`（记下新的 key，请求变成没有）以后，没有测试能发现（变异 M30 存活）。改错的后果是这次请求丢掉，直到 loot+ 下次重写文件；loot+ 一轮只在开始和结束各写一次，丢一次就是 `corpse_wait_s` 后"采集器没有给尸体数据"（低，confirmed）。补一个测试即可。

## 额外读取：一人一轮一个、截止时间、退避

分配顺序是宽视野 → 只看 NPC 的 look → 包裹 → 新读数，每一步跳过前面分到的人；两三个人的队伍里，到期的读数顶掉一个只看 NPC 的人。`test_one_extra_read_a_member_a_round` 在五人、全部读数都开时跑 20 轮，每人每轮最多三次调用；去掉 `items_due` 的 `skip`、两三人时不从 `quest` 里删人、退避轮照读、`EXTRA_READS` 少 `qlog`、`slowed` 全列，这些变异都被测试发现。

截止时间：新读数排在这个人的 look 和 status 后面，同一个线程里串行发。旧 teamfight 的 `mcp-debug.jsonl`（2026-12-03 至 12-08，成功的调用）里，中位 / p99 / 最慢分别是：look 52 / 111 / 1,061 ms（219,799 次），status 90 / 159 / 1,105 ms（122,037 次），quest_log 56 / 114 / 401 ms（9,204 次），equipment 83 / 117 / 172 ms（143 次），skills 93 / 148 / 148 ms（87 次），inventory 54 / 112 / 116 ms（231 次）。look + status + 一个新读数一般在 0.3 秒以内，离 2 秒很远，慢轮规则也在。这些是 "Too many open files" 那一阵之前旧后端的数据，可以当作设计 8.1 要的耗时测量的初值，上线后看每分钟统计的 `round_ms_max` 再确认。

真撞上截止时间时，README 第 312 行的说法不成立："读失败（出错、超时……）……记录、`look` 不受影响（这个人不算读取失败）"。一个人的所有调用在同一个 future 里，新读数慢到超过截止时间，这个人整轮算超时：look 已经回来了也被丢掉，记录里 `ok: false`，下一轮他还在 `waiting`。测试 `test_an_unusable_reply_and_a_late_one` 断言的正是 `ok` 为 False（低，confirmed，改文档即可）。

失败后的重试间隔：`items_tried` 在发出时就记下（`runner.py:704`），所以超时被丢掉的读数、以及根本没发出去的读数（会话在 look 时断了，`read_one` 直接 `break`；`learn_items` 收到 None，按 look 的错误记一行 `items_error`，`runner.py:733`）都要等满一个周期。`skills_s` 21600 时，采集器刚启动那一轮断一次会话，就是 6 小时没有武器技能（低，confirmed）。包裹读数一直是这样，但它的周期只有 300 秒。改法：没发出去或超时的读数用一个短间隔重试。

## party_items.json 的写入

`put_items` 只在包裹读数或新读数成功时把 `items_new` 置位，`write_items` 在 `snapshot.json` 写完之后调 `snapshot.write`（`runner.py:580-590`、`:789`）。问题在重试放在哪里：`snapshot.write` 在 PermissionError 时睡 0.03 × (1..6) 秒，一共 0.63 秒（`snapshot.py:17-29`）；失败后 `items_new` 不清，下一轮再来一遍。我把 `party_items.json` 的 `os.replace` 换成一直抛 PermissionError，在假世界里量每轮的墙钟时间：

```
round wall s: [0.002, 0.636, 0.636, 0.635, 0.635, 0.636]   items_write_failed: 5
```

第一次包裹读数落地之后，只要这个文件一直被占着（例如有人 `Get-Content -Wait` 盯着它：.NET 打开文件时不带 FileShare.Delete，改名替换就会失败），采集每一轮都多 0.635 秒。记录先写了，不会晚；晚的是下一轮的开始（`wait_next` 取 `started + poll_s` 和 `now + 0.3` 里晚的那个），一轮本来 0.4 秒以上就会把 1 秒的周期拉长。四个开关全关时也会这样，因为包裹读数一直在写这个文件（低，confirmed）。这个文件不急，在守护的主循环里为它睡不值得：写入改成 `tries=1`，失败就下一轮（或隔几秒）再试，或者像 `atlas` 那样放到后台线程写。

内容和设计第 4 节对照：字段都在，还多了 `name`、`total`、容器的 `free`、顶层的 `ts` / `time` / `every_s`；我拿旧日志里真实的回复核对过 `equipment.slots`（按栏位的字典）、`skills.skills`（`{name, value, …}` 的列表）、`quest_log.quests[].objectives_progress[]`，和解析函数假设的形状一致。缺的是设计写明的"读失败不改 `t`，另记 `err_t` 和 `error`"：失败只进内存里的 `items_err` 和日志（`runner.py:559-578`），文件里看不出某人的任务日志是正在读失败还是只是旧（低，confirmed）。loot+ 按 `t` 的年龄判断新不新，功能上不受影响；要么补上，要么改设计。

## GET /api/party_items

接口挂在已有的 8771 服务上，`start()` 默认只听 127.0.0.1，测试也断言了这一点。8771 上没有任何接口查 Host（`sightings_http.py:173` 的 `do_GET` 直接分派），查 Host 和 Origin 的是 8772（`longmove/http.py:149`）。这不是这次引入的，但新接口把每个人的背包、任务、装备也放到了任何网页都能用 DNS rebinding 读到的地方（低，confirmed）。要做到和 8772 一样，就在 `do_GET` 开头加同样的 Host 检查；这会影响 8771 的所有接口和视野网页，应该单独改、单独审查。

## 控制台：新日志行没有格式

`renderer.js` 这次没改。`formatCollector`（`renderer.js:180-222`）按键分派，两种新行都没有自己的分支，落进最后的通用成员分支（`:217`）：

```js
if (r.member) {
  const ok = r.state === 'ok';
  return { ..., text: ok ? `${r.member} 恢复读取` : `${r.member} 读取失败：${r.state}`, key: ok ? null : 'error', ... };
}
```

`{"member", "items_error", "read", "again_s"}` 显示成"Owenheal 读取失败：undefined"，红色、算关键事件"错误"，看起来像这个人整轮读取失败；`{"member", "items": "quest_log", "recovered": true}` 也显示成"Owenheal 读取失败：undefined"，恢复被当成了失败（中，confirmed）。`check.js` 不会把它们算成"没有格式"（`f.label` 不是"其他"），但真实日志里一出现这种行，`check.js:164` 的 `!/undefined/` 检查就失败。我用新采集器生成了这几种行，放进副本的 `logs/collector.jsonl` 跑 `check.js`：

```
FAIL text collector.jsonl: Owenheal 读取失败：undefined <- {"member": "Owenheal", "items_error": "quest_log: sidecar transport error ...", "read": "quest_log", "again_s": 60}
FAIL text collector.jsonl: Owenheal 读取失败：undefined <- {"member": "Owenheal", "items": "quest_log", "recovered": true}
466 passed, 2 failed (6 real log lines, 0 without a format, 6 rows after folding)
```

用 junction 接真实日志跑的结果是 49,831 passed、0 failed（23,683 行、0 行没有格式），因为真实日志里还没有这种行。

另外几处不会让 `check.js` 失败，但信息不全：退避开始行的 `slowed` 里有 `qlog` 时显示原名，因为 `EXTRA_ZH`（`:178`）只有四个键；每分钟统计（`:181-186`）不显示 `items` 和 `loot_window`，而窗口开关本身不记日志行，设计 3.6 又要求演练时盯着满 40 的次数；设置行（`:188`）和启动行只显示轮询、status、范围、包裹，`loot_window_s` 从 0 改成 90 在控制台上看不出来。

控制台要整台重启才能换代码（设计第 8 节第 0 阶段：重启要在野外或城里、脱战、没有长途移动、先等 Supervisor 同意），之后再改配置打开读数。所以这些格式要在这次重启之前合进去，不然打开 `quests_s` 后第一次读失败就是一条假的"读取失败"。

## 测试和变异

在 `%TEMP%\lp0-review` 下的副本里跑（`PYTHONDONTWRITEBYTECODE=1`）：2aabd65 上 collector 268、decide 1,133、common 160、longmove 326、route 16 个测试全过；和线上 02c0624 合并（`git merge-tree` 无冲突，树 348d31c）后 collector 268、decide 1,142、common 160、longmove 337、route 16 也全过。

变异 32 个，覆盖窗口的开关条件、请求、交替、记录的构造、视野缓存、新读数的分配 / 退避 / 慢轮 / 重试、文件写入和解析，存活 2 个：M30（读请求时碰上替换丢掉请求，上面已列）；M25（`sent` 把还在读的人也算进去），这个人没读到、下一轮窗口本来就关，只有 `corpse_looks` 的计数会多，近似等价。

没有测试的还有：`party_items.json` 一直被占着时对轮时长的影响；控制台对新日志行的格式（`check.js` 里没有对应用例）。

</details>

<details>
<summary>改动的文件</summary>

- `collector/runner.py`：尸体窗口（`window_state` / `window_after` / `corpse_request`、`CORPSE_LOOK_ARGS`）；三种新读数（`items_due`、`learn_items`、`read_one` 的 `with_items`、`EXTRA_READS`、`slowed`）；`party_items.json` 的写入；统计里的 `items` / `loot_window`；`/api/party_items` 的接线。
- `collector/record.py`：`alive_only`、`corpses_of`、`fight_sign`，`build_record(corpses=…)` 写 `corpses` 和 `corpse_view`。
- `collector/party_items.py`（新）：四种回复变成文件里的四节，`document` / `view`。
- `collector/config.py`：`loot_window_s` / `quests_s` / `equip_s` / `skills_s`，默认 0。
- `collector/sightings_http.py`：`GET /api/party_items`。
- `collector/README.md`：窗口、队员物品、退避的新键。
- `collector/tests/loot_world.py`、`test_loot_window.py`、`test_party_items.py`（新）、`window_off_records.jsonl`（1345a3a 写的黄金记录）；`test_runner.py` 补四个配置键。
- `.gitignore`：`data/party_items.json`。

完整的改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-p0 diff 1345a3a 2aabd65`。审查用的脚本在 `%TEMP%\lp0-review`（`diff_run.py` 差分、`mutate.py` 变异、`durations.py` 耗时、`held.py` 文件被占）。

</details>

VERDICT: NEEDS_CHANGES
