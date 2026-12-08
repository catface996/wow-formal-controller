# 法师交水：Owenfrost 用交易把水交给 Owenheal、Owenlight（默认关）

依据：`docs/design-water-handoff-20261208.md` 第 1–8 节和第 9 节的实现说明，Supervisor 批准 msg_91887208d47a。严重程度分 高 / 中 / 低；把握程度分 已确认（读代码，或用 `decide/tests/test_handoff.py` 的 `Hand` 夹具在内存里复现，没有改任何文件）/ 很可能 / 可能。

这次提交按批准的设计实现了交水。执行器加了 `trade_open` / `trade_offer` / `trade_accept_if` / `trade_cancel` 四个动作，每个动作先读一次 `trade_status`，只碰和预期队友的那一笔；守护之间用 `data/trade/<角色>.json` 交接（一个文件一个写的人，演练模式写 `data/trade-dry`）；法师按 `GIVE_START` 发起、按 `GIVE_CANCEL` 取消，牧师、骑士按 `RECEIVE` 回应，核对通过才接受；采集器多记了每种水的物品 id 和每叠瓶数。整个自动交接由 `decide/config.json` 的 `Owenfrost.water_handoff` 控制，出厂 `false`，运行中改回 `false` 会取消进行中的一笔。按 id 认人、两边各核对一次、交易动作不配第二个动作都做到了；四套测试（decide 756、collector 163、common 117、longmove 301）和 `node test/check.js` 全部通过，开始和取消的 24 行条件逐行置空后每行都有测试失败。问题集中在法师接受之后的记账、记账只存在内存里、`trade_status` 缺键时的默认值，以及法师会接管别人开的交易窗口。

**Watch for:**
- 法师接受后的那一轮，取消条件排在"确认成交"前面（高，已确认）：主力这一轮开始走、开怪、整笔 20 秒到点，或者确认时读 `trade_status` 连接出错，已经成交的一笔都会被记成 `cancel`：不扣法师的水、不记 `after_gift`，只退避 60 秒。复现里 Owenheal 拿到 8 瓶，法师实际剩 0 瓶，自己以为还有 4 瓶。
- 守护清空记忆（死亡、连续 6 秒读不到，包括进副本的读图，或者重启）会丢掉 `give_done` 和 `water_log`（中，已确认）：收方的包读数还没更新时，法师会再给一次。
- `trade_status` 里的件数、金币换了键名时，按 1 件、0 金币算（中，已确认）："不超过数量""没有金币"两项核对失效，和文档里"读不懂就一律不接受"的说法不符。
- 法师的 `trade_open` 会接管别人已经开着的、和同一个收方的交易窗口（中，已确认），然后往里放水、接受或取消。
- 演练清单只演练工具调用，不跑守护自己的流程（中，已确认）；按第 10 步开开关后，第一次自动交水可能就发生在副本里。

**Verdict**：NEEDS_CHANGES（开关出厂是关的，合并本身不影响现在的队伍；但前四条要在开开关之前修好）

## High-level view

交接靠两个进程各写各的文件，每一步都要到下一轮才被对方看到。法师的状态是 opening → offered → accepted → done，收方是 seen → opened → accepted → done（或 declined / end）。每一步在发动作之前先写文件，结果下一轮才学到，所以收方看到 offered 时水已经在窗口里，法师看到 accepted 时对方确实接受过。夹具里一笔约 8 轮；真实守护都在模块 2 写完文件后的同一时刻运行（现网日志每分钟 60 轮），每一步都要多等一轮，估计 9–10 轮，离 20 秒总超时只有一倍余量。

接受只能经过 `trade_accept_if`：执行器在同一个动作里先读窗口，按采集记录里的 id 认人；收方核对对方那一侧，法师接受前再核对自己那一侧。两次读取之间任何一方被改了东西，另一方的核对都会挡住。缺口在 `view()` 对缺的键用了默认值：件数默认 1，金币默认 0。

