# 安全站位日志（spotlog）：治疗、法师、盗贼的每次选点写进守护日志、控制台和复盘脚本

这次改动响应用户 2026-12-04 的要求"所有角色的安全站位的日志，都要打印出来，方便复盘也验证"。10 条会选点的规则（治疗 C3_safe_spot、C2_danger/los、C2_danger/approach、C4_heal/los、C4_heal/approach；法师 C2_survive、C3_walk_off、C4_los、C4_step_in；盗贼 C4_threat）在 `go()` 之前调 `spotlog.pick / none / void`，各自的 prepare 每轮调 `spotlog.track()` 跟踪当前这一个点，产生 arrived / check / away / end；runner 在动作行之后把 `ctx.flags["spot_log"]` 写进 `logs/decide_<角色>.jsonl`，控制台归到「安全站位」关键事件，`scripts/spot_report.py` 做复盘汇总。最重要的一条要求"日志不能改变任何决策"已经核实：除了逐行对照，还用改动前后两份代码跑了同样的 400 场随机五人战斗（120 000 个角色轮次，含故意构造的怪数据），每一轮的动作和决策节点完全一致，没有新增规则错误，原有 323 个测试全部通过。问题都出在日志的准确性和健壮性上。

Watch for：跟踪的点和角色实际在走的点会脱节，产生假的「越走越远」、漏记的「到位」和假的「12 秒没走到」（中，已复现）；spotlog 一旦抛异常，prepare 后半段整段被跳过，法师当轮没有目标、治疗当轮不标记到位，日志就改变了决策（中，故障注入已复现，目前没找到能触发它的真实输入）；另有无主力时不写锚点、复盘脚本丢 void 行、控制台英文残留等低级别问题。

**Verdict**: NEEDS_CHANGES

## 高层视图

三棵树里的改动只做"算完再记"，新加的 flags 键（`safe_cands`、`safe_n`、`save_cands`、`los_ring`、`spot_log`）和 memory 键（`spot_track`、`spot_none`）没有任何规则读。新旧代码逐轮对跑 0 分歧，所以现在这版不会改变决策。

健壮性的缺口在于 spotlog 本身不设防。引擎把整个 prepare 当作一个节点：`track()` 抛异常时，它后面的记账全部跳过（法师的 `sheep_update`、`pick_target`，治疗的安全点到位标记、`on_main`、视线失败窗口清理）；规则里的 `pick / none / void` 抛异常时，这条规则当轮作废。模糊测试没触发任何异常，但这正是用户最在意的那条线，加一层保护的成本很低。

跟踪模型是"一个角色同时只跟踪最后一次 pick 的点"，只有 pick 能改它。规则续走自己记着的点时不调 pick，规则放弃走位（停下读条、血回来了、怪走了）时也不通知 spotlog，于是跟踪的点可能是角色已经不去的点。复现里治疗续走安全点，日志却给中途选过的视线点记了一条「越走越远！多半是点不在可走的地面上」，安全点的到位一条都没记。这正好削弱了 away 事件要服务的复盘场景。

记录的事实偏差都在边角：没有主力时治疗的安全点锚定最近的队友，日志却不写锚点；法师 C3_rescue 的走近记成 `C4_step_in`；none 行的 fallback 是规则的打算，公共冷却里会被外层包装吞掉；同一个点在 C2_danger/los 和 C4_heal/los 之间来回会重复记 pick。盗贼打断施法者的那段走位要不要算"安全站位"，需要用户定。

控制台格式化了模糊测试的全部 8 446 行 spot 线，没有出错。问题在文字和容量：6 条规则的原因字符串没翻译，界面中英混排；几个淘汰原因写死了"治疗""主力"，锚点换人就不对；安全站位和其他关键事件共用 2 000 行上限，打久了会把死亡、错误挤掉；演练模式的 spot 行和实战的看不出区别。

复盘脚本只在 void 行的规则与最近一次 pick 相同时才挂到那次选点下，其余的直接丢掉，模糊测试里治疗的 197 条 void 丢了 40 条。测试删掉日志就会失败，但没覆盖 4 条走位规则、跟踪点被替换后续走、无主力锚点、spotlog 抛异常，spot_report 没有测试。

<details>
<summary>Issues (17)</summary>

