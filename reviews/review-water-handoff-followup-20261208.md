# 交水修复复审：c1ba5fd 对第一次审查 11 条的修复

依据：第一次审查 `reviews/review-water-handoff-20261208.md`（f31dbca 对 877da51，NEEDS_CHANGES，11 条）；修复提交 c1ba5fd（`git diff f31dbca c1ba5fd`）；设计批准 msg_91887208d47a。严重程度分 高 / 中 / 低；把握程度分 已确认（读代码，或用 `decide/tests/test_handoff.py` 的 `Hand` 夹具在内存里复现，没有改任何文件）/ 很可能 / 可能。

c1ba5fd 逐条处理了第一次审查的 11 条：法师自己的接受发出之后按已给记账（`unsure`），记忆清空后等两边的包裹重新读过（`after_reset`），`trade_status` 缺键算读不懂，法师不再接管已经开着的窗口（只有收方的 `trade_open` 带 `join`），文件里留上一笔的结果（`last`），守护退出时取消进行中的一笔（`end_trade`），收方守护不在真实运行时不给（`receiver_live`，靠决策记录新加的 `dry_run`）。四套测试（decide 767、collector 163、common 117、longmove 301）和 `node test/check.js`（146828 项）全部通过，`decide/config.json` 的 `Owenfrost.water_handoff` 仍是 `false`。10 条已修好，第 11 条（测试）部分修好。修复带来的新问题都是低。

**Watch for:**
- `unsure` 记账范围过宽（低，已确认）：法师在接受这一步，`trade_accept` 还没发、只是开头读 `trade_status` 超时，也被当成"接受已发出"，按给了 4 瓶记账。复现里服务器上没有成交，法师以为剩 8 瓶（实际 12 瓶），Owenheal 要多等一次包裹读数。
- 学到失败而结束的一笔不发 `trade_cancel`（低，已确认）：窗口、窗口里的水和收方的接受都留着。第 4 条修好后，法师之后再给他只会得到 `busy` 并退避，自己不会再关掉这个窗口，要等有人走出交易距离。
- 演练清单 10.5 的取消验证没说要在法师接受之前做（低，已确认）：主力在法师接受之后才走时，日志是 `cancel` 加 `given: "unsure"`，水已经给出，和清单写的"东西都在原主手里"不符。
- 控制台的 `stopped` 行在窗口本来没开（包括已经成交）时也显示"已取消交易"（低，已确认）。
- `end_trade` 不像 `end_follow` 那样在旧 teamfight 脚本运行时跳过（低，已确认，场景少见）。

**Verdict**：APPROVED（开关出厂关着，第一次审查的高、中问题都修好了；新发现都是低，建议在第 10 步开开关之前修前两条，可以和演练后 `view()` 的格式改动一起做）

## High-level view

第 1、2 条的修法都是"宁可少给"：法师的接受发出之后，任何结束都按已给记账；记忆是新的时候，要等两边的包裹读数都比它新。这次没有按第一次审查的另一个建议把 `confirm` 排到取消行前面，所以成交后的那一轮遇到取消条件时，法师日志是 `cancel` 加 `given: "unsure"` 而不是 `done`，收方记 `end`（可能已经成交），演练时要会读这种行。`accept_sent` 只看 `step` 和 `why == "transport"`，把 `trade_accept` 发出之前的连接出错也算了进去。

窗口归属现在分两边：法师的 `trade_open` 遇到已经和收方开着的窗口回 `busy`，收方带 `join` 可以接上法师 interact 打开的窗口。法师从结果里学到失败（`open_failed`、`offer_failed`、`accept_*`）时只记账、不发 `trade_cancel`。f31dbca 里下一次给同一个人时会把留下的窗口接过来用，现在只会 `busy`，窗口留到有人走开。

`view()` 不再给默认值：没有 `items` 列表、物品没有 `count`、一侧没有金币键、顶层有 `not_traded`，都算读不懂。读不懂时四个动作都不接受也不取消，所以服务器如果在 0 金币或空列表时省略键，每一笔都会在收方开窗那一步失败（`status`），窗口没人关。这是第一次审查要的"读不懂就不放行"；演练清单 2.3、6.1 和第 8 节已经加了对应的检查，第 9 节写了发现省略键时怎么改。

在新加的"所有守护同时读文件"模式下，一笔要 9 轮（约 9 秒）。`receiver_live` 读收方的决策文件（5 秒内写过、`dry_run` 是 `false`）；合并后没重启的收方守护不写这个字段，会一直被 skip，演练清单 10.2 已经要求重启。`end_trade` 在退出时取消进行中的一笔，但不像 `end_follow` 那样在旧脚本运行时跳过。

设计第 9 节、README、法师决策树、演练清单和代码一致，只有两处不准：演练清单 10.5 的取消验证，和 README:177 的"一笔约 8 秒"。