最大的问题在法师接受之后。确认成交只是 `GIVE` 表里排在取消后面的一行，而成交的记账（扣自己的水、记 `after_gift`、清退避）只在确认时读到"窗口关了"才做，接受之后的其他结束都按失败处理，60 秒后会再给一次。这些账又全在守护内存里，记忆一清也会重给。

"这笔交易是不是我们的"只按伙伴 id 判断。对收方这够用，因为法师刚对它 interact 过；对法师不够：法师刚开始一笔时窗口已经开着，那只可能是别人开的。

开关只有法师读，出厂 `false`；运行中关掉时，取消表第一行就是 `switch_off`。收方没有开关，只响应法师文件里 25 秒内的单子。演练模式写 `data/trade-dry`，真实守护不读这个目录。

在现有树里，法师的 `W_handoff` 在上浮之后、大撤退之前，进行中开战、撤退、赶路不还手都先取消，代价是那一轮的冰霜新星或撤退第一步晚一轮（设计要求"立刻 trade_cancel"）。治疗的收水在脱战补血之后，骑士的在救治疗和应急治疗之后、只在脱战时；交易动作在 `pairing.py` 里算 other，不配第二个动作。等待时的 HOLD 最长 20–25 秒。

文档、演练清单和控制台大体和代码一致。演练清单第 9 节"格式不对只会失败"和"20 秒内变 false 就算成交、不用改"两句与代码不符；控制台对 `accept_*` 这类取消原因和收方 `end` 的 `gone` 等原因没有中文。

<details>
<summary>Issues (11)</summary>