1. **[中] spotlog 异常会改变决策**（确认，故障注入）— `track()` 在 prepare 中间（`healer.py:243`、`mage.py:437`、`rogue.py:259`），抛异常时后面的记账被 `tree.py:52-56` 整段跳过，法师当轮没目标；把 track 挪到 prepare 末尾，spotlog 入口统一捕获异常写 log_error。
2. **[中] 跟踪点和实际走位脱节**（确认，`repro_track.py`）— 续走（`healer.py:404`、`mage.py:501`）不调 pick、放弃走位不通知，产生假 away、漏 arrived、假 timeout；`track()` 按 `memory["move"]` 判断被取代并写 end，续走处加 resume。
3. **[低] 无主力时不写锚点**（确认，`repro_anchor.py`）— `healer.py:423/427` 传 `main` 的名字，选点却按最近队友（`healer.py:155-160`）；让 `anchor()` 同时返回名字。
4. **[低] C3_rescue 的走近记成 C4_step_in**（确认）— `mage.py:338` 写死规则名；`hit()` 加 rule 参数。
5. **[低] none 的 fallback 是打算**（确认）— 公共冷却里 Fade / 冰霜新星 / 火焰冲击被 `no_cast_in_gcd` 吞掉，日志仍写"改为"；字段改为 plan 或补实际动作。
6. **[低] 同一个点换规则重复记 pick**（确认，36/193）— `spotlog.py:128` 去重要求规则相同；按点和走位类别去重。
7. **[低] 走近 / 视线走位的到位不记目标**（建议）— arrived / check 补目标距离和能否看到。
8. **[低] 盗贼打断施法者的走位没有日志**（需用户确认）— `rogue.py:305-335`、`rogue.py:240` 不在覆盖范围内；问用户是否算"安全站位"。
9. **[低] none 限频签名不含触发原因、规则间共用**（确认）— `spotlog.py:154-158`；签名加触发类别，memory 按规则分开。
10. **[低] 控制台原因没翻译、锚点文字写死**（确认，2 210/3 375 次 pick）— `renderer.js:146-177`；Python 带结构化原因，控制台按结构翻译，淘汰原因写"离锚点"。
11. **[低] 关键事件 2 000 行上限共用**（很可能）— `renderer.js:5`；arrived / check / end 只进全量日志，或分类设上限。
12. **[低] 演练行没有标记**（确认）— `runner.py:282-283` 不带 dry_run；加字段和"演练"徽标。
13. **[低] 全量日志里 spot 行没有彩色左边框**（确认）— `styles.css:151-155` 补 `.ln.k-spot`。
14. **[低] spot_report 丢 void**（确认，40/197）— `spot_report.py:45-58`、`86-92`；按 rule 挂到该规则最近一次 pick，loose 里非 none 行也打印。
15. **[低] spot_report 每个日志读两遍**（确认）— `spot_report.py:132`；复用第一次读的结果。
16. **[低] 测试缺口**— 补 C2_danger/approach、C4_heal/approach、C4_los、C4_step_in、续走 / 放弃走位、无主力锚点、spotlog 抛异常、spot_report 的测试；`test_spotlog.py:232` 加 away。
17. **[低] 文档和代码不一致**— `decide/README.md:351-356`（end 的说法、点来源、候选信息、淘汰原因、限频）、`KEY_TIP.spot`、`heal-guard-app/README.md:53/56`、`spot_report.py` 文档字符串。

</details>

<details>
<summary>Details</summary>

### 决策不变：逐行对照和新旧 A/B 对跑

逐行对照里需要想一下的几处如下。`safe_candidates`（`decide/trees/healer.py:355-387`）原来按 同地图 → 离锚点 → 作废点 / 地面技能 → `spot_ok` → 就在脚下 的顺序 `continue`，现在按同样的顺序给出第一个淘汰原因，"就在脚下"仍然最后判；排序键从"距离"变成"(距离, n)"，n 唯一且递增，结果与原来的稳定排序相同。`c3_safe`（`healer.py:398-432`）新增的 `repick` 只是给原来"落到重新选点"的路径起名，`main = c.main` 提前没有副作用，`fade` 的值就是原来的条件表达式。`save_point`（`decide/trees/mage.py:248-281`）在后备圆圈的 `clear_spot` 之后立刻读 `flags["spot_why"]`，中间没有别的 `clear_spot`；`los_spot` 和 `hit()` 也是紧挨着读。`c2_survive`（`mage.py:515-525`）里 `nova_ok` 为真时不调 `blast()`，`blast()` 不改状态。`c3_walk_off` 的 `if to` 换成 `to is None`，`save_point` 只返回非空列表或 None。盗贼 `prepare`（`decide/trees/rogue.py:257`）调用的是同一个 `fight_clock`。

