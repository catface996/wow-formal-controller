# 去掉治疗、法师的开打退后，改为"读条前先停止跟随"

这次改动按用户 2026-12-04 的决定，删掉了治疗（`decide/trees/healer.py`）和法师（`decide/trees/mage.py`）开打时沿来路退后的 C1，连同 `shared.py` 里的 `plan_retreat`、`retreat_step`、`RETREAT_*`，以及控制台的"退后码数"输入框、`poll:set` 的第三个参数和 `writeRetreat`。退后没了以后，开打头几轮服务器跟随常常还开着，所以新增了 `shared.unfollow_first(rule, secs)`。跟随开着时，被包装规则的首选技能如果要读条，这一轮就换成 `stop_follow`；首选是瞬发就照放，只把 fallback 里要读条的技能去掉；移动原样放行。代码本身是对的：按 id 取技能、两边 `cast_time` 的参数顺序、HOLD / None / 非施法动作原样返回都核对过。166 个 Python 测试和 `check.js` 的 1082 项全部通过。

Watch for：正在实战的 5 个决策进程是在 `shared.py`、`healer.py`、`mage.py` 写完之前启动的，跑的是改到一半的版本（日志节点 `C1_stop_follow`，备份和现在的代码里都没有）。控制台也还是改动前的旧界面，它在 12:29:51 把 `decide/config.json` 写回了 `retreat_yd: 5`（确认）。另外，服务器一旦拒绝 `stop_follow`，`memory["follow"]` 就永远不清，治疗每轮重发停止跟随，濒危的 Heal 和法师的变羊再也放不出来。改动前同样的循环只卡 C4 之后，这次扩大到了 C2 和 C3（代码路径确认，假服务器已复现；真实服务器会不会拒绝：可能，历史 335 次全部受理）。

**Verdict**: NEEDS_CHANGES

## High-level view

`unfollow_first` 包在规则外面，只看规则的输出，不改规则本身。效果是濒危时盾和 Desperate Prayer 当轮就放，Heal 晚一轮。上一份审查（`review-trees-20261204.md` 问题 13）建议把 `stop_follow` 整条移到 C2 前面；现在的做法更好，因为瞬发不用陪着等一轮。

这个包装的前提是 `stop_follow` 一定被受理。`memory["follow"]` 只在服务器受理 `stop_follow` 时才清。被拒时它原样留着，下一轮包装又把读条换成 `stop_follow`，没有次数上限，也不会超时。演练模式把每个动作都当成受理，所以演练里不会出现这个循环，也测不出来。

Python 和控制台里的退后删干净了，没有一棵树再读 `decide/config.json`。`fight_clock` 的返回值没变，用它的树不受影响。唯一的残留是治疗 C2 里三处 `flags["mode"]` 判断：`mode` 现在只由排在后面的 C3 设置，这三处成了死代码。`scripts/` 下两个脚本和 `healer-defense.html` 里的 retreat 是旧 teamfight 项目的阶段名，`heal-guard-app/dist` 是 05:22 打的旧 teamfight 控制台包，都和这次改动无关。

开打第一轮的顺序和描述一致：治疗是 C0 → C2 → C3 → stop_follow → C4，法师是 C0 → C2 → C3_group → stop_follow → C4。被打时移动当轮发出，一轮只有一个动作，首选施法失败时剩下的瞬发还能顶上。开打时治疗和法师站在跟随时的位置（离主力 5 码以内），直到被打或被技能命中才由 C3 / C2 处理。这是用户的决定，本报告不把它当作问题。

控制台里 main.js、preload.js、renderer.js 对 `poll:set` 的两个参数一致。`status().settings` 和 `files()` 删掉退后字段后，渲染进程也不再读它们，`check.js` 新加的"不写 decide/config.json"断言能防止写入被加回来。唯一的格式问题是 `main.js:458` 两条语句粘在一行。两份 v2 决策树 md 的 C1 描述和代码一致，第二部分仍描述旧代码的退后，这是对的。`decide/README.md` 治疗一节有两处说法不准，`settings.py` 的注释也和实际文件内容不符。

<details>
<summary>Issues (8)</summary>

