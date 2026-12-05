# 坐船、坐电梯时只观察（transport），以及跟随不再边走边重发

这次改动做了两件事。第一，采集模块在 status 里多读 `transport` 字段，指标带上 `transport`；角色在船、飞艇、地铁或电梯上时，它的守护只观察：不跑决策树，记忆保留，下船后接着决策；其他守护把这样的队员当作"不在这里"（away），做法和已有的飞行点一样。第二，`shared.b_follow` 在服务器跟随开着、离主力 5–10 码、角色还在走的时候不再重发 follow，站着不动满 3 秒或者超过 10 码才重发。"被控制也照常决策"没有改代码，只加了一个测试。按现在的配置（`status_s` = 1），审查没有发现会在实战里发出错误动作的问题，找到的都是低严重度的边角情况、测试缺口和文档不一致。

需要注意：跨大陆的船中途有加载画面，连续 6 秒读不到时记忆照样被清空（已复现）；`transport` 取自最后一次成功的 status，不看它有多旧，status 一直失败时角色会一直算"在船上"（已复现）；角色在主力 5–10 码内被别的东西带着走（agent 的 move_to、击退）时，守护一直不补发 follow（已复现）；collector 里把 `transport` 写进成员记录的那一行没有任何测试覆盖（变异测试已确认）。

**Verdict**: APPROVED（可以上线，没有必须先修的问题）

## 高层视图

transport 标记来自 collector 每轮写进成员记录的 `transport.on`（True / False，status 没说时 None，指标里 None 当 False，所以不会因为缺字段卡住）。守护按顺序判断旧脚本、死亡 / 灵魂 / 读不到、飞行、transport；transport 和 flying、paused_legacy 一样放在 `KEEP_MEMORY` 里，观察多久都不清记忆。这个标记只和 status 一样新：现在 `status_s` 是 1，上下船当轮可见；status 读失败时沿用旧值、不看年龄，这是唯一会"卡在船上"的路径。"读不到"排在 transport 前面，所以航线中途的加载画面走的是"连续 6 秒读不到就清空"的老规则。

对其他守护来说，船上的队员不跟随、不治疗、不救。主力在船上时，治疗和法师改跟主力链里下一个不在船上的人；坦克、骑士、盗贼都在船上时没有主力，它们发一次 stop_follow 后原地不动。follow 工具对船上的目标照样受理，旧代码会一直跟着船上的坦克，所以主动断开是对的；代价是站在码头或平台上的治疗不会给身边船上、电梯厢里的人加血。

上船时守护不停跟随，记忆里的 `follow` 保留到下船；下船后服务器跟随如果其实已断，主力一走远最多晚一轮重发。服务器在 `board_transport` 之后还保不保持跟随，工具说明没写，第一次实战乘船时要看一下。

b_follow 的新规则用 13:12 那段录像回放过：两人一共 104 次 follow 降到 26 次，录像里站着时坐标是精确的，没有 1 码的抖动。剩下的口子是"在走，但不是在跟随"：被别的东西带着走时，5–10 码内一直不重发。

新增测试里有 6 个在旧代码上会失败，守住了"走路不重发""停下 3 秒才重发""船上只观察""船上的人算 away"。没覆盖的是 collector 里 `transport=_aboard(st)` 那一行、加载画面、status 失败和主力先上船。

<details>
<summary>Issues (8)</summary>