为了不只靠读代码，我把备份里的 `decide/` 和当前的 `common/`、`collector/` 拼成"旧版"，当前代码拼成"新版"，用 `decide/tests/party.py` 的五人真守护 + Pipeline + 假服务器跑同样的随机战斗：400 个种子，每场 60 轮，随机的走速（0 / 3 / 7 码一轮）、怪的转火和移动、12% 轮次注入视线失败（治疗和法师）、地面技能（含 center 为空、radius 为空）、没有位置或名字的怪、只出现在 status 里的攻击者、整条主力链死亡（无主力）。120 000 个角色轮次里动作和节点全部一致；规则错误只有两边一模一样的旧问题（无名怪让法师 `frost_nova` 的 join 报 TypeError、坦克 `wait_coming`），来自我注入的数据，与本次无关。脚本是 `%TEMP%\review_spotlog\ab.py` 和 `cmp.py`。

### spotlog 出错时会改变决策（中，故障注入已复现）

`decide/tree.py:49-57` 的 Group 把 prepare 整个包在一个 try 里：

```python
if self.prepare is not None:
    try:
        self.prepare(ctx)
    except Exception as e:
        _err(errors, f"{path}:prepare", e)
```

三棵树都把 `spotlog.track()` 放在 prepare 中间（`healer.py:243`、`mage.py:437`、`rogue.py:259`）。只要 `track()` 或它调用的 `state() / hitters() / nearest_fight_mob()` 抛一次异常，后面的记账就全部跳过：法师那一轮没有 `flags["tgt"]`（`pick_target` 在 `mage.py:450`），也不更新变羊状态；治疗那一轮不把安全点标成到位，`on_main` 和视线失败窗口不清理。`state()` 只在写 arrived / check / away 时调用，这类 bug 会在每次这些事件的那一轮发作；写在每轮都走的 gap 计算里的 bug 则每轮发作。我用 `mock.patch.object(spotlog, "state", side_effect=KeyError)` 模拟 `state()` 里的 bug（`%TEMP%\review_spotlog\repro_blast.py`），法师保命走位结束后：

```
第 3 轮  正常: C4_nuke 施法 2137 → A     | state() 出错: C6_nothing, errors=['Owenfrost:prepare']
第 6 轮  正常: C0_casting                 | state() 出错: C6_nothing, errors=['Owenfrost:prepare']
```

规则一侧也一样：`pick()` 在 `go()` 之前调用（例如 `healer.py:422-425` 先写 `m["safe"]` 再 pick 再 go），pick 抛异常，这一轮的移动就丢了。

我没找到能在真实数据上触发异常的输入：collector 把 mob id、cast.target 都规范成字符串或 None（`collector/record.py:78-86`），`dist()` 对 None 返回 inf，`_r()` 把 inf 变成 None，runner 的 `log()` 用 `default=str`。所以这是加固，不是现行 bug。修法有两步：把 `track()` 挪到三个 prepare 的最后一行；给 spotlog 的公开入口（pick / none / void / track）套一个装饰器，捕获 Exception 后写一条 `{"spot": "log_error", "error": ...}`（同一种错误只写一次）并丢掉当前跟踪点，保证日志不会让规则或 prepare 少做事。再补一条测试：让 spotlog 的函数抛异常时跑一遍现有场景，断言动作不变。

### 跟踪点和实际走位脱节（中，已复现）

`spotlog.track()`（`decide/trees/spotlog.py:168-200`）只认 `memory["spot_track"]`，而这个值只在 `pick()`（`spotlog.py:125-148`）里改。两类情况会让它指着一个角色已经不去的点。