1. **成交后被记成取消**（高，已确认）— `decide/trees/mage.py:1952-1962`、`:1708-1721`、`:1669-1690`：法师接受后的那一轮主力开始走、开怪、满 20 秒，或确认时读窗口出错，已成交的一笔记成 cancel，60 秒后再给；复现里 Owenheal 拿到 8 瓶，法师剩 0 瓶、以为 4 瓶。修：接受发出后（ok 或连接出错）的任何结束都写 `give_done` 并扣 `water_log`（日志标 `unsure`），accepted 状态先确认再看取消行；同时补设计第 9 节和 README"已知的小问题"。
2. **记忆清空后重给**（中，已确认）— `decide/runner.py:183-190`、`mage.py:1680-1682`、`:1775-1778`：法师死亡、读图超过 6 秒或重启后，`give_done` / `water_log` 没了，收方包读数没更新时再给一次；复现里法师剩 0 瓶、以为 8 瓶。修：新记忆记下 `give_since`，`GIVE_START` 加一行，要求收方和法师自己的包读数都晚于它。
3. **缺键时按 1 件、0 金币放行**（中，已确认）— `decide/trade.py:148`、`:163`：件数写成 `quantity: 20` 或金币写成 `coins: 5000` 的回复，核对结果是 `ok`；服务器没拆叠时两边都放行 20 瓶，正常拆叠时每次只扣 1 瓶。修：`count` 和金币键缺失时 `view()` 返回 None，演练后按原文定死键名并加测试；改正 `trade.py:25-32` 和演练清单 `:105` 的说法。
4. **法师接管别人开的窗口**（中，已确认）— `decide/execute.py:476-478`、`mage.py:1834-1846`：舵手或 agent 开着 Owenfrost 和 Owenheal 之间的空窗口时，守护往里放 4 瓶并双方接受；别人之后往法师一侧放东西，法师核对失败就 `trade_cancel` 关掉别人的窗口。修：法师的 `trade_open` 遇到已开着的窗口按 `busy` 结束，不放水、不取消；只有收方可以接管。
5. **演练不跑守护流程，第 9 节两句不准**（中，已确认）— `docs/trial-water-handoff.md:41`、`:105`、`:109`、`:111-117`：第一次自动交易可能发生在副本里；"跳过第 3 步"写成了事实；"格式不对只会失败""20 秒内变 false 就算成交"和代码不符。修：第 10 步先只在城里开开关，看完一笔完整的自动交水和一笔取消；第 2 节改成条件句；改正第 9 节；加两项检查（金币为 0、只有 1 件时会不会省略键；取消拆叠后的叠数和空格）。
6. **第一个收方记 end 而不是 done**（低，已确认）— `decide/trees/handoff.py:179-190`：两人都缺水时法师在同一轮开始第二笔，Owenheal 拿到水却记 `end`（`gone`），控制台显示成事故。修：成交后隔一轮再开始下一笔，或在文件里保留上一笔的结果。
7. **守护退出时不收尾**（低，已确认）— `decide/runner.py:466-471`：法师守护在交水中途停掉，文件停在 opening / offered，收方 25 秒内不补 buff、不重发跟随，游戏里窗口一直开着。修：退出时有进行中的一笔就发一次 `trade_cancel`，再写 `null`。
8. **演练模式的收方也会被真的交易**（低，已确认）— `decide/runner.py:96-98`、`mage.py:1792`：收方守护在演练模式时，真实法师每次都 interact 它、10 秒后超时，退避到 10 分钟一次，手动操作那个角色的人会看到交易窗口。修：`GIVE_START` 加一行，收方的决策文件显示真实执行才给。
9. **整叠的"较小一叠"分支到不了**（低，已确认）— `mage.py:1745-1750`、`decide/README.md:199`、`decide/tests/test_handoff.py:285`：没空格、有 [20, 3] 两叠时什么都不给，和文档"整叠 ≤ 要给的数就整叠给"不符；测试名说的是这个分支，实际走的是"正好相等"。修：删掉分支和那半句文档，测试改名。
10. **控制台显示英文原因**（低，已确认）— `heal-guard-app/renderer/renderer.js:497-500`、`:523`：`accept_closed` 等取消原因和收方 `end` 的 `gone` / `done` 原样显示。修：补进 `TRADE_CANCEL`（或单独的收方表），`check.js` 加这几种。
11. **几条测试通过的理由不对**（低，已确认）— `decide/tests/test_handoff.py:292-300`、`:106-119`，`decide/tests/party.py` 的 `Party.round`：`test_order` 的第二个 `assertTrue` 是空的；端到端测试的收方 done 只在 Owenlight 不缺水时成立；夹具让后跑的守护同一轮就看到文件，用时偏乐观；核对测试都用代码假设的格式。修：改断言，加一个"所有守护同时读文件"的轮次模式，补"测试覆盖"一节列出的没测到的情况。

</details>

<details>
<summary>Details</summary>

## 法师接受之后：已经成交的一笔被记成取消

高，已确认。`GIVE` 表里取消排第一，确认排第四（`decide/trees/mage.py:1952-1962`）：

```python
GIVE = (
    ("cancel", give_cancel_why, give_cancel),
    ("offer", ...), ("accept", ...),
    ("confirm", lambda c: give_state(c) == "accepted", lambda c: give_accept_if(c, "confirm")),
    ("wait", lambda c: True, lambda c: HOLD),
)
```

法师在第 N 轮发出自己的 `trade_accept`，服务器两边都接受了，交易当场完成。第 N+1 轮先学到结果，状态变成 accepted，然后按表从头走：这一轮只要 `GIVE_CANCEL` 里有一行成立（主力开始走、开怪、有人移动 3 码、有人喝水、整笔满 20 秒），发出的就是 `trade_cancel`，`end_give(c, "cancel")` 按失败记账（`mage.py:1669-1690`）。执行器回 `cancelled: "not_trading"`，但那时状态已经是 cancel，`give_learn` 不再看它。确认这一步本身出错也是同样的结果（`mage.py:1708-1721`）：接受那一次连接出错（服务器可能已经收下）、确认时读 `trade_status` 超时或读不懂、确认时窗口变成和别人的交易，都会走 `end_give(c, "cancel", f"accept_{why}")`。