## 第一次审查 11 条的修复情况

| # | 第一次审查 | 结论 | 理由 |
|---|---|---|---|
| 1 | 成交后被记成取消（高） | 已修好 | `end_give`（`decide/trees/mage.py:1671-1698`）在 `accept_sent` 时把 cancel / timeout 也按已给记：写 `give_done`、扣 `water_log`、清 `give_fail`，日志带 `given: "unsure"` 和 `count`，不退避；`give_learn`（`:1719-1720`）在接受这一步结果 ok 或 transport 时置 `accept_sent`。测试覆盖接受后那一轮开怪和 `trade_accept` 连接出错。取消行仍排在 `confirm` 前面（选的是记账这条路）。设计第 9 节、README"已知的小问题"补上了反方向。范围过宽，见新发现 1。 |
| 2 | 记忆清空后重给（中） | 已修好 | `give_prepare` 每轮 `setdefault("give_since")`（`mage.py:1655`；树的 prepare 每轮都跑，和开关无关）；`GIVE_START` 第二行 `after_reset`（`:1794-1799`）要求收方和法师自己的包裹读数都晚于它。测试覆盖两种先后顺序。代价是死亡、读图、重启后最多 300 秒不交水，README 和演练清单 10.3 都写了。 |
| 3 | 缺键按 1 件、0 金币放行（中） | 已修好 | `decide/trade.py` 的 `_items` 不再给 `count` 默认值，`_side` 要求有 `items` 键和金币键，`view` 拒绝顶层 `not_traded`；文档字符串、README、演练清单第 9 节都改了。新测试覆盖 `quantity`、`coins`、缺金币键、缺 `items`、`items: null`、顶层 `not_traded`。按真实回复定死键名留到演练后，第 9 节写明了。 |
| 4 | 法师接管别人开的窗口（中） | 已修好 | `decide/execute.py:479-482`：只有 `join` 为 `true` 才回 `already`，否则 `busy`；只有收方的 `take_open` 带 `join`（`decide/trees/handoff.py:229`）。法师 `busy` 后记 `open_failed`，不放水、不取消。执行器和守护层各有一个测试。副作用见新发现 2。 |
| 5 | 演练不跑守护流程，第 9 节两句不准（中） | 已修好 | 第 2 节改成条件句（`docs/trial-water-handoff.md:41`）；第 9 节两句改正（`:107`、`:111`）；2.3、6.1、6.4 和第 8 节加了"省略键""拆叠取消后单独一叠"的检查；第 10 步改成先在城里看守护走完一笔成交、一笔取消（`:117-120`）。10.5 的措辞见新发现 3。 |
| 6 | 第一个收方记 end（低） | 已修好 | `give_open` 把上一笔的结果放进 `last`（`mage.py:1861-1867`），`giver_end`（`handoff.py:190-197`）先看当前单子，再看 `last`。有测试；我用同时读文件的模式跑两人都缺水，两个收方都是 seen → opened → accepted → done。 |
| 7 | 守护退出时不收尾（低） | 已修好 | `Guard.end_trade`（`decide/runner.py:392-412`），在 `finally` 里调用（`:497`）；给方、收方都覆盖（收方文件新加 `from_id`）；演练模式不发。测试覆盖 opening、opened 和真实 `run()` 的退出路径。剩下的小问题见新发现 4、5。 |
| 8 | 演练模式的收方也会被真的交易（低） | 已修好 | 决策记录加 `dry_run`（`runner.py:278`）；`peer_live`（`handoff.py:107-114`）要求记录的 `self` 对、5 秒内写过、`dry_run is False`；`receiver_live` 是 `GIVE_START` 最后一行。测试覆盖没运行、演练、停了 6 秒三种情况。 |
| 9 | 到不了的整叠分支（低） | 已修好 | 分支删除（`mage.py:1755-1762`），README、设计、法师决策树、`GIVE_START` 注释都改了；测试改名，并新加"两叠、没空格就不给"。 |
| 10 | 控制台显示英文原因（低） | 已修好 | `TRADE_CANCEL` 补了 `accept_*`，新加 `TRADE_END` 表，`after_reset`、`receiver_live`、`stopped` 都有中文，`check.js` 加了对应检查。 |
| 11 | 几条测试通过的理由不对（低） | 部分修好 | `test_order` 的断言改实了；`Hand.round` 加了 `together`（所有守护读同一轮开始时的文件）；缺键测试和第一次审查"没测到的"大部分补上了。还没测：运行中把开关从关改成开；新发现 1 的路径（接受这一步读窗口超时）。 |

<details>
<summary>Issues (7)</summary>

