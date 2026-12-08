# 长途移动：友方主城里的稀有 / 精英怪只算 15 码内（5d464e2）

审查范围：工作树 `C:\Users\Administrator\Desktop\wow-lm-capital`，分支 `longmove-capital-rares`，`git diff a3e1ea6 5d464e2`（一个提交 5d464e2）。严重程度分 必须修 / 建议修 / 小问题；把握程度分 已确认（读代码，或用测试里的模拟世界、本机小实验复现）/ 很可能 / 可能。只读审查：没有改代码、没有提交、没有启动或重启任何进程、没有调用游戏工具。在线只读了主目录的 `logs\longmove.jsonl`、`data\longmove\danger.json`，以及 `GET 8771 /api/sightings`（含 `atlas=1`）和 `GET 8772 /api/longmove/danger`。另外误读了一次主目录的 `data\atlas.json`（只读）；文中用到的名录数据都改用 `atlas=1` 接口重新取过。为核对"没有游泳数据"，加载了 `look`、`path_plan` 两个工具的说明（只读说明，没有调用）。`python -m unittest discover -s longmove/tests -t .` 283 个全部通过；`import longmove.config, longmove.__main__, longmove.engine, longmove.live, longmove.http` 正常。实验脚本放在 `%TEMP%\rv_capital`（不在仓库里）：新旧两版 `danger.py` 的差分、混合位置和 zone 来回变的场景（文中 A–E），以及 7 个单点变异。行号对应 5d464e2。

这个提交用的是 Supervisor 给的第二种办法。稀有、精英、稀有精英、首领这几种生物（敌对 NPC 和守卫不算），只要位置是在 `danger_capitals`（Stormwind City、Ironforge、Darnassus）里看到的，就按 `danger_capital_yd`（15）和平常半径中较小的那个判断。终点、后几段步行、规划路线（记忆和视野两部分）、走路前方，五处检查都用这条规则。记忆的每个位置多存一项 zone，取离它最近的队员当时的 status zone；旧的 4 项位置读进来时 zone 为 None。2026-12-08 13:06 那趟（从铁炉堡飞暴风城，航点离 Sewer Beast 57 码）按新代码不再被拒；路线从它 15 码内经过时照样拒绝或停下。`Memory.hits` 拆出 `_hit` 以后，对主城规则管不到的怪和位置，结果和旧代码逐条相同。NPC、守卫（包括只有 guard 标记的）和普通怪都不受影响。"没有游泳 / 水面数据"这个说法属实。

**Watch for：**
1. 上线后第一趟去 node:Stormwind 多半还会被拒（已确认）。`danger.json` 里 Sewer Beast 只有一个位置，没有 zone。只有在这个位置 25 码内再看到它，zone 才会补上；在 25 码外看到，只会新加一个带 zone 的位置，旧位置照样按 60 码拒绝（实验 D）。
2. 一只怪既有主城位置、又有其他位置时，"已在它范围内"分组判断，结果比关掉主城规则还严（已确认，实验 A）。主力站在主城位置旁 5 码往外走，路线经过 55 码外那个没有 zone 的位置：关掉规则时放行，打开时拒绝。这只会往严的方向偏，而且少见，但 README 没写，测试也没钉住（改回按整只怪判断，测试照样全过）。
3. 有三处行为没有测试（已确认，变异存活）：后看到的 zone 替换先前的 zone；`state` 的 zone 取最近一次的位置；`danger_capital_yd` 比平常半径大时取小的。

**Verdict**: APPROVED with suggestions

## High-level view

第一种办法确实没有数据。`look` 工具说明列出的实体字段里没有游泳或移动状态；采集记录的 `mobs`（`collector/record.py:150-155`）和视野缓存的 `state_of`（`collector/sightings.py`）也都不带。`swimming` 只出现在队员自己的 status 里，`path_plan` 只返回路点。拿"怪比航点低 24 码"凑一个高度判断也行不通，因为本模块有意只按平面算距离（坡上巡逻的怪照样要算）。