记成 cancel 的后果：`give_done` 不写，所以 `after_gift` 不挡；`water_log` 不扣，法师以为自己还有这 4 瓶；退避只有 60 秒。收方的包裹 300 秒才读一次，退避结束时大概率还是旧读数（< 2 瓶），法师就会再给一次。

复现：`Hand()` 跑到法师发出接受的那一轮（服务器上已经成交），下一轮让主力走 4 码。法师这一轮的动作是 `trade_cancel`（节点 `W_handoff/cancel`，原因 `main_walking`），`give_done` 为空，`give_fail` 60 秒，自己认为有 12 瓶、实际 8 瓶；退避过后又给了 Owenheal 4 瓶。`Hand(light_water={NAME: 1})`、触发换成开怪时，服务器上一共成交三笔（Owenheal 4、Owenlight 4、Owenheal 4），法师实际 0 瓶、以为 4 瓶，"自留 4 瓶"被突破。把确认那次 `trade_status` 设成超时，结果是 `cancel`（`accept_transport`），`give_done` 同样为空。

这不只是一轮的运气问题。按上面估计的 9–10 轮，轮次稍慢（采集一轮 1.5–2 秒）时，20 秒总超时正好落在 accepted 这一步，慢的那几笔会稳定地被记错。

修法：法师一旦发出过接受（结果 ok 或连接出错），之后的任何结束都不能按"没给"记账。最简单的做法是在 `end_give` 里，`was == "accepted"`（再加上"接受时连接出错"）的结束一律同时写 `give_done[to]` 并在 `water_log` 里扣掉这次的数，日志带 `unsure: true`。偏保守的代价是收方多等一次包读数（≤ 300 秒），法师少算几瓶、多造一次水。另外把 accepted 状态的确认放到取消行之前（或者让取消动作学到 `not_trading` 时按成交处理）。设计第 9 节（`docs/design-water-handoff-20261208.md:105`）和 README 的"已知的小问题"（`decide/README.md:207`）现在只写了"误判成交"，要补上反方向。

## 交水的账只存在守护内存里

中，已确认。`give_done`、`give_fail`、`water_log` 都在 `memory` 里。`runner.forget`（`decide/runner.py:183-190`）在死亡时立刻清空记忆，连续读不到 6 秒（进副本、换地图的读图都算）也会清空，重启守护同理。清空之后 `_after_gift`（`mage.py:1775-1778`）不再挡，`water()` 回到法师自己的上一次包读数，刚给出去的水又算回来。

复现：`Hand(light_water={NAME: 1})` 两笔都成交后调一次 `forget`（死亡时 runner 做的事），之后 40 轮内法师又给了 Owenheal 4 瓶，法师实际 0 瓶、以为 8 瓶；再给 Owenlight 时服务器回"没有这个物品"，记 `offer_failed`。

修法：记忆是新的时候（第一轮没有任何交水记录），记下 `give_since = now`，`GIVE_START` 加一行，要求收方和法师自己的包读数都晚于 `give_since` 才给。代价是死亡、读图、重启后最多等 300 秒才交水。不要把账写进 `data/trade/Owenfrost.json`：`forget` 会把它写成 `null`。

## trade_status 读不懂时：哪里挡住了，哪里没挡住

中，已确认。`trading` 不是布尔值、没有伙伴或伙伴没有 id、两侧任何一侧找不到、`items` 不是列表、件数不是整数、金币不是数时，`view()` 返回 None，`check()` 给 `unreadable`，四个动作都不接受也不取消。没挡住的在 `decide/trade.py:148` 和 `:163`：

```python
n = it.get("count", 1)                                              # 没有 count 键：算 1 件
gold = next((d[k] for k in GOLD_KEYS if d.get(k) is not None), 0)  # 没有这三个键：算 0 金币
```