1. **[严重｜确认｜已核实] 实战跑的不是这次审查的代码** — 5 个 `decide` 进程 12:25:43 启动，`shared.py` 12:25:45、`healer.py`/`mage.py` 12:25:58 才写完。日志里两场战斗（12:26:42、12:35:58）的开打节点都是 `Owenheal/C_fight/C1_stop_follow`，这个节点在两个版本里都没有。控制台 PID 44600 是 12:16:55 启动的旧 main.js。出事场景：以为实战已经是审查过的行为，实际是一个没人看过的中间版本（从节点顺序看，濒危时盾很可能要晚一轮）；旧界面一按"应用"就重写 `decide/config.json`。改法：由用户在脱战、安全的时候自己重启控制台和 7 个模块。重启后在 `logs/decide_Owenheal.jsonl` 里确认 `started` 晚于 12:25:58，开打节点是 `C_fight/stop_follow` 或 `C2_danger`（why 为 `before a cast bar`），并且没有 `C1_` 开头的节点。
2. **[中｜代码路径确认，真实服务器拒绝：可能｜已复现（假服务器）] `stop_follow` 被拒后每轮重发，濒危 Heal、变羊放不出来** — `decide/trees/shared.py:162-163` 只在受理时清 `memory["follow"]`，`shared.py:237-258` 的 `unfollow_first` 每轮无条件再换成 `stop_follow`，调用处是 `healer.py:429`、`mage.py:535-541`。出事场景：服务器对 `stop_follow` 回 isError（例如不在跟随、跟随已被服务器断开）。主力 15% 时治疗只放出一个盾，之后每轮都是 `stop_follow`，Heal 和 Renew 都没有；法师每轮 `stop_follow`，不变羊也不输出。改动前同样的循环只卡治疗 C4/C5、法师 C4/C5（备份代码已复现），这次扩大到 C2 大治疗和 C3 控制。改法：在 `learn_common` 里给 `stop_follow` 失败计数，连续 2 次失败就当作没在跟随、清掉 `memory["follow"]`；补一个 `game.fail["stop_follow"]` 的测试，断言 3 轮内出 Heal。
3. **[低｜确认｜已核实] `decide/config.json` 不是 `{}`** — 文件现在是 `{"Owenheal": {"retreat_yd": 5}, "Owenfrost": {"retreat_yd": 5}}`，是 12:29:51 由还在运行的旧控制台 `writeRetreat` 写入的（2 空格缩进正是 `JSON.stringify(d, null, 2)` 的输出）。新代码不读这个文件，所以对行为没有影响；正在跑的中间版本还读不读它，无法确定。改法：旧控制台关掉以后再把文件改回 `{}`，否则旧界面一按"应用"又会写回来。
4. **[低｜确认｜已核实] 治疗 C2 里的 `flags["mode"]` 判断成了死代码** — `healer.py:248, 257, 261`。C2 排在 C3 前面，`mode` 只有 C3 设置，所以 C2 执行时它永远是 None。这三处以前靠 C1 设置的 `"retreat"` 起作用，现在读起来像"C2 会照顾正在走向安全点的治疗"，实际不会。改法：删掉这三处判断。如果本意是治疗走向安全点时 C2 不另起移动，就改用 `memory["safe"]` 判断（那是另一件事，不在这次范围）。
5. **[低｜确认｜已核实] 日志里看不出推迟的是哪个技能** — `shared.py:251` 的 why 固定是 `before a cast bar`。控制台关键事件栏显示成"濒危救治：停止跟随"，看不出原本要给谁放 Heal 还是 Lesser Heal。改法：why 带上被推迟的技能名和目标，例如 `before Heal on 2136 (cast bar)`。
6. **[低｜确认｜已核实] 文档几处和代码不符** — `decide/README.md:121` 写"C2 要读条的治疗先发一次停止跟随…瞬发（盾、Renew）照放"。实际上首选是读条治疗时，这一轮整个换成 `stop_follow`，fallback 里的 Renew 不放；"一次"也只在服务器受理时成立。`decide/README.md:137` 还写着"C1、C3 的移动本身就会打断跟随"，`decide/settings.py:2` 说文件是空的。改法：按实际行为改这三处。
7. **[低｜确认] 新包装的测试缺口** — 没有 `stop_follow` 被拒的测试。法师只测了变羊，续羊和烈焰风暴的包装没测。跟随开着时 C2 返回移动（远处队友濒危）或 HOLD（没有能放的技能）的原样放行也没测。改法：补问题 2 的拒绝测试，再补一个法师跟随中开打放烈焰风暴的测试。
8. **[低｜确认] main.js 两条语句粘在一行** — `heal-guard-app/main.js:458` 是 `});ipcMain.handle('config:save', …`，删 `poll:set` 旧尾部时丢了换行。语法上没问题。改法：补回换行。

</details>

<details>
<summary>Details</summary>

## 实战里跑的是改到一半的代码

决策进程只在启动时导入一次决策树（`decide/__main__.py` 的 `from .trees import TREES`）。`runner.py` 会重读 `decide/config.json` 和数据文件，但不热加载代码。下面把进程启动时间、文件修改时间和日志放在一起看：