`Memory.hits` 拆成 `_hit` 后，主城规则管不到的怪和位置，算式和旧代码逐条相同，每条 hit 只多一个 `zone` 键。4 万个随机记忆的差分（普通怪、不在主城的稀有怪、NPC、守卫，capitals 取 None 和默认值两种）和 3 万个 `live_hits` 用例，新旧结果没有一处不同，守卫的逐位置 80 码规则和"在里面"的分支都覆盖到了。视野这边，`_seen_now`（`engine.py:456-478`）把记忆认得的 NPC 标成 `kind: npc`、守卫带上 guard 标记，所以 `Capitals.kind` 对它们都返回 False。

"在不在主城"只看怪的位置，这个判断站得住：13:06 那趟主力在铁炉堡，要求主力也在主城的话，这一趟照样被拒；终点只是航点，plan 里没有它的 zone（航点名字是 "Stormwind, Elwynn"）。风险在于 zone 取自"离它最近的队员当时的 status"。README 写了城墙外的情况，也写了三座主城外面的稀有 / 精英怪等级太低、够不上线，但没写标签本身可能是错的。名录里有两个 NPC，坐标在铁炉堡城里，标的却是 Dun Morogh。这种错误偏严。反方向（城外的怪被标成主城）要求队员的 status 已经过期（可能），那时就是放松。眼下记忆里有 19 只稀有 / 精英生物，除 Sewer Beast 外都是野外怪（Twilight、Flamescale、Boulderfist、Mor'Ladim 这类）。离 Sewer Beast 最近的 Elwynn Forest 标签在 378 码外，城外的队员看不到运河里的它（很可能）。

主城位置和其他位置分开判断，会出两种情况。一是旧位置没有 zone：它归在其他组，按平常半径算，只有 25 码内再看到才会补上。二是同一只怪有混合位置：两组各自判断"在不在里面"，其他组的结果只会比整只怪一起判断时更严，不会更松。

五处检查都有测试，离它 10 码的都要停。运维上要预计到一件事：Sewer Beast 在运河里游，记忆会沿运河攒下最多 20 个相隔 25 码的位置。之后出发和规划路线时，从任何一个记住的位置 15 码内过运河桥都会被拒。这正是需求要的"从它旁边过要停"，只是拦的依据是记住的位置，不一定是它现在所在的地方。执行者带 `ignore_danger` 只放过记忆这一侧，它真在视野里时照样会停。

主城规则管稀有、精英、稀有精英、首领，比 Supervisor 说的"稀有怪"宽，普通怪不在内。README 写明了，眼下也只有 Sewer Beast 一只受影响。

兼容：旧的 4 项位置读进来 zone 为 None。a3e1ea6 读 5 项位置只取前 4 项，所以可以回滚，回滚后第一次写文件会丢掉 zone，结果偏严。种子脚本用的是新版 `Memory`，从撤退日志写进去的位置 zone 为 None。全仓 grep：`heal-guard-app`、`longmove/page.js`、`scripts/longmove_report.py` 都不读 `/api/longmove/danger`，也不读 danger 事件，hit 和 state 的字典只是多了几个键。`config.py:6` 引入 `longmove.danger`，后者只依赖 `math`，没有循环引入。行尾全是 LF，`git diff --check` 干净。

<details>
<summary>Issues (4)</summary>

**建议修**