用内存里构造的回复试过：对方一侧写成 `{"id": 2136, "name": "Conjured Purified Water", "quantity": 20}` 时，收方的核对结果是 `ok`；自己一侧的金币写成 `coins: 5000` 时也是 `ok`；窗口顶层的 `not_traded` 被忽略。法师核对自己一侧用的是同一个函数，所以服务器没按 `count` 拆叠、放进整叠 20 瓶时，两边都会放行。正常拆叠时也有影响：`give_learn` 从核对结果里取"给了几瓶"（`mage.py:1716-1718`），键名不对就记成每叠 1 瓶，法师每给一次 4 瓶只扣 1 瓶，自留 4 瓶的账每次差 3 瓶。

`decide/trade.py:25-32` 的文档字符串和演练清单第 9 节（`docs/trial-water-handoff.md:105`）都说读不懂的回复一律不接受、也不取消，"格式不对时交水只会失败，不会给错东西"，对这两个键不成立。演练时对照真实回复的人会以为差一点也没关系。

修法：每件物品必须有 `count`（或演练后确认的那个键），没有就让 `view()` 返回 None；每一侧必须出现 `GOLD_KEYS` 里的一个键，没有也返回 None（如果演练发现服务器金币为 0 时省略这个键，再单独放开，并写进测试）。演练拿到原文后，用原文加一个 `view()` 测试，再把文档里那句话改准。

## 法师会接管别人开的交易窗口

中，已确认。`_trade_open` 发现已经在和目标交易时直接回 `ok, open: "already"`（`decide/execute.py:476-478`）。这个分支是给收方用的：法师的 interact 可能已经替双方开好了窗。可法师也走同一个分支，而法师发起一笔时（`give_open`，`mage.py:1834-1846`）窗口已经开着，只能是别人（舵手、agent）开的。

复现：Owenheal 和 Owenfrost 之间先开一个空窗口（模拟别人开的），Owenheal 缺水、开关开着。法师 `trade_open` 回 `already`，收方也回 `already`，法师放进 4 瓶，双方核对后接受，交易在别人的窗口里完成。窗口里 Owenheal 那一侧已经有一块炉石时，法师的 `trade_offer` 被 `their_side` 挡住，记 `offer_failed` 结束，没有取消窗口。但如果别人是在法师放水之后才往法师这一侧放东西，法师接受前的核对会判 mismatch 并 `trade_cancel`，关掉的是别人的窗口；放水之前遇到取消条件（比如有人移动 3 码）时，`give_cancel` 也会发 `trade_cancel`。设计第 4 节写的是"别人（或 agent）开的交易，守护不接受也不取消"。

修法：`trade_open` 加一个参数区分两边。法师发起时窗口已经和目标开着，就当作 `busy`（不发 interact），法师按失败结束、退避，不发 `trade_cancel`。只有收方在法师文件是 opening 时才可以接管已开的窗口。

## 两个进程、晚一轮：其余边界

第一个收方的"成交"会丢（低，已确认）。法师在学到第一笔 done 的同一轮就会给下一个人开始新的一笔，`data/trade/Owenfrost.json` 从 accepted 直接变成新 id 的 opening。Owenheal 从没看到 done，`take_prepare`（`decide/trees/handoff.py:179-190`）只能按"单子不见了"记 `end`（why `gone`，was `accepted`）。复现：`Hand(light_water={NAME: 1})` 20 轮后，Owenheal 的日志是 seen → opened → accepted → end。控制台把它显示成红色的"交水结束（法师那边：gone）"，而它其实拿到了 4 瓶。修法：法师结束后至少隔一轮再开始下一笔；或者在文件里保留上一笔的结果（如 `last: {id, state, count}`），让收方据此记 done。

守护退出时不清自己的交水文件（低，已确认）。`Guard.run` 的 `finally`（`decide/runner.py:466-471`）只停跟随、关连接。法师在交水中途被停掉（控制台停止、停止文件、Ctrl+C）时，文件停在 opening / offered，收方在 `OFFER_TTL_S`（25 秒）内一直 HOLD，不补 buff、不重发跟随；游戏里的窗口也一直开着。修法：退出时如果有进行中的一笔，像 `end_follow` 那样发一次 `trade_cancel`，再写 `null`。