第一类是续走。C3 的安全点没到时直接 `go(c, s["to"], ...)`（`healer.py:404`），法师保命走位途中 `go(c, sv["to"], ...)`（`mage.py:501`），都不调 pick。只要这段时间里别的规则 pick 过一次，跟踪点就被换走了。复现脚本 `%TEMP%\review_spotlog\repro_track.py`（真实 `healer.TREE` + `test_healer.Sim`，治疗挨打，一轮走 3 码；"读到的位置"是守护这一轮读到的位置）：

```
轮   读到的位置   节点           动作                                   spot 行
r00  (55,0)      C3_safe_spot   move (40,0)                            pick C3_safe_spot (40,0)
r01  (52,0)      C2_danger      move (54.7,27.0)，法师濒危看不到       pick C2_danger/los，替换 (40,0)
r03  (52.6,6.0)  C3_safe_spot   move (40,0)，危险过去，续走（不写 pick）
r06  (44.5,2.1)  C3_safe_spot   move (40,0)，3 秒重发                  away C2_danger/los：离点 26.9，最近 21.1   ✗ 假的
r07  (41.8,0.8)  C3_safe_spot   move (35,0)，到了 (40,0)，6 秒后还挨打重选   pick C3_safe_spot (35,0)；(40,0) 的 arrived 没写   ✗
```

控制台对那条 away 的文字是"越走离点越远！……多半是点不在可走的地面上，服务器在绕路"，复盘的人会去查一个并不存在的寻路问题；而安全点到底有没有走到、到了之后还挨不挨打，日志里没有。

第二类是放弃。治疗在 C2 濒危救治里为了读条停步（`S.stop_here`，`healer.py:348`），法师血量回到 60% 以上时直接 `m.pop("save")`（`mage.py:491-493`），盗贼身上的怪被坦克拉走后改回 attack（很可能，未单独复现），这些都不通知 spotlog。跟踪继续等，最后写"12 秒没走到，算到位"（timeout），或者在角色走去别处时写 away，或者在已经离开的地方写 check。模糊测试（150 场，`mismatch3.py`）里，治疗 1 026 次 pick 中有 17 次在到位前出现"最后一次移动已经指向别处"，绝大多数来自 C2 停步读条；法师 221 次里 1 次，盗贼 10 次里 0 次。第一类续走在随机测试里很少出现，但它的条件是治疗挨打时又遇到队友濒危、看不到人，正是最需要复盘的那种战斗。

修法放在 `track()` 一处，几条规则都受益：每轮先看 `memory["move"]`（learn 已经在 prepare 开头更新过），最后一次发出的移动离跟踪点超过 `MOVE_SAME_YD`，或者上一个动作是 attack / follow / 停步，就写一条 `{"spot": "end", "why": "superseded", "by": <新目的地或动作>}` 并关闭跟踪；`away` 只在最后一次移动仍然指向跟踪点时判。续走的两处再加一个不写 pick 行的 `spotlog.resume(c, rule, to)` 把跟踪点指回去，A 的到位和复查才记得上。

### 记录的事实和覆盖范围

用户点名要核对的几项没有问题：`hitters()`（`spotlog.py:55-62`）与治疗的 `attackers()` 逻辑相同；`safe_candidates` 和 `save_point` 的"合格 + 各原因淘汰 = 一共"成立，后备圆圈按 13 个角度计；`trail_n` 是排序后第一个点的轨迹序号。偏差在下面几处。

**无主力时不写锚点（低，已复现）。** `c3_safe` 传的是 `anchor=main["name"] if main else None`（`healer.py:423`、`427`），而选点用的是 `anchor(c)`（`healer.py:155-160`）：没有主力（坦克、骑士、盗贼都死了或不在附近）时锚定最近的队友。`repro_anchor.py` 里法师在 (30,0)，治疗的安全点按"离法师 30 码以内"选出，pick 行却没有 anchor，arrived / check 也就没有"离锚点几码、看不看得到"。修法：让 `anchor()` 同时返回名字，pick / none 用同一个名字。

**C3_rescue 的走近记成 C4_step_in（低，已复现）。** `hit()`（`mage.py:333-341`）被 `c3_rescue`（`mage.py:708`）和 `c4_nuke` 共用，规则名写死为 `"C4_step_in"`。模糊测试里出现了 `C4_step_in: rescue Owenheal from Mob m1: out of range`，按规则名找决策树节点复盘时会找错。修法：`hit()` 加一个 rule 参数，C3_rescue 传 `"C3_rescue/step_in"`。