1. **没有 zone 的旧位置让上线后第一趟照样被拒**（建议修；已确认，实验 D）：`danger.py:278-283` 只在新看到的位置落在 25 码内、和旧位置合并时补 zone。主目录 `danger.json` 里 Sewer Beast 只有一个 4 项位置；缓存里的 Sewer Beast 已经过期，重启后出发前读缓存也补不上。提交说明写的是"再看到时就补上"，应当写成"在这个位置 25 码内再看到"（README 第 72 行写对了）。修法二选一。一是上线时按种子脚本同样的时机，给这个位置补上第 5 项 `"Stormwind City"`：没有移动在走时写，写完立刻只重启 longmove（旧版只在有新怪、新位置时才写文件，退出时也是这样）。二是在部署说明里写明，第一趟仍要带 `ignore_danger: ["Sewer Beast"]`。
2. **混合位置"已在范围内"分组判断，比关掉主城规则还严**（建议修；已确认，实验 A、C′）：`danger.py:313-318`、`327`（每组只用自己的位置算 `d_here`）。把 `d_here` 改回按整只怪的所有位置算，测试照样全过（变异 M19 存活）。修法：选定一种语义，并加测试钉住。保留现在的做法，就在 README"只算往它那边走的"一段补一句；想让主力在它身边时每个方向都能走，就改成任一组在里面时，其他组也只看终点。
3. **三处行为没有测试**（建议修；已确认，变异存活）：`danger.py:281`，后看到的 zone 替换先前的（改成"只在没有 zone 时补"，测试照样全过）；`danger.py:379`，`state` 的 zone 取最近一次的位置（改成取第一个位置，测试照样全过，因为测试里每只怪只有一个位置）；`danger.py:317`，`min(radius, capitals.yd)`（去掉 min，测试照样全过；`live_hits` 那边的 min 只有 `test_capitals` 守着）。各加一个用例：同一位置先看到 Stormwind City、后看到 Elwynn Forest；两个位置 zone 不同时 `state` 的 zone；`danger_capital_yd` 设 100 时，57 码的终点照样按 60 码拒。

**小问题**

4. **zone 标签来自 status，可能错，也可能过期**（小问题；标签错误是已确认的数据，城外被标成主城为可能）：`live.py:278-283`、`collector/record.py:255`（用的是最近一次成功读到的 status）。名录里 Talvash del Kissel、Beldruk Doombrow 的坐标在铁炉堡城里，标的是 Dun Morogh（07:06–07:10 看到）。zone 来回变时（实验 E），每次变化都算一次改动，半径也跟着在 15 码和 60 码之间切换。修法（可选）：`mob_zone` 在这个队员的 `status_age_s` 超过几秒时不给 zone；README"做不到的"一段补半句，说明标签取自 status。

</details>

<details>
<summary>Details</summary>

## `Memory.hits` 拆成 `_hit`：和旧代码的对照

主城规则管不到的怪（`capitals` 为空，或者 `Capitals.kind` 为 False），`groups` 就是 `[(e["pts"], radius)]`。这时 `_hit(e, e["pts"], radius, radius, ...)` 里的 `d_here`、`wide`、`radius`、near / far、只看终点、逐位置 80 码，都是旧代码原样的算式，`base` 就是旧代码的 `base`。主城规则管得到的怪，如果没有一个位置在主城，`groups` 只剩 `[(rest, radius)]`，`rest` 等于全部位置，结果相同。没有位置的怪，新旧都不命中。和旧代码的不同只有两处：每条 hit 都多一个 `zone`；用了小半径时才多一个 `capital_yd`（`danger.py:332-337`）。

差分的条件：每个记忆 1–3 只怪，每只 1–6 个位置，分布在 240 码内；守卫三成只有 guard 标记、没有 npc 标记，一律 20 级（低于主力，只靠 `guards_all` 才算）；非主城种类的每个位置随机带 None、Elwynn Forest、Stormwind City 或 Ironforge。路线 1–4 个点；`here` 为 None、随机点或路线起点；`radius` 取 40 或 60，`npc_radius` 取 None、0、30 或 80。40,000 个用例，每个分别用 `capitals=None` 和 `Capitals(CAPITALS, 15)` 跑，去掉 `zone` 键以后和 a3e1ea6 完全相同，也没有一条带 `capital_yd`；其中 20,537 个有命中。`live_hits` 的差分覆盖普通怪、不在主城的稀有 / 精英、任务 NPC、只有 guard 标记的守卫、roles 为 gossip 的守卫，zone 随机：30,000 个用例，12,626 个有命中，差异为 0。