```
12:16:55       控制台 Electron PID 44600 启动（旧 main.js / renderer，有"退后码数"）
12:23:05       备份 pre-no-retreat-122305
12:24:06       decide/settings.py 写入
12:25:43.87    5 个 decide 进程写 started 记录（树代码此前已导入）
12:25:45       decide/trees/shared.py 写入
12:25:58       decide/trees/healer.py、mage.py 写入
12:26:42       第一场战斗：by = Owenheal/C_fight/C1_stop_follow、Owenfrost/C_fight/C1_stop_follow
12:26:52-27:30 main.js、preload.js、renderer、check.js、smoke.js 写入
12:29:51       decide/config.json 被写成 retreat_yd 5
12:35:58       第二场战斗：仍是 C1_stop_follow
```

`C1_stop_follow` 这个节点名在备份和现在的 `decide/trees/*.py` 里都搜不到。所以进程导入的是两次保存之间的一个中间版本，那个版本把 `stop_follow` 放成了 C1、排在 C2 前面。两场战斗都是第一轮停止跟随，之后 HOLD 或去安全点，没有看到退后移动。按这个顺序，主力濒危时盾很可能要晚一轮，而审查过的版本是当轮放盾。中间版本里还有没有 `retreat_step`、读不读 `retreat_yd`，从磁盘上已经无法确认。

控制台也一样。PID 44600 比 main.js 的修改早 10 分钟启动，界面上还有退后输入框，`poll:set` 还会调用 `writeRetreat`。备份里的 `decide/config.json` 是手写的紧凑格式，现在是 2 空格缩进、每个键一行，正好是 `writeRetreat` 的 `JSON.stringify(d, null, 2) + '\n'`，说明有人在旧界面里按了"应用"。

这不是这次改动的代码缺陷，但它意味着本报告描述的行为现在在游戏里并不成立。按用户的限制，审查期间没有动任何进程。

## `unfollow_first` 的核对结果

```python
def wrapped(c):
    act = rule(c)
    if not (isinstance(act, dict) and act.get("do") == "cast" and c.memory.get("follow")):
        return act                                    # HOLD / None / move / 不在跟随：原样
    def bar(o):
        return secs(c, c.spell(o.get("spell")) or {}) > 0
    if bar(act):
        return {"do": "stop_follow", "why": "before a cast bar"}
    fb = [o for o in act.get("fallback") or [] if not bar(o)]
    ...
```

两棵树的 `cast()` 都把 `spell` 写成技能书条目的整数 `id`，`Executor.spell` 对整数走 `by_id`，取到的是那一级的条目，所以降级的 Lesser Heal 也能判断读条。如果按 id 取不到，"Weakened Soul 后下一轮是 `stop_follow`"这个测试会直接放出 Heal 而失败。治疗传的是 `lambda c, e: cast_time(e, c)`，对应 `healer.cast_time(entry, c=None)`；法师直接传 `cast_time`，签名本来就是 `(c, entry)`。读条时间实际取自 `decide/skills/*.json` 的 `cast_s`：Heal 3.0、Lesser Heal 1.5–2.5、Polymorph 1.5、Flamestrike 3.0；盾、Renew、Desperate Prayer、Fade、Frost Nova、Fire Blast 都是 0。过滤后 fallback 为空时整个键去掉，执行器接受没有 fallback 的施法。用临时脚本把治疗、法师的 50 个测试重跑一遍并检查每轮的规则错误，结果是 0，说明包装没有出过被引擎吞掉的异常。法师 C2 保命只放 Frost Nova 和 Fire Blast，两个都是瞬发，所以那里的包装实际不起作用。

日志里 `by` 仍是原规则的路径，例如 `Owenheal/C_fight/C2_danger` 配动作 `stop_follow`，能看出是"濒危治疗之前先停跟随"，但看不出原本要放的技能（问题 5）。控制台把 `C2_danger` 节点的所有动作都归为关键事件"濒危救治"，所以这次停止跟随也会出现在关键事件栏里。

上一份审查的问题 13 还有一半没解决：法师的 Polymorph 和 Flamestrike 仍然不查 `walking`（发过移动、还没走到）。这次改动只处理了服务器跟随。

## `stop_follow` 被拒时的死循环

`learn_common` 只在 `r.get("ok")` 为真时清 `memory["follow"]`（`shared.py:162-163`）。执行器在两种情况下给出 `ok: False`：服务器回 isError（`mcp.ToolError`），或者连接出错。连接错误是暂时的：`S3` 场景里掉一次连接只多花一轮，第三轮 Heal 就出去了。服务器回 isError 则会一直卡住：下一轮 `memory["follow"]` 还在，包装又把 Heal 换成 `stop_follow`，没有次数上限，没有超时，战斗中也没有别的地方会清它。