**none 行的 fallback 是打算，不一定是动作（低，读代码确认）。** `c3_safe` 外面包着 `no_cast_in_gcd(c3_safe, hold=False)`（`healer.py:551`，定义在 `shared.py:496-508`），公共冷却里选出的 Fade 会被换成 None；法师 C2_survive 包在 `casts()` 里，冰霜新星 / 火焰冲击在公共冷却里变成 HOLD。none 行照样写"改为：放渐隐（Fade）"，而且同样的签名 5 秒内不再写，真正放出 Fade 的那一轮没有对应记录。修法：字段改名为 `plan`（控制台写"打算"），或者在 runner 里根据本轮实际动作补一个 `done` 字段。

**同一个点换规则会重复记 pick（低，已复现）。** 去重条件要求规则相同（`spotlog.py:128`）。治疗在濒危线 20% 上下时，C2_danger/los 和 C4_heal/los 对同一个人算出同一个视线点，每次换规则都写一条新的 pick，附带"换掉 1 秒前选的……（没到位）"。模糊测试里 193 次跨规则替换中 36 次两个点相距不到 4 码。修法：去重只看点和走位类别（los / approach / safe），规则不同只更新跟踪里的 rule。

**走近 / 看到目标的到位记录不说目标（低，建议）。** C4_step_in 和 C4_los 的 pick 行有 `target`，但 arrived / check 只有血量、谁在打它和锚点；验证"到位后够不够得着、看不看得到目标"需要目标的距离和 `seen_by`。修法：跟踪里存下 target id，`state()` 时补上距离和能否看到。

**盗贼打断施法者的走位没有日志（低，需用户确认范围）。** C2_interrupt（`rogue.py:305-335`）用 `spot_ok` 判断跑去打断施法者这段路是否安全（路上或旁边有没开打的怪就不跑），然后 `go(c, x["pos"])`，这个决定和这段走位都不写 spot 行；绕到怪背后的走位（`rogue.py:240`）也不写。README 明确写盗贼只覆盖 C4_threat，"所有角色的安全站位"是否包括这两种，需要用户定。

### 限频和日志量

none 的限频签名是"规则 | fallback | 淘汰原因的键集合"（`spotlog.py:154`），5 秒（减 0.5 秒余量）内同签名不重复写。签名不含触发原因，"被怪打"变成"被读条瞄准"时 5 秒内不会再写；`memory["spot_none"]` 由所有规则共用，法师的 C2_survive 和 C3_walk_off 在相邻轮次交替找不到点时会互相打破限频（低，读代码确认）。

日志量：模糊测试每场 60 轮（约 1 分钟战斗），治疗平均 16.1 行、p90 41 行、最多 67 行；法师 4.9 / 13 / 26；盗贼 0.2 / 0 / 6。pick 行平均约 570 字节（最大约 800），arrived 约 300，none 约 370-480。最坏情况治疗每分钟 30-40 KB，动作行本来就是每轮一条，总量最多翻一倍左右；日志不轮转是早就记下的问题。这个模糊测试比真实战斗狠（12% 轮次注入视线失败）：最忙的几场里，治疗到达视线点后因为 8 秒窗口里的视线失败还在，每轮又换一个点，这是改动前就有的行为，新日志让它看得见了。内存方面每个守护只多一个 `spot_track` 和一个 `spot_none` 字典，不增长。

### 控制台显示

用真实 `renderer.js`（与 `test/check.js` 同样的 vm 桩）格式化模糊测试的全部 8 446 行 spot 线（`%TEMP%\review_spotlog\render_fuzz.js`），没有抛错，也没有 undefined / null / NaN；`node test/check.js` 35 545 项通过。