演练模式的收方和真实的法师混跑（低，已确认）。真实守护只读 `data/trade`（`runner.py:96-98`），看不到演练收方写在 `data/trade-dry` 的 opened。法师每次都真的 interact 那个角色，10 秒后超时取消，退避从 60 秒翻倍到 10 分钟。那个角色可能正被人手动操作，屏幕上会定期弹出交易窗口。修法：`GIVE_START` 加一行，收方的决策文件（`data/decisions/<角色>.json`）显示它在真实执行时才给。

退避对开怪、主力走动这类不是收方原因的取消也计数，副本里连着几次后会到 10 分钟。这是设计第 4 节的规定，演练后可以再看要不要区分。

## 水的计数和拆叠 / 整叠

`give_plan` 的第三个分支到不了（低，已确认，`mage.py:1745-1750`）。`count` 不超过这种水的瓶数 `n_name`，`current` 又要求叠数之和等于 `n_name`，只有一叠时 `piles[0] == n_name >= count`，`piles[0] < count` 永远不成立。结果是没有空格时只有"正好一叠、正好是要给的数"会整叠给；设计第 3 节和 README（`decide/README.md:199`）写的"整叠 ≤ 要给的数时整叠给"没有实现：法师有 [20, 3] 两叠、包里没空格时什么都不给。`trade_offer_item` 按模板 id 放整叠时选不了哪一叠，所以只认一叠是对的；建议删掉这个分支和文档里的那半句，测试改名。

拆叠后被取消的一笔，拆出来的那几瓶会单独留成一叠，并占掉那个空格。下一次包读数之前，`give_plan` 还以为只有一叠、还有空格，下一次拆叠可能被服务器拒绝（`offer_failed`，退避）。会自己恢复，但演练里应该看一眼。

## 测试覆盖

执行器四个动作的每条分支、`check()` 的每种不对（对方不是法师、多一件、同名不同 id、同 id 不同名、要金币、数量多了、没在交易、读不懂）、文件的一人一写和坏文件、演练目录、配对规则、收方只认 Owenfrost 的新单子都有测试。我把 `GIVE_START`、`GIVE_CANCEL` 的 24 行逐行换成"永远不拦"，每次都有对应测试失败。

通过的原因和名字不符的测试：
- `test_no_free_slot_gives_a_whole_small_stack`（`decide/tests/test_handoff.py:285`）走的是"一叠正好等于要给的数"的分支，和"没有空格"无关，到不了的"较小一叠"分支没有被测到。
- `test_order_owenheal_first_then_owenlight`（`test_handoff.py:292-300`）的第一个 `until_state("done")` 其实已经跑完了两笔（法师在 Owenheal 成交的同一轮就开始 Owenlight，中间看不到 done 状态），第二个 `assertTrue(... or h.state() == "done")` 第一轮就成立，什么也没检查到，结论靠后面的断言撑着。
- `test_four_waters_to_owenheal_end_to_end`（`test_handoff.py:106-119`）断言收方日志以 done 结尾，只在 Owenlight 不缺水时成立；两人都缺水时收方记的是 end。
- 所有 `AcceptIf` / `View` 测试用的都是 `TradeWorld.status` 产生的、和代码假设完全一样的格式，没有一个测试会因为 `count` 或金币键缺失而失败。
- 夹具 `Party.round` 按顺序跑守护，后跑的守护在同一轮就能看到先跑的守护刚写的文件；真实守护同时运行，每一步要多等一轮。用时断言（`after_s <= TOTAL_S`）因此偏乐观。

没测到的：法师接受之后的取消、超时、连接出错；成交后清空记忆；别人开的窗口；第一个收方的 done 丢失；守护退出；演练收方和真实法师混跑；运行中把开关从关改成开；件数和金币键缺失。

## 文档和演练清单

演练清单的结构好用：一张表列出角色、服务器和 id，每一步都要求抄回复原文，第 8 节的记录表和第 9 节的对照说明能直接交给写代码的人。问题（中，已确认）：