1. **加载画面期间清空记忆**：跨大陆航线中途读不到超过 6 秒时守护按 unreadable 清空记忆，控制台又说"记忆保留"。读不到之前在船上（或在飞）时继续按 transport（flying）观察，并加测试。
2. **status 失败时 transport 不过期**：status 一直失败时成员一直算在船上，守护一直只观察。`status_age_s` 超过几秒（比如 5 秒）就不承认 transport / flying，并记日志。
3. **标记时效依赖 status_s**：`status_s` 大于 1 时，上船后会照常决策一轮以上，下船后多观察一轮以上。对上一份 status 说在船上或在飞的成员每轮读 status，并写明 transport / flying 依赖 `status_s = 1`。
4. **船上的队员不被治疗、不被救**：away 不只是"不跟随"，码头上的治疗也不给船上、电梯厢里的人加血。和用户确认；如果要加血，只在主力选择和 b_follow 里排除 transport。
5. **5–10 码内被别的东西带着走时不补发 follow**：角色被 agent 的 move_to 或击退带着走、一直在 5–10 码时永远不重发。给这个 HOLD 加上限（比如连续 15 秒），或者要求位移朝向主力。
6. **collector 接线没有测试**：删掉 `transport=_aboard(st)` 全部测试照样通过。加一条带 `transport.on` 的 `build_record` 测试，再把加载画面、status 失败、主力先上船、被带着走这几个复现改成测试。
7. **文档和代码不一致**：`decide/runner.py` 说服务器在船上拒绝移动，README 的"记忆保留"、`observe` 取值、主力链全在船上时的行为，`context.py` 说明，`collector/README.md` 的 status 字段，都要改。
8. **（范围外）船上的坐标进了来路**：位置队列在船上照样记坐标，下船后治疗 C3 / 法师 C2 可能挑到航线上的点。`common/pipeline.py` 加一个条件，另开一次改动。

</details>

<details>
<summary>Details</summary>

审查方法：逐个文件和 `wow-formal-control-backup-20261204-merge\pre-transport-follow-161755` 对比；跑了全部测试（decide 323、collector 53、common 32 个通过，`node test/check.js` 35711 项通过）；复现脚本在 `%TEMP%\review_transport_follow\`（`repro.py`、`repro2.py`、`repro_stale.py`、`trace.py`、`window.py`），旧代码副本 `old\` 用来跑新测试和同样的复现，新代码副本 `mut\` 用来做变异测试。只读了游戏 MCP 工具 `status`、`follow`、`cast`、`board_transport`、`leave_transport` 的说明，没有调用任何游戏工具。正在运行的 collector 是 15:52 启动的，它的 `status_fields` 里还没有 `flying` 和 `transport`，这两个字段在线上都还没跑过；`status` 工具的 `fields` 说明里列了这两个字段。

### transport 标记从 status 到守护

**问题 1（低，已确认）加载画面超过 6 秒时乘船也会清空记忆。** 位置 `decide/runner.py:221-225` 和 `:163-166`。场景：Menethil ↔ Theramore、Orgrimmar ↔ Undercity 这类跨大陆航线（`board_transport` 说明："ships and zeppelins across continents too"）中途换地图，加载时 look 回 level 0，`record.look_error` 判成 "loading"，成员 ok=false，指标 state=unreadable。`step` 里 `watch` 先取 state，"unreadable" 不在 `KEEP_MEMORY`，连续 6 秒就 `forget()`。复现（`repro.py` R1）：上船一轮，7 轮 loading，再回到船上：memory 里的测试键和 `follow` 都没了，日志有一条 forgot，控制台显示红色的"连续 6 秒读不到，清空决策树记忆和标记"，下船时又显示"下了交通工具，重新开始决策（记忆保留）"。清掉记忆不会造成错误动作（下船后会立刻重新 follow），但和 README 的"记忆和标记都保留"、控制台文字都对不上。修法：读不到之前在船上（或在飞），读不到期间仍按原状态观察：

```python
# decide/runner.py step()，在 if watch: 之前
if state == "unreadable" and self.observing in (FLYING, TRANSPORT):
    watch = self.observing   # 航线中途的加载画面：还在船上，记忆保留