1. **读窗口超时被当成接受已发出**（低，已确认）— `decide/trees/mage.py:1719-1720`：`trade_accept` 之前的连接出错（读 `trade_status`、核对不对时的取消）也置 `accept_sent`，没成交却按已给 4 瓶记账。修：条件改成 `ok or (why == "transport" and r.get("accepted") == "now")`，加测试。
2. **学到失败后窗口没人关**（低，已确认）— `mage.py:1701-1732`：`open_failed`、`offer_failed`、`accept_*` 结束时不发 `trade_cancel`，第 4 条修好后法师也不会再碰这个窗口。修：连接出错或服务器报错结束时（不含 `busy`、`status`、`check_failed`）记一个待取消，下一轮在 `W_handoff` 的位置发一次 `trade_cancel`。
3. **演练清单 10.5 的取消时机**（低，已确认）— `docs/trial-water-handoff.md:119`：主力在法师接受之后才走，结果是 `cancel` 加 `given: "unsure"`、水已经给出。修：写明在 Owenheal `accepted` 之前让主力走，并说明接受之后取消的日志是什么样。
4. **README 的用时**（低，已确认）— `decide/README.md:177` 写"一笔约 8 秒"，清单第 9 节写 9–10 轮，实测 9 轮。修：统一成 9–10 轮。
5. **`stopped` 行措辞**（低，已确认）— `heal-guard-app/renderer/renderer.js:530-533`：`cancelled: "not_trading"` 也显示"已取消交易"，真实运行时伙伴 id 缺失也显示"演练，未发送"。修：按 `res.cancelled` 区分，`end_trade` 的日志行带 `dry_run` 和缺 id 的原因。
6. **`end_trade` 不看旧脚本**（低，已确认）— `decide/runner.py:392-412`：旧 teamfight 脚本运行时退出，可能取消旧脚本和同一队友的交易。修：照 `end_follow`（`runner.py:210-212`）跳过；或者进入 `paused_legacy` 时丢掉进行中的一笔。
7. **还缺的测试**（低，已确认）— `decide/tests/test_handoff.py`：运行中把开关从关改成开，以及第 1 条的路径。修：各加一个测试。

</details>

<details>
<summary>Details</summary>

## 新发现 1：`trade_accept` 还没发，也算"接受已发出"

低，已确认。`decide/trees/mage.py:1719-1720`：

```python
if a.get("step") == "accept" and (ok or why == "transport"):
    g["accept_sent"] = True   # from here on the server may have traded: any end is booked as given
```

`_trade_accept_if`（`decide/execute.py:515-548`）有三处会回 `why: "transport"`：开头读 `trade_status` 连接出错（`:449-452`，这时什么都没发）；核对不对、发 `trade_cancel` 时连接出错（`:539-544`，没有接受）；`trade_accept` 本身连接出错（`:547-548`，服务器可能已经收下）。只有第三种应该算 `accept_sent`。

复现：`Hand()` 跑到 Owenheal 接受，法师这一轮（接受这一步）的 `trade_status` 抛 `TimeoutError`。下一轮法师记 `cancel`，`why` 是 `accept_transport`，`given: "unsure"`，`count` 4；`give_done` 里有 Owenheal，`give_fail` 为空。服务器上没有成交，法师包里实际 12 瓶，`stock()` 算出 8 瓶；Owenheal 记 `end`（`accept_transport`，`unsure`）。错的方向是保守的，不会多给：Owenheal 要多等一次包裹读数（最多 300 秒），法师少算 4 瓶直到自己下一次包裹读数，控制台显示"可能已经成交"，会误导看日志的人。

修法：执行器在发 `trade_accept` 之前已经写了 `res["accepted"] = "now"`（`execute.py:547`），条件改成 `ok or (why == "transport" and r.get("accepted") == "now")`。再加一个测试：接受这一步读窗口超时，断言按失败记（退避，不写 `give_done`）。

## 新发现 2：学到失败而结束的一笔，窗口没人关

低，已确认。`give_learn`（`mage.py:1701-1732`）里结束的几种情况（`open_failed`、`offer_failed`、`accept_*`）只调用 `end_give`，不发动作；只有走取消行（`give_cancel`）才发 `trade_cancel`。`check_failed` 时执行器自己已经取消了，`busy` 时窗口是别人的，这两种不该再发；其余的连接出错、服务器报错，窗口可能还开着。

这个行为 f31dbca 里就有，但当时下一次给同一个人时 `trade_open` 回 `already`，会把留下的窗口接过来继续用，第一次审查第 4 条的问题正好顺带收拾了它。第 4 条修好后，法师对这个窗口只会得到 `busy`。复现接着新发现 1 的场景：时间往后推 300 秒，两人的包裹都重新读过，法师再给 Owenheal，`trade_open` 回 `busy`，记 `open_failed`，退避 60 秒；窗口里还是法师的 4 瓶和 Owenheal 的接受，一直开着。之后每次重试都一样，退避从 60 秒翻倍到 10 分钟，直到有人走出交易距离。东西不会丢（没人再接受），但演练第 10 步"队伍在城里站定"时可能碰上。