## 城里城外分组以后的"已在它范围内"

```python
            groups = [(e["pts"], radius)]                                        # danger.py:313
            if capitals and capitals.kind(e.get("rank"), e.get("npc"), e.get("guard")):
                inside = [q for q in e["pts"] if capitals.has(place_zone(q))]
                rest = [q for q in e["pts"] if not capitals.has(place_zone(q))]
                groups = [(g, r) for g, r in ((inside, min(radius, capitals.yd)), (rest, radius)) if g]
        ...
        d_here = min(d2(q, here) for q in places) if here is not None and places else None   # :327, 每组自己的
```

实验 A：Q1 (0,0) 在 Stormwind City，Q0 (50,0) 没有 zone，主力在 (-5,0)，路线 (-5,0) → (60,30)，半径 40。关掉主城规则时，`d_here` 为 5，主力算在里面，两个位置都只看终点；终点离 Q0 31.6 码，不比 5 − 5 近，放行。打开以后，主城组 `d_here` 为 5，在 15 码里面，终点离 Q1 67 码，不命中；其他组 `d_here` 为 55，超过 40，按路线判断，离 Q0 23 码，拒绝。往反方向 (-200,0) 走，两种都放行。实验 C′：Q1 离主力 3 码，主力离 Q0 35 码（在它 40 码内），终点离 Q0 29 码。关掉时放行；打开时其他组自己也在里面，终点比 35 − 5 更近，拒绝。

为什么只会更严：其他组的 `d_here` 只在一部分位置上取最小，一定不小于整只怪的 `d_here`。所以其他组"在里面"时，整只怪也在里面，而且"终点比主力更近"这个条件更容易满足；其他组"不在里面"时，整条路线都要检查。关掉规则时命中的其他组位置，打开以后一定还命中。放宽的只有主城位置本身，这是设计要的。

混合位置有两个来源：旧的没有 zone 的位置还没补上，新位置已经带了 zone；或者标签错了（第 4 条）。对 Sewer Beast，前一种要先碰上实验 D 那样的情形。

## Sewer Beast：现在的记忆和上线后的第一趟

主目录 `danger.json`（最后写于 13:09:25 UTC）里，Sewer Beast 只有 `[-8783.6, 487.416, 85.8914, 1796712776.27]` 一个位置，是 06:52:56 第一次看到时记下的。8772 现在报 `places: 1`、`last_seen_t` 13:13:09，说明 13:13 那次看到合并进了同一个位置；只更新时间不算改动，所以没写文件（已有的行为）。`longmove.jsonl` 里 12:36、12:44、12:55、13:01 四次 `danger_refused`；13:06:48 出发成功（Supervisor 说这次让执行者带了 `ignore_danger`，start 事件不记这个参数），13:10:11 落地。8771 的缓存里现在已经没有 Sewer Beast。

实验 D：从这份记忆开始，在旧位置东边 30 码处看到它，zone 为 Stormwind City。位置变成 `[(-8783.6, None), (-8753.6, 'Stormwind City')]`，node:Stormwind 的终点检查仍然报 57 码，没有 `capital_yd`。前两次看到隔了 6 小时，都在同一个位置 25 码内，所以下次再去时多半能补上；但要先到暴风城，而这一趟本身就会被拒。

## zone 从哪里来、会不会错

记录里的怪取它 `nearest` 队员的 `zone`（`live.py:278-283`）。这个 `zone` 来自这个队员最近一次成功读到的 status（`collector/record.py:238-255`）：status 每 2 秒读一次，读失败时沿用旧的。缓存每一轮由最近的看到者描述，`where` 来自上一份记录（`collector/runner.py:461`、`collector/sightings.py:276-277`）。