**原因字符串没翻译（低，已复现）。** `spotWhy`（`heal-guard-app/renderer/renderer.js:151-164`）只认 C3、C2_survive、C3_walk_off、C4_threat 的原因写法。C2_danger/*、C4_heal/*、C4_los、C4_step_in 的原因原样显示，例如"治疗看不到濒危的人，换位置：danger Owentank 43% (3 s: 19%): no line of sight"、"法师走近到射程内：rescue Owenheal from Mob m1: out of range"。模糊测试里 3 375 次 pick 有 2 210 次是这种中英混排。另外 `SPOT_DROP`（`renderer.js:146-148`）把 `anchor_range` 写成"离治疗不在 15–30 码"、`anchor_far` 写成"离主力超过 30 码"，可法师的锚点在治疗死后是主力，治疗没有主力时锚点是最近的队友；`spotSource` 对 `beside_tank` 写死"坦克身旁 3 码、背向怪的一侧"（`renderer.js:177`），没用记录里的 `spot_rule`。修法：Python 侧在 pick 里另带结构化的 `why_kind` 和参数（谁、血量、预计血量），控制台按结构翻译；淘汰原因用"离锚点"并在行里写出锚点名字。

**关键事件上限共用（低，很可能）。** 关键事件面板 `MAX_KEY = 2000`（`renderer.js:5`）由所有类别共用，spot 行没有 sig、不折叠。按模糊测试 p90 的速度（治疗加法师每分钟约 54 行），打 35-40 分钟后，更早的濒危救治、死亡、错误就被挤出关键事件面板。修法二选一：只让 pick / none / void / away 进关键事件，arrived / check / end 只进全量日志；或者按类别分别设上限。

**演练模式看不出来（低，读代码确认）。** runner 写 spot 行时（`decide/runner.py:282-283`）不带 dry_run，`formatSpot`（`renderer.js:224-227`）也没有"演练"标记。演练时角色不走，每次 pick 两三轮后都会记"走不动（卡住），算到位"，在关键事件里和实战的卡住一模一样。修法：`self.dry_run` 时给每行加 `"dry_run": true`，控制台加"演练"徽标。

另有一处外观缺口：全量日志里 danger / polymorph / death / main / error 都有彩色左边框（`styles.css:151-155`），spot 只加了关键面板的 `.kb-spot` 和 `.kc-spot`。

### 复盘脚本 spot_report.py

**void 行被丢掉（低，已复现）。** `episodes()`（`scripts/spot_report.py:45-58`）只在 void 的规则等于最近一次 pick 的规则时才挂上去，否则放进 loose，而 loose 只打印 none（`spot_report.py:86-92`），汇总里的"voided"也只数挂上的。治疗的 void 来自 C3（到了安全点看不到主力），这时最近一次 pick 常常是 C4_heal/los 或 C2_danger/los。把模糊测试的日志喂给脚本（`--logs`），治疗 197 条 void 只统计到 157 条。修法：void 按 rule 挂到这个规则最近一次 pick 上；loose 里不是 none 的行也打印出来。

`main()` 为了判断"一行都没有"把每个角色的日志又完整读一遍（`spot_report.py:132`）。日志不轮转，单个文件已近 1 MB，每次运行读两遍，改成复用第一次的结果即可（低）。除这两处外，脚本在模糊测试日志上 verbose 和 `--summary` 两种模式都没出错。

### 测试覆盖

`decide/tests/test_spotlog.py` 断言的是日志内容本身，删掉日志就会失败。它覆盖了 C3 的全部事件（含候选计数、重发不重记、none 限频、void 后重选、end）、一条视线走位的 pick 和 away、法师 C2_survive 和 C3_walk_off、盗贼 C4_threat、脱战不写；`test/check.js` 覆盖了 7 种事件的显示。

Not tested：C2_danger/approach、C4_heal/approach、C4_los、C4_step_in（包括从 C3_rescue 进来）；跟踪点被别的规则替换后续走原来的点（上面的复现）；停步读条、血回来后放弃走位；无主力时的锚点；spotlog 抛异常时决策不变；演练模式；spot_report.py 完全没有测试。"决策不变"目前只靠原有树测试没改、仍然通过来间接保证。`test_module_names_its_events`（`test_spotlog.py:231-233`）列的事件里没有 away。

### 文档和代码不一致（低）

`decide/README.md:356` 对 end 的描述"还没结束战斗就结束了"读不通，代码的意思是"跟踪的点还没复查完，战斗就结束了"。第 351 行的点来源只列了轨迹、锚点圆圈、坦克身旁，漏了 C4_los 的"目标和看得到它的队友之间的连线上"和 C4_step_in 的"目标周围的圆圈"；同一行说每条 pick 都有"候选点一共几个、合格几个"，C4_los 和 C4_threat 实际上没有候选信息；淘汰原因列表漏了 `other_map`、法师的 `anchor_range` 和 approach 的 `anchor`。第 352 行"原因和替代动作不变时"应写明是淘汰原因的种类（见限频一节）。控制台的 `KEY_TIP.spot` 没提 away 和 end。`heal-guard-app/README.md:53`、`56` 列出的关键事件类别里还没有「安全站位」。`spot_report.py` 的文档字符串承诺每次 pick 下列出 void，实际会丢。

</details>

<details>
<summary>文件清单</summary>

- `decide/trees/spotlog.py`（新）：事件函数 pick / none / void / track，事实函数 hitters / trigger / state / candidates / ring / mob_ref。
- `decide/trees/healer.py`：`safe_candidates` 记淘汰原因和轨迹序号；新增 `safe_why`；`c3_safe` 写 pick / none / void；`los_spot` 记圆圈半径；C2_danger 和 C4_heal 的 los / approach 走位写 pick；prepare 调 track。
- `decide/trees/mage.py`：`save_point` 记淘汰原因和后备圆圈统计；`c2_survive`、`c3_walk_off` 写 pick / none / void；`hit()` 的走近和 `c4_los` 写 pick；prepare 调 track。
- `decide/trees/rogue.py`：prepare 接住 fight_clock 的 ended 并调 track；`c4_threat` 写 pick。
- `decide/runner.py`：动作行之后写 `ctx.flags["spot_log"]`。
- `heal-guard-app/renderer/renderer.js`：`formatSpot`、`spotText` 和翻译表，关键事件类别 spot。
- `heal-guard-app/renderer/styles.css`：`.kb-spot`、`.kc-spot`。
- `heal-guard-app/test/check.js`：spot 行的显示检查。
- `scripts/spot_report.py`（新）：只读的复盘报告。
- `decide/tests/test_spotlog.py`（新）；`decide/README.md`：站位日志一节。

完整差异：`git diff --no-index C:\Users\Administrator\Desktop\wow-formal-control-backup-20261204-merge\pre-spot-log-173948\<路径> C:\Users\Administrator\Desktop\wow-formal-control\<路径>`。复现和模糊测试脚本都在 `C:\Users\Administrator\AppData\Local\Temp\2\review_spotlog\`：`ab.py` / `ab2.py` / `cmp.py`（新旧对跑）、`repro_track.py`、`repro_blast.py`、`repro_anchor.py`、`mismatch3.py`、`stats.py`、`render_fuzz.js`、`fuzzlogs\`（喂给 spot_report 的日志）。

</details>

## 结论

NEEDS_CHANGES。上线运行本身没有风险：新旧代码在同样的输入下决策完全一致，也没找到能让日志抛异常的真实输入，现在就可以重启守护开始收集 spot 行。但下面两项修好之前，away、arrived、timeout 这几类事件不能直接当复盘结论用，日志和决策之间也还缺一道隔离。

必须修：

1. spotlog 不能影响决策（中）：`track()` 挪到三个 prepare 的最后；spotlog 公开入口捕获异常，写一条 log_error 并丢掉跟踪点；加一条"spotlog 抛异常时动作不变"的测试。
2. 跟踪点要跟着实际走位（中）：`track()` 发现最后一次移动不再指向跟踪点（或者改成 attack / follow / 停步）时写 end（superseded）并关闭；C3 和 C2_survive 续走时调一个不写 pick 的 resume；away 只在仍然朝跟踪点走时判；把上面的复现写成测试。

建议修（低）：无主力时写出实际锚点；C3_rescue 的走近用自己的规则名；none 的 fallback 标成"打算"；跨规则同一个点不重复记 pick；控制台翻译剩下 6 条规则的原因、修正写死的锚点文字；关键事件里只放 pick / none / void / away，或者分类设上限；演练行打标记；spot_report 不丢 void、不重复读日志；补 4 条走位规则和 spot_report 的测试；改 README 和控制台说明。

上线时注意：现在跑着的 decide 守护是 15:52 启动的旧代码，要在脱战时重启才会写 spot 行；控制台是从源码启动的（`electron . --start-all`），重新加载窗口就能显示「安全站位」；`heal-guard-app/dist` 里打包的 `app.asar` 是 05:21 的旧版本，用打包版会把 spot 行显示成「其他」。