用假服务器（`game.fail["stop_follow"] = "ERR you are not following anyone"`）在现在的代码上跑（`s_new.py`）：

```
S1 治疗，主力 15%：r0 盾(fallback 只剩 Renew) → r1…r7 全是 stop_follow（C2_danger，ok=False），没有 Heal，也没有 Renew
S6 法师，要变羊：  r0…r5 全是 stop_follow（C3_group/polymorph），不变羊，也走不到 C4 输出
```

同样的场景在备份代码上跑（`s_old.py`：备份的 `decide` 加上现在的 `collector`、`common`，复制到临时目录）。主力 15% 时是 r0 盾、r1 Heal、r4 再一次 Heal，C2 不受影响；主力 60% 慢慢掉血时卡在 `stop_follow`，C4 不出；法师 r0 照常变羊（边跟随边读条），之后卡在 `stop_follow`，不输出。所以这个循环改动前就有，但只卡 C4 之后。这次 C2 的大治疗和 C3 的续羊、变羊、烈焰风暴也被卡住，后果从"没有常规治疗"变成"濒危只有一个盾"。

现实中会不会发生：旧系统 `wow/teamfight/logs/mcp-debug.jsonl` 里有 335 次 `stop_follow`，全部回 `{"ok": true, "stopped": true}`。旧守护开打时不管在不在跟随都会发 `stop_follow`，所以看起来服务器不检查跟随状态，概率低。但一旦遇到（服务器更新、某种跟随状态下报错），濒危的主力就拿不到 Heal。演练模式下 `learn_common` 把 dry-run 当成受理，`stop_follow` 之后下一轮就读条（`S2`、`S7`），不会循环，也就永远测不出这个问题。

建议改在 `learn_common`，两棵树都能受益：

```python
elif do == "stop_follow":
    if r.get("ok"):
        m["follow"], m["unfollow_fails"] = None, 0
    else:
        m["unfollow_fails"] = m.get("unfollow_fails", 0) + 1
        if m["unfollow_fails"] >= 2:      # 服务器一直不受理：当作没在跟随，读条放行
            m["follow"], m["unfollow_fails"] = None, 0
```

这样最多损失两轮，最坏情况是退回改动前"边跟随边读条"的行为。

## 开打第一轮的顺序

用场景脚本和新测试核对了几种开打情形（跟随开着，`stop_follow` 被受理）：

```
没人濒危、没被打           r0 stop_follow（stop_follow 规则） → r1 站着 Renew / Heal
被打（C3）                 r0 move 去安全点（move_to 结束跟随，memory["follow"] 同时清掉）
主力濒危、盾可用           r0 盾（fallback: Renew） → r1 stop_follow（C2_danger） → r2 Heal
主力濒危、有 Weakened Soul  r0 stop_follow → r1 Heal
自己濒危且被打             r0 Desperate Prayer（fallback: 盾, Renew） → r1 盾 → r2 stop_follow → Heal
法师要变羊                 r0 stop_follow（C3_group/polymorph） → r1 Polymorph
```

对照用户规则：每轮只出一个动作，被打时移动当轮发出，濒危时盾当轮放出，Heal 比"边跟随边读"晚一轮。和改动前比，只要有退后点，改动前的第一轮就是 C1 的移动，走路期间 C2 只能放瞬发，大治疗要等退后走完。所以在濒危这条路径上，这次改动没有让任何场景多等。首选的瞬发失败时，过滤后留下的瞬发 fallback 还能顶上；下一轮失败的技能被标成暂不可用，首选落到读条治疗，再按上表的顺序走。C3 没改，被打时仍只去来路上的安全点。

`fight_clock` 去掉 `plan_retreat` 以后，坦克和盗贼开打时也不再算一个用不到的退后点。

## 退后的残留

在 `decide/`、`common/`、`collector/`、`heal-guard-app/`（不含 `dist`、`node_modules`）里搜 `retreat`、`RETREAT`、`退后`、`C1_`，剩下的只有注释、文档、渲染进程 `NODE` 里给旧日志用的 `C1_retreat: '开打退后（已去掉）'`、`check.js` 里"没有 retreatYd"的断言，以及盗贼自己的 `C1_survive`。`c.setting(...)` 已经没有调用方，`decide/config.json` 写什么都不影响决策。

C2 里的死代码在 `healer.py:248, 257, 261`：