- 清单只演练工具调用，没有一步让守护自己跑一遍。第 10 步直接把开关改成 `true`，第 4 步的"验证"写的是"在城里或野外"，第一次真正经过 `view()`、`check()` 和状态机的交易可能就在副本里。建议第 10 步改成：先只在城里开，等（或让）一个收方少于 2 瓶，看完一笔完整的自动交水（法师 start → done，收方 seen → done），再走一笔被取消的（让主力走开），两边日志都对了再常开。
- 第 2 节（`docs/trial-water-handoff.md:41`）把结果写成事实："2.3、2.4 都是 trading: true……跳过第 3 步"，应该是"如果 2.3、2.4 都是 trading: true，就跳过第 3 步"。按字面读，做演练的人可能不管结果都跳过第 3 步。
- 第 9 节的两句和代码不符：`:105` "格式不对时交水只会失败，不会给错东西"（见上面的 `count` / 金币默认值）；`:109` "成交后 trading 要过一会儿才变 false：不用改（20 秒内变 false 就算成交）"，20 秒是从开始算的，不是从接受算的，而且接受之后的超时现在会被记成失败。
- 建议补两项：服务器在金币为 0、物品只有 1 件时会不会省略 `gold` / `count` 键（决定上面的修法能不能直接要求这两个键）；6.4 之后看一眼法师的 `inventory`，被取消的拆叠是不是单独成了一叠、`slots_free` 是不是少了 1。

## 控制台

每种 `trade` 行都有格式和 `check.js` 检查，新加的节点名（`cancel`、`wait`、`open` 等）和现有树的节点不冲突。缺的中文（低，已确认）：`TRADE_CANCEL`（`heal-guard-app/renderer/renderer.js:497-500`）没有 `accept_closed`、`accept_transport`、`accept_status`、`accept_busy`、`accept_failed`；收方 `end` 行（`renderer.js:523`）的 `why` 可能是 `gone`、`done`、`opening`、`offered`、`accepted`，现在会原样显示英文，比如"交水结束（法师那边：gone）"。`check.js` 只测了 `fight`。

</details>

<details>
<summary>File map</summary>

- `decide/execute.py`：白名单加四个交易动作（`_trade_open` / `_trade_offer` / `_trade_accept_if` / `_trade_cancel`），只许对 `party_ids` 里的人。
- `decide/trade.py`（新）：交水文件的读写、`trade_status` 的 `view()` / `check()`。
- `decide/trees/handoff.py`（新）：共用常数、收方的 `RECEIVE` 表、`take_prepare` / `take_learn`。
- `decide/trees/mage.py`：`GIVE_START` / `GIVE_CANCEL` / `GIVE`、`give_plan` / `give_learn` / `end_give`；`W_handoff` 放在 `A_breath` 后，`handoff` 规则在 `restock` 后。
- `decide/trees/healer.py`、`decide/trees/paladin.py`：收方的位置和 prepare / learn 钩子。
- `decide/runner.py`、`decide/context.py`、`decide/__main__.py`、`decide/settings.py`、`decide/config.json`：`ctx.trades`、`publish_trade`、演练目录、`party_ids`、开关（`false`）。
- `collector/drinks.py`、`collector/runner.py`、`collector/README.md`：`bags.drink_stacks`（每种水的 id 和叠数）。
- `decide/tests/test_trade.py`、`test_handoff.py`、`tradeworld.py`（新）；`party.py`、`test_healer.py`、`test_mage.py`、`test_paladin.py`、`collector/tests/test_drinks.py`、`test_runner.py`：测试。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`{"trade": ...}` 行的格式和检查。
- `docs/design-water-handoff-20261208.md`、`docs/trial-water-handoff.md`（新）、`decide/README.md`、`决策树/*.md`、`.gitignore`：文档和忽略目录。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-water diff 877da51 f31dbca`

</details>

结论：NEEDS_CHANGES