```

再加一个 transport → unreadable 7 轮 → transport → 下船的测试。

**问题 2（低，已确认）status 一直失败时，角色一直算"在船上"。** 位置 `collector/runner.py:219`、`:224`，`collector/record.py:222`，`common/indicators.py:30`。成员记录用最后一次成功的 status，`_aboard` 不看 `status_age_s`。场景：下船后这个角色的 status 一直报错，look 正常。复现（`repro_stale.py`）：一轮 `transport.on: true` 之后 status 抛 ToolError，30 轮后记录里 transport 仍是 True，`status_age_s` 30，state alive：守护一直只观察，不跟随、不治疗，别人也一直把它当 away。最近的每分钟汇总里 `status_failed` 是 0，所以只是边角情况；飞行标记在改动前就是这样。修法：守护只在 `status_age_s` 不超过几秒（比如 5 秒）时承认 transport / flying，超过就当作不在船上，并记一条日志；阈值放在 decide 里，不放进只记事实的 indicators。

**问题 3（低，可能性大：代码路径已确认，没有实测）标记的时效取决于 `status_s`。** 位置 `collector/runner.py:145-151`。transport 只在读 status 的那一轮更新。现在 `collector/config.json` 的 `status_s` 是 1，每轮都读；但 collector 的默认值和 `collector/README.md` 写的是 2，控制台允许改到 600。`status_s` = 2 时，上船后最多有一轮照常决策：主力还在码头 10 码以外、上次 follow 已过 2.5 秒时，b_follow 会重发 follow，服务器就拉着乘客往甲板外走，正是 `board_transport` 说明里的 "Do not move_to while aboard"；下船后也最多多观察一轮。`status_s` 越大，窗口越长。修法：collector 对上一份 status 说 `transport.on` 或 `flying` 的成员每轮都读 status（和现在对 `hidden` 的处理一样），下船就总是当轮可见；上船这一侧没有便宜的前兆，在 collector README 写明"transport / flying 判定依赖 status_s = 1"，或者在控制台限制。

### 船上的队员对其他守护算 away

`decide/context.py:60-61` 把 flying 或 transport 的队员放进 `away`，`main` 落到主力链里下一个在这里的人。复现（`repro.py` R2，治疗在码头、跟随坦克）：坦克上船，当轮改跟 Owenlight；骑士也上船，改跟 Owenblade；盗贼也上船，发 stop_follow（why "no main"），之后原地 HOLD。同样的场景在旧代码副本上，治疗一直跟着船上的坦克，坦克在 21 码外时还在重发 follow。follow 工具说明写的是 "Refused while you are on a flight path (status.flying) or the target is"，对船上的目标不拒绝，所以这一步断开是有用的保护。

**问题 4（低，需要和用户确认）船上的人对所有人都算 away，不只是"不跟随"。** 位置 `decide/context.py:60`。away 还意味着不治疗、不救，它的攻击者也不算进 `fighting_ids`。场景：电梯厢停在平台上，或船靠岸时，坦克站在厢里 / 甲板上被怪打，治疗站在旁边平台上：治疗不加血，坦克自己也只观察。经典里船和电梯附近几乎不打架（Freewind Post、Thunder Bluff 的电梯下偶尔有怪），影响小；但用户原话"坐船，坐电梯等都不需要决策"说的是坐船的人自己，"别人也不管它"是实现多走的一步。如果用户要给船上的队员加血，可以只在主力选择和 b_follow 里排除 transport，治疗目标照常。

### 一次乘船前后的服务器跟随和记忆

上船时守护不发 stop_follow，记忆里的 `follow` 和 `still` 一直保留。复现（`repro2.py` R7）：记忆说跟随开着、服务器跟随其实已断，下船后坦克从 2 码处走开（每轮 3 码）：2、5、8 码时不动，11 码时重发；旧规则在 8 码就会重发，新规则晚一轮，可以接受。

还有一点离线没法确认，不计入问题：follow 工具说明只说 stop_follow 和 move_to 会断开跟随，没说 `board_transport` / `leave_transport` 会不会断。如果不会，乘客的服务器跟随会继续把它往跟随目标那边带，比如 agent 先送治疗上船而坦克还在码头，或者到站时坦克先下船；守护这时只观察，不会去停。第一次实战乘船时可以这样看：让一个开着跟随的跟随者先上船，主力留在码头，看 5 秒内 `status.pos` 有没有离开甲板。如果会被带走，在进入 transport 观察、`following()` 为真时发一次 stop_follow 就够了，和退出时的 `end_follow` 一样；这算船上的一个动作，要用户同意。

### b_follow：5–10 码内只在站住 3 秒后重发

用 `data/observe/rounds-1312.jsonl`（601 轮）回放（`trace.py`）：实际 follow 治疗 49 次、法师 55 次，在 10 码内而且那一轮挪了 1 码以上的 37 / 44 次，和 README 的"90 次里 83 次边走边重发"一致。同样的坐标用新规则算：治疗 14 次、法师 12 次，其中 8 / 8 次是战斗结束后的第一次跟随，超过 10 码 6 / 3 次，站住 3 秒 0 / 1 次。5–10 码"在走所以不重发"的最长一段：治疗 7.1 秒，法师 13.2 秒（`window.py`：坦克骑马，每轮走 5.6–14.6 码，法师在后面 5–9 码）。回放用的是旧规则下录到的坐标，前提是重发不改变落后的码数；录像里重发前后的落后距离看不出差别。两段录像里 1.5 码以内的相邻两轮位移，治疗和法师各有 383–566 次正好是 0.0，只有零星几次在 0.1–0.7 码，站着不会被坐标噪声误判成在走。

**问题 5（低，已确认）在 5–10 码内被别的东西带着走时，一直不补发 follow。** 位置 `decide/trees/shared.py:450-456`。场景：记忆说跟随开着，但角色在被别的东西移动：agent 或人用 move_to 操作治疗或法师（服务器跟随因此已断，守护不知道），或者被击退、在水里漂。只要它每 2.5 秒挪 1 码以上，又一直在主力 5–10 码内，守护就不重发。复现（`repro.py` R3）：主力站着，治疗以 7.5 码半径绕主力走，每轮 1.5 码，30 秒里重发 0 次；旧代码副本上同样的场景重发 10 次。它停下 3 秒或走出 10 码就会恢复，不会无限偏离；但这段时间里"5 码内"让给了别人的操作，和"守护补位、不让"的原则有出入。修法：给这个 HOLD 加上限，比如连续 15 秒都在 5–10 码（录像里正常跟随最长 13.2 秒）就照旧每 3 秒重发；或者要求"在走"是朝主力的方向（这段位移在指向主力的方向上分量为正）。

按要求查过的其他路径都没有问题：b_follow 不是每轮都跑时（脱战加血、读条、战斗），`still` 不更新，最多让下一次重发提前或晚 2.5 秒，超过 10 码的规则兜底；主力换人时当轮跟新主力（`repro2.py` R6）；follow 被拒和 `learn_common` 清掉 `follow` 的路径没变。

### 被控制时施法的结果没有查

被晕、被恐惧、被沉默时 `step` 照常跑决策树（它不看光环），这一条确实不用改代码。没有查的一点：cast 工具说明里"立即失败"只列了距离、视线、能量、冷却、目标无效、不会这个技能，被晕时施法回什么（受理后在 events 里报失败，还是直接报错）不清楚；如果是前者，治疗会按读条时间等（`busy_until`）。第一次被晕时看一眼 events 即可。

### 测试覆盖

在旧代码副本上跑新测试：`test_follow_resend.py` 里"走路不重发""停下后从停下时算 3 秒""站着 3 秒重发"会失败（最后一个只因为 why 文字），`test_limits` 因常量不存在报错；"超过 10 码每 3 秒""5 码内从不重发"在旧代码上也通过，属于回归保护。`test_flying.py` 新增的"船上只观察并保留记忆""collector 读 transport""船上的人算 away"会失败；`test_crowd_controlled_still_decides`（`:94`）在旧代码上也通过，它记录行为，不守住改动。`check.js:234`、`:236` 的两项按渲染代码判断，没有这次的 `ST.transport` 和 `endText` 就会失败。

**问题 6（低，已确认）collector 的接线和几种序列没有测试。** 把 `collector/record.py:222` 的 `transport=_aboard(st)` 删掉后，三组 408 个测试全部通过：`test_collector_reads_transport_on` 只测了 `_aboard` 函数、`MEMBER_KEYS` 和 `STATUS_FIELDS`，没有一条从 status 回复经 `build_record` 到成员记录的测试。另外没有测试：船上遇到加载画面（问题 1）、status 失败时的旧标记（问题 2）、主力先上船时跟随者改跟和停跟（R2）、5–10 码内被别的东西带着走（问题 5）。修法：在 `collector/tests/test_record.py` 加一条带 `{"transport": {"on": true}}` status 的 `build_record` 测试，其余几种用上面的复现脚本改成测试。

### 文档和代码

**问题 7（低，已确认）几处文档和代码对不上。** `decide/runner.py:14-15` 说 transport 时 "the server carries the character and refuses moves"：服务器并不拒绝（follow 只对飞行点拒绝，`board_transport` 的 "Do not move_to while aboard" 是提醒）。这一点要紧，因为用户原则是"只在服务器本来就不动作的地方跳过决策"，船上跳过的依据是用户的明确指示，不是服务器拒绝。`decide/README.md:45` 写"记忆和标记都保留"，加载画面超过 6 秒时不成立（问题 1），也没写坦克、骑士、盗贼都在船上时治疗和法师会停跟随、原地不动。`decide/README.md:338` 决策输出的 `observe` 只列了 dead、ghost、unreadable、paused_legacy，没有 flying 和 transport。`decide/context.py:8` 的模块说明和 `:45` 的注释只说了飞行点。`collector/README.md:42` 还写着"只取 life、attacker_details、map、zone、auras 五个字段"，现在是七个，成员记录示例里也没有 `flying`、`transport`。

### 范围外：船上的坐标进了来路

模块 2 的位置队列在船上照样记坐标（`common/pipeline.py:74` 只看 state 是不是 alive），这是改动前就有的行为。下船后第一场架如果就在码头边，治疗 C3 安全点和法师 C2 保命用的"来路"点可能在船的航线上、在水面上。现在有了 transport 标记，`if i["state"] == "alive" and not i.get("transport") and not i.get("flying")` 一行就能修，建议另开一次改动。

</details>

<details>
<summary>文件清单</summary>

- `collector/runner.py`：`STATUS_FIELDS` 加 `transport`。
- `collector/record.py`：`MEMBER_KEYS` 加 `transport`，新增 `_aboard`，`build_record` 写入。
- `common/indicators.py`：成员指标带 `transport`。
- `common/tests/test_common.py`：指标期望值加 `transport: False`。
- `decide/runner.py`：`TRANSPORT`、`KEEP_MEMORY`，`step` 判定 transport 观察，模块说明（另含不属于本次审查的 spot 日志改动）。
- `decide/context.py`：transport 的队员算 away。
- `decide/trees/shared.py`：`FOLLOW_RESEND_YD`、`FOLLOW_STILL_YD`、`still_since`，`b_follow` 的 5–10 码规则。
- `decide/tests/test_flying.py`：船上只观察、被控制照常决策、collector 读 transport、船上的人算 away。
- `decide/tests/test_follow_resend.py`：新文件，减少重复跟随的 6 个测试。
- `heal-guard-app/renderer/renderer.js`：`ST.transport`、`endText`、transport 观察不进关键事件（另含 spot 日志改动）。
- `heal-guard-app/test/check.js`：两项 transport 检查（另含 spot 日志检查）。
- `decide/README.md`：两条守护通则、b_follow 一句（另含站位日志一节）。
- `决策树/Owenheal-治疗-决策树.md`、`决策树/Owenfrost-法师-决策树.md`：跟随一行，和代码一致。

完整差异：`git diff --no-index <备份目录>\<文件> <项目目录>\<文件>`，备份目录是 `C:\Users\Administrator\Desktop\wow-formal-control-backup-20261204-merge\pre-transport-follow-161755\`。

</details>

## 结论

可以上线。没有必须先修的问题：所有发现都是低严重度，最坏情况是记忆被多清一次、守护在边角情况下多观察一会儿或少补发几次 follow；只要 `status_s` 保持 1，不会发出错误动作（改大以后见问题 3）。

建议在第一次跨大陆乘船之前修问题 1（加载画面期间保持 transport 观察）。建议跟进：问题 2、3（标记年龄和读取频率）、问题 5（5–10 码不重发加上限）、问题 6（collector 接线测试）、问题 7（文档）。问题 4 需要用户拍板。第一次实战乘船时顺便确认上船后服务器跟随还在不在（见"一次乘船前后的服务器跟随和记忆"）。