修法：`give_learn` 因为连接出错或服务器报错结束一笔时（不包括 `busy`、`status`、`check_failed`），在记忆里留一个"待取消"（伙伴 id、trade_id），下一轮在 `W_handoff` 的位置（上浮之后、撤退和战斗之前）发一次 `trade_cancel`。`trade_cancel` 会先读窗口，只取消和他的交易，所以已经成交或已经关掉时没有副作用。

## 新发现 3：演练清单 10.5 和 README 的用时

低，已确认。`docs/trial-water-handoff.md:119` 要求"在法师 `start` 之后、`done` 之前让主力走开几码"，预期"窗口关掉，东西都在原主手里"。主力在法师接受之后才走时，交易已经成交，法师记 `cancel` 加 `given: "unsure"`（按已给记账），水在牧师包里，和这一步写的预期不符，做演练的人会以为出错了。建议写成"看到法师日志 `offered` 之后、Owenheal 日志 `accepted` 之前让主力走开"，再加一句：如果法师已经接受，日志是 `cancel` 加 `given: "unsure"`，水已经给出，这是预期的。

`decide/README.md:177` 写"一笔约 8 秒"；演练清单第 9 节写的是 9–10 轮，同时读文件的模式实测 9 轮。建议统一成 9–10 轮。

## 新发现 4：控制台 `stopped` 行的措辞

低，已确认。`heal-guard-app/renderer/renderer.js:530-533` 在 `res.ok` 时一律显示"已取消交易"。`end_trade` 发的 `trade_cancel` 在窗口没开时回 `{ok: true, cancelled: "not_trading"}`（`execute.py:550-560`），比如法师停在 accepted、交易其实已经成交，或者 opening 时窗口还没开，这时显示"已取消交易"是错的。`result` 为 `null` 时显示"演练，未发送"，但真实运行时伙伴 id 缺失（收方在 seen 那一轮没读到法师 id，`from_id` 为 `null`）也是 `null`。修法：按 `res.cancelled` 区分（`now` 显示"已取消交易"，`not_trading` 显示"窗口已经关了，没有取消"）；`end_trade` 在演练模式的日志行带 `dry_run: true`，伙伴 id 缺失时带一个原因。

## 新发现 5：`end_trade` 不看旧脚本

低，已确认（场景少见）。`end_follow` 在旧 teamfight 脚本运行时（`observing == PAUSED_LEGACY`）不发 `stop_follow`（`runner.py:210-212`），`end_trade`（`:392-412`）没有这个判断。`paused_legacy` 时记忆保留（`decide/gate.py:55`，`keep`）。如果旧脚本是在交水中途启动的、守护随后被停掉，`end_trade` 会对那个队友发 `trade_cancel`；旧脚本换装备时如果正好在和同一个人交易，就会被关掉。修法：照 `end_follow` 加同样的判断。恢复运行时取消行也会对那个队友发 `trade_cancel`（20 秒总超时早已过去），这一点 f31dbca 就有；在进入 `paused_legacy` 时直接丢掉进行中的一笔，可以两处一起解决。

</details>

<details>
<summary>File map</summary>

- `decide/trees/mage.py`：`end_give` 的 `unsure` 记账、`give_learn` 的 `accept_sent`、`give_since` 和 `after_reset`、`receiver_live` 行、`give_open` 的 `last`、删掉整叠的"较小一叠"分支。
- `decide/trees/handoff.py`：`peer_live`、`giver_end`（读 `last`）、收方的 `from_id` 和 `join`、`end` 行的 `unsure`。
- `decide/trade.py`：`view()` 缺键不给默认值、顶层 `not_traded` 算读不懂；`GIVE_ACTIVE` / `TAKE_ACTIVE` 移到这里。
- `decide/execute.py`：`trade_open` 的 `join`。
- `decide/runner.py`、`decide/context.py`：决策记录的 `dry_run`、`ctx.peer`、`end_trade`。
- `decide/tests/test_handoff.py`、`decide/tests/test_trade.py`：`together` 轮次模式和第 1–4、6–9、11 条的测试。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`accept_*`、`TRADE_END`、`after_reset`、`receiver_live`、`stopped` 的中文和检查。
- `docs/design-water-handoff-20261208.md`、`docs/trial-water-handoff.md`、`decide/README.md`、`决策树/Owenfrost-法师-决策树.md`：文档；`reviews/review-water-handoff-20261208.md`：第一次审查。

修复 diff：`git -C C:\Users\Administrator\Desktop\wow-water diff f31dbca c1ba5fd`；整个改动：`git diff 877da51 c1ba5fd`。

</details>

结论：APPROVED