```python
instant = bool(c.flags.get("mode") or c.flags.get("walking"))   # mode 永远是 None
if c.flags.get("mode"): return HOLD                              # 永远不走
if not c.flags.get("mode"): act = go(...)                        # 永远走
```

以前 C1 在 C2 之前设置 `mode = "retreat"`，这三处让 C2 在退后途中只放瞬发、不另起移动。现在 `mode` 只有 C3 设置（`"safe"`），C2 先执行，三处判断都不起作用。C4、C5 排在 C3 后面，它们读 `mode` 仍然有效。

## 测试

新测试断言的是新行为。治疗 `FightStart` 的三个测试分别断言：开打第一轮由 `stop_follow` 规则发出停止跟随，之后 5 轮没有移动；濒危时第一轮是盾且 fallback 只剩 Renew，第二轮是 `C2_danger` 发出的 `stop_follow`，第三轮是 Heal；被打时第一轮就是 C3 的移动。法师新测试断言第一轮是 `C3_group/polymorph` 发出的 `stop_follow`，第二轮是 Polymorph。删掉的退后测试没有带走别的覆盖："跟随中开打"由这三个新测试接替；"走路中只放瞬发"仍由 `RegularHeal.test_out_of_range_walks_in_then_renews` 覆盖（先移动，下一轮只放 Renew 而不是 Heal）。两个 Sim 都把 `settings.of` 打成 `{}`，不读真实的 `decide/config.json`。

没测到的：`stop_follow` 被拒（问题 2）；法师续羊和烈焰风暴在跟随中的包装；跟随开着时 C2 返回移动或 HOLD 的原样放行。

</details>

## 结论

这次改动可以保留。退后删得干净，`unfollow_first` 的实现正确，开打时的行为也比改动前好：濒危时瞬发当轮放出，不用先走完退后再放大治疗。上实战前要做两件事。第一，在脱战的安全时机重启控制台和 7 个模块，让审查过的代码真正跑起来，再按问题 1 的方法从日志确认；旧控制台关掉以后把 `decide/config.json` 改回 `{}`。第二，修问题 2：给 `stop_follow` 失败加上限，并补一个服务器拒绝 `stop_follow` 的测试。这个问题触发概率低，但一旦触发，濒危的主力只能拿到一个盾。问题 3–8 都是低优先级的清理，可以和下一次改动一起做。

复现脚本只用假服务器和临时目录，不写项目文件：`C:\Users\Administrator\AppData\Local\Temp\nr_review\s_new.py`（现在的代码，在项目根目录运行）、`s_old.py`（备份代码，在 `nr_review\old` 里运行）、`errs.py`（检查测试中是否有被吞掉的规则错误）。

<details>
<summary>File map</summary>

- `decide/trees/shared.py` — 删 `plan_retreat`、`retreat_step`、`RETREAT_*`；`fight_clock` 不再规划退后；新增 `unfollow_first`
- `decide/trees/healer.py` — 删 C1_retreat；C2_danger 套 `unfollow_first`；注释更新
- `decide/trees/mage.py` — 删 `c1_retreat`；C2_survive、refresh_sheep、polymorph、flamestrike 套 `unfollow_first`
- `decide/settings.py` — 注释示例去掉 `retreat_yd`
- `decide/config.json` — 和备份不同：现在是旧控制台写的 `retreat_yd: 5`，不是 `{}`
- `decide/tests/test_healer.py` — Sim 去掉 `retreat_yd`；`FightStart` 重写为三个跟随中开打的测试
- `decide/tests/test_mage.py` — Sim 去掉 `retreat_yd`；新增跟随中开打先停跟随再变羊的测试
- `heal-guard-app/main.js` — 删 `RETREAT_*`、`writeRetreat`、`decideConfig`；`poll:set` 只收两个参数
- `heal-guard-app/preload.js` — `setPoll` 两个参数
- `heal-guard-app/renderer/renderer.js` — 不再读写退后码数；`C1_retreat` 标签改为"已去掉"
- `heal-guard-app/renderer/index.html` — 删"退后码数"输入框
- `heal-guard-app/test/check.js` — 删退后断言，加"不写 decide/config.json"
- `heal-guard-app/test/smoke.js` — 选择器去掉 `#retreat-yd`
- `decide/README.md`、`决策树/README.md`、`决策树/Owenheal-治疗-决策树.md`、`决策树/Owenfrost-法师-决策树.md`、`heal-guard-app/README.md`、`README.md` — 说明退后已去掉、跟随中先停跟随

完整对比：`git diff --no-index <备份>\pre-no-retreat-122305\<文件> <项目>\<文件>`。

</details>