`atlas=1` 查到的名录：Beldruk Doombrow (-4592.9, -907.7, 502.9) 和 Talvash del Kissel (-4588.3, -1001.2, 503.7) 标的是 Dun Morogh，而 7 码外的 Valgar Highforge (-4596.1, -901.0, 524.8) 标的是 Ironforge，三个都在铁炉堡城里。这种错误让主城里的怪按平常半径算，和今天的行为一样。反方向的错误要求队员的 status 一直读不到、人已经离开主城但还在同一张地图上，这时看到的稀有 / 精英会按 15 码算，属于放松。`compose` 手上有每个队员的 `status_age_s`，可以在过期时不给 zone；缓存那条来源没有年龄，只能靠记录这一边。

实验 E：同一个位置依次看到 Stormwind City、Elwynn Forest、Stormwind City、None、Elwynn Forest。`learn` 返回的改动标记依次是 True、True、True、False（None 不覆盖已有的 zone）、True；终点检查依次为放行、拒绝、放行、放行、拒绝。这个"后看到的覆盖先前的"没有测试（第 3 条）。对 Sewer Beast，最近的 Elwynn Forest 标签在 378 码外，look 在大陆上大约看 100 码，所以不会出现（很可能）。

## 五处检查的测试

`engine.py:528`（终点）、`544`（后几段步行）、`566-568`（规划路线的记忆和视野两部分）、`594`（走路前方）都传了 `_danger_capitals()`。`test_engine.py:1318` 起的 `DangerCapital`：后几段步行、规划路线的记忆部分、规划路线的视野部分、走路前方，都测了 10 码要停、25 码放行，以及主城规则关掉（或 zone 不明、在 Elwynn Forest）时 25 码照样停。终点测了 10 码拒绝、航点 57 码放行，zone 为 None、Elwynn Forest、`danger_capitals: []`、`danger_capital_yd: 0` 时照旧拒绝。去掉终点那处的 capitals 参数，有 3 个测试失败（变异 M23）。守卫只有 guard 标记、rank 为 elite 时，在主城照样按 80 码判断，`test_danger.py` 里的 `flag` 用例覆盖了。

## 测试和变异

作者报告 43 个变异全部被杀。我另做了 7 个，用的是临时副本。副本没带 `route` 的数据，基线就有 2 个 tram 测试报错，存活与否按这个基线判断。被杀的 3 个：M21（`Capitals.radius` 不取 min，只有 `test_capitals` 失败）、M22（新位置不存 zone）、M23（终点检查不传 capitals）。存活的 4 个：M6（zone 只补不换）、M8（`state` 取第一个位置的 zone）、M19（`d_here` 按整只怪算）、M20（`hits` 里不取 min）。

</details>

<details>
<summary>File map</summary>

`longmove/danger.py`：新增 `CAPITALS`、`place_zone`、`Capitals`；`Memory` 的位置多存 zone，`learn` 存 zone、合并时补或换 zone；`hits` 按主城组和其他组分别交给新的 `_hit`；`state` 加 `zone`、`capital_places`；`live_hits` 按视野怪的 zone 用主城半径；`describe` 加"主城 … 里只算 N 码内"。
`longmove/engine.py`：`_danger_capitals()`；终点、后几段步行、规划路线、走路前方传 capitals；`danger_state` 加 `capital`。
`longmove/live.py`：`mob_zone`；`compose` 给记录里的怪带上 zone；`danger_sightings` 带上缓存的 zone。
`longmove/config.py`：`danger_capital_yd`（15，0–300）、`danger_capitals`（三座主城）。
`longmove/http.py`：`GET /api/longmove/danger` 的说明。
`longmove/README.md`：主城一段，以及记住 / 查看 / 做不到的 / 关掉几处和配置表。
`longmove/tests/test_danger.py`：`Capitals`（10 个）。
`longmove/tests/test_engine.py`：`DangerCapital`（8 个）。
`longmove/tests/test_http.py`：`compose` 和 `danger_sightings` 的 zone。

完整 diff：`git diff a3e1ea6 5d464e2`（在 `C:\Users\Administrator\Desktop\wow-lm-capital`）。

</details>

**Verdict**: APPROVED with suggestions
